#v0.2 Python3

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

import easygui
import pandas as pd
from easygui import *
import os
import sys
import csv
import shutil
import subprocess
from LEMS_L2FileSelector import select_l2_files_gui
from LEMS_FormatData_L3 import LEMS_FormatData_L3
from LEMS_boxplots import LEMS_boxplots
from LEMS_barcharts import LEMS_barcharts
from LEMS_scatterplots import LEMS_scatterplots
from LEMS_multiscatterslopt import LEMS_multiscaterplots
from LEMS_multiboxplots import LEMS_multiboxplots
from LEMS_multibarcharts import LEMS_multibarcharts
from LEMS_subplotscatterplot import LEMS_subplotscatterplot
from LEMS_CSVFormatted_L3 import LEMS_CSVFormatted_L3
from LEMS_CustomFormatted_L3 import LEMS_CustomFormatted_L3
from LEMS_CustomFormatted_L3Pairs import LEMS_CustomFormatted_L3Pairs
from LEMS_FormatData_L3Pairs import LEMS_FormatData_L3Pairs
import traceback

#from LEMSDataCruncher_Energy import LEMSDataCruncher_Energy

logs=[]

# Setting up lists to record the files
list_input = []
list_filename = []
list_directory = []
list_testname = []
list_logname = []
button2 = 'No'
output = button2

inputmode = input("Enter cli for command line interface or default to graphical user interface.\n")
if inputmode == "cli":
    # Prompt user for folder path
    folder_path = input("Enter folder path: ")

    # Initialize list to store file paths
    list_input = []

    # Check if DataEntrySheetFilePaths.csv already exists in main folder
    csv_file_path = os.path.join(folder_path, 'UnformattedDataL2FilePaths.csv')
    if os.path.exists(csv_file_path):
        # If the CSV file exists, read in the file paths
        with open(csv_file_path, 'r', newline='') as csvfile:
            reader = csv.reader(csvfile)
            for row in reader:
                list_input.append(row[0])

        # Print the existing file paths and prompt the user to edit if desired
        print("FormattedDataL2FilePaths.csv exists in main folder")
        print("Existing data entry sheets found in FormattedDataL2FilePaths.csv:")
        for path in list_input:
            print(path)
        edit_csv = input("Run all tests listed? (y/n): ")
        if edit_csv.lower() == 'n':
            input("Edit FormattedDataL2FilePathsL.csv in main folder and save. Press enter when done.")
            # Clear the list of file paths
            list_input = []
            # Read in the updated file paths
            with open(csv_file_path, 'r', newline='') as csvfile:
                reader = csv.reader(csvfile)
                for row in reader:
                    list_input.append(row[0])
    else:
        print("FormattedDataL2FilePaths.csv file not found. A new CSV file will be created.")
        # Iterate over subfolders in folder_path
        for dirpath, dirnames, filenames in os.walk(folder_path):
            # Iterate over files in subfolder
            for filename in filenames:
                # Check if file name ends with '_DataEntrySheet'
                if filename.endswith('UnFormattedDataL2.csv'):
                    # Get full file path
                    file_path = os.path.join(dirpath, filename)
                    # Add file path to list
                    list_input.append(file_path)

        if len(list_input) >= 1:
            # Print the existing file paths and prompt the user to edit if desired
            print(len(list_input))
            print("Formatted L2 data sheets found:")
            for path in list_input:
                print(path)
            edit_csv = input("Run all tests listed? (y/n): ")
        else:  # Look one subdirectory deeper
            for dirpath, dirnames, filenames in os.walk(folder_path):
                # Iterate over subfolders in each subfolder
                for subdirname in dirnames:
                    for sub_dirpath, sub_dirnames, sub_filenames in os.walk(os.path.join(dirpath, subdirname)):
                        # Iterate over files in sub-subfolder
                        for filename in sub_filenames:
                            # Check if file name ends with '_DataEntrySheet'
                            if filename.endswith('UnFormattedDataL2.csv'):
                                # Get full file path
                                file_path = os.path.join(sub_dirpath, filename)
                                # Add file path to list if not already in list
                                if file_path not in list_input:
                                    list_input.append(file_path)
            # Print the existing file paths and prompt the user to edit if desired
            print("Formatted L2 data sheets found:")
            for path in list_input:
                print(path)
            edit_csv = input("Run all tests listed? (y/n): ")
        if len(list_input) == 0:
            for dirpath, dirnames, filenames in os.walk(folder_path):
                # Iterate over subfolders in each subfolder
                for subdirname in dirnames:
                    sub_dirpath = os.path.join(dirpath, subdirname)
                    for sub_subdirname in os.listdir(sub_dirpath):
                        sub_subdirpath = os.path.join(sub_dirpath, sub_subdirname)
                        # Iterate over files in sub-sub-subfolder
                        for filename in os.listdir(sub_subdirpath):
                            # Check if file name ends with '_DataEntrySheet'
                            if filename.endswith('UnFormattedDataL2.csv'):
                                # Get full file path
                                file_path = os.path.join(sub_subdirpath, filename)
                                # Add file path to list if not already in list
                                if file_path not in list_input:
                                    list_input.append(file_path)
            print("Formatted L2 data sheets found:")
            for path in list_input:
                print(path)
            edit_csv = input("Run all tests listed? (y/n): ")
        # Write file paths to csv in main folder
        csv_file_path = os.path.join(folder_path, 'UnformattedDataL2FilePaths.csv')
        with open(csv_file_path, 'w', newline='') as csvfile:
            writer = csv.writer(csvfile)
            for file_path in list_input:
                writer.writerow([file_path])
        if edit_csv.lower() == 'n':
            input("Edit FormattedDataL2FilePaths.csv in main folder and save. Press enter when done.")
            # Clear the list of file paths
            list_input = []
            # Read in the updated file paths
            with open(csv_file_path, 'r', newline='') as csvfile:
                reader = csv.reader(csvfile)
                for row in reader:
                    list_input.append(row[0])

    # Setting up lists to record the files
    logs = []
    list_filename = []
    list_directory = []
    list_testname = []
    list_logname = []

    i = 0
    for x in list_input:
        inputpath = list_input[i]
        directory, filename = os.path.split(inputpath)
        datadirectory, testname = os.path.split(directory)
        logname = testname + '_log.txt'
        logpath = os.path.join(directory, logname)
        outputpath = os.path.join(directory, testname + '_FormattedData_L3.csv')
        testnum = x
        list_filename.append(filename)
        list_directory.append(directory)
        list_testname.append(testname)
        list_logname.append(logname)
        i = i + 1

else:
    folder_path, selected_paths = select_l2_files_gui()
    if not folder_path or not selected_paths:
        print("Selection cancelled. Exiting.")
        raise SystemExit(0)
    list_input = list(selected_paths)
    list_filename = []
    list_directory = []
    list_testname = []
    list_logname = []
    for inputpath in list_input:
        directory, filename = os.path.split(inputpath)
        datadirectory, testname = os.path.split(directory)
        logname = testname + '_log.txt'
        list_filename.append(filename)
        list_directory.append(directory)
        list_testname.append(testname)
        list_logname.append(logname)

logpath = os.path.join(folder_path, 'L3_log.txt')
#Run option menu to make output files for each test (Currently just energy calcs)

# list of function descriptions in order:
funs = ['compare all outputs',
        'compare all outputs, multi-pair',
        'create custom boxplot',
        'create multiple boxplots at once',
        'create custom bar chart',
        'create multiple barcharts at once',
        'create custom scatter plot',
        'create multiple scatter plots at once',
        'create subplots of scatter plots',
        'create custom comparison table',
        'create formatted custom comparison table',
        'create formatted custom comparison table of pairs',
        'create/update LaTeX comparison report',
        'export/update Executive Summary LaTeX report']

donelist = [''] * len(funs)  # initialize a list that indicates which data processing steps have been done


# this function updates the donelist when a data processing step is completed
# Allows for steps to be skipped if files from previous steps already exist
# To do: currently if files do no exist from skipped steps there is just error. Make user friendly to prompt for missing files
# Create optional steps and allow for optional steps to be skipped (Optional: adjust calibrations and response time: 3,4)
def updatedonelist(donelist, var):
    index = int(var) - 1
    donelist[index] = '(done)'  # mark the completed step as 'done'
    for num, item in enumerate(donelist):  # mark the remaining steps as 'not done'
        if num < index:
            if item == '':
                donelist[num] = '(pass)'
        if num > index:
            donelist[num] = ''
    return donelist

def updatedonelisterror(donelist,var):
    index=int(var)-1
    donelist[index]='(error)'    #mark the completed step as 'done'
    for num,item in enumerate(donelist):    #mark the remaining steps as 'not done'
        if num < index:
            if item == '':
                donelist[num] = '(pass)'
        if num > index:
            donelist[num]=''
    return donelist

line = '\nLEMSDataCruncher_ISO_v0.0\n'
print(line)
logs.append(line)

var = 'unicorn'
#print(list_testname)
while var != 'exit':
    print('')
    print('----------------------------------------------------')
    #print('testname = ' + testname)
    print('Data processing steps:')

    print('')
    for num, fun in enumerate(funs):  # print the list of data processing steps
        print(donelist[num] + str(num + 1) + ' : ' + fun)
    print('exit : exit program')
    print('')
    var = input("Enter menu option: ")


    if var == '1': #Compare all outputs
        print('')
        outputpath = os.path.join(folder_path, 'FormattedDataL3.csv')
        try:
            LEMS_FormatData_L3(list_input, outputpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called fuctions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)
    if var == '2': #Compare all outputs, multi-pair
        print('')
        outputpath = os.path.join(folder_path, 'PairsFormattedDataL3.csv')
        pair_inputs = os.path.join(folder_path, 'PairsUnformattedDataL2FilePaths.csv')
        try:
            LEMS_FormatData_L3Pairs(pair_inputs, outputpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called functions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '3': #create boxplots
        print('')
        savefigpath = os.path.join(folder_path, 'L3BoxPlot')
        try:
            LEMS_boxplots(list_input, savefigpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called fuctions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '4': #create multiple box plots
        print('')
        savefigpath = os.path.join(folder_path, 'L3ScatterPlot')
        parameterpath = os.path.join(folder_path, 'PlotSelection.csv')
        try:
            LEMS_multiboxplots(list_input, parameterpath, savefigpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called fuctions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '5': #create barchart
        print('')
        savefigpath = os.path.join(folder_path, 'L3BarChart')
        try:
            LEMS_barcharts(list_input, savefigpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called fuctions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '6': #create multiple bar charts
        print('')
        savefigpath = os.path.join(folder_path, 'L3ScatterPlot')
        parameterpath = os.path.join(folder_path, 'PlotSelection.csv')
        try:
            LEMS_multibarcharts(list_input, parameterpath, savefigpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called fuctions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '7': #create scatter plot
        print('')
        savefigpath = os.path.join(folder_path, 'L3ScatterPlot')
        try:
            LEMS_scatterplots(list_input, savefigpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called fuctions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '8': #create subplots scatter plots
        print('')
        savefigpath = os.path.join(folder_path, 'L3ScatterPlot')
        parameterpath = os.path.join(folder_path, 'PlotSelection.csv')

        try:
            LEMS_multiscaterplots(list_input, parameterpath, savefigpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called fuctions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '9': #create multiple scatter plots
        print('')
        savefigpath = os.path.join(folder_path, 'L3SubplotScatterPlot.png')
        parameterpath = os.path.join(folder_path, 'SubplotSelection.csv')

        try:
            LEMS_subplotscatterplot(list_input, parameterpath, savefigpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called functions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '10': #create custom comparison table
        print('')
        inputpath = list_input
        outputpath = os.path.join(folder_path, 'CustomCutTable_L3.csv')
        outputexcel = os.path.join(folder_path, 'CustomCutTable_L3.xlsx')
        csvpath = os.path.join(folder_path, 'CutTableParameters_L3.csv')
        write = 1
        try:
            LEMS_CSVFormatted_L3(inputpath, outputpath, outputexcel, csvpath, logpath, write)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called functions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '11': #create custom comparison table, formatted
        print('')
        inputpath = os.path.join(folder_path, 'FormattedDataL3.csv')
        outputpath = os.path.join(folder_path, 'FormattedCustomCutTable_L3.csv')
        outputexcel = os.path.join(folder_path, 'FormattedCustomCutTable_L3.xlsx')
        csvpath = os.path.join(folder_path, 'FormattedCutTableL3_template_md.xlsx')
        try:
            LEMS_CustomFormatted_L3(inputpath, outputpath, outputexcel, csvpath, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called functions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '12': #create custom comparison table of pairs, formatted
        print('')
        inputpath = os.path.join(folder_path, 'PairsFormattedDataL3.csv')
        outputpath = os.path.join(folder_path, 'FormattedCustomCutTable_L3Pairs.csv')
        outputexcel = os.path.join(folder_path, 'FormattedCustomCutTable_L3Pairs.xlsx')
        template = os.path.join(folder_path, 'FormattedCutTableL3Pairs_template.xlsx')
        try:
            LEMS_CustomFormatted_L3Pairs(inputpath, outputpath, outputexcel, template, logpath)
            updatedonelist(donelist, var)
            line = '\nstep ' + var + ' done, back to main menu'
            print(line)
            logs.append(line)
        except Exception as e:  # If error in called functions, return error but don't quit
            line = 'Error: ' + str(e)
            print(line)
            traceback.print_exception(type(e), e, e.__traceback__)  # Print error message with line number)
            logs.append(line)
            updatedonelisterror(donelist, var)

    elif var == '13': #create/update LaTeX comparison report
        print('')
        script_dir = os.path.dirname(os.path.abspath(__file__))
        latex_dir = os.path.join(script_dir, 'report_template_latex')
        comp_script = os.path.join(latex_dir, 'import_comparison_report.py')

        def _pick_file_or_prompt(title, initialdir, filetypes, prompt_text):
            if inputmode != 'cli':
                try:
                    import tkinter as tk
                    from tkinter import filedialog
                    _tk_root = tk.Tk()
                    _tk_root.withdraw()
                    picked = filedialog.askopenfilename(title=title, initialdir=initialdir, filetypes=filetypes) or ''
                    _tk_root.destroy()
                    return picked
                except Exception:
                    pass
            return input(prompt_text).strip().strip('"').strip("'")

        def _pick_dir_or_prompt(title, initialdir, prompt_text):
            if inputmode != 'cli':
                try:
                    import tkinter as tk
                    from tkinter import filedialog
                    _tk_root = tk.Tk()
                    _tk_root.withdraw()
                    picked = filedialog.askdirectory(title=title, initialdir=initialdir) or ''
                    _tk_root.destroy()
                    return picked
                except Exception:
                    pass
            return input(prompt_text).strip().strip('"').strip("'")

        available_templates = []
        if os.path.isdir(latex_dir):
            tex_files = [
                os.path.join(latex_dir, f)
                for f in os.listdir(latex_dir)
                if f.lower().endswith('.tex')
                and 'comparison' in f.lower()
                and 'exec_summary' not in f.lower()
                and os.path.isfile(os.path.join(latex_dir, f))
            ]
            default_tmpl = os.path.join(latex_dir, 'report_template_comparison.tex')
            tex_files.sort(key=lambda p: (0 if os.path.normcase(p) == os.path.normcase(default_tmpl) else 1, os.path.basename(p).lower()))
            available_templates = tex_files

        if not os.path.isfile(comp_script) or not available_templates:
            line = 'Comparison LaTeX report script or templates not found in ' + latex_dir
            print(line)
            logs.append(line)
            updatedonelisterror(donelist, var)
        else:
            # Resolve Stove A (baseline) and Stove B (comparison)
            stove_a_path = ''
            stove_b_path = ''
            if len(list_directory) == 2:
                stove_a_path, stove_b_path = list_directory[0], list_directory[1]
                print('Selected stoves:')
                print('  A (baseline)  : ' + os.path.basename(stove_a_path) + ' (' + stove_a_path + ')')
                print('  B (comparison): ' + os.path.basename(stove_b_path) + ' (' + stove_b_path + ')')
                swap = input('Swap Stove A and Stove B? (y/n) [n]: ').strip().lower()
                if swap in ('y', 'yes'):
                    stove_a_path, stove_b_path = stove_b_path, stove_a_path
            elif len(list_directory) > 2:
                print('Available stove folders:')
                for idx, d in enumerate(list_directory, 1):
                    print(f'  {idx} : {os.path.basename(d)} ({d})')
                idx_a = input('Select Stove A (baseline) number [1]: ').strip() or '1'
                idx_b = input('Select Stove B (comparison) number [2]: ').strip() or '2'
                if idx_a.isdigit() and idx_b.isdigit() and 1 <= int(idx_a) <= len(list_directory) and 1 <= int(idx_b) <= len(list_directory):
                    stove_a_path = list_directory[int(idx_a) - 1]
                    stove_b_path = list_directory[int(idx_b) - 1]
            else:
                stove_a_path = _pick_dir_or_prompt('Select Stove A folder', folder_path, 'Enter Stove A folder or ISOReport.xlsx path: ')
                stove_b_path = _pick_dir_or_prompt('Select Stove B folder', folder_path, 'Enter Stove B folder or ISOReport.xlsx path: ')

            def _ensure_iso_report(stove_path, label):
                if not stove_path:
                    return ''
                if os.path.isfile(stove_path):
                    return stove_path
                cand = os.path.join(stove_path, 'ISOReport.xlsx')
                if os.path.isfile(cand):
                    return stove_path
                print(f'ISOReport.xlsx not found in {stove_path}.')
                picked = _pick_file_or_prompt(
                    f'Select ISOReport.xlsx for {label}',
                    stove_path if os.path.isdir(stove_path) else folder_path,
                    [('Excel files', '*.xlsx'), ('All files', '*.*')],
                    f'Enter path to ISOReport.xlsx for {label}: ',
                )
                return picked

            stove_a_path = _ensure_iso_report(stove_a_path, 'Stove A')
            stove_b_path = _ensure_iso_report(stove_b_path, 'Stove B')

            if not stove_a_path or not stove_b_path:
                line = 'Cancelled: both Stove A and Stove B ISOReport.xlsx files are required.'
                print(line)
                logs.append(line)
                updatedonelisterror(donelist, var)
            else:
                existing_tex_candidates = []
                if os.path.isdir(folder_path):
                    for entry in os.listdir(folder_path):
                        if not entry.lower().endswith('.tex') or 'exec_summary' in entry.lower():
                            continue
                        candidate = os.path.join(folder_path, entry)
                        if os.path.isfile(candidate):
                            try:
                                with open(candidate, 'r', encoding='utf-8', errors='replace') as tf:
                                    txt = tf.read()
                                    if (
                                        '% === EXEC_SUMMARY_DOCUMENT ===' not in txt
                                        and ('% === BEGIN AUTO: EXEC_COMPARISON_TABLE ===' in txt or '% === BEGIN AUTO: COMPARISON_TABLE ===' in txt)
                                    ):
                                        existing_tex_candidates.append(candidate)
                            except OSError:
                                pass
                existing_tex = max(existing_tex_candidates, key=lambda p: os.path.getmtime(p)) if existing_tex_candidates else None

                use_existing = False
                if existing_tex is not None:
                    print('Existing comparison LaTeX report found: ' + os.path.basename(existing_tex))
                    ans = input('Update existing report keeping manual edits? (y/n) [y]: ').strip().lower()
                    use_existing = ans in ('', 'y', 'yes')

                selected_template = available_templates[0]
                template_error = False
                client = ''
                img_a = ''
                img_b = ''
                tables_dir = ''
                plots_dir = ''
                plots_per_row = '2'

                if not use_existing:
                    print('Available comparison LaTeX templates:')
                    for idx, tmpl_path in enumerate(available_templates, 1):
                        suffix = ' (default)' if idx == 1 else ''
                        print(f'  {idx} : {os.path.basename(tmpl_path)}{suffix}')
                    print('  c : choose a custom .tex template file')
                    tmpl_choice = input('Select template [1]: ').strip()
                    if tmpl_choice == '':
                        selected_template = available_templates[0]
                    elif tmpl_choice.lower() == 'c':
                        custom_path = _pick_file_or_prompt(
                            'Select LaTeX comparison template (.tex)',
                            latex_dir,
                            [('LaTeX files', '*.tex'), ('All files', '*.*')],
                            'Enter path to custom .tex template: ',
                        )
                        if custom_path and os.path.isfile(custom_path):
                            selected_template = custom_path
                        else:
                            print('Custom LaTeX template not selected or not found.')
                            updatedonelisterror(donelist, var)
                            template_error = True
                    elif tmpl_choice.isdigit() and 1 <= int(tmpl_choice) <= len(available_templates):
                        selected_template = available_templates[int(tmpl_choice) - 1]
                    else:
                        print('Invalid selection; defaulting to ' + os.path.basename(selected_template))

                if not template_error:
                    if not use_existing:
                        client = input('Enter client name (press Enter to leave default): ').strip()
                        pick_imgs = input('Select Stove A / B cover photos now? (y/n) [n]: ').strip().lower()
                        if pick_imgs in ('y', 'yes'):
                            img_a = _pick_file_or_prompt(
                                'Select Stove A photo',
                                os.path.dirname(stove_a_path) if os.path.isfile(stove_a_path) else stove_a_path,
                                [('Images', '*.jpg *.jpeg *.png'), ('All files', '*.*')],
                                'Enter path to Stove A image (Enter to skip): ',
                            )
                            img_b = _pick_file_or_prompt(
                                'Select Stove B photo',
                                os.path.dirname(stove_b_path) if os.path.isfile(stove_b_path) else stove_b_path,
                                [('Images', '*.jpg *.jpeg *.png'), ('All files', '*.*')],
                                'Enter path to Stove B image (Enter to skip): ',
                            )

                    default_tables_dir = os.path.join(folder_path, 'comparison tables')
                    tables_prompt = f'Comparison tables folder [{default_tables_dir if os.path.isdir(default_tables_dir) else "auto-detect"}]: '
                    tables_ans = input(tables_prompt).strip().strip('"').strip("'")
                    if tables_ans:
                        tables_dir = tables_ans

                    default_plots_dir = os.path.join(folder_path, 'comparison plots')
                    plots_prompt = f'Comparison plots folder [{default_plots_dir if os.path.isdir(default_plots_dir) else "auto-detect"}]: '
                    plots_ans = input(plots_prompt).strip().strip('"').strip("'")
                    if plots_ans:
                        plots_dir = plots_ans

                    ppr_ans = input('Comparison plots per row (1 or 2) [2]: ').strip()
                    if ppr_ans in ('1', '2'):
                        plots_per_row = ppr_ans

                    has_pdflatex = shutil.which('pdflatex') is not None
                    compile_pdf = False
                    if has_pdflatex:
                        compile_ans = input('Compile LaTeX report to PDF with pdflatex? (y/n) [y]: ').strip().lower()
                        compile_pdf = compile_ans in ('', 'y', 'yes')
                    else:
                        print('pdflatex not found on PATH; generating .tex file only.')

                    cmd = [
                        sys.executable,
                        comp_script,
                        folder_path,
                        '--stove-a', stove_a_path,
                        '--stove-b', stove_b_path,
                        '--template', selected_template,
                        '--plots-per-row', plots_per_row,
                        '--sync-l2-images', 'ask',
                    ]
                    if use_existing:
                        cmd.append('--update-existing')
                    elif client:
                        cmd.extend(['--client', client])
                    if img_a:
                        cmd.extend(['--stove-image-a', img_a])
                    if img_b:
                        cmd.extend(['--stove-image-b', img_b])
                    if tables_dir:
                        cmd.extend(['--tables-dir', tables_dir])
                    if plots_dir:
                        cmd.extend(['--plots-dir', plots_dir])
                    if compile_pdf:
                        cmd.append('--compile')

                    try:
                        proc = subprocess.run(cmd)
                        if proc.returncode == 0:
                            updatedonelist(donelist, var)
                            line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
                            print(line)
                            logs.append(line)
                        else:
                            line = 'Error: Comparison LaTeX report script exited with code ' + str(proc.returncode)
                            print(line)
                            logs.append(line)
                            updatedonelisterror(donelist, var)
                    except Exception as e:
                        line = 'Error: ' + str(e)
                        print(line)
                        traceback.print_exception(type(e), e, e.__traceback__)
                        logs.append(line)
                        updatedonelisterror(donelist, var)

    elif var == '14': #export/update Executive Summary LaTeX report
        print('')
        script_dir = os.path.dirname(os.path.abspath(__file__))
        export_script = os.path.join(script_dir, 'report_template_latex', 'export_exec_summary.py')
        if not os.path.isfile(export_script):
            line = 'Executive Summary export script not found: ' + export_script
            print(line)
            logs.append(line)
            updatedonelisterror(donelist, var)
        else:
            full_tex_candidates = []
            if os.path.isdir(folder_path):
                for entry in os.listdir(folder_path):
                    if not entry.lower().endswith('.tex') or 'exec_summary' in entry.lower():
                        continue
                    candidate = os.path.join(folder_path, entry)
                    if os.path.isfile(candidate):
                        try:
                            with open(candidate, 'r', encoding='utf-8', errors='replace') as tf:
                                txt = tf.read()
                                if (
                                    '% === EXEC_SUMMARY_DOCUMENT ===' not in txt
                                    and ('% === BEGIN AUTO: EXEC_COMPARISON_TABLE ===' in txt or '% === BEGIN AUTO: COMPARISON_TABLE ===' in txt)
                                ):
                                    full_tex_candidates.append(candidate)
                        except OSError:
                            pass
            full_tex_candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)

            if not full_tex_candidates:
                line = 'No full comparison LaTeX report found in ' + folder_path + '. Run step 13 first.'
                print(line)
                logs.append(line)
                updatedonelisterror(donelist, var)
            else:
                selected_full_tex = full_tex_candidates[0]
                if len(full_tex_candidates) > 1:
                    print('Available full comparison LaTeX reports:')
                    for idx, cand in enumerate(full_tex_candidates, 1):
                        suffix = ' (newest)' if idx == 1 else ''
                        print(f'  {idx} : {os.path.basename(cand)}{suffix}')
                    choice = input('Select report [1]: ').strip()
                    if choice.isdigit() and 1 <= int(choice) <= len(full_tex_candidates):
                        selected_full_tex = full_tex_candidates[int(choice) - 1]
                else:
                    print('Source full report: ' + os.path.basename(selected_full_tex))

                has_pdflatex = shutil.which('pdflatex') is not None
                compile_pdf = False
                if has_pdflatex:
                    compile_ans = input('Compile Executive Summary PDF with pdflatex if updated? (y/n) [y]: ').strip().lower()
                    compile_pdf = compile_ans in ('', 'y', 'yes')
                else:
                    line = 'pdflatex not found on PATH; generating .tex file only.'
                    print(line)
                    logs.append(line)

                cmd = [sys.executable, export_script, selected_full_tex, '--sync-mode', 'ask']
                if compile_pdf:
                    cmd.append('--compile')
                try:
                    proc = subprocess.run(cmd)
                    if proc.returncode == 0:
                        updatedonelist(donelist, var)
                        line = '\nstep ' + var + ': ' + funs[int(var) - 1] + ' done, back to main menu'
                        print(line)
                        logs.append(line)
                    else:
                        line = 'Error: Executive Summary export script exited with code ' + str(proc.returncode)
                        print(line)
                        logs.append(line)
                        updatedonelisterror(donelist, var)
                except Exception as e:
                    line = 'Error: ' + str(e)
                    print(line)
                    traceback.print_exception(type(e), e, e.__traceback__)
                    logs.append(line)
                    updatedonelisterror(donelist, var)
