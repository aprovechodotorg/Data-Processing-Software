#v0.4  Python3

#    Copyright (C) 2022 Aprovecho Research Center
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
#    Contact: sam@aprovecho.org


import os
import csv
import numpy as np
import math
from uncertainties import ufloat, unumpy, umath, UFloat
import matplotlib
if matplotlib.get_backend().lower() != 'agg' and not os.environ.get('MPLBACKEND'):
    try:
        matplotlib.use('TkAgg')
    except Exception:
        pass
import matplotlib.pyplot as plt
import easygui
from datetime import datetime as dt, timedelta
import LEMS_DataProcessing_IO as io
import PEMS_SubtractBkg as bkg
from LEMS_EventFlags import add_event_callouts, attach_event_callout_toggle, load_event_flags

########### inputs (only used if this script is run as executable) #############
#Copy and paste input paths with shown ending to run this function individually. Otherwise, use DataCruncher
inputpath='TimeSeriesMetrics.csv'
energypath='EnergyOutputs.csv'
graninputpath = 'GravOutputs.csv'
empath = 'EmissionOutputs.csv'
periodpath = 'AveragingPeriod.csv'
outputpath = 'RealtimeOutputs.csv'
averageoutputpath = 'AveragingPeriodOutputs.csv'
averagecalcoutputpath = 'AveragingPeriodCalcs.csv'
fullaverageoutputpath = 'RealtimeAveragesOutputs.csv'
phasepath = 'PhaseTimes.csv'
savefig = 'averagingperiod.png'
logpath='log.txt'
##################################

def _has_ufloat(series):
    """Fast check whether a column contains UFloat values without scanning every row."""
    n = len(series)
    if n == 0:
        return False
    return (
        isinstance(series[0], UFloat)
        or (n > 1 and isinstance(series[n >> 1], UFloat))
        or (n > 2 and isinstance(series[-1], UFloat))
    )


def _to_nominal_list(series):
    """Return a list of nominal floats/values suitable for matplotlib plotting."""
    return [v.n if isinstance(v, UFloat) else (v.n if hasattr(v, 'n') else v) for v in series]


def _parse_datetime_series(time_list):
    """Parse timestamp strings quickly, falling back to strptime for non-standard formats."""
    out = []
    append = out.append
    for val in time_list:
        s = val if isinstance(val, str) else str(val)
        n = len(s)
        if n == 17 and s[8] == ' ' and s[11] == ':' and s[14] == ':':
            try:
                append(dt(int(s[0:4]), int(s[4:6]), int(s[6:8]),
                          int(s[9:11]), int(s[12:14]), int(s[15:17])))
                continue
            except ValueError:
                pass
        elif n == 19 and s[4] == '-' and s[7] == '-' and s[10] == ' ' and s[13] == ':' and s[16] == ':':
            try:
                append(dt(int(s[0:4]), int(s[5:7]), int(s[8:10]),
                          int(s[11:13]), int(s[14:16]), int(s[17:19])))
                continue
            except ValueError:
                pass
        try:
            append(dt.strptime(s, '%Y%m%d %H:%M:%S'))
        except ValueError:
            append(dt.strptime(s, '%Y-%m-%d %H:%M:%S'))
    return out


class _USeries:
    """Vectorized first-order linear uncertainty series backed by NumPy arrays."""
    __slots__ = ('nom', 'derivs', 'valid')

    def __init__(self, nom, derivs=None, valid=None):
        self.nom = nom
        self.derivs = derivs if derivs is not None else {}
        self.valid = valid if valid is not None else np.isfinite(nom)

    @classmethod
    def from_scalar(cls, val, length):
        if isinstance(val, UFloat):
            nom = np.full(length, float(val.n), dtype=np.float64)
            derivs = {
                k: np.full(length, float(d) * float(k.s), dtype=np.float64)
                for k, d in val.derivatives.items()
                if (float(d) * float(k.s)) != 0.0
            }
            return cls(nom, derivs, np.isfinite(nom))
        fval = float(val)
        return cls(np.full(length, fval, dtype=np.float64), {}, np.full(length, math.isfinite(fval), dtype=bool))

    @classmethod
    def from_list(cls, seq, tag=None, abs_u=0.0, rel_u=0.0):
        n = len(seq)
        nom = np.empty(n, dtype=np.float64)
        valid = np.ones(n, dtype=bool)
        for i, v in enumerate(seq):
            if isinstance(v, UFloat):
                fv = float(v.n)
                nom[i] = fv
                if math.isnan(fv):
                    valid[i] = False
            else:
                try:
                    fv = float(v)
                    nom[i] = fv
                    if math.isnan(fv):
                        valid[i] = False
                except (ValueError, TypeError):
                    nom[i] = np.nan
                    valid[i] = False
        derivs = {}
        if tag is not None and (abs_u != 0.0 or rel_u != 0.0):
            unc_arr = np.where(valid, np.abs(nom * rel_u) + abs_u, 0.0)
            derivs[tag] = unc_arr
        return cls(nom, derivs, valid)

    def _combine_derivs_linear(self, other, sa=1.0, sb=1.0):
        out = {}
        for k, da in self.derivs.items():
            out[k] = sa * da
        for k, db in other.derivs.items():
            if k in out:
                out[k] = out[k] + sb * db
            else:
                out[k] = sb * db
        return out

    def add_scalar(self, c):
        if isinstance(c, UFloat):
            return self + _USeries.from_scalar(c, len(self.nom))
        return _USeries(self.nom + float(c), dict(self.derivs), self.valid.copy())

    def __add__(self, other):
        if not isinstance(other, _USeries):
            return self.add_scalar(other)
        return _USeries(self.nom + other.nom, self._combine_derivs_linear(other, 1.0, 1.0), self.valid & other.valid)

    def __radd__(self, other):
        return self.__add__(other)

    def __mul__(self, other):
        if not isinstance(other, _USeries):
            if isinstance(other, UFloat):
                other = _USeries.from_scalar(other, len(self.nom))
            else:
                c = float(other)
                return _USeries(self.nom * c, {k: d * c for k, d in self.derivs.items()}, self.valid.copy())
        out = {}
        a_nom = self.nom
        b_nom = other.nom
        for k, da in self.derivs.items():
            out[k] = da * b_nom
        for k, db in other.derivs.items():
            term = a_nom * db
            out[k] = out[k] + term if k in out else term
        return _USeries(a_nom * b_nom, out, self.valid & other.valid)

    def __rmul__(self, other):
        return self.__mul__(other)

    def __truediv__(self, other):
        if not isinstance(other, _USeries):
            if isinstance(other, UFloat):
                other = _USeries.from_scalar(other, len(self.nom))
            else:
                c = float(other)
                if c == 0.0:
                    return _USeries(np.full(len(self.nom), np.nan), {}, np.zeros(len(self.nom), dtype=bool))
                return _USeries(self.nom / c, {k: d / c for k, d in self.derivs.items()}, self.valid.copy())
        b_nom = other.nom
        nz = self.valid & other.valid & (b_nom != 0.0)
        safe_b = np.where(nz, b_nom, 1.0)
        inv_b = np.where(nz, 1.0 / safe_b, 0.0)
        a_over_b2 = np.where(nz, self.nom / (safe_b * safe_b), 0.0)
        out = {}
        for k, da in self.derivs.items():
            out[k] = da * inv_b
        for k, db in other.derivs.items():
            term = -a_over_b2 * db
            out[k] = out[k] + term if k in out else term
        return _USeries(np.where(nz, self.nom / safe_b, np.nan), out, nz)

    def std_array(self):
        if not self.derivs:
            return np.zeros(len(self.nom), dtype=np.float64)
        var = np.zeros(len(self.nom), dtype=np.float64)
        for d in self.derivs.values():
            var += d * d
        return np.sqrt(var)

    def to_ufloat_list(self, orig_list):
        stds = self.std_array()
        nom = self.nom
        valid = self.valid
        has_std = bool(self.derivs)
        if not has_std:
            return [float(nom[i]) if valid[i] else orig_list[i] for i in range(len(orig_list))]
        return [ufloat(float(nom[i]), float(stds[i])) if valid[i] else orig_list[i] for i in range(len(orig_list))]


def _resolve_companion_paths(inputpath, energypath, ucpath='', emissioninputpath=''):
    """Auto-resolve UCInputs, EmissionInputs, and Averages paths alongside a test's files."""
    if energypath and energypath.endswith('_EnergyOutputs.csv'):
        base = energypath[:-len('_EnergyOutputs.csv')]
    elif '_TimeSeriesMetrics_' in inputpath:
        base = inputpath.split('_TimeSeriesMetrics_')[0]
    else:
        base = ''
    resolved_uc = ucpath or (base + '_UCInputs.csv' if base else '')
    resolved_em = emissioninputpath or (base + '_EmissionInputs.csv' if base else '')
    resolved_ave = (base + '_Averages.csv') if base else ''
    return resolved_uc, resolved_em, resolved_ave


def _safe_load_constants(path):
    """Load a constant CSV via IO if it exists, otherwise return empty structures."""
    if path and os.path.isfile(path):
        try:
            return io.load_constant_inputs(path)
        except Exception:
            pass
    return [], {}, {}, {}, {}


def _load_uc_inputs(ucpath):
    """Load wide-format UCInputs.csv if it exists."""
    if ucpath and os.path.isfile(ucpath):
        try:
            ucnames, _, ucinputs = io.load_timeseries(ucpath)
            return ucnames, ucinputs
        except Exception:
            pass
    return [], {}


def _propagate_cut_uncertainty(names, avgdata, choice, ucpath, emissioninputpath, gravpath, energypath, avepath, logs):
    """Ensure cut-period ``avgdata`` carries propagated ufloat uncertainties.

    Called when the input TimeSeriesMetrics CSV had no ``_uc`` columns (for
    example, when Step 10 was run with time-series uncertainty output disabled).
    Uses one correlated unit variable per sensor channel across timestamps so
    systematic uncertainties do not shrink by 1/sqrt(N) on averaging.
    """
    skip_cols = {'time', 'seconds', 'ID', 'phase', 'datenumbers'}
    for name in names:
        if name in skip_cols or name in ('time', 'phase', 'seconds', 'datenumbers'):
            continue
        series = avgdata.get(name, [])
        if _has_ufloat(series):
            return

    ucnames, ucinputs = _load_uc_inputs(ucpath)
    _, _, emval, _, emuval = _safe_load_constants(emissioninputpath)
    _, _, gravval, _, gravuval = _safe_load_constants(gravpath)
    _, _, eval_c, _, euval_c = _safe_load_constants(energypath)
    _, _, aveval, _, aveuval = _safe_load_constants(avepath)

    useries = {}

    def _get_us(col_name):
        if col_name not in useries:
            useries[col_name] = _USeries.from_list(avgdata[col_name])
        return useries[col_name]

    # 1. Apply sensor uncertainty from UCInputs using one shared tag per channel
    for name in names:
        if name in skip_cols or name not in avgdata:
            continue
        uc_key = name if name in ucnames else ('HC' if (name == 'CH4' and 'HC' in ucnames) else None)
        if uc_key is None:
            continue
        try:
            abs_u = abs(float(ucinputs[uc_key][0]))
        except (ValueError, TypeError, IndexError):
            abs_u = 0.0
        try:
            rel_u = abs(float(ucinputs[uc_key][1]))
        except (ValueError, TypeError, IndexError):
            rel_u = 0.0
        if abs_u == 0.0 and rel_u == 0.0:
            continue
        useries[name] = _USeries.from_list(avgdata[name], tag=f'cut_uc_{name}', abs_u=abs_u, rel_u=rel_u)

    # 2. Build constant ufloat inputs matching LEMS_EmissionCalcs
    stat_press = 0
    if 'static_pressure_dil_tunnel' in emuval:
        try:
            stat_press = emuval['static_pressure_dil_tunnel'] * 248.84
        except Exception:
            stat_press = 0
    elif 'static_pressure' in emuval:
        try:
            stat_press = emuval['static_pressure']
        except Exception:
            stat_press = 0

    p_amb = aveuval.get('P_amb', euval_c.get('initial_pressure', 101325.0))
    if 'P_amb' in aveuval:
        p_duct = p_amb - stat_press
    else:
        try:
            p_duct = (euval_c['initial_pressure'] + euval_c['final_pressure']) * 33.86 / 2 * 100
        except Exception:
            try:
                p_duct = euval_c['initial_pressure'] * 33.86 * 100
            except Exception:
                p_duct = 101325.0

    msc_val = emuval.get('MSC_default', 3.0)
    pm_mass_key = 'PMmass_' + choice
    pm_ave_key = 'PM_' + choice
    if pm_mass_key in gravuval and pm_ave_key in aveuval:
        try:
            if hasattr(gravuval[pm_mass_key], 'n') or isinstance(gravuval[pm_mass_key], (int, float)):
                msc_val = aveuval[pm_ave_key] / gravuval[pm_mass_key]
        except Exception:
            pass

    MW = {
        'C': 12.01, 'CO': 28.01, 'CO2': 44.01, 'CO2v': 44.01,
        'PM': 1.0, 'VOC': 56.11, 'air': 29.0,
    }
    R = 8.314

    def _keep_nominal_us(target_name, prop_us):
        if target_name not in avgdata or len(avgdata[target_name]) != len(prop_us.nom):
            return
        orig_us = _USeries.from_list(avgdata[target_name])
        both_valid = orig_us.valid & prop_us.valid
        nom = np.where(both_valid, orig_us.nom, prop_us.nom)
        useries[target_name] = _USeries(nom, prop_us.derivs, both_valid)

    # 3. Propagate derived concentration, flow, ER, EF, firepower, and totmass channels
    if 'FLUEtemp' in avgdata:
        temp_k = _get_us('FLUEtemp') + 273.15
        for species in ('CO', 'CO2', 'CO2v', 'PM', 'VOC'):
            conc_name = species + 'mass'
            if species in avgdata and conc_name in avgdata:
                val_us = _get_us(species)
                if species == 'PM':
                    prop = val_us / msc_val / 1000000.0
                else:
                    prop = val_us * MW[species] * p_duct / temp_k / 1000000.0 / R
                _keep_nominal_us(conc_name, prop)

    if 'COmass' in avgdata and 'Cmass' in avgdata:
        co2_conc_key = 'CO2vmass' if 'CO2vmass' in avgdata else ('CO2mass' if 'CO2mass' in avgdata else None)
        if co2_conc_key:
            co2_mw_key = 'CO2v' if co2_conc_key == 'CO2vmass' else 'CO2'
            prop = _get_us('COmass') * (MW['C'] / MW['CO']) + _get_us(co2_conc_key) * (MW['C'] / MW[co2_mw_key])
            _keep_nominal_us('Cmass', prop)

    if 'MCE' in avgdata and 'CO' in avgdata:
        co2_key = 'CO2v' if 'CO2v' in avgdata else ('CO2' if 'CO2' in avgdata else None)
        if co2_key:
            co2_us = _get_us(co2_key)
            co_us = _get_us('CO')
            _keep_nominal_us('MCE', co2_us / (co2_us + co_us))

    if 'density' in avgdata and 'MW_duct' in avgdata and 'FLUEtemp' in avgdata:
        temp_k = _get_us('FLUEtemp') + 273.15
        _keep_nominal_us('density', _get_us('MW_duct') * p_duct / temp_k / R)

    if 'mass_flow' in avgdata and 'Flow_smooth' in avgdata and 'FLUEtemp' in avgdata:
        fac_cal = emuval.get('factory_flow_cal', emval.get('factory_flow_cal', 15.3))
        fg_cal = emuval.get('flowgrid_cal_factor', emval.get('flowgrid_cal_factor', 1.0))
        temp_k = _get_us('FLUEtemp') + 273.15
        inner = _get_us('Flow_smooth') / 25.4 * p_duct / temp_k
        pos = inner.valid & (inner.nom > 0.0)
        safe_inner = np.where(pos, inner.nom, 1.0)
        root_nom = np.where(pos, np.sqrt(safe_inner), 0.0)
        inv_2root = np.where(pos, 0.5 / np.where(pos, root_nom, 1.0), 0.0)
        root_derivs = {k: np.where(pos, d * inv_2root, 0.0) for k, d in inner.derivs.items()}
        root_us = _USeries(root_nom, root_derivs, inner.valid)
        _keep_nominal_us('mass_flow', root_us * fac_cal * fg_cal)

    if 'vol_flow' in avgdata and 'mass_flow' in avgdata and 'density' in avgdata:
        _keep_nominal_us('vol_flow', _get_us('mass_flow') / _get_us('density'))

    if 'mole_flow' in avgdata and 'mass_flow' in avgdata and 'MW_duct' in avgdata:
        _keep_nominal_us('mole_flow', _get_us('mass_flow') / _get_us('MW_duct'))

    for species in ('CO', 'CO2', 'CO2v', 'PM', 'VOC'):
        conc_key = species + 'mass'
        er_key = species + '_ER'
        if conc_key in avgdata and 'vol_flow' in avgdata and er_key in avgdata:
            _keep_nominal_us(er_key, _get_us(conc_key) * _get_us('vol_flow'))
            er_us = _get_us(er_key)
            for suffix, mult in (('_ER_min', 60.0), ('_ER_hr', 3600.0)):
                k = species + suffix
                if k in avgdata:
                    _keep_nominal_us(k, er_us * mult)

    if 'C_ER' in avgdata:
        co2_er_key = 'CO2v_ER' if 'CO2v_ER' in avgdata else ('CO2_ER' if 'CO2_ER' in avgdata else None)
        if co2_er_key and 'CO_ER' in avgdata:
            co2_mw_key = 'CO2v' if co2_er_key == 'CO2v_ER' else 'CO2'
            prop = _get_us(co2_er_key) * (MW['C'] / MW[co2_mw_key]) + _get_us('CO_ER') * (MW['C'] / MW['CO'])
            _keep_nominal_us('C_ER', prop)

    if 'C_ER' in avgdata:
        c_er_us = _get_us('C_ER')
        zero_c = c_er_us.nom == 0.0
        denom_nom = np.where(zero_c, 0.001, c_er_us.nom) * 3.6
        denom_derivs = {k: np.where(zero_c, 0.0, d * 3.6) for k, d in c_er_us.derivs.items()}
        denom_us = _USeries(denom_nom, denom_derivs, c_er_us.valid)
        for species in ('CO', 'CO2', 'CO2v', 'PM', 'VOC'):
            er_hr_key = species + '_ER_hr'
            ef_key = species + '_EF'
            if er_hr_key in avgdata and ef_key in avgdata:
                _keep_nominal_us(ef_key, _get_us(er_hr_key) / denom_us)

    if 'firepower_carbon' in avgdata and 'C_ER' in avgdata:
        ehv_val = euval_c.get('fuel_EHV_' + choice, euval_c.get('fuel_heating_value'))
        cfrac_val = euval_c.get('fuel_Cfrac_' + choice, 0.5)
        if ehv_val is not None:
            _keep_nominal_us('firepower_carbon', _get_us('C_ER') / cfrac_val * ehv_val)

    # Materialize ufloat lists back into avgdata
    for col_name, u_s in useries.items():
        avgdata[col_name] = u_s.to_ufloat_list(avgdata[col_name])

    # Propagate correlated uncertainty onto pre-existing cumulative totals if any
    for tot_key, rate_key in (
        ('totvol', 'vol_flow'),
        ('totvol_ASTM', 'vol_flow_ASTM'),
        ('CO_totmass', 'CO_ER'),
        ('CO2_totmass', 'CO2_ER'),
        ('CO2v_totmass', 'CO2v_ER'),
        ('PM_totmass', 'PM_ER'),
        ('VOC_totmass', 'VOC_ER'),
    ):
        if tot_key in avgdata and rate_key in avgdata and avgdata[rate_key]:
            if rate_key in useries:
                r_us = useries[rate_key]
                r_stds = r_us.std_array()
                r_noms = r_us.nom
                valid = r_us.valid
                sum_noms = float(np.sum(np.abs(r_noms[valid])))
                mean_rel = (float(np.mean(r_stds)) / (sum_noms / int(np.sum(valid)))) if np.any(valid) and sum_noms > 0 else 0.0
            else:
                rate_stds = [float(v.s if isinstance(v, UFloat) else 0.0) for v in avgdata[rate_key]]
                rate_noms = [abs(float(v.n if isinstance(v, UFloat) else v)) for v in avgdata[rate_key] if v != '']
                mean_rel = (sum(rate_stds) / len(rate_stds)) / (sum(rate_noms) / len(rate_noms)) if rate_noms and (sum(rate_noms) > 0) else 0.0
            if mean_rel > 0:
                updated_tot = []
                for orig in avgdata[tot_key]:
                    try:
                        orig_n = float(orig.n if isinstance(orig, UFloat) else orig)
                        updated_tot.append(ufloat(orig_n, abs(orig_n) * mean_rel))
                    except (ValueError, TypeError):
                        updated_tot.append(orig)
                avgdata[tot_key] = updated_tot

    logs.append('Propagated fallback cut-period uncertainty from test inputs')


def _compute_and_write_period_outputs(names, units, avgdata, outputpath, averageoutputpath,
                                      sensorpaths, senserionpath, validnames, timeobject,
                                      choice, logs, write_timeseries_uncertainty=False, sensor_cache=None):
    """Write cut-period time-series CSV and compute/write cut-period averages with uncertainties."""
    if write_timeseries_uncertainty:
        io.write_timeseries_with_uncertainty(outputpath, names, units, avgdata)
    else:
        io.write_timeseries_without_uncertainty(outputpath, names, units, avgdata)

    line = 'created: ' + outputpath
    print(line)
    logs.append(line)

    emweightavg = {
        'CO_ER', 'CO2v_ER', 'CO2_ER', 'PM_ER', 'VOC_ER', 'C_ER',
        'CO_ER_min', 'CO2v_ER_min', 'CO2_ER_min', 'PM_ER_min', 'VOC_ER_min',
        'CO_ER_hr', 'CO2v_ER_hr', 'CO2_ER_hr', 'PM_ER_hr', 'VOC_ER_hr',
        'CO_EF', 'CO2v_EF', 'CO2_EF', 'PM_EF', 'VOC_EF',
    }

    calcavg = {}
    unc = {}
    uval = {}

    for name in names:
        if name in emweightavg:
            continue
        series = avgdata.get(name, [])
        if name == 'seconds':
            try:
                calc = series[-1] - series[0]
                if isinstance(calc, UFloat) or hasattr(calc, 'n'):
                    calcavg[name] = float(calc.n)
                    unc[name] = float(calc.s)
                    uval[name] = calc
                else:
                    calcavg[name] = calc
                    unc[name] = ''
                    uval[name] = ''
            except Exception:
                calcavg[name] = ''
                unc[name] = ''
                uval[name] = ''
            continue

        if not series or name in ('time', 'phase'):
            calcavg[name] = ''
            unc[name] = ''
            uval[name] = ''
            continue

        try:
            has_u = _has_ufloat(series)
            if has_u:
                noms = [float(v.n) if isinstance(v, UFloat) else float(v) for v in series]
                stds = [abs(float(v.s)) if isinstance(v, UFloat) else 0.0 for v in series]
                res = ufloat(sum(noms) / len(noms), sum(stds) / len(stds))
                calcavg[name] = res.n
                unc[name] = res.s
                uval[name] = res
            else:
                noms = [float(v) for v in series]
                calcavg[name] = sum(noms) / len(noms)
                unc[name] = ''
                uval[name] = ''
        except (ValueError, TypeError, ZeroDivisionError):
            calcavg[name] = ''
            unc[name] = ''
            uval[name] = ''

    # Emission-weighted averages over cut period (Cmass weighted)
    u_x = ufloat(0.0, 1.0, tag='ew_x')
    u_c = ufloat(0.0, 1.0, tag='ew_c')
    cmass_series = avgdata.get('Cmass', [])
    cmass_noms = cmass_stds = None
    if cmass_series:
        try:
            cmass_noms = [float(v.n) if isinstance(v, UFloat) else float(v) for v in cmass_series]
            cmass_stds = [abs(float(v.s)) if isinstance(v, UFloat) else 0.0 for v in cmass_series]
        except (ValueError, TypeError):
            cmass_noms = None

    for name in names:
        if name not in emweightavg:
            continue
        series = avgdata.get(name, [])
        if not series or not cmass_series or cmass_noms is None:
            calcavg[name] = ''
            unc[name] = ''
            uval[name] = ''
            continue
        try:
            sum_xc = 0.0
            sum_xs_c = 0.0
            sum_x_cs = 0.0
            sum_c = 0.0
            sum_cs = 0.0
            has_u = False
            for val, cn, cs in zip(series, cmass_noms, cmass_stds):
                if isinstance(val, UFloat):
                    xn = float(val.n)
                    xs = abs(float(val.s))
                else:
                    xn = float(val)
                    xs = 0.0
                if xs > 0.0 or cs > 0.0:
                    has_u = True
                sum_xc += xn * cn
                sum_xs_c += xs * cn
                sum_x_cs += xn * cs
                sum_c += cn
                sum_cs += cs
            weighted_sum = sum_xc + sum_xs_c * u_x + sum_x_cs * u_c
            cmass_sum = sum_c + sum_cs * u_c
            calc = weighted_sum / cmass_sum
            calcavg[name] = float(calc.n)
            if has_u:
                res = ufloat(float(calc.n), float(calc.s))
                unc[name] = res.s
                uval[name] = res
            else:
                unc[name] = ''
                uval[name] = ''
        except Exception:
            calcavg[name] = ''
            unc[name] = ''
            uval[name] = ''

    # Add other sensor data streams for cut window
    added_sensor_names = []
    for path in sensorpaths:
        if sensor_cache is not None and path in sensor_cache:
            snames, sunits, sdata, sdatenums, samplerate = sensor_cache[path]
        else:
            [snames, sunits, sdata] = io.load_timeseries_with_uncertainty(path)

            for n, sname in enumerate(snames):
                if 'TC' in sname:
                    newname = 'S' + sname
                    snames[n] = newname
                    sunits[newname] = sunits.pop(sname)
                    sdata[newname] = sdata.pop(sname)

            snames.append('dateobjects')
            sunits['dateobjects'] = 'date'
            sdata['dateobjects'] = _parse_datetime_series(sdata['time'])

            snames.append('datenumbers')
            sunits['datenumbers'] = 'date'
            sdatenums = list(matplotlib.dates.date2num(sdata['dateobjects']))
            sdata['datenumbers'] = sdatenums

            samplerate = (sdata['seconds'][1] - sdata['seconds'][0]) * 4
            if sensor_cache is not None:
                sensor_cache[path] = (list(snames), sunits, sdata, sdatenums, samplerate)

        indices = bkg.findIndices(validnames, timeobject, sdatenums, samplerate)
        try:
            [_, adddata, _] = definePhaseData(snames, sdata, [choice], indices)

            if path == senserionpath:
                senserion_outputpath = outputpath.replace('AveragingPeriodTimeSeries', 'AveragingPeriodSenserion')
                s_avgdata = {}
                s_names_to_write = [sn for sn in snames if sn not in ['dateobjects', 'datenumbers']]
                for sn in s_names_to_write:
                    s_avgdata[sn] = adddata[sn + '_' + choice]
                io.write_timeseries(senserion_outputpath, s_names_to_write, sunits, s_avgdata)
                line = 'created: ' + senserion_outputpath
                print(line)
                logs.append(line)

            for skip_k in ('dateobjects', 'time', 'seconds', 'datenumbers'):
                if skip_k in snames:
                    snames.remove(skip_k)

            for sn in snames:
                try:
                    phasename = sn + '_' + choice
                    s_series = adddata[phasename]
                    s_noms = [float(v.n if hasattr(v, 'n') else v) for v in s_series]
                    has_u = any(hasattr(v, 's') for v in s_series)
                    avg_n = sum(s_noms) / len(s_noms)
                    if has_u:
                        s_stds = [abs(float(v.s if hasattr(v, 's') else 0.0)) for v in s_series]
                        res = ufloat(avg_n, sum(s_stds) / len(s_stds))
                        calcavg[sn] = res.n
                        unc[sn] = res.s
                        uval[sn] = res
                    else:
                        calcavg[sn] = avg_n
                        unc[sn] = ''
                        uval[sn] = ''
                    avgdata[phasename] = s_series
                    units[sn] = sunits[sn]
                    if sn not in names:
                        names.append(sn)
                        added_sensor_names.append(sn)
                except Exception:
                    pass
        except Exception as e:
            print(f"Error processing sensor path {path}: {e}")
            import traceback
            traceback.print_exc()

    io.write_constant_outputs(averageoutputpath, names, units, calcavg, unc, uval)

    for sn in added_sensor_names:
        if sn in names:
            names.remove(sn)

    line = 'created: ' + averageoutputpath
    print(line)
    logs.append(line)
    return calcavg, unc, uval


def LEMS_Realtime(inputpath, energypath, gravpath, phasepath, periodpath, outputpath, averageoutputpath, savefig,
                  choice, logpath, inputmethod, fuelpath, fuelmetricpath, exactpath, scalepath, intscalepath, ascalepath, cscalepath,
                  nanopath, TEOMpath, senserionpath, OPSpath, Picopath,
                  ucpath='', emissioninputpath='', uncertainty_template_dir=None, write_timeseries_uncertainty=False,
                  eventpath=None):
    ver = '0.0'

    timestampobject = dt.now()  # get timestamp from operating system for log file
    timestampstring = timestampobject.strftime("%Y%m%d %H:%M:%S")

    line = 'LEMS_Realtime v' + ver + '   ' + timestampstring  # Add to log
    print(line)
    logs = [line]

    #################################################
    # read in raw data file (with _uc columns if present)
    [names, units, data] = io.load_timeseries_with_uncertainty(inputpath)

    line = 'loaded: ' + inputpath #add to log
    print(line)
    logs.append(line)

    resolved_ucpath, resolved_empath, resolved_avepath = _resolve_companion_paths(
        inputpath, energypath, ucpath=ucpath, emissioninputpath=emissioninputpath
    )

    # load energy metrics data file
    [enames, eunits, eval, eunc, emetric] = io.load_constant_inputs(energypath)

    line = 'loaded: ' + energypath
    print(line)
    logs.append(line)
    ######################################################################
    sensorpaths = []
    #Read in additional sensor data and add it to dictionary
    if os.path.isfile(fuelpath):
        sensorpaths.append(fuelpath)

    if os.path.isfile(fuelmetricpath):
        sensorpaths.append(fuelmetricpath)

    if os.path.isfile(exactpath):
        sensorpaths.append(exactpath)

    if os.path.isfile(scalepath):
        sensorpaths.append(scalepath)

    if os.path.isfile(intscalepath):
        sensorpaths.append(intscalepath)

    if os.path.isfile(ascalepath):
        sensorpaths.append(ascalepath)

    if os.path.isfile(cscalepath):
        sensorpaths.append(cscalepath)

    if os.path.isfile(nanopath):
        sensorpaths.append(nanopath)

    if os.path.isfile(TEOMpath):
        sensorpaths.append(TEOMpath)

    if os.path.isfile(senserionpath):
        sensorpaths.append(senserionpath)

    if os.path.isfile(OPSpath):
        sensorpaths.append(OPSpath)

    if os.path.isfile(Picopath):
        sensorpaths.append(Picopath)

    #######################################################################
    #Check if average period times file exists
    if os.path.isfile(periodpath):
        line = 'Average Period time file already exists: ' + periodpath
        print(line)
        logs.append(line)
    else:
        # Read in averaging period start and end times (phase start and end time)
        [titlenames, timeunits, timestring, timeunc, timeuval] = io.load_constant_inputs(phasepath)

        line = 'loaded: ' + phasepath
        print(line)
        logs.append(line)
        request_entry(logs, choice, eval, eunits, eunc, emetric, periodpath, titlenames, timeunits, timestring, timeunc, timeuval, inputmethod, data=data)
    ##################################################################
    ################################################################
    # Read in averaging period start and end times
    [titlenames, timeunits, timestring, timeunc, timeuval] = io.load_constant_inputs(periodpath)

    line = 'loaded: ' + periodpath
    print(line)
    logs.append(line)

    ##################################################################
    # Convert datetime to readable dateobject
    date = data['time'][0][:8]  # pull date

    name = 'dateobjects'
    units[name] = 'date'
    data[name] = _parse_datetime_series(data['time'])

    name = 'datenumbers'
    units[name] = 'date'
    datenums = list(matplotlib.dates.date2num(data['dateobjects']))
    data[name] = datenums

    samplerate = data['seconds'][1] - data['seconds'][0] #find sample rate

    [avgdatenums, avgdata, avgmean, validnames, timeobject, phases] = run_functions(titlenames, timestring, date, samplerate, datenums, names, data, periodpath, logs, choice, eval, eunits,
                  eunc, emetric, phasepath, timeunits, timeunc, timeuval, inputmethod, reload_period=False)

    for name in names:
        phasename = name + '_' + choice
        if phasename in avgdata:
            avgdata[name] = avgdata[phasename]

    _propagate_cut_uncertainty(
        names, avgdata, choice, resolved_ucpath, resolved_empath,
        gravpath, energypath, resolved_avepath, logs
    )

    sensor_cache = {}
    calcavg, unc, uval = _compute_and_write_period_outputs(
        names, units, avgdata, outputpath, averageoutputpath,
        sensorpaths, senserionpath, validnames, timeobject,
        choice, logs, write_timeseries_uncertainty=write_timeseries_uncertainty,
        sensor_cache=sensor_cache
    )

    ###############################################################
    #plot timeseries data
    if inputmethod == '1':
        plt.ion() #turn on interactive plot mode

        fig, ax = plt.subplots()

        scalar = 10

        scaledPM = [v / scalar for v in _to_nominal_list(data['PM'])]
        scaledavgPM = [v / scalar for v in _to_nominal_list(avgdata['PM_' + choice])]

        #Plot PM
        ax.plot(data['datenumbers'], scaledPM, color = 'yellow', label = 'Full period PM')
        ax.plot(avgdatenums[choice], scaledavgPM, color='blue', label='Cut Period PM')

        has_firepower_carbon = 'firepower_carbon' in data
        if has_firepower_carbon:
            full_secondary = _to_nominal_list(data['firepower_carbon'])
            full_secondary_label = 'Full period Firepower Carbon'
        else:
            full_secondary = _to_nominal_list(data['CO2'])
            full_secondary_label = 'Full period CO2'

        try:
            # Plot Firepower Carbon - Variable must come from TimeSeriesMetrics (data)
            # TODO: Make variable selection interactive with a popup (e.g. easygui.choicebox)
            ax.plot(data['datenumbers'], full_secondary, color = 'red', label = full_secondary_label)
            cut_key = ('firepower_carbon_' if has_firepower_carbon else 'CO2_') + choice
            cut_label = 'Cut Period Firepower Carbon' if has_firepower_carbon else 'Cut Period CO2'
            ax.plot(avgdatenums[choice], _to_nominal_list(avgdata[cut_key]), color = 'green', label=cut_label)
        except Exception:
            full_secondary = _to_nominal_list(data['CO2'])
            full_secondary_label = 'Full period CO2'
            has_firepower_carbon = False
            ax.plot(data['datenumbers'], full_secondary, color='red', label=full_secondary_label)
            ax.plot(avgdatenums[choice], _to_nominal_list(avgdata['CO2_' + choice]), color='green', label='Cut Period CO2')

        ax.legend()
        ax.set(ylabel='PM(Mm-1)/10, Firepower Carbon (kW)', title='Please confirm the time period displayed is correct')

        #Format x axis to readable times
        xfmt = matplotlib.dates.DateFormatter('%H:%M:%S') #pull and format time data
        ax.xaxis.set_major_formatter(xfmt)
        for tick in ax.get_xticklabels():
            tick.set_rotation(30)

        ref_date = data['dateobjects'][0] if data.get('dateobjects') else None
        events = load_event_flags(eventpath, reference_date=ref_date)
        event_artists = add_event_callouts(
            ax, events, data['datenumbers'][0], data['datenumbers'][-1], visible=False
        )
        if event_artists:
            ax.legend()
            fig.subplots_adjust(right=0.77)
            attach_event_callout_toggle(fig, event_artists, initial_state=False, rect=[0.79, 0.12, 0.19, 0.12])

        ################################################################
        #Replot for new inputs
        running = 'fun'

        # Auto-detect gasification phases for interactive preset options / shortcuts
        flame_end, smolder_end = None, None
        try:
            start_val = timestring.get('start_time_' + choice, '')
            end_val = timestring.get('end_time_' + choice, '')
            flame_end, smolder_end = detect_gasification_phase(data, choice, start_val, end_val)
        except Exception as e:
            print(f"Interactive gasification detection error: {e}")

        while (running == 'fun'):

            startname = 'start_time_' + choice
            endname = 'end_time_' + choice

            # GUI box with buttons to easily switch periods or edit manually
            msg_loop = (
                f"Reviewing Averaging Period for phase '{choice}':\n\n"
                f"Current Period: {timestring[startname]}  to  {timestring[endname]}\n\n"
                f"Detected Presets:\n"
                f"  • Burning Only: {flame_end}\n"
                f"  • Include Smoldering: {smolder_end}\n\n"
                f"Click a button to update plot or finish:"
            )
            title_loop = f"Averaging Period - {choice}"
            choices_loop = []
            if flame_end:
                choices_loop.append("Burning Only")
            if smolder_end:
                choices_loop.append("Include Smoldering")
            choices_loop.append("Edit Times Manually")
            choices_loop.append("Confirm & Save")

            action = easygui.buttonbox(msg_loop, title_loop, choices=choices_loop)

            changed = False
            if action == "Burning Only" and flame_end:
                if eval[endname] != flame_end:
                    eval[endname] = flame_end
                    timestring[endname] = flame_end
                    changed = True
            elif action == "Include Smoldering" and smolder_end:
                if eval[endname] != smolder_end:
                    eval[endname] = smolder_end
                    timestring[endname] = smolder_end
                    changed = True
            elif action == "Edit Times Manually":
                fieldnames = titlenames
                currentvals = [timestring[name] for name in fieldnames]
                msg_edit = f"Edit averaging period\nTime format = {timeunits[startname]}\n"
                newvals = easygui.multenterbox(msg_edit, "Edit Times", fieldnames, currentvals)
                if newvals and newvals != currentvals:
                    eval[startname] = newvals[0]
                    eval[endname] = newvals[1]
                    timestring[startname] = newvals[0]
                    timestring[endname] = newvals[1]
                    changed = True
            else:
                # "Confirm & Save", Cancel, or window closed
                running = 'not fun'
                savefigpath = savefig[:-4] + '_' + choice + '.png'
                if hasattr(fig, '_event_callout_toggle_ax'):
                    fig._event_callout_toggle_ax.set_visible(False)
                plt.savefig(savefigpath, bbox_inches='tight')
                plt.close('all')
                plt.ioff()  # turn off interactive plot
                break

            if not changed:
                continue

            # Record new values in averagingperiod for next time
            io.write_constant_outputs(periodpath, titlenames, eunits, eval, eunc, emetric)
            line = 'Updated averaging period file:' + periodpath
            print(line)
            logs.append(line)

            #####################################################################
            #Updata values of new cut period
            [avgdatenums, avgdata, avgmean, validnames, timeobject, phases] = run_functions(titlenames, timestring, date, samplerate, datenums, names, data, periodpath, logs, choice, eval, eunits,
                  eunc, emetric, phasepath, timeunits, timeunc, timeuval, inputmethod, reload_period=False)

            for name in names:
                phasename = name + '_' + choice
                if phasename in avgdata:
                    avgdata[name] = avgdata[phasename]

            _propagate_cut_uncertainty(
                names, avgdata, choice, resolved_ucpath, resolved_empath,
                gravpath, energypath, resolved_avepath, logs
            )

            calcavg, unc, uval = _compute_and_write_period_outputs(
                names, units, avgdata, outputpath, averageoutputpath,
                sensorpaths, senserionpath, validnames, timeobject,
                choice, logs, write_timeseries_uncertainty=write_timeseries_uncertainty,
                sensor_cache=sensor_cache
            )

            ############################################################################################
            #Update Plot
            scaledavgPM = [v / scalar for v in _to_nominal_list(avgdata['PM_' + choice])]

            ax.cla()

            #Plot PM
            ax.plot(data['datenumbers'], scaledPM, color = 'yellow', label = 'Full period PM')
            ax.plot(avgdatenums[choice], scaledavgPM, color = 'blue', label = 'Cut Period PM')

            cut_key = ('firepower_carbon_' if has_firepower_carbon else 'CO2_') + choice
            cut_label = 'Cut Period Firepower Carbon' if has_firepower_carbon else 'Cut Period CO2'
            ax.plot(data['datenumbers'], full_secondary, color = 'red', label = full_secondary_label)
            ax.plot(avgdatenums[choice], _to_nominal_list(avgdata[cut_key]), color = 'green', label = cut_label)

            ax.legend()
            ax.set(ylabel='PM(Mm-1)/10, Firepower Carbon (kW)', title='Please confirm the time period displayed is correct')

            # Format x axis to readable times
            xfmt = matplotlib.dates.DateFormatter('%H:%M:%S')  # pull and format time data
            ax.xaxis.set_major_formatter(xfmt)
            for tick in ax.get_xticklabels():
                tick.set_rotation(30)

            if events:
                current_visible = (
                    fig._event_callout_toggle.get_status()[0]
                    if hasattr(fig, '_event_callout_toggle') else False
                )
                event_artists[:] = add_event_callouts(
                    ax, events, data['datenumbers'][0], data['datenumbers'][-1], visible=current_visible
                )
                if event_artists:
                    ax.legend()

            #fig.canvas.draw()

        plt.close('all')
        plt.ioff()
        # print to log file
        io.write_logfile(logpath, logs)

        return calcavg, units, logs, timestring

def definePhaseData(Names, Data, Phases, Indices):
    Phasedatenums = {}
    Phasedata = {}
    Phasemean = {}
    for Phase in Phases:  # for each test phase
        # make data series of date numbers
        key = 'start_time_' + Phase
        startindex = Indices[key]
        key = 'end_time_' + Phase
        endindex = Indices[key]

        Phasedatenums[Phase] = Data['datenumbers'][startindex:endindex + 1]
        # make phase data series for each data channel
        for Name in Names:
            Phasename = Name + '_' + Phase
            Phasedata[Phasename] = Data[Name][startindex:endindex + 1]

        # time channel: use the mid-point time string
        dn_slice = Phasedata.get('datenumbers_' + Phase, [])
        if dn_slice:
            ave = float(np.nanmean(dn_slice))
            Phasemean['datenumbers_' + Phase] = ave
            Dateobject = matplotlib.dates.num2date(ave)  # convert mean date number to date object
            Phasemean['time_' + Phase] = Dateobject.strftime('%Y%m%d %H:%M:%S')

        # phase channel: use phase name
        Phasemean['phase_' + Phase] = Phase

    return Phasedatenums, Phasedata, Phasemean

def loaddatastream(new_names, new_units, new_data, names, units, data):
    for name in new_names:
        # add new values to dictionary
        # Time is already in dictionary, rename to not overwrite data
        if name == 'time':
            newname = type + 'time'
            names.append(newname)
            units[newname] = new_units[name]
            data[newname] = new_data[name]
        # seconds is already in dictionary, rename to not overwrite data
        elif name == 'seconds':
            newname = type + 'seconds'
            names.append(newname)
            units[newname] = new_units[name]
            data[newname] = new_data[name]
        # all other data can be added without ov
        elif 'TC' in name: #senserion data also has TC channels - rename so they don't get mixed up
            newname = 'S' + name
            names.append(newname)
            units[newname] = new_units[name]
            data[newname] = new_data[name]
        else:
            names.append(name)
            data[name] = new_data[name]
            units[name] = new_units[name]

    # Convert date strings to date numbers for plotting
    name = type + 'dateobjects'
    units[name] = 'date'
    data[name] = []
    for n, val in enumerate(data[type + 'time']):
        dateobject = dt.strptime(val, '%Y-%m-%d %H:%M:%S')
        data[name].append(dateobject)

    name = type + 'datenumbers'
    units[name] = 'date'
    datenums = matplotlib.dates.date2num(data[type + 'dateobjects'])
    datenums = list(datenums)
    data[name] = datenums

    return names, units, data


def run_functions(titlenames, timestring, date, samplerate, datenums, names, data, periodpath, logs, choice, eval, eunits,
                  eunc, emetric, phasepath, timeunits, timeunc, timeuval, inputmethod, reload_period=True):
    if reload_period:
        [titlenames, timeunits, timestring, timeunc, timeuval] = io.load_constant_inputs(periodpath)
    # Convert datetime str to readable value time objects
    [validnames, timeobject] = bkg.makeTimeObjects(titlenames, timestring, date)

    # Find 'phase' averging period
    phases = bkg.definePhases(validnames)

    # find indicieds in the data for start and end
    indices = bkg.findIndices(validnames, timeobject, datenums, samplerate)

    try:
        # Define averaging data series
        [avgdatenums, avgdata, avgmean] = definePhaseData(names, data, phases, indices)

    except KeyError as e:
        e = str(e)
        message = f"Variable: {e} was entered incorrectly or is outside of the measured time period\n" \
                  f"* Check that time format was entered as either hh:mm:ss or yyyymmdd hh:mm:ss\n" \
                  f"    * Check that no letters, symbols, or spaces are included in the time entry\n" \
                  f"    * Check that the entered time exist within the data\n" \
                  f"    * Check that the time has not been left blank when there should be an entry.\n"
        if inputmethod == '1':
            title = "ERROR"
            easygui.msgbox(message, title, "OK")
        else:
            print(message)

        request_entry(logs, choice, eval, eunits, eunc, emetric, periodpath, titlenames, timeunits, timestring, timeunc, timeuval, inputmethod, data=data)
        # Read in averaging period start and end times
        [titlenames, timeunits, timestring, timeunc, timeuval] = io.load_constant_inputs(periodpath)

        line = 'loaded: ' + periodpath
        print(line)
        logs.append(line)

        [avgdatenums, avgdata, avgmean, validnames, timeobject, phases] = run_functions(titlenames, timestring, date, samplerate, datenums, names, data, periodpath, logs, choice, eval, eunits,
                  eunc, emetric, phasepath, timeunits, timeunc, timeuval, inputmethod)

    return avgdatenums, avgdata, avgmean, validnames, timeobject, phases

def detect_gasification_phase(data, choice, start_time_str, end_time_str):
    """
    Automatically detects the gasification phase boundaries:
    1. flame_end: End of burning gasification (characterized by high CO2 followed by lower CO2).
    2. smolder_end: End of smoldering gasification (characterized by elevated PM hump after burning gasification, returning to baseline).
    
    Returns:
        flame_end_time (str or None): Formatted timestamp for burning gasification end.
        smolder_end_time (str or None): Formatted timestamp for smoldering gasification end.
    """
    if not data or 'time' not in data:
        return None, None

    time_list = data['time']
    if len(time_list) < 10:
        return None, None

    # Identify CO2 and PM keys in data
    co2_key = None
    for k in ['CO2', 'CO2_' + choice, 'firepower_carbon', 'firepower_carbon_' + choice]:
        if k in data and len(data[k]) == len(time_list):
            co2_key = k
            break
    if not co2_key:
        return None, None

    pm_key = None
    for k in ['PM', 'PM_' + choice]:
        if k in data and len(data[k]) == len(time_list):
            pm_key = k
            break

    # Helper to parse datetime
    def _parse_dt(t_str):
        if not t_str:
            return None
        s = str(t_str).strip()
        for fmt in ('%Y%m%d %H:%M:%S', '%Y-%m-%d %H:%M:%S'):
            try:
                return dt.strptime(s, fmt)
            except ValueError:
                pass
        if len(s) == 8 and ':' in s:
            try:
                return dt.strptime(s, '%H:%M:%S')
            except ValueError:
                pass
        return None

    dateobjects = data.get('dateobjects')

    # Helper to find index in time_list
    def _find_time_idx(t_str):
        if not t_str:
            return None
        s = str(t_str).strip()
        for i, val in enumerate(time_list):
            val_s = str(val).strip()
            if val_s == s or val_s.endswith(s):
                return i
        target_dt = _parse_dt(s)
        if target_dt:
            best_i = None
            min_diff = float('inf')
            if dateobjects and len(dateobjects) == len(time_list):
                for i, v_dt in enumerate(dateobjects):
                    diff = abs((v_dt - target_dt).total_seconds())
                    if diff < min_diff:
                        min_diff = diff
                        best_i = i
                        if diff == 0:
                            break
            else:
                for i, val in enumerate(time_list):
                    v_dt = _parse_dt(val)
                    if v_dt:
                        diff = abs((v_dt - target_dt).total_seconds())
                        if diff < min_diff:
                            min_diff = diff
                            best_i = i
                            if diff == 0:
                                break
            if best_i is not None and min_diff <= 15:
                return best_i
        return None

    # Helper to format output timestamp to match sample string format
    def _format_time_like(dt_obj, sample_str):
        s = str(sample_str).strip()
        if len(s) == 8 and ':' in s:
            return dt_obj.strftime('%H:%M:%S')
        elif '-' in s:
            return dt_obj.strftime('%Y-%m-%d %H:%M:%S')
        else:
            return dt_obj.strftime('%Y%m%d %H:%M:%S')

    start_idx = _find_time_idx(start_time_str)
    if start_idx is None:
        start_idx = 0

    end_idx = _find_time_idx(end_time_str)
    if end_idx is None:
        end_idx = len(time_list) - 1

    if start_idx >= end_idx or (end_idx - start_idx) < 10:
        return None, None

    # Extract slices
    sub_times = time_list[start_idx : end_idx + 1]

    def _to_clean_float_array(series):
        arr = []
        for v in series:
            try:
                arr.append(float(v.n if hasattr(v, 'n') else v))
            except (ValueError, TypeError):
                arr.append(np.nan)
        arr = np.array(arr, dtype=float)
        nans = np.isnan(arr)
        if np.all(nans):
            return None
        if np.any(nans):
            x = np.arange(len(arr))
            arr[nans] = np.interp(x[nans], x[~nans], arr[~nans])
        return arr

    co2_raw = _to_clean_float_array(data[co2_key][start_idx : end_idx + 1])
    if co2_raw is None or len(co2_raw) < 10:
        return None, None

    pm_raw = _to_clean_float_array(data[pm_key][start_idx : end_idx + 1]) if pm_key else None

    # Sample rate estimation
    dt_sec = 4.0
    if 'seconds' in data and len(data['seconds']) == len(time_list):
        sec_slice = _to_clean_float_array(data['seconds'][start_idx : end_idx + 1])
        if sec_slice is not None and len(sec_slice) > 1:
            diffs = np.diff(sec_slice)
            pos_diffs = diffs[diffs > 0]
            if len(pos_diffs) > 0:
                dt_sec = float(np.median(pos_diffs))

    # Smoothing window: ~60 seconds
    win_pts = max(5, int(round(60.0 / dt_sec)))
    if win_pts % 2 == 0:
        win_pts += 1
    win_pts = min(win_pts, len(co2_raw) // 2 * 2 + 1)
    if win_pts < 3:
        win_pts = 3

    kernel = np.ones(win_pts) / win_pts
    co2_smooth = np.convolve(co2_raw, kernel, mode='same')
    pm_smooth = np.convolve(pm_raw, kernel, mode='same') if pm_raw is not None else None

    # 1. Detect End of Burning Gasification (High CO2 followed by Lower CO2)
    co2_high = float(np.percentile(co2_smooth, 90))
    co2_low = float(np.percentile(co2_smooth, 10))
    delta_co2 = co2_high - co2_low

    if delta_co2 < 30: # Flat or insufficient CO2 variation
        return None, None

    # Threshold for drop from high burning level to lower post-flame level
    co2_mid = co2_low + 0.40 * delta_co2

    # Burning phase typically lasts at least a few minutes, skip initial lighting phase
    min_burn_pts = max(5, int(180 / dt_sec))
    stay_low_pts = max(10, int(600 / dt_sec))
    stay_low_pts = min(stay_low_pts, len(co2_smooth) - min_burn_pts - 1)

    def _first_rolling_match(arr, start_i, end_i, win, cond_arr, mean_op, thresh):
        if win <= 0 or end_i <= start_i:
            return None
        csum = np.empty(len(arr) + 1, dtype=np.float64)
        csum[0] = 0.0
        np.cumsum(arr, out=csum[1:])
        means = (csum[start_i + win : end_i + win] - csum[start_i : end_i]) / win
        if mean_op == 'le':
            mask = cond_arr[start_i:end_i] & (means <= thresh)
        else:
            mask = cond_arr[start_i:end_i] & (means > thresh)
        if np.any(mask):
            return start_i + int(np.argmax(mask))
        return None

    flame_idx = _first_rolling_match(
        co2_smooth,
        min_burn_pts,
        len(co2_smooth) - stay_low_pts,
        stay_low_pts,
        co2_smooth <= co2_mid,
        'le',
        co2_mid + 0.15 * delta_co2,
    )

    if flame_idx is None:
        # Fallback to point of steepest negative derivative after initial burn
        grad = np.gradient(co2_smooth)
        search_region = grad[min_burn_pts : max(min_burn_pts + 1, len(grad) - stay_low_pts)]
        if len(search_region) > 0:
            flame_idx = min_burn_pts + int(np.argmin(search_region))
        else:
            flame_idx = min_burn_pts

    # 2. Detect End of Smoldering Phase
    # Requirements:
    # - The smoldering plus burning phase is ALWAYS strictly longer than burning only.
    # - CO2 combustion logic takes precedent over PM logic.
    min_smolder_pts = max(10, int(300 / dt_sec))  # at least 5 minutes beyond flame_idx

    # CO2 Burnout Knee Detection (CO2 takes precedent)
    # Find where post-flame CO2 decline finishes and flattens out into baseline floor
    slope_win = max(15, int(180 / dt_sec))
    if slope_win % 2 == 0:
        slope_win += 1
    co2_wide = np.convolve(co2_smooth, np.ones(slope_win) / slope_win, mode='same')
    grad_co2 = np.gradient(co2_wide, dt_sec)

    co2_post = co2_smooth[flame_idx:]
    co2_flame = float(co2_smooth[flame_idx])
    co2_tail_min = float(np.percentile(co2_post, 15))
    co2_post_drop = co2_flame - co2_tail_min

    co2_burnout_idx = flame_idx + min_smolder_pts
    if co2_post_drop > 20:
        flat_window = min(max(5, int(300 / dt_sec)), len(co2_smooth) - flame_idx - min_smolder_pts - 1)
        co2_floor_level = co2_tail_min + 0.35 * co2_post_drop
        match_k = _first_rolling_match(
            grad_co2,
            flame_idx + min_smolder_pts,
            len(co2_smooth) - flat_window,
            flat_window,
            co2_smooth <= co2_floor_level,
            'gt',
            -0.010,
        )
        if match_k is not None:
            co2_burnout_idx = match_k
        else:
            co2_burnout_idx = flame_idx + int(np.argmin(co2_post))

    # PM Smoldering Hump Detection
    pm_end_idx = None
    if pm_smooth is not None and flame_idx < len(pm_smooth) - min_smolder_pts:
        pm_post = pm_smooth[flame_idx:]
        pm_base = float(np.percentile(pm_smooth, 10))
        pm_peak = float(np.max(pm_post))
        pm_elevation = pm_peak - pm_base

        if pm_elevation > 15.0:
            peak_rel_idx = int(np.argmax(pm_post))
            peak_abs_idx = flame_idx + peak_rel_idx
            decay_thresh = pm_base + max(3.0, 0.05 * pm_elevation)
            stay_base_pts = min(max(5, int(300 / dt_sec)), len(pm_smooth) - peak_abs_idx - 1)

            pm_end_idx = _first_rolling_match(
                pm_smooth,
                max(peak_abs_idx, flame_idx + min_smolder_pts),
                len(pm_smooth) - stay_base_pts,
                stay_base_pts,
                pm_smooth <= decay_thresh,
                'le',
                decay_thresh + 0.03 * pm_elevation,
            )

    # Reconcile: CO2 takes precedent over PM
    if pm_end_idx is not None:
        if pm_end_idx < co2_burnout_idx:
            # If PM decays while CO2 is still actively dropping, CO2 takes precedent
            if co2_smooth[pm_end_idx] > (co2_tail_min + 0.15 * co2_post_drop):
                smolder_idx = co2_burnout_idx
            else:
                smolder_idx = pm_end_idx
        else:
            # If PM stays elevated after CO2 has reached baseline floor, CO2 takes precedent
            smolder_idx = co2_burnout_idx
    else:
        smolder_idx = co2_burnout_idx

    # Guarantee burning + smoldering is strictly longer than burning only
    smolder_idx = max(smolder_idx, flame_idx + min_smolder_pts)
    smolder_idx = min(smolder_idx, len(co2_smooth) - 1)

    # Format return timestamps
    flame_dt = _parse_dt(sub_times[flame_idx])
    smolder_dt = _parse_dt(sub_times[smolder_idx])

    flame_end_str = _format_time_like(flame_dt, end_time_str) if flame_dt else sub_times[flame_idx]
    smolder_end_str = _format_time_like(smolder_dt, end_time_str) if smolder_dt else sub_times[smolder_idx]

    return flame_end_str, smolder_end_str


def request_entry(logs, choice, eval, eunits, eunc, emetric, periodpath, titlenames, timeunits, timestring, timeunc, timeuval, inputmethod, data=None):

    startname = 'start_time_' + choice
    endname = 'end_time_' + choice

    start = timestring[startname]
    end = timestring[endname]
    periodnames = [startname, endname]

    flame_end, smolder_end = None, None
    if data is not None:
        try:
            flame_end, smolder_end = detect_gasification_phase(data, choice, start, end)
        except Exception as e:
            print(f"Gasification phase detection error: {e}")

    if inputmethod == '1':
        # If gasification phases detected, prompt user with clean button options
        if flame_end or smolder_end:
            msg_opt = (
                f"Gasification phases detected for phase '{choice}':\n\n"
                f"• Start time: {start}\n"
                f"• Burning Gasification (high CO2 only): ends at {flame_end}\n"
                f"• Include Smoldering Phase (burn + smolder): ends at {smolder_end}\n"
                f"• Full Phase: ends at {end}\n\n"
                f"Choose an option to set the averaging period:"
            )
            title_opt = f"Gasification Phase Selection - {choice}"
            choices_opt = []
            if smolder_end:
                choices_opt.append("Include Smoldering")
            if flame_end:
                choices_opt.append("Burning Only")
            choices_opt.append("Full Phase")
            choices_opt.append("Manual Entry")

            btn = easygui.buttonbox(msg_opt, title_opt, choices=choices_opt)
            if btn == "Include Smoldering" and smolder_end:
                end = smolder_end
            elif btn == "Burning Only" and flame_end:
                end = flame_end
            elif btn == "Full Phase":
                end = timestring[endname]
            elif btn == "Manual Entry" or btn is None:
                # Open multenterbox for manual entry
                zeroline = 'Enter start and end times for averaging period\n'
                firstline = 'Time format = ' + eunits[startname] + '\n\n'
                secondline = 'Click OK to confirm entered values\n'
                thirdline = 'Click Cancel to exit\n'
                msg = zeroline + firstline + secondline + thirdline
                title = "Gitrdone"
                fieldnames = ['start_time', 'end_time']
                currentvals = [start, end]
                newvals = easygui.multenterbox(msg, title, fieldnames, currentvals)
                if newvals:
                    start = newvals[0]
                    end = newvals[1]

            eval[startname] = start
            eval[endname] = end
        else:
            # Manual entry when detection not available
            zeroline = 'Enter start and end times for averaging period\n'
            firstline = 'Time format = ' + eunits[startname] + '\n\n'
            secondline = 'Click OK to confirm entered values\n'
            thirdline = 'Click Cancel to exit\n'
            msg = zeroline + firstline + secondline + thirdline
            title = "Gitrdone"
            fieldnames = ['start_time', 'end_time']
            currentvals = [start, end]
            newvals = easygui.multenterbox(msg, title, fieldnames, currentvals)
            if newvals:
                start = newvals[0]
                end = newvals[1]
            eval[startname] = start
            eval[endname] = end
    else:
        # Reprocessing mode: use existing values from disk without prompting
        line = 'Reprocessing mode: using existing averaging period times from ' + periodpath
        print(line)
        logs.append(line)

    # Create new file with start and end times
    io.write_constant_outputs(periodpath, periodnames, eunits, eval, eunc, emetric)
    line = 'Created averaging times input file: ' + periodpath
    print(line)
    logs.append(line)


