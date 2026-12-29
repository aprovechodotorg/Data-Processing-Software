#!/usr/bin/env python3
"""Export and sync a standalone Executive Summary LaTeX/PDF report from a full L2 or L3 report.

The full report .tex file is the single source of truth for:
  - AUTO: METADATA
  - titlepage block
  - AUTO: SUMMARY_TABLE (for L2 single-stove reports)
  - Executive Summary body (from \\section*{Executive Summary} up to the next \\section)

The generated <full_report_stem>_exec_summary.tex omits the Table of Contents and
List of acronyms, removes the L3 full-report cross-reference sentence, and stores
SHA-256 hashes so subsequent runs skip redundant rebuilds and warn before
overwriting local manual edits to the Executive Summary file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from import_iso_report import (
    atomic_copy_file,
    atomic_write_text,
    compile_tex_isolated,
    extract_marker_block,
    replace_marker_block,
)

EXEC_SUMMARY_MARKER = "% === EXEC_SUMMARY_DOCUMENT ==="
SOURCE_HASH_RE = re.compile(
    r"^% === SOURCE_SUMMARY_SHA256: ([0-9a-fA-F]+|UNINITIALIZED) ===$",
    re.MULTILINE,
)
RENDERED_HASH_RE = re.compile(
    r"^% === RENDERED_SUMMARY_SHA256: ([0-9a-fA-F]+|UNINITIALIZED) ===$",
    re.MULTILINE,
)

_TITLEPAGE_RE = re.compile(
    r"(?:\\hypersetup\{pageanchor=false\}\s*)?"
    r"\\begin\{titlepage\}.*?\\end\{titlepage\}"
    r"(?:\s*\\hypersetup\{pageanchor=true\})?"
    r"(?:\s*\\pagenumbering\{arabic\})?",
    flags=re.DOTALL,
)

_EXEC_SUMMARY_SECTION_RE = re.compile(
    r"(\\section\*\{Executive Summary\}.*?)(?=\n[ \t]*\\section\*?\{|\Z)",
    flags=re.DOTALL,
)

_L3_XREF_SENTENCE_RE = re.compile(
    r"[ \t]*Full phase-by-phase ISO tables are presented in Section~\\ref\{sec:individual-results\},\s*"
    r"and detailed comparative metrics and plots are presented in Section~\\ref\{sec:comparison\}\."
)

_ADDCONTENTSLINE_RE = re.compile(
    r"^[ \t]*\\addcontentsline\{toc\}\{section\}\{Executive Summary\}[ \t]*\r?\n?",
    flags=re.MULTILINE,
)

_INCLUDEGRAPHICS_RE = re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}")
_REF_RE = re.compile(r"\\(?:page)?ref\{([^}]+)\}")
_LABEL_RE = re.compile(r"\\label\{([^}]+)\}")
_SUMMARY_TABLE_CALL_RE = re.compile(r"\\SummaryResultsTable\{[^{}]*\}\{([^}]+)\}")


def is_exec_summary_tex(path: Path, text: str | None = None) -> bool:
    """Return True if path represents a standalone Executive Summary document or template."""
    if "exec_summary" in path.name.lower():
        return True
    if text is None:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
    return EXEC_SUMMARY_MARKER in text


def detect_report_kind(full_tex: str) -> str:
    """Return 'comparison' for L3 two-stove reports or 'single' for L2 reports."""
    if (
        "% === BEGIN AUTO: EXEC_COMPARISON_TABLE ===" in full_tex
        or r"\newcommand{\StoveNameA}" in full_tex
    ):
        return "comparison"
    return "single"


def find_full_report_tex(target_dir: Path, kind: str | None = None) -> Path | None:
    """Locate the most recently modified full report .tex file in target_dir."""
    if not target_dir.is_dir():
        return None
    candidates: list[Path] = []
    for p in target_dir.glob("*.tex"):
        if not p.is_file() or "exec_summary" in p.name.lower():
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if EXEC_SUMMARY_MARKER in txt or "% === BEGIN AUTO:" not in txt:
            continue
        if kind == "comparison":
            if (
                "% === BEGIN AUTO: EXEC_COMPARISON_TABLE ===" not in txt
                and "% === BEGIN AUTO: COMPARISON_TABLE ===" not in txt
            ):
                continue
        elif kind == "single":
            if (
                "% === BEGIN AUTO: EXEC_COMPARISON_TABLE ===" in txt
                or "% === BEGIN AUTO: COMPARISON_TABLE ===" in txt
            ):
                continue
        candidates.append(p)
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _strip_trailing_section_banners(body: str) -> str:
    """Remove trailing LaTeX divider comments (e.g., '% Main Body' banner) and blank lines."""
    lines = body.splitlines()
    while lines:
        stripped = lines[-1].strip()
        if not stripped or stripped.startswith("%"):
            lines.pop()
        else:
            break
    return "\n".join(lines).rstrip()


def _normalize_title_page(raw_title: str) -> str:
    """Ensure pageanchor / pagenumbering wrappers exist around the titlepage environment."""
    text = raw_title.strip()
    if r"\hypersetup{pageanchor=false}" not in text:
        text = "\\hypersetup{pageanchor=false}\n" + text
    if r"\hypersetup{pageanchor=true}" not in text:
        text = text + "\n\\hypersetup{pageanchor=true}"
    if r"\pagenumbering{arabic}" not in text:
        text = text + "\n\\pagenumbering{arabic}"
    return text


def _warn_dangling_refs(title_page: str, exec_summary_body: str) -> None:
    """Warn if any \\ref or \\pageref targets a label missing from the standalone summary."""
    combined = f"{title_page}\n{exec_summary_body}"
    defined_labels = set(_LABEL_RE.findall(combined))
    for match in _SUMMARY_TABLE_CALL_RE.finditer(combined):
        defined_labels.add(match.group(1).strip())
    referenced_labels = _REF_RE.findall(combined)
    dangling = sorted({lbl.strip() for lbl in referenced_labels if lbl.strip() not in defined_labels})
    if dangling:
        print(
            "[WARNING] Reference(s) in Executive Summary point to sections outside the summary "
            "and may render as '??': " + ", ".join(dangling),
            file=sys.stderr,
        )


def extract_full_report_summary(full_tex: str, kind: str) -> dict[str, str]:
    """Extract METADATA, titlepage, SUMMARY_TABLE (L2), and Executive Summary body."""
    metadata = extract_marker_block(full_tex, "METADATA")
    if metadata is None:
        raise ValueError("Full report is missing '% === BEGIN AUTO: METADATA ===' block.")

    tp_match = _TITLEPAGE_RE.search(full_tex)
    if not tp_match:
        raise ValueError("Full report is missing '\\begin{titlepage}...\\end{titlepage}'.")
    title_page = _normalize_title_page(tp_match.group(0))

    summary_table = ""
    if kind == "single":
        st_block = extract_marker_block(full_tex, "SUMMARY_TABLE")
        if st_block is None:
            raise ValueError("L2 full report is missing '% === BEGIN AUTO: SUMMARY_TABLE ===' block.")
        summary_table = st_block

    sec_match = _EXEC_SUMMARY_SECTION_RE.search(full_tex)
    if not sec_match:
        raise ValueError("Full report is missing '\\section*{Executive Summary}'.")

    body = _strip_trailing_section_banners(sec_match.group(1))
    body = _ADDCONTENTSLINE_RE.sub("", body)
    if kind == "comparison":
        body = _L3_XREF_SENTENCE_RE.sub("", body)
        body = re.sub(r"[ \t]+(?=\r?\n)", "", body)
        body = re.sub(r"[ \t]+\Z", "", body)
    body = body.strip()

    _warn_dangling_refs(title_page, body)

    return {
        "kind": kind,
        "metadata": metadata,
        "title_page": title_page,
        "summary_table": summary_table,
        "exec_summary_body": body,
    }


def hash_cover_images(metadata: str, title_page: str, base_dir: Path) -> str:
    """Compute a deterministic SHA-256 across referenced cover image files."""
    combined = f"{metadata}\n{title_page}"
    img_paths = sorted({m.strip() for m in _INCLUDEGRAPHICS_RE.findall(combined) if m.strip()})
    hasher = hashlib.sha256()
    for rel in img_paths:
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        img_file = (base_dir / rel).resolve()
        if img_file.is_file():
            hasher.update(img_file.read_bytes())
        else:
            hasher.update(b"<MISSING>")
        hasher.update(b"\0")
    return hasher.hexdigest()


def compute_source_hash(extracted: dict[str, str], cover_img_hash: str) -> str:
    """Compute a deterministic SHA-256 over the extracted Executive Summary payload."""
    payload = json.dumps(
        {
            "kind": extracted["kind"],
            "metadata": extracted["metadata"],
            "title_page": extracted["title_page"],
            "summary_table": extracted["summary_table"],
            "exec_summary_body": extracted["exec_summary_body"],
            "cover_img_hash": cover_img_hash,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_rendered_hash(tex_text: str) -> str:
    """Hash a generated Executive Summary .tex excluding its two SHA-256 header lines."""
    normalized = SOURCE_HASH_RE.sub("% === SOURCE_SUMMARY_SHA256: <IGNORED> ===", tex_text)
    normalized = RENDERED_HASH_RE.sub("% === RENDERED_SUMMARY_SHA256: <IGNORED> ===", normalized)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _stamp_hashes(tex_text: str, source_hash: str) -> str:
    """Insert/update SOURCE_SUMMARY_SHA256 and RENDERED_SUMMARY_SHA256 comments."""
    stamped = SOURCE_HASH_RE.sub(
        f"% === SOURCE_SUMMARY_SHA256: {source_hash} ===",
        tex_text,
        count=1,
    )
    rendered_hash = compute_rendered_hash(stamped)
    stamped = RENDERED_HASH_RE.sub(
        f"% === RENDERED_SUMMARY_SHA256: {rendered_hash} ===",
        stamped,
        count=1,
    )
    return stamped


def describe_changes(existing_tex: str, extracted: dict[str, str], kind: str) -> list[str]:
    """Identify which sections changed between existing_tex and extracted payload."""
    changed: list[str] = []
    if extract_marker_block(existing_tex, "METADATA") != extracted["metadata"]:
        changed.append("metadata")
    if extract_marker_block(existing_tex, "TITLE_PAGE") != extracted["title_page"]:
        changed.append("title page")
    if kind == "single":
        if extract_marker_block(existing_tex, "SUMMARY_TABLE") != extracted["summary_table"]:
            changed.append("summary table")
    if extract_marker_block(existing_tex, "EXEC_SUMMARY_BODY") != extracted["exec_summary_body"]:
        changed.append("Executive Summary text/table")
    if not changed:
        changed.append("cover image(s)")
    return changed


def build_summary_tex(template_text: str, extracted: dict[str, str], source_hash: str) -> str:
    """Populate an Executive Summary template with extracted content and stamp hashes."""
    out = replace_marker_block(template_text, "METADATA", extracted["metadata"])
    if extracted["kind"] == "single":
        out = replace_marker_block(out, "SUMMARY_TABLE", extracted["summary_table"])
    out = replace_marker_block(out, "TITLE_PAGE", extracted["title_page"])
    out = replace_marker_block(out, "EXEC_SUMMARY_BODY", extracted["exec_summary_body"])
    return _stamp_hashes(out, source_hash)


def _ensure_logo_figure(fig_dir: Path) -> None:
    """Copy default Aprovecho cover logo into fig_dir if not already present."""
    src_logo = SCRIPT_DIR / "figures" / "logo_aprovecho.jpg"
    dst_logo = fig_dir / "logo_aprovecho.jpg"
    if not dst_logo.is_file() and src_logo.is_file():
        fig_dir.mkdir(parents=True, exist_ok=True)
        atomic_copy_file(src_logo, dst_logo)


def _pdf_is_stale(output_tex: Path, output_pdf: Path) -> bool:
    if not output_pdf.is_file():
        return True
    return output_tex.stat().st_mtime > output_pdf.stat().st_mtime


def _resolve_input_tex(target: Path, kind: str | None = None) -> Path:
    resolved = target.resolve()
    if resolved.is_file():
        return resolved
    if resolved.is_dir():
        found = find_full_report_tex(resolved, kind=kind)
        if found is None:
            raise FileNotFoundError(f"No full LaTeX report (.tex) found in {resolved}.")
        return found
    raise FileNotFoundError(f"Path not found: {resolved}")


def export_exec_summary(
    full_tex_path: Path,
    *,
    output_tex: Path | None = None,
    template_path: Path | None = None,
    compile_pdf: bool = False,
    force: bool = False,
    sync_mode: str = "ask",
) -> int:
    """Export or sync a standalone Executive Summary .tex (and optionally .pdf)."""
    full_tex_path = full_tex_path.resolve()
    if not full_tex_path.is_file():
        print(f"Error: Full report .tex not found: {full_tex_path}", file=sys.stderr)
        return 1

    full_tex = full_tex_path.read_text(encoding="utf-8", errors="replace")
    if EXEC_SUMMARY_MARKER in full_tex:
        print(
            f"Error: {full_tex_path.name} is already an Executive Summary document, not a full report.",
            file=sys.stderr,
        )
        return 1

    kind = detect_report_kind(full_tex)
    output_dir = output_tex.resolve().parent if output_tex else full_tex_path.parent
    out_tex = output_tex.resolve() if output_tex else (output_dir / f"{full_tex_path.stem}_exec_summary.tex")
    out_pdf = out_tex.with_suffix(".pdf")
    fig_dir = output_dir / "figures"

    if template_path is not None:
        tmpl_path = template_path.resolve()
    elif kind == "comparison":
        tmpl_path = SCRIPT_DIR / "report_template_comparison_exec_summary.tex"
    else:
        tmpl_path = SCRIPT_DIR / "report_template_exec_summary.tex"

    if not tmpl_path.is_file():
        print(f"Error: Executive Summary template not found: {tmpl_path}", file=sys.stderr)
        return 1

    try:
        extracted = extract_full_report_summary(full_tex, kind)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    cover_img_hash = hash_cover_images(extracted["metadata"], extracted["title_page"], full_tex_path.parent)
    source_hash = compute_source_hash(extracted, cover_img_hash)
    template_text = tmpl_path.read_text(encoding="utf-8", errors="replace")

    _ensure_logo_figure(fig_dir)

    if not out_tex.is_file():
        rendered = build_summary_tex(template_text, extracted, source_hash)
        out_tex.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(out_tex, rendered)
        print(f"Created Executive Summary: {out_tex}")
        if compile_pdf:
            return compile_tex_isolated(out_tex, fig_dir, output_dir)
        return 0

    existing_text = out_tex.read_text(encoding="utf-8", errors="replace")
    prev_source_match = SOURCE_HASH_RE.search(existing_text)
    prev_rendered_match = RENDERED_HASH_RE.search(existing_text)
    prev_source_hash = prev_source_match.group(1) if prev_source_match else None
    prev_rendered_hash = prev_rendered_match.group(1) if prev_rendered_match else None
    current_rendered_hash = compute_rendered_hash(existing_text)

    source_changed = force or (prev_source_hash != source_hash)
    local_edits = (
        prev_rendered_hash not in (None, "UNINITIALIZED")
        and current_rendered_hash != prev_rendered_hash
    )

    if not source_changed:
        if local_edits:
            print(
                f"[INFO] Full report Executive Summary unchanged; preserving manual edits in {out_tex.name}."
            )
            if compile_pdf and _pdf_is_stale(out_tex, out_pdf):
                print("[INFO] Compiling missing/stale Executive Summary PDF.")
                return compile_tex_isolated(out_tex, fig_dir, output_dir)
            print("[INFO] Executive Summary PDF is already up to date.")
        else:
            if compile_pdf and _pdf_is_stale(out_tex, out_pdf):
                print("[INFO] Executive Summary .tex is up to date; compiling missing/stale PDF.")
                return compile_tex_isolated(out_tex, fig_dir, output_dir)
            print(
                f"[INFO] Executive Summary is already up to date — no changes detected in {full_tex_path.name}."
            )
        return 0

    changed_parts = describe_changes(existing_text, extracted, kind)
    print(f"[INFO] Changes detected in {full_tex_path.name}: {', '.join(changed_parts)}.")

    if local_edits and not force:
        if sync_mode == "no":
            print(
                f"[INFO] Local edits detected in {out_tex.name}; keeping local file (--sync-mode no)."
            )
            return 0
        if sync_mode == "ask":
            if sys.stdin.isatty():
                ans = input(
                    f"Warning: {out_tex.name} has local edits. "
                    f"Overwrite with updates from {full_tex_path.name}? (y/n) [y]: "
                ).strip().lower()
                if ans in ("n", "no"):
                    print(f"[INFO] Keeping local edits in {out_tex.name}.")
                    return 0
            else:
                print(
                    f"[INFO] Local edits detected in {out_tex.name} (non-interactive mode); "
                    "keeping local file (pass --sync-mode yes or --force to overwrite)."
                )
                return 0

    rendered = build_summary_tex(template_text, extracted, source_hash)
    atomic_write_text(out_tex, rendered)
    print(f"Updated Executive Summary: {out_tex}")
    if compile_pdf:
        return compile_tex_isolated(out_tex, fig_dir, output_dir)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export/sync a standalone Executive Summary .tex/.pdf from a full L2 or L3 report."
    )
    parser.add_argument(
        "full_report",
        type=Path,
        help="Path to the full report .tex file, or a folder containing one.",
    )
    parser.add_argument(
        "--output-tex",
        type=Path,
        default=None,
        help="Destination path for the Executive Summary .tex (default: <full_stem>_exec_summary.tex).",
    )
    parser.add_argument(
        "--template",
        type=Path,
        default=None,
        help="Optional override path for the Executive Summary .tex template.",
    )
    parser.add_argument(
        "--compile",
        action="store_true",
        help="Compile the Executive Summary .tex with pdflatex (3 isolated passes).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force rewriting and recompiling even if no changes are detected or local edits exist.",
    )
    parser.add_argument(
        "--sync-mode",
        choices=("ask", "yes", "no"),
        default="ask",
        help="How to handle conflicts when both the full report and *_exec_summary.tex changed.",
    )
    args = parser.parse_args()

    try:
        full_tex_path = _resolve_input_tex(args.full_report)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return export_exec_summary(
        full_tex_path,
        output_tex=args.output_tex,
        template_path=args.template,
        compile_pdf=args.compile,
        force=args.force,
        sync_mode=args.sync_mode,
    )


if __name__ == "__main__":
    raise SystemExit(main())
