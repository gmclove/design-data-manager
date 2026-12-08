"""Schedule categories: the list each schedule picks its category from (Airside Centralized, Airside
Terminal, ...), with a short code each for working sheet numbers (user, 2026-12-08). Schedule Categories...
on the Schedules tab manages the list; Add New... in a Category drop-down adds one."""

import tkinter as tk
from tkinter import messagebox, ttk

from ddm_override_table import PlaceholderEntry
from ddm_windows import grab
from table_view import HeaderSort

TITLE = "Schedule Categories"


class ScheduleCategoryWindows:
    """Mixin for ``DDMGUI``: the Schedule Categories window and the Add New Category box."""

    def _ask_new_schedule_category(self, parent=None):
        """Ask for a new category's name and code and add it. Returns its name, or ``None``."""
        owner = (parent or self.root).winfo_toplevel()
        dialog = tk.Toplevel(owner)
        dialog.title("Add New Schedule Category")
        dialog.transient(owner)
        previous_grab = owner.grab_current()
        fields = ttk.Frame(dialog)
        fields.pack(fill="x", padx=10, pady=(10, 0))
        fields.columnconfigure(1, weight=1)
        ttk.Label(fields, text="Category =").grid(row=0, column=0, sticky="w", pady=4)
        name_entry = PlaceholderEntry(fields, placeholder="e.g. Airside Centralized")
        name_entry.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=4)
        ttk.Label(fields, text="Code =").grid(row=1, column=0, sticky="w", pady=4)
        code_entry = PlaceholderEntry(fields, placeholder="Blank: its initials, e.g. AC (for sheets W-AC-001)")
        code_entry.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=4)
        name_entry.focus_set()
        result = {"name": None}

        def close():
            dialog.destroy()
            if previous_grab is not None and previous_grab.winfo_exists():
                grab(previous_grab)

        def add():
            try:
                category = self.catalog.add_schedule_category(name_entry.get(), code_entry.get())
            except ValueError as exc:
                messagebox.showerror("Invalid Category", str(exc), parent=dialog)
                return
            result["name"] = category["name"]
            close()

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", side="bottom", padx=10, pady=8)
        ttk.Button(buttons, text="Add", command=add, style="Action.TButton").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=close).pack(side="right", padx=(0, 6))
        dialog.bind("<Return>", lambda _event: add())
        dialog.bind("<Escape>", lambda _event: close())
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.geometry("460x160")
        # For tests: fill in and add without waiting.
        dialog.name_entry, dialog.code_entry, dialog.add = name_entry, code_entry, add
        if getattr(self, "_category_dialog_hook", None) is not None:
            self._category_dialog_hook(dialog)
        else:
            grab(dialog)
            dialog.wait_window()
        return result["name"]

    def open_schedule_categories(self):
        """Schedule Categories...: add, rename, recode, reorder and remove the schedule categories."""
        parent = getattr(self, "root", None)
        window = tk.Toplevel(parent)
        window.title(TITLE)
        window.transient(parent)
        ttk.Label(window, wraplength=620, justify="left", text=(
            "Each schedule picks one of these on the Schedules tab or in the Schedule Builder. The code goes in "
            "working sheet numbers (W-AC-001), and the order is the order of the working sheets. Renaming a "
            "category renames it on its schedules; removing one leaves them uncategorized."),
        ).pack(anchor="w", padx=12, pady=(10, 6))

        box = ttk.Frame(window)
        box.pack(fill="both", expand=True, padx=12)
        tree = ttk.Treeview(box, columns=("order", "name", "code", "schedules"), show="headings", selectmode="browse",
                            height=10)
        for column, heading, width, anchor in (("order", "Order", 60, "center"), ("name", "Category", 260, "w"),
                                               ("code", "Code", 80, "center"), ("schedules", "Schedules", 90, "center")):
            tree.heading(column, text=heading)
            tree.column(column, width=width, anchor=anchor, stretch=column == "name")
        scroll = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        sorter = HeaderSort(tree)

        edit = ttk.Frame(window)
        edit.pack(fill="x", padx=12, pady=(8, 0))
        ttk.Label(edit, text="Category:").grid(row=0, column=0, sticky="w")
        name_var, code_var = tk.StringVar(window), tk.StringVar(window)
        ttk.Entry(edit, textvariable=name_var, width=34).grid(row=0, column=1, sticky="w", padx=(6, 12))
        ttk.Label(edit, text="Code:").grid(row=0, column=2, sticky="w")
        ttk.Entry(edit, textvariable=code_var, width=8).grid(row=0, column=3, sticky="w", padx=(6, 12))
        save_button = ttk.Button(edit, text="Save Changes")
        save_button.grid(row=0, column=4)

        buttons = ttk.Frame(window)
        buttons.pack(fill="x", padx=12, pady=(8, 12))

        def selected():
            selection = tree.selection()
            return selection[0] if selection else None

        def changed(select=None):
            self.validate_all()
            refresh(select)

        def refresh(select=None):
            tree.delete(*tree.get_children())
            for order, category in enumerate(self.catalog.schedule_categories, 1):
                tree.insert("", "end", iid=category["name"], values=(
                    order, category["name"], category["code"], len(self.catalog.schedules_in_category(category["name"]))))
            sorter.refreshed()
            if select and tree.exists(select):
                tree.selection_set(select)
                tree.see(select)
            on_select()

        def on_select(_event=None):
            name = selected()
            category = self.catalog.get_schedule_category(name) if name else None
            name_var.set(category["name"] if category else "")
            code_var.set(category["code"] if category else "")
            state = "normal" if category else "disabled"
            for button in (save_button, up_button, down_button, remove_button):
                button.configure(state=state)

        def save():
            name = selected()
            if not name:
                return
            try:
                category = self.catalog.get_schedule_category(name)
                if code_var.get().strip().upper() != category["code"]:
                    self.catalog.set_schedule_category_code(name, code_var.get())
                if name_var.get().strip() != category["name"]:
                    self.catalog.rename_schedule_category(name, name_var.get())
            except ValueError as exc:
                messagebox.showerror(TITLE, str(exc), parent=window)
                return
            changed(category["name"])

        def add():
            name = self._ask_new_schedule_category(window)
            if name:
                changed(name)

        def move(step):
            name = selected()
            if name:
                self.catalog.move_schedule_category(name, step)
                changed(name)

        def remove():
            name = selected()
            if not name:
                return
            using = self.catalog.schedules_in_category(name)
            if using and not messagebox.askyesno(
                TITLE, f"Remove category '{name}'? Its {len(using)} schedule(s) become uncategorized.", parent=window):
                return
            self.catalog.remove_schedule_category(name)
            changed()

        save_button.configure(command=save)
        ttk.Button(buttons, text="Add New...", command=add).pack(side="left")
        up_button = ttk.Button(buttons, text="Move Up", command=lambda: move(-1))
        up_button.pack(side="left", padx=(6, 0))
        down_button = ttk.Button(buttons, text="Move Down", command=lambda: move(1))
        down_button.pack(side="left", padx=(6, 0))
        remove_button = ttk.Button(buttons, text="Remove...", command=remove)
        remove_button.pack(side="left", padx=(6, 0))
        ttk.Button(buttons, text="Close", command=window.destroy, style="Action.TButton").pack(side="right")
        tree.bind("<<TreeviewSelect>>", on_select)
        window.bind("<Escape>", lambda _event: window.destroy())
        refresh()
        self._fit_window(window, buttons, "640x440", margin=24)

        # For tests.
        window.tree, window.name_var, window.code_var = tree, name_var, code_var
        window.save, window.add, window.move, window.remove = save, add, move, remove
        return window
