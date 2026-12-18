# Helper for Level 2 file selection across LEMS tools
import os
import csv
import tkinter as tk
from tkinter import filedialog, messagebox


def find_l2_files(folder_path):
    """
    Search recursively for files ending with 'UnFormattedDataL2.csv' in folder_path.
    Matches files ending with 'UnFormattedDataL2.csv' (same pattern as LEMS_DataEntry_L3).
    """
    found = []
    if not folder_path or not os.path.isdir(folder_path):
        return found
    for root, dirs, files in os.walk(folder_path):
        for file in files:
            if file.endswith('UnFormattedDataL2.csv'):
                found.append(os.path.join(root, file))
    return sorted(found)


def read_saved_l2_paths(folder_path, csv_filename="UnformattedDataL2FilePaths.csv"):
    """
    Reads existing file paths from UnformattedDataL2FilePaths.csv in folder_path.
    """
    saved = []
    csv_path = os.path.join(folder_path, csv_filename)
    if os.path.exists(csv_path):
        try:
            with open(csv_path, 'r', newline='', encoding='utf-8-sig') as f:
                reader = csv.reader(f)
                for row in reader:
                    if row and row[0].strip():
                        saved.append(row[0].strip())
        except Exception as e:
            print(f"Warning: could not read {csv_path}: {e}")
    return saved


def write_saved_l2_paths(folder_path, paths, csv_filename="UnformattedDataL2FilePaths.csv"):
    """
    Writes selected file paths to UnformattedDataL2FilePaths.csv in folder_path.
    """
    csv_path = os.path.join(folder_path, csv_filename)
    try:
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            for path in paths:
                writer.writerow([path])
        return True
    except Exception as e:
        print(f"Warning: could not write {csv_path}: {e}")
        return False


def _norm_dir(path):
    """Return a normalized directory key for case-insensitive deduplication."""
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _is_excel_data_entry(filename):
    """Return True if filename is a non-temporary Excel data entry sheet/form."""
    if filename.startswith("~$"):
        return False
    lower = filename.lower()
    return lower.endswith(("_dataentrysheet.xlsx", "_dataentryform.xlsx"))


def _is_energy_inputs_csv(filename):
    """Return True if filename is an EnergyInputs CSV."""
    lower = filename.lower()
    return lower.endswith(("_energyinputs.csv", "_energy_inputs.csv"))


def find_test_input_files(folder_path):
    """
    Search recursively for L2 test input files in folder_path without double counting.

    Matches case-insensitively:
    - Excel data entry files: *_DataEntrySheet.xlsx, *_DataEntryForm.xlsx (ignores ~$ lock files)
    - Energy inputs CSVs: *_EnergyInputs.csv, *_Energy_Inputs.csv

    Emits at most one file per normalized test directory, preferring Excel over CSV
    (and _DataEntrySheet.xlsx over _DataEntryForm.xlsx if both exist in the same folder).
    """
    found = []
    if not folder_path or not os.path.isdir(folder_path):
        return found

    seen_dirs = set()
    for root, dirs, files in os.walk(folder_path):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        dir_key = _norm_dir(root)
        if dir_key in seen_dirs:
            continue

        sorted_files = sorted(files)
        excel_sheets = [f for f in sorted_files if not f.startswith("~$") and f.lower().endswith("_dataentrysheet.xlsx")]
        excel_forms = [f for f in sorted_files if not f.startswith("~$") and f.lower().endswith("_dataentryform.xlsx")]
        energy_csvs = [f for f in sorted_files if _is_energy_inputs_csv(f)]

        chosen = None
        if excel_sheets:
            chosen = excel_sheets[0]
        elif excel_forms:
            chosen = excel_forms[0]
        elif energy_csvs:
            chosen = energy_csvs[0]

        if chosen is not None:
            seen_dirs.add(dir_key)
            found.append(os.path.join(root, chosen))

    return sorted(found)


def dedupe_paths_by_dir(paths):
    """Deduplicate file paths by normalized parent directory while preserving order."""
    deduped = []
    seen_dirs = set()
    for path in paths:
        if not path or not str(path).strip():
            continue
        cleaned = str(path).strip().strip('"')
        dir_key = _norm_dir(os.path.dirname(cleaned))
        if dir_key not in seen_dirs:
            seen_dirs.add(dir_key)
            deduped.append(cleaned)
    return deduped


def merge_test_paths(existing_paths, discovered_paths):
    """Combine saved CSV paths and newly discovered paths without per-directory duplicates."""
    return dedupe_paths_by_dir(list(existing_paths) + list(discovered_paths))


def _select_files_gui(
    initial_dir=None,
    *,
    csv_filename="UnformattedDataL2FilePaths.csv",
    find_fn=find_l2_files,
    dedupe_fn=None,
    merge_fn=None,
    folder_dialog_title="Select folder containing Level 2 test outputs",
    window_title="Select Tests to Compare",
    found_label="Level 2 outputs",
    not_found_message="No files ending with 'UnFormattedDataL2.csv' were found inside:\n{folder}\n\nPlease check folder contents and try again.",
    empty_selection_message="Please select at least one test to compare.",
):
    """
    Shared Tkinter folder scanner and multi-select listbox dialog.
    Returns (folder_path, selected_paths), or (None, []) if cancelled.
    """
    root = tk.Tk()
    root.withdraw()

    current_folder = initial_dir
    while not current_folder:
        selected_dir = filedialog.askdirectory(
            title=folder_dialog_title,
            initialdir=initial_dir or os.getcwd()
        )
        if not selected_dir:
            root.destroy()
            return None, []
        current_folder = selected_dir

    result = {'folder': None, 'paths': []}

    def run_selection_window(folder):
        existing_paths = read_saved_l2_paths(folder, csv_filename=csv_filename)
        if dedupe_fn is not None:
            existing_paths = dedupe_fn(existing_paths)
        all_files = find_fn(folder)

        # Combine existing and new files (preserving saved order first)
        if merge_fn is not None:
            full_files = merge_fn(existing_paths, all_files)
        else:
            postselect = [f for f in all_files if f not in existing_paths]
            full_files = existing_paths + postselect

        if not full_files:
            messagebox.showerror(
                "Error",
                not_found_message.format(folder=folder)
            )
            # Ask if user wants to select a different folder
            new_dir = filedialog.askdirectory(
                title=folder_dialog_title,
                initialdir=folder
            )
            if new_dir:
                return run_selection_window(new_dir)
            else:
                return

        # Build window
        win = tk.Toplevel(root)
        win.title(window_title)
        win.geometry("900x550")
        win.minsize(600, 350)

        # Instructions / header frame
        header_frame = tk.Frame(win, padx=10, pady=10)
        header_frame.pack(fill=tk.X)

        tk.Label(
            header_frame,
            text=f"Selected Folder: {folder}",
            font=("Helvetica", 11, "bold"),
            anchor="w",
            wraplength=850
        ).pack(fill=tk.X, pady=(0, 5))

        csv_file_path = os.path.join(folder, csv_filename)
        info_text = (
            f"The following {found_label} were found within this directory.\n"
            f"Any preselected paths were loaded from: {csv_file_path}\n"
            f"Please select which tests you would like to compare and press OK."
        )
        tk.Label(
            header_frame,
            text=info_text,
            justify=tk.LEFT,
            anchor="w",
            wraplength=850
        ).pack(fill=tk.X)

        # Listbox frame with scrollbars
        list_frame = tk.Frame(win, padx=10, pady=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        vsb = tk.Scrollbar(list_frame, orient=tk.VERTICAL)
        hsb = tk.Scrollbar(list_frame, orient=tk.HORIZONTAL)

        listbox = tk.Listbox(
            list_frame,
            selectmode=tk.MULTIPLE,
            yscrollcommand=vsb.set,
            xscrollcommand=hsb.set,
            font=("Courier", 10)
        )
        vsb.config(command=listbox.yview)
        hsb.config(command=listbox.xview)

        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(side=tk.BOTTOM, fill=tk.X)
        listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for item in full_files:
            listbox.insert(tk.END, item)

        # Preselect existing paths (or all discovered files when no CSV exists)
        default_selection = len(existing_paths) if existing_paths else len(full_files)
        for i in range(default_selection):
            listbox.selection_set(i)

        # Helper buttons frame
        helper_frame = tk.Frame(win, padx=10, pady=5)
        helper_frame.pack(fill=tk.X)

        def select_all():
            listbox.selection_set(0, tk.END)

        def clear_all():
            listbox.selection_clear(0, tk.END)

        def change_folder():
            new_dir = filedialog.askdirectory(title=folder_dialog_title, initialdir=folder)
            if new_dir:
                win.destroy()
                run_selection_window(new_dir)

        tk.Button(helper_frame, text="Select All", command=select_all).pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(helper_frame, text="Clear All", command=clear_all).pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(helper_frame, text="Change Folder...", command=change_folder).pack(side=tk.LEFT, padx=(0, 5))

        # Bottom action buttons
        btn_frame = tk.Frame(win, padx=10, pady=10)
        btn_frame.pack(fill=tk.X)

        def on_ok():
            selected_indices = listbox.curselection()
            if not selected_indices:
                messagebox.showwarning("Warning", empty_selection_message)
                return
            selected_paths = [listbox.get(i) for i in selected_indices]
            if not write_saved_l2_paths(folder, selected_paths, csv_filename=csv_filename):
                messagebox.showerror(
                    "Error",
                    f"Could not save {csv_file_path}.\nPlease close the file if it is open in another program and try again."
                )
                return
            result['folder'] = folder
            result['paths'] = selected_paths
            win.destroy()

        def on_cancel():
            win.destroy()

        ok_btn = tk.Button(btn_frame, text="OK", width=12, command=on_ok)
        ok_btn.pack(side=tk.RIGHT, padx=5)

        cancel_btn = tk.Button(btn_frame, text="Cancel", width=12, command=on_cancel)
        cancel_btn.pack(side=tk.RIGHT, padx=5)

        win.protocol("WM_DELETE_WINDOW", on_cancel)
        win.transient(root)
        win.grab_set()
        root.wait_window(win)

    run_selection_window(current_folder)
    root.destroy()
    return result['folder'], result['paths']


def select_l2_files_gui(initial_dir=None):
    """
    GUI file selector matching LEMS_DataEntry_L3 behavior:
    1. Prompts user to select a folder containing Level 2 outputs.
    2. Searches for UnFormattedDataL2.csv files in that folder.
    3. Reads any existing selections in UnformattedDataL2FilePaths.csv.
    4. Displays a multi-select Tkinter dialog with existing files preselected.
    5. On OK, writes selection to UnformattedDataL2FilePaths.csv and returns (folder_path, selected_paths).
       If cancelled, returns (None, []).
    """
    return _select_files_gui(initial_dir=initial_dir)


def select_test_files_gui(initial_dir=None):
    """
    GUI test discovery selector for L2 processing (matching LEMS_DataEntry_L2 behavior):
    1. Prompts user to select a folder containing test subfolders.
    2. Searches for *_DataEntrySheet.xlsx, *_DataEntryForm.xlsx, or *_EnergyInputs.csv
       (one entry per test directory, preferring Excel over CSV without double counting).
    3. Reads any existing selections in DataEntrySheetFilePaths.csv.
    4. Displays a multi-select Tkinter dialog with existing files preselected (or all if none saved).
    5. On OK, writes selection to DataEntrySheetFilePaths.csv and returns (folder_path, selected_paths).
       If cancelled, returns (None, []).
    """
    return _select_files_gui(
        initial_dir=initial_dir,
        csv_filename="DataEntrySheetFilePaths.csv",
        find_fn=find_test_input_files,
        dedupe_fn=dedupe_paths_by_dir,
        merge_fn=merge_test_paths,
        folder_dialog_title="Select folder containing stove test folders",
        window_title="Select Tests to Analyze",
        found_label="test input files (*_DataEntrySheet.xlsx, *_DataEntryForm.xlsx, or *_EnergyInputs.csv)",
        not_found_message=(
            "No matching test input files (*_DataEntrySheet.xlsx, *_DataEntryForm.xlsx, "
            "*_EnergyInputs.csv, or *_Energy_Inputs.csv) were found inside:\n{folder}\n\n"
            "Please check folder contents and try again."
        ),
        empty_selection_message="Please select at least one test to analyze.",
    )
