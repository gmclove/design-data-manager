"""Window setup shared by the app's windows."""

import tkinter as tk

from ddm_windows import owned


def test_windows_have_minimize_and_maximize_and_small_ones_can_stay_fixed():
    root = tk.Tk()
    root.withdraw()
    try:
        window = tk.Toplevel(root)
        owned(window, root)
        # Not transient: Tk drops the minimize and maximize buttons from transient windows.
        assert str(window.tk.call("wm", "transient", window._w)) == ""
        assert window.owner is root and window.resizable() == (True, True)
        prompt = tk.Toplevel(root)
        owned(prompt, root, fixed_size=True)
        assert prompt.resizable() == (False, False)
    finally:
        root.destroy()


def test_a_window_comes_to_the_front_when_it_first_shows():
    root = tk.Tk()
    try:
        window = tk.Toplevel(root)
        owned(window, root)
        root.update()
        # On top for a moment, then an ordinary window again.
        assert window.attributes("-topmost") == 1
        root.after(400, root.quit)
        root.mainloop()
        assert window.attributes("-topmost") == 0
    finally:
        root.destroy()
