"""The view template every table in the app starts from, and the behaviour that goes with it.

Change ``DEFAULT_TABLE_VIEW`` to change the look of all tables at once. A table of rows
(``ttk.Treeview``) gets the whole template: click a header to sort, columns sized to their
longest entry, and dragging a column's edge changes that column only. The schedule window's grid
(``OverrideTable``) takes the heading font only: a click on its headers selects the column, its
order is the Revit schedule's, and its widths are the Revit schedule's.
"""

import re
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass
from tkinter import ttk

SORT_ASCENDING_MARK = " ▲"
SORT_DESCENDING_MARK = " ▼"


@dataclass(frozen=True)
class TableView:
    heading_font: tuple = ("Segoe UI", 11, "bold")
    # Column widths, in pixels. A column fits its longest entry, within these limits.
    max_column_width: int = 320
    min_column_width: int = 60
    # Room around the text in a cell.
    cell_padding: int = 20
    # Room a heading's lines must leave in their column: with less, Tk draws only the first line.
    heading_margin: int = 24
    # Only the longest entries (by characters) are measured, to keep large tables quick.
    entries_measured: int = 10


DEFAULT_TABLE_VIEW = TableView()


def apply_table_style(widget, view=DEFAULT_TABLE_VIEW):
    """Set the look shared by every ``ttk.Treeview`` in the app."""
    ttk.Style(widget).configure("Treeview.Heading", font=view.heading_font)


def fitted_width(entries, heading, body_font, heading_font, view=DEFAULT_TABLE_VIEW):
    """The width that shows the longest of ``entries``, within the template's limits.

    Headings wrap, so a heading only needs room for its longest word and a sort mark.
    """
    texts = sorted({str(entry) for entry in entries if entry is not None}, key=len)[-view.entries_measured:]
    widest = max((body_font.measure(text) for text in texts), default=0)
    words = str(heading).split() or [""]
    # Each word measured with the sort mark after it, as one piece of text: measuring them apart and adding can
    # come out a pixel short (2026-12-28: "Country ▲" on Windows needed 74 px, the sum gave 73), and then Tk
    # draws only the heading's first line. The wider of the two marks, so either direction fits.
    heading_width = max(heading_font.measure(word + mark)
                        for word in words for mark in (SORT_ASCENDING_MARK, SORT_DESCENDING_MARK))
    wanted = max(widest + view.cell_padding, heading_width + view.heading_margin)
    return max(view.min_column_width, min(view.max_column_width, wanted))


def tree_body_font(tree):
    name = ttk.Style(tree).lookup("Treeview", "font") or "TkDefaultFont"
    return tkfont.Font(root=tree, font=name)


def sort_key(value):
    """Numbers by value, before text; text ignoring case, with ``Pump 2`` before ``Pump 10``."""
    text = str(value).strip()
    try:
        return (0, float(text), [])
    except ValueError:
        pass
    parts = re.split(r"(\d+)", text.casefold())
    return (1, 0.0, [int(part) if index % 2 else part for index, part in enumerate(parts)])


def sorted_rows(rows, value_of, descending=False):
    """``rows`` in order of ``value_of(row)``. Blank values go last in either direction."""
    filled = []
    blank = []
    for row in rows:
        (blank if str(value_of(row)).strip() == "" else filled).append(row)
    filled.sort(key=lambda row: sort_key(value_of(row)), reverse=descending)
    return filled + blank


def next_sort(current, column):
    """What a click on ``column``'s header does: ascending, then descending, then back to unsorted.
    A sort is ``(column, descending)``; ``None`` is the table's own order."""
    if current is None or current[0] != column:
        return (column, False)
    return (column, True) if not current[1] else None


def sort_mark(current, column):
    if current is None or current[0] != column:
        return ""
    return SORT_DESCENDING_MARK if current[1] else SORT_ASCENDING_MARK


class HeaderSort:
    """Click a header to sort a table's rows where they are: ascending, descending, then back to the
    table's own order, with the sort mark on the heading. For tables a window fills itself (the main
    tabs sort in ``DDMGUI._render_tree``). A window that refills its table calls ``refreshed()``
    afterwards, so the sort stays. Rows ``pinned(item_id)`` says are pinned stay last, in their own order.
    """

    def __init__(self, tree, pinned=None):
        self.tree = tree
        self.sort = None
        self.pinned = pinned or (lambda _item: False)
        self.labels = {column: tree.heading(column, "text") for column in tree["columns"]}
        self.own_order = list(tree.get_children())
        for column in tree["columns"]:
            tree.heading(column, command=lambda column=column: self.click(column))
        tree.header_sort = self  # for tests

    def click(self, column):
        if self.sort is None:
            self.own_order = list(self.tree.get_children())
        self.sort = next_sort(self.sort, column)
        self._arrange()

    def refreshed(self, own_order=None):
        """The table was refilled: its rows as inserted (or ``own_order``) are its own order now."""
        self.own_order = list(self.tree.get_children() if own_order is None else own_order)
        self._arrange()

    def _arrange(self):
        tree = self.tree
        present = list(tree.get_children())
        known = set(self.own_order)
        order = [item for item in self.own_order if tree.exists(item)] + [item for item in present if item not in known]
        rows = [item for item in order if not self.pinned(item)]
        pinned = [item for item in order if self.pinned(item)]
        if self.sort is not None:
            column, descending = self.sort
            rows = sorted_rows(rows, lambda item: tree.set(item, column), descending=descending)
        for index, item in enumerate(rows + pinned):
            tree.move(item, "", index)
        for column, label in self.labels.items():
            tree.heading(column, text=label + sort_mark(self.sort, column))


CHECKED, UNCHECKED = "☑", "☐"
# Check boxes in tables are drawn as images this many pixels square: the ☑/☐ characters come out at the
# table's text size and were hard to read (user, 2026-12-07).
CHECK_BOX_SIZE = 18


def check_mark(checked):
    return CHECKED if checked else UNCHECKED


def check_box_image(master, checked, size=CHECK_BOX_SIZE):
    """A check box drawn as a ``tk.PhotoImage``: a white square with a dark border, filled green with a
    white tick when ``checked``. Keep a reference to it, or Tk drops the picture."""
    image = tk.PhotoImage(master=master, width=size, height=size)
    border, fill, tick = "#374151", ("#2f6f5e" if checked else "#ffffff"), "#ffffff"
    image.put(border, to=(1, 1, size - 1, size - 1))
    image.put(fill, to=(2, 2, size - 2, size - 2))
    if checked:
        # The tick: a short stroke down to the bottom left third, then a long one up to the right, 2 px thick.
        low_x, low_y = round(size * 0.40), round(size * 0.72)
        points = []
        start_x, start_y = round(size * 0.22), round(size * 0.50)
        for step in range(low_x - start_x + 1):
            points.append((start_x + step, start_y + round(step * (low_y - start_y) / max(1, low_x - start_x))))
        end_x, end_y = round(size * 0.78), round(size * 0.26)
        for step in range(end_x - low_x + 1):
            points.append((low_x + step, low_y - round(step * (low_y - end_y) / max(1, end_x - low_x))))
        for x, y in points:
            image.put(tick, to=(x, y - 1, x + 1, y + 1))
    return image


class CheckTable:
    """A table whose first column is a check box, for windows that pick rows to act on (Column Widths
    From Revit, Import Schedules From Revit, Review Revit Changes). It builds the table with its
    scrollbars and header sorting (``HeaderSort``); a click on a row's check box calls
    ``on_toggle([item_id])``, and Space calls it with the selected rows. The window keeps what is checked
    and shows it with ``set_mark``. ``columns`` is ``[(id, heading, width)]`` (or with an anchor after the
    width), the check column first: it's the table's tree column, so its box can be an image.
    Add rows with ``insert``.
    """

    def __init__(self, parent, columns, on_toggle, selectmode="extended", horizontal=False, pinned=None,
                 stretch=None):
        self.frame = ttk.Frame(parent)
        check, *data = columns
        ids = tuple(column[0] for column in data)
        self.check_column = check[0]
        self.tree = ttk.Treeview(self.frame, columns=ids, show="tree headings", selectmode=selectmode)
        self.tree.heading("#0", text=check[1])
        self.tree.column("#0", width=check[2], minwidth=48, stretch=False, anchor="center")
        for column, heading, width, *anchor in data:
            self.tree.heading(column, text=heading)
            self.tree.column(column, width=width, minwidth=60, anchor=anchor[0] if anchor else "w",
                             stretch=stretch is None or column == stretch)
        # Rows tall enough for the box, in these tables only.
        style = ttk.Style(self.tree)
        style.configure("Check.Treeview", rowheight=max(CHECK_BOX_SIZE + 6, int(style.lookup("Treeview", "rowheight") or 0)))
        self.tree.configure(style="Check.Treeview")
        self.images = {checked: check_box_image(self.tree, checked) for checked in (True, False)}
        vertical = ttk.Scrollbar(self.frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vertical.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        if horizontal:
            across = ttk.Scrollbar(self.frame, orient="horizontal", command=self.tree.xview)
            self.tree.configure(xscrollcommand=across.set)
            across.grid(row=1, column=0, sticky="ew")
        self.frame.rowconfigure(0, weight=1)
        self.frame.columnconfigure(0, weight=1)
        self.sorter = HeaderSort(self.tree, pinned=pinned)
        self.on_toggle = on_toggle
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<space>", self._on_space)

    def insert(self, item, checked, values, **options):
        """Add a row; ``checked`` ``None`` gives it no box (a row that can't be checked)."""
        image = () if checked is None else self.images[bool(checked)]
        self.tree.insert("", "end", iid=item, values=values, image=image, **options)

    def is_marked(self, item):
        """Whether the row shows a ticked box (for tests)."""
        image = self.tree.item(item, "image")
        return bool(image) and str(image[0]) == str(self.images[True])

    def set_mark(self, item, checked):
        self.tree.item(item, image=self.images[bool(checked)])

    def _on_click(self, event):
        if self.tree.identify_region(event.x, event.y) not in ("tree", "cell") or self.tree.identify_column(event.x) != "#0":
            return None
        item = self.tree.identify_row(event.y)
        if not item:
            return None
        self.on_toggle([item])
        return "break"

    def _on_space(self, _event):
        items = list(self.tree.selection()) or ([self.tree.focus()] if self.tree.focus() else [])
        if items:
            self.on_toggle(items)
        return "break"


def select_bar(parent, select_all, deselect_all):
    """Select All and Deselect All buttons with a count label after them; returns ``(frame, count)``."""
    frame = ttk.Frame(parent)
    ttk.Button(frame, text="Select All", command=select_all).pack(side="left")
    ttk.Button(frame, text="Deselect All", command=deselect_all).pack(side="left", padx=(6, 0))
    count = ttk.Label(frame, text="")
    count.pack(side="left", padx=(12, 0))
    return frame, count


class ColumnResizer:
    """Dragging an edge changes the requested column without taking width from its neighbors.

    Tk's own drag takes the width from the neighbouring columns, so this replaces it. The last
    column fills spare window width; the table scrolls sideways when its columns are wider.
    Tk can adjust that stretch column as the viewport changes.
    """

    def __init__(self, tree, view=DEFAULT_TABLE_VIEW):
        self.tree = tree
        self.view = view
        self._column = None
        self._start_x = 0
        self._start_width = 0
        for column in tree["columns"]:
            tree.column(column, stretch=False, minwidth=view.min_column_width)
        if tree["columns"]:
            tree.column(tree["columns"][-1], stretch=True)
        tree.bind("<Button-1>", self._on_press, add="+")
        tree.bind("<B1-Motion>", self._on_drag, add="+")
        tree.bind("<ButtonRelease-1>", self._on_release, add="+")

    def column_at_edge(self, x):
        """The column whose right edge is nearest window position ``x``."""
        tree = self.tree
        shown = tree["displaycolumns"]
        columns = tree["columns"] if not shown or shown[0] == "#all" else shown
        widths = [int(tree.column(column, "width")) for column in columns]
        scrolled = tree.xview()[0] * sum(widths)
        edge = 0
        nearest = None
        nearest_distance = None
        for column, width in zip(columns, widths):
            edge += width
            distance = abs(edge - scrolled - x)
            if nearest_distance is None or distance < nearest_distance:
                nearest, nearest_distance = column, distance
        return nearest

    def begin(self, column, x):
        self._column = column
        self._start_x = x
        self._start_width = int(self.tree.column(column, "width"))

    def drag(self, x):
        width = max(self.view.min_column_width, self._start_width + x - self._start_x)
        self.tree.column(self._column, width=width)

    def _on_press(self, event):
        if self.tree.identify_region(event.x, event.y) != "separator":
            return None
        self.begin(self.column_at_edge(event.x), event.x)
        return "break"

    def _on_drag(self, event):
        if self._column is None:
            return None
        self.drag(event.x)
        return "break"

    def _on_release(self, _event):
        if self._column is None:
            return None
        self._column = None
        return "break"
