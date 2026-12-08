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
        except tk.TclError:
            if left > 0:
                window.after(delay_ms, attempt, left - 1)

    attempt(tries)
