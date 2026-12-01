"""Drop-down lists you can type in to narrow them down.

``SearchableCombobox`` is a ``ttk.Combobox`` that, as you type, lists only the choices containing
what you typed (those starting with it first), in a list under the box. Up/Down move through it,
Enter or a click picks, Escape closes it. Created with ``state="readonly"``, it still only takes one
of its choices: on leaving it (or on a click anywhere else, before a button acts), text that isn't
a choice becomes the only match, or goes back to the last choice.
"""

import tkinter as tk
import weakref
from tkinter import ttk

# Keys that move around or edit, rather than type.
_NAVIGATION_KEYS = {
    "Up", "Down", "Return", "KP_Enter", "Escape", "Tab", "ISO_Left_Tab", "Left", "Right", "Home", "End",
    "Prior", "Next", "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Caps_Lock",
}
_LIST_ROWS = 10


def matching(values, text):
    """The values containing ``text`` (ignoring case), those starting with it first; all for no text."""
    words = text.strip().casefold()
    if not words:
        return list(values)
    starts = [value for value in values if str(value).casefold().startswith(words)]
    contains = [value for value in values if words in str(value).casefold() and value not in starts]
    return starts + contains


class SearchableCombobox(ttk.Combobox):
    _instances = weakref.WeakSet()
    _clicks_bound = set()

    def __init__(self, master=None, strict=None, **kwargs):
        state = kwargs.pop("state", "normal")
        # A readonly list only takes its own choices; one you could type in before takes anything.
        self.strict = (state == "readonly") if strict is None else strict
        self._all = list(kwargs.get("values", ()))
        super().__init__(master, state="disabled" if state == "disabled" else "normal", **kwargs)
        self._valid = ""
        self._dirty = False
        self._list = None
        self._shown = []
        SearchableCombobox._instances.add(self)
        # Its own binding tag, first: these run before (and can't be replaced by) the box's own
        # bindings, such as a cell editor's Enter that commits.
        tag = f"SearchableCombobox{id(self)}"
        self.bindtags((tag,) + tuple(self.bindtags()))
        for sequence, handler in (
            ("<KeyRelease>", self._on_key),
            ("<Down>", lambda _event: self._move(1)),
            ("<Up>", lambda _event: self._move(-1)),
            ("<Return>", self._on_return),
            ("<KP_Enter>", self._on_return),
            ("<Escape>", self._on_escape),
            ("<FocusIn>", self._on_focus_in),
            ("<FocusOut>", lambda _event: self.settle()),
            ("<<ComboboxSelected>>", self._on_selected),
            ("<Destroy>", lambda _event: self._hide_list()),
        ):
            self.bind_class(tag, sequence, handler)
        root = self.winfo_toplevel()._root()
        if str(root) not in SearchableCombobox._clicks_bound:
            # A click anywhere (e.g. OK) first settles half-typed lists, before the button acts.
            SearchableCombobox._clicks_bound.add(str(root))
            root.bind_all("<ButtonPress>", SearchableCombobox._settle_others, add="+")

    # --- values -----------------------------------------------------------------

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, dict) and "values" in cnf:
            self._all = list(cnf["values"])
        if "values" in kwargs:
            self._all = list(kwargs["values"])
        return super().configure(cnf, **kwargs)

    config = configure

    def __setitem__(self, key, value):
        if key == "values":
            self._all = list(value)
        super().__setitem__(key, value)

    def set(self, value):
        super().set(value)
        self._valid = str(value)
        self._dirty = False

    def state(self, statespec=None):
        # Searching needs typing: a "readonly" state (e.g. from a dialog re-enabling it) is ignored.
        if statespec is not None:
            statespec = [spec for spec in statespec if spec.lstrip("!") != "readonly"]
        return super().state(statespec)

    def _choices(self):
        return [str(value) for value in self._all]

    # --- typing -----------------------------------------------------------------

    def _on_focus_in(self, _event):
        if not self._dirty:
            self._valid = self.get()
        self.selection_range(0, tk.END)  # typing replaces the value

    def _on_key(self, event):
        if event.keysym in _NAVIGATION_KEYS:
            return None
        self._dirty = True
        shown = matching(self._choices(), self.get())
        ttk.Combobox.configure(self, values=shown)  # the arrow's list narrows too
        self._show_list(shown)
        return None

    def _show_list(self, shown):
        self._shown = shown
        if not shown or not self.winfo_ismapped():
            self._hide_list()
            return
        top = self.winfo_toplevel()
        if self._list is None or not self._list.winfo_exists():
            # In the same window, so picking never takes the focus from the box.
            self._list = tk.Listbox(top, takefocus=0, exportselection=False, activestyle="none",
                                    highlightthickness=1, relief="solid", borderwidth=1)
            self._list.bind("<ButtonPress-1>", self._on_list_click)
            self._list.bind("<MouseWheel>", lambda event: self._list.yview_scroll(-event.delta // 120, "units"))
        listbox = self._list
        listbox.delete(0, tk.END)
        for value in shown:
            listbox.insert(tk.END, value if value != "" else "(Blank)")
        listbox.configure(height=min(len(shown), _LIST_ROWS))
        listbox.selection_clear(0, tk.END)
        listbox.selection_set(0)
        listbox.activate(0)
        top.update_idletasks()
        x = self.winfo_rootx() - top.winfo_rootx()
        below = self.winfo_rooty() - top.winfo_rooty() + self.winfo_height()
        height = listbox.winfo_reqheight()
        y = below if below + height <= top.winfo_height() or below < height else below - self.winfo_height() - height
        listbox.place(in_=top, x=x, y=y, width=max(self.winfo_width(), 120))
        listbox.lift()

    def _hide_list(self):
        if self._list is not None:
            try:
                self._list.destroy()
            except tk.TclError:
                pass
            self._list = None

    def list_shown(self):
        return self._list is not None and self._list.winfo_exists()

    def _move(self, step):
        if not self.list_shown():
            return None  # the normal drop-down
        size = self._list.size()
        current = (self._list.curselection() or (0,))[0]
        index = max(0, min(size - 1, current + step))
        self._list.selection_clear(0, tk.END)
        self._list.selection_set(index)
        self._list.activate(index)
        self._list.see(index)
        return "break"

    def _pick(self, value):
        self._hide_list()
        self.set(value)
        ttk.Combobox.configure(self, values=self._all)
        self.icursor(tk.END)
        self.event_generate("<<ComboboxSelected>>")

    def _on_list_click(self, event):
        index = self._list.nearest(event.y)
        if 0 <= index < len(self._shown):
            self._pick(self._shown[index])
        return "break"

    def _on_return(self, _event):
        if self.list_shown():
            index = (self._list.curselection() or (0,))[0]
            self._pick(self._shown[index])
        else:
            self.settle()
        return None  # the box's own Enter (e.g. commit) runs next, with the picked value

    def _on_escape(self, _event):
        if self.list_shown():
            self._hide_list()
            return "break"  # the first Escape only closes the list
        return None

    def _on_selected(self, _event):
        self._hide_list()
        self._valid = self.get()
        self._dirty = False
        ttk.Combobox.configure(self, values=self._all)

    # --- settling ---------------------------------------------------------------

    def settle(self):
        """Leaving the box: a readonly list keeps only a choice (the only match, else the last one)."""
        self._hide_list()
        if not self._dirty:
            return
        self._dirty = False
        ttk.Combobox.configure(self, values=self._all)
        text = self.get()
        if not self.strict or text in self._choices():
            self._valid = text
            return
        found = matching(self._choices(), text)
        super().set(found[0] if len(found) == 1 else self._valid)
        self._valid = self.get()

    @classmethod
    def _settle_others(cls, event):
        for combo in list(cls._instances):
            try:
                if not combo.winfo_exists() or not combo._dirty:
                    continue
                if event.widget is combo or event.widget is combo._list:
                    continue
                combo.settle()
            except tk.TclError:
                continue
