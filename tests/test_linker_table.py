"""The Linker Table: Linker IDs with their primary, linked families and problems."""

import json
import tkinter as tk

import pytest

from config import app_paths
from linker_table import NO_ID, LinkerTableError, linker_rows, linker_summary, read_linker_table


def element(id_, family, role, linker_id, **values):
    return {"id": id_, "family": family, "role": role, "linker_id": linker_id, "values": values}


SENT = {
    "version": 1, "project": "Plant", "sent_at": "2026-12-07 10:00:00", "show": True, "parameter": "IPS_LINKER_ID",
    "elements": [
        element(1, "AHU 2D", "primary", "AHU-0001", TAG="AHU-1"),
        element(2, "AHU 3D", "linked", "ahu-0001", TAG="AHU-01"),  # case doesn't matter; tag out of sync
        element(3, "Box", "linked", "AHU-0001", TAG="AHU-1"),
        element(4, "Box", "linked", "AHU-0001", TAG="AHU-1"),
        element(5, "Pump 2D", "primary", "PUMP-0001", TAG="P-1"),
        element(6, "Pump 2D", "primary", "PUMP-0001", TAG="P-2"),  # duplicate primaries
        element(7, "Pump 2D", "primary", "PUMP-0002", TAG="P-3"),  # nothing linked
        element(8, "Box", "linked", "FAN-0001"),  # no primary
        element(9, "AHU 2D", "primary", ""),
        element(10, "Box", "linked", " "),
    ],
    "unknown": [element(11, "Old Family", "unknown", "PUMP-0002")],
}


def test_rows_group_elements_by_linker_id_with_counts_and_problems():
    rows = {row["linker_id"]: row for row in linker_rows(SENT) if row["linker_id"] != NO_ID}
    assert list(rows) == ["AHU-0001", "FAN-0001", "PUMP-0001", "PUMP-0002"]

    ahu = rows["AHU-0001"]
    assert (ahu["primary"], ahu["linked"]) == ("AHU 2D", "AHU 3D (1), Box (2)")
    assert ahu["mismatches"] == [{"parameter": "TAG", "primary": "AHU-1", "linked": {"AHU-01": 1}}]
    assert ahu["problems"] == ["Tag values out of sync: TAG"]

    assert rows["PUMP-0001"]["primary"] == "Pump 2D (×2)"
    assert rows["PUMP-0001"]["problems"] == ["2 primaries share this ID", "No linked elements"]
    assert rows["PUMP-0001"]["mismatches"] == []  # which primary it follows is unclear
    assert rows["PUMP-0002"]["problems"] == ["On a family not in the database: Old Family (1)"]
    assert rows["PUMP-0002"]["linked"] == "Old Family (1)"
    assert rows["FAN-0001"]["problems"] == ["No primary"]


def test_elements_without_an_id_get_a_row_per_family():
    no_id = [row for row in linker_rows(SENT) if row["linker_id"] == NO_ID]
    assert [(row["primary"], row["linked"]) for row in no_id] == [("AHU 2D", ""), ("", "Box (1)")]
    assert no_id[0]["problems"] == ["Primaries without an ID (Assign IDs gives them one): 1"]
    assert linker_summary(linker_rows(SENT)) == "4 Linker ID(s); 6 row(s) with problems."


def test_a_clean_id_has_no_problems():
    rows = linker_rows({"elements": [element(1, "AHU 2D", "primary", "AHU-0001", TAG="A"),
                                     element(2, "AHU 3D", "linked", "AHU-0001", TAG="A")]})
    assert rows[0]["problems"] == [] and rows[0]["linked"] == "AHU 3D (1)"


def test_reading_refuses_a_missing_or_wrong_version_file(tmp_path):
    with pytest.raises(LinkerTableError, match="Nothing has been sent"):
        read_linker_table(tmp_path / "none.linker.json")
    path = tmp_path / "db.linker.json"
    path.write_text(json.dumps(dict(SENT, version=9)), encoding="utf-8")
    with pytest.raises(LinkerTableError, match="version 9"):
        read_linker_table(path)
    path.write_text(json.dumps(SENT), encoding="utf-8")
    assert read_linker_table(path)["project"] == "Plant"
    assert app_paths.get_linker_table_path(tmp_path / "db.ddm.json").name == "db.linker.json"


def test_the_window_filters_and_explains_the_selected_row(tmp_path):
    from test_ddm_gui import make_test_gui

    root = tk.Tk()
    root.withdraw()
    try:
        gui = make_test_gui()
        gui.root = root
        path = tmp_path / "db.linker.json"
        path.write_text(json.dumps(SENT), encoding="utf-8")
        window = gui.open_linker_table(path)
        tree = window.tree
        assert len(tree.get_children()) == len(window.rows) == 6
        window.search_var.set("pump")
        assert [tree.set(item, "linker_id") for item in tree.get_children()] == ["PUMP-0001", "PUMP-0002"]
        window.search_var.set("")
        window.problems_only.set(True)
        assert len(tree.get_children()) == 6  # every row has a problem in this project
        first = tree.get_children()[0]
        tree.selection_set(first)
        root.update()
        assert "TAG: primary 'AHU-1', linked 'AHU-01' (1)" in window.details.cget("text")
        window.destroy()
    finally:
        root.destroy()


def test_revit_sending_a_linker_table_opens_it_once(tmp_path, monkeypatch):
    from test_ddm_gui import make_test_gui

    gui = make_test_gui()
    gui.checkpoint_path = tmp_path / "database.ddm.json"
    opened = []
    monkeypatch.setattr(gui, "_linker_table_window", lambda data: opened.append(data["sent_at"]))
    gui.root = None
    path = app_paths.get_linker_table_path(gui.checkpoint_path)

    def send(sent_at, show=True):
        path.write_text(json.dumps(dict(SENT, sent_at=sent_at, show=show)), encoding="utf-8")
        gui._linker_table_seen = None  # as if the file changed

    assert gui.check_linker_table_request() is False  # nothing sent yet
    send("09:00")
    assert gui.check_linker_table_request() is True
    send("09:00")
    assert gui.check_linker_table_request() is False  # already shown, even after a restart
    send("09:05", show=False)
    assert gui.check_linker_table_request() is False
    assert opened == ["09:00"]
