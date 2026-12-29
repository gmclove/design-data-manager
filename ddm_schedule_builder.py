"""The Schedule Builder: its window, held edits (Apply/Discard), column and family editing, Schedule
Settings, the Filter and Sorting/Grouping windows and the unit format editor. Moved out of ddm_gui.py
(consolidation #6, 2026-12-07) as a mixin, like the app's other windows."""

import copy
import tkinter as tk
from tkinter import messagebox, ttk
from typing import List, Optional, Sequence

from config.revit_unit_format_definitions import describe_unit_format
from ddm_clipboard import context_menu
from ddm_dropdown import SearchableCombobox
from ddm_override_table import PROJECT_UNITS, OverrideTable, PlaceholderEntry
from ddm_tables import text as cell_text
from ddm_unit_format import open_unit_format_editor
from ddm_windows import grab, owned
from revit_parameter_manager import (
    MAX_SCHEDULE_FILTERS, MAX_SORT_GROUP_FIELDS, SCHEDULE_FILTER_PARAM, TOTALS_OPTIONS, VALUELESS_FILTER_CONDITIONS,
    Catalog, Param, can_have_unit_format, filter_condition_label, filter_conditions_for, normalized_filters,
    normalized_sorting, schedule_filter, totals_option,
)


class ScheduleBuilderWindows:
    """Mixin for ``DDMGUI``: the Schedule Builder and the windows it opens."""

    # --- schedules --------------------------------------------------------------

    def _get_schedule(self, schedule_name: str):
        schedule = self.catalog.get_schedule(schedule_name)
        if schedule is None:
            raise ValueError("Schedule not found: {}".format(schedule_name))
        return schedule

    @staticmethod
    def _get_schedule_parameter_names(schedule) -> List[str]:
        return [param.name for param in schedule.params]

    @staticmethod
    def _get_schedule_header_text(schedule, parameter_name: str) -> str:
        param = next((param for param in schedule.params if param.name == parameter_name), None)
        return parameter_name if param is None else param.header_text

    def _get_schedule_grid_column_width(self, schedule, parameter_name: str) -> float:
        param = next((param for param in schedule.params if param.name == parameter_name), None)
        return self._default_grid_column_width_in if param is None else param.grid_column_width

    def _set_schedule_column(self, schedule_name: str, parameter_name: str, header_text: str, width_text: str,
                             hidden: Optional[bool] = None):
        """Set or clear a schedule's header text and column width overrides for one column.

        ``hidden`` hides the column in the finished Revit schedule; ``None`` leaves it as is.
        """
        width_text = cell_text(width_text)
        width = None
        if width_text:
            try:
                width = Param._coerce_grid_column_width(width_text)
            except ValueError:
                raise ValueError("Width must be a finite, positive number of inches.") from None
        schedule = self._get_schedule(schedule_name)
        schedule.override_param(
            parameter_name,
            header_text=cell_text(header_text),
            grid_column_width=width,
        )
        if hidden is not None:
            schedule.set_field_hidden(parameter_name, hidden)
        self.validate_all()

    def _open_param_unit_format_editor(self, param):
        """The Unit Format editor for a parameter's default, used by schedules without an override."""
        def save(options):
            param.unit_format = options
            self.validate_all()

        self._open_unit_format_editor(self.root, param, param.unit_format, "Parameter Unit Format", save)

    def _open_unit_format_editor(
        self, parent, parameter, initial_options, title, on_save, allow_project_default=False,
    ):
        """The Unit Format window (``ddm_unit_format``), laid out like Revit's Format window."""
        return open_unit_format_editor(
            parent, parameter, initial_options, title, on_save, allow_project_default=allow_project_default,
        )

    def _schedule_format_rows(self, schedule, parameter_names: Sequence[str], column_parameter) -> List[dict]:
        """The Unit Format rows under the Schedule Builder's headers: the format this schedule uses
        (its own, or in gray the parameter's or Revit's project units it follows), then the
        parameter's default. Combined columns have no unit format: shaded."""
        own, defaults = [], []
        for name in parameter_names:
            parameter = column_parameter(name)
            if parameter is None or getattr(parameter, "is_combined", False):
                own.append(self._table_cell("", "none"))
                defaults.append(self._table_cell("", "none"))
                continue
            if not can_have_unit_format(parameter.dtype):
                # Text, Integer, Yes/No: Revit has no unit format for them (user, 2026-12-14).
                own.append(self._table_cell("No Unit Format", "none"))
                defaults.append(self._table_cell("No Unit Format", "none"))
                continue
            default = getattr(parameter, "unit_format", None)
            default_text = describe_unit_format(parameter.dtype, default) or PROJECT_UNITS
            override = schedule.unit_format_overrides.get(name)
            if override is not None:
                own.append(self._table_cell(describe_unit_format(parameter.dtype, override), "set", True))
            else:
                own.append(self._table_cell(default_text, "inherited", True))
            defaults.append(self._table_cell(default_text, "set" if default is not None else "inherited", True))
        return [{"label": "Unit Format", "cells": own}, {"label": "Default Unit Format", "cells": defaults}]

    def _schedule_width_cells(self, schedule, parameter_names: Sequence[str]) -> List[dict]:
        """The Column Width row: each column's width here, in gray when it's the parameter's."""
        return [
            self._table_cell(
                f"{self._get_schedule_grid_column_width(schedule, name):g}",
                "set" if name in schedule.grid_column_width_overrides else "inherited",
                True,
            )
            for name in parameter_names
        ]

    def _edit_schedule_width(self, table: "OverrideTable", schedule, column_index: int, on_changed):
        """Edit a column's width in this schedule in place. Blank goes back to the parameter's."""
        parameter_name = table.parameter_names[column_index]
        override = schedule.grid_column_width_overrides.get(parameter_name)
        current = "" if override is None else f"{override:g}"

        def commit(text):
            if cell_text(text) == current:
                return
            try:
                self._set_schedule_column(
                    schedule.name, parameter_name, schedule.header_text_overrides.get(parameter_name, ""), text,
                )
            except ValueError as exc:
                messagebox.showerror("Invalid value", str(exc), parent=table.winfo_toplevel())
                return
            on_changed()

        def edit_next():
            if column_index + 1 < len(table.parameter_names):
                self._edit_schedule_width(table, schedule, column_index + 1, on_changed)

        return table.start_cell_edit(
            None,
            column_index,
            current,
            commit,
            placeholder="Blank Uses Parameter Default Column Width",
            on_tab=edit_next,
            bbox=table.width_cell_bbox(column_index),
        )

    def _set_schedule_column_hidden(self, schedule_name: str, parameter_name: str, hidden: bool):
        """Hide a column in the finished Revit schedule; the working schedule still shows it."""
        self._get_schedule(schedule_name).set_field_hidden(parameter_name, hidden)
        self.validate_all()

    def _set_schedule_settings(self, schedule_name: str, filter_value: str, itemize: bool, view_template: str):
        """Set a schedule's filter value (blank means its name), itemizing and view template."""
        schedule = self._get_schedule(schedule_name)
        filter_value = cell_text(filter_value)
        schedule.filter_value = None if not filter_value or filter_value == schedule.name else filter_value
        schedule.itemize = bool(itemize)
        schedule.view_template = cell_text(view_template) or None
        self.validate_all()

    def _build_schedule_settings(self, parent, schedule):
        """The Schedule Settings box: filter value, Itemize Every Instance and view template.

        Each change is saved as soon as the box loses focus, Enter is pressed or the
        checkbox is clicked.
        """
        box = ttk.LabelFrame(parent, text="Schedule Settings", padding=8)
        box.columnconfigure(2, weight=1)

        ttk.Label(box, text="Schedule Filter", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(box, text=f"{SCHEDULE_FILTER_PARAM} =").grid(row=0, column=1, sticky="w", padx=(12, 6))
        filter_entry = PlaceholderEntry(box, placeholder=f"{schedule.name} (Overrides Every Family in the Schedule)")
        if schedule.filter_value:
            filter_entry.insert(0, schedule.filter_value)
        filter_entry.grid(row=0, column=2, sticky="ew", pady=2)

        # The rest of Revit's Filter tab (2026-12-22): its other rules and Filter by sheet, in its own window.
        filters_row = ttk.Frame(box)
        filters_row.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(12, 0), pady=2)
        filters_label = ttk.Label(filters_row, text=schedule.filters_summary())

        def filters_saved():
            filters_label.configure(text=schedule.filters_summary())
            filter_entry.delete(0, "end")
            if schedule.filter_value:
                filter_entry.insert(0, schedule.filter_value)
            filter_entry._show_if_empty()

        ttk.Button(
            filters_row, text="Filter...",
            command=lambda: self._open_filter_window(box.winfo_toplevel(), schedule, filters_saved),
        ).pack(side="left")
        filters_label.pack(side="left", padx=(8, 0))
        box.filters_label = filters_label  # for tests

        # Sorting/Grouping (with Itemize Every Instance) is its own window, as in Revit.
        ttk.Label(box, text="Sorting/Grouping", style="Section.TLabel").grid(row=2, column=0, sticky="w")
        sorting_row = ttk.Frame(box)
        sorting_row.grid(row=2, column=1, columnspan=2, sticky="ew", padx=(12, 0), pady=2)
        sorting_label = ttk.Label(sorting_row, text=schedule.sorting_summary())
        ttk.Button(
            sorting_row, text="Sorting/Grouping...",
            command=lambda: self._open_sorting_window(
                box.winfo_toplevel(), schedule, lambda: sorting_label.configure(text=schedule.sorting_summary())),
        ).pack(side="left")
        sorting_label.pack(side="left", padx=(8, 0))
        box.sorting_label = sorting_label  # for tests

        ttk.Label(box, text="View Template", style="Section.TLabel").grid(row=3, column=0, sticky="w")
        template_entry = PlaceholderEntry(box, placeholder="None (Name of a Revit Schedule View Template)")
        if schedule.view_template:
            template_entry.insert(0, schedule.view_template)
        template_entry.grid(row=3, column=1, columnspan=2, sticky="ew", padx=(12, 0), pady=2)

        ttk.Label(box, text="Schedule Notes", style="Section.TLabel").grid(row=4, column=0, sticky="w")
        notes_row = ttk.Frame(box)
        notes_row.grid(row=4, column=1, columnspan=2, sticky="ew", padx=(12, 0), pady=2)
        notes_count = ttk.Label(notes_row)
        notes_count.pack(side="left", padx=(8, 0))

        def update_notes_count():
            count = len(schedule.active_comments())
            notes_count.configure(text=f"{count} note{'s' if count != 1 else ''}")

        def notes_changed():
            self.validate_all()
            update_notes_count()

        ttk.Button(
            notes_row, text="Manage Notes...",
            command=lambda: self._open_schedule_notes_window(
                box.winfo_toplevel(), schedule, on_changed=notes_changed,
            ),
        ).pack(side="left")
        update_notes_count()

        # A schedule too wide for a sheet: split into parts kept in step with it.
        ttk.Label(box, text="Sheet Parts", style="Section.TLabel").grid(row=5, column=0, sticky="w")
        parts_row = ttk.Frame(box)
        parts_row.grid(row=5, column=1, columnspan=2, sticky="ew", padx=(12, 0), pady=2)
        parts_label = ttk.Label(parts_row, text=schedule.sheet_parts_summary())
        ttk.Button(
            parts_row, text="Sheet Parts...",
            command=lambda: self._open_sheet_parts_window(
                box.winfo_toplevel(), schedule, lambda: parts_label.configure(text=schedule.sheet_parts_summary())),
        ).pack(side="left")
        parts_label.pack(side="left", padx=(8, 0))
        box.parts_label = parts_label  # for tests

        def save(_event=None):
            current = (schedule.filter_value or "", schedule.view_template or "")
            wanted = (filter_entry.get().strip(), template_entry.get().strip())
            if wanted[0] == schedule.name:
                wanted = ("",) + wanted[1:]
            if wanted != current:
                self._set_schedule_settings(schedule.name, wanted[0], schedule.itemize, wanted[1])

        for entry in (filter_entry, template_entry):
            entry.bind("<Return>", save, add="+")
            entry.bind("<FocusOut>", save, add="+")
        box.save = save  # for tests
        return box

    def _set_schedule_filters(self, schedule_name: str, filter_value: str, filters: list, filter_by_sheet: bool):
        """Set a schedule's Filter tab: the filter value (blank means its name), its other rules and Filter by sheet."""
        schedule = self._get_schedule(schedule_name)
        schedule.set_filters(filters, filter_by_sheet)
        filter_value = cell_text(filter_value)
        schedule.filter_value = None if not filter_value or filter_value == schedule.name else filter_value
        self.validate_all()

    def _open_filter_window(self, parent, schedule, on_saved=None):
        """The Filter window, laid out and worded like Revit's Filter tab (user, 2026-12-22).

        Filter by sheet, then eight rules of column, condition and value. The first is always
        IPS_GROUP_Schedule_Name equals the filter value (its value can be set here); the others filter by the
        schedule's columns, hidden ones too. A rule is available once the one above it filters by something,
        and its value once its condition takes one. OK saves; Cancel doesn't.
        """
        none = "(none)"
        columns = [name for name in self._get_schedule_parameter_names(schedule)
                   if name in set(schedule.filterable_column_names())]

        def dtype_of(name):
            return getattr(self.catalog.get_column(name), "dtype", None)

        def condition_labels(name, current=None):
            labels = [filter_condition_label(condition) for condition in filter_conditions_for(dtype_of(name))]
            if current and current not in labels:
                labels.append(current)  # one Revit has that this column wouldn't offer: kept
            return labels

        window = tk.Toplevel(parent)
        window.title("Filter")
        owned(window, parent, fixed_size=True)
        grab(window)
        body = ttk.Frame(window, padding=(12, 12, 12, 0))
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        by_sheet_var = tk.BooleanVar(value=schedule.filter_by_sheet)
        ttk.Checkbutton(body, text="Filter by sheet", variable=by_sheet_var).grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 10))

        # The first rule: the filter value's own. Its column and condition can't change.
        ttk.Label(body, text="Filter by:").grid(row=1, column=0, sticky="w", pady=2)
        own_combo = SearchableCombobox(body, values=[SCHEDULE_FILTER_PARAM], width=34)
        own_combo.set(SCHEDULE_FILTER_PARAM)
        own_combo.state(["disabled"])
        own_combo.grid(row=1, column=1, sticky="ew", padx=(8, 8), pady=2)
        own_condition = SearchableCombobox(body, values=[filter_condition_label("Equal")], width=26)
        own_condition.set(filter_condition_label("Equal"))
        own_condition.state(["disabled"])
        own_condition.grid(row=1, column=2, sticky="ew", padx=(0, 8), pady=2)
        own_value = PlaceholderEntry(body, placeholder=schedule.name, width=30)
        if schedule.filter_value:
            own_value.insert(0, schedule.filter_value)
        own_value.grid(row=1, column=3, sticky="ew", pady=2)

        rules = []
        for index in range(MAX_SCHEDULE_FILTERS - 1):
            saved = schedule.filters[index] if index < len(schedule.filters) else None
            parameter = saved["parameter"] if saved else none
            rule = {
                "saved": saved,
                "parameter": tk.StringVar(value=parameter),
                "condition": tk.StringVar(value=filter_condition_label(saved["condition"]) if saved else
                                          filter_condition_label("Equal")),
                "value": tk.StringVar(value=saved["value"] if saved else ""),
            }
            row = index + 2
            rule["label"] = ttk.Label(body, text="And:")
            rule["label"].grid(row=row, column=0, sticky="w", pady=2)
            rule["combo"] = SearchableCombobox(body, textvariable=rule["parameter"], values=[none] + columns,
                                               state="readonly", width=34)
            rule["combo"].grid(row=row, column=1, sticky="ew", padx=(8, 8), pady=2)
            rule["condition_combo"] = SearchableCombobox(
                body, textvariable=rule["condition"], state="readonly", width=26,
                values=condition_labels(parameter, rule["condition"].get()) if saved else [])
            rule["condition_combo"].grid(row=row, column=2, sticky="ew", padx=(0, 8), pady=2)
            rule["value_combo"] = ttk.Combobox(body, textvariable=rule["value"], width=30)
            rule["value_combo"].grid(row=row, column=3, sticky="ew", pady=2)
            rules.append(rule)

        def enable(widget, on, readonly=False):
            widget.state(["!disabled"] if on else ["disabled"])
            if on and readonly:
                widget.state(["readonly"])

        def column_changed(rule):
            # A new column: its data type's conditions, keeping the condition when it still applies.
            name = rule["parameter"].get()
            labels = condition_labels(name) if name != none else []
            rule["condition_combo"].configure(values=labels)
            if labels and rule["condition"].get() not in labels:
                rule["condition"].set(labels[0])
            rule["value_combo"].configure(values=["Yes", "No"] if dtype_of(name) == "Yes/No" else [])
            refresh()

        def refresh(*_args):
            # As in Revit: a rule is available once the one above filters by something; its condition once it
            # filters by something itself; its value once the condition takes one.
            available = True
            for rule in rules:
                chosen = available and rule["parameter"].get() != none
                enable(rule["label"], available)
                enable(rule["combo"], available, readonly=True)
                enable(rule["condition_combo"], chosen, readonly=True)
                condition = schedule_filter("x", rule["condition"].get())["condition"] if chosen else None
                enable(rule["value_combo"], chosen and condition not in VALUELESS_FILTER_CONDITIONS)
                available = chosen

        for rule in rules:
            rule["parameter"].trace_add("write", lambda *_args, rule=rule: column_changed(rule))
            rule["condition"].trace_add("write", refresh)
            name = rule["parameter"].get()
            rule["value_combo"].configure(values=["Yes", "No"] if dtype_of(name) == "Yes/No" else [])
        refresh()

        def chosen_filters():
            filters = []
            for rule in rules:
                parameter = rule["parameter"].get()
                if parameter == none:
                    break  # the rules below a (none) are unavailable, as in Revit
                saved = rule["saved"]
                # A rule read from Revit keeps how Revit holds its value while it stays on the same column.
                kind = saved.get("kind") if saved and saved["parameter"] == parameter else None
                filters.append(schedule_filter(parameter, rule["condition"].get(), rule["value"].get(), kind))
            return filters

        def ok():
            try:
                filters = chosen_filters()
            except ValueError as exc:
                messagebox.showerror("Filter", str(exc), parent=window)
                return
            value = own_value.get().strip()
            value = "" if value == schedule.name else value
            unchanged = (
                normalized_filters(filters, by_sheet_var.get())
                == normalized_filters(schedule.filters, schedule.filter_by_sheet)
                and [rule.get("kind") for rule in filters] == [rule.get("kind") for rule in schedule.filters]
                and value == (schedule.filter_value or "")
            )
            if not unchanged:
                try:
                    self._set_schedule_filters(schedule.name, value, filters, by_sheet_var.get())
                except ValueError as exc:
                    messagebox.showerror("Filter", str(exc), parent=window)
                    return
            window.destroy()
            if not unchanged and on_saved is not None:
                on_saved()

        buttons = ttk.Frame(window, padding=(12, 8, 12, 12))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Cancel", command=window.destroy).pack(side="right")
        ttk.Button(buttons, text="OK", command=ok, style="Action.TButton").pack(side="right", padx=(0, 8))
        window.bind("<Escape>", lambda _event: window.destroy())
        window.rules = rules  # for tests
        window.by_sheet_var, window.own_value = by_sheet_var, own_value
        window.ok = ok
        return window

    def _set_schedule_sorting(self, schedule_name: str, sorting: dict, itemize: bool):
        """Set a schedule's Sorting/Grouping: its Sort by and Then by levels, grand totals and Itemize."""
        schedule = self._get_schedule(schedule_name)
        schedule.set_sorting(
            sorting["sort_group_fields"], sorting["show_grand_total"], sorting["show_grand_total_title"],
            sorting["show_grand_total_count"], sorting["grand_total_title"], itemize=itemize,
        )
        self.validate_all()

    def _open_sorting_window(self, parent, schedule, on_saved=None):
        """The Sorting/Grouping window, laid out and worded like Revit's Sorting/Grouping tab.

        Sort by and three Then by levels, each with Ascending or Descending, Header, Footer (with
        what it shows) and Blank line; Grand totals with its own title; Itemize every instance.
        A level is available once the one above it sorts by something. OK saves; Cancel doesn't.
        """
        none = "(none)"
        totals_choices = list(TOTALS_OPTIONS)
        columns = [name for name in self._get_schedule_parameter_names(schedule)
                   if name in set(schedule.sortable_column_names())]

        window = tk.Toplevel(parent)
        window.title("Sorting/Grouping")
        owned(window, parent, fixed_size=True)
        grab(window)
        body = ttk.Frame(window, padding=(12, 12, 12, 0))
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        levels = []
        for index in range(MAX_SORT_GROUP_FIELDS):
            saved = schedule.sort_group_fields[index] if index < len(schedule.sort_group_fields) else None
            footer_title = saved["show_footer_title"] if saved else True
            footer_count = saved["show_footer_count"] if saved else True
            level = {
                "parameter": tk.StringVar(value=saved["parameter"] if saved else none),
                "order": tk.StringVar(value="descending" if saved and saved["descending"] else "ascending"),
                "header": tk.BooleanVar(value=bool(saved and saved["show_header"])),
                "footer": tk.BooleanVar(value=bool(saved and saved["show_footer"])),
                "footer_option": tk.StringVar(value=totals_option(footer_title, footer_count)),
                "blank_line": tk.BooleanVar(value=bool(saved and saved["show_blank_line"])),
            }
            row = index * 2
            top = 0 if index == 0 else 14
            level["label"] = ttk.Label(body, text="Sort by:" if index == 0 else "Then by:")
            level["label"].grid(row=row, column=0, sticky="w", pady=(top, 2))
            level["combo"] = SearchableCombobox(body, textvariable=level["parameter"], values=[none] + columns,
                                          state="readonly", width=34)
            level["combo"].grid(row=row, column=1, columnspan=2, sticky="ew", padx=(8, 12), pady=(top, 2))
            level["ascending"] = ttk.Radiobutton(body, text="Ascending", variable=level["order"], value="ascending")
            level["ascending"].grid(row=row, column=3, sticky="w", pady=(top, 2))
            level["descending"] = ttk.Radiobutton(body, text="Descending", variable=level["order"], value="descending")
            level["descending"].grid(row=row, column=4, sticky="w", padx=(12, 0), pady=(top, 2))
            level["header_check"] = ttk.Checkbutton(body, text="Header", variable=level["header"])
            level["header_check"].grid(row=row + 1, column=0, sticky="w", padx=(16, 0))
            level["footer_check"] = ttk.Checkbutton(body, text="Footer:", variable=level["footer"])
            level["footer_check"].grid(row=row + 1, column=1, sticky="w", padx=(8, 0))
            level["footer_combo"] = SearchableCombobox(body, textvariable=level["footer_option"], values=totals_choices,
                                                 state="readonly", width=22)
            level["footer_combo"].grid(row=row + 1, column=2, sticky="ew", padx=(0, 12))
            level["blank_check"] = ttk.Checkbutton(body, text="Blank line", variable=level["blank_line"])
            level["blank_check"].grid(row=row + 1, column=4, sticky="w", padx=(12, 0))
            levels.append(level)

        totals_row = MAX_SORT_GROUP_FIELDS * 2
        grand_var = tk.BooleanVar(value=schedule.show_grand_total)
        grand_option = tk.StringVar(value=totals_option(schedule.show_grand_total_title, schedule.show_grand_total_count))
        grand_title = tk.StringVar(value=schedule.grand_total_title)
        ttk.Checkbutton(body, text="Grand totals:", variable=grand_var).grid(
            row=totals_row, column=0, sticky="w", pady=(18, 2))
        grand_combo = SearchableCombobox(body, textvariable=grand_option, values=totals_choices, state="readonly", width=34)
        grand_combo.grid(row=totals_row, column=1, columnspan=2, sticky="ew", padx=(8, 12), pady=(18, 2))
        title_label = ttk.Label(body, text="Custom grand total title:")
        title_label.grid(row=totals_row + 1, column=1, columnspan=2, sticky="w", padx=(8, 0), pady=(6, 2))
        title_entry = ttk.Entry(body, textvariable=grand_title, width=34)
        title_entry.grid(row=totals_row + 2, column=1, columnspan=2, sticky="ew", padx=(8, 12))
        itemize_var = tk.BooleanVar(value=schedule.itemize)
        ttk.Checkbutton(body, text="Itemize every instance", variable=itemize_var).grid(
            row=totals_row + 3, column=0, columnspan=3, sticky="w", pady=(18, 12))

        def enable(widget, on, readonly=False):
            widget.state(["!disabled"] if on else ["disabled"])
            if on and readonly:
                widget.state(["readonly"])

        def refresh(*_args):
            # As in Revit: a level is available once the one above sorts by something; its options
            # once it sorts by something itself; the footer's choice once Footer is ticked.
            available = True
            for level in levels:
                chosen = available and level["parameter"].get() != none
                enable(level["label"], available)
                enable(level["combo"], available, readonly=True)
                for key in ("ascending", "descending", "header_check", "footer_check", "blank_check"):
                    enable(level[key], chosen)
                enable(level["footer_combo"], chosen and level["footer"].get(), readonly=True)
                available = chosen
            enable(grand_combo, grand_var.get(), readonly=True)
            title_on = grand_var.get() and TOTALS_OPTIONS[grand_option.get()][0]
            enable(title_label, title_on)
            enable(title_entry, title_on)

        for level in levels:
            for key in ("parameter", "footer"):
                level[key].trace_add("write", refresh)
        for variable in (grand_var, grand_option):
            variable.trace_add("write", refresh)
        refresh()

        def chosen_sorting():
            fields = []
            for level in levels:
                parameter = level["parameter"].get()
                if parameter == none:
                    break  # the levels below a (none) are unavailable, as in Revit
                show_title, show_count = TOTALS_OPTIONS[level["footer_option"].get()]
                fields.append({
                    "parameter": parameter,
                    "descending": level["order"].get() == "descending",
                    "show_header": level["header"].get(),
                    "show_footer": level["footer"].get(),
                    "show_footer_title": show_title,
                    "show_footer_count": show_count,
                    "show_blank_line": level["blank_line"].get(),
                })
            show_title, show_count = TOTALS_OPTIONS[grand_option.get()]
            return {
                "sort_group_fields": fields,
                "show_grand_total": grand_var.get(),
                "show_grand_total_title": show_title,
                "show_grand_total_count": show_count,
                "grand_total_title": grand_title.get(),
            }

        def ok():
            sorting = chosen_sorting()
            unchanged = (
                normalized_sorting(sorting) == normalized_sorting(schedule.sorting_dict())
                and itemize_var.get() == schedule.itemize
            )
            if not unchanged:
                try:
                    self._set_schedule_sorting(schedule.name, sorting, itemize_var.get())
                except ValueError as exc:
                    messagebox.showerror("Sorting/Grouping", str(exc), parent=window)
                    return
            window.destroy()
            if not unchanged and on_saved is not None:
                on_saved()

        buttons = ttk.Frame(window, padding=(12, 8, 12, 12))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Cancel", command=window.destroy).pack(side="right")
        ttk.Button(buttons, text="OK", command=ok, style="Action.TButton").pack(side="right", padx=(0, 8))
        window.bind("<Escape>", lambda _event: window.destroy())
        window.levels = levels  # for tests
        window.grand_var, window.grand_option, window.grand_title = grand_var, grand_option, grand_title
        window.itemize_var = itemize_var
        window.ok = ok
        return window

    def _rename_schedule(self, schedule_name: str, new_name: str):
        """Rename a schedule; raises ``ValueError`` for a blank or taken name."""
        self._get_schedule(schedule_name).name = cell_text(new_name)
        self.validate_all()

    def _build_schedule_name_entry(self, parent, form, schedule):
        """The schedule window's title as an editable name: Enter or clicking away renames, Escape undoes.

        A rename reopens the window under the new name.
        """
        name_var = tk.StringVar(value=schedule.name)
        entry = ttk.Entry(parent, textvariable=name_var, font=("Segoe UI", 18, "bold"))
        renaming = False

        def rename(_event=None):
            nonlocal renaming
            new_name = name_var.get().strip()
            if renaming or new_name == schedule.name:
                return
            renaming = True
            old_name = schedule.name
            try:
                self._rename_schedule(old_name, new_name)
            except ValueError as exc:
                messagebox.showwarning("Rename Schedule", str(exc), parent=form)
                name_var.set(old_name)
                renaming = False
                return
            self._show_messages([f"Renamed schedule '{old_name}' to '{new_name}'."])
            session = self._builder_session()
            if session is not None:
                session["form"] = None  # reopened under the new name, keeping the held edits
            # Built hidden and swapped in for this one: no flash (user, 2026-12-29).
            self._open_schedule_window(new_name, {"geometry": form.geometry(), "selected": [], "replacing": form})

        entry.bind("<Return>", rename)
        entry.bind("<FocusOut>", rename)
        entry.bind("<Escape>", lambda _event: name_var.set(schedule.name))
        entry.rename = rename  # for tests
        return entry

    def _link_schedule_families(self, schedule_name: str, family_names: Sequence[str]):
        """Add families to a schedule; ones already in it are left as they are."""
        schedule = self._get_schedule(schedule_name)
        for family_name in family_names:
            fam = self.catalog.get_family(family_name)
            if fam is None:
                raise ValueError("Family not found: {}".format(family_name))
            if schedule.get_family(family_name) is None:
                schedule.add_family(fam)
        self.validate_all()

    def _unlink_schedule_family(self, schedule_name: str, family_name: str):
        """Take a family out of a schedule, with its Schedule Default Values for that family."""
        self._get_schedule(schedule_name).remove_family(family_name)
        self.validate_all()

    def _add_schedule_parameters(self, schedule_name: str, parameter_names: Sequence[str], after=None):
        """Add catalog parameters as schedule columns, after column ``after`` or at the end."""
        self._get_schedule(schedule_name).add_columns(parameter_names, after=after)
        self.validate_all()

    def _remove_schedule_parameters(self, schedule_name: str, parameter_names: Sequence[str]):
        """Take columns out of a schedule, with their settings and Schedule Default Values."""
        self._get_schedule(schedule_name).remove_columns(parameter_names)
        self.validate_all()

    def _move_schedule_parameters(self, schedule_name: str, parameter_names: Sequence[str], step: int) -> bool:
        """Move columns one place left (-1) or right (+1); ``False`` if they're already at that end."""
        moved = self._get_schedule(schedule_name).move_columns(parameter_names, step)
        if moved:
            self.validate_all()
        return moved

    def _build_schedule_edit_buttons(self, parent, schedule, get_table, on_change):
        """Add Parameter..., Remove Parameter, Move Left, Move Right, Add Family..., Remove Family
        and Add Section..., with a label naming the sections the schedule uses.

        The Remove and Move buttons act on the columns or families selected in the
        table (``get_table()``, which may be ``None`` when the schedule has no columns).
        ``on_change(selected_parameters=())`` runs after a change.
        """
        bar = ttk.Frame(parent)

        def selected(kind):
            table = get_table()
            if table is None:
                return []
            return table.get_selected_parameter_names() if kind == "parameter" else table.get_selected_family_names()

        def add_parameters():
            columns = {param.name for param in schedule.params}
            choices = [
                (combined.name, f"{combined.name} Combined {combined.header_text} {combined.pattern()}")
                for combined in self.catalog.combined_params
            ] + [
                (param.name, f"{param.name} {param.header_text or ''} {param.group_under or ''}")
                for param in self.catalog.params
            ]
            after = (selected("parameter") or [None])[-1]

            def add(names):
                try:
                    self._add_schedule_parameters(schedule.name, names, after=after)
                except ValueError as exc:
                    messagebox.showwarning("Add Parameters", str(exc), parent=bar)
                    return
                on_change()

            hint = (
                f"Added to the right of {after}." if after
                else "Added at the right end (select a column first to add to its right)."
            )

            def create_new():
                # Create New... (user, 2026-12-28): the Add Parameter window; the new parameter joins the schedule.
                window = self._open_param_name_builder(on_added=lambda param: add([param.name]))
                if window is not None:
                    owned(window, bar.winfo_toplevel())
                return window

            picker = self._pick_names(
                bar.winfo_toplevel(), f"Add Parameters to {schedule.name}", choices, add, hint,
                disabled_names=columns, other_buttons=[("Create New...", create_new)],
            )
            picker.create_new = create_new  # for tests
            return picker

        def remove_parameters():
            names = selected("parameter")
            if not names:
                messagebox.showinfo(
                    "Remove Parameters", "Select the columns to remove first: click their headers or names.",
                    parent=bar,
                )
                return
            # A section comes whole (user, 2026-12-23): its columns are hidden here, or taken out of the section.
            in_sections = [name for name in names if self.catalog.section_of_column(schedule, name) is not None]
            if in_sections:
                if not self._remove_section_columns(bar.winfo_toplevel(), schedule, in_sections):
                    return
                names = [name for name in names if name not in in_sections]
                if not names:
                    on_change(in_sections)
                    return
            if not messagebox.askyesno(
                "Remove Parameters",
                "Remove these columns from the schedule? Their column settings and Schedule Default "
                "Values go with them:\n\n" + "\n".join(names),
                parent=bar,
            ):
                return
            self._remove_schedule_parameters(schedule.name, names)
            on_change()

        def move(step):
            names = selected("parameter")
            if not names:
                messagebox.showinfo(
                    "Move Parameters", "Select the columns to move first: click their headers or names, or a "
                    "section's band.", parent=bar,
                )
                return
            moved = self._move_selection(bar.winfo_toplevel(), schedule, names, step)
            if moved:
                on_change(moved)

        def add_families():
            linked = {fam.name for fam in schedule.fams}
            choices = [
                (fam.name, f"{fam.name} {fam.category or ''} {fam.description or ''}")
                for fam in self.catalog.families if fam.name not in linked
            ]

            def add(names):
                self._link_schedule_families(schedule.name, names)
                on_change()

            def create_new():
                # Create New... (user, 2026-12-28): the Add Family window; the new family joins the schedule.
                window = self._open_add_family_window(on_added=lambda fam: add([fam.name]))
                if window is not None:
                    owned(window, bar.winfo_toplevel())
                return window

            picker = self._pick_names(bar.winfo_toplevel(), f"Add Families to {schedule.name}", choices, add,
                                      other_buttons=[("Create New...", create_new)])
            picker.create_new = create_new  # for tests
            return picker

        def remove_families():
            names = selected("family")
            if not names:
                messagebox.showinfo(
                    "Remove Families", "Select the families to remove first: click their names on the left.",
                    parent=bar,
                )
                return
            message = "Remove these families from the schedule?\n\n" + "\n".join(names)
            if any(schedule.family_overrides.get(name) for name in names):
                message += "\n\nTheir Schedule Default Values in this schedule are deleted with them."
            if not messagebox.askyesno("Remove Families", message, parent=bar):
                return
            for name in names:
                self._unlink_schedule_family(schedule.name, name)
            on_change()

        def add_section():
            after = (selected("parameter") or [None])[-1]
            return self._add_section_to_schedule(bar.winfo_toplevel(), schedule, after, on_change)

        for text, command in (
            ("Add Parameter...", add_parameters), ("Remove Parameter", remove_parameters),
            ("◀ Move Left", lambda: move(-1)), ("Move Right ▶", lambda: move(1)),
            ("Add Family...", add_families), ("Remove Family", remove_families),
            ("Add Section...", add_section),
        ):
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=(0, 6))
        sections_label = ttk.Label(bar)
        sections_label.pack(side="left", padx=(6, 0))

        def refresh_sections():
            used = [section.name for section, _use in schedule._used_sections()]
            # The Section row names them; here, just how many (user, 2026-12-23: the list ran off the window).
            sections_label.configure(text=f"Sections: {len(used)} (named in the Section row)" if used else "")

        refresh_sections()
        bar.refresh_sections = refresh_sections
        # For tests.
        bar.add_parameters, bar.remove_parameters = add_parameters, remove_parameters
        bar.add_families, bar.remove_families = add_families, remove_families
        bar.add_section = add_section
        bar.move = move
        return bar

    def _open_swap_column(self, table, schedule_name, column_index, on_columns_changed, rename):
        """Clicking a column's Name in the Schedule Builder: pick a parameter to put in its place."""
        schedule = self._get_schedule(schedule_name)
        old_name = table.parameter_names[column_index]
        columns = {param.name for param in schedule.params}
        choices = [
            (combined.name, f"{combined.name} Combined {combined.header_text} {combined.pattern()}")
            for combined in self.catalog.combined_params
        ] + [
            (param.name, f"{param.name} {param.header_text or ''} {param.group_under or ''}")
            for param in self.catalog.params
        ]
        parent = table.winfo_toplevel()

        def swap(names):
            try:
                self._swap_schedule_column(schedule_name, old_name, names[0])
            except ValueError as exc:
                messagebox.showwarning("Swap Parameter", str(exc), parent=parent)
                return
            if on_columns_changed is not None:
                on_columns_changed("name")

        hint = (f"Puts the parameter you pick in place of {old_name}, keeping the column's place, header group, "
                "hidden setting and width. Its header override and Schedule Default Values go.")
        return self._pick_names(
            parent, f"Swap {old_name} for Another Parameter", choices, swap, hint, single=True, action="Swap",
            other_buttons=[("Edit Parameter Instead...", rename)], disabled_names=columns,
        )

    # --- sections shown in the Schedule Builder (user, 2026-12-23) -----------------

    def _section_colour(self, section):
        """A section keeps its colour wherever it moves or shows: picked by its place in the database's list."""
        return next((index for index, item in enumerate(self.catalog.sections) if item.guid == section.guid), 0)

    def _nested_section_bands(self, section, present, level=0, hidden=(), top=True, name=None, members=None):
        """Bands for ``section`` and, a level down each, the sections inside it (user, 2026-12-28: nested
        sections shown like the group levels). ``present``: the columns the table has. ``members`` stands in
        for the section's own (an unsaved draft in the section window); ``name`` for its name."""
        names = [item for item in (section.parameter_names if members is None else self._members_names(members))
                 if item in present]
        if not names:
            return []
        inner = [self.catalog.get_section_by_guid(member["section"])
                 for member in (section.members if members is None else members) if isinstance(member, dict)]
        inner = [item for item in inner if item is not None]
        title = name or section.name
        lines = [f"Section: {title} ({len(names)} columns)"]
        if level:
            lines.append(f"Inside the section above it (level {level + 1}).")
        if section.caption and members is None:
            lines.append(f"Caption: {section.caption}")
        if inner:
            lines.append("Includes: " + ", ".join(item.name for item in inner))
        if hidden is not None:
            shown_hidden = [item for item in names if item in hidden]
            if shown_hidden:
                lines.append(f"Hidden here: {len(shown_hidden)} of {len(names)}")
        lines.append("Click to select it; right-click for more." if top else "Click to select its columns.")
        bands = [{"name": title, "parameter_names": names, "tooltip": "\n".join(lines), "guid": section.guid,
                  "colour": self._section_colour(section), "level": level, "top": top}]
        for item in inner:
            bands += self._nested_section_bands(item, present, level + 1, hidden, top=False)
        return bands

    def _members_names(self, members):
        names = []
        for member in members:
            if isinstance(member, dict):
                inner = self.catalog.get_section_by_guid(member["section"])
                names += inner.parameter_names if inner is not None else []
            else:
                names.append(member)
        return names

    def _schedule_section_bands(self, schedule):
        """The Schedule Builder's Section rows: one band per section the schedule uses, over its columns, and
        the sections inside each on the rows below. Hovering names a section's caption, the sections inside it
        and how many of its columns are hidden here."""
        present = {param.name for param in schedule.params}
        bands = []
        for section, _names in schedule.section_blocks():
            bands += self._nested_section_bands(section, present, hidden=schedule.hidden_field_names)
        return bands

    def _section_band_menu(self, form, schedule, band, x_root, y_root, refresh, reopen):
        """Right-click on a section band: open the section, show or hide its columns here, or stop using it."""
        section = self.catalog.get_section_by_guid(band["guid"])
        if section is None:
            return None
        names = list(band["parameter_names"])
        hidden = [name for name in names if name in schedule.hidden_field_names]

        def set_hidden(value):
            for name in names:
                schedule.set_field_hidden(name, value)
            self.validate_all()
            refresh()

        def open_section():
            window = self.open_section_window(section, on_saved=lambda _section: reopen())
            owned(window, form)
            return window


        def stop_using(remove):
            what = ("Remove section '{0}' and its {1} columns from '{2}'?" if remove else
                    "Stop using section '{0}' in '{2}'? Its {1} columns stay as the schedule's own, and section "
                    "edits no longer reach them.").format(section.name, len(band["parameter_names"]), schedule.name)
            if not messagebox.askyesno("Remove Section" if remove else "Stop Using Section", what, parent=form):
                return
            (schedule.remove_section if remove else schedule.detach_section)(section)
            self.validate_all()
            refresh()

        linked = band.get("top", True)
        menu = context_menu(form, [
            (f"Open Section '{section.name}'...", open_section),
            (f"Show All {len(names)} Columns Here", (lambda: set_hidden(False)) if hidden else None),
            ("Hide All Its Columns Here", (lambda: set_hidden(True)) if len(hidden) < len(names) else None),
            # The schedule links to the outermost section only: change a section inside it there.
            ("Stop Using Section (Keep Columns)...", (lambda: stop_using(False)) if linked else None),
            ("Remove Section From Schedule...", (lambda: stop_using(True)) if linked else None),
        ])
        form.section_menu = menu  # for tests
        menu.tk_popup(x_root, y_root)
        return menu

    def _move_selection(self, parent, schedule, names, step):
        """Move Left / Move Right (user, 2026-12-23): a section moves as one. Columns of the schedule's
        own move one place; a selection touching a section moves the whole section past the next section,
        header group or column. Part of one section selected: ask whether to move the whole section, or
        those columns inside the section (for every schedule using it). Returns the names to keep
        selected, or ``None`` when nothing moved."""
        blocks = schedule.section_blocks()
        touched = [(section, block) for section, block in blocks if set(names) & set(block)]
        if not touched:
            try:
                return names if self._move_schedule_parameters(schedule.name, names, step) else None
            except ValueError as exc:
                messagebox.showwarning("Move Parameters", str(exc), parent=parent)
                return None
        whole = [name for _section, block in touched for name in block]
        partial = [(section, block) for section, block in touched if not set(block) <= set(names)]
        if len(touched) == 1 and partial:
            section = touched[0][0]
            inner = self.catalog.section_of_column(schedule, names[0])
            if set(names) <= set(touched[0][1]) and inner is not None and all(
                    self.catalog.section_of_column(schedule, name) is inner for name in names) \
                    and set(names) <= set(inner.own_parameter_names):
                choice = self._ask_move_in_section(parent, section, inner, names)
                if choice is None:
                    return None
                if choice == "inside":
                    result = {}

                    def change():
                        # Past the next column this schedule shows (hidden ones are skipped).
                        result["moved"] = self.catalog.move_in_section(inner, names, step, shown={
                            param.name for param in schedule.params if param.name not in schedule.hidden_field_names})

                    return names if self._section_edit(parent, "Move Section Columns", change) and result.get(
                        "moved") else None
        try:
            moved = schedule.move_sections(names, step)
        except ValueError as exc:
            messagebox.showwarning("Move Section", str(exc), parent=parent)
            return None
        if not moved:
            return None
        self.validate_all()
        return list(dict.fromkeys(list(names) + whole))

    def _remove_section_columns(self, parent, schedule, names):
        """Remove Parameter on a section's columns: **Hide in This Schedule**, or **Remove From Section**
        (every schedule using it). ``True`` when done, ``False`` when cancelled or refused."""
        owners = {}
        for name in names:
            owners.setdefault(self.catalog.section_of_column(schedule, name), []).append(name)
        listed = "\n".join(f"  {name} (section '{section.name}')" for section, items in owners.items() for name in items)
        using = sorted({other.name for section in owners for other in self.catalog.schedules_using(section)})
        dialog = tk.Toplevel(parent)
        owned(dialog, parent, fixed_size=True)
        dialog.title("Remove Section Columns")
        ttk.Label(dialog, wraplength=540, justify="left", text=(
            f"These columns come from sections, and a section comes whole:\n\n{listed}\n\n"
            f"Hide them in '{schedule.name}' only, or remove them from the section, which takes them off all "
            f"{len(using)} schedule(s) using it?")).pack(padx=16, pady=(16, 12), anchor="w")
        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=16, pady=(0, 16))
        answer = {"value": None}

        def choose(value):
            answer["value"] = value
            dialog.destroy()

        ttk.Button(buttons, text="Cancel", command=lambda: choose(None)).pack(side="right")
        ttk.Button(buttons, text=f"Remove From Section ({len(using)} Schedules)",
                   command=lambda: choose("section")).pack(side="right", padx=(0, 6))
        ttk.Button(buttons, text="Hide in This Schedule", command=lambda: choose("hide"),
                   style="Action.TButton").pack(side="right", padx=(0, 6))
        dialog.bind("<Escape>", lambda _event: choose(None))
        dialog.choose = choose  # for tests
        grab(dialog)
        dialog.wait_window()
        if answer["value"] == "hide":
            for name in names:
                schedule.set_field_hidden(name, True)
            self.validate_all()
            return True
        if answer["value"] == "section":
            def change():
                for section, items in owners.items():
                    members = [member for member in section.members if member not in items]
                    self.catalog.update_section(section, members=members)
            return self._section_edit(parent, "Remove Section Columns", change)
        return False

    def _ask_move_in_section(self, parent, section, inner, names):
        """Part of a section is selected: "whole" (move the section), "inside" (move the columns in
        section ``inner``, for every schedule using it) or ``None``."""
        using = self.catalog.schedules_using(inner)
        dialog = tk.Toplevel(parent)
        owned(dialog, parent, fixed_size=True)
        dialog.title("Move Section Columns")
        where = f"section '{inner.name}'" + (f" (inside '{section.name}')" if inner is not section else "")
        ttk.Label(dialog, wraplength=520, justify="left", text=(
            f"{len(names)} column(s) of {where} are selected.\n\nMove the whole section '{section.name}' in this "
            f"schedule, or move these columns inside the section? The section sets its columns' order, so that "
            f"changes all {len(using)} schedule(s) using it.")).pack(padx=16, pady=(16, 12), anchor="w")
        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=16, pady=(0, 16))
        answer = {"value": None}

        def choose(value):
            answer["value"] = value
            dialog.destroy()

        ttk.Button(buttons, text="Cancel", command=lambda: choose(None)).pack(side="right")
        ttk.Button(buttons, text=f"Move Inside Section ({len(using)} Schedules)",
                   command=lambda: choose("inside")).pack(side="right", padx=(0, 6))
        ttk.Button(buttons, text="Move Whole Section", command=lambda: choose("whole"),
                   style="Action.TButton").pack(side="right", padx=(0, 6))
        dialog.bind("<Escape>", lambda _event: choose(None))
        grab(dialog)
        dialog.wait_window()
        return answer["value"]

    # --- section edits from the Schedule Builder (user, 2026-12-11) ---------------

    def _ask_section_scope(self, parent, title, what, section, schedule_only=True):
        """Ask whether an edit to a section's columns is for this schedule only or for the section and
        every schedule using it. Returns "schedule", "section" or ``None`` (cancelled)."""
        using = [schedule.name for schedule in self.catalog.schedules_using(section)]
        dialog = tk.Toplevel(parent)
        owned(dialog, parent, fixed_size=True)
        dialog.title(title)
        listed = ", ".join(using[:8]) + (f" and {len(using) - 8} more" if len(using) > 8 else "")
        message = f"{what}\n\nSection '{section.name}' is used by {len(using)} schedule(s): {listed}."
        if not schedule_only:
            message += "\n\nOnly the section can change this."
        ttk.Label(dialog, text=message, wraplength=520, justify="left").pack(padx=16, pady=(16, 12), anchor="w")
        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=16, pady=(0, 16))
        answer = {"value": None}

        def choose(value):
            answer["value"] = value
            dialog.destroy()

        ttk.Button(buttons, text="Cancel", command=lambda: choose(None)).pack(side="right")
        ttk.Button(
            buttons, text=f"Update Section ({len(using)} Schedules)", command=lambda: choose("section"),
            style="Action.TButton",
        ).pack(side="right", padx=(0, 6))
        if schedule_only:
            ttk.Button(buttons, text="This Schedule Only", command=lambda: choose("schedule")).pack(
                side="right", padx=(0, 6))
        dialog.bind("<Escape>", lambda _event: choose(None))
        grab(dialog)
        dialog.wait_window()
        return answer["value"]

    def _section_edit(self, parent, title, action):
        """Run ``action`` (a section change), warning instead if it can't be made. ``True`` if made."""
        try:
            action()
        except ValueError as exc:
            messagebox.showwarning(title, str(exc), parent=parent)
            return False
        self.validate_all()
        return True

    def _swap_schedule_column(self, schedule_name: str, old_name: str, new_name: str):
        self._get_schedule(schedule_name).swap_column(old_name, new_name)
        self.validate_all()

    def _add_schedule_header_group(self, schedule_name: str, parameter_names: Sequence[str], caption: str):
        group = self._get_schedule(schedule_name).add_header_group(caption, parameter_names)
        self.validate_all()
        return group

    def _rename_schedule_header_group(self, schedule_name: str, parameter_names: Sequence[str], caption: str):
        group = self._get_schedule(schedule_name).rename_header_group(parameter_names, caption)
        self.validate_all()
        return group

    def _remove_schedule_header_group(self, schedule_name: str, parameter_names: Sequence[str]):
        group = self._get_schedule(schedule_name).remove_header_group(parameter_names)
        self.validate_all()
        return group

    # --- Schedule Builder: edits held until Apply ----------------------------------

    def _builder_session(self):
        """The open Schedule Builder's held edits, or ``None``. A dict: ``snapshot`` (the database
        before the edits), ``name`` (the schedule's name then), ``schedule``, ``pending``, ``form``
        and ``on_pending`` (run after each held edit)."""
        return getattr(self, "_schedule_builder_session", None)

    def _start_builder_session(self, schedule) -> dict:
        """Hold edits for ``schedule``'s Builder; a reopen keeps the session (and its snapshot)."""
        session = self._builder_session()
        if session is None:
            session = {"pending": False, "on_pending": None, "form": None}
            self._take_builder_snapshot(session, schedule)
            self._schedule_builder_session = session
        session["schedule"] = schedule
        return session

    def _take_builder_snapshot(self, session: dict, schedule):
        session["snapshot"] = copy.deepcopy(self.catalog.to_dict())
        session["name"] = schedule.name
        session["pending"] = False

    def _apply_schedule_builder(self, keep_open: bool = True):
        """Apply: check the whole database once and update the main tabs. Returns the issues."""
        session = self._builder_session()
        self._schedule_builder_session = None
        issues = self.validate_all()
        if session is not None and keep_open:
            self._take_builder_snapshot(session, session["schedule"])
            self._schedule_builder_session = session
        return issues

    def _discard_schedule_builder(self):
        """Discard Changes: put the database back as it was when the Builder opened (or last applied)."""
        session = self._builder_session()
        self._schedule_builder_session = None
        if session is None:
            return None
        self.catalog = Catalog.from_dict(copy.deepcopy(session["snapshot"]))
        self.validate_all()
        return session["name"]

    def _ask_builder_close(self, parent) -> Optional[str]:
        """Closing with unapplied edits: "apply", "discard", or ``None`` to keep editing."""
        dialog = tk.Toplevel(parent)
        dialog.title("Unapplied Changes")
        owned(dialog, parent, fixed_size=True)
        grab(dialog)
        ttk.Label(
            dialog, text="Apply Your Schedule Builder Changes Before Closing?", style="Section.TLabel",
        ).pack(anchor="w", padx=12, pady=(12, 4))
        ttk.Label(
            dialog, text="Discard puts the database back as it was when the Builder opened (or was last applied).",
            wraplength=380, justify="left",
        ).pack(anchor="w", padx=12, pady=(0, 10))
        choice = {"value": None}

        def pick(value):
            choice["value"] = value
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(buttons, text="Keep Editing", command=lambda: pick(None)).pack(side="right")
        ttk.Button(buttons, text="Discard Changes", command=lambda: pick("discard")).pack(side="right", padx=(0, 6))
        ttk.Button(buttons, text="Apply", command=lambda: pick("apply"), style="Action.TButton").pack(
            side="right", padx=(0, 6))
        dialog.protocol("WM_DELETE_WINDOW", lambda: pick(None))
        dialog.wait_window()
        return choice["value"]

    def _build_builder_buttons(self, form, session: dict, on_applied, on_discarded):
        """The bottom bar: Unapplied Changes, Apply, Discard Changes and Close."""
        bar = ttk.Frame(form)
        status = ttk.Label(bar, text="", foreground="#b45309")
        status.pack(side="left")
        close_button = ttk.Button(bar, text="Close", style="Action.TButton")
        close_button.pack(side="right")
        discard_button = ttk.Button(bar, text="Discard Changes")
        discard_button.pack(side="right", padx=(0, 6))
        apply_button = ttk.Button(bar, text="Apply", style="Action.TButton")
        apply_button.pack(side="right", padx=(0, 6))

        def show_pending():
            pending = session["pending"]
            status.configure(text="Unapplied Changes: Apply Checks the Database and Updates the Main Tabs"
                             if pending else "")
            for button in (apply_button, discard_button):
                button.state(["!disabled"] if pending else ["disabled"])

        def apply():
            self._apply_schedule_builder()
            show_pending()
            on_applied()

        def discard():
            geometry = form.geometry()
            session["form"] = None
            name = self._discard_schedule_builder()
            # The reopen swaps itself in for this window (no flash); it closes this one either way.
            on_discarded(name, geometry, form)

        def close():
            choice = "apply"
            if session["pending"]:
                choice = self._ask_builder_close(form)
                if choice is None:
                    grab(form)  # the prompt took the grab; keep editing in the Builder
                    return
            session["form"] = None
            form.destroy()
            if choice == "discard":
                self._discard_schedule_builder()
            else:
                self._apply_schedule_builder(keep_open=False)

        def on_destroy(event):
            # Closed some other way (not Close, Discard or a reopen): keep the edits and check them.
            if event.widget is not form or session.get("form") is not form:
                return
            session["form"] = None
            if self._builder_session() is session:
                try:
                    self._apply_schedule_builder(keep_open=False)
                except tk.TclError:
                    self._schedule_builder_session = None  # the app itself is closing

        apply_button.configure(command=apply)
        discard_button.configure(command=discard)
        close_button.configure(command=close)
        form.protocol("WM_DELETE_WINDOW", close)
        form.bind("<Destroy>", on_destroy, add="+")
        session["form"] = form
        session["on_pending"] = show_pending
        show_pending()
        bar.apply, bar.discard, bar.close = apply, discard, close  # for tests
        return bar

    def _open_schedule_window(self, selected_name: str, view=None):
        """The schedule window. ``view`` (from a reopen) restores its place, size, scrolling
        and selected columns: ``{"geometry", "xview", "yview", "selected"}``. With ``"replacing"`` (the window
        it reopens) it's built hidden and shown in that window's place once it's whole, then the old one closes:
        no flash between the two (user, 2026-12-28: the window flashed on Undo)."""
        schedule = self.catalog.get_schedule(selected_name)
        if schedule is None:
            return
        session = self._start_builder_session(schedule)
        replacing = (view or {}).get("replacing")

        form = tk.Toplevel(self.root)
        if replacing is not None:
            form.withdraw()  # shown when it's whole, in place of the old one
        form.title(f"Schedule Builder: {selected_name}")
        owned(form, self.root)
        if replacing is None:
            grab(form)
        geometry = view["geometry"] if view else "1040x840"
        form.geometry(geometry)

        title_bar = ttk.Frame(form)
        title_bar.pack(fill="x", padx=12, pady=(10, 4))
        ttk.Label(title_bar, text="Schedule:", style="Title.TLabel").pack(side="left")
        self._info_button(title_bar).pack(side="right")

        def reopen_after_undo():
            # Undo or redo made new database objects: open the Builder again on this schedule, in place.
            current = session["schedule"]
            reopened_view = {"geometry": form.geometry(),
                             "selected": table.get_selected_parameter_names() if table is not None else []}
            if table is not None:
                reopened_view.update(xview=table.xview()[0], yview=table.yview()[0])
            session["form"] = None
            if current in self.catalog.schedules:
                # Built hidden, then swapped in for this one (it closes it): no flash.
                reopened_view["replacing"] = form
                self._open_schedule_window(current.name, reopened_view)
            else:
                form.destroy()
                self._schedule_builder_session = None  # the schedule isn't in the database at this step
                self.validate_all()
            return False

        self.add_undo_controls(form, title_bar, refresh=reopen_after_undo).pack(side="right", padx=(0, 8))
        self._build_schedule_name_entry(title_bar, form, schedule).pack(
            side="left", fill="x", expand=True, padx=(8, 12)
        )
        status_label = ttk.Label(form, style="Section.TLabel")
        status_label.pack(anchor="w", padx=12, pady=(0, 6))
        validation_label = ttk.Label(form, wraplength=1000, justify="left")
        validation_label.pack(anchor="w", padx=12, pady=(0, 8))

        def show_status():
            # The schedule's check result, as of the last Apply (edits are checked on Apply).
            status_label.configure(text=f"Status: {schedule.status}")
            validation_label.configure(text=f"Validation: {schedule.validation_message or 'None'}")

        show_status()
        self._build_schedule_settings(form, schedule).pack(fill="x", padx=12, pady=(0, 8))

        def reopen(selected_parameters=()):
            # Adding, removing or moving columns and families rebuilds the table, in the same place.
            reopened_view = {"geometry": form.geometry(), "selected": list(selected_parameters)}
            if table is not None:
                reopened_view.update(xview=table.xview()[0], yview=table.yview()[0])
            session["form"] = None  # a reopen keeps the held edits
            reopened_view["replacing"] = form  # built hidden, then swapped in for this one: no flash
            self._open_schedule_window(selected_name, reopened_view)

        def refresh_columns(selected_parameters=()):
            # Adding, removing or moving columns and families redraws the table in place (rebuilding
            # the window made it flash). Going to or from no columns changes the layout: reopen then.
            new_names = self._get_schedule_parameter_names(schedule)
            if table is None or not new_names:
                reopen(selected_parameters)
                return
            parameter_names[:] = new_names
            table.set_columns(
                parameter_names, rows_builder(), header_texts=header_texts(), groups=schedule.header_groups,
                hidden_names=schedule.hidden_field_names,
                width_cells=self._schedule_width_cells(schedule, parameter_names),
                grid_column_widths=[self._get_schedule_grid_column_width(schedule, name) for name in parameter_names],
                selected_names=selected_parameters,
                format_rows=format_rows(),
                section_bands=self._schedule_section_bands(schedule),
            )
            table.see_columns(selected_parameters)
            edit_buttons.refresh_sections()

        def reopen_discarded(name, discarded_geometry, old_form=None):
            if name is not None and self.catalog.get_schedule(name) is not None:
                self._open_schedule_window(name, {"geometry": discarded_geometry, "selected": [], "replacing": old_form})
            elif old_form is not None and old_form.winfo_exists():
                old_form.destroy()

        bottom_bar = self._build_builder_buttons(form, session, show_status, reopen_discarded)
        form.builder_buttons = bottom_bar  # for tests

        def standardize():
            """Standardize Into Schedule Section...: a new section started from this schedule. Saving
            it is one of the Builder's held edits (Apply or Discard Changes covers it)."""
            window = self.open_section_window(None, on_saved=lambda _section: reopen())
            owned(window, form)
            grab(window)
            window.name_var.set(schedule.name)
            window.use_schedule([schedule.name])

            def give_back(event):
                if event.widget is window and form.winfo_exists():
                    grab(form)

            window.bind("<Destroy>", give_back, add="+")
            return window

        ttk.Button(title_bar, text="Standardize Into Schedule Section...", command=standardize).pack(
            side="right", padx=(0, 8))
        form.standardize = standardize  # for tests

        table = None

        # Header grouping sits above the table; the column and family buttons stay under it.
        header_controls = ttk.Frame(form)
        table_box = ttk.LabelFrame(
            form,
            text="Schedule Default Values (click a value to edit it; bold is the value the schedule uses; "
                 "double-click a header for column settings; click headers or family names to select them)",
            padding=8,
        )
        parameter_names = self._get_schedule_parameter_names(schedule)
        if parameter_names:
            header_controls.pack(fill="x", padx=12, pady=(0, 6))
        table_box.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        if not parameter_names:
            ttk.Label(table_box, text="No Parameters Yet: Add Parameter... Adds Columns").pack(anchor="w")
            edit_buttons = self._build_schedule_edit_buttons(form, schedule, lambda: table, reopen)
            # Laid out first, at the bottom: when the window is short, the space above gives way.
            bottom_bar.pack(side="bottom", fill="x", padx=12, pady=(8, 10), before=table_box)
            edit_buttons.pack(side="bottom", fill="x", padx=12, before=table_box)
            self._fit_window(form, edit_buttons, geometry, margin=24)
            return

        def column_parameter(parameter_name):
            # The column's default: its family's version, or the catalog's when no family has it.
            return next(
                (param for fam in schedule.fams for param in fam.resolved_params() if param.name == parameter_name),
                None,
            ) or self.catalog.get_column(parameter_name)

        def edit_schedule_header(parameter_name):
            # One click on a column header edits its text in this schedule in place (user, 2026-12-04:
            # no Schedule Column Settings window). Blank goes back to the parameter's Default Header.
            index = parameter_names.index(parameter_name)
            current = schedule.header_text_overrides.get(parameter_name, "")
            width_override = schedule.grid_column_width_overrides.get(parameter_name)

            # A section's header stands in for the parameter's (blank goes back to it).
            standard = schedule.section_header_text(parameter_name) or column_parameter(parameter_name).header_text

            def commit(text):
                if cell_text(text) == current:
                    return
                section = self.catalog.section_of_column(schedule, parameter_name)
                # Blank goes back to the section's header in this schedule: nothing to ask.
                if section is not None and cell_text(text) and \
                        cell_text(text) != (schedule.section_header_text(parameter_name) or ""):
                    scope = self._ask_section_scope(
                        form, "Section Column Header",
                        f"'{parameter_name}' is in section '{section.name}'. Change its header in this schedule "
                        f"only, or in the section for every schedule using it?", section)
                    if scope is None:
                        return
                    if scope == "section":
                        # The schedule follows the section, so its own header goes.
                        def change():
                            saved = schedule.header_text_overrides.pop(parameter_name, None)
                            try:
                                self.catalog.set_section_header(section, parameter_name, cell_text(text))
                            except ValueError:
                                if saved is not None:
                                    schedule.header_text_overrides[parameter_name] = saved
                                raise
                        if self._section_edit(form, "Section Column Header", change):
                            table.set_header_texts(header_texts())
                            table.set_rows(rows_builder())
                        return
                if not cell_text(text):
                    text = schedule.section_header_text(parameter_name) or ""
                self._set_schedule_column(
                    selected_name, parameter_name, text, "" if width_override is None else f"{width_override:g}")
                table.set_header_texts(header_texts())
                table.set_rows(rows_builder())  # the Default Header's bold follows the override

            table.start_cell_edit(-1, index, current, commit, placeholder=standard,
                                  bbox=table.header_cell_bbox(index))

        def format_rows():
            return self._schedule_format_rows(schedule, parameter_names, column_parameter)

        def edit_unit_format(row_index, column_index):
            # The Unit Format rows under the headers: this schedule's own, then the parameter's default.
            parameter_name = parameter_names[column_index]
            parameter = column_parameter(parameter_name)
            if row_index == 0:
                def save(options):
                    schedule.set_unit_format_override(parameter_name, options)
                    self.validate_all()
                    table.set_format_rows(format_rows())

                self._open_unit_format_editor(
                    form, parameter, schedule.unit_format_overrides.get(parameter_name),
                    "Schedule Unit Format", save, allow_project_default=True,
                )
            else:
                catalog_parameter = self.catalog.get_param(parameter_name)
                if catalog_parameter is None:
                    return

                def save(options):
                    catalog_parameter.unit_format = options
                    self.validate_all()
                    table.set_format_rows(format_rows())

                self._open_unit_format_editor(
                    form, catalog_parameter, catalog_parameter.unit_format, "Parameter Unit Format", save,
                )

        def header_texts():
            return {name: self._get_schedule_header_text(schedule, name) for name in parameter_names}

        def refresh_widths():
            table.width_cells = self._schedule_width_cells(schedule, parameter_names)
            table.set_rows(rows_builder())  # the Default Column Width's bold follows the override
            table.set_grid_column_widths([
                self._get_schedule_grid_column_width(schedule, name) for name in parameter_names
            ])

        def toggle_hidden(parameter_name):
            self._set_schedule_column_hidden(
                selected_name, parameter_name, parameter_name not in schedule.hidden_field_names
            )
            table.set_hidden_names(schedule.hidden_field_names)

        def parameter_changed(field):
            # A Default Header or Default Column Width edit redraws in place; a rename changes the
            # column names, so the columns are set again (selection follows the new name).
            if field == "header_text":
                table.set_header_texts(header_texts())
                table.set_rows(rows_builder())
            elif field == "grid_column_width":
                refresh_widths()
            else:
                old = parameter_names[:]
                new = self._get_schedule_parameter_names(schedule)
                renamed = dict(zip(old, new)) if len(old) == len(new) else {}
                refresh_columns([renamed.get(name, name) for name in table.get_selected_parameter_names()])

        def section_group(group):
            """``(section, its group or None)`` a schedule header group comes from, or ``(None, None)``."""
            linked = self.catalog.get_section_by_guid(group["section_guid"])
            if linked is None:
                return None, None
            # A schedule showing its own caption keeps the section's in "section_caption".
            return self.catalog.section_group_source(
                linked, group.get("section_caption", group["caption"]), group["parameter_names"])

        def rename_section_group(group, caption):
            # This schedule only (its own caption), or the section and every schedule using it
            # (user, 2026-12-14).
            section, own = section_group(group)
            if section is None:
                return
            section_caption = group.get("section_caption", group["caption"])
            scope = self._ask_section_scope(
                form, "Section Header Group",
                f"Header group '{section_caption}' comes from section '{section.name}'. Rename it to "
                f"'{caption}' for this schedule only, or in the section for every schedule using it?", section,
            )
            if scope == "schedule":
                names = list(group["parameter_names"])
                if self._section_edit(form, "Section Header Group",
                                      lambda: schedule.set_section_group_caption(names, caption)):
                    table.set_groups(schedule.header_groups)
            elif scope == "section":
                def rename_everywhere():
                    # This schedule follows the section again, like every other one.
                    if group.get("section_caption"):
                        schedule.set_section_group_caption(list(group["parameter_names"]), None)
                    self.catalog.change_section_group(section, own, caption)

                if self._section_edit(form, "Section Header Group", rename_everywhere):
                    table.set_groups(schedule.header_groups)

        form.section_group = section_group  # for tests
        form.rename_section_group = rename_section_group  # for tests

        def rename_header_group(group):
            # One click on a header group's caption edits it in place; Enter or clicking away keeps it.
            bbox = table.group_bbox(group)
            if bbox is None:
                return
            names = list(group["parameter_names"])

            def commit(text):
                caption = text.strip()
                if not caption or caption == group["caption"]:
                    return
                if group.get("section_guid"):
                    rename_section_group(group, caption)
                    return
                try:
                    self._rename_schedule_header_group(selected_name, names, caption)
                except ValueError as exc:
                    messagebox.showwarning("Cannot Rename Header Group", str(exc), parent=form)
                    return
                table.set_groups(schedule.header_groups)

            table.start_cell_edit(-1, -1, group["caption"], commit, placeholder="Group Name", bbox=bbox)

        rows_builder = lambda: self._schedule_table_rows(schedule)  # noqa: E731 - rebuilt after each edit
        table = self._build_override_table(
            table_box,
            parameter_names,
            rows_builder(),
            header_texts=header_texts(),
            groups=schedule.header_groups,
            on_header_click=edit_schedule_header,
            on_group_click=rename_header_group,
            hidden_names=schedule.hidden_field_names,
            on_hidden_toggle=toggle_hidden,
            width_cells=self._schedule_width_cells(schedule, parameter_names),
            on_width_click=lambda column_index: self._edit_schedule_width(table, schedule, column_index, refresh_widths),
            format_rows=format_rows(),
            on_format_click=edit_unit_format,
            edit_on_click=True,
            on_cell_double_click=lambda row_index, column_index: self._edit_table_cell(
                table, rows_builder, selected_name, row_index, column_index,
                on_columns_changed=parameter_changed,
            ),
            on_cell_action=lambda row_index, column_index: self._family_cell_action(
                table, rows_builder, row_index, column_index
            ),
            on_family_action=lambda family_name: self._add_all_parameters_to_family(table, rows_builder, family_name),
            # Edit Parameters... (user, 2026-12-28): the Family Parameters window, then redraw.
            on_family_extra_action=lambda family_name, _text: self._open_family_params_window(
                self.catalog.get_family(family_name), on_saved=lambda: table.set_rows(rows_builder())),
            cell_menu=lambda row_index, column_index: self._family_cell_menu(table, rows_builder, row_index, column_index),
            grid_column_widths=[
                self._get_schedule_grid_column_width(schedule, name) for name in parameter_names
            ],
            section_bands=self._schedule_section_bands(schedule),
            on_section_menu=lambda band, x, y: self._section_band_menu(form, schedule, band, x, y, refresh_columns,
                                                                    reopen),
        )

        if view:
            table.selected_indices = {
                index for index, name in enumerate(parameter_names) if name in view["selected"]
            }
            table._draw_grid()
            form.update_idletasks()
            table.xview_moveto(view.get("xview", 0))
            table.yview_moveto(view.get("yview", 0))

        # Apply, Close and the column and family buttons are laid out first, at the bottom, so a
        # short window shrinks the table rather than hiding them.
        bottom_bar.pack(side="bottom", fill="x", padx=12, pady=(8, 10), before=table_box)
        group_controls = ttk.Frame(form)
        group_controls.pack(side="bottom", fill="x", padx=12, before=table_box)
        edit_buttons = self._build_schedule_edit_buttons(group_controls, schedule, lambda: table, refresh_columns)
        edit_buttons.pack(side="left")

        def begin_header_group():
            selected_parameters = table.get_selected_parameter_names()
            if len(selected_parameters) < 2:
                messagebox.showwarning(
                    "Select headers",
                    "Select at least two adjacent parameter headers to group.",
                    parent=form,
                )
                return

            editor = tk.Toplevel(form)
            editor.title("Name Header Group")
            owned(editor, form)
            grab(editor)
            editor.geometry("360x130")
            ttk.Label(editor, text="Group name:", style="Section.TLabel").pack(
                anchor="w", padx=10, pady=(10, 4)
            )
            caption_var = tk.StringVar()
            caption_entry = ttk.Entry(editor, textvariable=caption_var)
            caption_entry.pack(fill="x", padx=10, pady=4)
            caption_entry.focus_set()

            def save_header_group():
                caption = caption_var.get().strip()
                if not caption:
                    messagebox.showwarning(
                        "Group name required",
                        "Enter a name for this header group.",
                        parent=editor,
                    )
                    return
                # Columns all in one section: this schedule only, or the section for every schedule using
                # it (user, 2026-12-14).
                sections = {self.catalog.section_of_column(schedule, name) for name in selected_parameters}
                section = sections.pop() if len(sections) == 1 else None
                if section is not None:
                    scope = self._ask_section_scope(
                        editor, "Section Header Group",
                        f"The selected columns are in section '{section.name}'. Add header group '{caption}' for "
                        "this schedule only, or to the section for every schedule using it?", section,
                    )
                    if scope is None:
                        return
                    if scope == "section":
                        if self._section_edit(editor, "Section Header Group",
                                              lambda: self.catalog.add_section_group(section, caption, selected_parameters)):
                            table.set_groups(schedule.header_groups)
                            editor.destroy()
                        return
                try:
                    self._add_schedule_header_group(selected_name, selected_parameters, caption)
                except ValueError as exc:
                    messagebox.showwarning("Cannot group headers", str(exc), parent=editor)
                    return
                table.set_groups(schedule.header_groups)
                editor.destroy()

            buttons = ttk.Frame(editor)
            buttons.pack(fill="x", padx=10, pady=(4, 8))
            ttk.Button(buttons, text="Group", command=save_header_group).pack(side="right")
            ttk.Button(buttons, text="Cancel", command=editor.destroy).pack(side="right", padx=(0, 6))
            caption_entry.bind("<Return>", lambda _event: save_header_group())

        def ungroup_headers():
            names = set(table.get_selected_parameter_names())
            around = [group for group in schedule.header_groups if names and names <= set(group["parameter_names"])]
            innermost = min(around, key=lambda group: (len(group["parameter_names"]), -group["top_row"]), default=None)
            if innermost is not None and innermost.get("section_guid"):
                section, own = section_group(innermost)
                if section is None:
                    return
                if self._ask_section_scope(
                    form, "Section Header Group",
                    f"Header group '{innermost['caption']}' comes from section '{section.name}'. Remove it from "
                    f"the section, for every schedule using it?", section, schedule_only=False,
                ) != "section":
                    return
                if self._section_edit(form, "Section Header Group",
                                      lambda: self.catalog.change_section_group(section, own, None)):
                    table.set_groups(schedule.header_groups)
                return
            try:
                self._remove_schedule_header_group(selected_name, table.get_selected_parameter_names())
            except ValueError as exc:
                messagebox.showwarning("Cannot Ungroup Headers", str(exc), parent=form)
                return
            table.set_groups(schedule.header_groups)

        ttk.Label(header_controls, text="Header Groups:").pack(side="left", padx=(0, 6))
        ttk.Button(header_controls, text="Group Selected Headers", command=begin_header_group).pack(side="left")
        ttk.Button(header_controls, text="Ungroup Selected Headers", command=ungroup_headers).pack(side="left", padx=(6, 0))
        ttk.Button(
            header_controls, text="Header Groups From Revit...",
            command=lambda: self.open_header_groups_from_revit(
                schedule, on_applied=lambda: table.set_groups(schedule.header_groups), parent=form),
        ).pack(side="left", padx=(6, 0))
        self._fit_window(form, group_controls, geometry, margin=24)
        if replacing is not None:
            self._swap_in(form, replacing, table, view)

    def _swap_in(self, form, replacing, table=None, view=None, take_grab=True):
        """Show ``form``, built hidden, where ``replacing`` is, then close ``replacing``: one step on screen.
        ``take_grab``: the new window takes the grab (the modal Schedule Builder and Family Details)."""
        form.update_idletasks()
        try:
            if replacing.winfo_exists():
                form.geometry(replacing.geometry())
        except tk.TclError:
            pass
        form.deiconify()
        form.update_idletasks()
        if table is not None and view:
            # Scrolling again now it's shown: a hidden window's table has no size to scroll in.
            table.xview_moveto(view.get("xview", 0))
            table.yview_moveto(view.get("yview", 0))
        try:
            if replacing.winfo_exists():
                replacing.destroy()
        except tk.TclError:
            pass
        if take_grab:
            grab(form)
