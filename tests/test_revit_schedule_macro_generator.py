import glob
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from config.app_paths import DEMO_DATA_PATH
from ddm_tables import catalog_from_tables, read_database_csv, write_database_csv
from revit_macro_module import MacroModule, build_module
from revit_parameter_manager import Catalog
from revit_schedule_macro_generator import (
    FILTER_PARAMETER,
    GENERATED_HEADER,
    MACRO_FILE_NAME,
    MODEL_PREFIX,
    SCHEDULE_DATA_VERSION,
    SHARED_SOURCE_DIR,
    TRACKING_SCHEMA_GUID,
    WORKING_SUFFIX,
    embedded_schedule_data,
    generate_schedule_data,
    generate_schedule_macro_source,
    install_macro,
    revit_schedule_names,
    schedule_specs,
)

# The macro module's own startup class, minus the event wiring the generated file doesn't need.
MACRO_ENTRY_POINT = """
namespace GLoveMacros
{
    [Autodesk.Revit.Attributes.Transaction(Autodesk.Revit.Attributes.TransactionMode.Manual)]
    public sealed partial class ThisApplication : Autodesk.Revit.UI.Macros.ApplicationEntryPoint
    {
        protected override string PrimaryCookie => "ThisApplication";
    }
}
"""

MACRO_PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>{framework}</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
    <Nullable>enable</Nullable>
    <PlatformTarget>x64</PlatformTarget>
    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
    <NoWarn>MSB3277</NoWarn>
  </PropertyGroup>
  <ItemGroup>
    <Reference Include="{revit}\\RevitAPI.dll"><Private>False</Private></Reference>
    <Reference Include="{revit}\\RevitAPIUI.dll"><Private>False</Private></Reference>
  </ItemGroup>
</Project>
"""


def newest_revit_install():
    """The newest installed Revit with a .NET (Core) API, 2025 or later, or ``None``."""
    installs = sorted(glob.glob(r"C:\Program Files\Autodesk\Revit 20[2-9][0-9]\RevitAPI.dll"))
    installs = [path for path in installs if int(Path(path).parent.name.split()[-1]) >= 2025]
    return Path(installs[-1]).parent if installs else None


def make_catalog():
    """One schedule, two families, with a header override, a width override and a hidden column."""
    catalog = Catalog()
    catalog.add_param("DDM_Airflow", "Text", header_text="Airflow", grid_column_width=18)
    catalog.add_param("DDM_Capacity", "Text", grid_column_width=15)
    catalog.add_param("DDM_Notes", "Text")
    catalog.add_family("AHU", ["DDM_Airflow", "DDM_Capacity", "DDM_Notes"], category="Mechanical Equipment")
    catalog.add_family("Door", ["DDM_Airflow"], category="Doors")
    schedule = catalog.add_schedule(
        "Mechanical Schedule", ["AHU", "Door"], field_names=["DDM_Airflow", "DDM_Capacity", "DDM_Notes"],
    )
    schedule.override_param("DDM_Airflow", header_text="Design Airflow", grid_column_width=24)
    schedule.set_field_hidden("DDM_Notes", True)
    schedule.add_header_group("Performance", ["DDM_Airflow", "DDM_Capacity"])
    return catalog


def test_each_schedule_becomes_three_revit_schedules():
    assert revit_schedule_names("Mechanical Schedule") == [
        "3D - Mechanical Schedule", "Mechanical Schedule - Working", "Mechanical Schedule",
    ]
    source = generate_schedule_macro_source(make_catalog())

    assert "public void CreateSchedulesFromDatabase()" in source
    assert 'DdmModelPrefix = "3D - "' in source
    assert 'DdmWorkingSuffix = " - Working"' in source
    assert 'DdmFilterParameter = "IPS_GROUP_Schedule_Name"' in source
    # Multi-category for the model; Detail Items for the working and finished schedules.
    assert "ElementId.InvalidElementId, spec, true" in source
    assert "BuiltInCategory.OST_DetailComponents" in source
    assert "DdmWorkingSuffix, detailItems, spec, false" in source


def test_columns_carry_headers_widths_in_feet_and_hidden_flags():
    catalog = make_catalog()
    specs, notes = schedule_specs(catalog)

    assert notes == []
    assert specs[0]["columns"] == [
        {"parameter": "DDM_Airflow", "header": "Design Airflow", "width_feet": 2.0, "hidden": False, "parts": []},
        {"parameter": "DDM_Capacity", "header": "DDM_Capacity", "width_feet": 1.25, "hidden": False, "parts": []},
        {"parameter": "DDM_Notes", "header": "DDM_Notes", "width_feet": 1 / 12, "hidden": True, "parts": []},
    ]
    assert specs[0]["header_groups"] == [{"caption": "Performance", "parameters": ["DDM_Airflow", "DDM_Capacity"]}]

    # The macro carries the same specs the add-in reads.
    assert embedded_schedule_data(generate_schedule_macro_source(catalog))["schedules"] == specs
    assert "sorting" not in specs[0]  # not sorted: the schedule's default


def test_column_format_options_resolve_schedule_override_before_parameter_default():
    catalog = Catalog()
    catalog.add_param("Length", "Length", unit_format={
        "unit_type_id": "autodesk.unit.unit:millimeters-1.0.1",
        "accuracy": 1.0,
    })
    schedule = catalog.add_schedule("Schedule", field_names=["Length"])
    assert schedule_specs(catalog)[0][0]["columns"][0]["format_options"] == {
        "unit_type_id": "autodesk.unit.unit:millimeters-1.0.1",
        "accuracy": 1.0,
        "use_digit_grouping": True,  # on by default
    }

    schedule.set_unit_format_override("Length", {
        "unit_type_id": "autodesk.unit.unit:feet-1.0.1",
        "symbol_type_id": "autodesk.unit.symbol:ft-1.0.1",
    })
    assert schedule_specs(catalog)[0][0]["columns"][0]["format_options"] == {
        "unit_type_id": "autodesk.unit.unit:feet-1.0.1",
        "symbol_type_id": "autodesk.unit.symbol:ft-1.0.1",
        "use_digit_grouping": True,
    }
    # The macro gets the format too (its own copy of the specs used to drop it).
    macro_column = embedded_schedule_data(generate_schedule_macro_source(catalog))["schedules"][0]["columns"][0]
    assert macro_column["format_options"] == schedule_specs(catalog)[0][0]["columns"][0]["format_options"]


def test_sorting_goes_to_revit_on_the_schedules_columns():
    catalog = make_catalog()
    schedule = catalog.schedules[0]
    # Sorting by a hidden column is fine: Revit sorts by any field.
    schedule.set_sorting(
        [{"parameter": "DDM_Notes", "show_footer": True, "show_footer_title": False},
         {"parameter": "DDM_Airflow", "descending": True, "show_blank_line": True}],
        show_grand_total=True, show_grand_total_count=False, grand_total_title="All Units",
    )
    specs, _notes = schedule_specs(catalog)
    assert specs[0]["sorting"] == {
        "sort_group_fields": [
            {"parameter": "DDM_Notes", "descending": False, "show_header": False, "show_footer": True,
             "show_footer_title": False, "show_footer_count": True, "show_blank_line": False},
            {"parameter": "DDM_Airflow", "descending": True, "show_header": False, "show_footer": False,
             "show_footer_title": True, "show_footer_count": True, "show_blank_line": True},
        ],
        "show_grand_total": True, "show_grand_total_title": True, "show_grand_total_count": False,
        "grand_total_title": "All Units",
    }
    assert embedded_schedule_data(generate_schedule_macro_source(catalog))["schedules"][0]["sorting"] == (
        specs[0]["sorting"])
    # A schedule that only has grand totals still gets them.
    schedule.set_sorting([], show_grand_total=True)
    assert schedule_specs(catalog)[0][0]["sorting"]["show_grand_total"]


def test_the_macro_asks_what_to_build_and_whether_to_override():
    source = generate_schedule_macro_source(make_catalog())
    assert "DdmChoice? choice = DdmAskWhatToBuild(doc, tracker, owner, preselected);" in source
    # The macro runs the add-in's shared routine, over Revit's main window.
    assert ".CreateSchedules(ActiveUIDocument?.Document, MainWindowHandle);" in source
    assert '"Rebuild All Schedules ({names.Count})"' in source
    assert '"Rebuild Selected Schedules:"' in source
    assert '"Override Existing Schedules", Checked = true' in source
    assert "DdmBuild(doc, tracker, DdmSchedules.Where(spec => choice.Names.Contains(spec.Name)), choice.OverrideExisting)" in source
    # With override off, a schedule that already exists is left as it is.
    assert "if (existing != null && !overrideExisting)" in source
    # Windows Forms comes in under an alias, so its names can't clash with Revit's.
    assert "using WinForms = System.Windows.Forms;" in source
    assert "\nusing System.Windows.Forms;" not in source


def test_a_schedules_guid_survives_a_rename_and_saving():
    catalog = make_catalog()
    schedule = catalog.get_schedule("Mechanical Schedule")
    guid = schedule.guid
    schedule.name = "Renamed Schedule"
    assert schedule.guid == guid
    assert schedule_specs(catalog)[0][0]["guid"] == guid
    assert catalog.to_dict()["schedules"][0]["guid"] == guid
    assert Catalog.from_dict(catalog.to_dict()).schedules[0].guid == guid


def test_a_schedules_guid_survives_csv(tmp_path):
    catalog = make_catalog()
    guid = catalog.schedules[0].guid
    path = tmp_path / "database.csv"
    write_database_csv(catalog, path)
    tables, header_groups = read_database_csv(path)
    loaded, _issues = catalog_from_tables(header_groups=header_groups, **tables)
    assert loaded.schedules[0].guid == guid


def test_schedules_in_a_catalog_have_different_guids():
    catalog = make_catalog()
    copy = catalog.add_schedule("Other", guid=catalog.schedules[0].guid)
    assert copy.guid != catalog.schedules[0].guid
    assert catalog.add_schedule("Third").guid != copy.guid


def test_the_macro_tracks_schedules_and_asks_when_a_name_has_changed():
    catalog = make_catalog()
    source = generate_schedule_macro_source(catalog)
    assert embedded_schedule_data(source)["schedules"][0]["guid"] == catalog.schedules[0].guid
    assert "/*TRACKING_SCHEMA*/" not in source
    assert "ViewSchedule? existing = tracker.Find(key);" in source
    assert "tracker.Record(key, schedule);" in source
    for option in ("Use Database Name", "Keep Revit Name", "Leave Unchanged", "Create New Schedule"):
        assert f'"{option}"' in source
    assert '"Do the Same for the Rest"' in source
    # Asked after the override check, so turning override off never prompts.
    assert source.index("if (existing != null && !overrideExisting)") < source.index("namePrompt.Ask(")


def test_the_macro_goes_in_the_modules_namespace():
    assert "namespace RevitMacros\n" in generate_schedule_macro_source(make_catalog())
    assert "namespace Team.Macros\n" in generate_schedule_macro_source(make_catalog(), namespace="Team.Macros")


def test_schedule_settings_reach_the_macro():
    catalog = make_catalog()
    specs, _notes = schedule_specs(catalog)
    assert (specs[0]["filter_value"], specs[0]["itemize"], specs[0]["view_template"]) == (
        "Mechanical Schedule", True, "")
    macro_spec = embedded_schedule_data(generate_schedule_macro_source(catalog))["schedules"][0]
    assert (macro_spec["filter_value"], macro_spec["itemize"], macro_spec["view_template"]) == (
        "Mechanical Schedule", True, "")

    schedule = catalog.schedules[0]
    schedule.filter_value = "MECH"
    schedule.itemize = False
    schedule.view_template = "IPS Schedules"
    source = generate_schedule_macro_source(catalog)
    macro_spec = embedded_schedule_data(source)["schedules"][0]
    assert (macro_spec["filter_value"], macro_spec["itemize"], macro_spec["view_template"]) == (
        "MECH", False, "IPS Schedules")
    assert "definition.IsItemized = spec.Itemize;" in source
    assert "ScheduleFilterType.Equal, spec.FilterValue" in source
    assert "schedule.ViewTemplateId = template.Id;" in source


def test_schedule_notes_reach_the_addin_and_generated_macro():
    catalog = make_catalog()
    schedule = catalog.schedules[0]
    comment = schedule.add_comment("Check the installed dimensions.", actor="tester", timestamp="created")

    spec = schedule_specs(catalog)[0][0]
    assert spec["comments"] == [{"id": comment["id"], "text": "Check the installed dimensions."}]
    data = generate_schedule_data(catalog, saved_at="2026-11-09 12:00")
    assert data["schedules"][0]["comments"] == spec["comments"]

    source = generate_schedule_macro_source(catalog)
    assert embedded_schedule_data(source)["schedules"][0]["comments"] == spec["comments"]


def test_header_groups_go_innermost_first():
    catalog = make_catalog()
    schedule = catalog.schedules[0]
    schedule.set_field_hidden("DDM_Notes", False)
    schedule.add_header_group("Everything", ["DDM_Airflow", "DDM_Capacity", "DDM_Notes"])
    schedule.header_groups.reverse()

    specs, _notes = schedule_specs(catalog)
    assert [group["caption"] for group in specs[0]["header_groups"]] == ["Performance", "Everything"]


def test_schedules_revit_cant_name_or_that_clash_are_left_out_with_a_note():
    catalog = make_catalog()
    catalog.add_schedule("Bad: Name", ["AHU"], field_names=["DDM_Airflow"])
    catalog.add_schedule("3D - Mechanical Schedule", ["AHU"], field_names=["DDM_Airflow"])
    catalog.add_schedule("Empty", ["AHU"], field_names=[])

    specs, notes = schedule_specs(catalog)

    assert [spec["name"] for spec in specs] == ["Mechanical Schedule"]
    assert notes == [
        "Bad: Name: Revit view names can't contain :; skipped.",
        "3D - Mechanical Schedule: its Revit schedule names clash with schedule 'Mechanical Schedule'; skipped.",
        "Empty: no columns; skipped.",
    ]
    assert embedded_schedule_data(generate_schedule_macro_source(catalog))["notes"] == notes


def test_the_macro_sends_to_the_sync_path_and_has_no_widths_export():
    """Sync with Revit replaced ExportScheduleWidths (user, 2026-12-21)."""
    source = generate_schedule_macro_source(make_catalog(), sync_path=r"C:\data\database.revit-sync.json")
    assert "public void SendSchedulesToDatabase()" in source
    # It asks first whether to send the project's other schedules too (slow, user 2026-12-22).
    assert "DdmRoutine().AskAndSendSchedules(ActiveUIDocument?.Document, DdmSyncPath);" in source
    assert 'private const string DdmSyncPath = "C:\\\\data\\\\database.revit-sync.json";' in source
    assert "void ExportScheduleWidths" not in source and "DdmWidthsFolder" not in source


def test_install_replaces_older_generated_macros_and_leaves_other_files(tmp_path):
    (tmp_path / "ThisApplication.cs").write_text("using Autodesk.Revit.DB;\n", encoding="utf-8")
    (tmp_path / "test_data.cs").write_text("// Generated by Revit Parameter Manager. Add this file\n", encoding="utf-8")
    (tmp_path / "Other.cs").write_text(GENERATED_HEADER + " from old.ddm.json\n", encoding="utf-8")

    path, removed = install_macro("// new macro\n", tmp_path)

    assert path == tmp_path / MACRO_FILE_NAME
    assert path.read_text(encoding="utf-8") == "// new macro\n"
    assert sorted(p.name for p in removed) == ["Other.cs", "test_data.cs"]
    assert sorted(p.name for p in tmp_path.iterdir()) == [MACRO_FILE_NAME, "ThisApplication.cs"]
    assert install_macro("x", tmp_path / "missing") == (None, [])


def newest_dotnet_framework():
    """``netN.0-windows`` for the newest installed .NET SDK, or ``None``."""
    if shutil.which("dotnet") is None:
        return None
    result = subprocess.run(["dotnet", "--list-sdks"], capture_output=True, text=True)
    majors = [int(line.split(".")[0]) for line in result.stdout.splitlines() if line[:1].isdigit()]
    return f"net{max(majors)}.0-windows" if majors else None


@pytest.mark.slow
def test_demo_macro_compiles_against_the_revit_api(tmp_path):
    """Build the demo database's macro the way the Revit macro module would, with warnings as errors."""
    revit = newest_revit_install()
    framework = newest_dotnet_framework()
    if revit is None or framework is None:
        pytest.skip("needs Revit 2025+ and the .NET SDK installed")

    tables, header_groups = read_database_csv(DEMO_DATA_PATH)
    demo, _issues = catalog_from_tables(header_groups=header_groups, **tables)
    # Cover every kind of data: a hidden column, a header group and a quote in a header.
    schedule = next(schedule for schedule in demo.schedules if len(schedule.params) >= 2)
    names = [param.name for param in schedule.params]
    schedule.set_field_hidden(names[-1], True)
    schedule.add_header_group('Group "A"', names[:2])
    schedule.filter_value = "FILTER"
    schedule.itemize = False
    schedule.view_template = "IPS Schedules"
    # Sorting/Grouping, with a quote in the grand total title.
    schedule.set_sorting([{"parameter": names[0], "descending": True, "show_footer": True},
                          {"parameter": names[1], "show_header": True}],
                         show_grand_total=True, grand_total_title='Total "All"')
    schedule.add_comment("Check the generated macro notes.", actor="tester", timestamp="created")
    # And a section on another schedule: a caption with a quote, a hidden column and added columns.
    other = next(other for other in demo.schedules if other is not schedule and other.status == "Ready")
    spare = [param.name for param in demo.params if param.name not in {p.name for p in other.params}][:2]
    section = demo.add_section("Section", spare, caption='Section "B"', hidden_parameter_names=spare[-1:])
    other.apply_section(section)
    assert other.status == "Ready"
    # And a combined parameter column, with a quote in a prefix.
    demo.add_combined_param("TAG", [names[0], {"parameter": names[1], "prefix": '"-', "separator": "/"}])
    status = schedule.status
    schedule.add_columns(["TAG"])
    assert schedule.status == status, "adding the combined column changes nothing else"
    source = generate_schedule_macro_source(demo, namespace="GLoveMacros", sync_path=r'C:\DDM "data"\database.revit-sync.json')
    assert embedded_schedule_data(source) == generate_schedule_data(demo, "the database", saved_at="")
    (tmp_path / "Generated.cs").write_text(source, encoding="utf-8")
    (tmp_path / "ThisApplication.cs").write_text(MACRO_ENTRY_POINT, encoding="utf-8")
    (tmp_path / "Macro.csproj").write_text(MACRO_PROJECT.format(framework=framework, revit=revit), encoding="utf-8")
    module = MacroModule(2025, "Macro", tmp_path, "GLoveMacros")

    succeeded, messages = build_module(module)
    assert succeeded, "\n".join(messages)
    # The build turned on Windows Forms (for the macro's dialog) the way it would in a user's module.
    assert messages == [
        "Turned on Windows Forms in the Macro module, for the schedule macro's dialog "
        "(the original project file is Macro.csproj.bak).",
        "Built the Macro module; its macros are ready in Revit 2025's Macro Manager.",
    ]

    # A broken macro fails, and the messages name the file and line without the folder.
    (tmp_path / "Generated.cs").write_text(source.replace("tx.Commit();", "tx.Commit()"), encoding="utf-8")
    succeeded, messages = build_module(module)
    assert not succeeded
    assert messages[0].startswith("Generated.cs(") and ": error CS" in messages[0]
    assert messages[-1].startswith("The Macro module failed to build")


def test_the_schedules_file_for_the_addin_holds_the_macros_specs():
    from revit_schedule_macro_generator import family_parameter_data, family_schedule_data
    catalog = make_catalog()
    data = generate_schedule_data(catalog, "db.ddm.json", saved_at="2026-11-09 12:00")
    specs, notes = schedule_specs(catalog)
    assert data == {"version": 1, "source": "db.ddm.json", "saved_at": "2026-11-09 12:00",
                    "notes": notes, "schedules": specs,
                    "linker": {"parameter": "IPS_LINKER_ID", "guid": "", "families": {}},
                    "family_parameters": family_parameter_data(catalog),
                    "family_schedules": family_schedule_data(catalog, specs)}
    json.dumps(data)  # it's plain JSON


def test_the_shared_csharp_matches_the_python_constants():
    """The add-in's routine hard-codes what the generator and the database also use."""
    routine = (SHARED_SOURCE_DIR / "ScheduleRoutine.cs").read_text(encoding="utf-8")
    data = (SHARED_SOURCE_DIR / "ScheduleData.cs").read_text(encoding="utf-8")
    assert f'DdmFilterParameter = "{FILTER_PARAMETER}";' in routine
    assert f'DdmModelPrefix = "{MODEL_PREFIX}";' in routine
    assert f'DdmWorkingSuffix = "{WORKING_SUFFIX}";' in routine
    assert f'new Guid("{TRACKING_SCHEMA_GUID}")' in routine
    assert f"public const int Version = {SCHEDULE_DATA_VERSION};" in data


def test_schedule_data_carries_the_linker_families_with_guids(linker_catalog):
    from revit_parameter_manager import LINKER_PARAMETER
    data = generate_schedule_data(linker_catalog, "linker.ddm.json", saved_at="2026-11-17 09:00")
    guid = {param.name: param.guid for param in linker_catalog.params}

    linker = data["linker"]
    assert linker["parameter"] == LINKER_PARAMETER and linker["guid"] == guid[LINKER_PARAMETER]
    assert sorted(linker["families"]) == ["AHU 2D", "AHU 3D", "Odd 2D", "PFD Distribution 2D", "Space 2D"]  # not Plain
    assert linker["families"]["PFD Distribution 2D"]["role"] == "linked"
    assert linker["families"]["AHU 3D"] == {
        "role": "linked", "prefix": "AHU",
        "tag_parameters": [{"name": "Seq", "guid": guid["Seq"]}, {"name": "TAG", "guid": guid["TAG"]}],
    }
    # Linking doesn't touch the schedule specs (or their last-sync records).
    assert data["schedules"] == schedule_specs(linker_catalog)[0]


def test_schedule_data_lists_each_familys_schedules_outside_the_specs(linker_catalog):
    """User, 2026-12-28: the add-in fills a blank schedule name for a family on exactly one schedule."""
    one = linker_catalog.add_schedule("AHUs", family_names=["AHU 2D", "AHU 3D"])
    two = linker_catalog.add_schedule("Everything", family_names=["AHU 2D"])
    data = generate_schedule_data(linker_catalog, saved_at="2026-12-28 09:00")
    assert data["family_schedules"]["AHU 2D"] == [one.guid, two.guid]
    assert data["family_schedules"]["AHU 3D"] == [one.guid]
    assert "Plain" not in data["family_schedules"]
    # Not in the specs, so what was last synced still matches.
    assert data["schedules"] == schedule_specs(linker_catalog)[0]
    assert all("families" not in spec for spec in data["schedules"])


def test_the_linker_never_copies_the_schedule_name(linker_catalog):
    """User, 2026-12-28: data schedules show primaries only, so linked copies don't get the schedule name."""
    from revit_parameter_manager import SCHEDULE_FILTER_PARAM
    if linker_catalog.get_param(SCHEDULE_FILTER_PARAM) is None:
        linker_catalog.add_param(SCHEDULE_FILTER_PARAM, "Text")
    linker_catalog.add_section("Admin", [SCHEDULE_FILTER_PARAM], linker_tag_set=True)
    assert SCHEDULE_FILTER_PARAM not in linker_catalog.linker_tag_parameter_names()
    data = generate_schedule_data(linker_catalog, saved_at="2026-12-28 09:00")
    for family in data["linker"]["families"].values():
        assert SCHEDULE_FILTER_PARAM not in [tag["name"] for tag in family["tag_parameters"]]


def test_number_columns_use_digit_grouping_unless_their_format_says_otherwise():
    catalog = Catalog()
    catalog.add_param("Count", "Number")
    catalog.add_param("Length", "Length", unit_format={"accuracy": 1.0})
    catalog.add_param("Plain", "Length", unit_format={"use_digit_grouping": False})
    catalog.add_param("Tag", "Text")
    schedule = catalog.add_schedule("S", field_names=["Count", "Length", "Plain", "Tag"])
    schedule.set_unit_format_override("Count", {"use_default": True})

    def formats():
        return {column["parameter"]: column.get("format_options") for column in schedule_specs(catalog)[0][0]["columns"]}

    assert formats() == {
        "Count": {"use_default": True},  # asked for the project's settings: left alone
        "Length": {"accuracy": 1.0, "use_digit_grouping": True},
        "Plain": {"use_digit_grouping": False},  # turned off: stays off
        "Tag": None,  # text: no unit format
    }
    schedule.set_unit_format_override("Count", None)
    assert formats()["Count"] == {"use_digit_grouping": True}
    # The database itself is unchanged: the default is applied on the way to Revit.
    assert catalog.get_param("Count").unit_format is None and schedule.unit_format_overrides == {}


def test_no_string_in_the_generated_macro_runs_onto_the_next_line():
    """C# strings can't span lines ("Newline in constant"): the template is a Python string, so a C# "\\n"
    in it must be written "\\\\n" (2026-12-07: the macro's Join("\\n", ...) came out as a real line break)."""
    import re

    source = generate_schedule_macro_source(make_catalog(), source_name='C:\\db "x".ddm.json')
    assert 'string.Join("\\n", DdmDataLines)' in source
    for number, line in enumerate(source.split("\n"), 1):
        code = re.sub(r"'(\\.|[^'\\])'", "", re.sub(r'\\.', "", line))  # escapes and char literals
        if code.strip().startswith("//"):
            continue
        assert code.count('"') % 2 == 0, f"line {number} leaves a string open: {line!r}"


def test_the_macro_reads_the_latest_schedules_file_when_it_runs():
    """Revit can keep running an older build of the macro module, so each run reads the schedules
    file Save writes, and only falls back to the data built in (2026-12-14)."""
    from revit_parameter_manager import Catalog
    path = r"C:\Users\me\Dropbox\IPS\ddm-data\database.schedules.json"
    source = generate_schedule_macro_source(Catalog(), schedule_data_path=path)
    assert 'DdmScheduleDataPath = "C:\\\\Users\\\\me\\\\Dropbox\\\\IPS\\\\ddm-data\\\\database.schedules.json";' in source
    assert "DdmScheduleData.Load(DdmScheduleDataPath)" in source
    assert "new DdmScheduleRoutine(DdmSchedules" not in source
    assert source.count("DdmRoutine().") == 2  # CreateSchedulesFromDatabase, SendSchedulesToDatabase
    # Without a path, only the data built in.
    assert 'DdmScheduleDataPath = "";' in generate_schedule_macro_source(Catalog())


def test_the_macro_says_which_data_and_build_it_used():
    """The build summary ends with where the schedules came from and when the macro was generated, so an
    older macro or data file in use shows (2026-12-14)."""
    from revit_parameter_manager import Catalog
    source = generate_schedule_macro_source(Catalog(), schedule_data_path="database.schedules.json")
    assert "DataLabel = $\"Built from {from}\"" in source
    assert "/*GENERATED_AT*/" not in source
    assert ". Macro generated 20" in source


def test_the_schedules_file_lists_each_familys_parameters_for_the_add_in():
    """User, 2026-12-14: Apply after a save brings the project's families in line with the database."""
    from revit_parameter_manager import NO_FORMULA
    from revit_schedule_macro_generator import family_parameter_data, generate_schedule_data
    catalog = Catalog()
    catalog.add_param("Flow", "Number", group_under="Mechanical - Flow", value="12")
    catalog.add_param("Rows", "Integer", formula="2 + 2", instance_param=False)
    catalog.add_family("AHU", ["Flow", "Rows"])
    catalog.add_family("FCU", ["Rows"])
    catalog.apply_override(("FCU", None), "Rows", formula=NO_FORMULA, value="3")

    data = family_parameter_data(catalog, "C:/db/database.txt")
    assert data["shared_parameter_file"] == "C:/db/database.txt"
    ahu = next(family for family in data["families"] if family["name"] == "AHU")
    flow = next(p for p in ahu["parameters"] if p["name"] == "Flow")
    rows = next(p for p in ahu["parameters"] if p["name"] == "Rows")
    assert flow == {"name": "Flow", "guid": catalog.get_param("Flow").guid, "group": "MechanicalAirflow",
                    "instance": True, "value": "12", "formula": ""}
    assert (rows["formula"], rows["value"], rows["instance"]) == ("2 + 2", "", False)
    fcu = next(family for family in data["families"] if family["name"] == "FCU")
    assert next(p for p in fcu["parameters"] if p["name"] == "Rows")[ "formula"] == ""  # No Formula
    assert next(p for p in fcu["parameters"] if p["name"] == "Rows")["value"] == "3"
    # A common IPS_GROUP_* parameter the catalog doesn't have isn't in the shared parameter file: left out.
    assert "IPS_GROUP_Schedule_Name" not in [p["name"] for p in ahu["parameters"]]
    catalog.add_param("IPS_GROUP_Schedule_Name", "Text")
    ahu = next(f for f in family_parameter_data(catalog)["families"] if f["name"] == "AHU")
    common = next(p for p in ahu["parameters"] if p["name"] == "IPS_GROUP_Schedule_Name")
    assert common["guid"] == catalog.get_param("IPS_GROUP_Schedule_Name").guid
    assert generate_schedule_data(catalog, shared_parameter_file="x.txt")["family_parameters"] == family_parameter_data(catalog, "x.txt")


def test_filters_go_to_revit_on_the_schedules_columns():
    catalog = make_catalog()
    schedule = catalog.schedules[0]
    assert "filters" not in schedule_specs(catalog)[0][0] and "filter_by_sheet" not in schedule_specs(catalog)[0][0]
    schedule.set_filters([{"parameter": "DDM_Notes", "condition": "Contains", "value": "AHU"}], filter_by_sheet=True)
    spec = schedule_specs(catalog)[0][0]
    assert spec["filters"] == [{"parameter": "DDM_Notes", "condition": "Contains", "value": "AHU"}]
    assert spec["filter_by_sheet"] is True
    embedded = embedded_schedule_data(generate_schedule_macro_source(catalog))["schedules"][0]
    assert embedded["filters"] == spec["filters"] and embedded["filter_by_sheet"] is True
