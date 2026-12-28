"""Convert between the parameter ``Catalog`` and the GUI's flat tables.

The tables are the readable CSV format and what the Revit exporters consume:
parameters, families, family-parameter links, schedule entries (one row per
family and parameter in a schedule) and schedule header groups.

``catalog_from_tables`` builds a catalog from tables that may contain problems
(unknown links, invalid widths, duplicate names, ...). The catalog can't hold
invalid data, so each problem is fixed or skipped and reported in the returned
list of issues. ``tables_from_catalog`` goes the other way and never fails.
"""

import json
import math

import pandas as pd

from config.revit_dtype_definitions import get_dtype_row
from config.revit_family_category_definitions import get_family_category_row
from revit_parameter_manager import (
    CODE_LABELS, CODED_KINDS, COMMON_PARAM_NAMES, NO_FORMULA, PARAM_NAME_TERMS, Catalog, Param, ScheduleSection,
)
from revit_shared_parameter_export import parameter_guid

DEFAULT_GRID_COLUMN_WIDTH_IN = 1.0

PARAM_COLUMNS = [
    "name", "header_text", "grid_column_width", "unit_format", "dtype", "group_under", "formula",
    "instance_param", "default_value", "status", "validation_message", "guid",
]
# Recorded name terms; blank on parameters without them. Saved, but not columns of the main table.
PARAM_TERM_COLUMNS = [term for term, _label in PARAM_NAME_TERMS]
FAMILY_COLUMNS = [
    "name", "client", "client_code", "country", "country_code", "category", "category_code",
    "category_1", "category_1_code", "category_2", "category_2_code", "description",
    "status", "validation_message",
]
# A link row also carries the family's own Default Value, Formula, Group Under and Instance or
# Type for that parameter; blank uses the parameter's.
LINK_COLUMNS = ["family_name", "parameter_name", "default_value", "formula", "group_under", "instance_param"]
# Link columns and the family override each one holds.
LINK_OVERRIDE_COLUMNS = {
    "default_value": "value", "formula": "formula", "group_under": "group_under", "instance_param": "instance_param",
}
ENTRY_COLUMNS = [
    "family_name", "group_name", "parameter_name", "header_text_override",
    "grid_column_width_override", "unit_format_override", "hidden", "override_entry", "schedule_filter", "itemize", "sorting",
    "schedule_filters", "view_template", "schedule_guid", "status", "validation_message",
]
CSV_COLUMNS = [
    "record_type",     "name", "guid", "header_text", "grid_column_width", "unit_format", "dtype", "group_under",
    "formula", "instance_param", "default_value", "status", "validation_message", "client", "client_code",
    "country", "country_code", "category", "category_code", "category_1", "category_1_code", "category_2",
    "category_2_code", "description", "family_name", "parameter_name", "group_name",
    "header_text_override", "grid_column_width_override", "unit_format_override", "hidden", "override_entry",
    "schedule_filter", "itemize", "sorting", "schedule_filters", "view_template", "schedule_guid", "caption",
    "parameter_names", "top_row", "bottom_row", "hidden_parameter_names", "parts", "header_groups",
    "linker_tag_set", "linker_role_setting", "section_header_texts", "section_caption",
] + PARAM_TERM_COLUMNS
_CSV_RECORD_TYPES = {
    "parameter": "params",
    "family": "families",
    "link": "links",
    "schedule_column": "columns",
    "schedule_entry": "entries",
    "schedule_section": "sections",
    "section_use": "section_uses",
    "combined_param": "combined_params",
}
_TRUE_TEXT = {"true", "1", "yes", "y", "instance"}
_FALSE_TEXT = {"false", "0", "no", "n", "type"}


def text(value):
    """``value`` as stripped text; ``None`` and NaN become ``""``."""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _raw_text(value):
    """``value`` as text with its spaces kept; ``None`` and NaN become ``""``."""
    return str(value) if text(value) else ""


def parse_bool(value):
    """Parse a true/false cell. Raises ``ValueError`` for anything else."""
    if isinstance(value, bool):
        return value
    normalized = text(value).lower()
    if normalized in _TRUE_TEXT:
        return True
    if normalized in _FALSE_TEXT:
        return False
    raise ValueError("Instance or Type must be Instance or Type (or true / false).")


def parse_width(value):
    """Parse a grid column width in inches; blank means the default."""
    if not text(value):
        return DEFAULT_GRID_COLUMN_WIDTH_IN
    return Param._coerce_grid_column_width(value)


def _rows(frame):
    if frame is None:
        return []
    return frame.to_dict(orient="records")


def _read_unit_format(value, label, issues):
    if not text(value):
        return None
    try:
        options = json.loads(text(value))
        return Param._coerce_unit_format(options)
    except (ValueError, json.JSONDecodeError) as exc:
        issues.append(f"{label}: unit format is invalid ({exc}); ignored.")
        return None


# --- tables -> catalog --------------------------------------------------------

def catalog_from_tables(params=None, families=None, links=None, entries=None, header_groups=None,
                        columns=None, sections=None, section_uses=None, combined_params=None):
    """Build a ``Catalog`` from table rows. Returns ``(catalog, issues)``.

    ``params``, ``families``, ``links`` and ``entries`` are DataFrames (or
    ``None``); ``header_groups`` maps schedule name to a list of group dicts.
    """
    catalog = Catalog()
    issues = []
    _load_params(catalog, _rows(params), issues)
    _load_families(catalog, _rows(families), _rows(links), issues)
    # Before sections and schedules, which list them as columns.
    _load_combined_params(catalog, _rows(combined_params), issues)
    _load_sections(catalog, _rows(sections), issues)
    # Column rows first: they set each schedule's column order.
    _load_schedules(catalog, _rows(columns) + _rows(entries), header_groups or {}, issues)
    _load_section_uses(catalog, _rows(section_uses), issues)
    # A schedule's own captions for section header groups, now its sections are known.
    for schedule in catalog.schedules:
        for group in [group for group in schedule.header_groups if group.get("section_caption")]:
            try:
                schedule.set_section_group_caption(group["parameter_names"], group["caption"])
            except ValueError as exc:
                issues.append(f"Schedule '{schedule.name}', header group '{group['caption']}': {exc}")
    # A Type parameter's value is the family type's (user, 2026-12-28), as when a saved database loads.
    catalog.move_type_values_to_families()
    return catalog, issues


def _json_names(value, label):
    try:
        names = json.loads(text(value) or "[]")
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid parameter list in {label}.") from exc
    if not isinstance(names, list):
        raise ValueError(f"The parameter list in {label} must be a JSON list.")
    return names


def _load_combined_params(catalog, rows, issues):
    for row in rows:
        name = text(row.get("name"))
        try:
            parts = json.loads(text(row.get("parts")) or "[]")
            if not isinstance(parts, list):
                raise ValueError("Its parts must be a JSON list.")
            catalog.add_combined_param(
                name, parts, header_text=text(row.get("header_text")) or None,
                grid_column_width=parse_width(row.get("grid_column_width")), guid=text(row.get("guid")) or None,
            )
        except (ValueError, json.JSONDecodeError) as exc:
            issues.append(f"Combined parameter '{name}': {exc} Skipped.")


def _load_sections(catalog, rows, issues):
    for row in rows:
        name = text(row.get("name"))
        try:
            ScheduleSection(
                name,
                _json_names(row.get("parameter_names"), f"section '{name}'"),
                caption=text(row.get("caption")) or None,
                hidden_parameter_names=_json_names(row.get("hidden_parameter_names"), f"section '{name}'"),
                guid=text(row.get("guid")) or None,
                catalog=catalog,
                header_groups=_json_names(row.get("header_groups"), f"section '{name}'"),
                linker_tag_set=bool(text(row.get("linker_tag_set"))) and parse_bool(row.get("linker_tag_set")),
                header_texts=json.loads(text(row.get("section_header_texts")) or "{}"),
            )
        except ValueError as exc:
            issues.append(f"Section '{name}': {exc} Skipped.")
    # After all are loaded: a section can include one listed later, and skipping one can break another.
    changed = True
    while changed:
        changed = False
        for section in list(catalog.sections):
            try:
                catalog._check_section_definition(section)
            except ValueError as exc:
                issues.append(f"Section '{section.name}': {exc} Skipped.")
                catalog.sections.remove(section)
                changed = True


def _load_section_uses(catalog, rows, issues):
    for row in rows:
        schedule_name = text(row.get("group_name"))
        schedule = catalog.get_schedule(schedule_name)
        section = catalog.get_section_by_guid(text(row.get("guid")))
        if schedule is None or section is None:
            issues.append(f"Schedule '{schedule_name}' uses a section that isn't in the database; skipped.")
            continue
        schedule.section_uses.append({
            "section_guid": section.guid,
            "excluded": _json_names(row.get("parameter_names"), f"schedule '{schedule_name}'"),
        })
        schedule.validate()


def _load_params(catalog, rows, issues):
    for number, row in enumerate(rows, start=1):
        name = text(row.get("name"))
        if not name:
            issues.append(f"Parameter row {number} has no name; skipped.")
            continue
        if catalog.get_param(name) is not None:
            issues.append(f"Duplicate parameter '{name}'; kept the first.")
            continue

        dtype = text(row.get("dtype"))
        if get_dtype_row(dtype) is None:
            issues.append(f"Parameter '{name}' has unknown data type '{dtype}'; loaded as Text.")
            dtype = "Text"
        try:
            instance_param = parse_bool(row.get("instance_param", True))
        except ValueError:
            issues.append(f"Parameter '{name}': Instance or Type must be Instance or Type; loaded as Instance.")
            instance_param = True
        try:
            width = parse_width(row.get("grid_column_width"))
        except ValueError as exc:
            issues.append(f"Parameter '{name}': {exc} Loaded as {DEFAULT_GRID_COLUMN_WIDTH_IN:g}.")
            width = DEFAULT_GRID_COLUMN_WIDTH_IN
        header_text = text(row.get("header_text"))
        value = text(row.get("default_value", row.get("value")))
        unit_format = _read_unit_format(row.get("unit_format"), f"Parameter '{name}'", issues)

        param = catalog.add_param(
            name,
            dtype,
            guid=parameter_guid(name, row.get("guid")),
            group_under=text(row.get("group_under")) or None,
            value=value or None,
            formula=text(row.get("formula")) or None,
            instance_param=instance_param,
            header_text=None if header_text == name else header_text or None,
            grid_column_width=width,
            unit_format=unit_format,
        )
        param.load_name_terms({term: _raw_text(row[term]) for term in PARAM_TERM_COLUMNS if term in row})


def _load_families(catalog, family_rows, link_rows, issues):
    for number, row in enumerate(family_rows, start=1):
        name = text(row.get("name"))
        if not name:
            issues.append(f"Family row {number} has no name; skipped.")
            continue
        if catalog.get_family(name) is not None:
            issues.append(f"Duplicate family '{name}'; kept the first.")
            continue
        category = text(row.get("category")) or None
        if category is not None and get_family_category_row(category) is None:
            issues.append(f"Family '{name}' has unknown category '{category}'; category cleared.")
            category = None
        _load_codes(catalog, name, row, issues)
        catalog.add_family(
            name,
            client=text(row.get("client")) or None,
            country=text(row.get("country")) or None,
            category_1=text(row.get("category_1")) or None,
            category_2=text(row.get("category_2")) or None,
            description=text(row.get("description")) or None,
            category=category,
            linker_role=text(row.get("linker_role_setting")).lower() or None,
        )

    seen = set()
    for row in link_rows:
        family_name = text(row.get("family_name"))
        param_name = text(row.get("parameter_name"))
        if not family_name or not param_name:
            continue
        if (family_name, param_name) in seen:
            issues.append(f"Duplicate link '{family_name}' -> '{param_name}'; kept one.")
            continue
        seen.add((family_name, param_name))
        fam = catalog.get_family(family_name)
        param = catalog.get_param(param_name)
        if fam is None:
            issues.append(f"Link to unknown family '{family_name}' ('{param_name}'); skipped.")
            continue
        if param is None:
            issues.append(f"Family '{family_name}' links unknown parameter '{param_name}'; skipped.")
            continue
        fam.add_param(param)
        overrides = {
            attribute: text(row.get(column)) for column, attribute in LINK_OVERRIDE_COLUMNS.items()
            if text(row.get(column))
        }
        if "instance_param" in overrides:
            overrides["instance_param"] = parse_bool(overrides["instance_param"])
        if overrides:
            try:
                fam.override_param(param_name, **overrides)
            except ValueError as exc:
                issues.append(f"Family '{family_name}': its '{param_name}' overrides not loaded: {exc}")
    for fam in catalog.families:
        fam.validate()


def _load_codes(catalog, family_name, row, issues):
    """Codes sit on each family row; the first family to give a client (country, category, ...) a
    code sets it."""
    for kind in CODED_KINDS:
        name = text(row.get(kind))
        code = text(row.get(f"{kind}_code"))
        if not name or not code:
            continue
        current = catalog.code(kind, name)
        if current and current != code:
            issues.append(
                f"Family '{family_name}' gives {CODE_LABELS[kind].lower()} '{name}' code '{code}', "
                f"but it already has '{current}'; kept '{current}'."
            )
            continue
        try:
            catalog.set_code(kind, name, code)
        except ValueError as exc:
            issues.append(f"Family '{family_name}': {exc} Code not loaded.")


def _load_schedules(catalog, entry_rows, header_groups, issues):
    schedules = {}
    for row in entry_rows:
        schedule_name = text(row.get("group_name"))
        family_name = text(row.get("family_name"))
        param_name = text(row.get("parameter_name"))
        if not schedule_name:
            continue
        entry = schedules.setdefault(schedule_name, {
            # Fields keep the order they first appear in: the schedule's column order.
            "families": [], "fields": {}, "headers": {}, "widths": {}, "unit_formats": {}, "values": [], "hidden": set(),
            "filter": "", "itemize": True, "view_template": "", "guid": "", "sorting": None, "filters": None,
        })
        # Schedule-wide settings repeat on every row of the schedule; the first one given wins.
        if not entry["filter"]:
            entry["filter"] = text(row.get("schedule_filter"))
        if not entry["view_template"]:
            entry["view_template"] = text(row.get("view_template"))
        if not entry["guid"]:
            entry["guid"] = text(row.get("schedule_guid"))
        if text(row.get("itemize")):
            try:
                entry["itemize"] = entry["itemize"] and parse_bool(row.get("itemize"))
            except ValueError:
                issues.append(f"Schedule '{schedule_name}': Itemize must be true or false; itemized.")
        if entry["sorting"] is None and text(row.get("sorting")):
            try:
                entry["sorting"] = json.loads(text(row.get("sorting")))
                if not isinstance(entry["sorting"], dict):
                    raise ValueError
            except ValueError:
                entry["sorting"] = {}
                issues.append(f"Schedule '{schedule_name}': Sorting/Grouping isn't readable; not sorted.")
        if entry["filters"] is None and text(row.get("schedule_filters")):
            try:
                entry["filters"] = json.loads(text(row.get("schedule_filters")))
                if not isinstance(entry["filters"], dict):
                    raise ValueError
            except ValueError:
                entry["filters"] = {}
                issues.append(f"Schedule '{schedule_name}': Filter isn't readable; only the filter value filters it.")
        # A row without a family is a schedule column on its own (a schedule can stand alone).
        if family_name:
            fam = catalog.get_family(family_name)
            if fam is None:
                issues.append(f"Schedule '{schedule_name}' uses unknown family '{family_name}'; skipped.")
                continue
            if family_name not in entry["families"]:
                entry["families"].append(family_name)
        if not param_name:
            continue
        if catalog.get_column(param_name) is None and param_name not in COMMON_PARAM_NAMES:
            issues.append(f"Schedule '{schedule_name}' uses unknown parameter '{param_name}'; skipped.")
            continue
        entry["fields"][param_name] = None

        header_text = text(row.get("header_text_override"))
        if header_text:
            entry["headers"].setdefault(param_name, header_text)
        width = text(row.get("grid_column_width_override"))
        if width:
            try:
                entry["widths"].setdefault(param_name, Param._coerce_grid_column_width(width))
            except ValueError as exc:
                issues.append(f"Schedule '{schedule_name}', '{param_name}': {exc} Override skipped.")
        unit_format = _read_unit_format(
            row.get("unit_format_override"), f"Schedule '{schedule_name}', '{param_name}'", issues
        )
        if unit_format is not None:
            entry["unit_formats"].setdefault(param_name, unit_format)
        try:
            if text(row.get("hidden")) and parse_bool(row.get("hidden")):
                entry["hidden"].add(param_name)
        except ValueError:
            issues.append(f"Schedule '{schedule_name}', '{param_name}': Hidden must be true or false; shown.")
        value = text(row.get("override_entry"))
        if value:
            entry["values"].append((family_name, param_name, value))

    for schedule_name, entry in schedules.items():
        schedule = catalog.add_schedule(
            schedule_name,
            entry["families"],
            field_names=list(entry["fields"]),
            header_text_overrides=entry["headers"],
            grid_column_width_overrides=entry["widths"],
            unit_format_overrides=entry["unit_formats"],
            hidden_field_names=entry["hidden"],
            filter_value=entry["filter"] or None,
            itemize=entry["itemize"],
            view_template=entry["view_template"] or None,
            guid=entry["guid"] or None,
        )
        sorting = entry["sorting"] or {}
        if sorting:
            try:
                schedule.set_sorting(
                    sorting.get("sort_group_fields", []),
                    sorting.get("show_grand_total", False),
                    sorting.get("show_grand_total_title", True),
                    sorting.get("show_grand_total_count", True),
                    sorting.get("grand_total_title"),
                )
            except (ValueError, TypeError) as exc:
                issues.append(f"Schedule '{schedule_name}': Sorting/Grouping: {exc} Not sorted.")
        filters = entry["filters"] or {}
        if filters:
            try:
                schedule.set_filters(filters.get("filters") or [], filters.get("filter_by_sheet", False))
            except (ValueError, TypeError) as exc:
                issues.append(f"Schedule '{schedule_name}': Filter: {exc} Only the filter value filters it.")
        for family_name, param_name, value in entry["values"]:
            fam = catalog.get_family(family_name)
            if param_name not in {param.name for param in fam.params}:
                issues.append(
                    f"Schedule '{schedule_name}' overrides '{param_name}' on family '{family_name}', "
                    "which doesn't have it; skipped."
                )
                continue
            schedule.override_family_param(family_name, param_name, value=value)

    for schedule_name, groups in header_groups.items():
        schedule = catalog.get_schedule(schedule_name)
        for group in groups:
            caption = group.get("caption", "")
            if schedule is None:
                issues.append(f"Header group '{caption}' is for unknown schedule '{schedule_name}'; skipped.")
                continue
            try:
                schedule.add_header_group(
                    caption,
                    group.get("parameter_names", []),
                    top_row=group.get("top_row", 0),
                    bottom_row=group.get("bottom_row", group.get("top_row", 0)),
                    section_guid=group.get("section_guid"),
                    section_caption=group.get("section_caption"),
                )
            except ValueError as exc:
                issues.append(f"Schedule '{schedule_name}', header group '{caption}': {exc} Skipped.")


# --- catalog -> tables --------------------------------------------------------

def _blank(value):
    return "" if value is None else value


def params_table(catalog):
    return pd.DataFrame(
        [
            {
                "name": param.name,
                "header_text": param.header_text,
                "grid_column_width": param.grid_column_width,
                "unit_format": "" if param.unit_format is None else json.dumps(param.unit_format, sort_keys=True),
                "dtype": param.dtype,
                "group_under": _blank(param.group_under),
                "formula": _blank(param.formula),
                "instance_param": bool(param.instance_param),
                "default_value": _blank(param.value),
                "status": param.status,
                "validation_message": param.validation_message,
                "guid": param.guid,
                **{term: param.name_terms[term] if param.has_name_terms else "" for term in PARAM_TERM_COLUMNS},
            }
            for param in catalog.params
        ],
        columns=PARAM_COLUMNS + PARAM_TERM_COLUMNS,
    )


def families_table(catalog):
    return pd.DataFrame(
        [
            {
                "name": _blank(fam.name),
                "client": _blank(fam.client),
                "client_code": fam.client_code,
                "country": _blank(fam.country),
                "country_code": fam.country_code,
                "category": _blank(fam.category),
                "category_code": fam.category_code,
                "category_1": _blank(fam.category_1),
                "category_1_code": fam.category_1_code,
                "category_2": _blank(fam.category_2),
                "category_2_code": fam.category_2_code,
                "description": _blank(fam.description),
                "status": fam.status,
                "validation_message": fam.validation_message,
            }
            for fam in catalog.families
        ],
        columns=FAMILY_COLUMNS,
    )


def links_table(catalog):
    rows = []
    for fam in catalog.families:
        for param in fam.custom_params:
            overrides = fam.overrides.get(param.name, {})
            row = {"family_name": fam.name, "parameter_name": param.name}
            for column, attribute in LINK_OVERRIDE_COLUMNS.items():
                value = overrides.get(attribute)
                if attribute == "formula" and value == "":
                    value = NO_FORMULA  # "no formula", not "use the default"
                row[column] = "" if value is None else value
            rows.append(row)
    return pd.DataFrame(rows, columns=LINK_COLUMNS)


def sorting_text(schedule):
    """The schedule's Sorting/Grouping (but Itemize) as JSON for its table rows; blank when it has none."""
    data = schedule.sorting_dict()
    if not data["sort_group_fields"] and not data["show_grand_total"]:
        return ""
    return json.dumps(data, sort_keys=True)


def filters_text(schedule):
    """The schedule's Filter rules (but the filter value) as JSON for its table rows; blank when it has none."""
    data = schedule.filters_dict()
    if not data["filters"] and not data["filter_by_sheet"]:
        return ""
    return json.dumps(data, sort_keys=True)


def _schedule_rows(catalog, columns):
    """With ``columns``, one row per schedule column in column order (no family);
    otherwise one row per family and column (the schedule's families)."""
    rows = []

    def entry(schedule, family_name, param_name, value=None):
        width = schedule.grid_column_width_overrides.get(param_name)
        return {
            "family_name": family_name,
            "group_name": schedule.name,
            "parameter_name": param_name,
            "header_text_override": schedule.header_text_overrides.get(param_name, ""),
            "grid_column_width_override": "" if width is None else width,
            "unit_format_override": (
                json.dumps(schedule.unit_format_overrides[param_name], sort_keys=True)
                if param_name in schedule.unit_format_overrides else ""
            ),
            "hidden": param_name in schedule.hidden_field_names,
            "schedule_filter": _blank(schedule.filter_value),
            "itemize": schedule.itemize,
            "sorting": sorting_text(schedule),
            "schedule_filters": filters_text(schedule),
            "view_template": _blank(schedule.view_template),
            "schedule_guid": schedule.guid,
            "override_entry": _blank(value),
            "status": schedule.status,
            "validation_message": schedule.validation_message,
        }

    for schedule in catalog.schedules:
        if columns:
            if schedule.field_names is not None:
                rows.extend(entry(schedule, "", param.name) for param in schedule.params)
            continue
        for fam in schedule.fams:
            family_overrides = schedule.family_overrides.get(fam.name, {})
            for param_name in schedule.family_param_names(fam):
                if schedule.field_names is None and param_name in COMMON_PARAM_NAMES:
                    continue
                rows.append(entry(schedule, fam.name, param_name, family_overrides.get(param_name, {}).get("value")))
    return pd.DataFrame(rows, columns=ENTRY_COLUMNS)


def entries_table(catalog):
    """One row per schedule, family and column."""
    return _schedule_rows(catalog, columns=False)


def schedule_columns_table(catalog):
    """One row per schedule column, in column order: what a schedule shows even without families."""
    return _schedule_rows(catalog, columns=True)


def header_groups_by_schedule(catalog):
    return {
        schedule.name: [dict(group, parameter_names=list(group["parameter_names"])) for group in schedule.header_groups]
        for schedule in catalog.schedules
        if schedule.header_groups
    }


# --- CSV ----------------------------------------------------------------------

def write_database_csv(catalog, csv_path):
    """Write the catalog as one readable CSV with a ``record_type`` column."""
    records = []
    for record_type, table in (
        ("parameter", params_table(catalog)),
        ("family", families_table(catalog)),
        ("link", links_table(catalog)),
        ("schedule_column", schedule_columns_table(catalog)),
        ("schedule_entry", entries_table(catalog)),
    ):
        for row in table.to_dict(orient="records"):
            if record_type == "family":
                # A Linker role chosen by hand; blank works it out.
                row["linker_role_setting"] = catalog.get_family(row["name"]).linker_role or ""
            records.append({"record_type": record_type, **row})
    for schedule_name, groups in header_groups_by_schedule(catalog).items():
        for group in groups:
            records.append({
                "record_type": "header_group",
                "group_name": schedule_name,
                "caption": group.get("caption", ""),
                "parameter_names": json.dumps(group.get("parameter_names", [])),
                "top_row": group.get("top_row", 0),
                "bottom_row": group.get("bottom_row", group.get("top_row", 0)),
                "guid": group.get("section_guid", ""),
                # The section's caption when this schedule shows its own.
                "section_caption": group.get("section_caption", ""),
            })
    for section in catalog.sections:
        records.append({
            "record_type": "schedule_section",
            "name": section.name,
            "guid": section.guid,
            "caption": _blank(section.caption),
            "parameter_names": json.dumps(section.members),
            "hidden_parameter_names": json.dumps(section.to_dict()["hidden_parameter_names"]),
            "header_groups": json.dumps(section.to_dict()["header_groups"]) if section.header_groups else "",
            "linker_tag_set": "true" if section.linker_tag_set else "",
            "section_header_texts": (
                json.dumps(section.to_dict()["header_texts"]) if section.own_header_texts else ""),
        })
    for combined in catalog.combined_params:
        records.append({
            "record_type": "combined_param",
            "name": combined.name,
            "guid": combined.guid,
            "header_text": _blank(combined._header_text),
            "grid_column_width": combined.grid_column_width,
            "parts": json.dumps(combined.parts),
        })
    for schedule in catalog.schedules:
        for use in schedule.section_uses:
            records.append({
                "record_type": "section_use",
                "group_name": schedule.name,
                "guid": use["section_guid"],
                "parameter_names": json.dumps(use["excluded"]),
            })

    frame = pd.DataFrame(records, columns=CSV_COLUMNS)
    frame = frame.where(pd.notna(frame), "")
    frame.to_csv(csv_path, index=False, encoding="utf-8-sig")


def read_database_csv(csv_path):
    """Read a database CSV into ``(tables, header_groups)`` for ``catalog_from_tables``.

    A CSV without a ``record_type`` column is a legacy parameter-only list.
    """
    frame = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    if "record_type" not in frame.columns:
        return {"params": frame}, {}

    record_types = set(frame["record_type"].astype(str)) - {""}
    unsupported = record_types - set(_CSV_RECORD_TYPES) - {"header_group"}
    if unsupported:
        raise ValueError("Unsupported CSV record type(s): {}".format(", ".join(sorted(unsupported))))

    tables = {
        table_name: frame[frame["record_type"] == record_type]
        for record_type, table_name in _CSV_RECORD_TYPES.items()
    }

    header_groups = {}
    for row in frame[frame["record_type"] == "header_group"].to_dict(orient="records"):
        try:
            parameter_names = json.loads(row.get("parameter_names") or "[]")
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid parameter list in a CSV header-group record.") from exc
        if not isinstance(parameter_names, list):
            raise ValueError("CSV header-group parameter_names must be a JSON list.")
        top_row = _parse_row_index(row.get("top_row", ""), 0)
        header_groups.setdefault(row.get("group_name", ""), []).append({
            "caption": row.get("caption", ""),
            "parameter_names": parameter_names,
            "top_row": top_row,
            "bottom_row": _parse_row_index(row.get("bottom_row", ""), top_row),
            "section_guid": text(row.get("guid")) or None,
            "section_caption": text(row.get("section_caption")) or None,
        })
    return tables, header_groups


def _parse_row_index(value, default):
    if not text(value):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("CSV header-group row indices must be whole numbers.") from None
    if not math.isfinite(number) or not number.is_integer():
        raise ValueError("CSV header-group row indices must be whole numbers.")
    return int(number)


def tables_from_legacy_pickle(payload):
    """Tables from a pre-JSON ``.ddm.pkl`` checkpoint payload."""
    tables = {
        "params": payload.get("params"),
        "families": payload.get("families"),
        "links": payload.get("family_param_links"),
        "entries": payload.get("family_groups"),
    }
    return tables, payload.get("schedule_header_groups", {}) or {}
