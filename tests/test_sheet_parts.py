"""Sheet parts: a schedule too wide for a sheet, built as parts kept in step with it."""

import tkinter as tk

import pytest

from revit_parameter_manager import SCHEDULE_FILTER_PARAM, Catalog, Schedule, normalized_sorting
from revit_schedule_macro_generator import (
    embedded_schedule_data, generate_schedule_macro_source, schedule_specs, sheet_part_letter, sheet_part_name,
)
from revit_sync import WIDTH, schedule_differences


@pytest.fixture
def catalog():
    catalog = Catalog()
    for name, width in (("Equipment Tag", 1), ("A", 2), ("B", 3), ("C", 2), ("D", 4), ("E", 1)):
        catalog.add_param(name, "Text", grid_column_width=width)
    catalog.add_schedule("Pumps", field_names=["Equipment Tag", "A", "B", "C", "D", "E"])
    return catalog


def shown(parts):
    return [part["columns"] for part in parts]


def test_parts_fit_the_sheet_beside_the_repeated_tag(catalog):
    schedule = catalog.get_schedule("Pumps")
    assert schedule.sheet_parts() == [] and schedule.sheet_parts_summary() == "Not Split"
    schedule.set_sheet_parts(7)
    assert schedule.sheet_repeat_names() == ["Equipment Tag"]  # the tag column, by default
    assert shown(schedule.sheet_parts()) == [
        ["Equipment Tag", "A", "B"], ["Equipment Tag", "C", "D"], ["Equipment Tag", "E"]]
    assert [part["width"] for part in schedule.sheet_parts()] == [6, 7, 2]
    assert schedule.sheet_parts_summary() == "3 Parts on a 7 in Sheet"


def test_a_schedule_that_fits_isnt_split_and_hidden_columns_take_no_room(catalog):
    schedule = catalog.get_schedule("Pumps")
    schedule.set_sheet_parts(13)
    assert schedule.sheet_parts() == []
    assert schedule.sheet_parts_summary() == "Fits One 13 in Sheet: Not Split"
    schedule.set_sheet_parts(7)
    schedule.set_field_hidden("D", True)
    assert shown(schedule.sheet_parts()) == [["Equipment Tag", "A", "B"], ["Equipment Tag", "C", "E"]]


def test_breaks_moved_by_hand_and_chosen_repeats_stay_until_recalculated(catalog):
    schedule = catalog.get_schedule("Pumps")
    schedule.set_sheet_parts(7, repeat=["Equipment Tag", "A"], breaks=["D"])
    assert shown(schedule.sheet_parts()) == [["Equipment Tag", "A", "B", "C"], ["Equipment Tag", "A", "D", "E"]]
    assert schedule.sheet_parts_summary().endswith("(Breaks Set by Hand)")
    schedule.set_sheet_parts(7, repeat=["Equipment Tag", "A"], breaks=None)
    # 3 in of repeated columns on every part leaves 4 in: C, D and E each start a part.
    assert schedule.sheet_part_breaks_in_use() == schedule.auto_sheet_part_breaks() == ["C", "D", "E"]


def test_renames_and_removals_follow_and_the_settings_round_trip(catalog):
    schedule = catalog.get_schedule("Pumps")
    schedule.set_sheet_parts(7, repeat=["Equipment Tag"], breaks=["D"])
    catalog.rename_param("D", "Diameter")
    assert schedule.sheet_part_breaks == ["Diameter"]
    catalog.remove_param("Diameter")
    assert schedule.sheet_part_breaks == []
    copy = Schedule.from_dict(dict(schedule.to_dict(), name="Copy", guid=None), catalog=catalog)
    assert (copy.sheet_width, copy.sheet_repeat_columns, copy.sheet_part_breaks) == (7, ["Equipment Tag"], [])
    schedule.set_sheet_parts(None)
    assert "sheet_parts" not in schedule.to_dict()


def test_the_schedules_file_and_macro_carry_the_parts(catalog):
    catalog.get_schedule("Pumps").set_sheet_parts(7)
    spec = schedule_specs(catalog)[0][0]
    assert spec["sheet_parts"] == [
        {"name": "Pumps (PART A)", "columns": ["Equipment Tag", "A", "B"]},
        {"name": "Pumps (PART B)", "columns": ["Equipment Tag", "C", "D"]},
        {"name": "Pumps (PART C)", "columns": ["Equipment Tag", "E"]},
    ]
    source = generate_schedule_macro_source(catalog)
    assert embedded_schedule_data(source)["schedules"][0]["sheet_parts"] == spec["sheet_parts"]


def test_parts_are_lettered_like_spreadsheet_columns():
    assert [sheet_part_letter(number) for number in (1, 2, 26, 27, 28, 52, 53)] == [
        "A", "B", "Z", "AA", "AB", "AZ", "BA"]
    assert sheet_part_name("Pumps", 3) == "Pumps (PART C)"


def test_a_part_name_another_schedule_has_is_skipped(catalog):
    catalog.get_schedule("Pumps").set_sheet_parts(7)
    catalog.add_schedule(sheet_part_name("Pumps", 2), field_names=["A"])
    specs, notes = schedule_specs(catalog)
    assert [spec["name"] for spec in specs] == ["Pumps"]
    assert any("clash" in note for note in notes)


def sent_part(spec, number, width_changes=None):
    """A sheet part as the add-in sends it: every column, the other parts' hidden."""
    part = spec["sheet_parts"][number - 1]
    columns = [
        {"parameter": column["parameter"], "heading": column["header"],
         "width_feet": (width_changes or {}).get(column["parameter"], column["width_feet"]),
         "hidden": column["hidden"] or column["parameter"] not in part["columns"]}
        for column in spec["columns"]
    ]
    columns.append({"parameter": SCHEDULE_FILTER_PARAM, "heading": "Filter", "width_feet": 1, "hidden": True})
    return {"guid": spec["guid"], "role": f"Part {number}", "name": part["name"], "itemize": spec["itemize"],
            "sorting": normalized_sorting(spec.get("sorting")), "comments": [], "columns": columns,
            "unavailable": []}


def test_review_takes_width_edits_from_a_part_but_not_its_hidden_columns(catalog):
    catalog.get_schedule("Pumps").set_sheet_parts(7)
    spec = schedule_specs(catalog)[0][0]
    finished = sent_part(spec, 1)
    finished.update(role="Finished", name="Pumps", columns=[dict(column, hidden=False) for column in finished["columns"][:-1]]
                    + finished["columns"][-1:])
    data = {"version": 1, "project": "P", "sent_at": "now", "sent_by": "me", "unlinked": [], "schedules": [
        finished, sent_part(spec, 1), sent_part(spec, 2, {"C": 2.5 / 12}), sent_part(spec, 3)]}
    differences = [difference for difference in schedule_differences(catalog, data) if difference.can_apply]
    assert [(difference.kind, difference.parameter) for difference in differences] == [(WIDTH, "C")]
    assert "Pumps (PART B)" in differences[0].note


def test_sheet_parts_window_moves_a_break_and_saves(catalog):
    from ddm_gui import DDMGUI  # noqa: F401  (the GUI module sets up the mixins)
    from tests.test_ddm_gui import make_test_gui

    root = tk.Tk()
    root.withdraw()
    try:
        gui = make_test_gui()
        gui.root = root
        gui.catalog = catalog
        schedule = catalog.get_schedule("Pumps")
        saved = []
        window = gui._open_sheet_parts_window(root, schedule, lambda: saved.append(True))
        assert window.state["width"] is None and "Not split" in window.summary.cget("text")
        window.width_var.set("7")
        window.refresh()
        assert window.tree.set("C", "part") == "B" and window.tree.set("Equipment Tag", "part") == "All"
        assert window.tree.set("C", "starts") == "Starts PART B" and window.tree.set("A", "starts") == ""
        assert window.table.is_marked("Equipment Tag") and not window.table.is_marked("A")
        window.toggle_break("C")  # join C onto part 1
        assert window.state["breaks"] == ["E"]
        window.toggle_repeat("A")
        assert window.state["repeat"] == ["Equipment Tag", "A"]
        assert schedule.sheet_width is None  # nothing saved before OK
        assert window.ok()
        assert saved and schedule.sheet_width == 7 and schedule.sheet_part_breaks == ["E"]
        assert shown(schedule.sheet_parts()) == [["Equipment Tag", "A", "B", "C", "D"], ["Equipment Tag", "A", "E"]]
    finally:
        root.destroy()


def test_a_break_on_a_column_now_hidden_starts_at_the_next_shown_column(catalog):
    """2026-12-14: hiding the column a part started at used to drop the split, and the parts weren't built."""
    schedule = catalog.get_schedule("Pumps")
    schedule.set_sheet_parts(7, breaks=["C"])
    schedule.set_field_hidden("C", True)
    assert schedule.sheet_part_breaks_in_use() == ["D"]
    assert shown(schedule.sheet_parts()) == [["Equipment Tag", "A", "B"], ["Equipment Tag", "D", "E"]]
    schedule.set_field_hidden("E", True)
    schedule.set_sheet_parts(7, breaks=["E"])  # nothing shown after it: no break
    assert schedule.sheet_parts() == []


def test_the_default_split_never_breaks_up_a_section(catalog):
    """User, 2026-12-28: sheet parts work well, but the default split should keep sections whole."""
    schedule = catalog.get_schedule("Pumps")
    # Tag 1 | A 2, B 3, C 2, D 4, E 1. Without sections a 7 in sheet splits B|C (A B / C D / E).
    section = catalog.add_section("Pump Data", ["B", "C"])
    schedule.apply_section(section)
    schedule.set_sheet_parts(7)
    parts = shown(schedule.sheet_parts())
    assert all(not ({"B", "C"} & set(part) and not {"B", "C"} <= set(part)) for part in parts), parts
    assert parts == [["Equipment Tag", "A"], ["Equipment Tag", "B", "C"], ["Equipment Tag", "D", "E"]]


def test_a_section_wider_than_a_part_breaks_at_its_inner_sections(catalog):
    schedule = catalog.get_schedule("Pumps")
    inner = catalog.add_section("Inner", ["C", "D"])
    outer = catalog.add_section("Outer", ["A", "B", {"section": inner.guid}])  # 11 in: wider than any part
    schedule.apply_section(outer)
    schedule.set_sheet_parts(7)
    parts = shown(schedule.sheet_parts())
    # C and D (the inner section, 6 in) stay together.
    assert any({"C", "D"} <= set(part) for part in parts), parts
    assert parts == [["Equipment Tag", "A", "B"], ["Equipment Tag", "C", "D"], ["Equipment Tag", "E"]]


def test_breaks_set_by_hand_still_go_where_they_were_put(catalog):
    schedule = catalog.get_schedule("Pumps")
    section = catalog.add_section("Pump Data", ["B", "C"])
    schedule.apply_section(section)
    schedule.set_sheet_parts(7, breaks=["C"])
    assert shown(schedule.sheet_parts()) == [["Equipment Tag", "A", "B"], ["Equipment Tag", "C", "D", "E"]]
