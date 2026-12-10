"""Working sheets: each schedule's sheet number, name and collection in the schedules file, and the add-in's
Working Sheets command."""

from pathlib import Path

import pytest

from revit_parameter_manager import Catalog
from revit_schedule_macro_generator import (
    SHARED_SOURCE_DIR,
    embedded_schedule_data,
    generate_schedule_macro_source,
    schedule_specs,
)


@pytest.fixture
def catalog():
    catalog = Catalog()
    catalog.add_param("Tag", "Text")
    catalog.add_param("Flow", "Text")
    catalog.add_family("Fan", ["Tag", "Flow"])
    for name, category in (("Fans", "Airside Terminal"), ("Pumps", None), ("Boxes", "Airside Terminal"),
                           ("AHUs", "Airside Centralized"), ("Valves", None)):
        catalog.add_schedule(name, ["Fan"], field_names=["Tag", "Flow"], category=category)
    return catalog


def sheets(catalog):
    return {spec["name"]: spec["working_sheet"] for spec in schedule_specs(catalog)[0]}


def test_sheets_are_numbered_in_schedule_order_within_each_category(catalog):
    assert sheets(catalog) == {
        "Fans": {"number": "W-AT-001", "name": "Working - Fans", "collection": "Airside Terminal"},
        "Pumps": {"number": "W-UC-001", "name": "Working - Pumps", "collection": "Uncategorized"},
        "Boxes": {"number": "W-AT-002", "name": "Working - Boxes", "collection": "Airside Terminal"},
        "AHUs": {"number": "W-AC-001", "name": "Working - AHUs", "collection": "Airside Centralized"},
        "Valves": {"number": "W-UC-002", "name": "Working - Valves", "collection": "Uncategorized"},
    }


def test_numbers_follow_a_new_code_a_rename_and_a_recategorized_schedule(catalog):
    catalog.set_schedule_category_code("Airside Terminal", "TU")
    catalog.rename_schedule_category("Airside Terminal", "Terminal Units")
    catalog.get_schedule("Fans").category = None
    result = sheets(catalog)
    assert result["Boxes"] == {"number": "W-TU-001", "name": "Working - Boxes", "collection": "Terminal Units"}
    assert [result[name]["number"] for name in ("Fans", "Pumps", "Valves")] == ["W-UC-001", "W-UC-002", "W-UC-003"]


def test_every_number_is_different_and_uc_is_kept_for_uncategorized(catalog):
    assert len({sheet["number"] for sheet in sheets(catalog).values()}) == 5
    with pytest.raises(ValueError, match="kept for uncategorized"):
        catalog.add_schedule_category("Unit Coolers", "uc")
    assert catalog.add_schedule_category("Unit Coolers")["code"] == "UC2"


def test_a_skipped_schedule_takes_no_number(catalog):
    catalog.get_schedule("Fans").set_field_names([])
    result = sheets(catalog)
    assert "Fans" not in result and result["Boxes"]["number"] == "W-AT-001"


def test_the_macro_carries_the_sheets_and_can_make_them(catalog):
    source = generate_schedule_macro_source(catalog)
    macro = {spec["name"]: spec for spec in embedded_schedule_data(source)["schedules"]}
    assert macro["AHUs"]["working_sheet"]["number"] == "W-AC-001"
    assert "public void CreateWorkingSheets()" in source


def test_the_addin_reads_the_sheet_keeps_it_out_of_the_last_sync_and_has_a_button():
    data = (SHARED_SOURCE_DIR / "ScheduleData.cs").read_text(encoding="utf-8")
    spec_json = data[data.index("public static string SpecJson"):data.index("public static object SortingJson")]
    assert "WorkingSheet" not in spec_json and "working_sheet" not in spec_json
    assert 'TryGetProperty("working_sheet"' in data
    routine = (SHARED_SOURCE_DIR / "ScheduleRoutine.cs").read_text(encoding="utf-8")
    assert "public void CreateWorkingSheets(" in routine and "workingSheets: true" in routine
    addin = Path(SHARED_SOURCE_DIR).parent / "src"
    assert "typeof(BuildWorkingSheetsCommand)" in (addin / "App.cs").read_text(encoding="utf-8")
    assert "class BuildWorkingSheetsCommand" in (addin / "Commands.cs").read_text(encoding="utf-8")
