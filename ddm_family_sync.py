"""The Families tab of Sync with Revit (user, 2026-12-23): one family at a time, both ways.

Left, the database's families, with when Revit last read each one. **Read From Revit** asks the add-in to
read the selected family (it does, in the open project, and writes ``<database>.revit-families.json``); the
tab checks for the answer every two seconds. Right, how that family differs: each row is kept as DDM's,
Revit's or left (double-click cycles). **Apply** takes Revit's rows into the database; with any DDM's row it
also saves and asks Revit to update the family in place, keeping its instances (Revit asks first).
"""

import getpass
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from config.app_paths import get_revit_apply_path, get_revit_families_path
from family_sync import (
    CHOICE_LABELS,
    LEAVE,
    ONLY_IN_REVIT,
    USE_DDM,
    USE_REVIT,
    default_choice,
    family_differences,
    read_pending,
    read_revit_families,
    take_revit,
    update_request,
    write_read_request,
)
from sync_choices import write_apply_request

POLL_MS = 2000
NEXT_CHOICE = {LEAVE: USE_DDM, USE_DDM: USE_REVIT, USE_REVIT: LEAVE}


class FamilySyncWindows:
    """Mixin for ``DDMGUI``: the Families tab of Sync with Revit."""

    def _build_family_sync_tab(self, frame):
        database = Path(self.checkpoint_path)
        state = {"data": None, "error": None, "mtime": None, "family": None, "differences": [], "choices": {}}

        top = ttk.Frame(frame)
        top.pack(fill="x", padx=8, pady=(8, 4))
        status = ttk.Label(top, text="", wraplength=1150, justify="left")
        status.pack(anchor="w")

        panes = ttk.Panedwindow(frame, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=8, pady=4)

        # Left: the database's families.
        left = ttk.Frame(panes)
        panes.add(left, weight=2)
        search_bar = ttk.Frame(left)
        search_bar.pack(fill="x", pady=(0, 4))
        ttk.Label(search_bar, text="Search:").pack(side="left", padx=(0, 6))
        search_var = tk.StringVar(frame)
        ttk.Entry(search_bar, textvariable=search_var).pack(side="left", fill="x", expand=True)
        family_tree = ttk.Treeview(left, columns=("read", "differences"), show="tree headings", selectmode="browse",
                                   height=18)
        family_tree.heading("#0", text="Family")
        family_tree.heading("read", text="Last Read")
        family_tree.heading("differences", text="Changes")
        family_tree.column("#0", width=250, stretch=True)
        family_tree.column("read", width=120, stretch=False)
        family_tree.column("differences", width=85, stretch=False, anchor="center")
        family_tree.pack(fill="both", expand=True)
        left_buttons = ttk.Frame(left)
        left_buttons.pack(fill="x", pady=(4, 0))
        read_button = ttk.Button(left_buttons, text="Read From Revit")
        read_button.pack(side="left")
        ttk.Label(left_buttons, text="Revit reads it in the open project.", foreground="#6b7280").pack(
            side="left", padx=(8, 0))

        # Right: how the selected family differs.
        right = ttk.Frame(panes)
        panes.add(right, weight=3)
        heading = ttk.Label(right, text="Select a family.", style="Section.TLabel")
        heading.pack(anchor="w")
        columns = ("change", "database", "revit", "keep", "details")
        diff_tree = ttk.Treeview(right, columns=columns, show="tree headings", selectmode="extended", height=16)
        diff_tree.heading("#0", text="Parameter")
        diff_tree.column("#0", width=210, stretch=False)
        for column, text, width in (("change", "Change", 140), ("database", "DDM Value", 110),
                                    ("revit", "Revit Value", 110), ("keep", "Keep", 150), ("details", "Details", 260)):
            diff_tree.heading(column, text=text)
            diff_tree.column(column, width=width, minwidth=60, stretch=column == "details")
        diff_tree.column("details", width=420)
        diff_tree.tag_configure("needs_choice", background="#fef9c3")
        diff_tree.tag_configure("to_revit", background="#dbeafe")
        diff_tree.tag_configure("into_ddm", background="#dcfce7")
        diff_scroll = ttk.Scrollbar(right, orient="horizontal", command=diff_tree.xview)
        diff_tree.configure(xscrollcommand=diff_scroll.set)
        diff_tree.pack(fill="both", expand=True)
        diff_scroll.pack(fill="x")
        choice_bar = ttk.Frame(right)
        choice_bar.pack(fill="x", pady=(4, 0))
        summary = ttk.Label(right, text="")
        summary.pack(anchor="w", pady=(4, 0))
        apply_button = ttk.Button(right, text="Apply", style="Action.TButton")
        apply_button.pack(anchor="e", pady=(4, 0))

        def load():
            path = get_revit_families_path(database)
            try:
                mtime = path.stat().st_mtime if path.exists() else None
            except OSError:
                mtime = None
            if mtime == state["mtime"] and state["data"] is not None:
                return False
            state["mtime"] = mtime
            try:
                state["data"], state["error"] = read_revit_families(database), None
            except (OSError, ValueError) as exc:
                state["data"], state["error"] = None, str(exc)
            return True

        def read_entry(name):
            data = state["data"] or {}
            return (data.get("families") or {}).get(name)

        def show_status():
            data = state["data"]
            pending = read_pending(database)
            parts = []
            if state["error"]:
                parts.append(f"Couldn't read what Revit sent: {state['error']}")
            elif data:
                parts.append(f"Read from Revit project: {data.get('project') or 'unknown'}.")
            else:
                parts.append("Nothing read from Revit yet. Select a family and click Read From Revit.")
            if pending:
                parts.append(f"Waiting for Revit to read: {', '.join(pending)} (the add-in reads it in the open "
                             "project; Revit must be open with the Design Data Manager add-in).")
            status.configure(text=" ".join(parts))

        def fill_families():
            words = search_var.get().casefold().split()
            selected = state["family"]
            family_tree.delete(*family_tree.get_children())
            for fam in sorted(self.catalog.families, key=lambda item: item.name.casefold()):
                if not all(word in fam.name.casefold() for word in words):
                    continue
                entry = read_entry(fam.name)
                if entry is None:
                    read, count = "Not read", ""
                elif not entry.get("found", True):
                    read, count = "Not in the project", ""
                else:
                    read = entry.get("read_at", "") or "Read"
                    count = len(family_differences(self.catalog, fam.name, entry))
                family_tree.insert("", "end", iid=fam.name, text=fam.name, values=(read, count))
            if selected and family_tree.exists(selected):
                family_tree.selection_set(selected)
                family_tree.see(selected)

        def row_tag(difference):
            choice = state["choices"].get(difference.key, LEAVE)
            return {USE_DDM: "to_revit", USE_REVIT: "into_ddm"}.get(choice, "needs_choice")

        def keep_text(difference):
            choice = state["choices"].get(difference.key, LEAVE)
            sent = any(choice == USE_DDM for choice in state["choices"].values())
            if choice == LEAVE and sent and difference.kind != ONLY_IN_REVIT:
                return "DDM's (family updated)"
            return CHOICE_LABELS[choice]

        def fill_differences():
            diff_tree.delete(*diff_tree.get_children())
            name = state["family"]
            if name is None:
                heading.configure(text="Select a family.")
                summary.configure(text="")
                refresh_apply()
                return
            entry = read_entry(name)
            if entry is None:
                heading.configure(text=f"{name}: not read from Revit yet. Click Read From Revit.")
                state["differences"] = []
            else:
                state["differences"] = family_differences(self.catalog, name, entry)
                heading.configure(text=f"{name}: " + (f"{len(state['differences'])} difference(s)"
                                                      if state["differences"] else "matches Revit's family"))
            for index, difference in enumerate(state["differences"]):
                state["choices"].setdefault(difference.key, default_choice(difference))
                diff_tree.insert("", "end", iid=str(index), text=difference.parameter or name, tags=(row_tag(difference),),
                                 values=(difference.change, difference.database_value, difference.revit_value,
                                         keep_text(difference), difference.note))
            refresh_apply()

        def refresh_apply():
            differences = state["differences"]
            into = sum(1 for d in differences if state["choices"].get(d.key) == USE_REVIT)
            to_revit = any(state["choices"].get(d.key) == USE_DDM for d in differences)
            leave = sum(1 for d in differences if state["choices"].get(d.key, LEAVE) == LEAVE)
            summary.configure(text=(f"Into DDM: {into} change(s). To Revit: {'the family' if to_revit else 'nothing'}. "
                                    f"{leave} left as they are." if differences else ""))
            apply_button.configure(text="Save and Update Revit" if to_revit else "Apply")
            apply_button.state(["!disabled"] if into or to_revit else ["disabled"])

        def set_choice(choice, rows=None):
            rows = rows if rows is not None else [int(iid) for iid in diff_tree.selection()]
            for index in rows:
                difference = state["differences"][index]
                if choice == USE_REVIT and not difference.can_take_revit:
                    continue
                state["choices"][difference.key] = choice
            fill_differences()
            for index in rows:
                if diff_tree.exists(str(index)):
                    diff_tree.selection_add(str(index))

        def cycle(_event=None):
            for iid in diff_tree.selection():
                difference = state["differences"][int(iid)]
                choice = NEXT_CHOICE[state["choices"].get(difference.key, LEAVE)]
                if choice == USE_REVIT and not difference.can_take_revit:
                    choice = NEXT_CHOICE[choice]
                set_choice(choice, [int(iid)])

        for text, choice in (("Keep DDM's", USE_DDM), ("Keep Revit's", USE_REVIT), ("Leave", LEAVE)):
            ttk.Button(choice_bar, text=text, command=lambda choice=choice: set_choice(choice)).pack(
                side="left", padx=(0, 6))
        ttk.Button(choice_bar, text="Select All", command=lambda: diff_tree.selection_set(diff_tree.get_children())).pack(
            side="left", padx=(12, 0))
        diff_tree.bind("<Double-Button-1>", cycle)

        def on_family_select(_event=None):
            selection = family_tree.selection()
            name = selection[0] if selection else None
            if name != state["family"]:
                state["family"] = name
                state["choices"] = {}
                fill_differences()

        family_tree.bind("<<TreeviewSelect>>", on_family_select)
        search_var.trace_add("write", lambda *_args: fill_families())

        def read_from_revit():
            name = state["family"]
            if name is None:
                messagebox.showinfo("Read From Revit", "Select a family first.", parent=frame)
                return None
            data = state["data"] or {}
            write_read_request(database, [name], project=None)
            show_status()
            return data

        read_button.configure(command=read_from_revit)

        def apply():
            name = state["family"]
            differences = state["differences"]
            if name is None or not differences:
                return None
            messages = []
            taken = [d for d in differences if state["choices"].get(d.key) == USE_REVIT]
            if taken:
                applied, problems = take_revit(self.catalog, taken)
                messages += [f"Took from Revit: {message}" for message in applied]
                messages += [f"Couldn't take from Revit: {message}" for message in problems]
                if applied:
                    self.validate_all()
            families = update_request(differences, state["choices"])
            if families:
                project = (state["data"] or {}).get("project", "")
                if self.save_checkpoint():
                    write_apply_request(get_revit_apply_path(database), project, [],
                                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"), getpass.getuser(),
                                        families=families)
                    removing = families[0]["remove"]
                    messages.append(f"Saved. {project or 'Revit'} will update family {name} to the database's "
                                    "parameters, in place" + (f", removing {', '.join(removing)}" if removing else "")
                                    + ". Revit asks before it updates it.")
                else:
                    messages.append("Revit wasn't updated: the database couldn't be saved.")
            state["choices"] = {}
            fill_families()
            fill_differences()
            if messages:
                self._show_messages(messages)
            return messages

        apply_button.configure(command=apply)

        def poll():
            if not frame.winfo_exists():
                return
            if load():
                fill_families()
                fill_differences()
            show_status()
            frame.after(POLL_MS, poll)

        load()
        show_status()
        fill_families()
        fill_differences()
        frame.after(POLL_MS, poll)

        def place_divider(_event=None):
            # The family list wide enough for its three columns; the rest for the differences.
            if panes.winfo_width() > 1:
                panes.sashpos(0, min(480, panes.winfo_width() // 2))
                panes.unbind("<Map>")

        panes.bind("<Map>", lambda _event: panes.after_idle(place_divider))
        # For tests.
        frame.family_tree, frame.diff_tree, frame.search_var = family_tree, diff_tree, search_var
        frame.read_from_revit, frame.apply, frame.set_choice = read_from_revit, apply, set_choice
        frame.select_family = lambda name: (family_tree.selection_set(name), on_family_select())
        frame.state_, frame.summary, frame.apply_button = state, summary, apply_button
        frame.reload = lambda: (state.update(mtime=-1), load(), fill_families(), fill_differences())
        return frame
