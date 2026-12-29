import csv
import io

import pandas as pd

from config.app_paths import TEST_DATABASE_CSV_PATH
from revit_parameter_scheduler_export import RFPS_COLUMNS, generate_rfps_content, generate_rfps_schedules_content


def test_rfps_output_matches_sample_columns_and_maps_database_values():
    families = pd.DataFrame(
        [{"name": "AHU", "category": "Mechanical Equipment"}]
    )
    links = pd.DataFrame(
        [
            {"family_name": "AHU", "parameter_name": "DDM_Airflow"},
            {"family_name": "AHU", "parameter_name": "DDM_Airflow"},
        ]
    )
    parameters = pd.DataFrame(
        [
            {
                "name": "DDM_Airflow",
                "dtype": "Number",
                "group_under": "Mechanical Flow",
                "instance_param": True,
                "formula": "",
                "default_value": -999,
            }
        ]
    )

    content = generate_rfps_content(families, links, parameters)
    rows = list(csv.DictReader(io.StringIO(content), delimiter="\t"))

    assert content.splitlines()[0].split("\t") == RFPS_COLUMNS
    assert len(rows) == 1
    assert rows[0]["TemplateName"] == "AHU"
    assert rows[0]["Name"] == "DDM_Airflow"
    assert rows[0]["DataType"] == "NUMBER"
    assert rows[0]["GroupNumber"] == "1"
    assert rows[0]["GroupName"] == "IPS"
    assert rows[0]["InstanceOrType"] == "Instance"
    assert rows[0]["GroupUnder"] == "Mechanical Flow"
    assert rows[0]["Source"] == "./shared-parameters.txt"
    assert rows[0]["Value"] == "-999"


def test_rfps_guid_is_stable_across_exports_and_shared_by_linked_families():
    families = pd.DataFrame(
        [
            {"name": "AHU", "category": "Mechanical Equipment"},
            {"name": "Fan", "category": "Mechanical Equipment"},
        ]
    )
    links = pd.DataFrame(
        [
            {"family_name": "AHU", "parameter_name": "DDM_Airflow"},
            {"family_name": "Fan", "parameter_name": "DDM_Airflow"},
        ]
    )
    parameters = pd.DataFrame(
        [{"name": "DDM_Airflow", "dtype": "Number", "instance_param": False}]
    )

    first = generate_rfps_content(families, links, parameters)
    second = generate_rfps_content(families, links, parameters)
    rows = list(csv.DictReader(io.StringIO(first), delimiter="\t"))

    assert first == second
    assert rows[0]["GUID"] == rows[1]["GUID"]
    assert rows[0]["InstanceOrType"] == "Type"


def test_rfps_source_can_reference_database_shared_parameter_file():
    families = pd.DataFrame([{"name": "AHU", "category": "Mechanical Equipment"}])
    links = pd.DataFrame([{"family_name": "AHU", "parameter_name": "DDM_Airflow"}])
    parameters = pd.DataFrame([{"name": "DDM_Airflow", "dtype": "Number"}])

    content = generate_rfps_content(
        families,
        links,
        parameters,
        shared_parameter_file_name="test_data.txt",
    )
    rows = list(csv.DictReader(io.StringIO(content), delimiter="\t"))

    assert rows[0]["Source"] == "./test_data.txt"


def test_rfps_export_rejects_unknown_parameters():
    families = pd.DataFrame([{"name": "AHU", "category": "Mechanical Equipment"}])
    links = pd.DataFrame([{"family_name": "AHU", "parameter_name": "Missing"}])

    try:
        generate_rfps_content(families, links, pd.DataFrame(columns=["name", "dtype"]))
    except ValueError as exc:
        assert "unknown parameter 'Missing'" in str(exc)
    else:
        raise AssertionError("Expected an error for an unresolved parameter link.")


def test_default_database_rfps_includes_glass_area_and_other_linked_parameters():
    database = pd.read_csv(TEST_DATABASE_CSV_PATH, dtype=str, keep_default_na=False)
    parameters = database.loc[database["record_type"] == "parameter"].copy()
    families = database.loc[database["record_type"] == "family"].copy()
    links = database.loc[database["record_type"] == "link"].copy()

    content = generate_rfps_content(families, links, parameters)
    rows = list(csv.DictReader(io.StringIO(content), delimiter="\t"))
    glass_area = next(row for row in rows if row["Name"] == "GlassArea")

    assert glass_area["DataType"] == "AREA"
    assert glass_area["TemplateName"] == "Family_C"


def test_schedules_export_has_one_template_per_schedule_with_parameter_settings():
    parameters = pd.DataFrame(
        [
            {"name": "DDM_Airflow", "dtype": "Number", "group_under": "Mechanical Flow",
             "instance_param": True, "formula": "", "default_value": -999},
            {"name": "DDM_Mark", "dtype": "Text", "group_under": "Identity Data",
             "instance_param": False, "formula": "", "default_value": ""},
        ]
    )
    content = generate_rfps_schedules_content(
        [
            ("Fan", ["DDM_Mark", "TAG", "DDM_Airflow", "DDM_Airflow"]),  # TAG: a combined parameter
            ("Only Combined", ["TAG"]),
            ("Pump", ["DDM_Airflow"]),
        ],
        parameters,
        shared_parameter_file_name="database.txt",
    )
    rows = list(csv.DictReader(io.StringIO(content), delimiter="	"))

    assert list(rows[0]) == RFPS_COLUMNS
    assert [(row["TemplateName"], row["Name"]) for row in rows] == [
        ("Fan", "DDM_Mark"), ("Fan", "DDM_Airflow"), ("Pump", "DDM_Airflow"),
    ]
    assert rows[0]["InstanceOrType"] == "Type"
    assert rows[1]["Value"] == "-999"
    assert rows[1]["GroupUnder"] == "Mechanical Flow"
    assert rows[1]["Source"] == "./database.txt"


PHASE_FORMULA = (
    'if(IPS_PHASE_Demolished < IPS_PHASE_Created, "ERROR: PHASE DEMO\'D < PHASE CREATED", '
    'if(IPS_PHASE_Current = IPS_PHASE_Created, if(IPS_PHASE_Created = IPS_PHASE_Demolished, "TEMPORARY", "NEW"), '
    'if(IPS_PHASE_Current = IPS_PHASE_Demolished, "DEMO", if(IPS_PHASE_Current < IPS_PHASE_Created, "FUTURE", '
    'if(IPS_PHASE_Current > IPS_PHASE_Created, "EXISTING", "ERROR: PHASING UNKNOWN")))))'
)


def test_rfps_writes_formulas_exactly_and_group_under_as_rf_tools_codes():
    families = pd.DataFrame([{"name": "AHU"}])
    links = pd.DataFrame([
        {"family_name": "AHU", "parameter_name": name}
        for name in ("IPS__PHASE_Classification", "Airflow", "Width", "Mark", "Note")
    ])
    parameters = pd.DataFrame([
        {"name": "IPS__PHASE_Classification", "dtype": "Text", "group_under": "Phasing", "formula": PHASE_FORMULA},
        {"name": "Airflow", "dtype": "Number", "group_under": "Mechanical - Flow", "formula": ""},
        {"name": "Width", "dtype": "Number", "group_under": "Dimensions", "formula": ""},
        {"name": "Mark", "dtype": "Text", "group_under": "Identity Data", "formula": ""},
        {"name": "Note", "dtype": "Text", "group_under": "", "formula": "", "default_value": "a\tb\nc"},
    ])

    lines = generate_rfps_content(families, links, parameters).split("\r\n")
    rows = [dict(zip(RFPS_COLUMNS, line.split("\t"))) for line in lines[1:] if line]

    assert lines[0].split("\t") == RFPS_COLUMNS
    assert rows[0]["Formula"] == PHASE_FORMULA  # no added or doubled quotation marks
    assert [row["GroupUnder"] for row in rows] == [
        "PHASING", "MECHANICALAIRFLOW", "GEOMETRY", "IDENTITYDATA", "",
    ]
    assert rows[4]["Value"] == "a b c"  # a tab or line break can't split the row


def test_a_familys_no_formula_overrides_the_parameters_formula():
    families = pd.DataFrame([{"name": "AHU"}, {"name": "FCU"}])
    links = pd.DataFrame([
        {"family_name": "AHU", "parameter_name": "Width", "formula": "(No Formula)"},
        {"family_name": "FCU", "parameter_name": "Width", "formula": ""},
    ])
    parameters = pd.DataFrame([{"name": "Width", "dtype": "Number", "group_under": "", "formula": "Height * 2"}])
    lines = generate_rfps_content(families, links, parameters).split("\r\n")
    rows = [dict(zip(RFPS_COLUMNS, line.split("\t"))) for line in lines[1:] if line]
    assert [row["Formula"] for row in rows] == ["", "Height * 2"]


def test_a_type_value_set_in_a_schedule_is_the_familys_and_reaches_the_rf_tools_export():
    """User, 2026-12-28: type values weren't coming through. A Type parameter's value is the family type's, so a
    value set on a schedule's family row goes to the family itself, and the export takes it."""
    from ddm_tables import families_table, links_table, params_table
    from revit_parameter_manager import Catalog

    catalog = Catalog()
    catalog.add_param("DDM_Abbrev", "Text", instance_param=False, value="xxx")
    catalog.add_param("DDM_Tag", "Text", instance_param=True)
    catalog.add_family("Fume Hood", ["DDM_Abbrev", "DDM_Tag"])
    schedule = catalog.add_schedule("Fume Hoods", family_names=["Fume Hood"])

    catalog.apply_override(("Fume Hood", "Fume Hoods"), "DDM_Abbrev", value="FH")
    catalog.apply_override(("Fume Hood", "Fume Hoods"), "DDM_Tag", value="T1")
    fam = catalog.get_family("Fume Hood")
    assert fam.overrides["DDM_Abbrev"] == {"value": "FH"}, "the Type value went to the family"
    assert "DDM_Abbrev" not in schedule.family_overrides.get("Fume Hood", {})
    assert schedule.family_overrides["Fume Hood"]["DDM_Tag"] == {"value": "T1"}, "an Instance value stays the schedule's"

    content = generate_rfps_content(families_table(catalog), links_table(catalog), params_table(catalog))
    rows = {row["Name"]: row for row in csv.DictReader(io.StringIO(content), delimiter="\t")}
    assert rows["DDM_Abbrev"]["Value"] == "FH" and rows["DDM_Abbrev"]["InstanceOrType"] == "Type"


def test_older_schedule_values_on_type_parameters_move_to_their_families_when_loaded():
    from revit_parameter_manager import Catalog

    catalog = Catalog()
    catalog.add_param("DDM_Abbrev", "Text", instance_param=False, value="xxx")
    catalog.add_family("Arm", ["DDM_Abbrev"])
    catalog.add_family("Canopy", ["DDM_Abbrev"])
    catalog.get_family("Canopy").override_param("DDM_Abbrev", value="CAN")
    first = catalog.add_schedule("Hoods", family_names=["Arm", "Canopy"])
    # As an older database saved them: Schedule Default Values on a Type parameter.
    first.override_family_param("Arm", "DDM_Abbrev", value="ARM")
    first.override_family_param("Canopy", "DDM_Abbrev", value="CH")
    assert first.resolved_family_param(catalog.get_family("Arm"), "DDM_Abbrev").value == "xxx", \
        "a schedule's value on a Type parameter isn't used"

    loaded = Catalog.from_dict(catalog.to_dict())
    assert loaded.get_family("Arm").overrides["DDM_Abbrev"] == {"value": "ARM"}
    # The family already had another value: it keeps it, and the schedule's stays where it was.
    assert loaded.get_family("Canopy").overrides["DDM_Abbrev"] == {"value": "CAN"}
    hoods = loaded.get_schedule("Hoods")
    assert "Arm" not in hoods.family_overrides
    assert hoods.family_overrides["Canopy"]["DDM_Abbrev"] == {"value": "CH"}
