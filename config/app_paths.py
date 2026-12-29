"""Default filesystem paths used by the application."""

import json
import os
import sys
from pathlib import Path

APP_VERSION = "0.5.0 Beta"
# Features still being tried out, switched off for releases (main) and on for dev. Read at run time
# (FEATURES["linker"]), so tests can switch them. The Revit add-in has its own switch (App.LinkerEnabled).
# - linker: the Linker ID (Families tab Linker Role, the sections' Linker Tag Set, the add-in's Linker panel).
FEATURES = {"linker": False}
NEW_ISSUE_URL = "https://github.com/gmclove/design-data-manager/issues/new"
# Updates: the latest GitHub release (tag v<APP_VERSION>, with DesignDataManager.exe attached).
LATEST_RELEASE_API_URL = "https://api.github.com/repos/gmclove/design-data-manager/releases/latest"
RELEASES_PAGE_URL = "https://github.com/gmclove/design-data-manager/releases/latest"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Packaged as a standalone .exe (PyInstaller), bundled files unpack to a temporary folder and
# working data lives in a "data" folder next to the .exe.
FROZEN = getattr(sys, "frozen", False)
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", PROJECT_ROOT))
# The Revit add-in, built per Revit year (build_addin.py): bundled into the .exe, else in dist/.
ADDIN_BUILD_DIR = BUNDLE_DIR / "revit-addin-build" if FROZEN else PROJECT_ROOT / "dist" / "revit-addin"
# Each user's settings: their Revit macro module, and where their working database lives.
USER_SETTINGS_PATH = Path(os.environ.get("APPDATA", Path.home())) / "DesignDataManager" / "settings.json"


def _database_folder_setting():
    """The ``database_folder`` in the user's settings (e.g. a OneDrive folder), or ``None``."""
    try:
        folder = json.loads(USER_SETTINGS_PATH.read_text(encoding="utf-8")).get("database_folder")
    except (OSError, ValueError, AttributeError):
        return None
    return Path(folder) if folder else None


# Working databases: the database_folder setting if there is one, else a "data" folder in the
# project (next to the .exe when packaged).
DATA_DIR = _database_folder_setting() or (
    Path(sys.executable).resolve().parent / "data" if FROZEN else PROJECT_ROOT / "data"
)
TEST_DATA_DIR = PROJECT_ROOT / "data" / "test_data"

DEMO_DATA_PATH = TEST_DATA_DIR / "demo_data.ddm.csv"
TEST_DATABASE_CSV_PATH = TEST_DATA_DIR / "test_data.ddm.csv"
TEST_CHECKPOINT_PATH = TEST_DATA_DIR / "test_data.ddm.pkl"
# Working saves live outside test_data/ (untracked), so saving never rewrites fixtures.
DEFAULT_CHECKPOINT_PATH = DATA_DIR / "database.ddm.json"
# Opened on first launch, before anything is saved: the demo when run from source, the
# master database bundled into the .exe when packaged.
STARTER_DATABASE_PATH = BUNDLE_DIR / "master.ddm.json" if FROZEN else DEMO_DATA_PATH


def get_database_output_paths(database_path):
    """Return sibling output paths sharing a database filename stem."""
    path = Path(database_path)
    for suffix in (".ddm.json", ".ddm.pkl", ".ddm.csv", ".json", ".pkl", ".csv"):
        if path.name.lower().endswith(suffix):
            stem = path.name[: -len(suffix)]
            break
    else:
        stem = path.stem

    base_path = path.with_name(stem)
    return {
        "checkpoint": base_path.with_name(f"{stem}.ddm.json"),
        "csv": base_path.with_name(f"{stem}.ddm.csv"),
        "macro": base_path.with_name(f"{stem}.cs"),
        "rfps": base_path.with_name(f"{stem}.rfps"),
        "rfps_schedules": base_path.with_name(f"{stem}_schedules.rfps"),
        "shared_parameters": base_path.with_name(f"{stem}.txt"),
        # What the Revit add-in builds schedules from.
        "schedule_data": base_path.with_name(f"{stem}.schedules.json"),
    }


def get_revit_snapshots_folder(database_path):
    """Where Sync with Revit keeps one snapshot per Revit project: a ``revit-sync`` folder next to the
    database (user, 2026-12-21). Revit writes these files, so they aren't Save outputs."""
    return Path(database_path).parent / "revit-sync"

def get_revit_sync_path(database_path):
    """Where the add-in (or the SendSchedulesToDatabase macro) writes a snapshot of a Revit project's
    schedules for this database. Not a Save output."""
    return get_database_output_paths(database_path)["macro"].with_suffix(".revit-sync.json")


def get_revit_apply_path(database_path):
    """Where Sync with Revit writes which schedules Revit should take the database's version of (Send to
    Revit); the add-in asks first, applies them when it sees the save and removes the file."""
    return get_database_output_paths(database_path)["macro"].with_suffix(".revit-apply.json")


def get_family_read_request_path(database_path):
    """Where the Families tab of Sync with Revit asks the add-in to read families' parameters (user,
    2026-12-23); the add-in reads them, writes ``get_revit_families_path`` and removes this file."""
    return get_database_output_paths(database_path)["macro"].with_suffix(".family-read.json")


def get_revit_families_path(database_path):
    """Where the add-in writes the families it read for the Families tab: each family's parameters as the
    project has them. Not a Save output."""
    return get_database_output_paths(database_path)["macro"].with_suffix(".revit-families.json")


def get_linker_table_path(database_path):
    """Where the add-in's Linker Table button writes a project's Linker elements for this database
    (next to the review snapshot). Not a Save output."""
    return get_database_output_paths(database_path)["macro"].with_suffix(".linker.json")


def get_linker_actions_path(database_path):
    """Where the app's Linker tab writes changes for the add-in to apply in Revit (Send to Revit); the
    add-in asks first, applies them and removes the file."""
    return get_database_output_paths(database_path)["macro"].with_suffix(".linker-actions.json")
