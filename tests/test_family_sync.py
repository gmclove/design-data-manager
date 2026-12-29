"""Families in Sync with Revit: one family at a time (user, 2026-12-23)."""
import json

from config.app_paths import get_family_read_request_path, get_revit_apply_path, get_revit_families_path
from family_sync import (
    FORMULA,
    GROUP,
    INSTANCE,
    MISSING_IN_REVIT,
    ONLY_IN_REVIT,
    USE_DDM,
    USE_REVIT,
    VALUE,
    ddm_family,
    family_differences,
    read_pending,
    read_revit_families,
    take_revit,
    update_request,
    write_read_request,
)
from revit_parameter_manager import Catalog
from sync_choices import write_apply_request


def make_catalog():
    catalog = Catalog()
    catalog.add_param("DDM_Airflow", "Text", group_under="Mechanical - Flow", instance_param=True)
    catalog.add_param("DDM_Voltage", "Text", value="460")
    catalog.add_param("DDM_Area", "Text", formula="DDM_Voltage")
    catalog.add_param("DDM_Extra", "Text")
    catalog.add_family("AHU", ["DDM_Airflow", "DDM_Voltage", "DDM_Area"])
    return catalog


def as_revit(catalog, name="AHU"):
    """Revit's family exactly as the database would make it."""
    entry = ddm_family(catalog, name)
    return {"found": True, "category": "Mechanical Equipment", "parameters": [
        {"name": item["name"], "guid": item["guid"], "shared": True, "instance": item["instance"],
         "group": item["group"], "formula": item["formula"], "value": item["value"]}
        for item in entry["parameters"]]}


def param(revit, name):
    return next(item for item in revit["parameters"] if item["name"] == name)


def test_a_family_built_from_the_database_matches():
    catalog = make_catalog()
    assert family_differences(catalog, "AHU", as_revit(catalog)) == []


def test_each_kind_of_difference_is_found_and_revits_side_is_taken():
    catalog = make_catalog()
    revit = as_revit(catalog)
    param(revit, "DDM_Airflow")["instance"] = False
    param(revit, "DDM_Airflow")["group"] = "Data"
    param(revit, "DDM_Area")["formula"] = "DDM_Voltage * 2"
    param(revit, "DDM_Voltage")["value"] = "480"
    revit["parameters"] = [item for item in revit["parameters"] if item["name"] != "DDM_Area"] + [
        dict(param(revit, "DDM_Area"))]
    extra = catalog.get_param("DDM_Extra")
    revit["parameters"].append({"name": "DDM_Extra", "guid": extra.guid, "shared": True, "instance": True,
                                "group": "", "formula": "", "value": ""})
    revit["parameters"].append({"name": "Local Thing", "guid": "", "shared": False, "instance": True,
                                "group": "", "formula": "", "value": ""})
    differences = family_differences(catalog, "AHU", revit)
    found = {(d.kind, d.parameter) for d in differences}
    assert {(INSTANCE, "DDM_Airflow"), (GROUP, "DDM_Airflow"), (FORMULA, "DDM_Area"), (VALUE, "DDM_Voltage"),
            (ONLY_IN_REVIT, "DDM_Extra"), (ONLY_IN_REVIT, "Local Thing")} <= found
    local = next(d for d in differences if d.parameter == "Local Thing")
    assert not local.can_take_revit and "Not a parameter in the database" in local.note

    applied, problems = take_revit(catalog, [d for d in differences if d.can_take_revit])
    assert problems == []
    fam = catalog.get_family("AHU")
    assert fam.overrides["DDM_Airflow"] == {"instance_param": False, "group_under": "Data"}
    assert fam.overrides["DDM_Area"]["formula"] == "DDM_Voltage * 2"
    assert fam.overrides["DDM_Voltage"]["value"] == "480"
    assert "DDM_Extra" in {p.name for p in fam.params}
    assert family_differences(catalog, "AHU", revit) == [local], "only the parameter DDM doesn't have is left"


def test_a_parameter_missing_in_revit_can_be_taken_out_of_the_database_family():
    catalog = make_catalog()
    revit = as_revit(catalog)
    revit["parameters"] = [item for item in revit["parameters"] if item["name"] != "DDM_Voltage"]
    [difference] = [d for d in family_differences(catalog, "AHU", revit) if d.parameter == "DDM_Voltage"]
    assert difference.kind == MISSING_IN_REVIT and difference.can_take_revit
    take_revit(catalog, [difference])
    assert "DDM_Voltage" not in {p.name for p in catalog.get_family("AHU").params}


def test_a_family_revit_doesnt_have_is_only_information():
    catalog = make_catalog()
    [difference] = family_differences(catalog, "AHU", {"found": False})
    assert not difference.can_take_revit and "doesn't have" in difference.note


def test_ddm_choices_ask_revit_to_update_the_family_and_remove_what_was_chosen(tmp_path):
    catalog = make_catalog()
    revit = as_revit(catalog)
    param(revit, "DDM_Voltage")["value"] = "480"
    revit["parameters"].append({"name": "Local Thing", "guid": "", "shared": False, "instance": True,
                                "group": "", "formula": "", "value": ""})
    differences = family_differences(catalog, "AHU", revit)
    choices = {d.key: USE_DDM for d in differences}
    families = update_request(differences, choices)
    assert families == [{"name": "AHU", "remove": ["Local Thing"]}]
    assert update_request(differences, {d.key: USE_REVIT for d in differences}) == []

    database = tmp_path / "database.ddm.json"
    path = get_revit_apply_path(database)
    write_apply_request(path, "Project", [("g1", "Pumps")], "now")
    data = write_apply_request(path, "Project", [], "later", families=families)
    assert data["schedules"] == [{"guid": "g1", "name": "Pumps"}], "a waiting request is added to"
    assert data["families"] == families
    assert json.loads(path.read_text())["families"] == families


def test_read_requests_and_results_sit_next_to_the_database(tmp_path):
    database = tmp_path / "database.ddm.json"
    assert read_revit_families(database) is None and read_pending(database) is None
    write_read_request(database, ["AHU", "AHU"], project="Project")
    assert read_pending(database) == ["AHU"]
    assert json.loads(get_family_read_request_path(database).read_text())["project"] == "Project"
    get_revit_families_path(database).write_text(json.dumps(
        {"version": 1, "project": "Project", "families": {"AHU": {"found": True, "parameters": []}}}))
    assert read_revit_families(database)["families"]["AHU"]["found"]


def test_numbers_compare_by_value_not_as_text():
    """User, 2026-12-28: DDM's 1 showed as a difference from Revit's 1.000000."""
    from family_sync import plain_value, values_match
    for ddm, revit in (("1", "1.000000"), ("12", "12.000 in"), ("0.3333", "0.333"), ("460", "460 V"),
                       ("Yes", "1"), ("abc", "ABC"), ("1e3", "1000.0")):
        assert values_match(ddm, revit), (ddm, revit)
    for ddm, revit in (("1", "1.5"), ("12 in", "12.000 mm"), ("0.33", "0.333"), ("No", "Yes"), ("2", "1.999999")):
        assert not values_match(ddm, revit), (ddm, revit)
    assert plain_value("1.000000") == "1" and plain_value("12.000 in") == "12.000 in"


def test_a_family_value_of_1_matches_revits_1_000000():
    catalog = make_catalog()
    revit = as_revit(catalog)
    param(revit, "DDM_Voltage")["value"] = "460.000000"
    assert family_differences(catalog, "AHU", revit) == []
    param(revit, "DDM_Voltage")["value"] = "480.000000"
    [difference] = family_differences(catalog, "AHU", revit)
    assert difference.kind == VALUE
    take_revit(catalog, [difference])
    assert catalog.get_family("AHU").overrides["DDM_Voltage"]["value"] == "480", "stored as a plain number"
