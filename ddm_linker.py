"""The Linker tab: a Revit project's Linker IDs, each with its primary family, its linked families and any
problems, with buttons that fix problems and edit links (user, 2026-12-07).

The add-in's Linker Table button sends the project's Linker elements (``linker_table``); the tab shows
what was sent last and comes forward when Revit sends with ``"show"``. Linker IDs live on elements in
the Revit model, so the buttons queue changes: **Send to Revit** writes them for the add-in, which asks,
applies them as one undo step and sends the table back.
"""

import getpass
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from config.app_paths import get_linker_actions_path, get_linker_table_path
from ddm_dropdown import SearchableCombobox
from ddm_windows import grab, owned
from linker_table import (
    NO_ID, PRIMARY, LinkerTableError, assign_action, describe_action, linker_rows, linker_summary,
    read_linker_table, renumber_action, select_action, set_id_action, sync_action, write_linker_actions,
)
from table_view import HeaderSort

TITLE = "Linker"
ROLE_LABELS = {"primary": "Primary", "linked": "Linked", "unknown": "Not in Database"}


def _row_item(index):
    return f"row:{index}"


def _element_item(element_id):
    return f"element:{element_id}"


class LinkerPanel(ttk.Frame):
    """The Linker tab's contents. ``table_path`` and ``actions_path`` say where the files are (they follow
    the open database); ``message`` reports to the main window."""

    def __init__(self, master, table_path, actions_path, message=None):
        super().__init__(master)
        self.table_path, self.actions_path = table_path, actions_path
        self.message = message or (lambda _text: None)
        self.data, self.rows, self.pending = None, [], []

        top = ttk.Frame(self)
        top.pack(fill="x", padx=8, pady=(8, 2))
        self.source_label = ttk.Label(top, text="", style="Section.TLabel")
        self.source_label.pack(anchor="w")
        ttk.Label(top, wraplength=1100, justify="left", foreground="#4b5563", text=(
            "Each Linker ID with its primary (the element holding the design data) and the families linked to "
            "it; click the arrow to see its elements. In Revit, Linker Table (Design Data tab, Linker panel) sends "
            "the project here. The buttons queue changes; Send to Revit hands them to Revit, which asks first.")
        ).pack(anchor="w")

        controls = ttk.Frame(self)
        controls.pack(fill="x", padx=8, pady=(4, 2))
        ttk.Label(controls, text="Search:").pack(side="left")
        self.search_var = tk.StringVar(self)
        ttk.Entry(controls, textvariable=self.search_var, width=30).pack(side="left", padx=(6, 12))
        self.problems_only = tk.BooleanVar(self, value=False)
        ttk.Checkbutton(controls, text="Only Rows With Problems", variable=self.problems_only).pack(side="left")
        self.count = ttk.Label(controls, text="")
        self.count.pack(side="left", padx=(12, 0))

        actions = ttk.Frame(self)
        actions.pack(fill="x", padx=8, pady=(2, 4))
        self.buttons = {}
        for key, text, command in (
            ("assign", "Assign Missing IDs", self.queue_assign),
            ("renumber", "Renumber Duplicate Primaries", self.queue_renumber),
            ("sync", "Sync Tag Values", self.queue_sync),
            ("set_id", "Set Linker ID...", self.ask_set_id),
            ("unlink", "Unlink", self.queue_unlink),
            ("select", "Select in Revit", self.queue_select),
        ):
            self.buttons[key] = ttk.Button(actions, text=text, command=command)
            self.buttons[key].pack(side="left", padx=(0, 6))

        bottom = ttk.Frame(self)
        bottom.pack(side="bottom", fill="x", padx=8, pady=(4, 8))
        self.pending_label = ttk.Label(bottom, text="", justify="left", wraplength=800)
        self.pending_label.pack(side="left", fill="x", expand=True)
        self.send_button = ttk.Button(bottom, text="Send to Revit", command=self.send, style="Action.TButton")
        self.send_button.pack(side="right")
        self.clear_button = ttk.Button(bottom, text="Clear Changes", command=self.clear_pending)
        self.clear_button.pack(side="right", padx=(0, 6))
        self.details = ttk.Label(self, text="", justify="left", wraplength=1100)
        self.details.pack(side="bottom", fill="x", padx=8, pady=(4, 0))

        box = ttk.Frame(self)
        box.pack(fill="both", expand=True, padx=8)
        columns = (("primary", "Primary Family", 260), ("linked", "Linked Families", 360), ("problems", "Problems", 380))
        self.tree = ttk.Treeview(box, columns=[column for column, _h, _w in columns], show="tree headings",
                                 selectmode="extended")
        self.tree.heading("#0", text="Linker ID")
        self.tree.column("#0", width=180, stretch=False)
        for column, heading, width in columns:
            self.tree.heading(column, text=heading)
            self.tree.column(column, width=width, anchor="w", stretch=column == "problems")
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.tag_configure("problem", foreground="#b91c1c")
        self.tree.tag_configure("element", foreground="#374151")
        self.sorter = HeaderSort(self.tree)

        self.search_var.trace_add("write", lambda *_args: self.refresh())
        self.problems_only.trace_add("write", lambda *_args: self.refresh())
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self._selection_changed())
        self.load()

    # --- what Revit sent ---------------------------------------------------------------------------

    def load(self):
        """Read what Revit sent last; returns the data, or ``None`` when there's nothing (yet)."""
        try:
            self.data = read_linker_table(Path(self.table_path()))
        except LinkerTableError as exc:
            self.data, self.rows = None, []
            self.source_label.configure(text=f"{exc} In Revit, click Linker Table on the Design Data tab's Linker "
                                             "panel (it comes with the add-in built from the latest version).")
        else:
            self.rows = linker_rows(self.data)
            self.source_label.configure(
                text=f"{self.data.get('project', 'Revit')}, sent {self.data.get('sent_at', '')}. {linker_summary(self.rows)}")
        self.refresh()
        return self.data

    def _shown(self):
        words = self.search_var.get().casefold().split()
        for index, row in enumerate(self.rows):
            if self.problems_only.get() and not row["problems"]:
                continue
            families = " ".join(element.get("family", "") for element in row["elements"])
            text = " ".join([row["linker_id"], row["primary"], row["linked"], families, *row["problems"]]).casefold()
            if all(word in text for word in words):
                yield index, row

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        shown = list(self._shown())
        for index, row in shown:
            item = self.tree.insert("", "end", iid=_row_item(index), text=row["linker_id"],
                                    tags=("problem",) if row["problems"] else (),
                                    values=(row["primary"], row["linked"], "; ".join(row["problems"])))
            source = next((element.get("values") or {} for element in row["elements"] if element["role"] == PRIMARY), {})
            for element in row["elements"]:
                values = element.get("values") or {}
                differs = [name for name, value in values.items() if name in source and source[name] != value]
                tags = ", ".join(f"{name} = {value}" for name, value in sorted(values.items()))
                note = f"{ROLE_LABELS.get(element['role'], element['role'])}, element {element['id']}"
                if differs and element["role"] != PRIMARY:
                    note += f"; out of sync: {', '.join(differs)}"
                self.tree.insert(item, "end", iid=_element_item(element["id"]), tags=("element",),
                                 text="", values=(
                                     element["family"] if element["role"] == PRIMARY else "",
                                     element["family"] if element["role"] != PRIMARY else "",
                                     f"{note}. {tags}" if tags else note,
                                 ))
        self.sorter.refreshed()
        self.count.configure(text=f"{len(shown)} of {len(self.rows)} shown")
        self._selection_changed()
        self._pending_changed()

    # --- the selection ------------------------------------------------------------------------------

    def selected_rows(self):
        """The rows selected, and the rows of the elements selected."""
        indexes = []
        for item in self.tree.selection():
            parent = item if item.startswith("row:") else self.tree.parent(item)
            index = int(parent.split(":", 1)[1])
            if index not in indexes:
                indexes.append(index)
        return [self.rows[index] for index in indexes]

    def selected_elements(self):
        """The elements selected: each one picked, or every element of a selected row."""
        chosen = {}
        for item in self.tree.selection():
            if item.startswith("element:"):
                element_id = int(item.split(":", 1)[1])
                row = self.rows[int(self.tree.parent(item).split(":", 1)[1])]
                chosen[element_id] = next(element for element in row["elements"] if element["id"] == element_id)
            else:
                for element in self.rows[int(item.split(":", 1)[1])]["elements"]:
                    chosen[element["id"]] = element
        return list(chosen.values())

    def _selection_changed(self):
        rows, elements = self.selected_rows(), self.selected_elements()
        has_data = self.data is not None
        no_id_primaries = any(row["linker_id"] == NO_ID and row["primary"] for row in self.rows)
        self._enable("assign", has_data and no_id_primaries)
        self._enable("renumber", has_data and any(row["primary_count"] > 1 for row in (rows or self.rows)))
        self._enable("sync", has_data and any(row["mismatches"] for row in (rows or self.rows)))
        self._enable("set_id", bool(elements))
        self._enable("unlink", any(element["role"] != PRIMARY and (element.get("linker_id") or "").strip()
                                   for element in elements))
        self._enable("select", bool(elements))
        if len(rows) != 1:
            self.details.configure(text="")
            return
        row = rows[0]
        lines = [f"{row['linker_id']}: primary {row['primary'] or '(none)'}; linked {row['linked'] or '(none)'}"]
        lines += row["problems"]
        for mismatch in row["mismatches"]:
            others = ", ".join(f"'{value}' ({number})" for value, number in mismatch["linked"].items())
            lines.append(f"{mismatch['parameter']}: primary '{mismatch['primary']}', linked {others}.")
        self.details.configure(text="\n".join(lines))

    def _enable(self, key, enabled):
        self.buttons[key].configure(state="normal" if enabled else "disabled")

    # --- queued changes -------------------------------------------------------------------------------

    def queue(self, action):
        self.pending.append(action)
        self._pending_changed()

    def queue_assign(self):
        self.queue(assign_action())

    def queue_renumber(self):
        rows = [row for row in (self.selected_rows() or self.rows) if row["primary_count"] > 1]
        for row in rows:
            self.queue(renumber_action(row["linker_id"]))

    def queue_sync(self):
        ids = [row["linker_id"] for row in (self.selected_rows() or self.rows) if row["mismatches"]]
        if ids:
            self.queue(sync_action(ids))

    def queue_unlink(self):
        ids = [element["id"] for element in self.selected_elements()
               if element["role"] != PRIMARY and (element.get("linker_id") or "").strip()]
        if ids:
            self.queue(set_id_action(ids, ""))

    def queue_select(self):
        ids = [element["id"] for element in self.selected_elements()]
        if ids:
            self.queue(select_action(ids))

    def ask_set_id(self):
        """Set Linker ID...: pick or type the ID the selected elements take."""
        elements = self.selected_elements()
        if not elements:
            return None
        known = [row["linker_id"] for row in self.rows if row["linker_id"] != NO_ID]
        dialog = tk.Toplevel(self)
        dialog.title("Set Linker ID")
        owned(dialog, self.winfo_toplevel())
        grab(dialog)
        ttk.Label(dialog, wraplength=420, justify="left", text=(
            f"Give {len(elements)} element(s) this Linker ID. A linked element then copies that ID's primary's tag "
            "values (Sync Tag Values). Pick an ID from the list or type a new one.")).pack(anchor="w", padx=10, pady=(10, 4))
        choice = SearchableCombobox(dialog, values=known)
        current = {(element.get("linker_id") or "").strip() for element in elements}
        if len(current) == 1:
            choice.set(current.pop())
        choice.pack(fill="x", padx=10, pady=4)

        def ok():
            linker_id = choice.get().strip()
            if not linker_id:
                messagebox.showwarning("Set Linker ID", "Pick or type a Linker ID; to clear one, use Unlink.",
                                       parent=dialog)
                return
            self.queue(set_id_action([element["id"] for element in elements], linker_id))
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=10, pady=(4, 10))
        ttk.Button(buttons, text="OK", command=ok, style="Action.TButton").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=(0, 6))
        dialog.bind("<Return>", lambda _event: ok())
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.choice, dialog.ok = choice, ok  # for tests
        return dialog

    def clear_pending(self):
        self.pending.clear()
        self._pending_changed()

    def _pending_changed(self):
        if self.pending:
            text = f"{len(self.pending)} change(s) waiting to send: " + "; ".join(describe_action(a) for a in self.pending)
        else:
            text = "No changes waiting."
        self.pending_label.configure(text=text)
        ready = bool(self.pending) and self.data is not None
        self.send_button.configure(state="normal" if ready else "disabled")
        self.clear_button.configure(state="normal" if self.pending else "disabled")

    def send(self):
        """Send to Revit: write the queued changes for the add-in. Revit asks before applying them."""
        if not self.pending or self.data is None:
            return None
        path = Path(self.actions_path())
        data = write_linker_actions(path, self.data.get("project", ""), self.pending,
                                   datetime.now().strftime("%Y-%m-%d %H:%M:%S"), getpass.getuser())
        self.message(f"Sent {len(self.pending)} Linker change(s) to Revit ({data['project']}). Revit asks before "
                     "applying them, then sends the Linker table back.")
        self.pending.clear()
        self._pending_changed()
        return data


class LinkerWindows:
    """Mixin for ``DDMGUI``: the Linker tab, and bringing it forward when Revit sends one."""

    linker_tab = None

    def _build_linker_tab(self, notebook):
        self.linker_tab = LinkerPanel(
            notebook,
            table_path=lambda: get_linker_table_path(self.checkpoint_path),
            actions_path=lambda: get_linker_actions_path(self.checkpoint_path),
            message=self._append_message,
        )
        return self.linker_tab

    def open_linker_table(self):
        """Show the Linker tab, with what Revit sent last."""
        if self.linker_tab is None:
            return None
        self.linker_tab.load()
        self.notebook.select(self.linker_tab)
        return self.linker_tab

    def check_linker_table_request(self):
        """When Revit sends a Linker table, refresh the tab; bring it forward if Revit asked to show it (the
        Linker Table button). Returns whether it came forward."""
        path = Path(get_linker_table_path(self.checkpoint_path))
        try:
            modified = path.stat().st_mtime
        except OSError:
            modified = None
        # A new send, or another database opened (its own Linker table, or none).
        seen = (str(path), modified)
        if seen == getattr(self, "_linker_table_seen", None):
            return False
        self._linker_table_seen = seen
        if self.linker_tab is not None:
            self.linker_tab.load()
        if modified is None:
            return False
        try:
            data = read_linker_table(path)
        except LinkerTableError:
            return False
        sent = f"{data.get('project', '')} {data.get('sent_at', '')}"
        if not data.get("show") or sent == self._addin_setting("linker_table_handled"):
            return False
        self._record_for_revit_addin(linker_table_handled=sent)
        root = getattr(self, "root", None)
        if root is not None:
            root.deiconify()
            root.lift()
        if self.linker_tab is not None:
            self.notebook.select(self.linker_tab)
        return True
