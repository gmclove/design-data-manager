"""The Schedule Builder's grid (``OverrideTable``) and the entry box with a placeholder it and the
other windows use. Moved out of ddm_gui.py (consolidation #6, 2026-12-07); ddm_gui re-exports them."""

import tkinter as tk
import tkinter.font as tkfont
from bisect import bisect_right
from tkinter import ttk

from ddm_clipboard import context_menu, copy_text, paste_text
from ddm_dropdown import SearchableCombobox
from table_view import DEFAULT_TABLE_VIEW


# Text widths, measured once: Tk's font measuring takes about 1 ms a call on some desktops (Linux on
# Wayland), and a big schedule wraps the same words tens of thousands of times (user, 2026-12-11: the
# Schedule Builder took over a minute to open the Makeup Air Unit master). Keyed by the font's actual
# family, size and style, so every table shares it; the tables never change a font's size.
_FONT_KEYS = {}
_WIDTHS = {}
_LINESPACES = {}
_CACHE_LIMIT = 500000


def _font_key(font):
    if not isinstance(font, tkfont.Font):
        return ("object", id(font))  # a stand-in font (tests): measured as itself
    name = str(font)
    key = _FONT_KEYS.get(name)
    if key is None:
        key = tuple(sorted(font.actual().items()))
        _FONT_KEYS[name] = key
    return key


def text_width(font, text):
    """About ``font.measure(text)``: the sum of its characters' widths, each measured once per font.
    Ignores kerning (a pixel or so), which only matters for where a line wraps."""
    font_key = _font_key(font)
    width = 0
    for character in str(text):
        key = (font_key, character)
        character_width = _WIDTHS.get(key)
        if character_width is None:
            if len(_WIDTHS) > _CACHE_LIMIT:
                _WIDTHS.clear()
            character_width = font.measure(character)
            _WIDTHS[key] = character_width
        width += character_width
    return width


def font_line_height(font):
    """``font.metrics("linespace")``, remembered."""
    key = _font_key(font)
    height = _LINESPACES.get(key)
    if height is None:
        height = font.metrics("linespace")
        _LINESPACES[key] = height
    return height


def _longest_fitting_prefix(text, max_width, font, suffix=""):
    """The length of the longest start of ``text`` that (with ``suffix``) fits ``max_width``: a
    binary search, since a longer start is never narrower."""
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if text_width(font, text[:middle] + suffix) <= max_width:
            low = middle
        else:
            high = middle - 1
    return low


def _wrap_text_segment(text, max_width, font):
    remaining = str(text)
    lines = []
    while remaining:
        if text_width(font, remaining) <= max_width:
            lines.append(remaining)
            break

        end = max(1, _longest_fitting_prefix(remaining, max_width, font))

        break_at = max(
            remaining.rfind(" ", 0, end),
            remaining.rfind("_", 0, end) + 1,
            max(
                (
                    index
                    for index in range(1, end)
                    if remaining[index].isupper()
                    and remaining[index - 1].islower()
                ),
                default=0,
            ),
        )
        if break_at <= 0:
            break_at = end
        lines.append(remaining[:break_at].rstrip())
        remaining = remaining[break_at:].lstrip()
    return lines or [""]


# Shown for a column with no unit format of its own: Revit uses the project's units.
PROJECT_UNITS = "Project Units"


# Section band colours, (band, tinted header), taken in turn (user, 2026-12-23).
SECTION_COLOURS = (
    ("#bfdbfe", "#eff6ff"), ("#fde68a", "#fffbeb"), ("#bbf7d0", "#f0fdf4"), ("#fbcfe8", "#fdf2f8"),
    ("#ddd6fe", "#f5f3ff"), ("#fed7aa", "#fff7ed"), ("#a5f3fc", "#ecfeff"), ("#e5e7eb", "#f9fafb"),
)


class OverrideTable(tk.Canvas):
    """A grid of default values: header rows, then labelled rows of cells.

    Columns are parameters. Two label columns on the left name each section
    (Schedule, Parameter, a family) and each row. With ``show_header`` the top
    rows are the schedule's header groups (Header Group Level N ... 1) and column headers.
    With ``hidden_names`` (a set) a Hidden Column row of checkboxes follows the
    column headers; clicking one calls ``on_hidden_toggle(parameter_name)``.
    With ``width_cells`` (one cell per column) a Column Width row follows that;
    clicking one calls ``on_width_click(column_index)``. ``format_rows``
    (``[{"label", "cells"}]``, one cell per column) adds rows under it, such as the unit formats;
    clicking a cell calls ``on_format_click(row_index, column_index)``.

    Clicking a column header, or a cell in a row with ``"selects_column"``, selects
    that column; clicking a family's labels selects the family. Ctrl adds to the
    selection and Shift selects a range. Columns and families aren't selected together.

    With ``edit_on_click`` one click on an editable cell edits it (``on_cell_double_click``
    is then called on that click). A cell with ``"bold": True`` is drawn in bold.
    With ``wrap_body`` body text wraps to each cell's width and row heights grow as needed; a row
    with ``"wrap": False`` (the formula rows) stays one line high, its text cut short with an ellipsis.

    With ``section_bands`` (``[{"name", "parameter_names", "tooltip"?, "colour"?, "level"?}]``) Section rows above
    the header groups show each schedule section over its columns, in its own colour, and tint their headers
    (user, 2026-12-23). ``level`` 0 is the outermost section; sections inside it sit on the rows below, one row
    per level, as the Header Group Level rows do (user, 2026-12-28). Headers take the innermost section's tint. Clicking a band selects its columns and calls ``on_section_click(band)``;
    right-clicking one calls ``on_section_menu(band, x_root, y_root)``. Hovering shows ``tooltip``.

    A section's first row with ``"family_action": text`` gets a button with that text under
    the section label; clicking it calls ``on_family_action(family)``. ``"family_extra_actions": [text]`` stacks
    more buttons above it; clicking one calls ``on_family_extra_action(family, text)``. ``cell_menu(row_index,
    column_index)`` adds ``(label, command)`` items to a body cell's right-click menu.

    The two label columns and the header rows (group levels, column headers, Hidden Column,
    Column Width) are frozen: they stay in place while the table scrolls. Drawn items in them
    carry the tags ``frozen_x`` and ``frozen_y``, moved to follow the view after every scroll.

    Body rows are dicts: ``{"section": str, "label": str, "cells": [cell, ...]}``,
    plus any keys the caller needs back. A cell is ``{"text": str, "state": ...,
    "editable": bool}`` where state is ``"set"`` (set at this level),
    ``"inherited"`` (shown in gray, from a level above) or ``"none"`` (shaded,
    doesn't apply).
    """

    section_width = 150
    label_width = 170
    row_height = 24
    wrapped_row_height = 32
    # The app-wide mouse-wheel handler scrolls it (ddm_clipboard).
    _ddm_scrollable = True
    # Screen pixels per inch of Revit grid column width, and the narrowest readable column.
    pixels_per_inch = 72
    min_column_width = 110

    def __init__(self, master, parameter_names, header_texts=None, groups=None, rows=None,
                 show_header=True, on_header_double_click=None, on_cell_double_click=None,
                 grid_column_widths=None, on_cell_action=None, hidden_names=None, on_hidden_toggle=None,
                 edit_on_click=False, on_family_action=None, width_cells=None, on_width_click=None,
                 header_label="Schedule", on_group_click=None, wrap_body=False, format_rows=None,
                 on_format_click=None, on_header_click=None, section_bands=None, on_section_click=None,
                 on_section_menu=None, on_family_extra_action=None, cell_menu=None):
        super().__init__(master, background="#ffffff", highlightthickness=0)
        # Called with a header group (its dict) when its caption is clicked.
        self.on_group_click = on_group_click
        # Names the header rows on the left: what they belong to.
        self.header_label = header_label
        self.parameter_names = list(parameter_names)
        self.header_texts = dict(header_texts or {})
        self.show_header = show_header
        self.rows = list(rows or [])
        self.wrap_body = wrap_body
        self.row_height = max(type(self).row_height, type(self).wrapped_row_height) if wrap_body else type(self).row_height
        self.row_offsets = []
        self.row_heights = []
        self.body_height = 0
        self.groups = []
        self.group_layout = []
        self.selected_indices = set()
        self.selection_anchor = None
        self.selected_families = set()
        self.family_anchor = None
        self.on_header_double_click = on_header_double_click
        self.on_cell_double_click = on_cell_double_click
        self.on_cell_action = on_cell_action
        self.edit_on_click = edit_on_click
        self.on_family_action = on_family_action
        self.on_family_extra_action = on_family_extra_action
        self.cell_menu = cell_menu
        # The extra buttons under a family's name: {(family, text): (left, top, right, bottom)}.
        self._family_extra_boxes = {}
        # Each family's button under its name: {family: (left, top, right, bottom)}.
        self._family_action_boxes = {}
        self.hidden_names = None if hidden_names is None else set(hidden_names)
        self.on_hidden_toggle = on_hidden_toggle
        self.width_cells = None if width_cells is None else list(width_cells)
        self.on_width_click = on_width_click
        self.format_rows = list(format_rows or [])
        self.on_format_click = on_format_click
        # One plain click on a column header (selecting it, no drag) calls on_header_click(name) when
        # the button is let go, so the Schedule Builder edits the header text in place (user, 2026-12-04).
        self.on_header_click = on_header_click
        self._header_press = None
        self.column_width = 170
        self.column_widths = []
        self._base_column_widths = []
        self.column_offsets = []
        self._last_viewport_width = None
        self.group_row_height = 30
        self.on_section_click = on_section_click
        self.on_section_menu = on_section_menu
        self.section_bands = list(section_bands or [])
        self.section_layout = []
        self._section_tip = None
        # Each section band's name, kept in view while the table scrolls sideways: (item, left, right).
        self._section_names = []
        self.header_height = 58 if show_header else 0
        self.header_font = tkfont.Font(root=self, font=DEFAULT_TABLE_VIEW.heading_font)
        self.label_font = tkfont.Font(root=self, font=("Segoe UI", 9, "bold"))
        self.body_font = tkfont.Font(root=self, font=("Segoe UI", 9))
        self.body_bold_font = tkfont.Font(root=self, font=("Segoe UI", 9, "bold"))
        self.header_top = 0
        self._cell_editor = None
        # How far the frozen items are moved now, to follow the view: (x, y).
        self._frozen_offset = (0, 0)
        # The body cell clicked last, ``(row_index, column_index)``: what Ctrl+C and Ctrl+V act on.
        self.current_cell = None
        self.bind("<Button-1>", self._on_mouse_down)
        self.bind("<B1-Motion>", self._on_mouse_drag)
        self.bind("<Double-Button-1>", self._on_double_click)
        self.bind("<ButtonRelease-1>", self._on_mouse_up, add="+")
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda _event: self._hide_section_tip(), add="+")
        for key in ("<Control-c>", "<Control-C>"):
            self.bind(key, lambda _event: self.copy() and "break")
        for key in ("<Control-v>", "<Control-V>"):
            self.bind(key, lambda _event: self.paste() and "break")
        self.bind("<Button-3>", self._on_right_click)
        self.bind("<Configure>", self._on_configure, add="+")
        self.set_grid_column_widths(grid_column_widths or [1.0] * len(self.parameter_names))
        self.set_groups(groups or [])

    @property
    def left(self):
        return self.section_width + self.label_width

    @property
    def hidden_row_top(self):
        return self.header_top + self.header_height

    @property
    def hidden_row_height(self):
        return self.row_height if self.show_header and self.hidden_names is not None else 0

    @property
    def width_row_top(self):
        return self.hidden_row_top + self.hidden_row_height

    @property
    def width_row_height(self):
        return self.row_height if self.show_header and self.width_cells is not None else 0

    @property
    def frozen_bottom(self):
        """Where the frozen header rows end: the header groups and column headers stay in view
        while the table scrolls; the rows under them (Hidden Column, Column Width, the unit formats)
        scroll away with the body (user, 2026-12-04)."""
        return self.hidden_row_top if self.show_header else 0

    @property
    def format_rows_top(self):
        return self.width_row_top + self.width_row_height

    @property
    def format_rows_height(self):
        return self.row_height * len(self.format_rows) if self.show_header else 0

    @property
    def body_top(self):
        return self.format_rows_top + self.format_rows_height

    def set_grid_column_widths(self, widths_in_inches):
        self._layout_columns(widths_in_inches)
        self._draw_grid()

    def _layout_columns(self, widths_in_inches):
        """Each column's width and left edge, from its width in inches (no drawing)."""
        self._base_column_widths = [
            max(self.min_column_width, int(float(width) * self.pixels_per_inch)) for width in widths_in_inches
        ]
        if len(self._base_column_widths) != len(self.parameter_names):
            self._base_column_widths = [self.column_width] * len(self.parameter_names)
        self._fit_columns_to_viewport()

    def _fit_columns_to_viewport(self):
        """Stretch only the last column to fill spare viewport width."""
        self.column_widths = list(self._base_column_widths)
        spare_width = self.winfo_width() - self.left - sum(self.column_widths)
        if self.column_widths and spare_width > 0:
            self.column_widths[-1] += spare_width
        self.column_width = self.column_widths[0] if self.column_widths else 170
        self._set_column_offsets()

    def _set_column_offsets(self):
        self.column_offsets = []
        offset = self.left
        for width in self.column_widths:
            self.column_offsets.append(offset)
            offset += width

    def _on_configure(self, event):
        if event.width == self._last_viewport_width:
            return
        self._last_viewport_width = event.width
        self._draw_grid()

    def _wrap_header_segment(self, text, max_width):
        return _wrap_text_segment(text, max_width, self.header_font)

    def _wrapped_header_text(self, parameter_name, max_width):
        return self._wrap_header_segment(self.header_texts.get(parameter_name, parameter_name), max_width)

    def set_groups(self, groups):
        self._layout_groups(groups)
        self._draw_grid()

    def _layout_groups(self, groups):
        """Which lane (Header Group Level row) each header group sits in (no drawing)."""
        self.groups = [dict(group) for group in groups]
        parameter_indices = {name: index for index, name in enumerate(self.parameter_names)}
        candidates = []
        for group in self.groups:
            indices = [parameter_indices[name] for name in group["parameter_names"] if name in parameter_indices]
            if len(indices) != len(group["parameter_names"]) or not indices:
                continue
            candidates.append((min(indices), max(indices), group))

        candidates.sort(key=lambda item: (item[0], -item[1]))
        lane_ends = []
        self.group_layout = []
        for start_index, end_index, group in candidates:
            lane = next((index for index, end in enumerate(lane_ends) if end < start_index), len(lane_ends))
            if lane == len(lane_ends):
                lane_ends.append(end_index)
            else:
                lane_ends[lane] = end_index
            self.group_layout.append((lane, start_index, end_index, group))

        self._layout_sections()
        if self.show_header and self.parameter_names:
            self.header_top = self.section_row_height + max(1, len(lane_ends)) * self.group_row_height
        else:
            self.header_top = 0

    section_lane_height = 26

    @property
    def section_levels(self):
        """How many Section rows: one per nesting level."""
        if not (self.show_header and self.section_layout):
            return 0
        return 1 + max(item[4] for item in self.section_layout)

    @property
    def section_row_height(self):
        return self.section_lane_height * self.section_levels

    def _layout_sections(self):
        """Where each section band sits: ``[(start, end, colour index, band, level)]`` (no drawing)."""
        indices = {name: index for index, name in enumerate(self.parameter_names)}
        self.section_layout = []
        for number, band in enumerate(self.section_bands):
            found = [indices[name] for name in band["parameter_names"] if name in indices]
            if found:
                self.section_layout.append((min(found), max(found), band.get("colour", number) % len(SECTION_COLOURS),
                                            band, int(band.get("level", 0))))

    def section_of_index(self, index, level=None):
        """The section band over column ``index`` at ``level`` (by default the innermost), as
        ``(start, end, colour, band, level)``, or ``None``."""
        found = [item for item in self.section_layout if item[0] <= index <= item[1] and level in (None, item[4])]
        return max(found, key=lambda item: item[4]) if found else None

    def _section_at(self, event):
        """The section band under the event, or ``None``."""
        canvas_y = self._cy(event)
        if not self.section_row_height or canvas_y >= self.section_row_height:
            return None
        column = self._column_at(self._cx(event))
        level = int(canvas_y // self.section_lane_height)
        found = self.section_of_index(column, level) if column is not None else None
        return found[3] if found else None

    def select_section(self, band):
        """Select the columns of section ``band``."""
        names = set(band["parameter_names"])
        self.selected_indices = {index for index, name in enumerate(self.parameter_names) if name in names}
        self.selected_families = set()
        self._draw_grid()

    def set_columns(self, parameter_names, rows, header_texts=None, groups=(), hidden_names=None,
                    width_cells=None, grid_column_widths=None, selected_names=(), format_rows=None,
                    section_bands=None):
        """Show another set of columns (and rows) in place, drawn once: the window, its scroll
        position and the selected columns (by name) stay, so nothing flashes."""
        self.finish_cell_edit(commit=False)
        self.parameter_names = list(parameter_names)
        self.rows = list(rows)
        self.header_texts = dict(header_texts or {})
        if self.hidden_names is not None and hidden_names is not None:
            self.hidden_names = set(hidden_names)
        if self.width_cells is not None and width_cells is not None:
            self.width_cells = list(width_cells)
        if format_rows is not None:
            self.format_rows = list(format_rows)
        if section_bands is not None:
            self.section_bands = list(section_bands)
        selected = set(selected_names)
        self.selected_indices = {index for index, name in enumerate(self.parameter_names) if name in selected}
        self.selected_families &= set(self._family_names())
        self.selection_anchor = self.family_anchor = None
        self.current_cell = None
        self._layout_columns(grid_column_widths or [1.0] * len(self.parameter_names))
        self._layout_groups(groups)
        self._draw_grid()

    def set_header_texts(self, header_texts):
        self.header_texts = dict(header_texts)
        self._draw_grid()

    def set_rows(self, rows):
        self.rows = list(rows)
        self._draw_grid()

    def set_hidden_names(self, hidden_names):
        self.hidden_names = set(hidden_names)
        self._draw_grid()

    def set_width_cells(self, width_cells):
        self.width_cells = list(width_cells)
        self._draw_grid()

    def set_format_rows(self, format_rows):
        self.format_rows = list(format_rows)
        self._draw_grid()

    def get_selected_parameter_names(self):
        return [
            self.parameter_names[index]
            for index in range(len(self.parameter_names))
            if index in self.selected_indices
        ]

    def get_selected_family_names(self):
        return [name for name in self._family_names() if name in self.selected_families]

    def _family_names(self):
        """The families with rows in the table, in order."""
        return list(dict.fromkeys(row["family"] for row in self.rows if row.get("family")))

    def _cx(self, event):
        """The canvas x under the event; the frozen label columns don't scroll."""
        return event.x if event.x < self.left else self.canvasx(event.x)

    def _cy(self, event):
        """The canvas y under the event; the frozen header rows don't scroll."""
        return event.y if event.y < self.frozen_bottom else self.canvasy(event.y)

    def see_columns(self, names):
        """Scroll sideways just enough to show the columns ``names`` (the view stays put while they're
        in sight): after a move, the view follows the moved columns (user, 2026-12-11)."""
        indices = [index for index, name in enumerate(self.parameter_names) if name in set(names)]
        if not indices:
            return
        self.update_idletasks()
        right_edge = self.column_offsets[-1] + self.column_widths[-1]
        if right_edge <= 0:
            return
        view_left = self.canvasx(0) + self.left  # the frozen label columns cover the left
        view_right = self.canvasx(0) + self.winfo_width()
        first = self.column_offsets[indices[0]]
        last = self.column_offsets[indices[-1]] + self.column_widths[indices[-1]]
        if first < view_left:
            target = first - self.left
        elif last > view_right:
            target = min(first - self.left, last - self.winfo_width())
        else:
            return
        self.xview_moveto(max(0.0, target) / right_edge)
        self.on_view_changed()

    def on_view_changed(self):
        """After a scroll: move the frozen columns and rows back into view."""
        x, y = self.canvasx(0), self.canvasy(0)
        dx, dy = x - self._frozen_offset[0], y - self._frozen_offset[1]
        if dx:
            self.move("frozen_x", dx, 0)
        if dy:
            self.move("frozen_y", 0, dy)
        self._frozen_offset = (x, y)
        self._place_section_names()

    def _place_section_names(self):
        """Keep each section band's name in view: at the band's left edge, or at the view's left edge while
        the band runs on past it, until the band's own right edge (user, 2026-12-28)."""
        view_left = self.canvasx(0) + self.left
        for item, left, right in getattr(self, "_section_names", ()):
            coords = self.coords(item)
            if not coords:
                continue
            bounds = self.bbox(item)
            width = (bounds[2] - bounds[0]) if bounds else 0
            x = min(max(left + 8, view_left + 8), max(left + 8, right - width - 8))
            self.coords(item, x, coords[1])

    def _freeze(self):
        """Tag what was just drawn in the label columns and header rows, and stack them on top."""
        for item in self.find_all():
            if self.type(item) == "window":
                continue
            coords = self.coords(item)
            in_columns = max(coords[0::2]) <= self.left
            in_rows = self.show_header and max(coords[1::2]) <= self.frozen_bottom
            if in_rows:
                self.addtag_withtag("frozen_y", item)
            if in_columns:
                self.addtag_withtag("frozen_x", item)
            if in_rows and in_columns:
                self.addtag_withtag("frozen_corner", item)
        self.tag_raise("frozen_y")
        self.tag_raise("frozen_x")
        self.tag_raise("frozen_corner")
        self._frozen_offset = (0, 0)
        self.on_view_changed()

    def _column_at(self, canvas_x):
        for index, (left, width) in enumerate(zip(self.column_offsets, self.column_widths)):
            if left <= canvas_x < left + width:
                return index
        return None

    def _parameter_index_at(self, event):
        """The column whose header was clicked, or ``None`` outside the header row."""
        canvas_y = self._cy(event)
        if not self.show_header or not self.parameter_names:
            return None
        if not self.header_top <= canvas_y < self.hidden_row_top:
            return None
        return self._column_at(self._cx(event))

    def _selectable_column_at(self, event):
        """The column whose header, or a cell in a ``"selects_column"`` row, is under the event."""
        index = self._parameter_index_at(event)
        if index is not None:
            return index
        cell = self._cell_at(event)
        if cell is not None and self.rows[cell[0]].get("selects_column"):
            return cell[1]
        return None

    def _family_at(self, event):
        """The family whose labels (left of its values) are under the event, or ``None``."""
        canvas_y = self._cy(event)
        if self._cx(event) >= self.left or canvas_y < self.body_top:
            return None
        row_index = self._row_index_at(canvas_y)
        return self.rows[row_index].get("family") if row_index is not None else None

    def _hidden_toggle_at(self, event):
        """The column whose Hidden Column checkbox is under the event, or ``None``."""
        if not self.hidden_row_height:
            return None
        if not self.hidden_row_top <= self._cy(event) < self.width_row_top:
            return None
        return self._column_at(self._cx(event))

    def _width_cell_at(self, event):
        """The column whose Column Width cell is under the event, or ``None``."""
        if not self.width_row_height:
            return None
        if not self.width_row_top <= self._cy(event) < self.format_rows_top:
            return None
        return self._column_at(self._cx(event))

    def _format_cell_at(self, event):
        """``(row_index, column_index)`` of the format row cell under the event, or ``None``."""
        if not self.format_rows_height:
            return None
        canvas_y = self._cy(event)
        if not self.format_rows_top <= canvas_y < self.body_top:
            return None
        column = self._column_at(self._cx(event))
        if column is None:
            return None
        return int((canvas_y - self.format_rows_top) // self.row_height), column

    def _group_at(self, event):
        """The header group whose caption box is under the event, or ``None``."""
        if not self.show_header or not self.group_layout:
            return None
        canvas_y = self._cy(event)
        if canvas_y >= self.header_top:
            return None
        if canvas_y < self.section_row_height:
            return None
        lane = int((canvas_y - self.section_row_height) // self.group_row_height)
        column = self._column_at(self._cx(event))
        if column is None:
            return None
        for group_lane, start_index, end_index, group in self.group_layout:
            if group_lane == lane and start_index <= column <= end_index:
                return group
        return None

    def group_bbox(self, group):
        """``(left, top, width, height)`` of a header group's caption box in canvas coordinates,
        where it shows now (the header rows are frozen), or ``None`` when it isn't drawn."""
        for lane, start_index, end_index, laid_out in self.group_layout:
            if laid_out is group or laid_out["parameter_names"] == group["parameter_names"]:
                left = self.column_offsets[start_index]
                right = self.column_offsets[end_index] + self.column_widths[end_index]
                top = self.section_row_height + lane * self.group_row_height + self._frozen_offset[1]
                return left, top, right - left, self.group_row_height
        return None

    def _cell_at(self, event):
        """``(row_index, column_index)`` of the body cell under the event, or ``None``."""
        canvas_y = self._cy(event)
        if canvas_y < self.body_top:
            return None
        row_index = self._row_index_at(canvas_y)
        column_index = self._column_at(self._cx(event))
        if row_index is None or column_index is None:
            return None
        return row_index, column_index

    def _row_index_at(self, canvas_y):
        relative_y = canvas_y - self.body_top
        if relative_y < 0 or relative_y >= self.body_height:
            return None
        return bisect_right(self.row_offsets, relative_y) - 1

    def _row_top(self, row_index):
        return self.body_top + self.row_offsets[row_index]

    def cell_bbox(self, row_index: int, column_index: int):
        """``(left, top, width, height)`` of a body cell in canvas coordinates."""
        return (
            self.column_offsets[column_index],
            self._row_top(row_index),
            self.column_widths[column_index],
            self.row_heights[row_index],
        )

    def header_cell_bbox(self, column_index: int):
        """``(left, top, width, height)`` of a box for editing a column's header text in place: across
        the header's middle, where it shows now (the header rows are frozen)."""
        height = min(self.header_height, 28)
        return (
            self.column_offsets[column_index],
            self.header_top + (self.header_height - height) / 2 + self._frozen_offset[1],
            self.column_widths[column_index],
            height,
        )

    def width_cell_bbox(self, column_index: int):
        """``(left, top, width, height)`` of a Column Width cell in canvas coordinates (the row
        scrolls with the body)."""
        return (
            self.column_offsets[column_index],
            self.width_row_top,
            self.column_widths[column_index],
            self.width_row_height,
        )

    def start_cell_edit(self, row_index: int, column_index: int, value: str, on_commit,
                        placeholder: str = "", choices=None, on_tab=None, bbox=None):
        """Edit one body cell in place, with a box laid over the cell.

        Enter, Tab or clicking elsewhere commits and calls ``on_commit(text)``;
        Escape cancels. Tab then calls ``on_tab()`` to move on. With ``choices`` the
        box is a drop-down whose blank first entry clears the value. ``bbox`` places
        the box over a cell outside the body.
        """
        self.finish_cell_edit(commit=True)
        left, top, width, height = bbox or self.cell_bbox(row_index, column_index)
        if choices is not None:
            editor = SearchableCombobox(self, values=["", *choices], state="readonly")
            editor.set(value)
            editor.bind("<<ComboboxSelected>>", lambda _event: finish(True), add="+")
        else:
            editor = PlaceholderEntry(self, placeholder=placeholder)
            if value:
                editor.insert(0, value)
                editor.selection_range(0, tk.END)
            # A drop-down list takes focus while open, so only a text box commits on focus loss.
            editor.bind("<FocusOut>", lambda _event: finish(True), add="+")
        # Over a frozen header row, the box moves with it.
        tags = ("frozen_y",) if self.show_header and top - self._frozen_offset[1] < self.frozen_bottom else ()
        window = self.create_window(left, top, window=editor, anchor="nw", width=width, height=height, tags=tags)
        done = False

        def finish(commit, then=None):
            nonlocal done
            if done:
                return "break"
            done = True
            text = editor.get()
            self._cell_editor = None
            self.delete(window)
            editor.destroy()
            if commit:
                on_commit(text)
            if then is not None:
                then()
            return "break"

        editor.bind("<Return>", lambda _event: finish(True), add="+")
        editor.bind("<KP_Enter>", lambda _event: finish(True), add="+")
        editor.bind("<Escape>", lambda _event: finish(False), add="+")
        editor.bind("<Tab>", lambda _event: finish(True, on_tab), add="+")
        editor.focus_set()
        self._cell_editor = (editor, finish)
        return editor

    def finish_cell_edit(self, commit: bool = True):
        """Commit (or cancel) the cell being edited, if any."""
        if self._cell_editor is not None:
            self._cell_editor[1](commit)

    def _on_mouse_down(self, event):
        self.finish_cell_edit(commit=True)
        if not self.winfo_exists():
            return "break"  # committing the edit redrew the window with a new table (the section window)
        # Keys go to the table, for Ctrl+C and Ctrl+V; an editor opened below takes them instead.
        self.focus_set()
        self.current_cell = self._cell_at(event)
        extra = self._family_extra_action_at(event)
        if extra is not None:
            if self.on_family_extra_action is not None:
                self.on_family_extra_action(*extra)
            return
        family_action = self._family_action_at(event)
        if family_action is not None:
            if self.on_family_action is not None:
                self.on_family_action(family_action)
            return
        action = self._action_at(event)
        if action is not None:
            if self.on_cell_action is not None:
                self.on_cell_action(*action)
            return
        toggle = self._hidden_toggle_at(event)
        if toggle is not None:
            if self.on_hidden_toggle is not None:
                self.on_hidden_toggle(self.parameter_names[toggle])
            return
        width_cell = self._width_cell_at(event)
        if width_cell is not None:
            if self.on_width_click is not None:
                self.on_width_click(width_cell)
            return
        format_cell = self._format_cell_at(event)
        if format_cell is not None:
            row_index, column_index = format_cell
            cell = self.format_rows[row_index]["cells"][column_index]
            if self.on_format_click is not None and cell.get("editable", True) and cell.get("state") != "none":
                self.on_format_click(row_index, column_index)
            return
        band = self._section_at(event)
        if band is not None:
            self.select_section(band)
            if self.on_section_click is not None:
                self.on_section_click(band)
            return
        group = self._group_at(event)
        if group is not None:
            if self.on_group_click is not None:
                self.on_group_click(group)
            return
        family = self._family_at(event)
        if family is not None:
            self._select_family(family, event.state)
            return
        index = self._selectable_column_at(event)
        header_index = self._parameter_index_at(event)
        self._header_press = header_index if header_index is not None and not event.state & 0x0005 else None
        if index is not None:
            self.selected_families = set()
            if event.state & 0x0004:
                if index in self.selected_indices:
                    self.selected_indices.remove(index)
                else:
                    self.selected_indices.add(index)
                self.selection_anchor = index
            elif event.state & 0x0001 and self.selection_anchor is not None:
                self._select_range(self.selection_anchor, index)
            else:
                self.selection_anchor = index
                self.selected_indices = {index}
            self._draw_grid()
            if event.state & 0x0005:
                return  # Ctrl- and Shift-clicks only select
        if not self.edit_on_click:
            return
        cell = self._cell_at(event)
        if cell is not None and self.rows[cell[0]]["cells"][cell[1]].get("editable") and self.on_cell_double_click:
            self.on_cell_double_click(*cell)

    def _select_family(self, family, state):
        self.selected_indices = set()
        names = self._family_names()
        if state & 0x0004:
            self.selected_families ^= {family}
            self.family_anchor = family
        elif state & 0x0001 and self.family_anchor in names:
            first, last = sorted((names.index(self.family_anchor), names.index(family)))
            self.selected_families = set(names[first:last + 1])
        else:
            self.family_anchor = family
            self.selected_families = {family}
        self._draw_grid()

    def _on_mouse_drag(self, event):
        index = self._selectable_column_at(event)
        if index != self._header_press:
            self._header_press = None  # a drag across headers only selects
        if index is None or self.selection_anchor is None:
            return
        self._select_range(self.selection_anchor, index)
        self._draw_grid()

    def _select_range(self, start_index, end_index):
        first_index, last_index = sorted((start_index, end_index))
        self.selected_indices = set(range(first_index, last_index + 1))

    def _on_mouse_up(self, event):
        index, self._header_press = self._header_press, None
        if index is not None and self.on_header_click is not None and index == self._parameter_index_at(event):
            self.on_header_click(self.parameter_names[index])

    def _on_double_click(self, event):
        index = self._parameter_index_at(event)
        if index is not None:
            if self.on_header_click is not None:
                return  # the click already started the edit
            if self.on_header_double_click is not None:
                self.on_header_double_click(self.parameter_names[index])
            return
        if self.edit_on_click:
            return  # the first click already started the edit
        cell = self._cell_at(event)
        if cell is not None and self.on_cell_double_click is not None:
            self.on_cell_double_click(*cell)

    def _label_cell(self, x, y, width, height, text, fill="#f1f5f3", font=None):
        self.create_rectangle(x, y, x + width, y + height, fill=fill, outline="#c8d2ce")
        if text:
            self.create_text(
                x + 6, y + height / 2, text=text, anchor="w",
                width=max(1, width - 10), font=font or self.label_font,
            )

    def _draw_grid(self):
        self.delete("all")
        if not self.parameter_names:
            return

        self._layout_rows()
        self._fit_columns_to_viewport()
        if self.show_header:
            wrapped_headers = [
                self._wrapped_header_text(name, max(1, self.column_widths[index] - 14))
                for index, name in enumerate(self.parameter_names)
            ]
            line_height = font_line_height(self.header_font)
            self.header_height = max(58, max(len(lines) for lines in wrapped_headers) * line_height + 20)
        else:
            wrapped_headers = []
            self.header_height = 0

        right = self.column_offsets[-1] + self.column_widths[-1]
        total_height = self.body_top + self.body_height
        self.configure(height=min(max(total_height, 1), 480), scrollregion=(0, 0, right, total_height))

        self._draw_body(right)
        if self.show_header:
            self._draw_header(wrapped_headers)
        self._freeze()

    def _wrap_body_text(self, text, max_width, font):
        return [
            wrapped
            for segment in ("" if text is None else str(text)).splitlines() or [""]
            for wrapped in _wrap_text_segment(segment, max(1, max_width), font)
        ]

    def _layout_rows(self):
        self.row_offsets = []
        self.row_heights = []
        offset = 0
        for row in self.rows:
            height = self.row_height
            if self.wrap_body and row.get("wrap", True):
                line_height = font_line_height(self.body_font)
                line_count = len(self._wrap_body_text(
                    row.get("label", ""), self.label_width - 12, self.label_font,
                ))
                for index, cell in enumerate(row["cells"]):
                    if cell.get("action") or cell.get("state") == "none" or not cell.get("text"):
                        continue
                    font = self.body_bold_font if cell.get("bold") else self.body_font
                    wrapped = self._wrap_body_text(cell["text"], self.column_widths[index] - 12, font)
                    line_count = max(line_count, len(wrapped))
                    line_height = max(line_height, font_line_height(font))
                height = max(height, line_count * line_height + 8)
            self.row_offsets.append(offset)
            self.row_heights.append(height)
            offset += height
        self.body_height = offset

    def _draw_header(self, wrapped_headers):
        lane_count = (self.header_top - self.section_row_height) // self.group_row_height
        self._label_cell(0, 0, self.section_width, self.frozen_bottom, self.header_label)
        if self.body_top > self.frozen_bottom:
            # The column settings rows under the headers scroll with the body; their own section label.
            self._label_cell(0, self.frozen_bottom, self.section_width, self.body_top - self.frozen_bottom, "Column Settings")
        if self.section_row_height:
            self._draw_section_row()
        for lane in range(lane_count):
            top = self.section_row_height + lane * self.group_row_height
            self._label_cell(self.section_width, top, self.label_width, self.group_row_height,
                             f"Header Group Level {lane_count - lane}")
            for index in range(len(self.parameter_names)):
                left = self.column_offsets[index]
                self.create_rectangle(
                    left, top, left + self.column_widths[index], top + self.group_row_height,
                    fill="#f1f5f3", outline="#c8d2ce",
                )
        self._label_cell(self.section_width, self.header_top, self.label_width, self.header_height, "Column Header")

        for lane, start_index, end_index, group in self.group_layout:
            left = self.column_offsets[start_index]
            right = self.column_offsets[end_index] + self.column_widths[end_index]
            top = self.section_row_height + lane * self.group_row_height
            self.create_rectangle(left, top, right, top + self.group_row_height, fill="#dce9e4", outline="#7a9187", width=2)
            self.create_text(
                (left + right) / 2, top + self.group_row_height / 2,
                text=group["caption"], width=max(1, right - left - 12), font=("Segoe UI", 10, "bold"),
            )

        for index, header_lines in enumerate(wrapped_headers):
            left = self.column_offsets[index]
            right = left + self.column_widths[index]
            selected = index in self.selected_indices
            section = self.section_of_index(index)
            self.create_rectangle(
                left, self.header_top, right, self.frozen_bottom,
                fill="#dcefe7" if selected else (SECTION_COLOURS[section[2]][1] if section else "#ffffff"),
                outline="#7a9187" if selected else "#c8d2ce",
                width=2 if selected else 1,
            )
            self.create_text(
                (left + right) / 2, self.header_top + self.header_height / 2,
                text="\n".join(header_lines), width=self.column_widths[index] - 14,
                justify="center", font=self.header_font,
            )

        if self.hidden_row_height:
            self._draw_hidden_row()
        if self.width_row_height:
            self._draw_width_row()
        if self.format_rows_height:
            self._draw_format_rows()

    def _draw_section_row(self):
        """The Section rows: a coloured band over each section's columns, named; sections inside another
        on the rows below it, one per level (labelled like the Header Group Level rows: the top row is the highest)."""
        self._section_names = []
        height = self.section_lane_height
        levels = self.section_levels
        for level in range(levels):
            top = level * height
            label = "Section" if levels == 1 else f"Section Level {levels - level}"
            self._label_cell(self.section_width, top, self.label_width, height, label)
            for index in range(len(self.parameter_names)):
                left = self.column_offsets[index]
                self.create_rectangle(left, top, left + self.column_widths[index], top + height,
                                      fill="#ffffff", outline="#c8d2ce")
        for start, end, colour, band, level in self.section_layout:
            left = self.column_offsets[start]
            right = self.column_offsets[end] + self.column_widths[end]
            top = level * height
            strong, _light = SECTION_COLOURS[colour]
            self.create_rectangle(left + 1, top + 1, right - 1, top + height - 1, fill=strong, outline="#475569", width=1)
            item = self.create_text(
                left + 8, top + height / 2,
                text=self._fit_text(band["name"], max(1, right - left - 16), self.label_font),
                anchor="w", font=self.label_font, fill="#111827",
            )
            self._section_names.append((item, left, right))

    def _show_section_tip(self, event, band):
        text = band.get("tooltip") if band else None
        if not text:
            self._hide_section_tip()
            return
        if self._section_tip is None:
            tip = tk.Toplevel(self)
            tip.wm_overrideredirect(True)
            label = tk.Label(tip, text=text, background="#fffbe6", relief="solid", borderwidth=1,
                             justify="left", font=("Segoe UI", 9), padx=6, pady=3)
            label.pack()
            self._section_tip = (tip, label)
        tip, label = self._section_tip
        label.configure(text=text)
        tip.wm_geometry(f"+{event.x_root + 12}+{event.y_root + 16}")

    def _hide_section_tip(self):
        if self._section_tip is not None:
            self._section_tip[0].destroy()
            self._section_tip = None

    def _draw_format_rows(self):
        for row_index, row in enumerate(self.format_rows):
            top = self.format_rows_top + row_index * self.row_height
            height = self.row_height
            self._label_cell(self.section_width, top, self.label_width, height, row["label"])
            for index, cell in enumerate(row["cells"]):
                left = self.column_offsets[index]
                state = cell.get("state", "set")
                self.create_rectangle(left, top, left + self.column_widths[index], top + height,
                                      fill="#e5e9e7" if state == "none" else "#ffffff", outline="#c8d2ce")
                if cell.get("text") and state != "none":
                    self.create_text(
                        left + 6, top + height / 2, anchor="w", font=self.body_font,
                        text=self._fit_text(cell["text"], self.column_widths[index] - 12, self.body_font),
                        fill="#9ca3af" if state == "inherited" else "#111827",
                    )

    def _draw_width_row(self):
        top = self.width_row_top
        height = self.width_row_height
        self._label_cell(self.section_width, top, self.label_width, height, "Column Width (in)")
        for index, cell in enumerate(self.width_cells):
            left = self.column_offsets[index]
            self.create_rectangle(left, top, left + self.column_widths[index], top + height,
                                  fill="#ffffff", outline="#c8d2ce")
            self.create_text(
                left + 6, top + height / 2, text=cell["text"], anchor="w", font=self.body_font,
                fill="#9ca3af" if cell["state"] == "inherited" else "#111827",
            )

    def _draw_hidden_row(self):
        top = self.hidden_row_top
        height = self.hidden_row_height
        self._label_cell(self.section_width, top, self.label_width, height, "Hidden Column")
        size = 14
        for index, name in enumerate(self.parameter_names):
            left = self.column_offsets[index]
            hidden = name in self.hidden_names
            self.create_rectangle(left, top, left + self.column_widths[index], top + height,
                                  fill="#f1f5f3" if hidden else "#ffffff", outline="#c8d2ce")
            box_left = left + (self.column_widths[index] - size) / 2
            box_top = top + (height - size) / 2
            self.create_rectangle(box_left, box_top, box_left + size, box_top + size,
                                  fill="#ffffff", outline="#374151")
            if hidden:
                self.create_line(
                    box_left + 3, box_top + size / 2, box_left + size / 2 - 1, box_top + size - 4,
                    box_left + size - 3, box_top + 3, fill="#111827", width=2,
                )

    def _draw_body(self, right):
        section_start = 0
        self._family_action_boxes = {}
        self._family_extra_boxes = {}
        for row_index, row in enumerate(self.rows + [None]):
            starts_section = row is None or (row_index > 0 and row.get("section"))
            if starts_section and row_index > section_start:
                # The section label spans every row since the last section started.
                top = self._row_top(section_start)
                height = sum(self.row_heights[section_start:row_index])
                first = self.rows[section_start]
                if first.get("family_action") or first.get("family_extra_actions"):
                    self._draw_family_section(first, top, height)
                else:
                    self._label_cell(0, top, self.section_width, height, first.get("section", ""),
                                     fill=self._label_fill(first))
                # In two parts: the one under the labels stays with them as the table scrolls.
                self.create_line(0, top, self.left, top, fill="#374151", width=2)
                self.create_line(self.left, top, right, top, fill="#374151", width=2)
                section_start = row_index
            if row is None:
                break

            top = self._row_top(row_index)
            height = self.row_heights[row_index]
            label = "\n".join(self._wrap_body_text(row.get("label", ""), self.label_width - 12, self.label_font)) \
                if self.wrap_body else row.get("label", "")
            self._label_cell(self.section_width, top, self.label_width, height, label,
                             fill=self._label_fill(row, "#f8faf9"))
            for index, cell in enumerate(row["cells"]):
                left = self.column_offsets[index]
                if cell.get("action"):
                    self._draw_action_cell(row_index, index)
                    continue
                state = cell.get("state", "set")
                if row.get("selects_column") and index in self.selected_indices:
                    fill = "#dcefe7"
                elif state == "none":
                    fill = "#e5e9e7"
                elif cell.get("editable"):
                    fill = "#ffffff"
                else:
                    fill = "#f8faf9"
                self.create_rectangle(left, top, left + self.column_widths[index], top + height,
                                      fill=fill, outline="#c8d2ce")
                if cell.get("text") and state != "none":
                    font = self.body_bold_font if cell.get("bold") else self.body_font
                    text = ("\n".join(self._wrap_body_text(cell["text"], self.column_widths[index] - 12, font))
                            if self.wrap_body and row.get("wrap", True)
                            else self._fit_text(cell["text"], self.column_widths[index] - 12, font))
                    self.create_text(
                        left + 6, top + height / 2,
                        text=text, anchor="w",
                        font=font, fill="#9ca3af" if state == "inherited" else "#111827",
                    )

    def _draw_family_section(self, row, top, height):
        """A family's section label: its name at the top and its button underneath."""
        width = self.section_width
        self.create_rectangle(0, top, width, top + height, fill=self._label_fill(row), outline="#c8d2ce")
        self.create_text(6, top + 6, text=row.get("section", ""), anchor="nw", width=width - 10, font=self.label_font)
        bottom = top + height - 6
        buttons = ([(row["family_action"], False)] if row.get("family_action") else []) + [
            (text, True) for text in row.get("family_extra_actions", ())]
        for text, extra in buttons:
            box = (6, bottom - 22, width - 6, bottom)
            self.create_rectangle(*box, fill="#dce9e4", outline="#7a9187")
            self.create_text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, text=text, font=self.label_font)
            if extra:
                self._family_extra_boxes[(row["family"], text)] = box
            else:
                self._family_action_boxes[row["family"]] = box
            bottom -= 26

    def _label_fill(self, row, fill="#f1f5f3"):
        return "#dcefe7" if row.get("family") in self.selected_families else fill

    def _action_span(self, row_index: int, column_index: int):
        """The first row and row count of the action button covering this cell.

        Consecutive rows of the same family with the same action in a column merge
        into one button.
        """
        def same(index):
            row = self.rows[index]
            return (
                row.get("family") == self.rows[row_index].get("family")
                and row["cells"][column_index].get("action") == self.rows[row_index]["cells"][column_index]["action"]
            )

        first = row_index
        while first > 0 and same(first - 1):
            first -= 1
        last = row_index
        while last + 1 < len(self.rows) and same(last + 1):
            last += 1
        return first, last - first + 1

    def _draw_action_cell(self, row_index: int, column_index: int):
        first, count = self._action_span(row_index, column_index)
        if first != row_index:
            return
        left, top, width, _height = self.cell_bbox(row_index, column_index)
        height = sum(self.row_heights[first:first + count])
        self.create_rectangle(left, top, left + width, top + height, fill="#e5e9e7", outline="#c8d2ce")
        self.create_rectangle(
            left + 6, top + 6, left + width - 6, top + height - 6,
            fill="#dce9e4", outline="#7a9187",
        )
        self.create_text(
            left + width / 2, top + height / 2,
            text=self.rows[row_index]["cells"][column_index]["action"],
            width=max(1, width - 20), justify="center", font=self.label_font,
        )

    def _action_at(self, event):
        """``(row_index, column_index)`` of the action button under the event, or ``None``."""
        cell = self._cell_at(event)
        if cell is None or not self.rows[cell[0]]["cells"][cell[1]].get("action"):
            return None
        return cell

    def _family_extra_action_at(self, event):
        """``(family, text)`` of the extra family button under the event, or ``None``."""
        x, y = self._cx(event), self._cy(event)
        return next((key for key, (left, top, right, bottom) in self._family_extra_boxes.items()
                     if left <= x <= right and top <= y <= bottom), None)

    def _family_action_at(self, event):
        """The family whose button (under its name) is under the event, or ``None``."""
        x, y = self._cx(event), self._cy(event)
        return next(
            (family for family, (left, top, right, bottom) in self._family_action_boxes.items()
             if left <= x <= right and top <= y <= bottom),
            None,
        )

    def _on_motion(self, event):
        band = self._section_at(event)
        self._show_section_tip(event, band)
        clickable = band is not None or any(found is not None for found in (
            self._family_action_at(event), self._family_extra_action_at(event),
            self._action_at(event), self._hidden_toggle_at(event), self._family_at(event),
            self._selectable_column_at(event),
        ))
        self.configure(cursor="hand2" if clickable else "")

    def copied_text(self):
        """What Ctrl+C copies: the clicked cell's value; else the selected columns' parameter
        names (tab-separated, as Excel lays out a row); else the selected families' names."""
        if self.current_cell is not None:
            row_index, column_index = self.current_cell
            if row_index < len(self.rows) and column_index < len(self.rows[row_index]["cells"]):
                cell = self.rows[row_index]["cells"][column_index]
                if not cell.get("action") and cell.get("state") != "none":
                    return str(cell.get("text") or "")
        if self.selected_indices:
            return "\t".join(self.parameter_names[index] for index in sorted(self.selected_indices))
        if self.selected_families:
            return "\n".join(name for name in self._family_names() if name in self.selected_families)
        return None

    def copy(self):
        """Ctrl+C: copy the clicked cell (or the selected columns' or families' names)."""
        text = self.copied_text()
        if text is None:
            return False
        copy_text(self, text)
        return True

    def paste(self, text=None):
        """Ctrl+V: put the clipboard's text into the clicked cell, as if typed there. It goes
        through the cell's own editing, so the same checks and prompts apply; a formula cell
        opens the Formula Builder with it. Only the first value of a block copied from Excel
        is used. Returns whether the cell took it."""
        text = paste_text(self) if text is None else text
        if text is None or self.current_cell is None or self.on_cell_double_click is None:
            return False
        row_index, column_index = self.current_cell
        if row_index >= len(self.rows) or not self.rows[row_index]["cells"][column_index].get("editable"):
            self.bell()
            return False
        text = text.split("\n")[0].split("\t")[0].strip("\r")
        editor = self.on_cell_double_click(row_index, column_index)
        if editor is None and self._cell_editor is not None:
            editor = self._cell_editor[0]
        if isinstance(editor, ttk.Combobox):
            if text not in editor.cget("values"):
                self.bell()
                self.finish_cell_edit(commit=False)
                return False
            editor.set(text)
            self.finish_cell_edit(commit=True)
            return True
        if isinstance(editor, ttk.Entry):
            editor.delete(0, tk.END)
            editor.insert(0, text)
            self.finish_cell_edit(commit=True)
            return True
        if isinstance(editor, tk.Toplevel) and hasattr(editor, "text"):  # the Formula Builder
            editor.text.delete("1.0", "end")
            editor.text.insert("1.0", text)
            editor.check()
            return True
        return False

    def _on_right_click(self, event):
        self.finish_cell_edit(commit=True)
        self.focus_set()
        band = self._section_at(event)
        if band is not None:
            self._hide_section_tip()
            self.select_section(band)
            if self.on_section_menu is not None:
                self.on_section_menu(band, event.x_root, event.y_root)
            return
        cell = self._cell_at(event)
        if cell is not None:
            self.current_cell = cell
        editable = (
            cell is not None and self.on_cell_double_click is not None
            and self.rows[cell[0]]["cells"][cell[1]].get("editable")
        )
        items = [
            ("Copy", self.copy if self.copied_text() is not None else None),
            ("Paste", self.paste if editable else None),
        ]
        if cell is not None and self.cell_menu is not None:
            items += list(self.cell_menu(*cell) or ())
        menu = context_menu(self, items)
        self._context_menu = menu  # for tests
        menu.tk_popup(event.x_root, event.y_root)

    def _fit_text(self, text: str, max_width: int, font=None) -> str:
        """``text`` on one line, cut short with an ellipsis if it is wider than ``max_width``."""
        font = font or self.body_font
        if text_width(font, text) <= max_width:
            return text
        return text[:_longest_fitting_prefix(text, max_width, font, "…")] + "…"


class PlaceholderEntry(ttk.Entry):
    """A ``ttk.Entry`` that shows gray instructions while it is empty.

    The placeholder clears when the user starts typing (not on focus, so a focused
    box still shows it) and comes back when the box is emptied. ``get()`` returns
    ``""`` while the placeholder is showing.
    """

    _style_name = "Placeholder.TEntry"

    def __init__(self, master, placeholder: str = "", **kwargs):
        super().__init__(master, **kwargs)
        self.placeholder = placeholder
        self._normal_style = kwargs.get("style", "TEntry")
        self._showing = False
        ttk.Style(self).configure(self._style_name, foreground="#9ca3af")
        self.bind("<KeyPress>", self._on_key, add="+")
        self.bind("<KeyRelease>", lambda _event: self._show_if_empty(), add="+")
        self.bind("<FocusIn>", lambda _event: self._park_cursor(), add="+")
        self.bind("<ButtonRelease-1>", lambda _event: self._park_cursor(), add="+")
        self.bind("<FocusOut>", lambda _event: self._show_if_empty(), add="+")
        # Pasting into an empty box replaces the hint, not adds to it; the hint isn't copied.
        self.bind("<<Paste>>", lambda _event: self._hide(), add="+")
        self.bind("<<Copy>>", lambda _event: "break" if self._showing else None, add="+")
        self.bind("<<Cut>>", lambda _event: "break" if self._showing else None, add="+")
        self._show_if_empty()

    def get(self):
        return "" if self._showing else super().get()

    def insert(self, index, string):
        self._hide()
        super().insert(index, string)

    def _show_if_empty(self):
        if self._showing or not self.placeholder or super().get():
            return
        super().insert(0, self.placeholder)
        self.configure(style=self._style_name)
        self._showing = True
        self._park_cursor()

    def _hide(self):
        if not self._showing:
            return
        super().delete(0, tk.END)
        self.configure(style=self._normal_style)
        self._showing = False

    def _park_cursor(self):
        if self._showing:
            self.selection_clear()
            self.icursor(0)

    def _on_key(self, event):
        if not self._showing:
            return None
        if event.keysym in {"BackSpace", "Delete", "Left", "Right", "Home", "End"}:
            return "break"
        if event.char and event.char.isprintable():
            self._hide()
        return None
