"""Unit formats only for data types Revit can format, and the Unit Format window's helpers (2026-12-14)."""
import json

import pytest

from ddm_unit_format import CUSTOM_ROUNDING, PROJECT_ROUNDING, format_sample, rounding_increment, rounding_label
from revit_parameter_manager import Catalog, Param, can_have_unit_format, unit_format_fits
from revit_schedule_macro_generator import column_format_options

FIXED = {"unit_type_id": "autodesk.unit.unit:fixed-1.0.1", "accuracy": 0.1}
INCHES = {"unit_type_id": "autodesk.unit.unit:inches-1.0.1", "accuracy": 1.0}


def test_only_unit_based_types_take_a_format():
    assert can_have_unit_format("Number") and can_have_unit_format("Length") and can_have_unit_format("HVAC Airflow")
    assert not can_have_unit_format("Text")
    assert not can_have_unit_format("Integer")
    assert not can_have_unit_format("Yes/No")
    assert unit_format_fits("Number", FIXED)
    assert not unit_format_fits("Number", INCHES)  # a Length unit
    assert unit_format_fits("Length", {"use_default": True})
    assert not unit_format_fits("Text", {"use_default": True})
    assert unit_format_fits("Text", None)


def test_a_text_parameter_refuses_a_unit_format():
    param = Param("IPS_FAN_TSP_IN_WC", "Text")
    with pytest.raises(ValueError, match="can't have a unit format"):
        param.unit_format = FIXED
    with pytest.raises(ValueError, match="can't have a unit format"):
        Param("Other", "Integer", unit_format=FIXED)


def schedule_with(dtype, unit_format=None):
    catalog = Catalog()
    param = catalog.add_param("P", dtype, unit_format=unit_format)
    catalog.add_family("F", ["P"])
    schedule = catalog.add_schedule("S", ["F"])
    return param, catalog, schedule


def test_a_schedule_refuses_a_format_for_a_text_column():
    param, _catalog, schedule = schedule_with("Text")
    with pytest.raises(ValueError, match="can't have a unit format"):
        schedule.set_unit_format_override("P", FIXED)


def test_changing_to_a_type_without_formats_clears_them():
    param, catalog, schedule = schedule_with("Number", FIXED)
    schedule.set_unit_format_override("P", dict(FIXED, accuracy=1.0))
    param.set_dtype("Text")
    assert param.unit_format is None
    assert schedule.unit_format_overrides == {}


def test_changing_to_another_unit_type_keeps_only_formats_that_fit():
    param, catalog, schedule = schedule_with("Number", {"accuracy": 0.1})
    schedule.set_unit_format_override("P", FIXED)
    param.set_dtype("Length")
    assert param.unit_format == {"accuracy": 0.1}  # no unit, so it still applies
    assert schedule.unit_format_overrides == {}  # Fixed isn't a Length unit


def test_an_older_file_drops_formats_its_types_cant_use():
    param, catalog, schedule = schedule_with("Number", FIXED)
    schedule.set_unit_format_override("P", FIXED)
    data = json.loads(json.dumps(catalog.to_dict()))
    data["params"][0]["dtype"] = "Text"
    loaded = Catalog.from_dict(data)
    assert loaded.get_param("P").unit_format is None
    assert loaded.get_schedule("S").unit_format_overrides == {}


def test_text_columns_send_no_format_to_revit():
    param, _catalog, schedule = schedule_with("Text")
    assert column_format_options(schedule, param) is None


def test_rounding_choices_follow_revits_list():
    assert rounding_label(None) == PROJECT_ROUNDING
    assert rounding_label(1000) == "To the nearest 1000"
    assert rounding_label(1.0) == "0 decimal places"
    assert rounding_label(0.01) == "2 decimal places"
    assert rounding_label(0.125) == CUSTOM_ROUNDING
    assert rounding_increment("1 decimal place", "") == 0.1
    assert rounding_increment(CUSTOM_ROUNDING, " 0.25 ") == 0.25
    assert rounding_increment(PROJECT_ROUNDING, "") is None
    with pytest.raises(ValueError):
        rounding_increment(CUSTOM_ROUNDING, "0")


def test_the_sample_shows_rounding_grouping_zeros_and_symbol():
    assert format_sample(1234.5678, {"accuracy": 0.1, "use_digit_grouping": True}, "CFM") == "1,234.6 CFM"
    assert format_sample(1234.5678, {"accuracy": 1.0, "use_digit_grouping": False}) == "1235"
    assert format_sample(1234.5678, {"accuracy": 100.0}) == "1,200"
    assert format_sample(0.25, {"accuracy": 0.01, "suppress_leading_zeros": True}) == ".25"
    assert format_sample(2.5, {"accuracy": 0.001, "suppress_trailing_zeros": True}) == "2.5"
