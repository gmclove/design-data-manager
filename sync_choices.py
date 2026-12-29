"""Sync with Revit: for each difference between a Revit project and the database, which side to keep (user,
2026-12-22).

``revit_sync`` lists the differences and which side changed each since the project's last sync. Here each
gets a choice: take Revit's into the database, send the database's to Revit, or leave it for now. Revit's
are applied to the catalog straight away. Updating Revit works per schedule, since the add-in rebuilds a whole
schedule from the database: a schedule with any "DDM's" row is updated, and Revit then shows everything the
database has for it, including rows left alone. The request (``write_apply_request``) names those
schedules; the add-in asks before applying them.
"""

import json
import os
from dataclasses import dataclass, field

from revit_sync import BOTH_CHANGED, DATABASE_CHANGED, REVIT_CHANGED, apply_differences

APPLY_REQUEST_VERSION = 1
USE_REVIT, USE_DDM, LEAVE = "revit", "ddm", "leave"
CHOICE_LABELS = {USE_REVIT: "Revit's", USE_DDM: "DDM's", LEAVE: "Leave"}


def default_choice(difference):
    """Keep the side that changed it; a change made on both sides, or never synced, waits for a choice."""
    if not difference.can_apply:
        return LEAVE
    return {REVIT_CHANGED: USE_REVIT, DATABASE_CHANGED: USE_DDM}.get(difference.origin, LEAVE)


def needs_choice(difference, choice):
    """A row left alone that someone has to decide: changed on both sides, or never synced."""
    return difference.can_apply and choice == LEAVE and difference.origin not in (REVIT_CHANGED, DATABASE_CHANGED)


def can_send(difference):
    """Only a schedule the database still has can be sent."""
    return difference.can_apply and bool(difference.schedule_guid)


@dataclass
class SyncPlan:
    """What a set of choices does. ``send`` is ``[(guid, schedule name)]``; ``also_sent`` are rows left alone in a
    schedule that is sent, so Revit gets the database's value for them too."""

    take: list = field(default_factory=list)
    send: list = field(default_factory=list)
    also_sent: list = field(default_factory=list)

    @property
    def send_guids(self):
        return {guid for guid, _name in self.send}


def sync_plan(choices):
    """The plan for ``choices``: ``[(difference, choice)]``."""
    plan = SyncPlan()
    seen = set()
    for difference, choice in choices:
        if not difference.can_apply:
            continue
        if choice == USE_REVIT:
            plan.take.append(difference)
        elif choice == USE_DDM and can_send(difference) and difference.schedule_guid not in seen:
            seen.add(difference.schedule_guid)
            plan.send.append((difference.schedule_guid, difference.schedule_name))
    plan.also_sent = [difference for difference, choice in choices
                      if difference.can_apply and choice == LEAVE and difference.schedule_guid in seen]
    return plan


def take_revit_choices(catalog, plan):
    """Apply the plan's Revit rows to the catalog, schedule by schedule. A schedule where one couldn't be taken
    isn't sent, so Revit keeps what it has. Returns ``(applied, problems, send)``, ``send`` as in the plan."""
    by_schedule = {}
    for difference in plan.take:
        by_schedule.setdefault(difference.schedule_guid, []).append(difference)
    applied, problems, failed = [], [], set()
    for guid, differences in by_schedule.items():
        done, wrong = apply_differences(catalog, differences)
        applied += done
        problems += wrong
        if wrong:
            failed.add(guid)
    send = []
    for guid, name in plan.send:
        if guid in failed:
            problems.append(f"{name}: Revit isn't updated, since a change couldn't be taken from Revit.")
        else:
            send.append((guid, name))
    return applied, problems, send


def write_apply_request(path, project, schedules, sent_at, sent_by="", families=()):
    """Ask the add-in to apply the database's version of ``schedules`` (``[(guid, name)]``) and ``families``
    (``[{"name", "remove": [parameters to take out]}]``, the Families tab, user 2026-12-23) in ``project``.
    A request for the same project still waiting is added to, not replaced."""
    schedule_items = {guid: name for guid, name in schedules}
    family_items = {item["name"]: list(item.get("remove") or ()) for item in families}
    try:
        with open(path, encoding="utf-8") as handle:
            waiting = json.load(handle)
        if waiting.get("project") == project:
            for item in waiting.get("schedules") or ():
                schedule_items.setdefault(item["guid"], item.get("name", ""))
            for item in waiting.get("families") or ():
                family_items.setdefault(item["name"], list(item.get("remove") or ()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    data = {"version": APPLY_REQUEST_VERSION, "project": project, "sent_at": sent_at, "sent_by": sent_by,
            "schedules": [{"guid": guid, "name": name} for guid, name in schedule_items.items()]}
    if family_items:
        data["families"] = [{"name": name, "remove": remove} for name, remove in family_items.items()]
    temporary = str(path) + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1)
    os.replace(temporary, path)
    return data


__all__ = [
    "APPLY_REQUEST_VERSION", "BOTH_CHANGED", "CHOICE_LABELS", "LEAVE", "SyncPlan", "USE_DDM", "USE_REVIT",
    "can_send", "default_choice", "needs_choice", "sync_plan", "take_revit_choices", "write_apply_request",
]
