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


def make_panel(root, tmp_path, data=SENT):
    from ddm_linker import LinkerPanel

    table = tmp_path / "db.linker.json"
    if data is not None:
        table.write_text(json.dumps(data), encoding="utf-8")
    messages = []
    panel = LinkerPanel(root, table_path=lambda: table, actions_path=lambda: tmp_path / "db.linker-actions.json",
                        message=messages.append)
    panel.messages = messages
    return panel


def test_the_tab_lists_ids_with_their_elements_and_explains_the_selected_row(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        panel = make_panel(root, tmp_path)
        tree = panel.tree
        assert len(tree.get_children()) == len(panel.rows) == 6
        assert "Plant, sent 2026-12-07 10:00:00" in panel.source_label.cget("text")
        first = tree.get_children()[0]
        assert tree.item(first, "text") == "AHU-0001"
        # Each ID opens to its elements: the primary first, then the linked ones.
        children = tree.get_children(first)
        assert [tree.set(child, "primary") or tree.set(child, "linked") for child in children] == [
            "AHU 2D", "AHU 3D", "Box", "Box"]
        assert "out of sync: TAG" in tree.set(children[1], "problems")
        panel.search_var.set("pump")
        assert [tree.item(item, "text") for item in tree.get_children()] == ["PUMP-0001", "PUMP-0002"]
        panel.search_var.set("")
        panel.problems_only.set(True)
        assert len(tree.get_children()) == 6  # every row has a problem in this project
        tree.selection_set(tree.get_children()[0])
        root.update()
        assert "TAG: primary 'AHU-1', linked 'AHU-01' (1)" in panel.details.cget("text")
    finally:
        root.destroy()


def test_nothing_sent_says_where_the_revit_button_is(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        panel = make_panel(root, tmp_path, data=None)
        text = panel.source_label.cget("text")
        assert "Nothing has been sent" in text and "Linker panel" in text and "latest version" in text
        assert str(panel.send_button.cget("state")) == "disabled"
    finally:
        root.destroy()


def test_buttons_queue_changes_and_send_writes_them_for_revit(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        panel = make_panel(root, tmp_path)
        tree = panel.tree
        rows = {tree.item(item, "text"): item for item in tree.get_children()}
        assert str(panel.buttons["assign"].cget("state")) == "normal"  # an AHU 2D primary has no ID
        panel.queue_assign()

        tree.selection_set(rows["PUMP-0001"])
        root.update()
        panel.queue_renumber()
        tree.selection_set(rows["AHU-0001"])
        root.update()
        panel.queue_sync()

        # Move the out-of-sync AHU 3D element to another ID, and unlink a Box.
        tree.selection_set("element:2")
        root.update()
        dialog = panel.ask_set_id()
        assert "PUMP-0002" in dialog.choice.cget("values")
        dialog.choice.set("AHU-0009")
        dialog.ok()
        tree.selection_set("element:3")
        root.update()
        assert str(panel.buttons["unlink"].cget("state")) == "normal"
        panel.queue_unlink()
        panel.queue_select()
        assert "6 change(s) waiting" in panel.pending_label.cget("text")

        sent = panel.send()
        assert [action["type"] for action in sent["actions"]] == ["assign", "renumber", "sync", "set_id", "set_id", "select"]
        assert sent["actions"][1] == {"type": "renumber", "linker_id": "PUMP-0001"}
        assert sent["actions"][2] == {"type": "sync", "linker_ids": ["AHU-0001"]}
        assert sent["actions"][3] == {"type": "set_id", "elements": [2], "linker_id": "AHU-0009"}
        assert sent["actions"][4] == {"type": "set_id", "elements": [3], "linker_id": ""}
        written = json.loads((tmp_path / "db.linker-actions.json").read_text(encoding="utf-8"))
        assert written["project"] == "Plant" and written["actions"] == sent["actions"]
        assert panel.pending == [] and "No changes waiting" in panel.pending_label.cget("text")
        assert "Sent 6 Linker change(s) to Revit" in panel.messages[-1]
    finally:
        root.destroy()


def test_a_primary_cant_be_unlinked(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        panel = make_panel(root, tmp_path)
        panel.tree.selection_set("element:1")  # AHU 2D, the primary
        root.update()
        assert str(panel.buttons["unlink"].cget("state")) == "disabled"
        assert str(panel.buttons["set_id"].cget("state")) == "normal"
    finally:
        root.destroy()


def test_revit_sending_a_linker_table_refreshes_the_tab_and_shows_it_once(tmp_path):
    from test_ddm_gui import make_test_gui

    gui = make_test_gui()
    gui.checkpoint_path = tmp_path / "database.ddm.json"
    loads, shown = [], []
    gui.linker_tab = type("Tab", (), {"load": lambda self: loads.append(True)})()
    gui.notebook = type("Notebook", (), {"select": lambda self, tab: shown.append(tab)})()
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
    assert gui.check_linker_table_request() is False  # sent back after changes: refreshed, not brought forward
    assert len(shown) == 1 and len(loads) == 4
