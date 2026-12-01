import tkinter as tk
from types import SimpleNamespace

import pytest

from ddm_dropdown import SearchableCombobox, matching

CHOICES = ["Air Handling Unit", "Boiler", "Pump", "Pump Skid", "Unit Heater"]


@pytest.fixture
def root():
    window = tk.Tk()
    window.geometry("400x400")
    yield window
    window.destroy()


def typed(combo, text):
    combo.delete(0, tk.END)
    combo.insert(0, text)
    combo._on_key(SimpleNamespace(keysym=text[-1:] or "BackSpace"))


def make(root, **kwargs):
    combo = SearchableCombobox(root, values=CHOICES, **kwargs)
    combo.pack()
    root.update()
    return combo


def test_matching_puts_starts_first_and_ignores_case():
    assert matching(CHOICES, "unit") == ["Unit Heater", "Air Handling Unit"]
    assert matching(CHOICES, "PUMP") == ["Pump", "Pump Skid"]
    assert matching(CHOICES, "") == CHOICES
    assert matching(CHOICES, "zz") == []


def test_typing_lists_only_the_matches(root):
    combo = make(root, state="readonly")
    assert str(combo.cget("state")) == "normal"  # typeable, though readonly

    typed(combo, "pu")
    assert combo.list_shown()
    assert list(combo._list.get(0, tk.END)) == ["Pump", "Pump Skid"]
    assert list(combo.cget("values")) == ["Pump", "Pump Skid"]  # the arrow's list narrows too

    typed(combo, "zz")
    assert not combo.list_shown()


def test_enter_and_arrows_pick_from_the_list_and_fire_selected(root):
    combo = make(root, state="readonly")
    picked = []
    combo.bind("<<ComboboxSelected>>", lambda _event: picked.append(combo.get()))  # a screen's own binding
    typed(combo, "pu")
    combo._move(1)
    combo._on_return(None)
    root.update()
    assert combo.get() == "Pump Skid" and picked == ["Pump Skid"]
    assert not combo.list_shown()
    assert list(combo.cget("values")) == CHOICES  # the full list again


def test_escape_closes_the_list_first(root):
    combo = make(root)
    typed(combo, "b")
    assert combo._on_escape(None) == "break" and not combo.list_shown()
    assert combo._on_escape(None) is None  # the next Escape reaches the box's own binding


def test_a_readonly_list_only_keeps_its_choices(root):
    combo = make(root, state="readonly")
    combo.set("Boiler")
    typed(combo, "ski")  # one match: taken
    combo.settle()
    assert combo.get() == "Pump Skid"
    typed(combo, "u")  # several: back to the last choice
    combo.settle()
    assert combo.get() == "Pump Skid"
    typed(combo, "nothing")
    combo.settle()
    assert combo.get() == "Pump Skid"


def test_a_free_text_list_keeps_what_was_typed(root):
    combo = make(root)  # not readonly: any value
    typed(combo, "New Thing")
    combo.settle()
    assert combo.get() == "New Thing"


def test_a_click_elsewhere_settles_before_a_button_acts(root):
    var = tk.StringVar(value="Boiler")
    combo = SearchableCombobox(root, textvariable=var, values=CHOICES, state="readonly")
    combo.pack()
    seen = []
    button = tk.Button(root, text="OK", command=lambda: seen.append(var.get()))
    button.pack()
    root.update()
    typed(combo, "boi")  # half-typed
    SearchableCombobox._settle_others(SimpleNamespace(widget=button))
    button.invoke()
    assert seen == ["Boiler"]


def test_readonly_state_flags_are_ignored(root):
    combo = make(root, state="readonly")
    combo.state(["!disabled", "readonly"])
    assert "readonly" not in combo.state()
