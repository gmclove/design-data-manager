"""The Linker Table window: a Revit project's Linker IDs, each with its primary family, its linked
families and any problems (user, 2026-12-07). The add-in's Linker Table button sends the project's Linker
elements (``linker_table``) and the app opens this window; it can also be opened from the Families tab,
from what was sent last."""

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from config.app_paths import get_linker_table_path
from linker_table import LinkerTableError, linker_rows, linker_summary, read_linker_table
from table_view import HeaderSort

TITLE = "Linker Table"


class LinkerWindows:
    """Mixin for ``DDMGUI``: the Linker Table window and opening it when Revit sends one."""

    def open_linker_table(self, path=None):
        """Linker Table...: show the Linker elements Revit sent last for this database."""
        parent = getattr(self, "root", None)
        path = Path(path) if path else Path(get_linker_table_path(self.checkpoint_path))
        try:
            data = read_linker_table(path)
        except LinkerTableError as exc:
            messagebox.showinfo(
                TITLE, f"{exc}\n\nIn Revit, click Linker Table on the Design Data tab's Linker panel.", parent=parent)
            return None
        return self._linker_table_window(data)

    def check_linker_table_request(self):
        """Open the Linker Table if Revit sent one since it was last shown. Returns whether it opened."""
        path = Path(get_linker_table_path(self.checkpoint_path))
        try:
            modified = path.stat().st_mtime
        except OSError:
            return False
        if modified == getattr(self, "_linker_table_seen", None):
            return False
        self._linker_table_seen = modified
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
        self._linker_table_window(data)
        return True

    def _linker_table_window(self, data):
        parent = getattr(self, "root", None)
        window = tk.Toplevel(parent)
        window.title(TITLE)
        window.transient(parent)
        rows = linker_rows(data)

        top = ttk.Frame(window)
        top.pack(fill="x", padx=12, pady=(10, 4))
        ttk.Label(top, text=f"{data.get('project', 'Revit')}, Sent {data.get('sent_at', '')}",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(top, wraplength=1000, justify="left", text=(
            "Each Linker ID with its primary (the element holding the design data) and the families of the "
            "elements linked to it, with how many of each. Problems are listed; select a row to see tag values "
            "that differ from the primary's. Nothing here changes Revit: fix problems there, then click Linker "
            "Table again."),
        ).pack(anchor="w", pady=(2, 0))

        controls = ttk.Frame(window)
        controls.pack(fill="x", padx=12, pady=(4, 4))
        ttk.Label(controls, text="Search:").pack(side="left")
        search_var = tk.StringVar(window)
        ttk.Entry(controls, textvariable=search_var, width=30).pack(side="left", padx=(6, 12))
        problems_only = tk.BooleanVar(window, value=False)
        ttk.Checkbutton(controls, text="Only Rows With Problems", variable=problems_only).pack(side="left")
        count = ttk.Label(controls, text="")
        count.pack(side="left", padx=(12, 0))

        bottom = ttk.Frame(window)
        bottom.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        details = ttk.Label(window, text="", justify="left", wraplength=1000)
        details.pack(side="bottom", fill="x", padx=12, pady=(6, 0))

        box = ttk.Frame(window)
        box.pack(fill="both", expand=True, padx=12)
        columns = (("linker_id", "Linker ID", 140), ("primary", "Primary Family", 260),
                   ("linked", "Linked Families", 380), ("problems", "Problems", 360))
        tree = ttk.Treeview(box, columns=[column for column, _h, _w in columns], show="headings", selectmode="browse")
        for column, heading, width in columns:
            tree.heading(column, text=heading)
            tree.column(column, width=width, anchor="w", stretch=column == "problems")
        scroll = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.tag_configure("problem", foreground="#b91c1c")
        sorter = HeaderSort(tree)

        def shown():
            words = search_var.get().casefold().split()
            for index, row in enumerate(rows):
                if problems_only.get() and not row["problems"]:
                    continue
                text = " ".join([row["linker_id"], row["primary"], row["linked"], *row["problems"]]).casefold()
                if all(word in text for word in words):
                    yield index, row

        def refresh(*_args):
            tree.delete(*tree.get_children())
            visible = list(shown())
            for index, row in visible:
                tree.insert("", "end", iid=str(index), tags=("problem",) if row["problems"] else (), values=(
                    row["linker_id"], row["primary"], row["linked"], "; ".join(row["problems"])))
            sorter.refreshed()
            count.configure(text=f"{len(visible)} of {len(rows)} shown. {linker_summary(rows)}")
            details.configure(text="")

        def on_select(_event=None):
            selection = tree.selection()
            if not selection:
                details.configure(text="")
                return
            row = rows[int(selection[0])]
            lines = [f"{row['linker_id']}: primary {row['primary'] or '(none)'}; linked {row['linked'] or '(none)'}"]
            lines += row["problems"]
            for mismatch in row["mismatches"]:
                others = ", ".join(f"'{value}' ({number})" for value, number in mismatch["linked"].items())
                lines.append(f"{mismatch['parameter']}: primary '{mismatch['primary']}', linked {others}. "
                             "Sync Linked Elements in Revit copies the primary's.")
            details.configure(text="\n".join(lines))

        search_var.trace_add("write", refresh)
        problems_only.trace_add("write", refresh)
        tree.bind("<<TreeviewSelect>>", on_select)
        ttk.Button(bottom, text="Close", command=window.destroy).pack(side="right")
        window.bind("<Escape>", lambda _event: window.destroy())
        refresh()
        self._fit_window(window, bottom, "1180x640", margin=24)

        # For tests.
        window.tree, window.rows, window.details = tree, rows, details
        window.search_var, window.problems_only = search_var, problems_only
        return window
