"""The Review Revit Changes window (ddm_revit_sync.py)."""

import json
import tkinter as tk
from tkinter import ttk

import ddm_gui as gui_module
from config import app_paths
from ddm_gui import DDMGUI
from revit_schedule_macro_generator import schedule_specs
from revit_sync import Difference
from sync_choices import LEAVE, USE_REVIT
from test_ddm_gui import descendants, find_button, make_test_gui


def _sent_columns(spec):
    return [
        {"parameter": item["parameter"], "heading": item["header"], "width_feet": item["width_feet"], "hidden": item["hidden"],
         # Built as the database says, so number columns have the format it sends (digit grouping on).
         **({"format_options": item["format_options"]} if "format_options" in item else {})}
        for item in spec["columns"]
    ]


def _table_rows(tree):
    """``{schedule: [(change, values)]}`` as the table shows them."""
    return {tree.item(parent, "text"): [(tree.item(child, "text"), tree.item(child, "values"))
                                         for child in tree.get_children(parent)]
            for parent in tree.get_children()}


def test_note_conflict_options_are_exclusive_and_accept_one_shared_list(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        gui = DDMGUI(root)
        gui.checkpoint_path = tmp_path / "database.ddm.json"
        schedule = gui.catalog.schedules[0]
        spec = next(spec for spec in schedule_specs(gui.catalog)[0] if spec["guid"] == schedule.guid)
        columns = _sent_columns(spec)
        sent = [
            {"guid": schedule.guid, "role": role, "name": name, "itemize": spec["itemize"], "columns": columns,
             "unavailable": [], "comments": comments}
            for role, name, comments in (
                ("Model", f"3D - {schedule.name}", ["Model note"]),
                ("Working", f"{schedule.name} - Working", ["Working note"]),
                ("Finished", schedule.name, []),
            )
        ]
        path = app_paths.get_revit_sync_path(gui.checkpoint_path)
        path.write_text(json.dumps({
            "version": 1, "project": "Test", "sent_at": "now", "sent_by": "revit-user",
            "schedules": sent, "unlinked": [],
        }), encoding="utf-8")

        window = gui.open_sync_from_revit("changes").tabs["changes"]
        notes = [row for row in window.rows if row[0].kind == "comments"]
        assert [row[0].parameter for row in notes] == ["Model", "Working"]
        # Never synced: nothing is chosen to start with.
        assert [row[1] for row in notes] == [LEAVE, LEAVE]
        assert str(window.apply_button.cget("state")) == "disabled"
        window.set_choice([notes[0][0]], USE_REVIT)
        window.set_choice([notes[1][0]], USE_REVIT)
        # Revit's notes lists are exclusive: the last one chosen wins.
        assert [row[1] for row in notes] == [LEAVE, USE_REVIT]
        window.apply_button.invoke()
        assert [comment["text"] for comment in schedule.active_comments()] == ["Working note"]
    finally:
        root.destroy()


def test_sync_table_shows_both_sides_by_schedule_and_takes_only_revit_choices(tmp_path, monkeypatch):
    root = tk.Tk()
    root.withdraw()
    try:
        gui = DDMGUI(root)
        gui.checkpoint_path = tmp_path / "database.ddm.json"
        gui._mark_saved()
        # Nothing sent yet: the Changes tab says how to send.
        sync = gui.open_sync_from_revit("changes")
        assert any("Nothing has been sent" in widget.cget("text") for widget in sync.tabs["changes"].winfo_children()
                   if isinstance(widget, ttk.Label))
        sync.destroy()

        schedule = gui.catalog.schedules[0]
        spec = next(spec for spec in schedule_specs(gui.catalog)[0] if spec["guid"] == schedule.guid)
        columns = _sent_columns(spec)
        sent = {
            "guid": schedule.guid, "role": "Finished", "name": spec["name"], "itemize": spec["itemize"],
            "columns": columns, "unavailable": [],
        }
        path = app_paths.get_revit_sync_path(gui.checkpoint_path)
        data = {"version": 1, "project": "Test", "sent_at": "now", "schedules": [sent],
                "other_schedules": [{"name": "Other", "columns": []}]}
        path.write_text(json.dumps(data), encoding="utf-8")
        # Sent exactly as the database has it: nothing to choose.
        sync = gui.open_sync_from_revit("changes")
        assert any("match the database" in widget.cget("text") for widget in sync.tabs["changes"].winfo_children()
                   if isinstance(widget, ttk.Label))
        sync.destroy()

        # Since the last sync, Revit changed a header and the database changed Itemize.
        data["synced"] = {schedule.guid: spec}
        columns[0]["heading"] = "From Revit"
        path.write_text(json.dumps(data), encoding="utf-8")
        schedule.itemize = not spec["itemize"]
        window = gui.open_sync_from_revit("changes").tabs["changes"]
        root.update()
        tree = window.diff_tree
        headings = {tree.heading(column)["text"] for column in tree["columns"]}
        assert {"Changed In", "DDM Value", "Revit Value", "Keep"} <= headings
        shown = _table_rows(tree)[schedule.name]
        by_change = {change: values for change, values in shown}
        heading = by_change[f"Header: {columns[0]['parameter']}"]
        assert (heading[0], heading[2], heading[3]) == ("Revit", "From Revit", "Revit's")
        assert (by_change["Itemize Every Instance"][0], by_change["Itemize Every Instance"][3]) == ("DDM", "DDM's")
        assert window.apply_button.cget("text") == "Apply and Update Revit"
        assert window.summary_label.cget("text") == "Into DDM: 1 change. To Revit: 1 schedule."

        # Show To Revit: only what goes to Revit.
        window.show_var.set("To Revit")
        window.search_var.set("")  # refills
        assert [change for change, _values in _table_rows(tree)[schedule.name]] == ["Itemize Every Instance"]
        window.show_var.set("All")
        window.search_var.set(" ")
        window.search_var.set("")

        # Leave the database's Itemize: only Revit's header is taken, and nothing is sent or saved.
        itemize = next(row[0] for row in window.rows if row[0].kind == "itemize")
        window.set_choice([itemize], LEAVE)
        assert window.apply_button.cget("text") == "Apply"
        saved = []
        monkeypatch.setattr(gui, "save_checkpoint", lambda: saved.append(True) or True)
        window.apply_button.invoke()
        assert schedule.header_text_overrides[columns[0]["parameter"]] == "From Revit"
        assert schedule.itemize == (not spec["itemize"])
        assert gui.has_unsaved_changes() and not saved
        assert not app_paths.get_revit_apply_path(gui.checkpoint_path).exists()
    finally:
        root.destroy()


def test_sending_to_revit_saves_and_asks_revit_for_the_schedules_chosen(tmp_path, monkeypatch):
    root = tk.Tk()
    root.withdraw()
    try:
        gui = make_test_gui()
        gui.root = root
        gui.checkpoint_path = tmp_path / "database.ddm.json"
        saved = []
        monkeypatch.setattr(gui, "save_checkpoint", lambda: saved.append(True) or True)
        monkeypatch.setattr(gui, "_show_messages", lambda lines: saved.append(list(lines)))
        differences = [
            Difference("AHU", "itemize", database_value="Yes", revit_value="No", schedule_guid="g-ahu", origin="database"),
            Difference("AHU", "heading", "DDM_A", "A", "B", schedule_guid="g-ahu", origin=""),
            Difference("PUMP", "itemize", database_value="Yes", revit_value="No", schedule_guid="g-pump", origin="both"),
        ]
        window = gui._build_revit_changes_window({"project": "Tower", "sent_at": "now"}, differences, show="To Revit")
        tree = window.diff_tree
        # Showing what goes to Revit. A row left alone in an updated schedule gets DDM's too.
        assert window.show_var.get() == "To Revit"
        assert {name: [values[3] for _change, values in rows] for name, rows in _table_rows(tree).items()} == {
            "AHU": ["DDM's", "DDM's (schedule updated)"]}
        assert window.summary_label.cget("text") == "Into DDM: 0 changes. To Revit: 1 schedule. 1 to choose (left as they are)."
        window.apply_button.invoke()
        assert saved[0] is True
        request = json.loads(app_paths.get_revit_apply_path(gui.checkpoint_path).read_text(encoding="utf-8"))
        assert request["project"] == "Tower" and request["schedules"] == [{"guid": "g-ahu", "name": "AHU"}]
        assert "Revit asks before it updates them" in saved[1][-1]
    finally:
        root.destroy()


def test_large_table_populates_in_batches():
    root = tk.Tk()
    root.withdraw()
    try:
        gui = make_test_gui()
        gui.root = root
        differences = [
            Difference(schedule_name=f"Schedule {index}", kind="itemize", database_value="Yes", revit_value="No",
                       schedule_guid=f"g{index}")
            for index in range(600)
        ]
        window = gui._build_revit_changes_window({"project": "Large project", "sent_at": "now"}, differences)
        assert window.owner is root and window.resizable() == (True, True)
        assert window.loading
        assert 0 < len(window.diff_tree.get_children()) < len(differences)

        responsive = []
        root.after(0, lambda: responsive.append(True))

        def finish_when_loaded():
            if window.loading:
                root.after(5, finish_when_loaded)
            else:
                root.quit()

        root.after(0, finish_when_loaded)
        root.mainloop()
        assert responsive
        assert not window.loading
        assert len(window.rows) == len(differences)
        assert len(window.diff_tree.get_children()) == len(differences)
        window.destroy()
    finally:
        root.destroy()


def test_revit_asking_for_a_review_opens_it_once_per_snapshot(tmp_path, monkeypatch):
    from test_ddm_gui import make_test_gui

    gui = make_test_gui()
    gui.checkpoint_path = tmp_path / "database.ddm.json"
    opened = []
    monkeypatch.setattr(gui, "open_sync_from_revit", lambda tab="changes": opened.append(tab == "changes"))
    root_calls = []

    class Root:
        def deiconify(self):
            root_calls.append("deiconify")

        def lift(self):
            root_calls.append("lift")

        def focus_force(self):
            root_calls.append("focus_force")

        def attributes(self, *_args):
            pytest.fail("Revit handoff should not force the DDM root to stay topmost")

    gui.root = Root()
    path = app_paths.get_revit_sync_path(gui.checkpoint_path)

    def send(sent_at, review=True):
        data = {"version": 1, "project": "P", "sent_at": sent_at, "review": review, "schedules": [], "unlinked": []}
        path.write_text(json.dumps(data), encoding="utf-8")
        gui._revit_snapshot_seen = None  # as if the file changed

    assert gui.check_revit_review_request() is False  # nothing sent yet
    send("2026-11-10 09:00:00")
    assert gui.check_revit_review_request() is True
    send("2026-11-10 09:00:00")
    assert gui.check_revit_review_request() is False  # already reviewed, even after a restart
    send("2026-11-10 09:05:00", review=False)
    assert gui.check_revit_review_request() is False  # a plain send doesn't open the review
    send("2026-11-10 09:10:00")
    assert gui.check_revit_review_request() is True
    assert len(opened) == 2
    assert root_calls == ["deiconify", "lift", "focus_force"] * 2


def test_sync_from_revit_opens_one_window_with_three_tabs(tmp_path):
    """User, 2026-12-21: Changes, New Schedules and Column Widths in one window, from the same snapshots."""
    import tkinter as tk
    from test_ddm_gui import make_test_gui
    gui = make_test_gui()
    gui.checkpoint_path = tmp_path / "database.ddm.json"
    root = tk.Tk()
    root.withdraw()
    gui.root = root
    try:
        window = gui.open_sync_from_revit("widths")
        assert set(window.tabs) == {"changes", "new", "widths", "families"}
        assert [window.top_notebook.tab(tab, "text") for tab in window.top_notebook.tabs()] == ["Schedules", "Families"]
        assert window.notebook.select() == str(window.tabs["widths"])
        texts = [w.cget("text") for w in window.tabs["changes"].winfo_children() if isinstance(w, ttk.Label)]
        assert any("Nothing has been sent from Revit yet" in text for text in texts)
        window.destroy()

        folder = tmp_path / "revit-sync"
        folder.mkdir()
        param = gui.catalog.params[0]
        (folder / "Project.json").write_text(json.dumps({
            "version": 1, "project": "Project", "sent_at": "2026-12-21 09:00", "schedules": [],
            "other_schedules": [{"name": "Theirs", "category": "", "columns": [
                {"parameter": param.name, "heading": "", "width_feet": 0.5 / 12, "hidden": False}]}],
        }), encoding="utf-8")
        window = gui.open_sync_from_revit("new")
        tab = window.tabs["new"]
        assert tab.tree.get_children()  # the import table filled the tab
        assert window.tabs["widths"].rows  # and the widths review too
    finally:
        root.destroy()


def test_the_families_tab_reads_one_family_and_applies_both_ways(tmp_path, monkeypatch):
    """User, 2026-12-23: one family at a time; Revit's rows into DDM, DDM's rows ask Revit to update it."""
    from family_sync import ddm_family, USE_DDM, USE_REVIT
    gui = make_test_gui()
    gui.checkpoint_path = tmp_path / "database.ddm.json"
    root = tk.Tk()
    root.withdraw()
    gui.root = root
    saved = []
    monkeypatch.setattr(gui, "save_checkpoint", lambda: saved.append(True) or True)
    monkeypatch.setattr(gui, "_show_messages", lambda messages: None)
    try:
        fam = next(fam for fam in gui.catalog.families if len(fam.custom_params) >= 2)
        window = gui.open_sync_from_revit("families")
        assert window.top_notebook.select() == str(window.tabs["families"])
        tab = window.tabs["families"]
        assert tab.family_tree.item(fam.name, "values")[0] == "Not read"

        tab.select_family(fam.name)
        tab.read_from_revit()
        request = json.loads(app_paths.get_family_read_request_path(gui.checkpoint_path).read_text())
        assert request["families"] == [fam.name]

        # The add-in answers: Revit's family has one parameter Type instead of Instance, and one missing.
        entry = ddm_family(gui.catalog, fam.name)
        first, second = entry["parameters"][0], entry["parameters"][1]
        revit = [{"name": item["name"], "guid": item["guid"], "shared": True, "instance": item["instance"],
                  "group": item["group"], "formula": item["formula"], "value": item["value"]}
                 for item in entry["parameters"] if item is not second]
        revit[0]["instance"] = not first["instance"]
        app_paths.get_revit_families_path(gui.checkpoint_path).write_text(json.dumps({
            "version": 1, "project": "Project",
            "families": {fam.name: {"found": True, "read_at": "2026-12-23 10:00", "parameters": revit}}}))
        tab.reload()
        differences = tab.state_["differences"]
        assert {(d.kind, d.parameter) for d in differences} == {("instance", first["name"]), ("missing_in_revit", second["name"])}
        assert str(tab.apply_button.cget("text")) == "Apply" and tab.apply_button.instate(["disabled"])

        index = {d.kind: i for i, d in enumerate(differences)}
        tab.set_choice(USE_REVIT, [index["instance"]])
        tab.set_choice(USE_DDM, [index["missing_in_revit"]])
        assert str(tab.apply_button.cget("text")) == "Save and Update Revit"
        tab.apply()
        assert fam.overrides[first["name"]]["instance_param"] == (not first["instance"])
        assert saved
        request = json.loads(app_paths.get_revit_apply_path(gui.checkpoint_path).read_text())
        assert request["project"] == "Project" and request["families"] == [{"name": fam.name, "remove": []}]
    finally:
        root.destroy()


def test_after_update_revit_the_window_waits_then_checks_revits_answer(tmp_path, monkeypatch):
    """User, 2026-12-28: after Apply and Update Revit, the sync window shows the sent schedules as waiting, and once
    Revit sends them back it checks they now match (marked synced)."""
    root = tk.Tk()
    root.withdraw()
    try:
        gui = DDMGUI(root)
        gui.checkpoint_path = tmp_path / "database.ddm.json"
        monkeypatch.setattr(gui, "save_checkpoint", lambda: True)
        monkeypatch.setattr(gui, "_show_messages", lambda lines: None)
        schedule = gui.catalog.schedules[0]
        spec = next(spec for spec in schedule_specs(gui.catalog)[0] if spec["guid"] == schedule.guid)

        def send(sent_at, itemize):
            sent = [{"guid": schedule.guid, "role": "Finished", "name": schedule.name, "itemize": itemize,
                     "columns": _sent_columns(spec), "unavailable": []}]
            app_paths.get_revit_sync_path(gui.checkpoint_path).write_text(json.dumps({
                "version": 1, "project": "Tower", "sent_at": sent_at, "sent_by": "revit-user",
                "schedules": sent, "unlinked": []}), encoding="utf-8")

        send("2026-12-28 09:00:00", not spec["itemize"])  # Revit's schedule differs: Itemize
        sync = gui.open_sync_from_revit("changes")
        table = sync.tabs["changes"]
        [row] = [row for row in table.rows if row[0].schedule_guid == schedule.guid]
        table.set_choice([row[0]], "ddm")
        table.apply_button.invoke()
        root.update()

        # The window reopened: the schedule waits for Revit and can't be chosen again.
        waiting = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_exists()
                       and getattr(w, "awaiting", None))
        assert schedule.guid in waiting.awaiting["schedules"]
        table = waiting.tabs["changes"]
        [row] = [row for row in table.rows if row[0].schedule_guid == schedule.guid]
        values = table.diff_tree.item(f"change:{table.rows.index(row)}", "values")
        assert values[3] == "Sent: waiting for Revit"
        table.set_choice([row[0]], "revit")
        assert row[1] == "leave", "locked while waiting"

        # Revit updates it and sends its schedules back: the window checks and marks it synced.
        send("2099-01-01 00:00:00", spec["itemize"])
        waiting.watch()
        root.update()
        checked = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_exists()
                       and getattr(w, "checked", None))
        texts = [w.cget("text") for w in descendants(checked.tabs["changes"]) if isinstance(w, ttk.Label)]
        assert any(text.startswith("Synced: Revit updated all 1 schedule(s)") for text in texts), texts
        assert checked.awaiting is None
    finally:
        root.destroy()


def test_sync_status_text_says_which_sent_schedules_still_differ():
    from ddm_revit_sync import sync_status_text
    sent = {"sent_at": "t", "schedules": {"g1": "AHU", "g2": "PUMP"}}
    assert sync_status_text([], awaiting=sent).startswith("Sent 2 schedule(s) to Revit at t: waiting")
    still = [Difference("PUMP", "itemize", database_value="Yes", revit_value="No", schedule_guid="g2")]
    text = sync_status_text(still, checked=sent)
    assert "1 of 2 sent now match DDM" in text and "Still different: PUMP" in text
    assert sync_status_text([], checked=sent).startswith("Synced:")


def test_the_sync_button_counts_schedules_to_sync_and_the_after_save_question_is_a_setting(tmp_path):
    """User, 2026-12-28: Revit no longer asks after every save; the Sync with Revit button says what's waiting,
    and "Ask in Revit After Each Save" (off by default) brings the old question back."""
    root = tk.Tk()
    root.withdraw()
    try:
        gui = DDMGUI(root)
        gui.checkpoint_path = tmp_path / "database.ddm.json"
        assert gui._update_sync_button() is None and gui.sync_button.cget("text") == "Sync with Revit..."
        schedule = gui.catalog.schedules[0]
        spec = next(spec for spec in schedule_specs(gui.catalog)[0] if spec["guid"] == schedule.guid)
        sent = [{"guid": schedule.guid, "role": "Finished", "name": schedule.name, "itemize": not spec["itemize"],
                 "columns": _sent_columns(spec), "unavailable": []}]
        app_paths.get_revit_sync_path(gui.checkpoint_path).write_text(json.dumps({
            "version": 1, "project": "Tower", "sent_at": "2026-12-28 09:00:00", "sent_by": "revit-user",
            "schedules": sent, "unlinked": []}), encoding="utf-8")
        assert gui._update_sync_button() == 1
        assert gui.sync_button.cget("text") == "Sync with Revit (1 to Sync)..."

        window = gui.open_sync_from_revit("changes")
        assert window.ask_after_save.get() is False  # off unless asked for
        window.ask_after_save.set(True)
        settings = json.loads(gui_module.USER_SETTINGS_PATH.read_text(encoding="utf-8"))
        assert settings["revit_ask_after_save"] is True
        window.destroy()
        window = gui.open_sync_from_revit("changes")
        assert window.ask_after_save.get() is True
    finally:
        root.destroy()
