"""The Unit Format window, laid out like Revit's Format window (user, 2026-12-14): Units, Rounding (a drop-down
with a Custom increment), Unit symbol and checkboxes, plus a live sample of what the column will show.

A schedule's window also offers the parameter's default and Revit's project units; a parameter's offers project
units. Data types Revit can't format (Text, Integer, Yes/No) get no window.
"""
import math
import tkinter as tk
from decimal import Decimal
from tkinter import messagebox, ttk

from config.revit_unit_format_definitions import describe_unit_format, get_format_options_definition
from ddm_windows import grab, owned
from revit_parameter_manager import Param, can_have_unit_format

# Revit's Rounding choices, as (label, increment). "Custom" takes any increment.
ROUNDING_CHOICES = [
    ("To the nearest 1000", 1000.0),
    ("To the nearest 100", 100.0),
    ("To the nearest 10", 10.0),
    ("0 decimal places", 1.0),
    ("1 decimal place", 0.1),
    ("2 decimal places", 0.01),
    ("3 decimal places", 0.001),
]
CUSTOM_ROUNDING = "Custom"
PROJECT_UNIT = "Project unit"
PROJECT_ROUNDING = "Project rounding"
PROJECT_SYMBOL = "Project symbol"
NO_SYMBOL = "No symbol"
# What each checkbox starts as when a format doesn't set it. Digit grouping is on by default
# (DEFAULT_DIGIT_GROUPING); Revit's own Format window starts the zeros unticked.
FLAG_DEFAULTS = {"suppress_trailing_zeros": False, "suppress_leading_zeros": False, "use_digit_grouping": True}
FLAGS = [
    ("suppress_trailing_zeros", "Suppress trailing 0's", "can_suppress_trailing_zeros"),
    ("suppress_leading_zeros", "Suppress leading 0's", "can_suppress_leading_zeros"),
    ("use_digit_grouping", "Use digit grouping", None),
]
SAMPLE_VALUES = (1234.5678, 0.25)


def rounding_label(accuracy):
    """The Rounding drop-down label for an increment: Revit's name for it, ``Custom``, or project rounding."""
    if accuracy is None:
        return PROJECT_ROUNDING
    for label, increment in ROUNDING_CHOICES:
        if math.isclose(accuracy, increment, rel_tol=1e-9):
            return label
    return CUSTOM_ROUNDING


def rounding_increment(label, custom_text):
    """The increment a Rounding choice stands for (``None``: project rounding). Raises for a bad custom one."""
    if label == PROJECT_ROUNDING:
        return None
    if label == CUSTOM_ROUNDING:
        try:
            value = float(custom_text.strip())
        except ValueError:
            raise ValueError("The rounding increment must be a positive number.") from None
        if not math.isfinite(value) or value <= 0:
            raise ValueError("The rounding increment must be a positive number.")
        return value
    return dict(ROUNDING_CHOICES)[label]


def format_sample(value, options, symbol_label=""):
    """How Revit would show ``value`` (already in the display unit) with these options: rounded to the
    increment, with digit grouping, zeros suppressed and the symbol after it."""
    options = options or {}
    accuracy = options.get("accuracy")
    if accuracy:
        value = round(value / accuracy) * accuracy
        exponent = Decimal(repr(accuracy)).normalize().as_tuple().exponent
        decimals = max(0, -exponent)
    else:
        decimals = 2  # project rounding isn't known here
    grouping = options.get("use_digit_grouping", FLAG_DEFAULTS["use_digit_grouping"])
    text = "{:{}.{}f}".format(value, "," if grouping else "", decimals)
    if options.get("suppress_trailing_zeros") and "." in text:
        text = text.rstrip("0").rstrip(".")
    if options.get("suppress_leading_zeros") and text.startswith("0."):
        text = text[1:]
    return "{} {}".format(text, symbol_label).strip()


def open_unit_format_editor(parent, parameter, initial_options, title, on_save, allow_project_default=False):
    """The Unit Format window for ``parameter``. ``allow_project_default``: a schedule's own format, which can
    also follow the parameter's default (saved as ``None``) or Revit's project units (``use_default``).
    ``on_save`` gets the options, or ``None``. Returns the window, or ``None`` when the type takes no format."""
    if not can_have_unit_format(parameter.dtype):
        messagebox.showinfo(
            title,
            "'{}' is a {} parameter. Revit only formats numbers with units (Number, Length, HVAC Airflow and "
            "the like), so it has no unit format.".format(parameter.name, parameter.dtype),
            parent=parent,
        )
        return None
    definition = get_format_options_definition(parameter.dtype)
    unit_choices = list((definition or {}).get("units", []))
    units_by_label = {unit["label"]: unit for unit in unit_choices}
    initial_options = initial_options or None
    parameter_default = getattr(parameter, "unit_format", None)
    for options in (initial_options, parameter_default):
        unit_id = (options or {}).get("unit_type_id")
        if unit_id and unit_id not in {unit["unit_type_id"] for unit in units_by_label.values()}:
            units_by_label["Unlisted unit ({})".format(unit_id)] = {
                "unit_type_id": unit_id, "symbols": [], "can_have_symbol": False,
                "can_suppress_leading_zeros": False, "can_suppress_trailing_zeros": False,
            }

    editor = tk.Toplevel(parent)
    editor.title(title)
    owned(editor, parent, fixed_size=True)
    grab(editor)
    body = ttk.Frame(editor, padding=12)
    body.pack(fill="both", expand=True)

    # Where the format comes from.
    mode_var = tk.StringVar()
    if allow_project_default:
        default_text = describe_unit_format(parameter.dtype, parameter_default) or "Revit project units"
        modes = [("inherit", "Parameter default ({})".format(default_text)),
                 ("project", "Use default settings (Revit project units)"),
                 ("custom", "This schedule's own format:")]
        if initial_options is None:
            mode_var.set("inherit")
        elif initial_options.get("use_default"):
            mode_var.set("project")
        else:
            mode_var.set("custom")
    else:
        modes = [("project", "Use default settings (Revit project units)"), ("custom", "This format:")]
        mode_var.set("project" if initial_options is None or initial_options.get("use_default") else "custom")
    for row, (value, text) in enumerate(modes):
        ttk.Radiobutton(body, text=text, value=value, variable=mode_var).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=2)
    first = len(modes)

    fields = ttk.Frame(body, padding=(20, 6, 0, 0))
    fields.grid(row=first, column=0, columnspan=2, sticky="ew")
    ttk.Label(fields, text="Units:").grid(row=0, column=0, sticky="w", padx=(0, 12), pady=4)
    unit_var = tk.StringVar()
    unit_combo = ttk.Combobox(fields, textvariable=unit_var, state="readonly", width=34,
                              values=[PROJECT_UNIT] + list(units_by_label))
    unit_combo.grid(row=0, column=1, columnspan=2, sticky="ew", pady=4)

    ttk.Label(fields, text="Rounding:").grid(row=1, column=0, sticky="w", padx=(0, 12), pady=4)
    rounding_var = tk.StringVar()
    rounding_combo = ttk.Combobox(
        fields, textvariable=rounding_var, state="readonly", width=20,
        values=[PROJECT_ROUNDING] + [label for label, _ in ROUNDING_CHOICES] + [CUSTOM_ROUNDING],
    )
    rounding_combo.grid(row=1, column=1, sticky="w", pady=4)
    increment_frame = ttk.Frame(fields)
    increment_frame.grid(row=1, column=2, sticky="w", padx=(10, 0))
    increment_label = ttk.Label(increment_frame, text="Rounding increment:")
    increment_label.pack(side="left")
    increment_var = tk.StringVar()
    increment_entry = ttk.Entry(increment_frame, textvariable=increment_var, width=10)
    increment_entry.pack(side="left", padx=(6, 0))

    ttk.Label(fields, text="Unit symbol:").grid(row=2, column=0, sticky="w", padx=(0, 12), pady=4)
    symbol_var = tk.StringVar()
    symbol_combo = ttk.Combobox(fields, textvariable=symbol_var, state="readonly", width=34)
    symbol_combo.grid(row=2, column=1, columnspan=2, sticky="ew", pady=4)
    symbol_ids = {}

    flag_vars, flag_buttons = {}, {}
    for row, (key, label, _capability) in enumerate(FLAGS, start=3):
        var = tk.BooleanVar(value=FLAG_DEFAULTS[key])
        button = ttk.Checkbutton(fields, text=label, variable=var)
        button.grid(row=row, column=0, columnspan=3, sticky="w", pady=2)
        flag_vars[key], flag_buttons[key] = var, button

    sample_var = tk.StringVar()
    ttk.Label(body, textvariable=sample_var, foreground="#444444").grid(
        row=first + 1, column=0, columnspan=2, sticky="w", pady=(10, 0))

    def current_unit():
        return units_by_label.get(unit_var.get())

    def fill_symbols(selected_id=None):
        unit = current_unit()
        symbols = [] if unit is None else list(unit.get("symbols", []))
        counts = {}
        for symbol in symbols:
            counts[symbol["label"]] = counts.get(symbol["label"], 0) + 1
        symbol_ids.clear()
        labels = [PROJECT_SYMBOL]
        if unit is not None and unit.get("can_have_symbol"):
            labels.append(NO_SYMBOL)
            symbol_ids[NO_SYMBOL] = ""
        for symbol in symbols:
            display = symbol["label"]
            if counts[display] > 1:
                display = "{} [{}]".format(display, symbol["symbol_type_id"].rsplit(":", 1)[-1])
            labels.append(display)
            symbol_ids[display] = symbol["symbol_type_id"]
        if selected_id and selected_id not in symbol_ids.values():
            display = "Unlisted symbol ({})".format(selected_id)
            labels.append(display)
            symbol_ids[display] = selected_id
        symbol_combo.configure(values=labels)
        symbol_var.set(next((label for label, sid in symbol_ids.items() if sid == selected_id), PROJECT_SYMBOL)
                       if selected_id is not None else PROJECT_SYMBOL)

    def load(options):
        """Show ``options`` in the fields: the format that applies, even when it's inherited."""
        options = {} if not options or options.get("use_default") else options
        unit_id = options.get("unit_type_id")
        unit_var.set(next((label for label, unit in units_by_label.items() if unit["unit_type_id"] == unit_id),
                          PROJECT_UNIT))
        fill_symbols(options.get("symbol_type_id"))
        accuracy = options.get("accuracy")
        rounding_var.set(rounding_label(accuracy))
        increment_var.set("" if accuracy is None else "{:g}".format(accuracy))
        for key, var in flag_vars.items():
            var.set(options.get(key, FLAG_DEFAULTS[key]))

    def read():
        """The options the fields set. Raises ValueError for a bad custom increment."""
        options = {}
        unit = current_unit()
        if unit is not None:
            options["unit_type_id"] = unit["unit_type_id"]
        symbol = symbol_ids.get(symbol_var.get())
        if symbol is not None:
            options["symbol_type_id"] = symbol
        accuracy = rounding_increment(rounding_var.get(), increment_var.get())
        if accuracy is not None:
            options["accuracy"] = accuracy
        # Every checkbox the unit allows is saved, so Revit shows what the window shows.
        for key, _label, capability in FLAGS:
            if capability is None or unit is None or unit.get(capability, False):
                options[key] = bool(flag_vars[key].get())
        return options

    def update(_event=None):
        custom = mode_var.get() == "custom"
        unit = current_unit()

        def enable(widget, on, readonly=False):
            widget.state(["!disabled"] if on else ["disabled"])
            if readonly and on:
                widget.state(["readonly"])

        enable(unit_combo, custom and bool(units_by_label), readonly=True)
        enable(rounding_combo, custom, readonly=True)
        is_custom_rounding = rounding_var.get() == CUSTOM_ROUNDING
        enable(increment_entry, custom and is_custom_rounding)
        increment_label.state(["!disabled"] if custom and is_custom_rounding else ["disabled"])
        enable(symbol_combo, custom and bool(unit and unit.get("can_have_symbol")), readonly=True)
        for key, _label, capability in FLAGS:
            supported = capability is None or unit is None or unit.get(capability, False)
            enable(flag_buttons[key], custom and supported)
        try:
            options = read()
        except ValueError:
            sample_var.set("Sample: enter a rounding increment")
            return
        if mode_var.get() == "project":
            sample_var.set("Sample: Revit's project units decide")
            return
        symbol_label = "" if symbol_var.get() in (PROJECT_SYMBOL, NO_SYMBOL) else symbol_var.get().split(" [")[0]
        sample_var.set("Sample: " + "    ".join(format_sample(value, options, symbol_label)
                                                for value in SAMPLE_VALUES)
                       + ("    (project rounding)" if "accuracy" not in options else ""))

    def mode_changed():
        mode = mode_var.get()
        if mode == "inherit":
            load(parameter_default)
        elif mode == "project":
            load(None)
        update()

    def unit_changed(_event=None):
        fill_symbols(None)
        update()

    def rounding_changed(_event=None):
        if rounding_var.get() == CUSTOM_ROUNDING and not increment_var.get().strip():
            increment_var.set("1")
        update()

    for radio in (w for w in body.winfo_children() if isinstance(w, ttk.Radiobutton)):
        radio.configure(command=mode_changed)
    unit_combo.bind("<<ComboboxSelected>>", unit_changed)
    rounding_combo.bind("<<ComboboxSelected>>", rounding_changed)
    symbol_combo.bind("<<ComboboxSelected>>", update)
    increment_var.trace_add("write", lambda *_args: update())
    for key, button in flag_buttons.items():
        button.configure(command=update)

    if mode_var.get() == "inherit":
        load(parameter_default)
    else:
        load(initial_options)
    update()

    def save():
        mode = mode_var.get()
        try:
            if mode == "inherit":
                on_save(None)
            elif mode == "project":
                on_save({"use_default": True} if allow_project_default else None)
            else:
                options = read()
                if not options:
                    raise ValueError("Pick units or rounding, or use the default settings.")
                on_save(Param._coerce_unit_format(options))
        except ValueError as exc:
            messagebox.showwarning("Invalid Unit Format", str(exc), parent=editor)
            return
        editor.destroy()

    buttons = ttk.Frame(body)
    buttons.grid(row=first + 2, column=0, columnspan=2, sticky="ew", pady=(12, 0))
    ttk.Button(buttons, text="OK", command=save, style="Action.TButton").pack(side="right")
    ttk.Button(buttons, text="Cancel", command=editor.destroy).pack(side="right", padx=(0, 6))
    body.columnconfigure(1, weight=1)
    editor.bind("<Escape>", lambda _event: editor.destroy())
    return editor
