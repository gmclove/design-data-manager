"""Review Revit Changes: take schedule changes made in Revit back into the database.

The add-in (or the ``SendSchedulesToDatabase`` macro) writes a snapshot of a Revit project's
schedules; ``revit_sync`` compares it with the database, and this window lets the user accept
changes one by one.
"""

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from config.app_paths import get_revit_sync_path
from revit_sync import SyncFileError, apply_differences, read_sync_file, schedule_differences
from table_view import HeaderSort


# How often the app checks for Revit asking for a review (ms).
REVIEW_POLL_MS = 2000


class RevitSyncWindows:
    """Mixin for ``DDMGUI``: the Review Revit Changes window."""

    _review_render_batch_size = 200

    def open_revit_changes(self):
        """Show how the schedules Revit sent differ from the database, to take changes back."""
        root = getattr(self, "root", None)
        path = get_revit_sync_path(self.checkpoint_path)
        if not Path(path).exists():
            messagebox.showinfo(
                "Review Revit Changes",
                f"Nothing has been sent from Revit yet.\n\nIn Revit, click Design Data Manager on the Design Data "
                f"tab (or run the SendSchedulesToDatabase macro). It writes:\n{path}",
                parent=root,
            )
            return None
        try:
            data = read_sync_file(path)
            differences = schedule_differences(self.catalog, data)
        except (SyncFileError, KeyError, TypeError) as exc:
            messagebox.showwarning("Review Revit Changes", f"Couldn't read {path}:\n{exc}", parent=root)
            return None
        if not differences:
            messagebox.showinfo(
                "Review Revit Changes",
                f"The schedules in {data.get('project', 'the project')} match the database.",
                parent=root,
            )
            return None

        return self._build_revit_changes_window(data, differences)

    def _build_revit_changes_window(self, data, differences):
        """Review changes in a virtualized table, adding rows in batches to keep Tk responsive."""
        root = getattr(self, "root", None)
        window = tk.Toplevel(root)
        if root is not None:
            window.transient(root)
        window.title("Review Revit Changes")
        window.geometry("1100x640")

        changes = [difference for difference in differences if difference.can_apply]
        information = [difference for difference in differences if not difference.can_apply]
        checks = []

        ttk.Label(
            window, style="Section.TLabel",
            text=f"From {data.get('project', 'Revit')}, Sent {data.get('sent_at', '')}",
        ).pack(anchor="w", padx=10, pady=(10, 2))
        top = ttk.Frame(window)
        top.pack(fill="x", padx=10, pady=(4, 6))
        bottom = ttk.Frame(window)
        bottom.pack(side="bottom", fill="x", padx=10, pady=(6, 10))

        body = ttk.Frame(window)
        body.pack(fill="both", expand=True, padx=10)
        columns = ("accept", "schedule", "change", "database", "revit", "details")
        tree = ttk.Treeview(body, columns=columns, show="headings", selectmode="browse")
        headings = {
            "accept": "Accept",
            "schedule": "Schedule",
            "change": "Change",
            "database": "Database Value",
            "revit": "Revit Value",
            "details": "Details",
        }
        widths = {"accept": 64, "schedule": 190, "change": 190, "database": 200, "revit": 200, "details": 300}
        for column in columns:
            tree.heading(column, text=headings[column])
            tree.column(column, width=widths[column], minwidth=60, stretch=column == "details")
        vertical_scroll = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        horizontal_scroll = ttk.Scrollbar(body, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vertical_scroll.set, xscrollcommand=horizontal_scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vertical_scroll.grid(row=0, column=1, sticky="ns")
        horizontal_scroll.grid(row=1, column=0, sticky="ew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        tree.tag_configure("information", foreground="#4b5563")
        tree.tag_configure("information_heading", background="#e5e7eb")
        tree.bind("<MouseWheel>", lambda event: tree.yview_scroll(-int(event.delta / 120), "units"))
        # The For Information rows stay at the end, under their heading.
        sorter = HeaderSort(tree, pinned=lambda item: bool(tree.item(item, "tags")))

        count_label = ttk.Label(top)
        accept_button = ttk.Button(bottom, style="Action.TButton")
        state = {"loading": False, "bulk": False, "position": 0}
        row_variables = {}
        exclusive_variables = {}

        def update_count(*_args):
            selected = sum(var.get() for _, var in checks)
            count_label.configure(text=f"{selected} of {len(checks)} Selected")
            accept_button.configure(
                text=f"Accept Selected ({selected})",
                state="normal" if selected else "disabled",
            )

        def set_all(value):
            state["bulk"] = True
            for difference, var in checks:
                var.set(value and not difference.exclusive_group)
            state["bulk"] = False
            update_count()

        def accept():
            accepted = [difference for difference, var in checks if var.get()]
            applied, problems = apply_differences(self.catalog, accepted)
            window.destroy()
            self._after_revit_changes(applied, problems)

        def selection_changed(*_args, current, current_var, item_id):
            if current_var.get() and current.exclusive_group:
                for other_var in exclusive_variables[current.exclusive_group]:
                    if other_var is not current_var:
                        other_var.set(False)
            tree.set(item_id, "accept", "[x]" if current_var.get() else "[ ]")
            if not state["bulk"]:
                update_count()

        render_rows = []
        by_schedule = {}
        for difference in changes:
            by_schedule.setdefault(difference.schedule_name, []).append(difference)
        for schedule_changes in by_schedule.values():
            render_rows.extend(("change", difference) for difference in schedule_changes)

        # Grouped by what they say: one project can have many schedules that aren't linked.
        by_note = {}
        for difference in information:
            name = difference.schedule_name
            by_note.setdefault(difference.note, []).append(
                f"{name}: {difference.parameter}" if difference.parameter else name
            )
        if by_note:
            render_rows.append(("information_heading", f"For Information ({len(information)})"))
            render_rows.extend(("information", note, ", ".join(names)) for note, names in by_note.items())

        select_all_button = ttk.Button(top, text="Select All", command=lambda: set_all(True), state="disabled")
        select_all_button.pack(side="left")
        deselect_all_button = ttk.Button(top, text="Deselect All", command=lambda: set_all(False), state="disabled")
        deselect_all_button.pack(side="left", padx=(6, 12))
        count_label.pack(side="left")
        accept_button.configure(command=accept)
        accept_button.configure(state="disabled")
        accept_button.pack(side="right")
        ttk.Button(bottom, text="Cancel", command=window.destroy).pack(side="right", padx=(0, 6))
        count_label.configure(text=f"Loading 0 of {len(render_rows)} rows...")

        def toggle_check(event):
            if state["loading"]:
                return "break"
            item_id = tree.identify_row(event.y)
            if tree.identify_column(event.x) == "#1" and item_id in row_variables:
                var = row_variables[item_id]
                var.set(not var.get())
                return "break"
            return None

        def toggle_focused(_event):
            item_id = tree.focus()
            if not state["loading"] and item_id in row_variables:
                var = row_variables[item_id]
                var.set(not var.get())
                return "break"
            return None

        tree.bind("<Button-1>", toggle_check)
        tree.bind("<space>", toggle_focused)

        def add_row(row, index):
            item_id = f"review-{index}"
            if row[0] == "change":
                difference = row[1]
                var = tk.BooleanVar(window, value=False)
                checks.append((difference, var))
                row_variables[item_id] = var
                if difference.exclusive_group:
                    exclusive_variables.setdefault(difference.exclusive_group, []).append(var)
                var.trace_add(
                    "write",
                    lambda *_args, current=difference, current_var=var, current_item=item_id:
                        selection_changed(
                            current=current, current_var=current_var, item_id=current_item,
                        ),
                )
                values = (
                    "[ ]", difference.schedule_name, difference.change, difference.database_value,
                    difference.revit_value, difference.note,
                )
                tree.insert("", "end", iid=item_id, values=values)
            elif row[0] == "information_heading":
                tree.insert(
                    "", "end", iid=item_id, values=("", "", row[1], "", "", ""),
                    tags=("information_heading",),
                )
            else:
                _, note, names = row
                tree.insert(
                    "", "end", iid=item_id,
                    values=("", "For Information", note, "", "", names),
                    tags=("information",),
                )

        def populate():
            if not window.winfo_exists():
                return
            start = state["position"]
            stop = min(start + self._review_render_batch_size, len(render_rows))
            for index in range(start, stop):
                add_row(render_rows[index], index)
            state["position"] = stop
            count_label.configure(text=f"Loading {stop} of {len(render_rows)} rows...")
            if stop < len(render_rows):
                window.after(5, populate)
                return

            sorter.refreshed([f"review-{index}" for index in range(len(render_rows))])
            state["loading"] = False
            state["bulk"] = False
            window.loading = False
            controls_state = "normal" if checks else "disabled"
            select_all_button.configure(state=controls_state)
            deselect_all_button.configure(state=controls_state)
            count_label.configure(text=f"0 of {len(checks)} Selected")
            update_count()

        state["loading"] = bool(render_rows)
        populate()
        window.checks = checks  # for tests
        window.information = by_note  # for tests
        window.diff_tree = tree  # for tests
        window.loading = state["loading"]  # for tests
        window.lift()
        return window

    def _after_revit_changes(self, applied, problems):
        messages = [f"Took from Revit: {message}" for message in applied]
        messages += [f"Couldn't take from Revit: {message}" for message in problems]
        if messages:
            self._show_messages(messages)
        if applied:
            # Refreshes the main tables, and leaves the changes unsaved.
            self.validate_all()

    # --- opened from Revit: review straight away ----------------------------------

    def start_revit_review_watch(self):
        """Watch for Revit asking for a review: the add-in's Design Data Manager button sends a
        snapshot marked ``"review": true``, then opens this app (or leaves it to notice)."""
        self._revit_snapshot_seen = None
        self._poll_revit_snapshot()

    def _poll_revit_snapshot(self):
        try:
            self.check_revit_review_request()
        finally:
            root = getattr(self, "root", None)
            if root is not None:
                root.after(REVIEW_POLL_MS, self._poll_revit_snapshot)

    def check_revit_review_request(self):
        """Open Review Revit Changes if a snapshot asks for it and hasn't been reviewed yet.
        Each snapshot opens the review once. Returns whether it opened."""
        path = Path(get_revit_sync_path(self.checkpoint_path))
        try:
            modified = path.stat().st_mtime
        except OSError:
            return False
        if modified == getattr(self, "_revit_snapshot_seen", None):
            return False
        self._revit_snapshot_seen = modified
        try:
            data = read_sync_file(path)
        except SyncFileError:
            return False
        sent_at = f"{data.get('project', '')} {data.get('sent_at', '')}"
        if not data.get("review") or sent_at == self._addin_setting("revit_review_handled"):
            return False
        self._record_for_revit_addin(revit_review_handled=sent_at)
        root = getattr(self, "root", None)
        if root is not None:
            # Come to the front: Revit is where the user clicked.
            root.deiconify()
            root.lift()
            root.focus_force()
        self.open_revit_changes()
        return True
