"""Import Schedules From Revit: pick a Revit project's own schedules and make database schedules of them.

The schedules come from the files the macro's ``ExportScheduleWidths`` writes (see
``revit_schedule_import``).
"""

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from revit_schedule_import import free_schedule_name, import_schedule, schedule_candidates
from revit_widths import load_width_exports
from table_view import HeaderSort

CHECKED, UNCHECKED = "☑", "☐"
TITLE = "Import Schedules From Revit"


class ScheduleImportWindows:
    """Mixin for ``DDMGUI``: the Import Schedules From Revit window."""

    def open_schedule_import(self, folder=None):
        """Import From Revit...: read the exports in ``folder`` (by default the ``revit-widths``
        folder next to the database) and open the import window."""
        parent = getattr(self, "root", None)
        folder = Path(folder) if folder else self._revit_widths_folder()
        if not folder.is_dir() or not any(folder.glob("*.widths.json")):
            if not messagebox.askyesno(
                TITLE,
                f"No schedule exports in:\n{folder}\n\n"
                "To make them: Save here (it installs the macro), then in each Revit project run "
                "ExportScheduleWidths from the Macro Manager.\n\nChoose another folder?",
                parent=parent,
            ):
                return None
            chosen = filedialog.askdirectory(parent=parent, title="Folder With Schedule Exports")
            if not chosen:
                return None
            folder = Path(chosen)
        exports, problems = load_width_exports(folder)
        if problems:
            messagebox.showwarning(
                TITLE, "Couldn't read:\n" + "\n".join(f"{path.name}: {error}" for path, error in problems),
                parent=parent,
            )
        if not exports:
            return None
        return self._schedule_import_window(exports, folder)

    def _schedule_import_window(self, exports, folder):
        parent = getattr(self, "root", None)
        window = tk.Toplevel(parent)
        window.title(TITLE)
        window.transient(parent)
        candidates = schedule_candidates(self.catalog, exports)
        by_key = {candidate["key"]: candidate for candidate in candidates}
        names = {candidate["key"]: free_schedule_name(self.catalog, candidate["name"]) for candidate in candidates}
        chosen = set()

        top = ttk.Frame(window)
        top.pack(fill="x", padx=12, pady=(10, 4))
        ttk.Label(top, text="Schedules in Revit Not Built From the Database", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            top, wraplength=1000, justify="left",
            text=(f"From {folder}. Each schedule checked becomes a new database schedule with the columns "
                  "that are in the database (matched by shared parameter GUID, then name), its families, "
                  "headings, widths, hidden columns, formats and sorting. Columns not in the database and "
                  "Revit's filters are left out; see the notes. The new schedule lists the elements whose "
                  "IPS_GROUP_Schedule_Name is its filter value."),
        ).pack(anchor="w", pady=(2, 0))

        bottom = ttk.Frame(window)
        bottom.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        details = ttk.LabelFrame(window, text="Selected Schedule")
        details.pack(side="bottom", fill="x", padx=12, pady=(6, 0))
        name_row = ttk.Frame(details)
        name_row.pack(fill="x", padx=8, pady=(6, 2))
        ttk.Label(name_row, text="Database Name:").pack(side="left")
        name_var = tk.StringVar(window)
        name_entry = ttk.Entry(name_row, textvariable=name_var, width=50)
        name_entry.pack(side="left", padx=(6, 0))
        notes = ttk.Label(details, text="", wraplength=1000, justify="left")
        notes.pack(fill="x", padx=8, pady=(2, 8))

        controls = ttk.Frame(window)
        controls.pack(fill="x", padx=12, pady=(4, 4))
        count = ttk.Label(controls, text="")

        box = ttk.Frame(window)
        box.pack(fill="both", expand=True, padx=12)
        columns = ("import", "project", "revit", "name", "category", "columns", "families", "notes")
        headings = ("Import", "Project", "Revit Schedule", "Database Name", "Category", "Columns",
                    "Families", "Notes")
        tree = ttk.Treeview(box, columns=columns, show="headings", selectmode="browse")
        for column, heading, width in zip(columns, headings, (60, 150, 220, 220, 150, 80, 70, 300)):
            tree.heading(column, text=heading)
            tree.column(column, width=width, anchor="center" if column in ("import", "columns", "families") else "w")
        scroll = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        sorter = HeaderSort(tree)

        def refresh():
            selected = tree.selection()
            tree.delete(*tree.get_children())
            for candidate in candidates:
                key = candidate["key"]
                total = len(candidate["columns"]) + len(candidate["unmatched"])
                tree.insert("", "end", iid=key, values=(
                    (CHECKED if key in chosen else UNCHECKED) if candidate["importable"] else "",
                    candidate["project"],
                    candidate["name"],
                    names[key],
                    candidate["category"],
                    f"{len(candidate['columns'])} of {total}",
                    len(candidate["families"]),
                    "; ".join(candidate["notes"]) if candidate["importable"] else "No columns in the database",
                ))
            sorter.refreshed()
            if selected and tree.exists(selected[0]):
                tree.selection_set(selected[0])
            count.configure(text=f"{len(chosen)} checked of {len(candidates)}")
            import_button.configure(state="normal" if chosen else "disabled")

        def toggle(key):
            if not by_key[key]["importable"]:
                return
            chosen.symmetric_difference_update({key})
            refresh()

        def on_click(event):
            if tree.identify_region(event.x, event.y) == "cell" and tree.identify_column(event.x) == "#1":
                row = tree.identify_row(event.y)
                if row:
                    toggle(row)
                    return "break"
            return None

        def on_select(_event=None):
            selection = tree.selection()
            if not selection:
                name_var.set("")
                notes.configure(text="")
                return
            candidate = by_key[selection[0]]
            name_var.set(names[candidate["key"]])
            lines = [f"Columns: {', '.join(column['parameter'] for column in candidate['columns']) or 'none'}",
                     f"Families: {', '.join(candidate['families']) or 'none'}",
                     f"Filter value: {candidate['filter_value'] or 'the schedule name'}"]
            notes.configure(text="\n".join(lines + candidate["notes"]))

        def rename(_event=None):
            selection = tree.selection()
            if selection and name_var.get().strip():
                names[selection[0]] = name_var.get().strip()
                refresh()

        def select_all():
            chosen.update(candidate["key"] for candidate in candidates if candidate["importable"])
            refresh()

        def deselect_all():
            chosen.clear()
            refresh()

        def do_import():
            made, problems = [], []
            for candidate in candidates:
                key = candidate["key"]
                if key not in chosen:
                    continue
                try:
                    schedule = import_schedule(self.catalog, candidate, free_schedule_name(self.catalog, names[key]))
                except ValueError as exc:
                    problems.append(f"{candidate['name']}: {exc}")
                    continue
                made.append(schedule.name)
            if made:
                self.validate_all()
                self.render_tables()
                self._append_message(
                    f"Imported {len(made)} schedule(s) from Revit: {', '.join(made)}. Save to keep them; "
                    "build them in Revit to replace the old ones.")
            if problems:
                messagebox.showwarning(TITLE, "Not imported:\n" + "\n".join(problems), parent=window)
            window.destroy()
            return made

        tree.bind("<Button-1>", on_click)
        tree.bind("<<TreeviewSelect>>", on_select)
        tree.bind("<space>", lambda _event: (toggle(tree.selection()[0]) if tree.selection() else None, "break")[1])
        name_entry.bind("<Return>", rename)
        name_entry.bind("<FocusOut>", rename)
        ttk.Button(controls, text="Select All", command=select_all).pack(side="left")
        ttk.Button(controls, text="Deselect All", command=deselect_all).pack(side="left", padx=(6, 0))
        count.pack(side="left", padx=(12, 0))
        import_button = ttk.Button(bottom, text="Import Checked", command=do_import, style="Action.TButton")
        import_button.pack(side="right")
        ttk.Button(bottom, text="Close", command=window.destroy).pack(side="right", padx=(0, 6))
        window.bind("<Escape>", lambda _event: window.destroy())
        refresh()
        self._fit_window(window, bottom, "1250x680", margin=24)

        # For tests.
        window.tree, window.candidates, window.chosen, window.names = tree, candidates, chosen, names
        window.toggle, window.select_all, window.deselect_all = toggle, select_all, deselect_all
        window.name_var, window.rename, window.do_import = name_var, rename, do_import
        return window
