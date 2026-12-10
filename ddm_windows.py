"""Helpers shared by the app's windows."""

import tkinter as tk


def grab(window, tries=100, delay_ms=20):
    """Make ``window`` modal (``grab_set``). On Linux Tk refuses a grab until the window is on
    screen ("grab failed: window not viewable"), and a new window isn't yet; so retry a moment
    later instead of failing. Windows grants it at once. Never blocks."""
    def attempt(left):
        try:
            if not window.winfo_exists():
                return
            window.grab_set()
            window.lift()
        except tk.TclError:
            if left > 0:
                window.after(delay_ms, attempt, left - 1)

    attempt(tries)

def owned(window, parent, fixed_size=False):
    """Set up ``window``, opened from ``parent``, as an ordinary window with the title bar's minimize
    and maximize buttons (user, 2026-12-10). Tk drops those buttons from transient windows, so it
    isn't one; it's grouped with the app and brought to the front instead. ``window.owner`` keeps
    the window it came from. ``fixed_size`` keeps a small window at its size (it then has no
    maximize button, only minimize and close)."""
    window.owner = parent
    window.resizable(not fixed_size, not fixed_size)
    try:
        window.group(parent.winfo_toplevel())
    except tk.TclError:
        pass
    window.lift()

