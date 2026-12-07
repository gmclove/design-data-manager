"""The Linker Table: a Revit project's Linker IDs, each with its primary and its linked families.

The add-in's Linker Table button writes ``<database>.linker.json`` (``get_linker_table_path``):
every element of a linker family with its family, role, Linker ID and tag values, plus the elements of
families that have the Linker ID parameter but aren't linker families in the database. Here they're
grouped by Linker ID (ignoring case, as the add-in does) into rows with their problems (user, 2026-12-07).
"""

import json
from collections import Counter

LINKER_TABLE_VERSION = 1
PRIMARY, LINKED, UNKNOWN = "primary", "linked", "unknown"
# What a missing Linker ID shows as.
NO_ID = "(No ID)"


class LinkerTableError(ValueError):
    """The file can't be read or isn't one this version understands."""


def read_linker_table(path):
    try:
        data = json.loads(open(path, encoding="utf-8-sig").read())
    except FileNotFoundError:
        raise LinkerTableError("Nothing has been sent from Revit yet.") from None
    except (OSError, ValueError) as exc:
        raise LinkerTableError(f"Couldn't read {path}: {exc}") from None
    if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
        raise LinkerTableError(f"{path} isn't a Linker Table file.")
    if data.get("version") != LINKER_TABLE_VERSION:
        raise LinkerTableError(
            f"{path} is version {data.get('version')}; this app reads version {LINKER_TABLE_VERSION}. "
            "Update the add-in or the app so they match.")
    return data


def _counted(families):
    """``["AHU 3D", "Box", "Box"]`` as ``"AHU 3D (1), Box (2)"``, by family name."""
    return ", ".join(f"{family} ({count})" for family, count in sorted(Counter(families).items(), key=lambda item: item[0].lower()))


def linker_rows(data):
    """One row per Linker ID, sorted by ID, then rows for elements without one::

        {"linker_id", "primary", "primary_count", "linked", "linked_count", "problems", "mismatches"}

    ``primary`` is the primary family (with a count when several primaries share the ID), ``linked``
    the linked families with how many elements each (``"AHU 3D (1), Box (2)"``). ``problems`` lists
    what's wrong, in words; ``mismatches`` the tag values a linked element doesn't share with its
    primary: ``[{"parameter", "primary", "linked": {value: count}}]``.
    """
    elements = [dict(element, role=element.get("role") or LINKED) for element in data.get("elements", [])]
    elements += [dict(element, role=UNKNOWN) for element in data.get("unknown", [])]
    groups, names = {}, {}
    for element in elements:
        linker_id = (element.get("linker_id") or "").strip()
        key = linker_id.casefold()
        names.setdefault(key, linker_id)
        groups.setdefault(key, []).append(element)

    rows = []
    for key in sorted((key for key in groups if key), key=lambda key: names[key].casefold()):
        members = groups[key]
        primaries = [element for element in members if element["role"] == PRIMARY]
        linked = [element for element in members if element["role"] == LINKED]
        unknown = [element for element in members if element["role"] == UNKNOWN]
        problems, mismatches = [], []
        if len(primaries) > 1:
            problems.append(f"{len(primaries)} primaries share this ID")
        if not primaries:
            problems.append("No primary")
        elif not linked and not unknown:
            problems.append("No linked elements")
        if unknown:
            problems.append(f"On a family not in the database: {_counted(element['family'] for element in unknown)}")
        if len(primaries) == 1:
            source = primaries[0].get("values") or {}
            for parameter in sorted(source):
                values = Counter(
                    element["values"][parameter] for element in linked
                    if parameter in (element.get("values") or {}) and element["values"][parameter] != source[parameter]
                )
                if values:
                    mismatches.append({"parameter": parameter, "primary": source[parameter], "linked": dict(values)})
            if mismatches:
                problems.append("Tag values out of sync: " + ", ".join(item["parameter"] for item in mismatches))
        primary_families = sorted({element["family"] for element in primaries})
        rows.append({
            "linker_id": names[key],
            "primary": ", ".join(primary_families) + (f" (×{len(primaries)})" if len(primaries) > 1 else ""),
            "primary_count": len(primaries),
            "linked": _counted(element["family"] for element in linked + unknown),
            "linked_count": len(linked) + len(unknown),
            "problems": problems,
            "mismatches": mismatches,
        })

    # Elements without an ID: a row per family, as they can't be grouped by ID.
    by_family = {}
    for element in groups.get("", []):
        by_family.setdefault((element["role"], element["family"]), []).append(element)
    for (role, family), members in sorted(by_family.items(), key=lambda item: (item[0][0] != PRIMARY, item[0][1].lower())):
        what = {PRIMARY: "Primaries without an ID (Assign IDs gives them one)",
                LINKED: "Linked elements without an ID (Link Elements links them)",
                UNKNOWN: "Elements without an ID, on a family not in the database"}[role]
        rows.append({
            "linker_id": NO_ID,
            "primary": family if role == PRIMARY else "",
            "primary_count": len(members) if role == PRIMARY else 0,
            "linked": "" if role == PRIMARY else _counted(element["family"] for element in members),
            "linked_count": 0 if role == PRIMARY else len(members),
            "problems": [f"{what}: {len(members)}"],
            "mismatches": [],
        })
    return rows


def linker_summary(rows):
    """A line under the table: how many IDs, and how many rows have problems."""
    ids = [row for row in rows if row["linker_id"] != NO_ID]
    with_problems = sum(1 for row in rows if row["problems"])
    return f"{len(ids)} Linker ID(s); {with_problems} row(s) with problems."
