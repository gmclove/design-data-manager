"""Window helpers."""

import tkinter as tk

from ddm_windows import grab


def test_grab_retries_until_the_window_can_take_it():
    root = tk.Tk()
    root.withdraw()
    try:
        window = tk.Toplevel(root)
        calls = []
        real = window.grab_set

        def refuse_twice():
            calls.append(1)
            if len(calls) < 3:
                raise tk.TclError("grab failed: window not viewable")
            return real()

        window.grab_set = refuse_twice
        grab(window, delay_ms=1)  # doesn't raise, doesn't block
        assert len(calls) == 1
        for _ in range(50):
            root.update()
            if len(calls) >= 3:
                break
            root.after(5)
        assert len(calls) == 3
        window.destroy()
        grab(window)  # a closed window is left alone
    finally:
        root.destroy()
