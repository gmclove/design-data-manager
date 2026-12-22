"""Import Schedules From Revit: make database schedules from a Revit project's own schedules.

The schedules come from the project snapshots Sync From Revit keeps (``revit_widths.load_project_snapshots``):
each schedule's columns and formats, sorting, itemize, filters (with its "IPS_GROUP_Schedule_Name equals" value),
view template and header groups. Each Revit schedule chosen becomes a new database schedule (user, 2026-12-04:
option 1, not adopting the Revit schedule in place):

- Columns match catalog parameters by shared parameter GUID (a rename keeps it), then by name.
  Columns with no match are listed and left out: a new parameter needs a data type and more that
  the export can't tell.
- The schedule still filters on IPS_GROUP_Schedule_Name: Revit's own "equals X" rule gives the filter value.
- Revit's other filter rules (Level equals L1 and so on) and Filter by sheet come across (2026-12-22), on the
  columns that do; a rule on a left-out column is listed instead.
- Families: since 2026-12-22 the add-in no longer reads the elements a schedule lists (slow), so new files
  have none and they're added in the Schedule Builder. Older files' families match catalog families by name,
  and when every element listed had the same schedule-name value, that became the filter value.
- A heading, width or format that differs from the parameter's default becomes the schedule's own.
- Header groups come across over the columns that do (files from 2026-12-10 on); a group over a
  left-out column is listed instead.
"""

from revit_parameter_manager import MAX_SCHEDULE_FILTERS, Param, filter_rule_text, schedule_filter
from revit_widths import snap_width

# How a column was matched to a catalog parameter.
BY_GUID, BY_NAME = "GUID", "Name"


def _key(project, name):
    return f"{project}: {name}"


def _match_column(catalog, column, by_guid):
    """``(catalog column, how)`` for an exported column, or ``(None, None)``."""
    guid = (column.get("guid") or "").lower()
    if guid and guid in by_guid:
        return by_guid[guid], BY_GUID
    found = catalog.get_column(column.get("parameter") or "")
    return (found, BY_NAME) if found is not None else (None, None)


def _match_family(catalog, name):
    found = catalog.get_family(name)
    if found is not None:
        return found
    lowered = name.lower()
    return next((fam for fam in catalog.families if (fam.name or "").lower() == lowered), None)


def _width_inches(column):
    try:
        width = snap_width(float(column["width_feet"]) * 12)
    except (KeyError, TypeError, ValueError):
        return None
    return width if width > 0 else None


def schedule_candidates(catalog, exports):
    """One candidate per Revit schedule in ``exports`` (``[(path, data)]``, as
    ``revit_widths.load_project_snapshots`` reads them), in project then schedule order::

        {"key", "project", "name", "category", "taken", "columns", "unmatched", "families",
         "unmatched_families", "filter_value", "itemize", "sorting", "dropped_sorts", "filters",
         "filter_by_sheet", "dropped_filters", "notes", "importable"}

    ``filters`` are ``schedule_filter`` rules on catalog columns; ``dropped_filters`` the rules left out, in words.

    Each of ``columns`` is ``{"revit_name", "parameter", "matched_by", "heading", "width", "hidden",
    "format_options"}``, ``parameter`` the catalog column's name or ``None``; ``unmatched`` lists the
    Revit names of the columns left out. ``taken`` says a database schedule already has the name.
    """
    by_guid = {(param.guid or "").lower(): param for param in catalog.params if param.guid}
    candidates = []
    for path, data in exports:
        project = data.get("project") or (path.stem if path is not None else "")
        if project.endswith(".widths"):
            project = project[: -len(".widths")]
        for schedule in data.get("schedules", []):
            name = (schedule.get("name") or "").strip()
            if not name:
                continue
            columns, unmatched, used = [], [], set()
            revit_to_catalog = {}
            for column in schedule.get("columns", []):
                revit_name = column.get("parameter") or ""
                found, how = _match_column(catalog, column, by_guid)
                if found is None:
                    unmatched.append(revit_name)
                    continue
                if found.name in used:
                    continue
                used.add(found.name)
                revit_to_catalog[revit_name] = found.name
                columns.append({
                    "revit_name": revit_name,
                    "parameter": found.name,
                    "matched_by": how,
                    "heading": (column.get("heading") or "").strip(),
                    "width": _width_inches(column),
                    "hidden": bool(column.get("hidden")),
                    "format_options": column.get("format_options"),
                })

            families, unmatched_families = [], []
            for family_name in schedule.get("families") or []:
                fam = _match_family(catalog, family_name)
                if fam is None:
                    unmatched_families.append(family_name)
                elif fam.name not in families:
                    families.append(fam.name)

            sorting = dict(schedule.get("sorting") or {})
            levels, dropped_sorts = [], []
            combined = {combined.name for combined in catalog.combined_params}
            for level in sorting.get("sort_group_fields") or []:
                parameter = revit_to_catalog.get(level.get("parameter"))
                if parameter is None or parameter in combined:
                    dropped_sorts.append(level.get("parameter") or "")
                    continue
                levels.append(dict(level, parameter=parameter))
            sorting["sort_group_fields"] = levels

            # Header groups, innermost first, over the matched columns. A group that lost a shown
            # column it covered would mean something else, so it's left out and listed.
            header_groups, dropped_groups = [], []
            for group in schedule.get("header_groups") or []:
                names = [revit_to_catalog.get(name) for name in group.get("parameters") or []]
                caption = (group.get("caption") or "").strip()
                if not caption:
                    continue
                if any(name is None for name in names):
                    dropped_groups.append(caption)
                else:
                    header_groups.append({"caption": caption, "parameters": names})

            # Filter rules on the matched columns (2026-12-22). Older files have them only in words.
            filters, dropped_filters, old_filter_words = [], [], []
            for rule in schedule.get("filters") or []:
                if not isinstance(rule, dict):
                    old_filter_words.append(str(rule))
                    continue
                try:
                    rule = schedule_filter(**rule)
                except (TypeError, ValueError):
                    dropped_filters.append(str(rule))
                    continue
                parameter = revit_to_catalog.get(rule["parameter"])
                if parameter is None or parameter in combined or len(filters) >= MAX_SCHEDULE_FILTERS - 1:
                    dropped_filters.append(filter_rule_text(rule))
                    continue
                filters.append(dict(rule, parameter=parameter))

            # Older files only: the schedule-name values of the elements it listed.
            values = [value for value in schedule.get("schedule_name_values") or [] if value]
            # Revit's own "IPS_GROUP_Schedule_Name equals X" filter, if it has one (2026-12-21); otherwise the
            # one value its elements share.
            revit_filter_value = (schedule.get("filter_value") or "").strip()
            filter_value = revit_filter_value or (values[0] if len(values) == 1 else None)

            notes = []
            if unmatched:
                notes.append(f"{len(unmatched)} column(s) not in the database, left out: {', '.join(unmatched)}")
            if unmatched_families:
                notes.append(f"Families not in the database: {', '.join(unmatched_families)}")
            if dropped_sorts:
                notes.append(f"Sorting by left-out column(s) dropped: {', '.join(dropped_sorts)}")
            if len(values) > 1 and not revit_filter_value:
                notes.append(f"Its elements have {len(values)} different IPS_GROUP_Schedule_Name values "
                             f"({', '.join(values)}); the schedule's name is used")
            elif not values and schedule.get("families"):
                notes.append("Its elements have no IPS_GROUP_Schedule_Name value yet; the schedule's name is used")
            if dropped_groups:
                notes.append(f"Header groups over left-out columns not imported: {', '.join(dropped_groups)}")
            if dropped_filters:
                notes.append(f"Filter rules on left-out columns not imported: {'; '.join(dropped_filters)}")
            if old_filter_words:
                notes.append(f"Revit filters not imported (sent by an older add-in): {'; '.join(old_filter_words)}")

            candidates.append({
                "key": _key(project, name),
                "project": project,
                "name": name,
                "category": schedule.get("category") or "",
                "taken": catalog.get_schedule(name) is not None,
                "columns": columns,
                "unmatched": unmatched,
                "families": families,
                "unmatched_families": unmatched_families,
                "filter_value": filter_value,
                "itemize": bool(schedule.get("itemize", True)),
                "view_template": (schedule.get("view_template") or "").strip() or None,
                "sorting": sorting,
                "dropped_sorts": dropped_sorts,
                "filters": filters,
                "filter_by_sheet": bool(schedule.get("filter_by_sheet")),
                "dropped_filters": dropped_filters,
                "header_groups": header_groups,
                "notes": notes,
                "importable": bool(columns),
            })
    return candidates


def free_schedule_name(catalog, name):
    """``name``, or ``name (Imported)``, ``name (Imported 2)``, ... if a schedule has it."""
    if catalog.get_schedule(name) is None:
        return name
    candidate, number = f"{name} (Imported)", 2
    while catalog.get_schedule(candidate) is not None:
        candidate = f"{name} (Imported {number})"
        number += 1
    return candidate


def import_schedule(catalog, candidate, name=None):
    """Make a database schedule from ``candidate`` (one of ``schedule_candidates``) and return it.

    ``name`` defaults to a free version of the Revit name. Columns, families, hidden columns,
    sorting, filters and itemize come across; a heading, width or format different from the parameter's
    default becomes the schedule's own.
    """
    if not candidate["importable"]:
        raise ValueError(f"'{candidate['name']}' has no columns that are in the database.")
    name = (name or "").strip() or free_schedule_name(catalog, candidate["name"])
    columns = candidate["columns"]
    filter_value = candidate.get("filter_value")
    schedule = catalog.add_schedule(
        name,
        family_names=candidate["families"],
        field_names=[column["parameter"] for column in columns],
        itemize=candidate.get("itemize", True),
        filter_value=filter_value if filter_value and filter_value != name else None,
    )
    if candidate.get("view_template"):
        schedule.view_template = candidate["view_template"]
    by_name = {param.name: param for param in schedule.params}
    for column in columns:
        param = by_name.get(column["parameter"])
        if param is None:
            continue
        default = catalog.get_column(column["parameter"])
        overrides = {}
        if column["heading"] and column["heading"] != default.header_text:
            overrides["header_text"] = column["heading"]
        if column["width"] is not None and column["width"] != snap_width(default.grid_column_width):
            overrides["grid_column_width"] = column["width"]
        if overrides:
            schedule.override_param(column["parameter"], **overrides)
        if column["hidden"]:
            schedule.set_field_hidden(column["parameter"], True)
        options = column.get("format_options")
        if options and not getattr(default, "is_combined", False):
            options = Param._coerce_unit_format(options)
            if options != getattr(default, "unit_format", None):
                schedule.set_unit_format_override(column["parameter"], options)
    # Inner groups first, as Revit groups them. The columns keep Revit's order, so a group stays
    # contiguous; one that somehow isn't is skipped rather than stopping the import.
    for group in sorted(candidate.get("header_groups") or [], key=lambda group: len(group["parameters"])):
        try:
            schedule.add_header_group(group["caption"], group["parameters"])
        except ValueError:
            continue
    sorting = candidate.get("sorting") or {}
    schedule.set_sorting(
        sorting.get("sort_group_fields") or [],
        show_grand_total=sorting.get("show_grand_total", False),
        show_grand_total_title=sorting.get("show_grand_total_title", True),
        show_grand_total_count=sorting.get("show_grand_total_count", True),
        grand_total_title=sorting.get("grand_total_title"),
    )
    schedule.set_filters(candidate.get("filters") or [], candidate.get("filter_by_sheet", False))
    schedule.validate()
    return schedule


# --- Header Groups From Revit: one Revit schedule's groups onto an existing schedule ----------


def revit_header_group_sources(exports):
    """The Revit schedules in ``exports`` that have header groups, as ``(key, project, schedule)``."""
    sources = []
    for path, data in exports:
        project = data.get("project") or (path.stem if path is not None else "")
        if project.endswith(".widths"):
            project = project[: -len(".widths")]
        for schedule in data.get("schedules", []):
            if schedule.get("header_groups"):
                sources.append((_key(project, schedule.get("name") or ""), project, schedule))
    return sources


def plan_header_groups(catalog, schedule, revit_schedule):
    """What copying ``revit_schedule``'s header groups onto ``schedule`` would do: ``(groups, skipped)``.

    ``groups`` are ``{"caption", "parameter_names", "note"}``, innermost first. Columns match by shared
    parameter GUID, then name. A group covers this schedule's columns from the first to the last
    shown one it has, hidden ones between included. ``skipped`` lists ``(caption, reason)`` for groups
    with none of this schedule's shown columns, ones a section already makes, and ones that would
    cut across a section's group.
    """
    by_guid = {(param.guid or "").lower(): param for param in catalog.params if param.guid}
    revit_to_catalog = {}
    for column in revit_schedule.get("columns", []):
        found, _how = _match_column(catalog, column, by_guid)
        if found is not None:
            revit_to_catalog[column.get("parameter") or ""] = found.name
    order = [param.name for param in schedule.params]
    shown = [name for name in order if name not in schedule.hidden_field_names]
    section_spans = [
        (group["caption"], set(group["parameter_names"]))
        for group in schedule.header_groups if group.get("section_guid")
    ]
    groups, skipped = [], []
    for group in revit_schedule.get("header_groups") or []:
        caption = (group.get("caption") or "").strip()
        if not caption:
            continue
        revit_names = group.get("parameters") or []
        names = {revit_to_catalog.get(name) for name in revit_names} - {None}
        covered = [name for name in shown if name in names]
        if not covered:
            skipped.append((caption, "none of its columns are shown in this schedule"))
            continue
        first, last = order.index(covered[0]), order.index(covered[-1])
        columns = order[first:last + 1]
        span = set(columns)
        shown_span = span & set(shown)
        if any(caption == section_caption and shown_span == section_names & set(shown)
               for section_caption, section_names in section_spans):
            skipped.append((caption, "a section already makes it"))
            continue
        crossing = [section_caption for section_caption, section_names in section_spans
                    if span & section_names and not (span <= section_names or section_names <= span)]
        if crossing:
            skipped.append((caption, "it would cut across section group(s) " + ", ".join(crossing)))
            continue
        notes = []
        left_out = [name for name in revit_names if revit_to_catalog.get(name) not in order]
        if left_out:
            notes.append("leaves out " + ", ".join(left_out) + " (not in this schedule)")
        extra = [name for name in shown[shown.index(covered[0]):shown.index(covered[-1]) + 1] if name not in names]
        if extra:
            notes.append("also covers " + ", ".join(extra) + " (between its columns here)")
        groups.append({"caption": caption, "parameter_names": columns, "note": "; ".join(notes)})
    groups.sort(key=lambda group: len(group["parameter_names"]))
    return groups, skipped


def apply_header_groups(schedule, groups):
    """Replace ``schedule``'s own header groups with ``groups`` (from ``plan_header_groups``). Groups a
    section makes stay. Nothing else changes; on a problem, nothing changes at all."""
    before = [dict(group) for group in schedule.header_groups]
    schedule.header_groups = [group for group in schedule.header_groups if group.get("section_guid")]
    try:
        for group in groups:
            schedule.add_header_group(group["caption"], group["parameter_names"])
    except ValueError:
        schedule.header_groups = before
        raise
