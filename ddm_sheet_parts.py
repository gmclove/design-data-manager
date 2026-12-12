"""Sheet Parts: split a schedule too wide for a sheet into parts, kept in step with the schedule.

Each part is an extra finished Revit schedule that hides the other parts' columns but keeps the
repeated ones (the tag), so its rows line up with the other parts' (user, 2026-12-04). The breaks
come from the sheet width; any can be moved by hand. Notes go on the last part only.
"""

import tkinter as tk
from tkinter import messagebox, ttk

from revit_schedule_macro_generator import sheet_part_letter
from table_view import CheckTable
from ddm_windows import owned
TITLE = "Sheet Parts"


def _inches(value):
    return f"{value:g}"


class SheetPartsWindows:
    """Mixin for ``DDMGUI``: the Sheet Parts window of the Schedule Builder."""

    def _set_schedule_sheet_parts(self, schedule_name, width, repeat=None, breaks=None):
        schedule = self._get_schedule(schedule_name)
        schedule.set_sheet_parts(width, repeat, breaks)
        self.validate_all()

    def _open_sheet_parts_window(self, parent, schedule, on_saved=None):
        window = tk.Toplevel(parent)
        window.title(f"{TITLE}: {schedule.name}")
        owned(window, parent)
        columns = schedule._sheet_columns()
        widths = dict(columns)
        # The window's own copy; OK saves it, Cancel doesn't.
        state = {
            "width": schedule.sheet_width,
            "repeat": list(schedule.sheet_repeat_names(columns)),
            "breaks": None if schedule.sheet_part_breaks is None else list(schedule.sheet_part_breaks),
        }

        def preview():
            """``(parts, breaks in use)`` for the window's settings."""
            saved = (schedule.sheet_width, schedule.sheet_repeat_columns, schedule.sheet_part_breaks)
            try:
                schedule.sheet_width, schedule.sheet_repeat_columns, schedule.sheet_part_breaks = (
                    state["width"], state["repeat"], state["breaks"])
                return schedule.sheet_parts(columns), schedule.sheet_part_breaks_in_use(columns)
            finally:
                schedule.sheet_width, schedule.sheet_repeat_columns, schedule.sheet_part_breaks = saved

        ttk.Label(
            window, wraplength=760, justify="left",
            text=("A schedule too wide for a sheet is built as extra finished schedules, one per part "
                  f"('{schedule.name} (PART A)', ...). Each part hides the other parts' columns but keeps "
                  "the repeated ones, so its rows line up with the others. Changes to this schedule reach "
                  "every part when you save and apply in Revit. Notes go on the last part."),
        ).pack(anchor="w", padx=12, pady=(10, 6))

        top = ttk.Frame(window)
        top.pack(fill="x", padx=12, pady=(0, 6))
        ttk.Label(top, text="Sheet Width (in):", style="Section.TLabel").pack(side="left")
        width_var = tk.StringVar(window, value="" if state["width"] is None else _inches(state["width"]))
        width_entry = ttk.Entry(top, textvariable=width_var, width=10)
        width_entry.pack(side="left", padx=(6, 0))
        ttk.Label(top, text="Blank: not split.", foreground="#6b7280").pack(side="left", padx=(8, 0))
        recalc_button = ttk.Button(top, text="Recalculate Breaks From Width")
        recalc_button.pack(side="right")

        bottom = ttk.Frame(window)
        bottom.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        if hasattr(self, "add_undo_controls"):
            self.add_undo_controls(window, bottom, refresh=self._close_on_undo(window, "Sheet Parts")).pack(side="left")
        summary = ttk.Label(window, text="", justify="left", wraplength=760)
        summary.pack(side="bottom", fill="x", padx=12, pady=(6, 0))

        # Repeat on Every Part is the check box column; Starts a Part says which part a column starts.
        table = CheckTable(window, [
            ("repeat", "Repeat on Every Part", 150), ("column", "Column", 280), ("width", "Width (in)", 90, "center"),
            ("part", "Part", 60, "center"), ("starts", "Starts a Part (Click)", 150, "center"),
        ], on_toggle=lambda names: [toggle_repeat(name) for name in names], selectmode="browse", stretch="column")
        table.frame.pack(fill="both", expand=True, padx=12)
        tree, sorter = table.tree, table.sorter
        ttk.Label(window, foreground="#6b7280", text=(
            "Tick Repeat to show a column on every part; click a column's Starts a Part cell to start a part "
            "there, or click it again to undo (Recalculate Breaks From Width undoes all moves)."
        )).pack(anchor="w", padx=12, pady=(4, 0))

        def read_width():
            text = width_var.get().strip()
            if not text:
                return None
            try:
                value = float(text)
            except ValueError:
                return "bad"
            return value if value > 0 else "bad"

        def refresh(_event=None):
            width = read_width()
            if width == "bad":
                summary.configure(text="Sheet width must be a positive number of inches.")
                return
            state["width"] = width
            parts, breaks = preview()
            part_of = {}
            for number, part in enumerate(parts, 1):
                for name in part["columns"]:
                    if name not in state["repeat"]:
                        part_of[name] = number
            selected = tree.selection()
            tree.delete(*tree.get_children())
            for name, column_width in columns:
                repeated = name in state["repeat"]
                part = part_of.get(name, 1 if width is not None else None)
                table.insert(name, repeated, (
                    name,
                    _inches(column_width),
                    "All" if repeated and parts else ("" if part is None else sheet_part_letter(part)),
                    f"Starts PART {sheet_part_letter(part)}" if not repeated and name in breaks and part else "",
                ))
            sorter.refreshed()
            if selected and tree.exists(selected[0]):
                tree.selection_set(selected[0])
            if width is None:
                text = "Not split: one finished schedule."
            elif not parts:
                total = sum(widths.values())
                text = f"Fits one {_inches(width)} in sheet ({_inches(round(total, 4))} in): no parts."
            else:
                lines = []
                for number, part in enumerate(parts, 1):
                    over = "  (wider than the sheet)" if part["width"] > width + 1e-9 else ""
                    lines.append(f"PART {sheet_part_letter(number)}: {_inches(part['width'])} in, "
                                 f"{', '.join(part['columns'])}{over}")
                manual = " Breaks set by hand." if state["breaks"] is not None else ""
                text = f"{len(parts)} parts on a {_inches(width)} in sheet.{manual}\n" + "\n".join(lines)
            summary.configure(text=text)

        def toggle_repeat(name):
            if name in state["repeat"]:
                state["repeat"].remove(name)
            else:
                state["repeat"] = [column for column, _width in columns
                                   if column in state["repeat"] or column == name]
            refresh()

        def toggle_break(name):
            if name in state["repeat"] or state["width"] is None:
                return
            _parts, breaks = preview()
            breaks = list(breaks)
            if name in breaks:
                breaks.remove(name)
            else:
                breaks.append(name)
            state["breaks"] = breaks
            refresh()

        def recalculate():
            state["breaks"] = None
            refresh()

        def on_click(event):
            # The check box column is the table's (CheckTable); this handles Starts a Part.
            if tree.identify_region(event.x, event.y) != "cell" or tree.identify_column(event.x) != "#4":
                return None
            row = tree.identify_row(event.y)
            if not row:
                return None
            toggle_break(row)
            return "break"

        def ok():
            width = read_width()
            if width == "bad":
                messagebox.showerror(TITLE, "Sheet width must be a positive number of inches.", parent=window)
                return False
            self._set_schedule_sheet_parts(schedule.name, width, state["repeat"], state["breaks"])
            window.destroy()
            if on_saved is not None:
                on_saved()
            return True

        tree.bind("<Button-1>", on_click, add="+")
        width_entry.bind("<KeyRelease>", refresh)
        width_entry.bind("<FocusOut>", refresh)
        recalc_button.configure(command=recalculate)
        ttk.Button(bottom, text="Cancel", command=window.destroy).pack(side="right")
        ttk.Button(bottom, text="OK", command=ok, style="Action.TButton").pack(side="right", padx=(0, 8))
        window.bind("<Escape>", lambda _event: window.destroy())
        refresh()
        self._fit_window(window, bottom, "820x600", margin=24)

        # For tests.
        window.tree, window.table, window.width_var, window.state, window.summary = tree, table, width_var, state, summary
        window.refresh, window.toggle_repeat, window.toggle_break = refresh, toggle_repeat, toggle_break
        window.recalculate, window.ok = recalculate, ok
        return window
