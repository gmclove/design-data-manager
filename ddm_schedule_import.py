"""Import Schedules From Revit: pick a Revit project's own schedules and make database schedules of them.

The schedules come from the files the macro's ``ExportScheduleWidths`` writes (see
``revit_schedule_import``).
"""

import tkinter as tk
from tkinter import messagebox, ttk

from revit_schedule_import import (
    apply_header_groups,
    free_schedule_name,
    import_schedule,
    plan_header_groups,
    revit_header_group_sources,
    schedule_candidates,
)
from table_view import CheckTable, HeaderSort, select_bar
from ddm_windows import owned
TITLE = "Import Schedules From Revit"


class ScheduleImportWindows:
    """Mixin for ``DDMGUI``: the Import Schedules From Revit window."""

    def open_schedule_import(self, folder=None):
        """Import From Revit...: read the exports in ``folder`` (by default the ``revit-widths``
        folder next to the database) and open the import window."""
        found = self._choose_revit_exports(TITLE, "schedule exports", folder)
        if found is None:
            return None
        exports, folder = found
        return self._schedule_import_window(exports, folder)

    def _schedule_import_window(self, exports, folder):
        parent = getattr(self, "root", None)
        window = tk.Toplevel(parent)
        window.title(TITLE)
        owned(window, parent)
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
                  "headings, widths, hidden columns, formats, sorting and header groups. Columns not in the database and "
                  "Revit's filters are left out; see the notes. The new schedule lists the elements whose "
                  "IPS_GROUP_Schedule_Name is its filter value."),
        ).pack(anchor="w", pady=(2, 0))

        bottom = ttk.Frame(window)
        bottom.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        if hasattr(self, "add_undo_controls"):
            self.add_undo_controls(window, bottom, refresh=self._close_on_undo(window, "Import Schedules From Revit")).pack(side="left")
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

        table = CheckTable(window, [
            ("import", "Import", 60), ("project", "Project", 150), ("revit", "Revit Schedule", 220),
            ("name", "Database Name", 220), ("category", "Category", 150), ("columns", "Columns", 80, "center"),
            ("families", "Families", 70, "center"), ("notes", "Notes", 300),
        ], on_toggle=lambda keys: [toggle(key) for key in keys], selectmode="browse")
        table.frame.pack(fill="both", expand=True, padx=12)
        tree = table.tree

        def refresh():
            selected = tree.selection()
            tree.delete(*tree.get_children())
            for candidate in candidates:
                key = candidate["key"]
                total = len(candidate["columns"]) + len(candidate["unmatched"])
                table.insert(key, key in chosen if candidate["importable"] else None, (
                    candidate["project"],
                    candidate["name"],
                    names[key],
                    candidate["category"],
                    f"{len(candidate['columns'])} of {total}",
                    len(candidate["families"]),
                    "; ".join(candidate["notes"]) if candidate["importable"] else "No columns in the database",
                ))
            table.sorter.refreshed()
            if selected and tree.exists(selected[0]):
                tree.selection_set(selected[0])
            count.configure(text=f"{len(chosen)} checked of {len(candidates)}")
            import_button.configure(state="normal" if chosen else "disabled")

        def toggle(key):
            if not by_key[key]["importable"]:
                return
            chosen.symmetric_difference_update({key})
            refresh()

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

        tree.bind("<<TreeviewSelect>>", on_select)
        name_entry.bind("<Return>", rename)
        name_entry.bind("<FocusOut>", rename)
        picks, count = select_bar(controls, select_all, deselect_all)
        picks.pack(side="left")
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

    # --- Header Groups From Revit ---------------------------------------------------------

    def open_header_groups_from_revit(self, schedule, on_applied=None, parent=None, folder=None):
        """Header Groups From Revit... (Schedule Builder): copy one exported Revit schedule's header
        groups onto ``schedule``, changing nothing else (user, 2026-12-11). Reads the same exports as
        Import Schedules From Revit; ``on_applied`` runs after a copy."""
        title = "Header Groups From Revit"
        found = self._choose_revit_exports(title, "schedule exports", folder)
        if found is None:
            return None
        exports, folder = found
        sources = revit_header_group_sources(exports)
        parent = parent or getattr(self, "root", None)
        if not sources:
            messagebox.showinfo(
                title,
                f"None of the Revit schedules exported to\n{folder}\nhas header groups.\n\nExports from before "
                "2026-12-10 don't include them: rebuild the macro (Save here, then build it in Revit) and run "
                "ExportScheduleWidths again.",
                parent=parent,
            )
            return None

        window = tk.Toplevel(parent)
        window.title(title)
        owned(window, parent)
        top = ttk.Frame(window)
        top.pack(fill="x", padx=12, pady=(10, 4))
        ttk.Label(top, text=f"Header Groups From Revit Onto {schedule.name}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            top, wraplength=900, justify="left",
            text=("Pick a Revit schedule; its header groups replace this schedule's own groups, over the columns "
                  "this schedule has (matched by shared parameter GUID, then name). Groups from sections stay, and "
                  "nothing else about the schedule changes. Copy, then Apply in the Schedule Builder to keep it."),
        ).pack(anchor="w", pady=(2, 0))

        bottom = ttk.Frame(window)
        bottom.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        if hasattr(self, "add_undo_controls"):
            self.add_undo_controls(window, bottom, refresh=self._close_on_undo(window, "Header Groups From Revit")).pack(side="left")
        panes = ttk.Frame(window)
        panes.pack(fill="both", expand=True, padx=12)
        panes.columnconfigure(0, weight=2)
        panes.columnconfigure(1, weight=3)
        panes.rowconfigure(0, weight=1)

        def table(frame, columns):
            tree = ttk.Treeview(frame, columns=[name for name, _label, _width in columns], show="headings",
                                selectmode="browse", height=14)
            for name, label, width in columns:
                tree.heading(name, text=label)
                tree.column(name, width=width, anchor="w")
            bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=bar.set)
            tree.pack(side="left", fill="both", expand=True)
            bar.pack(side="right", fill="y")
            return tree

        left = ttk.LabelFrame(panes, text="Revit Schedules With Header Groups")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        tree = table(left, [("project", "Project", 140), ("name", "Revit Schedule", 280), ("groups", "Groups", 60)])
        right = ttk.LabelFrame(panes, text="What Changes")
        right.grid(row=0, column=1, sticky="nsew")
        preview = table(right, [("caption", "Header Group", 180), ("columns", "Columns", 70), ("note", "Note", 330)])

        by_key = {}
        for key, project, source in sources:
            by_key[key] = source
            tree.insert("", "end", iid=key, values=(project, source.get("name", ""), len(source["header_groups"])))
        tree.header_sort = HeaderSort(tree)
        own = [group for group in schedule.header_groups if not group.get("section_guid")]
        summary = ttk.Label(bottom, text="")
        summary.pack(side="left")
        plan = {"groups": None}

        def on_select(_event=None):
            preview.delete(*preview.get_children())
            selection = tree.selection()
            if not selection:
                plan["groups"] = None
                copy_button.configure(state="disabled")
                summary.configure(text="")
                return
            groups, skipped = plan_header_groups(self.catalog, schedule, by_key[selection[0]])
            plan["groups"] = groups
            for index, group in enumerate(groups):
                preview.insert("", "end", iid=f"g{index}", values=(group["caption"], len(group["parameter_names"]),
                                                                     group["note"]))
            for index, (caption, reason) in enumerate(skipped):
                preview.insert("", "end", iid=f"s{index}", values=(caption, "", "Skipped: " + reason))
            summary.configure(text=f"{len(groups)} group(s) to copy, {len(skipped)} skipped; "
                                   f"replaces this schedule's {len(own)} own group(s).")
            copy_button.configure(state="normal")

        def do_copy():
            if plan["groups"] is None:
                return None
            try:
                apply_header_groups(schedule, plan["groups"])
            except ValueError as exc:
                messagebox.showwarning(title, f"Couldn't copy the header groups:\n{exc}", parent=window)
                return None
            self.validate_all()
            if on_applied is not None:
                on_applied()
            window.destroy()
            return plan["groups"]

        copy_button = ttk.Button(bottom, text="Copy Header Groups", command=do_copy, style="Action.TButton",
                                 state="disabled")
        copy_button.pack(side="right")
        ttk.Button(bottom, text="Cancel", command=window.destroy).pack(side="right", padx=(0, 6))
        tree.bind("<<TreeviewSelect>>", on_select)
        window.bind("<Escape>", lambda _event: window.destroy())
        # Start on the Revit schedule whose name is closest to this one's.
        wanted = schedule.name.casefold()
        best = next((key for key, _project, source in sources if (source.get("name") or "").casefold() == wanted), None)
        best = best or next((key for key, _project, source in sources
                             if wanted in (source.get("name") or "").casefold()), None)
        if best is not None:
            tree.selection_set(best)
            tree.see(best)
            on_select()
        self._fit_window(window, bottom, "1000x520", margin=24)

        # For tests.
        window.tree, window.preview, window.do_copy, window.select = tree, preview, do_copy, on_select
        return window

