"""Review CSV column roles before storing a quiz."""
import tkinter as tk
from tkinter import messagebox, ttk

from csv_import import _validate_mapping


def choose_import_columns(parent, fields, suggested):
    window = tk.Toplevel(parent)
    window.title("Choose CSV columns")
    window.geometry("760x560")
    window.transient(parent)
    window.grab_set()
    result = None
    ttk.Label(window, text="Choose the player column and select only quiz questions.",
              wraplength=700).pack(anchor="w", padx=16, pady=(16, 4))
    ttk.Label(window, text="Extra columns are ignored for scoring. The original CSV is kept in the archive.",
              wraplength=700).pack(anchor="w", padx=16, pady=(0, 12))
    roles = {}
    for key, label in (("participant", "Player / name (required)"),
                       ("email", "Email (optional)"), ("timestamp", "Timestamp (optional)")):
        row = ttk.Frame(window)
        row.pack(fill="x", padx=16, pady=4)
        ttk.Label(row, text=label, width=25).pack(side="left")
        choice = ttk.Combobox(row, state="readonly", values=[""] + fields)
        choice.set(suggested.get(key) or "")
        choice.pack(side="left", fill="x", expand=True)
        roles[key] = choice
    ttk.Label(window, text="Quiz question columns (select to include; drag or Ctrl/Shift-click):").pack(
        anchor="w", padx=16, pady=(12, 4))
    frame = ttk.Frame(window)
    frame.pack(fill="both", expand=True, padx=16)
    questions = tk.Listbox(frame, selectmode="extended", exportselection=False)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=questions.yview)
    questions.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    questions.pack(fill="both", expand=True)
    for index, field in enumerate(fields):
        questions.insert("end", field)
        if field in suggested["questions"]:
            questions.selection_set(index)

    def accept():
        nonlocal result
        mapping = {key: value.get() or None for key, value in roles.items()}
        mapping["questions"] = [fields[index] for index in questions.curselection()]
        try:
            _validate_mapping(fields, [], mapping)
        except ValueError as error:
            messagebox.showerror("Check column selection", str(error), parent=window)
            return
        result = mapping
        window.destroy()

    buttons = ttk.Frame(window)
    buttons.pack(fill="x", padx=16, pady=16)
    ttk.Button(buttons, text="Import selected columns", command=accept).pack(side="right")
    ttk.Button(buttons, text="Cancel", command=window.destroy).pack(side="right", padx=8)
    parent.wait_window(window)
    return result
