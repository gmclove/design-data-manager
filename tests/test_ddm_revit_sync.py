"""The Review Revit Changes window (ddm_revit_sync.py)."""

import json
import tkinter as tk
from tkinter import ttk

import ddm_gui as gui_module
from config import app_paths
from ddm_gui import DDMGUI
from revit_schedule_macro_generator import schedule_specs
from revit_sync import Difference
from test_ddm_gui import descendants, find_button, make_test_gui


def test_note_conflict_options_are_exclusive_and_accept_one_shared_list(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        gui = DDMGUI(root)
        gui.checkpoint_path = tmp_path / "database.ddm.json"
        schedule = gui.catalog.schedules[0]
        spec = next(spec for spec in schedule_specs(gui.catalog)[0] if spec["guid"] == schedule.guid)
        columns = [
            {
                "parameter": item["parameter"],
                "heading": item["header"],
                "width_feet": item["width_feet"],
                "hidden": item["hidden"],
            }
            for item in spec["columns"]
        ]
        sent = [
            {
                "guid": schedule.guid,
                "role": role,
                "name": name,
                "itemize": spec["itemize"],
                "columns": columns,
                "unavailable": [],
                "comments": comments,
            }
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
        notes = [(difference, selected) for difference, selected in window.checks if difference.kind == "comments"]
        assert [difference.parameter for difference, _selected in notes] == ["Model", "Working"]
        find_button(window, "Select All").invoke()
        assert not any(selected.get() for _difference, selected in notes)
        notes[0][1].set(True)
        notes[1][1].set(True)
        assert [selected.get() for _difference, selected in notes] == [False, True]

        accept = next(
            widget for widget in descendants(window)
            if isinstance(widget, ttk.Button) and widget.cget("text").startswith("Accept Selected")
        )
        accept.invoke()
        assert [comment["text"] for comment in schedule.active_comments()] == ["Working note"]
    finally:
        root.destroy()


def test_review_revit_changes_shows_values_side_by_side_and_accepts_only_the_checked_ones(tmp_path, monkeypatch):
    infos = []
    monkeypatch.setattr(gui_module.messagebox, "showinfo", lambda *args, **kwargs: infos.append(args))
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
        columns = [
            {"parameter": item["parameter"], "heading": item["header"], "width_feet": item["width_feet"], "hidden": item["hidden"],
             # Built as the database says, so number columns have the format it sends (digit grouping on).
             **({"format_options": item["format_options"]} if "format_options" in item else {})}
            for item in spec["columns"]
        ]
        sent = {
            "guid": schedule.guid, "role": "Finished", "name": spec["name"], "itemize": spec["itemize"],
            "columns": columns, "unavailable": [],
        }
        path = app_paths.get_revit_sync_path(gui.checkpoint_path)
        data = {"version": 1, "project": "Test", "sent_at": "now", "schedules": [sent],
                "other_schedules": [{"name": "Other", "columns": []}]}
        path.write_text(json.dumps(data), encoding="utf-8")
        # Sent exactly as the database has it: nothing to accept. The project's other schedules are on the
        # New Schedules tab, not listed again here (2026-12-21).
        sync = gui.open_sync_from_revit("changes")
        assert any("match the database" in widget.cget("text") for widget in sync.tabs["changes"].winfo_children()
                   if isinstance(widget, ttk.Label))
        sync.destroy()

        columns[0]["heading"] = "From Revit"
        sent["itemize"] = not spec["itemize"]
        path.write_text(json.dumps(data), encoding="utf-8")
        window = gui.open_sync_from_revit("changes").tabs["changes"]
        root.update()
        checks = {difference.kind: var for difference, var in window.checks}
        assert set(checks) == {"heading", "itemize"}
        # The values show side by side in the virtualized table.
        tree = window.diff_tree
        headings = {tree.heading(column)["text"] for column in tree["columns"]}
        shown = {value for item in tree.get_children() for value in tree.item(item, "values")}
        assert {"Database Value", "Revit Value"} <= headings
        assert {"From Revit", spec["columns"][0]["header"]} <= shown

        # Nothing is selected to start with, so there's nothing to accept.
        accept = next(
            widget for widget in descendants(window)
            if isinstance(widget, ttk.Button) and widget.cget("text").startswith("Accept Selected")
        )
        assert accept.cget("text") == "Accept Selected (0)"
        assert str(accept.cget("state")) == "disabled"
        find_button(window, "Select All").invoke()
        assert accept.cget("text") == "Accept Selected (2)"
        assert all(var.get() for var in checks.values())
        find_button(window, "Deselect All").invoke()
        assert accept.cget("text") == "Accept Selected (0)"
        assert not any(var.get() for var in checks.values())

        checks["heading"].set(True)
        assert accept.cget("text") == "Accept Selected (1)"
        accept.invoke()

        assert schedule.header_text_overrides[columns[0]["parameter"]] == "From Revit"
        assert schedule.itemize == spec["itemize"]
        assert gui.has_unsaved_changes()
    finally:
        root.destroy()


def test_large_review_populates_in_batches_without_per_cell_widgets():
    root = tk.Tk()
    root.withdraw()
    try:
        gui = make_test_gui()
        gui.root = root
        differences = [
            Difference(
                schedule_name=f"Schedule {index}",
                kind="itemize",
                database_value="Yes",
                revit_value="No",
            )
            for index in range(600)
        ]
        window = gui._build_revit_changes_window(
            {"project": "Large project", "sent_at": "now"}, differences,
        )
        assert window.owner is root and window.resizable() == (True, True)
        assert window.loading
        assert 0 < len(window.diff_tree.get_children()) < len(differences)
        assert len(window.winfo_children()) < 10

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
        assert len(window.checks) == len(differences)
        assert len(window.diff_tree.get_children()) == len(differences)
        window.diff_tree.header_sort.click("schedule")
        window.diff_tree.header_sort.click("schedule")
        assert window.diff_tree.set(window.diff_tree.get_children()[0], "schedule") == "Schedule 599"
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
        assert set(window.tabs) == {"changes", "new", "widths"}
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
