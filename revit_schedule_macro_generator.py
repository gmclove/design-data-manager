"""Generate the Revit schedule macro (C#) from the parameter catalog.

The macro, ``CreateSchedulesFromDatabase``, goes in a Revit application macro module
(see ``revit_macro_module``), in that module's namespace. Each schedule in the
database becomes three Revit schedules:

- ``3D - {name}``: a multi-category schedule of the model elements;
- ``{name} - Working``: a Detail Items schedule with every column showing;
- ``{name}``: a Detail Items schedule with the columns marked hidden hidden.

Each lists only elements whose ``IPS_GROUP_Schedule_Name`` is the schedule's
filter value (its name unless set), is itemized or not as set, and gets the
schedule's view template when it has one.

When it runs, the macro asks (in a Windows Forms dialog) whether to rebuild all
schedules or the ones picked from a list, and whether to override Revit schedules
that already exist. Overriding updates them in place, so the Revit schedules follow
the database and keep their place on sheets; otherwise they're left as they are.

The macro keeps each Revit schedule's UniqueId in the project, against the database
schedule's GUID and which of the three it is. So a schedule renamed in the database
or in Revit is still found. When its name differs from the database's, the macro asks
whether to use the database's name, keep the Revit name, leave the schedule unchanged
or create a new schedule. A Revit schedule not tracked yet is matched by name, then
tracked from then on. The record belongs to one project: a schedule copied to another
project is matched by name there.

The generated file is a fixed routine (the add-in's, from revit-addin/Shared) plus the
schedules data Save writes for the add-in, as JSON text the routine reads with the add-in's
own reader; only the data changes from one database to the next.
"""

import json
from datetime import datetime
from pathlib import Path

from config.app_paths import BUNDLE_DIR
from config.revit_property_pallet_definitions import REVIT_GROUP_TYPE_IDS
from config.revit_unit_format_definitions import get_format_options_definition
from revit_parameter_manager import COMMON_PARAM_NAMES, LINKER_PARAMETER, SCHEDULE_FILTER_PARAM

FILTER_PARAMETER = SCHEDULE_FILTER_PARAM
MODEL_PREFIX = "3D - "
# Namespace when no macro module is chosen; copying the file into a module means changing it.
DEFAULT_NAMESPACE = "RevitMacros"
WORKING_SUFFIX = " - Working"
# Extensible Storage schema of the project's record of its schedules. Never change it: projects
# would lose their record.
TRACKING_SCHEMA_GUID = "b7d4e2a6-5c1f-4f83-9a2e-6d0c8e3f1a57"
# Characters Revit doesn't allow in view names.
INVALID_VIEW_NAME_CHARACTERS = set('\\:{}[]|;<>?`~')


def revit_schedule_names(name):
    """The three Revit schedules made for database schedule ``name``: model, working, finished."""
    return [MODEL_PREFIX + name, name + WORKING_SUFFIX, name]


def sheet_part_letter(number):
    """Sheet part ``number`` (from 1) as a letter: A, B, ... Z, then AA, AB, ..."""
    letters = ""
    while number > 0:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def sheet_part_name(name, number):
    """The Revit schedule for sheet part ``number`` (from 1) of database schedule ``name``:
    ``name (PART A)``, ``name (PART B)``, ... (user, 2026-12-04)."""
    return f"{name} (PART {sheet_part_letter(number)})"


def _csharp_string(value) -> str:
    return json.dumps(str(value), ensure_ascii=True)


# Numbers use digit grouping (1,000) unless a unit format turns it off (user, 2026-12-07).
DEFAULT_DIGIT_GROUPING = True


def column_format_options(schedule, param):
    """The unit format Revit gets for a column: the schedule's or parameter's (``unit_format_for_column``),
    with digit grouping on by default for number columns (those with Revit unit formats) unless the
    format sets it or asks for the project's settings. ``None``: Revit's project settings."""
    options = schedule.unit_format_for_column(param.name)
    if getattr(param, "is_combined", False):
        return options
    if get_format_options_definition(getattr(param, "dtype", None)) is None:
        # Text, Integer, Yes/No: Revit refuses any format for them (user, 2026-12-14).
        return None
    if options is not None and ("use_default" in options or "use_digit_grouping" in options):
        return options
    return dict(options or {}, use_digit_grouping=DEFAULT_DIGIT_GROUPING)


def schedule_specs(catalog):
    """What the macro builds: ``(specs, notes)``.

    A spec is ``{"name", "guid", "filter_value", "itemize", "view_template",
    "columns": [{"parameter", "header", "width_feet", "hidden", "parts"}],
    "header_groups": [{"caption", "parameters"}]}``, plus ``"sorting"`` (``Schedule.sorting_dict``, its
    levels only on these columns) when the schedule is sorted or has grand totals, and ``"sheet_parts"``
    (``[{"name", "columns": [shown columns]}]``) when it's split into sheet parts, and ``"filters"`` (``schedule_filter``
    rules on these columns, after the filter value's own) and ``"filter_by_sheet"`` when it has them. Notes explain
    each database schedule
    left out, and are shown in Revit when the macro runs.
    """
    specs = []
    notes = []
    taken = {}
    for schedule in catalog.schedules:
        name = schedule.name
        bad_characters = sorted(set(name) & INVALID_VIEW_NAME_CHARACTERS)
        if bad_characters:
            notes.append(f"{name}: Revit view names can't contain {' '.join(bad_characters)}; skipped.")
            continue
        clash = next((taken[revit_name] for revit_name in revit_schedule_names(name) if revit_name in taken), None)
        if clash is not None:
            notes.append(f"{name}: its Revit schedule names clash with schedule '{clash}'; skipped.")
            continue

        columns = [
            {
                "parameter": param.name,
                "header": param.header_text or param.name,
                "width_feet": param.grid_column_width / 12,
                "hidden": param.name in schedule.hidden_field_names,
                # A combined parameter's parts; none for a parameter.
                "parts": [dict(part) for part in param.parts] if getattr(param, "is_combined", False) else [],
                **(
                    {"format_options": column_format_options(schedule, param)}
                    if column_format_options(schedule, param) is not None else {}
                ),
            }
            for param in schedule.params
            if schedule.field_names is not None or param.name not in COMMON_PARAM_NAMES
        ]
        if not columns:
            notes.append(f"{name}: no columns; skipped.")
            continue

        # Sheet parts: extra finished schedules, each showing its own columns and the repeated ones.
        sheet_parts = [
            {"name": sheet_part_name(name, number), "columns": part["columns"]}
            for number, part in enumerate(schedule.sheet_parts(
                [(column["parameter"], column["width_feet"] * 12) for column in columns if not column["hidden"]]
            ), 1)
        ]
        clash = next((taken[part["name"]] for part in sheet_parts if part["name"] in taken), None)
        if clash is not None:
            notes.append(f"{name}: its sheet part names clash with schedule '{clash}'; skipped.")
            continue
        for revit_name in revit_schedule_names(name) + [part["name"] for part in sheet_parts]:
            taken[revit_name] = name
        # Sort levels on the columns Revit gets (not on a combined parameter, which Revit can't sort by).
        sortable = {column["parameter"] for column in columns if not column["parts"]}
        sorting = schedule.sorting_dict()
        sorting["sort_group_fields"] = [
            field for field in sorting["sort_group_fields"] if field["parameter"] in sortable
        ]
        # Innermost (narrowest) groups first: Revit groups headers that are already grouped.
        header_groups = sorted(schedule.header_groups, key=lambda group: len(group["parameter_names"]))
        spec = {
            "name": name,
            "guid": schedule.guid,
            "filter_value": schedule.resolved_filter_value,
            "itemize": schedule.itemize,
            "view_template": schedule.view_template or "",
            "columns": columns,
            "header_groups": [
                {"caption": group["caption"], "parameters": list(group["parameter_names"])}
                for group in header_groups
            ],
        }
        comments = [
            {"id": comment["id"], "text": comment["text"]}
            for comment in schedule.active_comments()
        ]
        if comments:
            spec["comments"] = comments
        if sheet_parts:
            spec["sheet_parts"] = sheet_parts
        # Only a sorted schedule has "sorting", as the add-in writes it, so specs compare the same.
        if sorting["sort_group_fields"] or sorting["show_grand_total"]:
            spec["sorting"] = sorting
        # Likewise filters: only when it has its own rules (on columns Revit gets) or filters by sheet.
        filters = [dict(rule) for rule in schedule.filters if rule["parameter"] in sortable]
        if filters:
            spec["filters"] = filters
        if schedule.filter_by_sheet:
            spec["filter_by_sheet"] = True
        specs.append(spec)
    return specs, notes


def generate_schedule_macro_source(catalog, source_name="the database", namespace=DEFAULT_NAMESPACE,
                                   sync_path="", schedule_data_path="") -> str:
    """The C# source of the ``CreateSchedulesFromDatabase`` macro for ``catalog``,
    in ``namespace`` (the macro module's). ``SendSchedulesToDatabase`` writes to ``sync_path``.

    The macro carries the same schedules data Save writes for the add-in
    (``generate_schedule_data``), as JSON text, and reads it with the add-in's own reader
    (``DdmScheduleData.Parse``); so the two always build the same schedules (2026-12-07: the macro
    used to get its own C# copy, which had fallen behind and dropped unit formats).

    When it runs, the macro reads ``schedule_data_path`` (the schedules file Save writes) if it can,
    and falls back to the data inside it (2026-12-14). Revit can keep running a macro module built
    earlier, so baked-in data alone could miss the latest header groups and widths.
    """
    data = generate_schedule_data(catalog, source_name, saved_at="")
    lines = json.dumps(data, indent=1, ensure_ascii=True).split("\n")
    return (
        _macro_template()
        .replace("/*SOURCE*/", source_name.replace("\n", " "))
        .replace("/*NAMESPACE*/", namespace)
        .replace("/*SYNC_PATH*/", _csharp_string(sync_path))
        .replace("/*SCHEDULE_DATA_PATH*/", _csharp_string(str(schedule_data_path or "")))
        .replace("/*GENERATED_AT*/", datetime.now().strftime("%Y-%m-%d %H:%M"))
        .replace("            /*DATA*/\n", "".join(f"            {_csharp_string(line)},\n" for line in lines))
    )


def embedded_schedule_data(source):
    """The schedules data inside a generated macro's source, as ``generate_schedule_data`` made it."""
    block = source.split("DdmDataLines =\n        {\n", 1)[1].split("\n        };", 1)[0]
    return json.loads("\n".join(json.loads(line.strip().rstrip(",")) for line in block.split("\n")))


# The version of the schedules file; the add-in's DdmScheduleData.Version must match.
SCHEDULE_DATA_VERSION = 1


def linker_data(catalog):
    """What the add-in's Linker buttons need: the Linker ID parameter and, for each family that has
    it, its role ("primary" holds the design data, "linked" is a tag-only copy), the prefix for new
    IDs and the tag parameters to copy, with GUIDs so renamed parameters still match in Revit."""
    def guid(name):
        param = catalog.get_param(name)
        return (param.guid or "") if param is not None else ""

    return {
        "parameter": LINKER_PARAMETER,
        "guid": guid(LINKER_PARAMETER),
        "families": {
            name: {
                "role": info["role"],
                "prefix": info["prefix"],
                "tag_parameters": [{"name": tag, "guid": guid(tag)} for tag in info["tag_parameters"]],
            }
            for name, info in sorted(catalog.linker_families().items())
        },
    }


def generate_schedule_data(catalog, source_name="the database", saved_at=None, shared_parameter_file=""):
    """The schedules file the Revit add-in builds from, as a dict (written as JSON by Save):
    ``{"version", "source", "saved_at", "notes", "schedules": [<schedule_specs spec>], "linker",
    "family_parameters", "family_schedules"}``. ``linker`` (see ``linker_data``), ``family_parameters`` (see
    ``family_parameter_data``) and ``family_schedules`` (see ``family_schedule_data``) are optional: older add-ins
    ignore them."""
    specs, notes = schedule_specs(catalog)
    if saved_at is None:
        saved_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    return {"version": SCHEDULE_DATA_VERSION, "source": source_name, "saved_at": saved_at,
            "notes": notes, "schedules": specs, "linker": linker_data(catalog),
            "family_parameters": family_parameter_data(catalog, shared_parameter_file),
            "family_schedules": family_schedule_data(catalog, specs)}


def family_schedule_data(catalog, specs):
    """``{family name: [schedule GUID, ...]}`` for the schedules the macro builds (``specs``), in schedule order."""
    built = {spec["guid"] for spec in specs}
    found = {}
    for schedule in catalog.schedules:
        if schedule.guid not in built:
            continue
        for fam in schedule.fams:
            found.setdefault(fam.name, [])
            if schedule.guid not in found[fam.name]:
                found[fam.name].append(schedule.guid)
    return dict(sorted(found.items()))


def family_parameter_data(catalog, shared_parameter_file=""):
    """What the add-in needs to bring families in a project in line with the database (user, 2026-12-14):
    the shared parameter file Save writes, and for each family its parameters as the family itself should
    have them, after its own overrides::

        {"shared_parameter_file": path,
         "families": [{"name", "parameters": [{"name", "guid", "group", "instance", "value", "formula"}]}]}

    ``group`` is the Revit GroupTypeId property name (``""`` for Other). ``formula`` is ``""`` for none, and
    ``value`` is ``""`` for none or when a formula sets it. Families and parameters are sorted, so the
    add-in can compare a family's entry with the one it last applied, as text."""
    families = []
    for fam in sorted(catalog.families, key=lambda fam: fam.name):
        parameters = []
        for param in sorted(fam.resolved_params(), key=lambda param: param.name):
            if getattr(param, "is_combined", False):
                continue
            # The catalog's parameter holds the GUID the shared parameter file has. One the catalog doesn't
            # have (a common IPS_GROUP_* template in a database without it) isn't in that file: left out.
            source = catalog.get_param(param.name)
            if source is None:
                continue
            formula = (param.formula or "").strip()
            value = "" if formula or param.value is None else str(param.value)
            parameters.append({
                "name": param.name,
                "guid": source.guid or "",
                "group": REVIT_GROUP_TYPE_IDS.get((param.group_under or "").strip(), ""),
                "instance": bool(param.instance_param),
                "value": value,
                "formula": formula,
            })
        families.append({"name": fam.name, "parameters": parameters})
    return {"shared_parameter_file": str(shared_parameter_file or ""), "families": families}


# A project snapshot (the add-in's Sync with DDM button, or the SendSchedulesToDatabase macro), read by
# revit_sync (the database's schedules) and revit_project_schedules (the project's other schedules):
# {"version", "project", "sent_at", "sent_by", "review", "schedules": [<the database's, per role>], "unlinked",
#  "schedule_name_values", "synced", "timing", "slowest_schedules": [{"name", "kind", "ms"}],
#  "other_schedules": [{"name", "category", "itemize", "sorting", "filters", "filter_by_sheet",
#                       "filter_value", "view_template",
#                       "columns": [{"parameter", "guid", "heading", "width_feet", "hidden", "format_options"?}],
#                       "header_groups"}],
#  "other_schedules_sent_at"}
# "filters" are schedule_filter rules but the filter value's own (2026-12-22; before, words); the database's
# schedules send them too. The elements a schedule lists ("families", "schedule_name_values") are no longer read
# (2026-12-22: slow); older files have them.
# The other schedules are described only when asked for (slow); otherwise the project's last ones are kept, with
# "other_schedules_sent_at" saying when they were sent.
# The latest send is <database>.revit-sync.json; each project's own copy is revit-sync/<project>.json.


# Header line that marks a file as generated, so an older copy can be found and replaced.
GENERATED_HEADER = "// Generated by Design Data Manager"
# Earlier versions of the generator started their files with this.
_OLD_GENERATED_HEADERS = ("// Generated by Revit Parameter Manager",)
MACRO_FILE_NAME = "CreateSchedulesFromDatabase.cs"


def install_macro(source, module_dir):
    """Write the macro into a Revit macro module's source folder.

    Any other generated macro file there is removed: two copies would define
    ``CreateSchedulesFromDatabase`` twice and the module wouldn't build. Returns
    ``(path, removed_paths)``, or ``(None, [])`` when the folder doesn't exist.
    """
    module_dir = Path(module_dir)
    if not module_dir.is_dir():
        return None, []
    target = module_dir / MACRO_FILE_NAME
    removed = []
    for path in sorted(module_dir.glob("*.cs")):
        if path.name == target.name:
            continue
        with path.open(encoding="utf-8-sig", errors="replace") as handle:
            first_line = handle.readline()
        if first_line.startswith((GENERATED_HEADER,) + _OLD_GENERATED_HEADERS):
            path.unlink()
            removed.append(path)
    target.write_text(source, encoding="utf-8")
    return target, removed


# The routine the macro runs is shared with the Revit add-in, as C# files in revit-addin/Shared
# (bundled into the .exe). The macro wraps it: ThisApplication holds the database's schedules and
# its public methods, the ones Macro Manager lists, run the routine.
SHARED_SOURCE_DIR = BUNDLE_DIR / "revit-addin" / "Shared"
SHARED_SOURCE_FILES = ("ScheduleData.cs", "ScheduleRoutine.cs")


def _shared_source():
    """The shared C# files as ``(usings, bodies)``: their ``using`` lines, merged, and the rest."""
    usings, bodies = [], []
    for name in SHARED_SOURCE_FILES:
        lines = (SHARED_SOURCE_DIR / name).read_text(encoding="utf-8-sig").replace("\r\n", "\n").split("\n")
        for line in lines:
            if line.startswith("using ") and line not in usings:
                usings.append(line)
        bodies.append("\n".join(line for line in lines if not line.startswith(("using ", "//"))).strip("\n"))
    return usings, bodies


def _macro_template():
    usings, bodies = _shared_source()
    return (
        GENERATED_HEADER + """ from /*SOURCE*/. Saving the database rewrites this file;
// don't edit it by hand. Build its macro module in the Macro Manager, then run
// CreateSchedulesFromDatabase (or SendSchedulesToDatabase). The routine itself is the Revit add-in's
// (revit-addin/Shared in the Design Data Manager), copied in below.
""" + "\n".join(usings) + """

namespace /*NAMESPACE*/
{
    using DesignDataManager.Schedules;

    public partial class ThisApplication
    {
        // The database's schedules, and the notes on those left out: the schedules file Save writes
        // for the add-in, as JSON text, read by the add-in's own reader.
        private static readonly string[] DdmDataLines =
        {
            /*DATA*/
        };

        // The schedules file Save writes. Each run reads it, so the latest save is built even when
        // Revit still runs an older build of this module; the data above is the fallback.
        private const string DdmScheduleDataPath = /*SCHEDULE_DATA_PATH*/;

        private static DdmScheduleRoutine DdmRoutine()
        {
            DdmScheduleData? data = null;
            try
            {
                if (DdmScheduleDataPath.Length > 0 && File.Exists(DdmScheduleDataPath))
                {
                    data = DdmScheduleData.Load(DdmScheduleDataPath);
                }
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException
                || ex is InvalidDataException || ex is JsonException)
            {
                data = null;  // mid-write, unreadable or another version: use the data built in
            }
            string from = data == null ? "the data built into this macro" : DdmScheduleDataPath;
            data ??= DdmScheduleData.Parse(string.Join("\\n", DdmDataLines));
            return new DdmScheduleRoutine(data.Schedules, data.Notes, data.Linker, data.FamilySchedules)
            {
                DataLabel = $"Built from {from}"
                    + (data.SavedAt.Length > 0 ? $", saved {data.SavedAt}" : "")
                    + ". Macro generated /*GENERATED_AT*/.",
            };
        }

        // Where SendSchedulesToDatabase writes, for the Design Data Manager's Review Revit Changes.
        private const string DdmSyncPath = /*SYNC_PATH*/;

        /// <summary>
        /// Create or update three Revit schedules for each database schedule chosen: a
        /// multi-category model schedule ("3D - name"), a Detail Items working schedule showing
        /// every column ("name - Working") and a Detail Items schedule with hidden columns hidden
        /// ("name").
        /// </summary>
        public void CreateSchedulesFromDatabase()
        {
            DdmRoutine().CreateSchedules(ActiveUIDocument?.Document, MainWindowHandle);
        }

        /// <summary>
        /// Send this project's schedules to the Design Data Manager (Sync with Revit): the database's
        /// schedules, to review changes, and, if chosen (slow), the project's other schedules, to import and to
        /// learn typical column widths. Changes nothing in Revit. The add-in's Sync with DDM button does the same.
        /// </summary>
        public void SendSchedulesToDatabase()
        {
            DdmRoutine().AskAndSendSchedules(ActiveUIDocument?.Document, DdmSyncPath);
        }
    }
}

""" + "\n\n".join(bodies) + "\n"
    )
