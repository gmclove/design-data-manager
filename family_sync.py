"""Families in Sync with Revit (user, 2026-12-23): one family at a time, both ways.

The Families tab asks the add-in to read a family (``write_read_request``); the add-in opens it in the
background and writes its parameters to ``<database>.revit-families.json``::

    {"version": 1, "project", "families": {name: {"read_at", "read_by", "found", "category",
        "parameters": [{"name", "guid", "shared", "instance", "group", "formula", "value"}]}}}

``group`` is the Revit GroupTypeId property name ("" for Other), as in ``family_parameter_data``; ``value``
is the current type's value as Revit shows it. Only parameters someone added (shared or family) are listed.

``family_differences`` compares one with the database's family. Each row is kept as DDM's (Revit's family is
updated to the database, in place, keeping its instances), as Revit's (the database takes it, as the
family's own override) or left. Revit's are taken here (``take_revit``); DDM's go to Revit in the apply
request (``sync_choices.write_apply_request``), with the Revit-only parameters to remove.
"""

import getpass
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from config.app_paths import get_family_read_request_path, get_revit_families_path
from config.revit_property_pallet_definitions import REVIT_GROUP_TYPE_IDS
from revit_parameter_manager import COMMON_PARAM_NAMES
from revit_schedule_macro_generator import family_parameter_data

FAMILY_SYNC_VERSION = 1

# What differs about one parameter.
MISSING_IN_REVIT = "missing_in_revit"
ONLY_IN_REVIT = "only_in_revit"
INSTANCE = "instance"
GROUP = "group"
FORMULA = "formula"
VALUE = "value"
KIND_LABELS = {
    MISSING_IN_REVIT: "Not in Revit's Family",
    ONLY_IN_REVIT: "Only in Revit's Family",
    INSTANCE: "Instance or Type",
    GROUP: "Group Under",
    FORMULA: "Formula",
    VALUE: "Value",
}

# Choices, as for schedules.
USE_DDM = "ddm"
USE_REVIT = "revit"
LEAVE = "leave"
CHOICE_LABELS = {USE_DDM: "DDM's", USE_REVIT: "Revit's", LEAVE: "Leave"}

# GroupTypeId name -> the Properties palette name DDM uses (the first, where several share an ID).
_GROUP_NAMES = {}
for _palette_name, _group_id in REVIT_GROUP_TYPE_IDS.items():
    _GROUP_NAMES.setdefault(_group_id, _palette_name)


def group_label(group_id):
    """A GroupTypeId name as the Properties palette shows it ("" is Other)."""
    return _GROUP_NAMES.get(group_id or "", group_id or "") or "Other"


@dataclass
class FamilyDifference:
    family: str
    kind: str
    parameter: str
    database_value: str = ""
    revit_value: str = ""
    note: str = ""
    # Keeping Revit's is possible (False: say why in ``note``).
    can_take_revit: bool = True
    # What keeping Revit's sets: the override attribute and value, or the parameter to add or remove.
    value: Any = field(default=None, repr=False)

    @property
    def key(self):
        return (self.family, self.kind, self.parameter)

    @property
    def change(self):
        return KIND_LABELS[self.kind]


def ddm_family(catalog, name):
    """The database's family ``name`` as the add-in would apply it (``family_parameter_data``), or ``None``."""
    fam = catalog.get_family(name)
    if fam is None:
        return None
    data = family_parameter_data(_OneFamily(catalog, fam))
    return data["families"][0] if data["families"] else None


class _OneFamily:
    """A view of the catalog with only one family, for ``family_parameter_data``."""

    def __init__(self, catalog, fam):
        self._catalog = catalog
        self.families = [fam]

    def get_param(self, name):
        return self._catalog.get_param(name)


_NUMBER = re.compile(r"^\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\s*(.*?)\s*$")
_YES = {"yes", "y", "true", "1"}
_NO = {"no", "n", "false", "0"}


def _number(text):
    """``(number, decimals shown, unit)`` for text that starts with a number, else ``None``."""
    match = _NUMBER.match(text or "")
    if match is None:
        return None
    digits = match.group(1)
    decimals = len(digits.split(".")[1]) if "." in digits and "e" not in digits.lower() else 0
    return float(digits), decimals, match.group(2)


def values_match(ddm_value, revit_value):
    """Whether DDM's value and the value as Revit shows it are the same (user, 2026-12-28: DDM's 1 is Revit's
    1.000000). Text matches ignoring case; Yes/No match 1/0; numbers match by value, a unit on one side only is
    ignored, and DDM's number is rounded to the decimals Revit shows (0.3333 matches 0.333)."""
    ddm, revit = (ddm_value or "").strip(), (revit_value or "").strip()
    if ddm.lower() == revit.lower():
        return True
    left, right = _number(ddm), _number(revit)
    if left is None or right is None:
        return ((ddm.lower() in _YES and revit.lower() in _YES)
                or (ddm.lower() in _NO and revit.lower() in _NO))
    (a, _decimals, a_unit), (b, b_decimals, b_unit) = left, right
    if a_unit and b_unit and a_unit.lower() != b_unit.lower():
        return False
    return abs(round(a, b_decimals) - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def plain_value(revit_value):
    """Revit's value as DDM stores it: a bare number without Revit's trailing zeros ("1.000000" -> "1"); text with
    a unit, or any other text, as it is."""
    found = _number(revit_value)
    if found is not None and not found[2]:
        return "{:.9g}".format(found[0])
    return revit_value


def _same(ddm_param, revit_param):
    if revit_param.get("shared") and ddm_param.get("guid") and revit_param.get("guid"):
        return ddm_param["guid"].lower() == revit_param["guid"].lower()
    return ddm_param["name"] == revit_param["name"]


def _yes(value):
    return "Instance" if value else "Type"


def family_differences(catalog, name, revit_family):
    """How Revit's family ``name`` (an entry of the read file) differs from the database's. ``[]`` when they
    match. A family Revit didn't find gives one row that can't be applied."""
    ddm = ddm_family(catalog, name)
    if ddm is None:
        return [FamilyDifference(name, MISSING_IN_REVIT, "", note="No longer in the database.", can_take_revit=False)]
    if not revit_family.get("found", True):
        return [FamilyDifference(name, MISSING_IN_REVIT, "", note="The Revit project doesn't have this family.",
                                 can_take_revit=False)]
    differences = []
    revit_params = list(revit_family.get("parameters") or ())
    for wanted in ddm["parameters"]:
        have = next((item for item in revit_params if _same(wanted, item)), None)
        if have is None:
            common = wanted["name"] in COMMON_PARAM_NAMES
            differences.append(FamilyDifference(
                name, MISSING_IN_REVIT, wanted["name"], database_value="(in DDM)", revit_value="(none)",
                note=("Common to every family: Revit's can't remove it from the database." if common
                      else "Revit's takes it out of the database's family."),
                can_take_revit=not common, value=("remove", wanted["name"])))
            continue
        if bool(have.get("instance")) != bool(wanted["instance"]):
            differences.append(FamilyDifference(
                name, INSTANCE, wanted["name"], _yes(wanted["instance"]), _yes(have.get("instance")),
                value=("instance_param", bool(have.get("instance")))))
        revit_group = have.get("group") or ""
        if wanted["group"] and revit_group != wanted["group"]:
            # DDM has no "Other" group (a blank Group Under leaves Revit's as it is), so that one stays DDM's.
            differences.append(FamilyDifference(
                name, GROUP, wanted["name"], group_label(wanted["group"]), group_label(revit_group),
                note="" if revit_group in _GROUP_NAMES else "DDM can't set this group: keep DDM's or leave it.",
                can_take_revit=revit_group in _GROUP_NAMES, value=("group_under", _GROUP_NAMES.get(revit_group))))
        revit_formula = (have.get("formula") or "").strip()
        if revit_formula != wanted["formula"]:
            differences.append(FamilyDifference(
                name, FORMULA, wanted["name"], wanted["formula"] or "(none)", revit_formula or "(none)",
                value=("formula", revit_formula)))
        elif not wanted["formula"] and wanted["value"] and not values_match(wanted["value"], have.get("value")):
            differences.append(FamilyDifference(
                name, VALUE, wanted["name"], wanted["value"], have.get("value") or "(none)",
                note="Numbers are compared by value, to the decimals Revit shows.",
                value=("value", plain_value(have.get("value")) or None)))
    for have in revit_params:
        if any(_same(wanted, have) for wanted in ddm["parameters"]):
            continue
        known = catalog.get_param(have["name"])
        if known is None and have.get("guid"):
            known = next((param for param in catalog.params if (param.guid or "").lower() == have["guid"].lower()), None)
        differences.append(FamilyDifference(
            name, ONLY_IN_REVIT, have["name"], "(none)", "(in Revit)",
            note=("Revit's adds it to the database's family; DDM's removes it from Revit's family; Leave keeps it."
                  if known is not None else
                  "Not a parameter in the database: DDM's removes it from Revit's family; Leave keeps it."),
            can_take_revit=known is not None, value=("add", known.name if known is not None else have["name"])))
    return differences


def default_choice(_difference):
    """Nothing is chosen for you: families have no last sync to tell which side changed."""
    return LEAVE


def take_revit(catalog, differences):
    """Make the database take Revit's side of ``differences``. Returns ``(applied, problems)`` as messages."""
    applied, problems = [], []
    for difference in differences:
        label = f"{difference.family}: {difference.change}: {difference.parameter}"
        fam = catalog.get_family(difference.family)
        if fam is None or not difference.can_take_revit:
            problems.append(f"{label}: {difference.note or 'can not be taken from Revit.'}")
            continue
        action, value = difference.value
        try:
            if action == "remove":
                fam.remove_param(value)
            elif action == "add":
                fam.add_param(catalog.get_param(value))
            else:
                fam.override_param(difference.parameter, **{action: value})
        except ValueError as exc:
            problems.append(f"{label}: {exc}")
        else:
            applied.append(label)
    return applied, problems


def update_request(differences, choices):
    """The apply request's families: those with a DDM's row, each with the Revit-only parameters to remove."""
    families = {}
    for difference in differences:
        if choices.get(difference.key) != USE_DDM:
            continue
        remove = families.setdefault(difference.family, [])
        if difference.kind == ONLY_IN_REVIT:
            remove.append(difference.parameter)
    return [{"name": name, "remove": remove} for name, remove in families.items()]


def write_read_request(database_path, names, project=None):
    """Ask the add-in to read families ``names`` (in ``project``, or whichever project is open)."""
    path = get_family_read_request_path(database_path)
    data = {"version": FAMILY_SYNC_VERSION, "project": project or "",
            "requested_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "requested_by": getpass.getuser(),
            "families": list(dict.fromkeys(names))}
    temporary = str(path) + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1)
    os.replace(temporary, path)
    return path


def read_revit_families(database_path):
    """What the add-in last read (``{"project", "families": {name: entry}}``), or ``None``. Raises
    ``ValueError`` for a file it can't use."""
    path = get_revit_families_path(database_path)
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if data.get("version") != FAMILY_SYNC_VERSION:
        raise ValueError(f"{path.name} was written by a different version of the add-in.")
    return data


def read_pending(database_path) -> Optional[list]:
    """The families a read request still waits on, or ``None``."""
    path = get_family_read_request_path(database_path)
    try:
        with open(path, encoding="utf-8") as handle:
            return list(json.load(handle).get("families") or ())
    except (OSError, ValueError):
        return None
