"""Sync with Revit's Changes tab (user, 2026-12-22): every difference between a Revit project's schedules and the
database, in both directions, in one table like the Linker tab's.

The add-in (Sync with DDM, or the ``SendSchedulesToDatabase`` macro) writes a snapshot of a Revit
project's schedules; ``revit_sync`` compares it with the database and says which side changed each difference since
the last sync. Rows are grouped by schedule, and each says which side to keep (``sync_choices``): Revit's goes into
the database, DDM's updates Revit (the whole schedule; the add-in asks first), Leave does neither.
"""

import getpass
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk

from config.app_paths import get_revit_apply_path, get_revit_sync_path
from revit_sync import ORIGIN_LABELS, SyncFileError, read_sync_file
from sync_choices import (
    CHOICE_LABELS, LEAVE, USE_DDM, USE_REVIT, can_send, default_choice, needs_choice, sync_plan, take_revit_choices,
    write_apply_request,
)
from table_view import HeaderSort


# How often the app checks for Revit asking for a review (ms).
REVIEW_POLL_MS = 2000
SYNC_TABLE_TITLE = "Sync with Revit"
SHOW_ALL, SHOW_NEEDS_CHOICE, SHOW_INTO_DDM, SHOW_TO_REVIT = "All", "Needs a Choice", "Into DDM", "To Revit"
SHOW_OPTIONS = (SHOW_ALL, SHOW_NEEDS_CHOICE, SHOW_INTO_DDM, SHOW_TO_REVIT)
# Schedules start open when there are no more rows than this.
OPEN_ROW_LIMIT = 300


def sync_status_text(differences, awaiting=None, checked=None):
    """The line over the Changes table about what was sent to Revit (user, 2026-12-28): waiting for Revit, or, once
    Revit has sent its schedules back, which of those now match DDM (the check that the update went through)."""
    if awaiting and awaiting.get("schedules"):
        count = len(awaiting["schedules"])
        return (f"Sent {count} schedule(s) to Revit at {awaiting.get('sent_at', '')}: waiting for Revit to update "
                "them (it asks first) and send them back. This updates by itself.")
    if checked and checked.get("schedules"):
        sent = checked["schedules"]
        still = sorted({difference.schedule_name for difference in differences
                        if difference.can_apply and difference.schedule_guid in sent})
        if not still:
            return f"Synced: Revit updated all {len(sent)} schedule(s) sent to it, and they now match DDM."
        return (f"Revit sent its schedules back: {len(sent) - len(still)} of {len(sent)} sent now match DDM. "
                f"Still different: {', '.join(still)}. Revit may have been asked and Discard chosen, or something "
                "couldn't be built; their rows are below.")
    return ""


class RevitSyncWindows:
    """Mixin for ``DDMGUI``: Sync with Revit's Changes table."""

    _review_render_batch_size = 200

    def _build_revit_changes_window(self, data, differences, container=None, show=SHOW_ALL, awaiting=None,
                                    checked=None):
        """The two-way table. With ``container`` it fills that frame (Sync with Revit's Changes tab) instead of a
        window of its own. Rows are added in batches to keep Tk responsive.

        ``awaiting`` (``{"sent_at", "schedules": {guid: name}}``): schedules sent to Revit and not answered yet;
        their rows show Sent: waiting for Revit and can't be chosen (user, 2026-12-28). ``checked`` (the same
        shape): schedules Revit has since updated and sent back; a line says which now match DDM."""
        window, close, in_tab = self._revit_window(SYNC_TABLE_TITLE, container)
        if not in_tab:
            window.geometry("1250x680")

        changes = [difference for difference in differences if difference.can_apply]
        information = [difference for difference in differences if not difference.can_apply]
        # Sent to Revit, not answered yet: shown, but out of the choices until Revit sends its schedules back.
        locked = set((awaiting or {}).get("schedules") or ())
        # One entry per change: [difference, choice]; the choice changes in place.
        rows = [[difference, LEAVE if difference.schedule_guid in locked else default_choice(difference)]
                for difference in changes]
        by_item = {}

        ttk.Label(window, style="Section.TLabel",
                  text=f"From {data.get('project', 'Revit')}, sent {data.get('sent_at', '')}").pack(
            anchor="w", padx=10, pady=(10, 0))
        ttk.Label(window, wraplength=1150, justify="left", foreground="#4b5563", text=(
            "Each change since the project's last sync, by schedule, with the side that changed it. Keep says which "
            "side wins: Revit's goes into the database, DDM's updates Revit, Leave does neither. Revit updates a "
            "whole schedule, so its rows left alone get DDM's too. Double-click a row to change it.")).pack(
            anchor="w", padx=10, pady=(2, 4))
        status_text = sync_status_text(differences, awaiting, checked)
        status_label = ttk.Label(window, text=status_text, wraplength=1150, justify="left",
                                 foreground="#1d4ed8" if awaiting else "#047857")
        if status_text:
            status_label.pack(anchor="w", padx=10, pady=(0, 4))

        top = ttk.Frame(window)
        top.pack(fill="x", padx=10, pady=(2, 4))
        ttk.Label(top, text="Show:").pack(side="left")
        show_var = tk.StringVar(window, value=show if show in SHOW_OPTIONS else SHOW_ALL)
        show_box = ttk.Combobox(top, textvariable=show_var, values=SHOW_OPTIONS, state="readonly", width=16)
        show_box.pack(side="left", padx=(4, 12))
        ttk.Label(top, text="Search:").pack(side="left")
        search_var = tk.StringVar(window)
        ttk.Entry(top, textvariable=search_var, width=28).pack(side="left", padx=(4, 12))
        choice_buttons = {}
        for choice, text in ((USE_REVIT, "Keep Revit's"), (USE_DDM, "Keep DDM's"), (LEAVE, "Leave")):
            choice_buttons[choice] = ttk.Button(top, text=text, state="disabled",
                                                command=lambda choice=choice: set_selected(choice))
            choice_buttons[choice].pack(side="left", padx=(0, 4))
        ttk.Button(top, text="Reset", command=lambda: reset()).pack(side="left", padx=(8, 0))

        bottom = ttk.Frame(window)
        bottom.pack(side="bottom", fill="x", padx=10, pady=(6, 10))
        if hasattr(self, "add_undo_controls") and not in_tab:
            self.add_undo_controls(window, bottom, refresh=self._close_on_undo(window, SYNC_TABLE_TITLE)).pack(side="left")
        summary_label = ttk.Label(bottom)
        summary_label.pack(side="left", padx=(8, 0))
        apply_button = ttk.Button(bottom, text="Apply", style="Action.TButton", command=lambda: apply())
        apply_button.pack(side="right")
        if not in_tab:
            ttk.Button(bottom, text="Cancel", command=close).pack(side="right", padx=(0, 6))

        box = ttk.Frame(window)
        box.pack(fill="both", expand=True, padx=10)
        columns = (("changed", "Changed In", 110), ("database", "DDM Value", 210), ("revit", "Revit Value", 210),
                   ("use", "Keep", 150), ("details", "Details", 330))
        tree = ttk.Treeview(box, columns=[column for column, _h, _w in columns], show="tree headings")
        tree.heading("#0", text="Schedule / Change")
        tree.column("#0", width=300, stretch=False)
        for column, heading, width in columns:
            tree.heading(column, text=heading)
            tree.column(column, width=width, stretch=column == "details")
        scroll_y = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        scroll_x = ttk.Scrollbar(box, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        tree.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        for tag, options in (("schedule", {"font": ("TkDefaultFont", 9, "bold")}),
                             ("needs_choice", {"background": "#fef3c7"}), ("to_revit", {"foreground": "#1d4ed8"}),
                             ("into_ddm", {"foreground": "#047857"}), ("information", {"foreground": "#4b5563"}),
                             ("information_heading", {"background": "#e5e7eb"}),
                             ("waiting", {"foreground": "#6b7280", "background": "#eff6ff"})):
            tree.tag_configure(tag, **options)
        sorter = HeaderSort(tree, pinned=lambda item: item.startswith("info"))
        state = {"loading": False, "position": 0, "batches": [], "generation": 0}

        def plan():
            return sync_plan([(difference, choice) for difference, choice in rows if difference.schedule_guid not in locked])

        def use_text(row, sent):
            difference, choice = row
            if difference.schedule_guid in locked:
                return "Sent: waiting for Revit"
            if choice == LEAVE and difference.schedule_guid in sent:
                return "DDM's (schedule updated)"
            if needs_choice(difference, choice):
                return "Choose"
            return CHOICE_LABELS[choice]

        def row_tags(row, sent):
            difference, choice = row
            if difference.schedule_guid in locked:
                return ("waiting",)
            if needs_choice(difference, choice) and difference.schedule_guid not in sent:
                return ("needs_choice",)
            if choice == USE_REVIT:
                return ("into_ddm",)
            if choice == USE_DDM or difference.schedule_guid in sent:
                return ("to_revit",)
            return ()

        def shown(row, sent):
            difference, choice = row
            text = search_var.get().strip().lower()
            if text and text not in " ".join((difference.schedule_name, difference.change, difference.database_value,
                                               difference.revit_value)).lower():
                return False
            mode = show_var.get()
            if mode == SHOW_NEEDS_CHOICE:
                return needs_choice(difference, choice) and difference.schedule_guid not in sent
            if mode == SHOW_INTO_DDM:
                return choice == USE_REVIT
            if mode == SHOW_TO_REVIT:
                return choice == USE_DDM or (choice == LEAVE and difference.schedule_guid in sent)
            return True

        def schedule_values(schedule_rows, sent):
            origins = {}
            for difference, _choice in schedule_rows:
                label = ORIGIN_LABELS.get(difference.origin, difference.origin)
                origins[label] = origins.get(label, 0) + 1
            taking = sum(choice == USE_REVIT for _difference, choice in schedule_rows)
            guid = schedule_rows[0][0].schedule_guid
            parts = []
            if guid in locked:
                parts.append("Sent: waiting for Revit")
            elif guid in sent:
                parts.append("Updates Revit")
            if taking:
                parts.append(f"{taking} into DDM")
            waiting = sum(needs_choice(difference, choice) for difference, choice in schedule_rows) if guid not in sent else 0
            if waiting:
                parts.append(f"{waiting} to choose")
            count = len(schedule_rows)
            return (", ".join(f"{label} {number}" for label, number in origins.items()), "", "",
                    ", ".join(parts) or "Leave", f"{count} change{'s' if count != 1 else ''}")

        def refresh():
            """Refill the table for the Show and Search choices."""
            state["generation"] += 1
            generation = state["generation"]
            open_items = {item for item in tree.get_children() if tree.item(item, "open")}
            tree.delete(*tree.get_children())
            by_item.clear()
            sent = plan().send_guids
            groups = {}
            for index, row in enumerate(rows):
                if shown(row, sent):
                    groups.setdefault((row[0].schedule_guid, row[0].schedule_name), []).append((index, row))
            visible = sum(len(group) for group in groups.values())
            start_open = visible <= OPEN_ROW_LIMIT
            state["batches"] = list(groups.items())
            state["position"] = 0
            state["loading"] = bool(state["batches"])
            window.loading = state["loading"]

            def add_batch():
                if generation != state["generation"] or not window.winfo_exists():
                    return
                added = 0
                while state["position"] < len(state["batches"]) and added < self._review_render_batch_size:
                    (guid, name), group = state["batches"][state["position"]]
                    state["position"] += 1
                    parent = f"schedule:{guid or name}"
                    tree.insert("", "end", iid=parent, text=name, tags=("schedule",),
                                values=schedule_values([row for _index, row in group], sent),
                                open=start_open or parent in open_items)
                    for index, row in group:
                        difference = row[0]
                        item = f"change:{index}"
                        by_item[item] = row
                        tree.insert(parent, "end", iid=item, text=difference.change, tags=row_tags(row, sent), values=(
                            ORIGIN_LABELS.get(difference.origin, difference.origin), difference.database_value,
                            difference.revit_value, use_text(row, sent), difference.note))
                        added += 1
                    added += 1
                if state["position"] < len(state["batches"]):
                    window.after(5, add_batch)
                    return
                if information and show_var.get() == SHOW_ALL and not search_var.get().strip():
                    add_information()
                sorter.refreshed()
                state["loading"] = False
                window.loading = False
                update_summary()

            if state["batches"]:
                add_batch()
            else:
                if information and show_var.get() == SHOW_ALL and not search_var.get().strip():
                    add_information()
                sorter.refreshed()
                update_summary()

        def add_information():
            # Grouped by what they say: one project can have many schedules that aren't linked.
            by_note = {}
            for difference in information:
                name = difference.schedule_name
                by_note.setdefault(difference.note, []).append(
                    f"{name}: {difference.parameter}" if difference.parameter else name)
            tree.insert("", "end", iid="info", text=f"For Information ({len(information)})",
                        tags=("information_heading",), values=("", "", "", "", ""), open=True)
            for index, (note, names) in enumerate(by_note.items()):
                tree.insert("info", "end", iid=f"info:{index}", text=note, tags=("information",),
                            values=("", "", "", "", ", ".join(names)))

        def redraw_rows():
            """New choices, same rows: update the text and colours in place."""
            sent = plan().send_guids
            for item, row in by_item.items():
                if tree.exists(item):
                    tree.set(item, "use", use_text(row, sent))
                    tree.item(item, tags=row_tags(row, sent))
            groups = {}
            for row in by_item.values():
                groups.setdefault(row[0].schedule_guid or row[0].schedule_name, []).append(row)
            for key, group in groups.items():
                parent = f"schedule:{key}"
                if tree.exists(parent):
                    tree.item(parent, values=schedule_values(group, sent))
            update_summary()

        def update_summary():
            current = plan()
            waiting = sum(needs_choice(difference, choice) and difference.schedule_guid not in current.send_guids
                          for difference, choice in rows)
            parts = [f"Into DDM: {len(current.take)} change{'s' if len(current.take) != 1 else ''}",
                     f"To Revit: {len(current.send)} schedule{'s' if len(current.send) != 1 else ''}"]
            if waiting:
                parts.append(f"{waiting} to choose (left as they are)")
            summary_label.configure(text=". ".join(parts) + ".")
            if current.send:
                text = "Apply and Update Revit" if current.take else "Save and Update Revit"
            else:
                text = "Apply"
            apply_button.configure(text=text, state="normal" if current.take or current.send else "disabled")

        def selected_rows():
            chosen = []
            for item in tree.selection():
                if item in by_item:
                    chosen.append(by_item[item])
                elif item.startswith("schedule:"):
                    chosen += [by_item[child] for child in tree.get_children(item) if child in by_item]
            unique = []
            for row in chosen:
                if all(row is not other for other in unique):
                    unique.append(row)
            return unique

        def set_rows(chosen_rows, choice):
            for row in chosen_rows:
                difference = row[0]
                if difference.schedule_guid in locked:
                    continue  # sent to Revit: wait for its answer
                if choice == USE_DDM and not can_send(difference):
                    continue
                if choice == USE_REVIT and difference.exclusive_group:
                    # Revit's notes lists are exclusive: one variant wins.
                    for other in rows:
                        if other is not row and other[0].exclusive_group == difference.exclusive_group \
                                and other[1] == USE_REVIT:
                            other[1] = LEAVE
                row[1] = choice
            if show_var.get() == SHOW_ALL and not search_var.get().strip():
                redraw_rows()
            else:
                refresh()

        def set_selected(choice):
            set_rows(selected_rows(), choice)

        def set_choice(differences_to_set, choice):
            """For tests: set the choice for these differences."""
            set_rows([row for row in rows if any(row[0] is difference for difference in differences_to_set)], choice)

        def cycle(event):
            item = tree.identify_row(event.y)
            if item in by_item:
                row = by_item[item]
                order = [USE_REVIT, USE_DDM, LEAVE] if can_send(row[0]) else [USE_REVIT, LEAVE]
                current = row[1] if row[1] in order else LEAVE
                set_rows([row], order[(order.index(current) + 1) % len(order)])
                return "break"
            return None

        def reset():
            for row in rows:
                row[1] = default_choice(row[0])
            refresh()

        def selection_changed(_event=None):
            enabled = bool(selected_rows())
            for button in choice_buttons.values():
                button.configure(state="normal" if enabled else "disabled")

        def apply():
            current = plan()
            applied, problems, send = take_revit_choices(self.catalog, current)
            messages = [f"Took from Revit: {message}" for message in applied]
            messages += [f"Couldn't take from Revit: {message}" for message in problems]
            if applied:
                self.validate_all()
            waiting = None
            if send:
                if self.save_checkpoint():
                    request = write_apply_request(
                        get_revit_apply_path(self.checkpoint_path), data.get("project", ""), send,
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"), getpass.getuser())
                    waiting = {"sent_at": request["sent_at"],
                               "schedules": {item["guid"]: item.get("name", "") for item in request["schedules"]}}
                    messages.append(
                        f"Saved. {data.get('project', 'Revit')} will update {len(send)} schedule(s): "
                        + ", ".join(name for _guid, name in send)
                        + ". Revit asks before it updates them, then sends them back so Sync with Revit can check.")
                else:
                    messages.append("Revit wasn't updated: the database couldn't be saved.")
            if messages:
                self._show_messages(messages)
            # Reopen on what's left (user, 2026-12-28): Revit's rows are taken, sent ones wait for Revit's answer.
            # Built hidden and swapped in for this window: no flash (user, 2026-12-29).
            if in_tab and hasattr(self, "open_sync_from_revit"):
                self.open_sync_from_revit("changes", awaiting=waiting, replacing=window.winfo_toplevel())
            else:
                close()

        tree.bind("<<TreeviewSelect>>", selection_changed)
        tree.bind("<Double-1>", cycle)
        tree.bind("<MouseWheel>", lambda event: tree.yview_scroll(-int(event.delta / 120), "units"))
        show_box.bind("<<ComboboxSelected>>", lambda _event: refresh())
        search_var.trace_add("write", lambda *_args: refresh())

        refresh()
        # For tests.
        window.rows, window.diff_tree, window.show_var, window.search_var = rows, tree, show_var, search_var
        window.apply_button, window.summary_label = apply_button, summary_label
        window.set_choice, window.select_rows = set_choice, lambda: selected_rows()
        window.loading = state["loading"]
        if not in_tab:
            window.lift()
        return window

    # --- opened from Revit: review straight away ----------------------------------

    def start_revit_review_watch(self):
        """Watch for Revit asking for a review: the add-in's Sync with DDM button sends a
        snapshot marked ``"review": true``, then opens this app (or leaves it to notice)."""
        self._revit_snapshot_seen = None
        self._poll_revit_snapshot()

    def _poll_revit_snapshot(self):
        try:
            self.check_revit_review_request()
            if hasattr(self, "check_linker_table_request"):
                self.check_linker_table_request()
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
        self.open_sync_from_revit("changes")
        return True
