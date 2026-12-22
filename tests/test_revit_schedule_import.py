"""Import Schedules From Revit: database schedules made from a project's own Revit schedules."""

import pytest

from revit_parameter_manager import Catalog
from revit_schedule_import import free_schedule_name, import_schedule, schedule_candidates


@pytest.fixture
def catalog():
    catalog = Catalog()
    catalog.add_param("Tag", "Text")
    catalog.add_param("Airflow", "Number", grid_column_width=1.0)
    catalog.add_family("Fan A", ["Tag", "Airflow"])
    return catalog


def fan_schedule(catalog, **changes):
    schedule = {
        "name": "Fan Schedule",
        "category": "Mechanical Equipment",
        "itemize": False,
        "sorting": {"sort_group_fields": [{"parameter": "Mark"}, {"parameter": "Air Flow", "descending": True}],
                    "show_grand_total": True},
        "families": ["fan a", "Pump"],
        "schedule_name_values": ["FANS"],
        "filters": ["Level Equal L1"],
        "columns": [
            {"parameter": "Mark", "heading": "MARK", "width_feet": 1 / 12},
            {"parameter": "Tag", "heading": "Tag", "width_feet": 1 / 12},
            # Renamed in this project; its shared parameter GUID still finds it.
            {"parameter": "Air Flow", "guid": catalog.get_param("Airflow").guid.upper(), "heading": "CFM",
             "width_feet": 0.75 / 12, "hidden": True, "format_options": {"accuracy": 1.0}},
        ],
    }
    schedule.update(changes)
    return [(None, {"version": 2, "project": "Project A", "schedules": [schedule]})]


def test_candidates_match_columns_by_guid_then_name_and_list_what_is_left_out(catalog):
    [candidate] = schedule_candidates(catalog, fan_schedule(catalog))
    assert candidate["key"] == "Project A: Fan Schedule"
    assert [(column["revit_name"], column["parameter"], column["matched_by"]) for column in candidate["columns"]] == [
        ("Tag", "Tag", "Name"), ("Air Flow", "Airflow", "GUID")]
    assert candidate["unmatched"] == ["Mark"]
    assert candidate["families"] == ["Fan A"] and candidate["unmatched_families"] == ["Pump"]
    assert candidate["filter_value"] == "FANS"
    assert [level["parameter"] for level in candidate["sorting"]["sort_group_fields"]] == ["Airflow"]
    assert candidate["dropped_sorts"] == ["Mark"]
    notes = " ".join(candidate["notes"])
    assert "Mark" in notes and "Pump" in notes and "Level Equal L1" in notes
    assert candidate["importable"] and not candidate["taken"]


def test_import_makes_a_schedule_with_only_what_differs_from_the_parameter_defaults(catalog):
    [candidate] = schedule_candidates(catalog, fan_schedule(catalog))
    schedule = import_schedule(catalog, candidate)

    assert schedule.status == "Ready", schedule.validation_message
    assert catalog.get_schedule("Fan Schedule") is schedule
    assert [param.name for param in schedule.params] == ["Tag", "Airflow"]
    assert [fam.name for fam in schedule.fams] == ["Fan A"]
    assert schedule.header_text_overrides == {"Airflow": "CFM"}  # "Tag" is already its heading
    assert schedule.grid_column_width_overrides == {"Airflow": 0.75}  # Tag is at its default 1"
    assert schedule.hidden_field_names == {"Airflow"}
    assert schedule.unit_format_overrides == {"Airflow": {"accuracy": 1.0}}
    assert schedule.filter_value == "FANS" and not schedule.itemize
    assert schedule.sort_group_fields[0]["parameter"] == "Airflow" and schedule.sort_group_fields[0]["descending"]
    assert schedule.show_grand_total


def test_a_filter_value_is_set_only_when_the_elements_agree_on_one(catalog):
    [mixed] = schedule_candidates(catalog, fan_schedule(catalog, schedule_name_values=["A", "B"]))
    assert mixed["filter_value"] is None and "2 different" in " ".join(mixed["notes"])
    [same_as_name] = schedule_candidates(catalog, fan_schedule(catalog, schedule_name_values=["Fan Schedule"]))
    assert import_schedule(catalog, same_as_name).filter_value is None


def test_a_taken_name_gets_imported_appended(catalog):
    catalog.add_schedule("Fan Schedule", ["Fan A"])
    [candidate] = schedule_candidates(catalog, fan_schedule(catalog))
    assert candidate["taken"]
    assert free_schedule_name(catalog, "Fan Schedule") == "Fan Schedule (Imported)"
    assert import_schedule(catalog, candidate).name == "Fan Schedule (Imported)"
    assert free_schedule_name(catalog, "Fan Schedule") == "Fan Schedule (Imported 2)"


def test_an_older_export_still_imports_its_columns(catalog):
    old = [(None, {"version": 1, "project": "Old", "schedules": [{
        "name": "S", "category": "", "columns": [{"parameter": "Tag", "heading": "", "width_feet": 2 / 12}]}]})]
    [candidate] = schedule_candidates(catalog, old)
    schedule = import_schedule(catalog, candidate)
    assert [param.name for param in schedule.params] == ["Tag"] and schedule.fams == []
    assert schedule.grid_column_width_overrides == {"Tag": 2.0} and schedule.itemize


def test_a_schedule_without_database_columns_cant_be_imported(catalog):
    [candidate] = schedule_candidates(catalog, fan_schedule(catalog, columns=[{"parameter": "Mark", "width_feet": 0.1}]))
    assert not candidate["importable"]
    with pytest.raises(ValueError, match="no columns"):
        import_schedule(catalog, candidate)


def test_header_groups_come_across_over_matched_columns(catalog):
    exports = fan_schedule(catalog, header_groups=[
        {"caption": "FAN", "parameters": ["Tag", "Air Flow"]},
        {"caption": "ID", "parameters": ["Mark", "Tag"]},  # Mark isn't in the database
    ])
    [candidate] = schedule_candidates(catalog, exports)
    assert candidate["header_groups"] == [{"caption": "FAN", "parameters": ["Tag", "Airflow"]}]
    assert any("ID" in note for note in candidate["notes"])
    schedule = import_schedule(catalog, candidate)
    assert [(g["caption"], g["parameter_names"]) for g in schedule.header_groups] == [("FAN", ["Tag", "Airflow"])]



# --- Header Groups From Revit --------------------------------------------------------


def grouped_schedule(catalog):
    for name in ("Flow", "Static", "Volts", "Notes"):
        catalog.add_param(name, "Text")
    schedule = catalog.add_schedule("AHU", field_names=["Tag", "Flow", "Static", "Volts", "Notes"])
    schedule.set_field_hidden("Notes", True)
    schedule.add_header_group("OLD", ["Flow", "Static"])
    return schedule


def revit_ahu(catalog, header_groups):
    return {"name": "AHU (MASTER)", "columns": [
        {"parameter": "Tag"}, {"parameter": "Air Flow", "guid": catalog.get_param("Flow").guid},
        {"parameter": "Static"}, {"parameter": "Mark"}, {"parameter": "Volts"}, {"parameter": "Notes"}],
        "header_groups": header_groups}


def test_header_groups_from_revit_replace_only_the_schedules_own_groups(catalog):
    from revit_schedule_import import apply_header_groups, plan_header_groups, revit_header_group_sources

    schedule = grouped_schedule(catalog)
    before = schedule.to_dict()
    revit = revit_ahu(catalog, [
        {"caption": "FAN", "parameters": ["Air Flow", "Static", "Mark"]},   # Mark isn't in this schedule
        {"caption": "ELEC", "parameters": ["Volts", "Notes"]},             # Notes is hidden here
        {"caption": "SUPPLY", "parameters": ["Air Flow", "Static", "Mark", "Volts", "Notes"]},
        {"caption": "OTHER", "parameters": ["Mark"]},
    ])
    [(key, project, source)] = revit_header_group_sources([(None, {"project": "AMAT", "schedules": [revit]})])
    assert key == "AMAT: AHU (MASTER)" and source is revit
    groups, skipped = plan_header_groups(catalog, schedule, revit)
    assert [(g["caption"], g["parameter_names"]) for g in groups] == [
        ("ELEC", ["Volts"]), ("FAN", ["Flow", "Static"]), ("SUPPLY", ["Flow", "Static", "Volts"])]
    assert "Mark" in groups[1]["note"]
    assert skipped == [("OTHER", "none of its columns are shown in this schedule")]

    apply_header_groups(schedule, groups)
    assert [g["caption"] for g in schedule.header_groups] == ["ELEC", "FAN", "SUPPLY"]
    after = schedule.to_dict()
    for key in before:
        if key != "header_groups":
            assert after[key] == before[key], key   # nothing else changes


def test_header_groups_from_revit_leave_section_groups(catalog):
    from revit_schedule_import import apply_header_groups, plan_header_groups

    schedule = grouped_schedule(catalog)
    schedule.header_groups = []
    section = catalog.add_section("Elec", ["Volts", "Notes"], caption="ELEC")
    schedule.apply_section(section)
    revit = revit_ahu(catalog, [
        {"caption": "ELEC", "parameters": ["Volts", "Notes"]},
        {"caption": "ACROSS", "parameters": ["Static", "Volts"]},
        {"caption": "FAN", "parameters": ["Air Flow", "Static"]},
    ])
    groups, skipped = plan_header_groups(catalog, schedule, revit)
    assert [g["caption"] for g in groups] == ["FAN"]
    assert [caption for caption, _reason in skipped] == ["ELEC", "ACROSS"]
    apply_header_groups(schedule, groups)
    assert sorted(g["caption"] for g in schedule.header_groups) == ["ELEC", "FAN"]


def test_import_uses_revits_own_filter_value_and_view_template(catalog):
    """Sync From Revit sends each schedule's "IPS_GROUP_Schedule_Name equals" value and view template (2026-12-21)."""
    [candidate] = schedule_candidates(catalog, fan_schedule(
        catalog, schedule_name_values=["FANS", "PUMPS"], filter_value="FAN SCHEDULE", view_template="IPS_Standard"))
    assert candidate["filter_value"] == "FAN SCHEDULE"
    assert not any("different IPS_GROUP_Schedule_Name values" in note for note in candidate["notes"])
    schedule = import_schedule(catalog, candidate, name="Fans")
    assert schedule.filter_value == "FAN SCHEDULE"
    assert schedule.view_template == "IPS_Standard"


def test_revits_filter_rules_come_across_on_matched_columns(catalog):
    # A send from 2026-12-22 on: rules as data, no elements (no families or schedule-name values).
    exports = fan_schedule(
        catalog, families=None, schedule_name_values=None, filter_value="FANS", filter_by_sheet=True,
        filters=[
            {"parameter": "Air Flow", "condition": "GreaterThan", "value": "500", "kind": "number"},
            {"parameter": "Mark", "condition": "HasValue", "value": ""},
        ])
    [candidate] = schedule_candidates(catalog, exports)
    assert candidate["filters"] == [
        {"parameter": "Airflow", "condition": "GreaterThan", "value": "500", "kind": "number"}]
    assert candidate["dropped_filters"] == ["Mark has a value"]
    assert candidate["families"] == [] and candidate["filter_value"] == "FANS"
    assert "Filter rules on left-out columns not imported: Mark has a value" in candidate["notes"]

    schedule = import_schedule(catalog, candidate)
    assert schedule.filters_dict() == {"filters": candidate["filters"], "filter_by_sheet": True}
    assert schedule.filter_value == "FANS"
