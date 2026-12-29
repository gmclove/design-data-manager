import copy
import json
from types import SimpleNamespace
import os
import pickle
import sys
import threading
import tkinter.font as tkfont
import urllib.parse
import webbrowser
from pathlib import Path
from typing import List, Optional, Sequence

import pandas as pd
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from ddm_windows import grab, owned

from config.revit_dtype_definitions import REVIT_DTYPE_TABLE
from config.revit_family_category_definitions import REVIT_FAMILY_CATEGORY_TABLE
from config.revit_property_pallet_definitions import REVIT_PROPERTY_PALLET_TABLE
from config.revit_unit_format_definitions import describe_unit_format
from config.app_paths import (
    APP_VERSION,
    DEFAULT_CHECKPOINT_PATH,
    FEATURES,
    FROZEN,
    NEW_ISSUE_URL,
    STARTER_DATABASE_PATH,
    get_database_output_paths,
    get_revit_sync_path,
    get_revit_snapshots_folder,
)

from ddm_tables import (
    DEFAULT_GRID_COLUMN_WIDTH_IN,
    FAMILY_COLUMNS,
    PARAM_COLUMNS,
    catalog_from_tables,
    entries_table,
    families_table,
    header_groups_by_schedule,
    links_table,
    params_table,
    parse_bool,
    parse_width,
    read_database_csv,
    tables_from_legacy_pickle,
    text as cell_text,
    write_database_csv,
)
from ddm_clipboard import context_menu, copy_text, install_mouse_wheel, paste_text, rows_as_text
from ddm_combined import CombinedParamWindows
from ddm_dropdown import SearchableCombobox
from ddm_formula import FormulaBuilderWindows
from ddm_history import History
from ddm_revit_sync import RevitSyncWindows
from ddm_sync_window import SyncFromRevitWindows
from ddm_schedule_notes import ScheduleNotesWindows
from ddm_override_table import OverrideTable, PlaceholderEntry, _wrap_text_segment  # noqa: F401 (tests import the first two from here)
from ddm_linker import LinkerWindows
from ddm_family_sync import FamilySyncWindows
from ddm_schedule_builder import ScheduleBuilderWindows
from ddm_schedule_import import ScheduleImportWindows
from ddm_sheet_parts import SheetPartsWindows
from ddm_widths import WidthReviewWindows
from formula import scan_references
from ddm_sections import SectionWindows
from excel_import import import_workbook
from revit_parameter_manager import (
    CODE_KINDS, CODE_LABELS, CODED_KINDS, COMMON_PARAM_NAMES, FAMILY_NAME_TERMS, PARAM_NAME_COMPANY, PARAM_NAME_LONG_LENGTH,
    NO_FORMULA, PARAM_NAME_TERMS, SCHEDULE_FILTER_PARAM, Catalog, Param, Schedule,
    build_param_name, can_have_unit_format, guid_change_warning, linker_role_text, unit_format_fits,
)
from revit_addin import allow_revit_forward, install_all, outdated_installs, refresh_installed
from app_update import UpdateError, available_update, install_update, remove_old_version, restart
from revit_macro_module import (
    MACROS_ROOT, USER_SETTINGS_PATH, build_module, choose_module, chosen_module, find_macro_modules,
    load_settings, save_settings,
)
from revit_schedule_macro_generator import generate_schedule_data, generate_schedule_macro_source, install_macro
from table_view import (
    DEFAULT_TABLE_VIEW,
    ColumnResizer,
    apply_table_style,
    fitted_width,
    next_sort,
    sort_mark,
    sorted_rows,
    tree_body_font,
)
from revit_parameter_scheduler_export import generate_rfps_content, generate_rfps_schedules_content
from revit_shared_parameter_export import generate_shared_parameter_content


# Label of the schedule table row that sets every family's Schedule Default Value at once.
ALL_FAMILIES = "All Families"
# The schedule table section whose rows set every family at once.
ALL_FAMILIES_SECTION = "Apply to All Families"
# The Schedule Builder's buttons for a family's parameters (user, 2026-12-28).
FAMILY_REMOVE_ACTION = "Remove"
EDIT_FAMILY_PARAMETERS = "Edit Parameters..."
# Shown in place of a Default Value that a formula sets; Revit doesn't take a value then.
FORMULA_IN_USE = "Formula in Use"

# Last choice in the Client and Country dropdowns; opens a dialog to add one that isn't listed.
ADD_NEW = "Add New..."

# Shown by the Info button on the override windows. Keep in step with the README's
# "Overriding Default Values" section.
OVERRIDE_RULES = (
    ("Three Levels of Default Value", (
        "Parameter Default Value: set on the parameter itself. Every family and schedule uses it "
        "unless something more specific overrides it.\n"
        "Family Default Value: set for one family. It replaces the Parameter Default Value for that "
        "family, in every schedule the family is in.\n"
        "Schedule Default Value: set for one family in one schedule. It replaces the Family and "
        "Parameter Default Values in that schedule only.\n"
        "Type parameters: a Type parameter's value belongs to the family type, so it's the same in every "
        "schedule. In a schedule, the Type/Default Value row sets the family's own value for one (and so "
        "every schedule the family is in, and the RF Tools export); only Instance parameters get a "
        "Schedule Default Value."
    )),
    ("Which Value Wins", (
        "The most specific level wins: Schedule Default Value, then Family Default Value, then "
        "Parameter Default Value. Clearing an override (delete the value and save) lets the level "
        "above show through again."
    )),
    ("What Can Be Overridden", (
        "Type/Default Value: at all three levels (a Type parameter's at the Parameter and Family levels only).\n"
        "Formula, Group Under and Instance or Type: at the Parameter and Family levels only. They "
        "describe the family, so in a schedule a family's row (or the Apply to All Families rows) sets "
        "the family's own, which every schedule it's in uses. Blank uses the parameter's."
    )),
    ("Reading the Tables", (
        "Black text: set at this level.\n"
        "Gray text: inherited from the level above.\n"
        "Bold: in a schedule, the value the schedule ends up using (the family's own, or the "
        "parameter's when a family doesn't set one).\n"
        "Shaded cell: doesn't apply, for example the family doesn't have that parameter. In a "
        "schedule, an \"Add Parameter to Family\" button adds the missing parameter to the family.\n"
        "Double-click a cell to edit it in place. Enter or clicking away saves, Tab moves to the "
        "next cell, Escape cancels.\n"
        "In a schedule, the Parameter section edits the parameter itself, for every family and "
        "schedule, like the Parameters tab."
    )),
    ("The Apply to All Families Rows", (
        "In a schedule, the Apply to All Families rows are a shortcut, not another level. They set every "
        "family in the schedule that has that column:\n"
        "Type/Default Value: becomes each family's Schedule Default Value, in this schedule only; for a "
        "Type parameter, each family's own value.\n"
        "Formula and Group Under: become each family's Family Default Formula or Group Under. "
        "Revit keeps these in the family, so they change the family in every schedule it's in.\n"
        "Each cell shows the shared value, \"(Varies)\" when the families differ, or blank when "
        "none is set. Leaving a \"(Varies)\" cell unchanged changes nothing."
    )),
    ("Where Else to Override", (
        "After you change a Family or Schedule Default Value you're asked where else it should go:\n"
        "From a schedule: pick other families in the same schedule to get the same value.\n"
        "From a family: pick the schedules that family is in to get the same value.\n"
        "Tick \"Override Parameter Default Value?\" to make the value the parameter's default for "
        "everything that doesn't override it.\n"
        "Formula and Group Under changes only offer the parameter checkbox, since schedules can't "
        "hold them."
    )),
    ("Renames", (
        "Overrides follow parameter and family renames, including parameter names used inside "
        "formula overrides."
    )),
    # Keep in step with decisions.md "Who owns what: sections and schedules" (user, 2026-12-23).
    ("Sections and Schedules", (
        "The section owns: which columns it has, their order, its caption and header groups, its column "
        "headers, and whether a column it adds starts hidden. Changing these asks whether to update the "
        "section, which changes every schedule using it.\n"
        "The schedule owns: where the section sits among its columns, which of the section's columns it "
        "shows or hides (a section comes whole: Remove Parameter on one asks to hide it here or remove it "
        "from the section), its own headers, widths and unit formats, and its own captions over the "
        "section's groups.\n"
        "In the Schedule Builder the Section row shows each section over its columns. Click a section to "
        "select it; Move Left and Move Right then move the whole section past the next section, group or "
        "column. Right-click a section to open it, see the columns left out, or stop using it.\n"
        "From Revit (Sync with Revit): a removed section column is hidden in the schedule; a changed header, "
        "width, hidden setting or caption becomes the schedule's own; a whole section moved is the "
        "schedule's; a column added inside a section goes after it, as the schedule's own; and keeping "
        "Revit's order inside a section changes the section, for every schedule using it."
    )),
)


class DDMGUI(
    SectionWindows, CombinedParamWindows, FormulaBuilderWindows, WidthReviewWindows, ScheduleImportWindows, SheetPartsWindows, ScheduleBuilderWindows,
    LinkerWindows,
    RevitSyncWindows, SyncFromRevitWindows, FamilySyncWindows, ScheduleNotesWindows,
):
    """Tkinter review/edit GUI over a parameter ``Catalog``.

    The catalog is the source of truth. The tables are views rebuilt from it after
    every change, and edits go through model methods, so an invalid edit is
    rejected with an error instead of being stored.
    """

    _default_grid_column_width_in = DEFAULT_GRID_COLUMN_WIDTH_IN

    _table_columns = {
        "params": list(PARAM_COLUMNS),
        # Parameters: the family's own parameters; click for the Family Parameters window (user, 2026-12-23).
        # Schedules: the schedules each family is on (shown only; link families in the Schedule Builder).
        "families": [column for column in FAMILY_COLUMNS if column != "status"][:-1]
        + ["parameters", "schedules", "linker_role", "status", "validation_message"],
    }
    # Worked out from the database, so shown but never edited.
    _shown_only_columns = {"status", "validation_message", "guid", "schedules", "parameters"}
    # The Families tab's Linker Role choices: Auto works the role out (Catalog.linker_family).
    _linker_role_choices = ["Auto", "Primary", "Linked"]

    _display_labels = {
        "name": "Name",
        "header_text": "Default Header",
        "header_text_override": "Schedule Header Override",
        "grid_column_width": "Default Column Width (in)",
        "grid_column_width_override": "Schedule Width Override (in)",
        "unit_format": "Default Unit Format",
        "dtype": "Data Type",
        "group_under": "Default Group Under",
        "formula": "Default Formula",
        "instance_param": "Instance or Type",
        "default_value": "Type/Default Value",
        "status": "Status",
        "validation_message": "Validation Message",
        "client": "Client",
        "country": "Country",
        "category": "Category",
        "description": "Description",
        "family_name": "Family Name",
        "schedules": "Schedules",
        "parameters": "Parameters",
        "linker_role": "Linker Role",
        "parameter_name": "Parameter Name",
        "group_name": "Group Name",
        "override_entry": "Override Entry",
        "family_count": "Family Count",
        "parameter_count": "Parameter Count",
        "guid": "GUID",
    }

    _schedule_summary_columns = ["name", "family_count", "parameter_count", "status", "validation_message"]

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f"DDM Review {APP_VERSION}")
        self.root.geometry("1360x820")
        self.root.minsize(1100, 700)

        style = ttk.Style(self.root)
        style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"), foreground="#1f2937")
        style.configure("Section.TLabel", font=("Segoe UI", 11, "bold"), foreground="#374151")
        style.configure("Action.TButton", font=("Segoe UI", 10, "bold"))
        style.configure("Status.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Main.TNotebook.Tab", font=("Segoe UI", 11, "bold"), padding=(12, 6))
        apply_table_style(self.root)

        self.catalog = Catalog()
        # One undo history for the whole database, whatever window changes it (user, 2026-12-11).
        self.history = History()
        self._restoring_history = False
        self._undo_windows = []
        self.load_issues: List[str] = []
        self.warning_text = None
        self.param_tree = None
        self.family_tree = None
        self.group_tree = None
        self.checkpoint_path = DEFAULT_CHECKPOINT_PATH

        self.build_ui()
        startup_path = (
            DEFAULT_CHECKPOINT_PATH
            if DEFAULT_CHECKPOINT_PATH.exists()
            else STARTER_DATABASE_PATH
        )
        self.load_checkpoint(str(startup_path))
        self.checkpoint_path = DEFAULT_CHECKPOINT_PATH
        self._show_database_location()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        if startup_path == STARTER_DATABASE_PATH and FROZEN and self.warning_text is not None:
            # The bundled copy unpacks to a temporary folder; say what it is instead.
            self.warning_text.delete("1.0", "2.0")
            self.warning_text.insert(
                "1.0", f"First launch: opened the master database. Save keeps your copy in {DEFAULT_CHECKPOINT_PATH}\n"
            )

    # --- views on the catalog -------------------------------------------------

    @property
    def params_df(self) -> pd.DataFrame:
        return params_table(self.catalog)

    @property
    def families_df(self) -> pd.DataFrame:
        return families_table(self.catalog)

    @property
    def family_param_links_df(self) -> pd.DataFrame:
        return links_table(self.catalog)

    @property
    def family_groups_df(self) -> pd.DataFrame:
        return entries_table(self.catalog)

    @property
    def schedule_header_groups(self) -> dict:
        return header_groups_by_schedule(self.catalog)

    # --- layout -----------------------------------------------------------------

    def build_ui(self):
        install_mouse_wheel(self.root)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        header = ttk.Frame(self.root, padding=(12, 12, 12, 6))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        ttk.Label(header, text="DDM Review", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        self.undo_bar = self.add_undo_controls(self.root, header)
        self.undo_bar.grid(row=0, column=1, sticky="e")

        toolbar = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        toolbar.grid(row=1, column=0, sticky="ew")

        ttk.Button(toolbar, text="Validate", command=self.validate_all, style="Action.TButton").pack(side="left", padx=(0, 8))
        ttk.Button(
            toolbar, text="Revit Macro Settings", command=self.open_macro_settings, style="Action.TButton",
        ).pack(side="left")
        ttk.Button(
            toolbar, text="Install Revit Add-in...", command=self.install_revit_addin, style="Action.TButton",
        ).pack(side="left", padx=(8, 0))
        self.sync_button = ttk.Button(
            toolbar, text="Sync with Revit...", command=self.open_sync_from_revit, style="Action.TButton",
        )
        self.sync_button.pack(side="left", padx=(8, 0))
        # How many schedules differ from Revit's latest send, kept up to date (user, 2026-12-28).
        self.root.after(1000, self._watch_sync_file)
        ttk.Button(toolbar, text="Create GitHub Ticket", command=self.open_new_ticket).pack(side="right")
        ttk.Button(toolbar, text="Check for Updates...", command=self.check_for_updates).pack(side="right", padx=(0, 8))

        self.notebook = ttk.Notebook(self.root, style="Main.TNotebook")
        self.notebook.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 8))

        self.params_tab = ttk.Frame(self.notebook)
        self.family_tab = ttk.Frame(self.notebook)
        self.schedules_tab = ttk.Frame(self.notebook)
        self.sections_tab = ttk.Frame(self.notebook)
        self.combined_tab = ttk.Frame(self.notebook)

        self.notebook.add(self.params_tab, text="Parameters")
        self.notebook.add(self.family_tab, text="Families")
        if FEATURES["linker"]:
            # Linker IDs live in the Revit project; the add-in sends them here (ddm_linker).
            self.notebook.add(self._build_linker_tab(self.notebook), text="Linker")
        self.notebook.add(self.schedules_tab, text="Schedules")
        self.notebook.add(self.sections_tab, text="Schedule Sections")
        self.notebook.add(self.combined_tab, text="Combined Parameters")

        self._build_data_table(self.params_tab, "params")
        self._build_data_table(self.family_tab, "families")
        self._build_data_table(self.schedules_tab, "groups")
        self._build_data_table(self.sections_tab, "sections")
        self._build_data_table(self.combined_tab, "combined")

        self._configure_detail_clicks()

        validation_header = ttk.Label(self.root, text="Messages", style="Section.TLabel")
        validation_header.grid(row=3, column=0, sticky="w", padx=12, pady=(0, 4))

        self.warning_text = tk.Text(self.root, height=8, wrap="word", padx=10, pady=8, bg="#f8fafc", borderwidth=1, relief="solid")
        self.warning_text.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 12))

        self.file_actions = ttk.Frame(self.root, padding=(12, 0, 12, 12))
        self.file_actions.grid(row=5, column=0, sticky="ew")
        self.file_actions.columnconfigure(0, weight=1)
        location = ttk.Frame(self.file_actions)
        location.grid(row=0, column=0, sticky="w")
        ttk.Button(location, text="Database Location...", command=self.choose_database_location).pack(side="left")
        self.database_label = ttk.Label(location, foreground="#6b7280")
        self.database_label.pack(side="left", padx=(8, 8))
        ttk.Button(self.file_actions, text="Load", command=self.open_database, style="Action.TButton").grid(
            row=0, column=1, padx=(0, 8)
        )
        ttk.Button(self.file_actions, text="Save", command=self.save_checkpoint, style="Action.TButton").grid(
            row=0, column=2, padx=(0, 8)
        )
        ttk.Button(self.file_actions, text="Save As...", command=self.save_checkpoint_as, style="Action.TButton").grid(
            row=0, column=3, padx=(0, 8)
        )
        ttk.Button(
            self.file_actions, text="Import Excel...", command=self.import_excel_from_button, style="Action.TButton",
        ).grid(row=0, column=4)

    def _show_messages(self, lines: Sequence[str]):
        if self.warning_text is None:
            return
        self.warning_text.delete("1.0", tk.END)
        self.warning_text.insert("1.0", "\n".join(lines))

    def _append_message(self, line: str):
        if self.warning_text is not None:
            self.warning_text.insert(tk.END, f"\n{line}")
            self.warning_text.see(tk.END)

    # --- exports ----------------------------------------------------------------

    def _generate_revit_schedule_macro_file(self):
        """Write the schedule macro next to the save; install it in the user's macro module and build it.

        With a window, the build runs in the background so the app stays usable; a save
        made while a build is running installs its macro once that build finishes.
        """
        module = self._macro_module_for_save()
        try:
            output_path = get_database_output_paths(self.checkpoint_path)["macro"]
            source = generate_schedule_macro_source(
                self.catalog, Path(self.checkpoint_path).name,
                sync_path=get_revit_sync_path(Path(self.checkpoint_path).resolve()),
                schedule_data_path=Path(get_database_output_paths(self.checkpoint_path)["schedule_data"]).resolve(),
                **({"namespace": module.namespace} if module else {}),
            )
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(source, encoding="utf-8")
        except (OSError, ValueError) as exc:
            self._show_macro_generation_failure(exc)
            return
        self._append_message(f"Generated Revit schedule macro: {output_path}")
        if module is None:
            return
        if getattr(self, "_macro_build_thread", None) is not None:
            # Installing now would change the macro under the running build.
            self._pending_macro_install = (source, module)
            self._append_message(
                f"The {module.name} module is still building; this save's macro will be installed "
                "and built when it finishes."
            )
            return
        self._install_and_build_macro(source, module)

    def _show_macro_generation_failure(self, exc):
        messagebox.showerror(
            "Schedule Macro Generation Failed",
            f"The database was saved, but the Revit schedule macro could not be generated:\n{exc}",
            parent=getattr(self, "root", None),
        )

    def _install_and_build_macro(self, source: str, module):
        try:
            installed_path, removed_paths = install_macro(source, module.source_dir)
        except OSError as exc:
            self._show_macro_generation_failure(exc)
            return
        if installed_path is None:
            return
        for removed_path in removed_paths:
            self._append_message(f"Removed older generated macro: {removed_path}")
        root = getattr(self, "root", None)
        if root is None:
            # No window (tests, scripts): build here and now.
            self._append_message(f"Installed the schedule macro in {installed_path}. Building {module.name}...")
            self._finish_macro_build(module, *build_module(module))
            return

        self._append_message(
            f"Installed the schedule macro in {installed_path}. Building {module.name} in the background; "
            "keep working, and its messages will show here when it's done."
        )
        outcome = {}

        def build():
            try:
                outcome["result"] = build_module(module)
            except Exception as exc:  # noqa: BLE001 - reported in Messages rather than lost in the thread
                outcome["result"] = (False, [f"The {module.name} module couldn't be built: {exc}"])

        thread = threading.Thread(target=build, name="macro-build", daemon=True)
        self._macro_build_thread = thread
        thread.start()

        def check():
            # Tk isn't thread-safe: the window only hears about the build from its own thread.
            if thread.is_alive():
                root.after(self._macro_build_poll_ms, check)
                return
            self._macro_build_thread = None
            self._finish_macro_build(module, *outcome["result"])

        root.after(self._macro_build_poll_ms, check)

    _macro_build_poll_ms = 250

    def _finish_macro_build(self, module, succeeded: bool, build_messages: Sequence[str]):
        for line in build_messages:
            self._append_message(line)
        if not succeeded:
            self._show_macro_build_failure(module, build_messages)
        pending = getattr(self, "_pending_macro_install", None)
        if pending is not None:
            self._pending_macro_install = None
            self._install_and_build_macro(*pending)
        elif getattr(self, "_close_when_built", False):
            self.root.destroy()

    def _macro_module_for_save(self):
        """The macro module Save installs into, or ``None`` (with a message saying why).

        The user's choice is remembered; with only one module on the machine it is used,
        and with several the user is asked once.
        """
        modules = find_macro_modules(MACROS_ROOT)
        module = chosen_module(modules, USER_SETTINGS_PATH)
        if module is not None:
            return module
        if not modules:
            self._append_message(
                "No Revit 2025 (or later) application macro module was found, so the schedule macro "
                "wasn't installed. Create one in Revit (Manage > Macro Manager > Application > Module, "
                "C#), then save again."
            )
            return None
        if len(modules) == 1:
            choose_module(modules[0], USER_SETTINGS_PATH)
            self._append_message(f"Using {modules[0].label} for the schedule macro (the only macro module found).")
            return modules[0]
        if getattr(self, "root", None) is not None:
            module = self.open_macro_settings(modules)
            if module is not None:
                return module
        self._append_message(
            "The schedule macro wasn't installed: choose a macro module with Revit Macro Settings, then save again."
        )
        return None

    # --- Revit add-in ---------------------------------------------------------------

    def install_revit_addin(self):
        """Install Revit Add-in...: install the add-in for each Revit here that this copy has a build for."""
        installed, messages = install_all()
        for message in messages:
            self._append_message(message)
        show = messagebox.showinfo if installed else messagebox.showwarning
        show("Install Revit Add-in", "\n\n".join(messages), parent=getattr(self, "root", None))
        if installed:
            self._record_for_revit_addin(addin_app_version=APP_VERSION)
        return installed

    def refresh_revit_addin(self):
        """On start: bring the installed add-in up to this copy's build, so updating the app updates it too.
        That's on the first start of a new version, and whenever the installed add-in isn't this copy's build
        (user, 2026-12-21: a rebuild from build_addin.py never reached Revit). Returns the refreshed years."""
        new_version = self._addin_setting("addin_app_version") != APP_VERSION
        try:
            outdated = outdated_installs()
        except OSError:
            outdated = []
        if not new_version and not outdated:
            return []
        refreshed, problems = refresh_installed()
        if refreshed:
            self._append_message("Updated the Revit add-in for Revit " + ", ".join(map(str, refreshed)) + ".")
        if problems:
            lead = ("The program is updated, but its Revit add-in isn't yet:" if new_version
                    else "There's a newer build of the Revit add-in, but it isn't installed yet:")
            messagebox.showwarning(
                "Update the Revit Add-in",
                lead + "\n\n" + "\n\n".join(problems) + "\n\nThen click Install Revit Add-in...",
                parent=getattr(self, "root", None),
            )
        else:
            self._record_for_revit_addin(addin_app_version=APP_VERSION)
        return refreshed

    # --- updates ------------------------------------------------------------------

    _update_poll_ms = 250

    def _in_background(self, work, done):
        """Run ``work()`` off the window's thread, then ``done(result, error)`` on it (Tk isn't
        thread-safe). ``error`` is the ``UpdateError`` message, if any."""
        outcome = {}

        def run():
            try:
                outcome["result"] = work()
            except UpdateError as exc:
                outcome["error"] = str(exc)
            except Exception as exc:  # noqa: BLE001 - shown rather than lost in the thread
                outcome["error"] = f"Something went wrong: {exc}"

        thread = threading.Thread(target=run, name="update", daemon=True)
        thread.start()

        def check():
            if thread.is_alive():
                self.root.after(self._update_poll_ms, check)
                return
            done(outcome.get("result"), outcome.get("error"))

        self.root.after(self._update_poll_ms, check)

    def check_for_updates(self, quiet=False):
        """Check for Updates...: ask GitHub for a newer release and offer it. ``quiet`` (at startup)
        says nothing unless there is one."""
        self._in_background(available_update, lambda release, error: self._offer_update(release, error, quiet))

    def _offer_update(self, release, error, quiet=False):
        """Returns True when the user chose to update."""
        root = getattr(self, "root", None)
        if error:
            if not quiet:
                messagebox.showwarning("Check for Updates", error, parent=root)
            return False
        if release is None:
            if not quiet:
                messagebox.showinfo("Check for Updates", f"You have the latest version ({APP_VERSION}).", parent=root)
            return False
        notes = release["notes"]
        if len(notes) > 1200:
            notes = notes[:1200].rstrip() + "..."
        intro = f"Version {release['version']} is available. You have {APP_VERSION}."
        if not FROZEN:
            messagebox.showinfo(
                "Update Available", f"{intro}\n\nYou're running the source code: get it with git pull.", parent=root)
            return False
        if not messagebox.askyesno(
            "Update Available",
            f"{intro}\n\n{notes + chr(10) + chr(10) if notes else ''}Update now? It downloads the new version "
            "and restarts the program, which then updates the Revit add-in too. Close Revit first.",
            parent=root,
        ):
            return False
        if not self._confirm_unsaved_changes("updating"):
            return False
        self._append_message(f"Downloading version {release['version']}...")
        exe_path = Path(sys.executable)
        self._in_background(lambda: install_update(release, exe_path), self._finish_update)
        return True

    def _finish_update(self, exe_path, error):
        if error:
            messagebox.showwarning("Update", error, parent=getattr(self, "root", None))
            self._append_message(error)
            return
        restart(exe_path)
        self.root.destroy()

    @staticmethod
    def _app_command():
        """How to start this app again: the .exe, or Python running this script."""
        if FROZEN:
            return [sys.executable]
        python = Path(sys.executable)
        windowed = python.with_name("pythonw.exe")
        return [str(windowed if windowed.exists() else python), str(Path(__file__).resolve())]

    def _addin_setting(self, key):
        """A value the app shares with the Revit add-in in settings.json, or ``None``."""
        return load_settings(USER_SETTINGS_PATH).get(key)

    def _record_for_revit_addin(self, **values):
        """Tell the Revit add-in where things are, in the settings file it shares with the app."""
        try:
            settings = load_settings(USER_SETTINGS_PATH)
            if all(settings.get(key) == value for key, value in values.items()):
                return
            settings.update(values)
            save_settings(settings, USER_SETTINGS_PATH)
        except (OSError, ValueError):
            pass  # the add-in then asks for the file itself

    def open_macro_settings(self, modules=None):
        """Ask which macro module gets the schedule macro. Returns the chosen module, or ``None``."""
        if modules is None:
            modules = find_macro_modules(MACROS_ROOT)
        root = getattr(self, "root", None)
        if not modules:
            messagebox.showinfo(
                "Revit Macro Settings",
                "No Revit 2025 (or later) application macro module was found.\n\nCreate one in Revit: "
                "Manage > Macro Manager > Application > Module (C#). Then open these settings again.",
                parent=root,
            )
            return None
        current = chosen_module(modules, USER_SETTINGS_PATH)

        dialog = tk.Toplevel(root)
        dialog.title("Revit Macro Settings")
        owned(dialog, root)
        dialog.geometry("520x220")
        ttk.Label(dialog, text="Install the Schedule Macro In", style="Section.TLabel").pack(anchor="w", padx=10, pady=(10, 4))
        ttk.Label(
            dialog, wraplength=490, justify="left",
            text="Save writes CreateSchedulesFromDatabase into this Revit application macro module "
                 "and builds it, so it appears in Revit's Macro Manager.",
        ).pack(anchor="w", padx=10)
        labels = [module.label for module in modules]
        combo = SearchableCombobox(dialog, values=labels, state="readonly")
        combo.set(current.label if current else labels[0])
        combo.pack(fill="x", padx=10, pady=10)
        result = {"module": None}

        def use():
            module = modules[labels.index(combo.get())]
            choose_module(module, USER_SETTINGS_PATH)
            result["module"] = module
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", side="bottom", padx=10, pady=8)
        ttk.Button(buttons, text="Use This Module", command=use).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=(0, 6))
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        grab(dialog)
        dialog.wait_window()
        if result["module"] is not None:
            self._append_message(f"The schedule macro will be installed in {result['module'].label}.")
        return result["module"]

    # Most build errors a pop-up lists; the rest are only in Messages.
    _max_popup_build_errors = 10

    def _show_macro_build_failure(self, module, build_messages: Sequence[str]):
        """Pop up the build errors, so a failed build isn't missed among the save messages."""
        details = list(build_messages[:-1])
        shown = details[:self._max_popup_build_errors]
        if len(details) > len(shown):
            shown.append(f"... and {len(details) - len(shown)} more (see Messages).")
        messagebox.showerror(
            "Macro Build Failed",
            f"The database was saved, but the {module.name} module didn't build, so Revit's Macro "
            "Manager still has the previous build of CreateSchedulesFromDatabase.\n\n"
            + "\n".join(shown or build_messages),
            parent=getattr(self, "root", None),
        )

    def _generate_rfps_file(self):
        try:
            output_paths = get_database_output_paths(self.checkpoint_path)
            output_path = output_paths["rfps"]
            content = generate_rfps_content(
                self.families_df,
                self.family_param_links_df,
                self.params_df,
                shared_parameter_file_name=output_paths["shared_parameters"].name,
            )
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                content,
                encoding="utf-8",
                newline="",
            )
            # The older export, one template per schedule, kept beside it.
            schedules_path = output_paths["rfps_schedules"]
            schedules_content = generate_rfps_schedules_content(
                [(schedule.name, [param.name for param in schedule.params]) for schedule in self.catalog.schedules],
                self.params_df,
                shared_parameter_file_name=output_paths["shared_parameters"].name,
            )
            schedules_path.write_text(schedules_content, encoding="utf-8", newline="")
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "RF Tools Export Failed",
                f"The database was saved, but the RF Tools parameter scheduler file "
                f"could not be generated:\n{exc}",
                parent=getattr(self, "root", None),
            )
            return
        self._append_message(f"Generated RF Tools parameter scheduler file (families): {output_path}")
        self._append_message(f"Generated RF Tools parameter scheduler file (schedules): {schedules_path}")

    def _generate_schedule_data_file(self):
        """The schedules file the Revit add-in builds from, next to the save."""
        try:
            output_path = get_database_output_paths(self.checkpoint_path)["schedule_data"]
            data = generate_schedule_data(
                self.catalog, Path(self.checkpoint_path).name,
                shared_parameter_file=Path(get_database_output_paths(self.checkpoint_path)["shared_parameters"]).resolve(),
            )
            output_path.parent.mkdir(parents=True, exist_ok=True)
            # Through a temporary file, so the add-in never reads a half-written one.
            temporary = output_path.with_name(output_path.name + ".tmp")
            temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            temporary.replace(output_path)
            # The add-in asks about the save in Revit: let its question come to the front.
            allow_revit_forward()
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "Schedules File Export Failed",
                f"The database was saved, but the schedules file for the Revit add-in "
                f"could not be written:\n{exc}",
                parent=getattr(self, "root", None),
            )
            return
        self._append_message(f"Generated schedules file for the Revit add-in: {output_path}")
        self._record_for_revit_addin(
            schedule_data_path=str(Path(output_path).resolve()),
            revit_sync_path=str(get_revit_sync_path(Path(self.checkpoint_path).resolve())),
        )

    def _generate_shared_parameter_file(self):
        try:
            output_path = get_database_output_paths(self.checkpoint_path)["shared_parameters"]
            content = generate_shared_parameter_content(self.params_df)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(content, encoding="utf-16", newline="")
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "Shared Parameter Export Failed",
                f"The database was saved, but the Revit shared parameter file "
                f"could not be generated:\n{exc}",
                parent=getattr(self, "root", None),
            )
            return
        self._append_message(f"Generated Revit shared parameter file: {output_path}")

    # --- tables -----------------------------------------------------------------

    @staticmethod
    def _humanize_column_name(column_name: str) -> str:
        if column_name in DDMGUI._display_labels:
            return DDMGUI._display_labels[column_name]
        return column_name.replace("_", " ").title()

    # --- copy and paste in the main tables ------------------------------------------

    def _bind_table_clipboard(self, tree: ttk.Treeview, table_name: str):
        """Ctrl+C, Ctrl+V and a right-click menu on a main table.

        Clicking a cell remembers it. Ctrl+C copies that cell, or, with several rows selected,
        the rows as tab-separated lines (as Excel pastes them). Ctrl+V on the Parameters and
        Families tabs puts the clipboard into the clicked cell, as an edit there would.
        """
        tree._ddm_cell = None

        def remember(event):
            row_id, column = tree.identify_row(event.y), tree.identify_column(event.x)
            if row_id and column:
                tree._ddm_cell = (row_id, int(column[1:]) - 1)

        tree.bind("<Button-1>", remember, add="+")
        for key in ("<Control-c>", "<Control-C>"):
            tree.bind(key, lambda _event: self._copy_from_table(tree) and "break")
        for key in ("<Control-v>", "<Control-V>"):
            tree.bind(key, lambda _event: self._paste_into_table(tree, table_name) and "break")

        def right_click(event):
            remember(event)
            row_id = tree.identify_row(event.y)
            if row_id and row_id not in tree.selection():
                tree.selection_set(row_id)
            pastable = table_name in ("params", "families") and tree._ddm_cell is not None
            menu = context_menu(tree, [
                ("Copy Cell", (lambda: self._copy_from_table(tree, rows=False)) if tree._ddm_cell else None),
                ("Copy Rows", (lambda: self._copy_from_table(tree, rows=True)) if tree.selection() else None),
                ("Paste", (lambda: self._paste_into_table(tree, table_name)) if pastable else None),
            ])
            tree._ddm_menu = menu  # for tests
            menu.tk_popup(event.x_root, event.y_root)

        tree.bind("<Button-3>", right_click, add="+")

    def _copy_from_table(self, tree: ttk.Treeview, rows=None) -> bool:
        """Copy the clicked cell, or the selected rows (``rows=None``: the rows when several are selected)."""
        selection = tree.selection()
        if rows is None:
            rows = len(selection) > 1 or tree._ddm_cell is None
        if rows:
            if not selection:
                return False
            text = rows_as_text(tree.item(row_id, "values") for row_id in selection)
        else:
            row_id, column = tree._ddm_cell
            if not tree.exists(row_id):
                return False
            values = tree.item(row_id, "values")
            text = str(values[column]) if column < len(values) else ""
        copy_text(tree, text)
        return True

    def _paste_into_table(self, tree: ttk.Treeview, table_name: str) -> bool:
        """Put the clipboard's first value into the clicked cell of the Parameters or Families tab."""
        text = paste_text(tree)
        if text is None or table_name not in ("params", "families") or tree._ddm_cell is None:
            return False
        row_id, column = tree._ddm_cell
        if not tree.exists(row_id):
            return False
        self._finish_tree_cell_edit(False)
        field_name = self._get_table_columns(table_name)[column]
        text = text.split("\n")[0].split("\t")[0].strip("\r")
        if self._value_set_by_formula(table_name, row_id, field_name):
            return False
        if table_name == "params" and field_name == "formula":
            param = self.catalog.params[int(row_id)]
            # A formula goes through the Formula Builder, which only saves a valid one.
            builder = self.open_formula_builder(
                param.formula or "", lambda formula: self._apply_cell_value("params", int(row_id), "formula", formula),
                param_name=param.name,
                context="Parameter Default Formula: used by every family and schedule unless they override it.",
            )
            builder.text.delete("1.0", "end")
            builder.text.insert("1.0", text)
            builder.check()
            return True
        try:
            self._apply_cell_value(table_name, int(row_id), field_name, text)
        except ValueError as exc:
            messagebox.showerror("Invalid value", str(exc), parent=self.root)
            return False
        return True

    def _get_table_columns(self, table_name: str):
        columns = DDMGUI._table_columns[table_name]
        if not FEATURES["linker"]:
            columns = [column for column in columns if column != "linker_role"]
        return columns

    def _value_set_by_formula(self, table_name: str, row_id, field_name: str) -> bool:
        """A Parameters tab Default Value its Default Formula sets (shown as Formula in Use): not editable."""
        return (table_name == "params" and field_name == "default_value"
                and bool(self.catalog.params[int(row_id)].formula))

    def open_new_ticket(self):
        """Open a new GitHub issue in the browser, with the app version filled in."""
        url = NEW_ISSUE_URL + "?" + urllib.parse.urlencode({"body": f"App Version: {APP_VERSION}\n\n"})
        if not webbrowser.open(url):
            messagebox.showinfo("Create GitHub Ticket", f"Couldn't open a browser. Create the ticket here:\n{NEW_ISSUE_URL}")

    def _build_schedule_summary_df(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "name": schedule.name,
                    "family_count": len(schedule.fams),
                    "parameter_count": len(schedule.params),
                    "status": schedule.status,
                    "validation_message": schedule.validation_message,
                }
                for schedule in self.catalog.schedules
            ],
            columns=self._schedule_summary_columns,
        )

    def _build_data_table(self, parent: ttk.Frame, table_name: str):
        self._build_search_bar(parent, table_name)
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        if table_name == "params":
            columns = self._get_table_columns("params")
            tree = ttk.Treeview(frame, columns=columns, show="headings")
            for col in columns:
                tree.heading(col, text=self._humanize_column_name(col))
                tree.column(col, width=150, anchor="w")
            self.param_tree = tree
            tree.bind("<<TreeviewSelect>>", lambda _event: self._update_copy_param_button(), add="+")
        elif table_name == "families":
            columns = self._get_table_columns("families")
            tree = ttk.Treeview(frame, columns=columns, show="headings")
            for col in columns:
                tree.heading(col, text=self._humanize_column_name(col))
                tree.column(col, width=170, anchor="w")
            self.family_tree = tree
        elif table_name == "sections":
            columns = self._section_summary_columns
            tree = ttk.Treeview(frame, columns=columns, show="headings")
            for col in columns:
                tree.heading(col, text=self._humanize_column_name(col))
                tree.column(col, width=180 if col in ("name", "caption") else 120, anchor="w")
            self.section_tree = tree
        elif table_name == "combined":
            columns = self._combined_summary_columns
            tree = ttk.Treeview(frame, columns=columns, show="headings")
            for col in columns:
                tree.heading(col, text=self._humanize_column_name(col))
                tree.column(col, width=360 if col == "pattern" else 160 if col in ("name", "header") else 110, anchor="w")
            self.combined_tree = tree
        else:
            columns = self._schedule_summary_columns
            tree = ttk.Treeview(frame, columns=columns, show="headings")
            for col in columns:
                tree.heading(col, text=self._humanize_column_name(col))
                width = 180 if col == "name" else 120
                tree.column(col, width=width, anchor="w")
            self.group_tree = tree

        self._bind_table_edit_events(tree, table_name)
        self._bind_table_clipboard(tree, table_name)

        y_scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        tree._ddm_heading_font = tkfont.Font(
            root=self.root,
            font=ttk.Style(self.root).lookup("Treeview.Heading", "font"),
        )
        tree._ddm_heading_columns = list(columns)
        tree._ddm_heading_line_count = 1
        if not hasattr(self, "_table_heading_trees"):
            self._table_heading_trees = []
        self._table_heading_trees.append(tree)
        tree.bind(
            "<ButtonRelease-1>",
            lambda _event, table=tree: self._update_table_heading_wrap(table),
            add="+",
        )
        tree.bind(
            "<B1-Motion>",
            lambda event, table=tree: self._schedule_table_heading_wrap(table, event),
            add="+",
        )
        tree._ddm_sort = None
        for col in columns:
            tree.heading(col, command=lambda table=tree, column=col: self._sort_table(table, column))
        # Last, so the handlers above still run before it ends a drag's default handling.
        tree._ddm_resizer = ColumnResizer(tree)
        self._update_table_heading_wrap(tree)

        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)

    def _build_search_bar(self, parent: ttk.Frame, table_name: str):
        """A Search box over a main table: rows show only when they contain every word typed."""
        if not hasattr(self, "_search_vars"):
            self._search_vars = {}
            self._search_counts = {}
        bar = ttk.Frame(parent)
        bar.pack(fill="x", padx=8, pady=(8, 4))
        ttk.Label(bar, text="Search:").pack(side="left", padx=(0, 6))
        search_var = tk.StringVar()
        entry = ttk.Entry(bar, textvariable=search_var, width=40)
        entry.pack(side="left")
        entry.bind("<Escape>", lambda _event: search_var.set(""))
        ttk.Button(bar, text="Clear", command=lambda: search_var.set("")).pack(side="left", padx=(6, 0))
        count = ttk.Label(bar, text="")
        count.pack(side="left", padx=(12, 0))
        if table_name == "params":
            ttk.Button(bar, text="Add Parameter...", command=self._open_param_name_builder).pack(side="right")
            # Duplicate Parameter... (was Copy Parameter..., renamed 2026-12-28): the Add Parameter window, filled in from the selected parameter
            # (user, 2026-12-14). Grayed out unless one parameter is selected.
            self._copy_param_button = ttk.Button(bar, text="Duplicate Parameter...", command=self._copy_selected_param)
            self._copy_param_button.pack(side="right", padx=(0, 6))
            self._copy_param_button.state(["disabled"])
            ttk.Button(bar, text="Delete Parameters...", command=self._delete_selected_params).pack(
                side="right", padx=(0, 6))
            ttk.Button(bar, text="Column Widths From Revit...", command=lambda: self.open_sync_from_revit("widths")).pack(
                side="right", padx=(0, 6))
        elif table_name == "families":
            ttk.Button(bar, text="Add Family...", command=self._open_add_family_window).pack(side="right")
            # Duplicate Family... (user, 2026-12-28), as Duplicate Schedule... does on the Schedules tab.
            ttk.Button(bar, text="Duplicate Family...", command=self._duplicate_selected_family).pack(
                side="right", padx=(0, 6))
            ttk.Button(bar, text="Delete Families...", command=self._delete_selected_families).pack(
                side="right", padx=(0, 6))
            ttk.Button(bar, text="Family Parameters...",
                       command=self._remove_params_from_selected_family).pack(side="right", padx=(0, 6))
        elif table_name == "sections":
            ttk.Button(bar, text="Add Section...", command=self.open_section_window).pack(side="right")
        elif table_name == "combined":
            ttk.Button(bar, text="Add Combined Parameter...", command=self.open_combined_window).pack(side="right")
        elif table_name == "groups":
            ttk.Button(bar, text="Duplicate Schedule...", command=self._duplicate_selected_schedule).pack(side="right")
            ttk.Button(bar, text="Delete Schedules...", command=self._delete_selected_schedules).pack(
                side="right", padx=(0, 6))
            ttk.Button(bar, text="Import From Revit...", command=lambda: self.open_sync_from_revit("new")).pack(
                side="right", padx=(0, 6))
        self._search_vars[table_name] = search_var
        self._search_counts[table_name] = count
        search_var.trace_add("write", lambda *_args: self.render_tables())

    def _search_text(self, table_name: str) -> str:
        search_var = getattr(self, "_search_vars", {}).get(table_name)
        return search_var.get() if search_var is not None else ""

    def _schedule_table_heading_wrap(self, tree: ttk.Treeview, event):
        if tree.identify_region(event.x, event.y) == "separator":
            tree.after_idle(lambda: self._update_table_heading_wrap(tree))

    def _update_table_heading_wrap(self, tree: ttk.Treeview):
        font = getattr(tree, "_ddm_heading_font", None)
        columns = getattr(tree, "_ddm_heading_columns", ())
        if font is None:
            return
        max_line_count = 1
        for column in columns:
            label = self._humanize_column_name(column) + sort_mark(getattr(tree, "_ddm_sort", None), column)
            width = max(1, int(tree.column(column, "width")) - DEFAULT_TABLE_VIEW.heading_margin)
            lines = _wrap_text_segment(label, width, font)
            max_line_count = max(max_line_count, len(lines))
            wrapped_label = "\n".join(lines)
            tree.heading(column, text=wrapped_label, anchor="n")
        tree._ddm_heading_line_count = max_line_count

        if not hasattr(self, "_table_heading_style"):
            self._table_heading_style = ttk.Style(self.root)
        heading_line_count = max(
            (
                getattr(table, "_ddm_heading_line_count", 1)
                for table in getattr(self, "_table_heading_trees", [])
            ),
            default=max_line_count,
        )
        line_height = font.metrics("linespace")
        top_padding = 2
        bottom_padding = top_padding + (heading_line_count - 1) * line_height
        self._table_heading_style.configure(
            "Treeview.Heading",
            padding=(6, top_padding, 6, bottom_padding),
        )
        tree.update_idletasks()

    def _configure_detail_clicks(self):
        if self.family_tree is not None:
            # One click edits the cell in place; two clicks open the family window.
            # One click edits a cell in place; on a name it opens the Family Name Builder.
            self.family_tree.bind("<Button-1>", lambda event: self._on_tree_click(event, "families"), add="+")
        if self.group_tree is not None:
            self.group_tree.bind("<Double-1>", self._open_selected_schedule_window)
        if self.section_tree is not None:
            self.section_tree.bind("<Double-1>", self._open_selected_section_window)
        if self.combined_tree is not None:
            self.combined_tree.bind("<Double-1>", self._open_selected_combined_window)

    def _bind_table_edit_events(self, tree: ttk.Treeview, table_name: str):
        if tree is None:
            return
        if table_name in {"params"}:
            # One click edits the cell in place; two clicks open the edit pop-up.
            tree.bind("<Button-1>", lambda event, name=table_name: self._on_tree_click(event, name), add="+")
            tree.bind("<Double-1>", lambda event, name=table_name: self._on_tree_double_click(event, name))

    @staticmethod
    def _revit_dropdown_values(column_name: str):
        if column_name == "dtype":
            return sorted({str(value) for value in REVIT_DTYPE_TABLE["Data Types"].dropna().tolist()})
        if column_name == "group_under":
            return sorted({str(value) for value in REVIT_PROPERTY_PALLET_TABLE["Property Palette Display Name"].dropna().tolist()})
        if column_name == "category":
            return sorted({str(value) for value in REVIT_FAMILY_CATEGORY_TABLE["Category"].dropna().tolist()})
        if column_name == "instance_param":
            return ["Instance", "Type"]
        return None

    def _on_tree_double_click(self, event, table_name: str):
        self._cancel_pending_tree_edit()
        self._finish_tree_cell_edit(False)
        tree = self.param_tree if table_name == "params" else self.family_tree
        if tree is None:
            return

        row_id = tree.identify_row(event.y)
        if not row_id:
            return

        column_index = tree.identify_column(event.x)
        if not column_index:
            return

        try:
            column_number = int(column_index.replace("#", "")) - 1
        except ValueError:
            return

        columns = self._get_table_columns(table_name)
        if column_number < 0 or column_number >= len(columns):
            return

        row_index = int(row_id)
        current_value = tree.item(row_id, "values")[column_number] if column_number < len(tree.item(row_id, "values")) else ""
        field_name = columns[column_number]
        if field_name in self._shown_only_columns:
            return
        if self._value_set_by_formula(table_name, row_id, field_name):
            return
        if table_name == "params" and field_name in ("formula", "unit_format"):
            # A formula is always entered in the Formula Builder, and a unit format in its editor,
            # as on a single click.
            self._start_tree_cell_edit(tree, table_name, row_id, column_number)
            return
        dropdown_values = self._revit_dropdown_values(field_name)

        popup = tk.Toplevel(self.root)
        popup.title(f"Edit {self._humanize_column_name(field_name)}")
        owned(popup, self.root)
        grab(popup)
        popup.geometry("360x110")

        ttk.Label(popup, text=f"{self._humanize_column_name(field_name)}:", style="Section.TLabel").pack(anchor="w", padx=10, pady=(10, 4))

        if dropdown_values:
            widget = SearchableCombobox(popup, values=dropdown_values, state="readonly", width=40)
            widget.set("" if current_value is None else str(current_value))
            widget.pack(fill="x", padx=8, pady=8)
            widget.focus_set()

            def commit_edit():
                try:
                    self._apply_cell_value(table_name, row_index, field_name, widget.get())
                except ValueError as exc:
                    messagebox.showerror("Invalid value", str(exc), parent=popup)
                    return
                popup.destroy()

            widget.bind("<<ComboboxSelected>>", lambda _event: commit_edit())
            widget.bind("<Return>", lambda _event: commit_edit())
            return

        value_var = tk.StringVar(value="" if current_value is None else str(current_value))
        entry = ttk.Entry(popup, textvariable=value_var)
        entry.pack(fill="x", padx=8, pady=8)
        entry.focus_set()
        entry.selection_range(0, tk.END)

        # A rename opens a GUID prompt, which takes focus and fires <FocusOut>.
        committing = False

        def commit_edit():
            nonlocal committing
            if committing:
                return
            committing = True
            try:
                self._apply_cell_value(table_name, row_index, field_name, value_var.get())
            except ValueError as exc:
                messagebox.showerror("Invalid value", str(exc), parent=popup)
                committing = False
                return
            popup.destroy()

        entry.bind("<Return>", lambda _event: commit_edit())
        entry.bind("<FocusOut>", lambda _event: commit_edit())

    def render_tables(self):
        params = self.params_df
        # Shown as on the schedule window: Instance or Type, not true / false.
        params["instance_param"] = params["instance_param"].map(lambda value: self._attribute_text("instance_param", value))
        has_formula = params["formula"].fillna("").astype(str).str.strip() != ""
        params.loc[has_formula, "default_value"] = FORMULA_IN_USE
        # A readable summary; click the cell for the Unit Format editor.
        params["unit_format"] = [describe_unit_format(param.dtype, param.unit_format) for param in self.catalog.params]
        families = self.families_df
        on_schedules = {}
        for schedule in self.catalog.schedules:
            for fam in schedule.fams:
                on_schedules.setdefault(fam.name, []).append(schedule.name)
        families["schedules"] = families["name"].map(lambda name: "; ".join(on_schedules.get(name, [])))
        families["parameters"] = [self._family_params_text(fam) for fam in self.catalog.families]
        linker = self.catalog.linker_families()
        families["linker_role"] = families["name"].map(lambda name: linker_role_text(linker.get(name)))
        tables = (
            ("params", self.param_tree, params, self._get_table_columns("params")),
            ("families", self.family_tree, families, self._get_table_columns("families")),
            ("groups", self.group_tree, self._build_schedule_summary_df(), self._schedule_summary_columns),
            ("sections", self.section_tree, self._build_section_summary_df(), self._section_summary_columns),
            ("combined", self.combined_tree, self._build_combined_summary_df(), self._combined_summary_columns),
        )
        for table_name, tree, df, columns in tables:
            shown = self._render_tree(tree, df, columns, self._search_text(table_name))
            count = getattr(self, "_search_counts", {}).get(table_name)
            if count is not None:
                count.configure(text=f"Showing {shown} of {len(df)}" if self._search_text(table_name).strip() else "")
            self._fit_table_columns(tree, df, columns)

    def _fit_table_columns(self, tree, df, columns):
        """Size columns to their entries, once per database: after that, a dragged width stays."""
        if tree is None or getattr(tree, "_ddm_fitted_catalog", None) is self.catalog:
            return
        tree._ddm_fitted_catalog = self.catalog
        body_font = tree_body_font(tree)
        for column in columns:
            entries = df[column].tolist() if column in df.columns else []
            label = self._humanize_column_name(column)
            tree.column(column, width=fitted_width(entries, label, body_font, tree._ddm_heading_font))
        self._update_table_heading_wrap(tree)

    def _sort_table(self, tree, column):
        """A click on a column's header: sort by it, the other way, then back to the table's own order."""
        tree._ddm_sort = next_sort(tree._ddm_sort, column)
        self.render_tables()
        self._update_table_heading_wrap(tree)

    @staticmethod
    def _render_tree(tree: ttk.Treeview, df: pd.DataFrame, columns: Sequence[str], search: str = "") -> int:
        """Fill the table with the rows matching ``search``; returns how many are shown.

        Each row's item ID is its position in ``df``, so edits reach the right item while filtered.
        """
        if tree is None:
            return 0

        for row in tree.get_children():
            tree.delete(row)

        words = search.casefold().split()
        rows = []
        for position, (_, row) in enumerate(df.iterrows()):
            values = ["" if value is None else value for value in (row.get(col, "") for col in columns)]
            text = " ".join(str(value) for value in values).casefold()
            if all(word in text for word in words):
                rows.append((position, values))
        sort = getattr(tree, "_ddm_sort", None)
        if sort is not None and sort[0] in columns:
            index = list(columns).index(sort[0])
            rows = sorted_rows(rows, lambda item: item[1][index], descending=sort[1])
        for position, values in rows:
            tree.insert("", "end", iid=str(position), values=values)
        return len(rows)

    # --- validation -------------------------------------------------------------

    def validate_all(self):
        """Validate the catalog, refresh the tables and list any errors.

        While the Schedule Builder is open its edits are held: only its schedule's columns are
        refreshed, and the full check (with the main tabs and messages) waits for Apply.
        """
        session = self._builder_session()
        if session is not None:
            session["schedule"].refresh_params()
            session["pending"] = True
            if session.get("on_pending") is not None:
                session["on_pending"]()
            self._record_history()
            return []
        for schedule in self.catalog.schedules:
            schedule.refresh_params()
        issues = self.catalog.validate()
        self.render_tables()
        self._show_messages(
            [f"{name}: {message}" for _kind, name, message in issues]
            or ["Validation passed. No warnings found."]
        )
        self._record_history()
        return issues

    # --- editing ----------------------------------------------------------------

    def _apply_cell_value(self, table_name: str, row_index: int, column_name: str, new_value):
        """Apply a table edit through the model. Raises ``ValueError`` for an invalid edit."""
        if column_name in {"status", "validation_message"}:
            raise ValueError(f"{self._humanize_column_name(column_name)} is generated by validation and cannot be edited.")
        if column_name in ("schedules", "parameters"):
            raise ValueError(f"{self._humanize_column_name(column_name)} is worked out from the database and cannot be edited.")

        if table_name == "params":
            items = self.catalog.params
        elif table_name == "families":
            items = self.catalog.families
        else:
            raise ValueError(f"The {table_name} table can't be edited directly.")
        if row_index < 0 or row_index >= len(items):
            return

        if table_name == "params":
            self._set_param_field(items[row_index], column_name, new_value)
        else:
            self._set_family_field(items[row_index], column_name, new_value)
        self.validate_all()

    def _set_param_field(self, param, column_name: str, new_value):
        value = cell_text(new_value)
        if column_name == "guid":
            raise ValueError("GUID is assigned automatically and changes only when a parameter is renamed or its data type changes.")
        if column_name == "name":
            self._rename_param(param, value)
        elif column_name == "header_text":
            # The name itself means "use the default", so the header keeps following renames.
            param.header_text = None if value == param.name else value
        elif column_name == "grid_column_width":
            param.grid_column_width = parse_width(value)
        elif column_name == "unit_format":
            # Blank clears it. A copied cell pastes as its summary, so take the format from a parameter
            # of the same data type that shows it; the saved form (JSON) also works.
            copied = next(
                (other.unit_format for other in self.catalog.params
                 if other.unit_format is not None and other.dtype == param.dtype
                 and describe_unit_format(other.dtype, other.unit_format) == value),
                None,
            )
            if not value:
                param.unit_format = None
            elif copied is not None:
                param.unit_format = dict(copied)
            else:
                try:
                    options = json.loads(value)
                except ValueError:
                    raise ValueError(
                        "Paste a unit format from a parameter with the same data type, or click the cell "
                        "to set one in the Unit Format editor. A blank value clears it."
                    ) from None
                param.unit_format = Param._coerce_unit_format(options)
        elif column_name == "dtype":
            if value != param.dtype:
                # Refuse a bad type before asking about the GUID.
                param._validate_dtype_name(value)
                param._validate_formula_compatibility(value)
                keep_guid = self._confirm_dtype_change(param, value)
                if keep_guid is None:
                    return
                param.set_dtype(value, keep_guid=keep_guid)
            param.dtype = value
        elif column_name == "group_under":
            param.group_under = value or None
        elif column_name == "formula":
            param.formula = value or None
        elif column_name == "instance_param":
            param.instance_param = parse_bool(value)
        elif column_name == "default_value":
            param.value = value or None
        else:
            raise ValueError(f"{self._humanize_column_name(column_name)} can't be edited.")

    def _rename_param(self, param, new_name: str):
        if not new_name:
            raise ValueError("Parameter name is required.")
        if new_name == param.name:
            return
        if self.catalog.get_param(new_name) is not None or new_name in COMMON_PARAM_NAMES:
            raise ValueError(f"Parameter name '{new_name}' is already in use.")
        keep_guid = self._confirm_param_rename(param.name, new_name)
        if keep_guid is None:
            return
        self.catalog.rename_param(param.name, new_name, keep_guid=keep_guid)

    def _confirm_param_rename(self, old_name: str, new_name: str) -> Optional[bool]:
        """Ask whether a rename keeps the GUID. Returns ``keep_guid``, or ``None`` to cancel."""
        choice = messagebox.askyesnocancel(
            "Parameter GUID will change",
            guid_change_warning(old_name, new_name)
            + "\n\nYes: assign a new GUID (default)"
            + "\nNo: keep the current GUID"
            + "\nCancel: don't rename",
            icon=messagebox.WARNING,
            default=messagebox.YES,
            parent=getattr(self, "root", None),
        )
        if choice is None:
            return None
        return not choice

    def _confirm_dtype_change(self, param, new_dtype: str) -> Optional[bool]:
        """Warn that a new data type gives the parameter a new GUID. Returns ``keep_guid`` (``False``:
        new GUID, the normal way), or ``None`` to cancel. Keeping the GUID needs a second confirmation
        (user, 2026-12-14)."""
        root = getattr(self, "root", None)
        choice = messagebox.askyesnocancel(
            "Parameter GUID Will Change",
            f"Changing '{param.name}' from {param.dtype} to {new_dtype} gives it a new GUID: Revit ties a "
            "shared parameter's GUID to its data type.\n\n"
            "In Revit it becomes a different parameter. Families and projects that use the old one keep "
            "their values under the old GUID until the parameter is replaced there.\n\n"
            "Yes: change the data type and assign a new GUID (default)\n"
            "No: change the data type but keep the current GUID\n"
            "Cancel: keep the current data type",
            icon=messagebox.WARNING,
            default=messagebox.YES,
            parent=root,
        )
        if choice is None:
            return None
        if choice:
            return False
        confirmed = messagebox.askokcancel(
            "Keep the Same GUID?",
            f"Keep GUID {param.guid} for '{param.name}' as a {new_dtype} parameter?\n\n"
            "Revit treats a shared parameter GUID as one parameter with one data type. Any family or project "
            f"that already has '{param.name}' as {param.dtype} will clash with the new shared parameter file: "
            "Revit may refuse to load it, or keep the old data type.\n\n"
            "Only keep the GUID if no family or project has this parameter yet, or you will replace it in each "
            "one by hand.\n\n"
            "OK: keep the same GUID\nCancel: don't change the data type",
            icon=messagebox.WARNING,
            default=messagebox.CANCEL,
            parent=root,
        )
        return True if confirmed else None

    def _set_family_field(self, fam, column_name: str, new_value):
        value = cell_text(new_value)
        if column_name == "name":
            if not value:
                raise ValueError("Family name is required.")
            fam.name = value
        elif column_name == "category":
            fam.set_category(value or None)
        elif column_name in {"client", "country", "category_1", "category_2", "description"}:
            setattr(fam, column_name, value or None)
        elif column_name.endswith("_code") and column_name[:-len("_code")] in CODED_KINDS:
            # The code belongs to the client (country, category, ...), so every family with it changes.
            kind = column_name[:-len("_code")]
            if not getattr(fam, kind):
                raise ValueError(f"Choose a {CODE_LABELS[kind].lower()} before setting its code.")
            self.catalog.set_code(kind, getattr(fam, kind), value)
        elif column_name == "linker_role":
            # Auto (or blank) works the role out; Primary or Linked sets it, e.g. for the generic boxes on
            # distribution diagrams. Shown text such as "Primary (AHU)" pastes as Primary.
            choice = value.lower()
            if choice in {"", "auto"}:
                fam.linker_role = None
            elif choice.startswith("primary"):
                fam.linker_role = "primary"
            elif choice.startswith("linked"):
                fam.linker_role = "linked"
            else:
                raise ValueError("Linker Role must be Auto, Primary or Linked.")
        else:
            raise ValueError(f"{self._humanize_column_name(column_name)} can't be edited.")

    # --- clients and countries --------------------------------------------------

    def _dropdown_values(self, column_name: str):
        """Choices for a column's dropdown, or ``None`` for a free-text column."""
        if column_name in CODE_KINDS:
            return self.catalog.names(column_name) + [ADD_NEW]
        if column_name == "linker_role":
            return list(self._linker_role_choices)
        return self._revit_dropdown_values(column_name)

    def _ask_new_code_entry(self, kind: str, parent=None):
        """Ask for a new client (country, Category 1 or 2) name and code and add it. Returns the name, or ``None``."""
        label = CODE_LABELS[kind]
        owner = (parent or self.root).winfo_toplevel()
        dialog = tk.Toplevel(owner)
        dialog.title(f"Add New {label}")
        owned(dialog, owner)
        dialog.geometry("420x200")
        previous_grab = owner.grab_current()

        ttk.Label(dialog, text=f"Add New {label}", style="Section.TLabel").pack(anchor="w", padx=10, pady=(10, 6))
        fields = ttk.Frame(dialog)
        fields.pack(fill="x", padx=10)
        fields.columnconfigure(1, weight=1)
        examples = {"client": ("Client Name", "Abbreviation, e.g. ACME"),
                    "country": ("e.g. United States", "Abbreviation, e.g. USA"),
                    "category_1": ("e.g. Equipment", "Abbreviation, e.g. EQUIP"),
                    "category_2": ("e.g. Air Handling Unit", "Abbreviation, e.g. AHU")}
        name_hint, code_hint = examples[kind]
        ttk.Label(fields, text=f"{label} =").grid(row=0, column=0, sticky="w", pady=4)
        name_entry = PlaceholderEntry(fields, placeholder=name_hint)
        name_entry.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=4)
        ttk.Label(fields, text=f"{label} Code =").grid(row=1, column=0, sticky="w", pady=4)
        code_entry = PlaceholderEntry(fields, placeholder=code_hint)
        code_entry.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=4)
        name_entry.focus_set()

        result = {"name": None}

        def close():
            dialog.destroy()
            if previous_grab is not None and previous_grab.winfo_exists():
                grab(previous_grab)

        def add():
            name = name_entry.get().strip()
            if name in self.catalog.codes[kind] or name in self.catalog.names(kind):
                messagebox.showerror("Already Listed", f"{label} '{name}' is already listed.", parent=dialog)
                return
            try:
                self.catalog.set_code(kind, name, code_entry.get())
            except ValueError as exc:
                messagebox.showerror("Invalid value", str(exc), parent=dialog)
                return
            result["name"] = name
            close()

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", side="bottom", padx=10, pady=8)
        ttk.Button(buttons, text="Add", command=add).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=close).pack(side="right", padx=(0, 6))
        dialog.bind("<Return>", lambda _event: add())
        dialog.bind("<Escape>", lambda _event: close())
        dialog.protocol("WM_DELETE_WINDOW", close)
        grab(dialog)
        dialog.wait_window()
        return result["name"]

    # --- family and parameter names ---------------------------------------------

    def _build_name_terms_table(self, parent, parts, labels, value_heading, value_widget, on_change):
        """The Use / Term / Value / Prefix / Suffix / Order table both name builders share.

        ``value_widget(parent, term)`` makes a term's Value cell, and ``on_change()`` runs after
        any change to ``parts``. Returns ``move(index, step)``.
        """
        def move(index, step):
            target = index + step
            if 0 <= target < len(parts):
                parts[index], parts[target] = parts[target], parts[index]
                draw_terms()

        def draw_terms():
            for child in parent.winfo_children():
                child.destroy()
            for column, heading in enumerate(("Use", "Term", value_heading, "Prefix", "Suffix", "Order")):
                ttk.Label(parent, text=heading, style="Section.TLabel").grid(row=0, column=column, sticky="w", padx=4)
            parent.columnconfigure(2, weight=1)
            for index, part in enumerate(parts, start=1):
                use_var = tk.BooleanVar(value=part["use"])
                prefix_var = tk.StringVar(value=part["prefix"])
                suffix_var = tk.StringVar(value=part["suffix"])

                def update(*_args, part=part, use_var=use_var, prefix_var=prefix_var, suffix_var=suffix_var):
                    part.update(use=use_var.get(), prefix=prefix_var.get(), suffix=suffix_var.get())
                    on_change()

                ttk.Checkbutton(parent, variable=use_var).grid(row=index, column=0, padx=4)
                ttk.Label(parent, text=labels[part["term"]]).grid(row=index, column=1, sticky="w", padx=4)
                value_widget(parent, part["term"]).grid(row=index, column=2, sticky="ew", padx=4, pady=1)
                ttk.Entry(parent, textvariable=prefix_var, width=8).grid(row=index, column=3, padx=4, pady=1)
                ttk.Entry(parent, textvariable=suffix_var, width=8).grid(row=index, column=4, padx=4, pady=1)
                order = ttk.Frame(parent)
                order.grid(row=index, column=5, padx=4)
                ttk.Button(order, text="\u25b2", width=3, command=lambda i=index - 1: move(i, -1)).pack(side="left")
                ttk.Button(order, text="\u25bc", width=3, command=lambda i=index - 1: move(i, 1)).pack(side="left")
                for var in (use_var, prefix_var, suffix_var):
                    var.trace_add("write", update)
            on_change()

        draw_terms()
        return move


    def _open_family_name_builder(self, row_index: int):
        """The Family Name Builder: build a family's name from its codes, categories and description.

        Each term can be used or not, and has a prefix and suffix; a blank term is left
        out with them, and the first term in a name has no prefix. The order, prefixes and suffixes are one format shared by every
        family, saved when a family is renamed with it.
        """
        if not 0 <= row_index < len(self.catalog.families):
            return None
        fam = self.catalog.families[row_index]
        labels = dict(FAMILY_NAME_TERMS)
        parts = [dict(part) for part in self.catalog.family_name_format]

        window = tk.Toplevel(self.root)
        window.title("Family Name Builder")
        owned(window, self.root)
        grab(window)
        window.geometry("720x480")

        ttk.Label(window, text=f"Family: {fam.name}", style="Section.TLabel").pack(anchor="w", padx=12, pady=(10, 2))
        ttk.Label(
            window,
            text="Each used term adds Prefix + Value + Suffix. A blank value is left out with its prefix and "
                 "suffix, and the first term in the name has no prefix. The order, prefixes and suffixes are "
                 "shared by every family.",
            wraplength=690, justify="left",
        ).pack(anchor="w", padx=12, pady=(0, 8))

        terms_frame = ttk.Frame(window)
        terms_frame.pack(fill="x", padx=12)
        name_var = tk.StringVar()

        def built_name():
            return self.catalog.build_family_name(fam, parts)

        def refresh_name(*_args):
            name_var.set(built_name())

        def value_label(parent, term):
            value = str(getattr(fam, term) or "")
            return ttk.Label(parent, text=value or "(blank)", foreground="#111827" if value else "#9ca3af")

        move = self._build_name_terms_table(
            terms_frame, parts, labels, "Value (This Family)", value_label, refresh_name,
        )

        name_box = ttk.Frame(window)
        name_box.pack(fill="x", padx=12, pady=(12, 4))
        ttk.Label(name_box, text="New Name:", style="Section.TLabel").pack(side="left")
        ttk.Entry(name_box, textvariable=name_var, font=("Segoe UI", 11)).pack(side="left", fill="x", expand=True, padx=(8, 0))
        ttk.Label(window, text="Edit the New Name before renaming to use something else for this family.",
                  foreground="#6b7280").pack(anchor="w", padx=12)

        def rename_this():
            new_name = cell_text(name_var.get())
            old_name = fam.name
            try:
                if new_name != old_name:
                    self._set_family_field(fam, "name", new_name)
            except ValueError as exc:
                messagebox.showerror("Invalid Name", str(exc), parent=window)
                return
            self.catalog.set_family_name_format(parts)
            self.validate_all()
            if new_name != old_name:
                self._append_message(f"Renamed family '{old_name}' to '{new_name}'.")
            window.destroy()

        def rename_all():
            renames, skipped = self._family_renames(parts)
            if not renames and not skipped:
                messagebox.showinfo("Rename All Families", "Every family's name already matches.", parent=window)
                return
            shown = [f"{old} \u2192 {new}" for old, new in renames[:15]]
            if len(renames) > len(shown):
                shown.append(f"...and {len(renames) - len(shown)} more")
            message = f"Rename {len(renames)} famil{'y' if len(renames) == 1 else 'ies'} to match this format?\n\n" + "\n".join(shown)
            if skipped:
                message += (f"\n\n{len(skipped)} left as they are: their new names would be blank or the "
                            "same as another family's (see Messages).")
            message += "\n\nOnly names in this database change; families in Revit aren't renamed."
            if not messagebox.askyesno("Rename All Families", message, parent=window):
                return
            self.catalog.set_family_name_format(parts)
            for old, new in renames:
                try:
                    self.catalog.get_family(old).name = new
                except ValueError as exc:  # e.g. two families swapping names
                    skipped.append(f"'{old}' ({exc})")
                    renames = [pair for pair in renames if pair[0] != old]
            self.validate_all()
            self._show_messages(
                [f"Renamed {len(renames)} famil{'y' if len(renames) == 1 else 'ies'} to match the name format."]
                + [f"Not renamed: {reason}" for reason in skipped]
            )
            window.destroy()

        buttons = ttk.Frame(window)
        buttons.pack(fill="x", side="bottom", padx=12, pady=10)
        ttk.Button(buttons, text="Rename This Family", command=rename_this, style="Action.TButton").pack(side="right")
        ttk.Button(buttons, text="Rename All Families to Match...", command=rename_all).pack(side="right", padx=(0, 6))
        ttk.Button(buttons, text="Cancel", command=window.destroy).pack(side="left")
        # For tests.
        window.parts, window.name_var, window.move = parts, name_var, move
        window.rename_this, window.rename_all = rename_this, rename_all
        return window

    # --- parameter names --------------------------------------------------------

    # Terms picked from the values already in use (or typed, to add a new one); the rest are typed.
    _param_term_dropdowns = ("company_code", "parent_category", "child_category", "units")

    def _update_copy_param_button(self):
        button = getattr(self, "_copy_param_button", None)
        tree = getattr(self, "param_tree", None)
        if button is not None and tree is not None:
            button.state(["!disabled"] if len(tree.selection()) == 1 else ["disabled"])

    def _copy_selected_param(self):
        """Copy Parameter...: open the Add Parameter window with the selected parameter's terms and defaults."""
        tree = getattr(self, "param_tree", None)
        selection = tree.selection() if tree is not None else ()
        if len(selection) != 1:
            return None
        return self._open_param_name_builder(copy_from=self.catalog.params[int(selection[0])])

    def _open_param_name_builder(self, row_index: Optional[int] = None, copy_from=None, on_added=None,
                                 on_renamed=None):
        """The Parameter Name Builder: build a parameter's name from its terms, as the Family Name Builder does.

        Each term can be used or not, and has a prefix and suffix; a blank term is left out with
        them, and the first term in a name has no prefix. The order, prefixes and suffixes are one
        format shared by every parameter, saved when a parameter is saved here. With ``row_index``
        it renames that parameter; without it, it adds a new one. A parameter without recorded
        terms keeps its name until a term, the format or the New Name is changed. ``on_added(param)`` runs
        after a new parameter is added (the Schedule Builder's Create New...: it goes on the schedule too), and
        ``on_renamed(param)`` after a rename (Edit Parameter Instead...: the table redraws).
        """
        param = None
        if row_index is not None:
            if not 0 <= row_index < len(self.catalog.params):
                return None
            param = self.catalog.params[row_index]
        labels = dict(PARAM_NAME_TERMS)
        parts = [dict(part) for part in self.catalog.param_name_format]

        window = tk.Toplevel(self.root)
        window.title("Parameter Name Builder")
        owned(window, self.root)
        grab(window)
        window.geometry("740x640" if param is None else "740x420")
        # The buttons stay at the bottom, always in view; everything else scrolls (user, 2026-12-28: the window's
        # contents had outgrown it).
        buttons = ttk.Frame(window)
        buttons.pack(fill="x", side="bottom", padx=12, pady=10)
        ttk.Separator(window, orient="horizontal").pack(fill="x", side="bottom")
        body = self._scrolling_body(window)

        heading = (f"Copy of Parameter: {copy_from.name}" if copy_from is not None
                   else "New Parameter" if param is None else f"Parameter: {param.name}")
        ttk.Label(body, text=heading, style="Section.TLabel").pack(anchor="w", padx=12, pady=(10, 2))
        ttk.Label(
            body,
            text="Each used term adds Prefix + Value + Suffix. A blank value is left out with its prefix and "
                 "suffix, and the first term in the name has no prefix. The order, prefixes and suffixes are "
                 "shared by every parameter.",
            wraplength=690, justify="left",
        ).pack(anchor="w", padx=12, pady=(0, 8))

        if copy_from is not None:
            # Its name terms to edit: the copy needs a name of its own before it can be added.
            terms = copy_from.name_terms
            first_name = build_param_name(terms, parts) if copy_from.has_name_terms else copy_from.name
        elif param is None:
            terms = {term: "" for term, _label in PARAM_NAME_TERMS}
            terms["company_code"] = PARAM_NAME_COMPANY
            first_name = ""
        else:
            terms = param.name_terms
            first_name = build_param_name(terms, parts) if param.has_name_terms else param.name
        term_vars = {term: tk.StringVar(value=terms[term]) for term, _label in PARAM_NAME_TERMS}
        name_var = tk.StringVar(value=first_name)
        long_name = tk.StringVar()
        state = {"changed": False}

        def current_terms():
            return {term: var.get() for term, var in term_vars.items()}

        def rebuild_name(*_args):
            if state["changed"]:
                name_var.set(build_param_name(current_terms(), parts))

        def value_field(parent, term):
            if term in self._param_term_dropdowns:
                return SearchableCombobox(parent, textvariable=term_vars[term], values=self.catalog.param_term_values(term))
            return ttk.Entry(parent, textvariable=term_vars[term])

        terms_frame = ttk.Frame(body)
        terms_frame.pack(fill="x", padx=12)
        move = self._build_name_terms_table(
            terms_frame, parts, labels, "Value (This Parameter)", value_field, rebuild_name,
        )
        state["changed"] = True  # from here on, every change rebuilds the name

        def check_length(*_args):
            too_long = len(name_var.get()) > PARAM_NAME_LONG_LENGTH
            long_name.set(f"Long Name Detected (Over {PARAM_NAME_LONG_LENGTH} Characters), Consider Shortening"
                          if too_long else "")

        for var in term_vars.values():
            var.trace_add("write", rebuild_name)
        name_var.trace_add("write", check_length)
        check_length()

        name_box = ttk.Frame(body)
        name_box.pack(fill="x", padx=12, pady=(12, 4))
        ttk.Label(name_box, text="New Name:", style="Section.TLabel").pack(side="left")
        ttk.Entry(name_box, textvariable=name_var, font=("Segoe UI", 11)).pack(side="left", fill="x", expand=True, padx=(8, 0))
        edit_note = ttk.Label(body, text="Edit the New Name before renaming to use something else for this parameter.",
                              foreground="#6b7280")
        edit_note.pack(anchor="w", padx=12)
        # Shown only while the name is too long: an empty line here left a gap (user, 2026-12-28).
        long_label = ttk.Label(body, textvariable=long_name, foreground="#b45309")

        def show_long(*_args):
            if long_name.get():
                if not long_label.winfo_ismapped():
                    long_label.pack(anchor="w", padx=12, after=edit_note)
            else:
                long_label.pack_forget()

        long_name.trace_add("write", show_long)
        show_long()
        if param is not None:
            note = None
            if not param.has_name_terms:
                note = ("Terms Guessed From The Name; Correct Them If Needed." if any(
                    value for term, value in terms.items() if term != "company_code")
                    else "This Name Doesn't Follow The Format.")
            elif first_name != param.name:
                note = "The Format Builds A Different Name; Renaming Asks About The GUID."
            if note:
                ttk.Label(body, text=note, foreground="#6b7280").pack(anchor="w", padx=12)

        new_fields = {}
        if param is None:
            self._build_new_param_defaults(body, new_fields, name_var, copy_from)
            if copy_from is not None:
                ttk.Label(body, text="Change a term or the New Name: the copy needs a name of its own.",
                          foreground="#6b7280").pack(anchor="w", padx=12)

        def save():
            new_name = cell_text(name_var.get())
            try:
                if param is None:
                    added = self._add_param_from_builder(new_name, current_terms(), new_fields, parts)
                    window.destroy()
                    self._show_new_param(added)
                    if on_added is not None:
                        on_added(added)
                    return
                old_name = param.name
                self._rename_param(param, new_name)
            except ValueError as exc:
                messagebox.showerror("Invalid Name", str(exc), parent=window)
                return
            if param.name != new_name:
                return  # the rename was cancelled at the GUID question
            self.catalog.set_param_name_format(parts)
            param.set_name_terms(current_terms())
            self.validate_all()
            if new_name != old_name:
                self._append_message(f"Renamed parameter '{old_name}' to '{new_name}'.")
            window.destroy()
            if on_renamed is not None and new_name != old_name:
                on_renamed(param)

        ttk.Button(buttons, text="Add Parameter" if param is None else "Rename This Parameter", command=save,
                   style="Action.TButton").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=window.destroy).pack(side="left")
        # For tests.
        window.parts, window.move = parts, move
        window.term_vars, window.name_var, window.long_name, window.new_fields = term_vars, name_var, long_name, new_fields
        window.save = save
        window.body, window.buttons = body, buttons
        return window

    @staticmethod
    def _scrolling_body(window):
        """A frame filling the rest of ``window`` that scrolls up and down when its contents don't fit."""
        holder = ttk.Frame(window)
        holder.pack(fill="both", expand=True)
        canvas = tk.Canvas(holder, highlightthickness=0, borderwidth=0)
        scrollbar = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        body = ttk.Frame(canvas)
        body_id = canvas.create_window((0, 0), window=body, anchor="nw")

        def fit(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            # The scroll bar shows only when there's more than fits.
            if body.winfo_reqheight() > canvas.winfo_height() > 1:
                if not scrollbar.winfo_ismapped():
                    scrollbar.pack(side="right", fill="y", before=canvas)
            elif scrollbar.winfo_ismapped():
                scrollbar.pack_forget()
                canvas.yview_moveto(0)

        canvas.pack(side="left", fill="both", expand=True)
        canvas.bind("<Configure>", lambda event: (canvas.itemconfigure(body_id, width=event.width), fit()))
        body.bind("<Configure>", fit)
        # The app-wide mouse-wheel handler scrolls it when the pointer is over it (ddm_clipboard).
        canvas._ddm_scrollable = True
        body.canvas = canvas
        return body

    def _build_new_param_defaults(self, window, new_fields, name_var, source=None):
        """The Add Parameter window's defaults (user, 2026-12-14): every Parameters tab default, so a
        new parameter needs no second trip to the table. Blank leaves each one unset."""
        details = ttk.Frame(window)
        details.pack(fill="x", padx=12, pady=(10, 0))
        details.columnconfigure(1, weight=1)
        choices = (
            ("dtype", "Data Type", "Text", self._revit_dropdown_values("dtype")),
            ("group_under", "Default Group Under", "", self._revit_dropdown_values("group_under")),
            ("instance_param", "Instance or Type", "Instance", ["Instance", "Type"]),
        )
        row = 0
        for row, (field, label, default, values) in enumerate(choices):
            new_fields[field] = tk.StringVar(value=default)
            ttk.Label(details, text=f"{label} =").grid(row=row, column=0, sticky="w", pady=2)
            SearchableCombobox(details, textvariable=new_fields[field], values=values, state="readonly").grid(
                row=row, column=1, columnspan=2, sticky="ew", padx=(6, 0), pady=2)
        entries = (
            ("header_text", "Default Header", "Blank Uses the Parameter Name"),
            ("default_value", "Type/Default Value", "Blank: No Value"),
            ("formula", "Default Formula", "Blank: No Formula"),
            ("grid_column_width", "Default Column Width (in)", f"Blank Uses {self._default_grid_column_width_in:g}"),
        )
        widgets = {}
        for offset, (field, label, placeholder) in enumerate(entries, start=row + 1):
            ttk.Label(details, text=f"{label} =").grid(row=offset, column=0, sticky="w", pady=2)
            # The entry itself: its get() is "" while it shows the gray hint.
            widgets[field] = new_fields[field] = PlaceholderEntry(details, placeholder=placeholder)
            widgets[field].grid(row=offset, column=1, sticky="ew", padx=(6, 0), pady=2)
        formula_row = row + 3

        def set_formula(text):
            entry = widgets["formula"]
            entry.delete(0, "end")
            if text:
                entry.insert(0, text)
            else:
                entry._show_if_empty()
            value_follows_formula()

        def build_formula():
            self.open_formula_builder(
                widgets["formula"].get(), set_formula, param_name=cell_text(name_var.get()) or None,
                context="Parameter Default Formula for the new parameter.", parent=window.winfo_toplevel(),
            )

        ttk.Button(details, text="Formula Builder...", command=build_formula).grid(
            row=formula_row, column=2, sticky="w", padx=(6, 0))

        # Default Unit Format: the Unit Format window, for types with units only.
        format_row = row + len(entries) + 1
        new_fields["unit_format"] = {"options": None}
        format_text = tk.StringVar()
        ttk.Label(details, text="Default Unit Format =").grid(row=format_row, column=0, sticky="w", pady=2)
        ttk.Label(details, textvariable=format_text).grid(row=format_row, column=1, sticky="w", padx=(6, 0), pady=2)
        format_button = ttk.Button(details, text="Unit Format...")
        format_button.grid(row=format_row, column=2, sticky="w", padx=(6, 0))

        def show_format(*_args):
            dtype = new_fields["dtype"].get()
            if not can_have_unit_format(dtype):
                new_fields["unit_format"]["options"] = None
                format_text.set(f"None ({dtype} has no unit format)")
                format_button.state(["disabled"])
                return
            options = new_fields["unit_format"]["options"]
            if options is not None and not unit_format_fits(dtype, options):
                new_fields["unit_format"]["options"] = options = None  # its unit isn't one of this type's
            format_text.set(describe_unit_format(dtype, options) or "Revit Project Units")
            format_button.state(["!disabled"])

        def edit_format():
            draft = SimpleNamespace(name=cell_text(name_var.get()) or "New Parameter",
                                    dtype=new_fields["dtype"].get(), unit_format=new_fields["unit_format"]["options"])

            def save(options):
                new_fields["unit_format"]["options"] = options
                show_format()

            self._open_unit_format_editor(window.winfo_toplevel(), draft, draft.unit_format, "Parameter Unit Format", save)

        format_button.configure(command=edit_format)
        if source is not None:
            # Copy Parameter...: start from the copied parameter's defaults.
            new_fields["dtype"].set(source.dtype)
            new_fields["group_under"].set(source.group_under or "")
            new_fields["instance_param"].set("Instance" if source.instance_param else "Type")
            for field, value in (
                ("header_text", source._header_text), ("default_value", source.value), ("formula", source.formula),
                ("grid_column_width", None if source.grid_column_width == self._default_grid_column_width_in
                 else f"{source.grid_column_width:g}"),
            ):
                if value not in (None, ""):
                    widgets[field].insert(0, str(value))
            new_fields["unit_format"]["options"] = dict(source.unit_format) if source.unit_format else None
        new_fields["dtype"].trace_add("write", show_format)
        show_format()

        # As in Revit, a formula sets the value: the Default Value waits while there is one.
        def value_follows_formula(*_args):
            widgets["default_value"].state(["disabled"] if cell_text(widgets["formula"].get()) else ["!disabled"])

        widgets["formula"].bind("<KeyRelease>", value_follows_formula, add="+")
        value_follows_formula()

    def _add_param_from_builder(self, name: str, terms: dict, fields: dict, name_format):
        """Add the parameter the builder describes. Raises ``ValueError`` if the name or a default can't be
        used; nothing is added then."""
        if not name:
            raise ValueError("Parameter name is required.")
        if self.catalog.get_param(name) is not None or name in COMMON_PARAM_NAMES:
            raise ValueError(f"Parameter name '{name}' is already in use.")

        def field(key):
            entry = fields.get(key)
            return cell_text(entry.get()) if entry is not None else ""

        dtype = fields["dtype"].get()
        formula = field("formula")
        width = field("grid_column_width")
        options = (fields.get("unit_format") or {}).get("options")
        if formula:
            issues = self.catalog.formula_issues(formula, param_name=name)
            # A new parameter isn't in the catalog yet, so the formula can't name it; check its type too.
            if issues:
                raise ValueError("Default Formula: " + issues[0])
            if Param._formula_is_incompatible_with_dtype(formula, dtype):
                raise ValueError(f"Default Formula: a {dtype} parameter can't use text in its formula.")
        param = self.catalog.add_param(
            name,
            dtype,
            group_under=fields["group_under"].get() or None,
            instance_param=parse_bool(fields["instance_param"].get()),
            header_text=(field("header_text") or None) if field("header_text") != name else None,
            value=None if formula else (field("default_value") or None),
            formula=formula or None,
            grid_column_width=parse_width(width) if width else self._default_grid_column_width_in,
            unit_format=options,
        )
        self.catalog.set_param_name_format(name_format)
        param.set_name_terms(terms)
        return param

    def _show_new_param(self, param):
        """Bring a just-added parameter into view: it could be hidden by the search."""
        search_var = getattr(self, "_search_vars", {}).get("params")
        if search_var is not None:
            search_var.set("")
        self.validate_all()
        self._append_message(f"Added parameter '{param.name}'.")
        row_id = str(self.catalog.params.index(param))
        if self.param_tree is not None and self.param_tree.exists(row_id):
            self.param_tree.selection_set(row_id)
            self.param_tree.see(row_id)

    def _family_renames(self, name_format):
        """Families whose name differs from ``name_format``'s: ``([(old, new), ...], [reason, ...])``.

        A family is left out if its new name is blank or another family has (or would get) it.
        """
        wanted = {fam.name: self.catalog.build_family_name(fam, name_format) for fam in self.catalog.families}
        counts = {}
        for new in wanted.values():
            counts[new] = counts.get(new, 0) + 1
        renames, skipped = [], []
        for old, new in wanted.items():
            if new == old:
                continue
            if not new:
                skipped.append(f"'{old}' (its new name would be blank)")
            elif counts[new] > 1 or (new in wanted and wanted[new] == new):
                skipped.append(f"'{old}' (another family has or would get '{new}')")
            else:
                renames.append((old, new))
        # A rename onto a name another family gives up: do that family first.
        order = {old: index for index, (old, _new) in enumerate(renames)}
        renames.sort(key=lambda pair: (pair[1] in order, order[pair[0]]))
        return renames, skipped

    # --- default value overrides ------------------------------------------------

    # What can be overridden, in table order, with its style-guide term and row label.
    _override_attributes = (
        # Type/Default Value (user, 2026-12-28): for a Type parameter it's the family type's value, the same in
        # every schedule, so on a schedule's family row it sets the family's own value.
        ("value", "Default Value", "Type/Default Value"),
        ("formula", "Default Formula", "Default Formula"),
        ("group_under", "Default Group Under", "Default Group Under"),
        ("instance_param", "Instance or Type", "Instance or Type"),
    )
    # Belong to the family, yet editable on a schedule's family rows (where they set the family).
    _family_level_attributes = ("formula", "group_under", "instance_param")

    @staticmethod
    def _attribute_text(attribute: str, value):
        """How a cell shows ``attribute``'s value: Instance or Type for ``instance_param``."""
        if attribute == "instance_param" and isinstance(value, bool):
            return "Instance" if value else "Type"
        return value

    @staticmethod
    def _attribute_value(attribute: str, text):
        """The value a cell's text stores; ``None`` for blank."""
        value = cell_text(text) or None
        if attribute == "instance_param" and value is not None:
            if value not in ("Instance", "Type"):
                raise ValueError("Instance or Type must be Instance or Type.")
            return value == "Instance"
        return value

    def _asks_parameter(self, param, attribute: str, value) -> bool:
        """Offer the Parameter checkbox? A parameter is always Instance or Type, so never to clear it."""
        # "No formula" is a family's own choice; a parameter without a default formula is just blank.
        return param is not None and not (attribute == "instance_param" and value is None) and value != NO_FORMULA

    @classmethod
    def _attribute_term(cls, attribute: str) -> str:
        return next(term for name, term, _label in cls._override_attributes if name == attribute)

    def _connected_override_locations(self, location, param_name: str, attribute: str = "value"):
        """Where else, connected to ``location``, the same override can go.

        From a schedule: the other families in that schedule that show the parameter.
        From a family: the schedules that family is in that show the parameter.
        Schedules only hold values, so other attributes have nowhere connected to go.
        Each is a ``(location, label)`` pair.
        """
        if attribute not in Schedule.FAMILY_OVERRIDABLE_ATTRIBUTES:
            return []
        family_name, schedule_name = location
        if schedule_name is not None:
            schedule = self._get_schedule(schedule_name)
            return [
                ((fam.name, schedule_name), fam.name)
                for fam in schedule.fams
                if fam.name != family_name and param_name in schedule.family_param_names(fam)
            ]
        fam = self.catalog.get_family(family_name)
        return [
            ((family_name, schedule.name), schedule.name)
            for schedule in self.catalog.schedules
            if fam in schedule.fams and param_name in schedule.family_param_names(fam)
        ]

    def _override_value(self, location, param_name: str, new_value, attribute: str = "value") -> bool:
        """Override (or, with a blank value, clear) ``attribute`` of a parameter at ``location``.

        ``location`` is ``(family_name, schedule_name)``, with ``None`` for the family
        everywhere. The user can pick connected places to get the same change (other
        families in the schedule, or the family's schedules) and can also make it the
        parameter's default. Returns ``False`` if the user cancels.
        """
        value = self._attribute_value(attribute, new_value)
        connected = self._connected_override_locations(location, param_name, attribute)
        param = self.catalog.get_param(param_name)
        ask_parameter = self._asks_parameter(param, attribute, value)

        answer = {"locations": [], "parameter": False}
        if connected or ask_parameter:
            answer = self._ask_override_scope(param_name, value, location, connected, ask_parameter, attribute)
            if answer is None:
                return False

        for target in [location, *answer["locations"]]:
            self.catalog.apply_override(target, param_name, **{attribute: value})
        if answer["parameter"]:
            setattr(param, attribute, value)
        self.validate_all()
        return True

    def _override_questions(self, param_name: str, value, location, attribute: str = "value"):
        """The wording of the override prompt: ``(heading, list label, parameter checkbox)``.

        The three levels are always named the same way: Parameter, Family and
        Schedule, followed by the attribute's term (Default Value, Default Formula,
        Default Group Under).
        """
        family_name, schedule_name = location
        verb = "Clear" if value is None else "Override"
        term = self._attribute_term(attribute)
        shown = "(no value)" if value is None else self._attribute_text(attribute, value)
        if attribute == "group_under":
            assignment = f"{param_name} Group Under = {shown}"
        else:
            assignment = f"{param_name} = {shown}"
        if family_name == ALL_FAMILIES and attribute != "value":
            heading = (
                f"{verb} Family {term}\nEvery Family in {schedule_name} (in Every Schedule They're In)"
                f"\n{assignment}"
            )
            list_label = ""  # every family is already covered; there's no list to pick from
        elif schedule_name is None:
            heading = f"{verb} Family {term}\n{family_name}\n{assignment}"
            list_label = f"{verb} Schedule {term} in These Schedules?"
        else:
            heading = f"{verb} Schedule {term}\n{schedule_name}: {family_name}\n{assignment}"
            list_label = f"{verb} Schedule {term} for These Families?"
        parameter = f"{verb} Parameter {term}?\n{assignment}"
        return heading, list_label, parameter

    def _ask_override_scope(self, param_name: str, value, location, connected, ask_parameter: bool,
                            attribute: str = "value"):
        """Ask where else the override goes.

        ``connected`` is a list of ``(location, label)`` pairs to choose from.
        Returns ``{"locations": [...], "parameter": bool}``, or ``None`` to cancel.
        """
        heading, list_label, parameter_text = self._override_questions(param_name, value, location, attribute)
        dialog = tk.Toplevel(self.root)
        dialog.title("Override Default Value")
        owned(dialog, self.root)
        grab(dialog)
        dialog.geometry("480x420" if connected else "480x220")

        ttk.Label(dialog, text=heading, wraplength=450, justify="left", style="Section.TLabel").pack(
            anchor="w", padx=10, pady=(10, 6)
        )

        listbox = None
        if connected:
            ttk.Label(dialog, text=list_label, wraplength=450, justify="left").pack(anchor="w", padx=10)
            list_frame = ttk.Frame(dialog)
            list_frame.pack(fill="both", expand=True, padx=10, pady=(2, 0))
            listbox = tk.Listbox(list_frame, selectmode=tk.MULTIPLE, exportselection=False, height=6)
            for _location, label in connected:
                listbox.insert(tk.END, label)
            scroll = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
            listbox.configure(yscrollcommand=scroll.set)
            listbox.pack(side="left", fill="both", expand=True)
            scroll.pack(side="right", fill="y")
            list_buttons = ttk.Frame(dialog)
            list_buttons.pack(fill="x", padx=10, pady=(2, 4))
            ttk.Button(list_buttons, text="Select All", command=lambda: listbox.selection_set(0, tk.END)).pack(side="left")
            ttk.Button(list_buttons, text="Clear", command=lambda: listbox.selection_clear(0, tk.END)).pack(side="left", padx=(6, 0))

        parameter_var = tk.BooleanVar(value=False)
        if ask_parameter:
            ttk.Checkbutton(dialog, text=parameter_text, variable=parameter_var).pack(anchor="w", padx=10, pady=4)

        result = {"answer": None}

        def apply():
            chosen = [] if listbox is None else [connected[index][0] for index in listbox.curselection()]
            result["answer"] = {"locations": chosen, "parameter": parameter_var.get()}
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", side="bottom", padx=10, pady=8)
        self._info_button(buttons).pack(side="left")
        ttk.Button(buttons, text="Apply", command=apply).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=(0, 6))
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.wait_window()
        return result["answer"]

    def _info_button(self, parent):
        return ttk.Button(parent, text="ⓘ Override Rules", command=lambda: self._show_override_rules(parent))

    def _show_override_rules(self, parent):
        """A read-only window explaining how default value overrides work."""
        owner = parent.winfo_toplevel()
        info = tk.Toplevel(owner)
        info.title("Override Rules")
        owned(info, owner)
        info.geometry("620x560")

        frame = ttk.Frame(info)
        frame.pack(fill="both", expand=True, padx=10, pady=(10, 0))
        text = tk.Text(frame, wrap="word", relief="flat", padx=8, pady=6, font=("Segoe UI", 10),
                       background="#ffffff", spacing3=2)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.tag_configure("heading", font=("Segoe UI", 11, "bold"), foreground="#1f2937", spacing1=8)
        for heading, body in OVERRIDE_RULES:
            text.insert(tk.END, heading + "\n", "heading")
            text.insert(tk.END, body + "\n")
        text.configure(state="disabled")
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        # The override windows are modal; hand the grab over and back.
        previous_grab = owner.grab_current()

        def close():
            info.destroy()
            if previous_grab is not None and previous_grab.winfo_exists():
                grab(previous_grab)

        ttk.Button(info, text="Close", command=close).pack(side="right", padx=10, pady=8)
        info.protocol("WM_DELETE_WINDOW", close)
        grab(info)
        return info

    # --- default value tables -----------------------------------------------------

    @staticmethod
    def _table_cell(text, state: str = "set", editable: bool = False) -> dict:
        return {"text": "" if text is None else str(text), "state": state, "editable": editable}

    @classmethod
    def _formula_in_use_cell(cls) -> dict:
        """A Default Value cell where a formula sets the value: grayed out and not editable, as in Revit."""
        cell = cls._table_cell(FORMULA_IN_USE, "inherited")
        cell["formula_in_use"] = True
        return cell

    # Parameter section rows and the parameter field each one edits.
    _parameter_row_fields = {
        "value": "default_value", "formula": "formula", "group_under": "group_under",
        "instance_param": "instance_param",
    }

    def _parameter_table_rows(self, parameter_names: Sequence[str], families, schedule_window: bool = False) -> List[dict]:
        """The Parameter section: each column's name and Parameter Default values.

        In the schedule window (``schedule_window``) a Data Type row (for information, in gray),
        Default Header (the parameter's own header text, in gray when it's just the name) and
        Default Column Width rows follow the name, and the cells edit the parameter itself;
        elsewhere they're read-only.
        """
        definitions = [
            self.catalog.get_column(name)
            or next((param for fam in families for param in fam.params if param.name == name), None)
            for name in parameter_names
        ]

        def editable(param):
            # Only catalog parameters: a family-only parameter is edited in its family.
            return schedule_window and param is not None and self.catalog.get_param(param.name) is param

        rows = [{
            "section": "Parameter", "label": "Name", "selects_column": True, "param_field": "name",
            "cells": [self._table_cell(name, editable=editable(param)) for name, param in zip(parameter_names, definitions)],
        }]
        if schedule_window:
            # For information only, in gray (user, 2026-12-14): a data type changes from the Parameters tab,
            # where the GUID question is asked.
            rows.append({
                "section": "",
                "label": "Data Type",
                "info_only": True,
                "cells": [
                    self._table_cell(None) if param is None else self._table_cell(
                        "Combined" if getattr(param, "is_combined", False) else param.dtype, "inherited")
                    for param in definitions
                ],
            })
            rows.append({
                "section": "",
                "label": "Default Header",
                "param_field": "header_text",
                "cells": [
                    self._table_cell(None) if param is None else self._table_cell(
                        param.header_text, "set" if param._header_text is not None else "inherited", editable(param)
                    )
                    for param in definitions
                ],
            })
            rows.append({
                "section": "",
                "label": self._display_labels["grid_column_width"],
                "param_field": "grid_column_width",
                "cells": [
                    self._table_cell(None) if param is None else self._table_cell(
                        f"{param.grid_column_width:g}", editable=editable(param)
                    )
                    for param in definitions
                ],
            })
        def attribute_text(param, attribute):
            if param is None:
                return None
            if getattr(param, "is_combined", False):
                # A combined column has no value of its own: Revit joins its parts.
                return param.pattern() if attribute == "formula" else None
            return self._attribute_text(attribute, getattr(param, attribute))

        def formula_in_use(param, attribute):
            return (attribute == "value" and param is not None and not getattr(param, "is_combined", False)
                    and bool(param.formula))

        for attribute, _term, label in self._override_attributes:
            rows.append({
                "section": "",
                "label": label,
                "param_field": self._parameter_row_fields[attribute],
                # Formulas stay on one line rather than making the row tall (user, 2026-12-04).
                "wrap": attribute != "formula",
                "cells": [
                    self._formula_in_use_cell() if formula_in_use(param, attribute)
                    else self._table_cell(attribute_text(param, attribute), editable=editable(param))
                    for param in definitions
                ],
            })
        return rows

    def _set_param_from_table(self, param_name: str, field: str, text):
        """Edit a parameter from the schedule window's Parameter section; it changes everywhere."""
        param = self.catalog.get_param(param_name)
        if param is None:
            raise ValueError(f"Parameter not found: {param_name}")
        if field == "instance_param":
            value = self._attribute_value("instance_param", text)
            if value is None:
                raise ValueError("A parameter is always Instance or Type; pick one.")
            param.instance_param = value
        else:
            self._set_param_field(param, field, text)
        self.validate_all()

    def _family_table_rows(self, fam, parameter_names: Sequence[str], schedule=None) -> List[dict]:
        """One row per attribute for ``fam``: its Family Default values, or with
        ``schedule`` its Schedule Default values (only the value is editable there).

        A value set at this level is ``"set"``; one that comes from a level above is
        ``"inherited"``; a column the family doesn't have is ``"none"``, with an
        "Add Parameter to Family" action when the parameter can be added.
        """
        if schedule is None:
            resolved = {param.name: param for param in fam.resolved_params()}
            own_overrides = fam.overrides
        else:
            resolved = {param.name: param for param in schedule.resolved_family_params(fam)}
            own_overrides = schedule.family_overrides.get(fam.name, {})

        rows = []
        if schedule is not None:
            # In This Family (user, 2026-12-28): Remove where the family has the column's parameter, Add
            # where it doesn't (joining the Add button below), Common for the IPS_GROUP_* ones.
            cells = []
            for name in parameter_names:
                if self.catalog.get_combined_param(name) is not None or self.catalog.get_param(name) is None:
                    cells.append(self._table_cell(None, "none"))
                elif name not in resolved:
                    cells.append(dict(self._table_cell(None, "none"), action="Add Parameter to Family"))
                elif name in COMMON_PARAM_NAMES:
                    cells.append(self._table_cell("Common", "inherited"))
                else:
                    cells.append(dict(self._table_cell(None, "set"), action=FAMILY_REMOVE_ACTION))
            rows.append({"section": fam.name, "label": "In This Family", "cells": cells, "family": fam.name,
                         "attribute": "in_family", "wrap": False})
        for attribute, _term, label in self._override_attributes:
            editable = (
                schedule is None or attribute in Schedule.FAMILY_OVERRIDABLE_ATTRIBUTES
                or attribute in self._family_level_attributes
            )
            set_here = fam.overrides if attribute in self._family_level_attributes else own_overrides
            cells = []
            for name in parameter_names:
                if schedule is not None and attribute == "value":
                    # A Type parameter's value is the family's own, whatever the schedule.
                    set_here = fam.overrides if self.catalog.is_type_value(fam.name, name) else own_overrides
                param = resolved.get(name)
                combined = self.catalog.get_combined_param(name)
                if param is None and combined is not None:
                    values = {part: resolved[part].value for part in combined.parameter_names if part in resolved}
                    sample = combined.sample(values) if attribute == "value" else None
                    cells.append(self._table_cell(sample, "inherited" if sample else "none"))
                    continue
                if param is None:
                    cell = self._table_cell(None, "none")
                    if self.catalog.get_param(name) is not None:
                        cell["action"] = "Add Parameter to Family"
                    cells.append(cell)
                    continue
                if attribute == "value" and param.formula:
                    cells.append(self._formula_in_use_cell())
                    continue
                is_set = editable and attribute in set_here.get(name, {})
                shown = self._attribute_text(attribute, getattr(param, attribute))
                if attribute == "formula" and is_set and not shown:
                    shown = NO_FORMULA  # this family has none, whatever the default is
                cells.append(self._table_cell(shown, "set" if is_set else "inherited", editable))
            rows.append({
                "section": "" if rows else fam.name,
                "label": label,
                "cells": cells,
                "family": fam.name,
                "attribute": attribute,
                "wrap": attribute != "formula",
            })
        if schedule is not None:
            if any(cell.get("action") == "Add Parameter to Family" for cell in rows[0]["cells"]):
                rows[0]["family_action"] = "Add All Parameters"
            rows[0]["family_extra_actions"] = [EDIT_FAMILY_PARAMETERS]
        return rows

    def _add_all_parameters_to_family(self, table: "OverrideTable", rows_builder, family_name: str):
        """The "Add All Parameters" button: give the family every schedule column it lacks."""
        fam = self.catalog.get_family(family_name)
        have = {param.name for param in fam.params}
        missing = [
            self.catalog.get_param(name) for name in table.parameter_names
            if name not in have and self.catalog.get_param(name) is not None
        ]
        for param in missing:
            fam.add_param(param)
        self.validate_all()
        self._append_message(f"Added {len(missing)} parameter(s) to family '{family_name}'.")
        table.set_rows(rows_builder())

    def _all_families_rows(self, schedule, parameter_names: Sequence[str]) -> List[dict]:
        """The Apply to All Families rows: shortcuts that set every family in the schedule at once.

        Default Value sets each family's Schedule Default Value. Formula and Group
        Under belong to the family itself (Revit keeps them in the family), so they
        set each family's Family Default, which every schedule the family is in uses.
        A cell shows the shared value when every family with that column agrees,
        "(Varies)" when they differ, and blank when none has one.
        """
        rows = []
        formulas = {
            fam.name: {param.name: param.formula for param in fam.resolved_params()} for fam in schedule.fams
        }
        for attribute, _term, label in self._override_attributes:
            cells = []
            for name in parameter_names:
                families = [fam for fam in schedule.fams if name in schedule.family_param_names(fam)]
                if not families:
                    cells.append(self._table_cell(None, "none"))
                    continue
                if attribute == "value" and all(formulas[fam.name].get(name) for fam in families):
                    cells.append(self._formula_in_use_cell())
                    continue
                values = {
                    self._attribute_text(attribute, (
                        schedule.family_overrides.get(fam.name, {})
                        if attribute == "value" and not self.catalog.is_type_value(fam.name, name) else fam.overrides
                    ).get(name, {}).get(attribute))
                    for fam in families
                }
                if attribute == "formula" and "" in values:
                    values = (values - {""}) | {NO_FORMULA}
                if len(values) > 1:
                    cells.append(self._table_cell("(Varies)", "inherited", True))
                else:
                    value = values.pop()
                    cells.append(self._table_cell(value, "inherited" if value is None else "set", True))
            rows.append({
                "section": "" if rows else ALL_FAMILIES_SECTION,
                "label": label,
                "cells": cells,
                "family": None,
                "attribute": attribute,
                "all_families": True,
                "wrap": attribute != "formula",
            })
        return rows

    def _override_all_families(self, schedule_name: str, param_name: str, new_value, attribute: str = "value") -> bool:
        """Set (or clear) ``attribute`` for every family in the schedule with the column.

        A Default Value goes to each family's Schedule Default Value; a Formula or
        Group Under to each family's Family Default. The prompt only offers the
        Parameter default, since every family is already covered. Returns ``False``
        if the user cancels.
        """
        value = self._attribute_value(attribute, new_value)
        schedule = self._get_schedule(schedule_name)
        targets = [
            (fam.name, schedule_name if attribute == "value" else None) for fam in schedule.fams
            if param_name in schedule.family_param_names(fam)
        ]
        param = self.catalog.get_param(param_name)
        answer = {"locations": [], "parameter": False}
        if self._asks_parameter(param, attribute, value):
            answer = self._ask_override_scope(
                param_name, value, (ALL_FAMILIES, schedule_name), [], True, attribute
            )
            if answer is None:
                return False
        for target in targets:
            self.catalog.apply_override(target, param_name, **{attribute: value})
        if answer["parameter"]:
            setattr(param, attribute, value)
        self.validate_all()
        return True

    def _schedule_table_rows(self, schedule) -> List[dict]:
        parameter_names = self._get_schedule_parameter_names(schedule)
        rows = self._parameter_table_rows(parameter_names, schedule.fams, schedule_window=True)
        rows.extend(self._all_families_rows(schedule, parameter_names))
        for fam in schedule.fams:
            rows.extend(self._family_table_rows(fam, parameter_names, schedule))
        self._mark_used_values(schedule, parameter_names, rows)
        return rows

    @staticmethod
    def _value_source(schedule, fam, param_name: str, attribute: str) -> str:
        """Where the value ``fam`` gets in ``schedule`` comes from: "schedule", "family" or "parameter"."""
        if attribute == "value":
            if param_name == SCHEDULE_FILTER_PARAM:
                return "schedule"  # the schedule filter sets it
            if "value" in schedule.family_overrides.get(fam.name, {}).get(param_name, {}) and \
                    not (fam.catalog is not None and fam.catalog.is_type_value(fam.name, param_name)):
                return "schedule"
        return "family" if attribute in fam.overrides.get(param_name, {}) else "parameter"

    def _mark_used_values(self, schedule, parameter_names: Sequence[str], rows: List[dict]):
        """Bold the cells holding the values the schedule ends up using.

        A family's cell is bold when the schedule or the family sets its own value; the
        Parameter cell when a family falls back to the parameter's (or no family has the
        column). The Default Header and Default Column Width are bold unless the schedule
        overrides them.
        """
        families_with = {
            name: [fam for fam in schedule.fams if name in schedule.family_param_names(fam)]
            for name in parameter_names
        }
        formulas = {
            fam.name: {param.name: param.formula for param in fam.resolved_params()} for fam in schedule.fams
        }
        for row in rows:
            field = row.get("param_field")
            for index, cell in enumerate(row["cells"]):
                name = parameter_names[index]
                if cell["state"] == "none" or cell.get("formula_in_use"):
                    continue
                if field == "header_text":
                    cell["bold"] = name not in schedule.header_text_overrides
                elif field == "grid_column_width":
                    cell["bold"] = name not in schedule.grid_column_width_overrides
                elif field and field != "name":
                    attribute = next(a for a, f in self._parameter_row_fields.items() if f == field)
                    families = families_with[name]
                    if attribute == "value":
                        # A family whose formula sets the value doesn't use the parameter's.
                        families = [fam for fam in families if not formulas[fam.name].get(name)]
                        if families_with[name] and not families:
                            cell["bold"] = False
                            continue
                    cell["bold"] = not families or any(
                        self._value_source(schedule, fam, name, attribute) == "parameter" for fam in families
                    )
                elif row.get("family") and not row.get("all_families"):
                    fam = self.catalog.get_family(row["family"])
                    cell["bold"] = self._value_source(schedule, fam, name, row["attribute"]) != "parameter"

    def _family_window_rows(self, fam) -> List[dict]:
        parameter_names = [param.name for param in fam.custom_params]
        return self._parameter_table_rows(parameter_names, [fam]) + self._family_table_rows(fam, parameter_names)

    def _family_cell_action(self, table: "OverrideTable", rows_builder, row_index: int, column_index: int):
        """A family cell's button in the Schedule Builder: Add Parameter to Family, or Remove."""
        action = table.rows[row_index]["cells"][column_index].get("action")
        if action == FAMILY_REMOVE_ACTION:
            return self._remove_parameter_from_table(table, rows_builder, row_index, column_index)
        return self._add_parameter_from_table(table, rows_builder, row_index, column_index)

    def _remove_parameter_from_table(self, table: "OverrideTable", rows_builder, row_index: int, column_index: int):
        """Remove (user, 2026-12-28): take the column's parameter out of the row's family, after asking. The
        parameter stays in the database and the column stays on the schedules, empty for this family."""
        family_name = table.rows[row_index]["family"]
        param_name = table.parameter_names[column_index]
        fam = self.catalog.get_family(family_name)
        if fam is None or param_name not in {param.name for param in fam.params}:
            return False
        if param_name in COMMON_PARAM_NAMES:
            messagebox.showinfo("Common Parameter", f"{param_name} is on every family and can't be removed.",
                                parent=table.winfo_toplevel())
            return False
        using = [schedule.name for schedule in self.catalog.schedules
                 if fam in schedule.fams and param_name in {param.name for param in schedule.params}]
        message = (f"Remove {param_name} from family {family_name}?\n\nIt comes off this family everywhere, with the "
                   "family's own Default Value, Formula, Group Under and Instance or Type for it, and its Schedule "
                   "Default Values. The parameter stays in the database.")
        if using:
            message += f"\n\nThe column stays on these schedules, empty for this family:\n{self._listed(using, 8)}"
        if not messagebox.askyesno("Remove Parameter From Family", message, parent=table.winfo_toplevel()):
            return False
        try:
            self.catalog.remove_family_param(family_name, param_name)
        except ValueError as exc:
            messagebox.showerror("Cannot Remove Parameter", str(exc), parent=table.winfo_toplevel())
            return False
        self.validate_all()
        self._append_message(f"Removed {param_name} from family {family_name}.")
        table.set_rows(rows_builder())
        return True

    def _family_cell_menu(self, table: "OverrideTable", rows_builder, row_index: int, column_index: int):
        """Right-click on a family's cell: Remove the column's parameter from the family, or Add it."""
        row = table.rows[row_index]
        family_name = row.get("family")
        fam = self.catalog.get_family(family_name) if family_name and not row.get("all_families") else None
        param_name = table.parameter_names[column_index]
        if fam is None or self.catalog.get_param(param_name) is None:
            return []
        if param_name not in {param.name for param in fam.params}:
            return [(f"Add {param_name} To {family_name}",
                     lambda: self._add_parameter_from_table(table, rows_builder, row_index, column_index))]
        if param_name in COMMON_PARAM_NAMES:
            return []
        return [(f"Remove {param_name} From {family_name}...",
                 lambda: self._remove_parameter_from_table(table, rows_builder, row_index, column_index))]

    def _add_parameter_from_table(self, table: "OverrideTable", rows_builder, row_index: int, column_index: int):
        """The "Add Parameter to Family" button: link the column's parameter to the row's family."""
        fam = self.catalog.get_family(table.rows[row_index]["family"])
        param = self.catalog.get_param(table.parameter_names[column_index])
        try:
            fam.add_param(param)
        except ValueError as exc:
            messagebox.showerror("Cannot add parameter", str(exc), parent=table.winfo_toplevel())
            return
        self.validate_all()
        table.set_rows(rows_builder())

    def _edit_table_cell(self, table: "OverrideTable", rows_builder, schedule_name, row_index: int, column_index: int,
                         on_columns_changed=None):
        """Edit one table cell in place; on commit, run the override prompt and refresh.

        Tab moves on to the next editable cell in the row. A Parameter section cell
        edits the parameter itself; a change to its name, Default Header or Default Column
        Width calls ``on_columns_changed(field)`` (the columns need redrawing) instead.
        """
        row = table.rows[row_index]
        if not row["cells"][column_index].get("editable"):
            return None
        param_name = table.parameter_names[column_index]
        if row.get("param_field"):
            return self._edit_parameter_cell(table, rows_builder, schedule_name, row_index, column_index, on_columns_changed)
        attribute = row["attribute"]
        family_name = row["family"]
        all_families = row.get("all_families", False)
        if all_families:
            cell = row["cells"][column_index]
            own = {attribute: cell["text"]} if cell["state"] == "set" else {}
            if cell["text"] == "(Varies)":
                placeholder = "Varies: Type a Value to Set Every Family"
            elif attribute == "value":
                placeholder = "Blank Uses Each Family Default Value"
            else:
                placeholder = f"Blank Uses Parameter {self._attribute_term(attribute)}"
        elif schedule_name is None:
            own = self.catalog.get_family(family_name).overrides.get(param_name, {})
            placeholder = f"Blank Uses Parameter {self._attribute_term(attribute)}"
        elif attribute in self._family_level_attributes:
            own = self.catalog.get_family(family_name).overrides.get(param_name, {})
            placeholder = f"Blank Uses Parameter {self._attribute_term(attribute)}"
        else:
            own = self._get_schedule(schedule_name).family_overrides.get(family_name, {}).get(param_name, {})
            placeholder = f"Blank Uses Family {self._attribute_term(attribute)}"
        current = self._attribute_text(attribute, own.get(attribute))
        current = "" if current is None else str(current)
        if attribute == "formula" and own.get("formula") == "":
            current = NO_FORMULA
        # A family-level setting on a schedule's family row sets the family itself.
        location_schedule = None if attribute in self._family_level_attributes else schedule_name

        def commit(text):
            if cell_text(text) == current:
                return
            try:
                if all_families:
                    self._override_all_families(schedule_name, param_name, text, attribute)
                else:
                    self._override_value((family_name, location_schedule), param_name, text, attribute)
            except ValueError as exc:
                messagebox.showerror("Invalid value", str(exc), parent=table.winfo_toplevel())
            table.set_rows(rows_builder())

        def edit_next():
            cells = table.rows[row_index]["cells"]
            next_column = next(
                (index for index in range(column_index + 1, len(cells)) if cells[index].get("editable")),
                None,
            )
            if next_column is not None:
                self._edit_table_cell(table, rows_builder, schedule_name, row_index, next_column)

        if attribute == "formula":
            if all_families:
                families = list(self._get_schedule(schedule_name).fams)
                context = f"Family Default Formula for every family in {schedule_name}. {placeholder}."
            else:
                families = [self.catalog.get_family(family_name)]
                context = f"Family Default Formula for {family_name}. {placeholder}."
            return self.open_formula_builder(
                "" if current == NO_FORMULA else current, commit, param_name=param_name, families=families,
                context=context + " No Formula gives the family no formula, whatever the default is.",
                parent=table.winfo_toplevel(), no_formula=NO_FORMULA,
            )

        return table.start_cell_edit(
            row_index,
            column_index,
            current,
            commit,
            placeholder=placeholder,
            choices=(
                self._revit_dropdown_values("group_under") if attribute == "group_under"
                else ["Instance", "Type"] if attribute == "instance_param" else None
            ),
            on_tab=edit_next,
        )

    def _edit_parameter_cell(self, table, rows_builder, schedule_name, row_index, column_index, on_columns_changed,
                             rename=False):
        """Edit a Parameter section cell in place: it sets the parameter for every family and schedule.
        In the Schedule Builder a Name cell first offers to swap the column for another parameter;
        ``rename`` (its Edit Parameter Instead... button) renames the parameter itself."""
        row = table.rows[row_index]
        field = row["param_field"]
        if field == "name" and schedule_name is not None and not rename:
            return self._open_swap_column(
                table, schedule_name, column_index, on_columns_changed,
                rename=lambda: self._edit_parameter_cell(
                    table, rows_builder, schedule_name, row_index, column_index, on_columns_changed, rename=True),
            )
        param = self.catalog.get_param(table.parameter_names[column_index])
        if field == "name" and rename and param is not None:
            # Edit Parameter Instead... (user, 2026-12-28): the Parameter Name Builder, so the new name follows
            # the naming scheme; the table redraws after the rename.
            window = self._open_param_name_builder(
                self.catalog.params.index(param),
                on_renamed=lambda _param: on_columns_changed("name") if on_columns_changed is not None else None)
            if window is not None:
                owned(window, table.winfo_toplevel())
            return window
        if field == "header_text":
            current = param._header_text or ""
        elif field == "name":
            current = param.name
        else:
            current = row["cells"][column_index]["text"]

        def commit(text):
            if cell_text(text) == current:
                return
            try:
                self._set_param_from_table(param.name, field, text)
            except ValueError as exc:
                messagebox.showerror("Invalid value", str(exc), parent=table.winfo_toplevel())
                return
            if field in ("name", "header_text", "grid_column_width") and on_columns_changed is not None:
                on_columns_changed(field)
            else:
                table.set_rows(rows_builder())

        def edit_next():
            cells = table.rows[row_index]["cells"]
            next_column = next(
                (index for index in range(column_index + 1, len(cells)) if cells[index].get("editable")),
                None,
            )
            if next_column is not None:
                self._edit_table_cell(table, rows_builder, schedule_name, row_index, next_column, on_columns_changed)

        if field == "formula":
            return self.open_formula_builder(
                current, commit, param_name=param.name,
                context="Parameter Default Formula: sets the parameter for every family and schedule.",
                parent=table.winfo_toplevel(),
            )

        choices = None
        if field == "group_under":
            choices = self._revit_dropdown_values("group_under")
        elif field == "instance_param":
            choices = ["Instance", "Type"]
        return table.start_cell_edit(
            row_index,
            column_index,
            current,
            commit,
            placeholder="Blank Uses the Parameter Name" if field == "header_text"
            else "Sets the Parameter for Every Family and Schedule",
            choices=choices,
            on_tab=edit_next,
        )

    def _build_override_table(self, parent, parameter_names, rows, **kwargs) -> "OverrideTable":
        """An ``OverrideTable`` with scroll bars, packed into ``parent``.

        Every table window wraps body text and grows its rows to fit, except formula rows, which stay
        one line (user, 2026-12-11: the standard for all table windows).
        """
        kwargs.setdefault("wrap_body", True)
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        table = OverrideTable(frame, parameter_names, rows=rows, **kwargs)
        x_scroll = ttk.Scrollbar(frame, orient="horizontal", command=table.xview)
        y_scroll = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        table.configure(
            xscrollcommand=lambda *view: (x_scroll.set(*view), table.on_view_changed()),
            yscrollcommand=lambda *view: (y_scroll.set(*view), table.on_view_changed()),
        )
        table.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        return table


    # Room left for the taskbar and the window's title bar when fitting a window to the screen.
    _screen_margin = 80

    def _fit_window(self, window, row, geometry, margin=24):
        """Open ``window`` at ``geometry`` (``"WxH"`` or ``"WxH+X+Y"``), made big enough that every
        widget in ``row`` (a button row) and everything stacked in the window shows, as far as the
        screen allows, and keep it from being made smaller than the button row.

        Works from the asked-for size: before a window is shown, Tk reports it as 1x1.
        """
        window.update_idletasks()
        size, _, position = geometry.partition("+")
        width, height = (int(value) for value in size.split("x"))
        screen_width = window.winfo_screenwidth()
        screen_height = window.winfo_screenheight() - self._screen_margin
        needed_width = min(row.winfo_reqwidth() + margin, screen_width)
        width = min(max(width, needed_width), screen_width)
        height = min(max(height, window.winfo_reqheight()), screen_height)
        window.minsize(needed_width, min(300, screen_height))
        if position:
            x, y = (int(value) for value in position.split("+")[:2])
        else:
            x, y = (screen_width - width) // 2, (screen_height - height) // 2
        # Keep the whole window, buttons at the bottom included, on the screen.
        x = max(0, min(x, screen_width - width))
        y = max(0, min(y, screen_height - height))
        window.geometry(f"{width}x{height}+{x}+{y}")

    # --- delete --------------------------------------------------------------------

    def _selected_items(self, tree, items, kind: str, action: str):
        """The catalog items selected in ``tree``; warns and returns ``[]`` when none are."""
        selection = tree.selection() if tree is not None else ()
        if not selection:
            plural = {"family": "Families"}.get(kind, f"{kind.title()}s")
            messagebox.showwarning(
                f"Select {plural}", f"Select the {plural.lower()} to {action} on the {plural} tab first.",
                parent=getattr(self, "root", None),
            )
            return []
        return [items[int(iid)] for iid in selection]

    @staticmethod
    def _listed(names, limit: int = 15) -> str:
        names = list(names)
        shown = "\n".join(f"  {name}" for name in names[:limit])
        return shown + (f"\n  ...and {len(names) - limit} more" if len(names) > limit else "")

    def delete_params_message(self, names) -> str:
        """What deleting parameters ``names`` takes with it, for the confirmation."""
        names = set(names)
        lines = [f"Delete {len(names)} parameter(s) from the database?", "", self._listed(sorted(names)), ""]
        families = [fam.name for fam in self.catalog.families if names & {param.name for param in fam.params}]
        schedules = [s.name for s in self.catalog.schedules if names & {param.name for param in s.params}]
        sections = [section.name for section in self.catalog.sections if names & set(section.members)]
        combined = [c.name for c in self.catalog.combined_params if names & set(c.parameter_names)]
        known = self.catalog.known_names()
        users = sorted(
            param.name for param in self.catalog.params
            if param.name not in names and param.formula
            and names & set(scan_references(param.formula, known)[0])
        )
        users += sorted(
            f"{fam.name}: {name}" for fam in self.catalog.families for name, overrides in fam.overrides.items()
            if name not in names and overrides.get("formula")
            and names & set(scan_references(overrides["formula"], known)[0])
        )
        for label, found in (("Families", families), ("Schedules (the column goes)", schedules),
                             ("Sections", sections), ("Combined parameters (the part goes)", combined)):
            if found:
                lines += [f"{label}: {len(found)}", self._listed(found, 8), ""]
        if users:
            lines += ["These formulas use them and will show an error:", self._listed(users, 8), ""]
        lines.append("Revit keeps the shared parameter in families and projects that already have it.")
        return "\n".join(lines)

    def _delete_selected_params(self):
        """Delete Parameters...: delete the parameters selected on the Parameters tab."""
        params = self._selected_items(self.param_tree, self.catalog.params, "parameter", "delete")
        if params and messagebox.askyesno(
            "Delete Parameters", self.delete_params_message(param.name for param in params),
            icon=messagebox.WARNING, default=messagebox.NO, parent=getattr(self, "root", None),
        ):
            self._delete_params([param.name for param in params])

    def _delete_params(self, names):
        for name in names:
            self.catalog.remove_param(name)
        self.validate_all()
        self.render_tables()
        self._append_message(f"Deleted {len(names)} parameter(s): {', '.join(names)}.")

    def _delete_selected_families(self):
        """Delete Families...: delete the families selected on the Families tab."""
        families = self._selected_items(self.family_tree, self.catalog.families, "family", "delete")
        if not families:
            return
        names = [fam.name for fam in families]
        schedules = [s.name for s in self.catalog.schedules if set(names) & {fam.name for fam in s.fams}]
        message = f"Delete {len(names)} {'family' if len(names) == 1 else 'families'} from the database?\n\n{self._listed(names)}\n\n"
        if schedules:
            message += f"They come off these schedules: {len(schedules)}\n{self._listed(schedules, 8)}\n\n"
        message += "The .rfa files and Revit projects aren't touched."
        if messagebox.askyesno("Delete Families", message, icon=messagebox.WARNING, default=messagebox.NO,
                               parent=getattr(self, "root", None)):
            self._delete_families(names)

    # The Add Family window's fields, in order: (attribute, label).
    _add_family_fields = (
        ("category", "Revit Category"), ("client", "Client"), ("country", "Country"),
        ("category_1", "Category 1"), ("category_2", "Category 2"), ("description", "Description"),
    )

    def _open_add_family_window(self, on_added=None):
        """Add Family... (user, 2026-12-23): a new family in the database. ``on_added(fam)`` runs after it's
        added (the Schedule Builder's Create New...: the family joins the schedule too).

        Its name is built from the fields with the Family Name Builder's format until it's typed over.
        Parameters can be copied from another family; otherwise it starts with none.
        """
        window = tk.Toplevel(self.root)
        window.title("Add Family")
        owned(window, self.root)
        grab(window)
        window.geometry("560x420")
        ttk.Label(window, text="Add Family", style="Section.TLabel").pack(anchor="w", padx=12, pady=(10, 6))

        fields = ttk.Frame(window)
        fields.pack(fill="x", padx=12)
        fields.columnconfigure(1, weight=1)
        variables = {}
        boxes = {}
        for row, (attribute, label) in enumerate(self._add_family_fields):
            ttk.Label(fields, text=f"{label}:").grid(row=row, column=0, sticky="w", pady=3)
            variables[attribute] = tk.StringVar(window)
            if attribute == "description":
                box = ttk.Entry(fields, textvariable=variables[attribute])
            else:
                box = SearchableCombobox(fields, textvariable=variables[attribute],
                                         values=[""] + list(self._dropdown_values(attribute)), state="readonly")
            box.grid(row=row, column=1, sticky="ew", padx=(8, 0), pady=3)
            boxes[attribute] = box

        family_names = [fam.name for fam in self.catalog.families]
        copy_row = len(self._add_family_fields)
        ttk.Label(fields, text="Parameters From:").grid(row=copy_row, column=0, sticky="w", pady=3)
        copy_var = tk.StringVar(window)
        SearchableCombobox(fields, textvariable=copy_var, values=[""] + family_names, state="readonly").grid(
            row=copy_row, column=1, sticky="ew", padx=(8, 0), pady=3)
        ttk.Label(fields, text="Optional: the new family gets that family's parameters.", foreground="#6b7280").grid(
            row=copy_row + 1, column=1, sticky="w", padx=(8, 0))

        name_box = ttk.Frame(window)
        name_box.pack(fill="x", padx=12, pady=(12, 2))
        ttk.Label(name_box, text="Name:", style="Section.TLabel").pack(side="left")
        name_var = tk.StringVar(window)
        ttk.Entry(name_box, textvariable=name_var, font=("Segoe UI", 11)).pack(
            side="left", fill="x", expand=True, padx=(8, 0))
        ttk.Label(window, text="Built from the fields above with the Family Name Builder's format. Type to use "
                               "another name.", foreground="#6b7280", wraplength=530, justify="left").pack(
            anchor="w", padx=12)

        built = {"name": ""}

        def values():
            return {attribute: cell_text(variables[attribute].get()) or None for attribute, _ in self._add_family_fields}

        def refresh_name(*_args):
            for kind in CODE_KINDS:
                if variables[kind].get() == ADD_NEW:
                    added = self._ask_new_code_entry(kind, parent=window)
                    choices = [""] + list(self._dropdown_values(kind))
                    boxes[kind].configure(values=choices)
                    boxes[kind]._all = choices
                    variables[kind].set(added or "")
                    return
            terms = values()
            terms.update({f"{kind}_code": self.catalog.code(kind, terms[kind]) for kind in CODED_KINDS})
            new_built = self.catalog.build_family_name(SimpleNamespace(**terms))
            # The name follows the fields until it's typed over.
            if name_var.get() == built["name"]:
                name_var.set(new_built)
            built["name"] = new_built

        for variable in variables.values():
            variable.trace_add("write", refresh_name)

        def add():
            name = cell_text(name_var.get())
            if not name:
                messagebox.showerror("Name Needed", "Give the family a name.", parent=window)
                return None
            source = self.catalog.get_family(copy_var.get()) if copy_var.get() else None
            param_names = [param.name for param in source.custom_params] if source is not None else []
            try:
                fam = self.catalog.add_family(name, param_names, **values())
            except ValueError as exc:
                messagebox.showerror("Can't Add Family", str(exc), parent=window)
                return None
            window.destroy()
            self._show_new_family(fam, source)
            if on_added is not None:
                on_added(fam)
            return fam

        buttons = ttk.Frame(window)
        buttons.pack(fill="x", side="bottom", padx=12, pady=10)
        ttk.Button(buttons, text="Add Family", command=add, style="Action.TButton").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=window.destroy).pack(side="right", padx=(0, 6))
        window.bind("<Escape>", lambda _event: window.destroy())
        boxes["category"].focus_set()
        # For tests.
        window.variables, window.copy_var, window.name_var, window.add = variables, copy_var, name_var, add
        return window

    def _duplicate_selected_family(self):
        """Duplicate Family...: copy the family selected on the Families tab."""
        selection = self.family_tree.selection() if self.family_tree is not None else ()
        if len(selection) != 1:
            messagebox.showwarning(
                "Select a Family", "Select one family on the Families tab to duplicate.",
                parent=getattr(self, "root", None),
            )
            return None
        return self.ask_duplicate_family(self.catalog.families[int(selection[0])].name)

    def ask_duplicate_family(self, family_name: str):
        """The Duplicate Family box: name the copy, and choose whether it joins the family's schedules."""
        parent = getattr(self, "root", None)
        dialog = tk.Toplevel(parent)
        dialog.title("Duplicate Family")
        if parent is not None:
            owned(dialog, parent)
        grab(dialog)
        dialog.geometry("460x200")
        fam = self.catalog.get_family(family_name)
        schedules = [schedule.name for schedule in self.catalog.schedules if fam in schedule.fams]
        ttk.Label(dialog, text=f"Copy of: {family_name}").pack(anchor="w", padx=10, pady=(10, 2))
        ttk.Label(dialog, text="It gets the family's codes, categories, parameters and its own Default Values, "
                               "Formulas and Group Under.", wraplength=430, justify="left",
                  foreground="#6b7280").pack(anchor="w", padx=10)
        ttk.Label(dialog, text="New Family Name:", style="Section.TLabel").pack(anchor="w", padx=10, pady=(6, 4))
        name_var = tk.StringVar(dialog, value=self.catalog.family_copy_name(family_name))
        entry = ttk.Entry(dialog, textvariable=name_var)
        entry.pack(fill="x", padx=10, pady=2)
        entry.focus_set()
        entry.select_range(0, "end")
        schedules_var = tk.BooleanVar(dialog, value=False)
        check = ttk.Checkbutton(dialog, variable=schedules_var,
                                text=f"Also Add It to the Schedules This Family Is On ({len(schedules)})")
        check.pack(anchor="w", padx=10, pady=(6, 0))
        if not schedules:
            check.state(["disabled"])

        def duplicate():
            try:
                copied = self.catalog.duplicate_family(family_name, name_var.get(), on_schedules=schedules_var.get())
            except ValueError as exc:
                messagebox.showwarning("Cannot Duplicate Family", str(exc), parent=dialog)
                return None
            dialog.destroy()
            on = (f", on its {len(schedules)} schedule(s)" if schedules_var.get() and schedules
                  else ". Add it to schedules in the Schedule Builder")
            self._show_new_family(copied, message=f"Duplicated family '{family_name}' as '{copied.name}'{on}.")
            return copied

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", side="bottom", padx=10, pady=(4, 8))
        ttk.Button(buttons, text="Duplicate", command=duplicate, style="Action.TButton").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=(0, 6))
        entry.bind("<Return>", lambda _event: duplicate())
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        # For tests.
        dialog.name_var, dialog.schedules_var, dialog.duplicate = name_var, schedules_var, duplicate
        return dialog

    def _show_new_family(self, fam, source=None, message=None):
        """Bring a just-added family into view: it could be hidden by the search."""
        search_var = getattr(self, "_search_vars", {}).get("families")
        if search_var is not None:
            search_var.set("")
        self.validate_all()
        copied = f", with {len(fam.custom_params)} parameter(s) from '{source.name}'" if source is not None else ""
        self._append_message(message or f"Added family '{fam.name}'{copied}. Add it to schedules in the Schedule Builder.")
        row_id = str(self.catalog.families.index(fam))
        if self.family_tree is not None and self.family_tree.exists(row_id):
            self.family_tree.selection_set(row_id)
            self.family_tree.see(row_id)

    def _delete_families(self, names):
        for name in names:
            self.catalog.remove_family(name)
        self.validate_all()
        self.render_tables()
        self._append_message(f"Deleted {len(names)} {'family' if len(names) == 1 else 'families'}: {', '.join(names)}.")

    def _remove_params_from_selected_family(self):
        """Family Parameters...: the Family Parameters window for the family selected on the Families tab."""
        families = self._selected_items(self.family_tree, self.catalog.families, "family", "change")
        if not families:
            return None
        if len(families) > 1:
            messagebox.showwarning("Select One Family", "Select one family to change its parameters.",
                                   parent=getattr(self, "root", None))
            return None
        return self._open_family_params_window(families[0])

    @staticmethod
    def _family_params_text(fam) -> str:
        """The Families tab's Parameters cell: how many, then their names (so Search finds them)."""
        names = [param.name for param in fam.custom_params]
        return f"{len(names)}: " + "; ".join(names) if names else "0 (click to add)"

    def _family_params_remove_message(self, fam, names) -> str:
        using = [s.name for s in self.catalog.schedules if fam in s.fams and set(names) & {p.name for p in s.params}]
        message = f"Remove these parameters from family {fam.name}?\n\n{self._listed(names)}"
        if fam.overrides and set(names) & set(fam.overrides):
            message += "\n\nThe family's Default Values for them go too."
        if using:
            message += f"\n\nThe columns stay on these schedules, empty for this family:\n{self._listed(using, 8)}"
        return message

    def _open_family_params_window(self, fam, on_saved=None):
        """Family Parameters (user, 2026-12-23): add parameters to a family and remove them, then Save.

        Two searchable lists: the family's parameters, and the database's other parameters. Nothing
        changes until Save; removing asks first. The common IPS_GROUP_* parameters aren't listed.
        """
        parent = getattr(self, "root", None)
        window = tk.Toplevel(parent)
        window.title(f"Family Parameters: {fam.name}")
        if parent is not None:
            owned(window, parent)
        grab(window)
        window.geometry("980x600")
        ttk.Label(window, text=f"Parameters of {fam.name}", style="Section.TLabel").pack(anchor="w", padx=12, pady=(10, 2))
        ttk.Label(window, text="Select parameters and click Add or Remove (or double-click one), then Save. "
                               "Ctrl-click or Shift-click selects several. Common parameters (IPS_GROUP_*) stay on "
                               "every family.", foreground="#6b7280", wraplength=940, justify="left").pack(
            anchor="w", padx=12, pady=(0, 6))

        current = [param.name for param in fam.custom_params]
        chosen = list(current)  # what Save keeps, in order
        texts = {param.name: f"{param.name}  {param.header_text or ''}".rstrip()
                 for param in self.catalog.params if param.name not in COMMON_PARAM_NAMES}

        body = ttk.Frame(window)
        body.pack(fill="both", expand=True, padx=12)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(2, weight=1)
        body.rowconfigure(2, weight=1)
        lists = {}
        for column, key, heading in ((0, "in", "In This Family"), (2, "out", "Other Parameters in the Database")):
            ttk.Label(body, text=heading, style="Section.TLabel").grid(row=0, column=column, sticky="w")
            search_var = tk.StringVar(window)
            search = ttk.Frame(body)
            search.grid(row=1, column=column, sticky="ew", pady=(2, 4))
            ttk.Label(search, text="Search:").pack(side="left", padx=(0, 6))
            ttk.Entry(search, textvariable=search_var).pack(side="left", fill="x", expand=True)
            frame = ttk.Frame(body)
            frame.grid(row=2, column=column, sticky="nsew")
            listbox = tk.Listbox(frame, selectmode="extended", exportselection=False)
            scroll = ttk.Scrollbar(frame, orient="vertical", command=listbox.yview)
            listbox.configure(yscrollcommand=scroll.set)
            listbox.pack(side="left", fill="both", expand=True)
            scroll.pack(side="left", fill="y")
            count = ttk.Label(body, text="")
            count.grid(row=3, column=column, sticky="w")
            lists[key] = {"listbox": listbox, "search": search_var, "shown": [], "count": count}

        def names_for(key):
            if key == "in":
                return list(chosen)
            return sorted((name for name in texts if name not in chosen), key=str.lower)

        def refresh(*_args):
            for key, item in lists.items():
                words = item["search"].get().casefold().split()
                every = names_for(key)
                item["shown"] = [name for name in every if all(word in texts.get(name, name).casefold() for word in words)]
                item["listbox"].delete(0, "end")
                for name in item["shown"]:
                    item["listbox"].insert("end", texts.get(name, name))
                    if key == "in" and name not in current:
                        item["listbox"].itemconfigure("end", foreground="#15803d")
                    elif key == "out" and name in current:
                        item["listbox"].itemconfigure("end", foreground="#b91c1c")
                item["count"].configure(text=f"{len(item['shown'])} of {len(every)} shown")
            added = [name for name in chosen if name not in current]
            removed = [name for name in current if name not in chosen]
            summary.configure(text=f"To add: {len(added)}. To remove: {len(removed)}." if added or removed
                              else "No changes yet.")

        def selected(key):
            item = lists[key]
            return [item["shown"][index] for index in item["listbox"].curselection()]

        def add(names=None):
            for name in names if names is not None else selected("out"):
                if name not in chosen:
                    chosen.append(name)
            refresh()

        def remove(names=None):
            for name in names if names is not None else selected("in"):
                if name in chosen:
                    chosen.remove(name)
            refresh()

        middle = ttk.Frame(body)
        middle.grid(row=2, column=1, padx=8)
        ttk.Button(middle, text="← Add", command=add).pack(fill="x", pady=(0, 6))
        ttk.Button(middle, text="Remove →", command=remove).pack(fill="x")
        lists["out"]["listbox"].bind("<Double-Button-1>", lambda _event: add())
        lists["in"]["listbox"].bind("<Double-Button-1>", lambda _event: remove())
        for item in lists.values():
            item["search"].trace_add("write", refresh)

        def save():
            added = [name for name in chosen if name not in current]
            removed = [name for name in current if name not in chosen]
            if not added and not removed:
                window.destroy()
                return True
            if removed and not messagebox.askyesno("Remove Parameters From Family",
                                                   self._family_params_remove_message(fam, removed), parent=window):
                return False
            for name in removed:
                self.catalog.remove_family_param(fam.name, name)
            for name in added:
                fam.add_param(self.catalog.get_param(name))
            window.destroy()
            self.validate_all()
            if on_saved is not None:
                on_saved()
            parts = ([f"added {', '.join(added)}"] if added else []) + ([f"removed {', '.join(removed)}"] if removed else [])
            self._append_message(f"Family {fam.name}: {'; '.join(parts)}.")
            return True

        bottom = ttk.Frame(window)
        bottom.pack(fill="x", side="bottom", padx=12, pady=10)
        summary = ttk.Label(bottom, text="")
        summary.pack(side="left")
        ttk.Button(bottom, text="Save", command=save, style="Action.TButton").pack(side="right")
        ttk.Button(bottom, text="Cancel", command=window.destroy).pack(side="right", padx=(0, 6))
        window.bind("<Escape>", lambda _event: window.destroy())
        refresh()
        # For tests.
        window.lists, window.chosen, window.add, window.remove, window.save = lists, chosen, add, remove, save
        return window

    def _remove_family_params(self, family_name: str, names):
        for name in names:
            self.catalog.remove_family_param(family_name, name)
        self.validate_all()
        self.render_tables()
        self._append_message(f"Removed {len(names)} parameter(s) from family {family_name}: {', '.join(names)}.")

    def _delete_selected_schedules(self):
        """Delete Schedules...: delete the schedules selected on the Schedules tab."""
        schedules = self._selected_items(self.group_tree, self.catalog.schedules, "schedule", "delete")
        if not schedules:
            return
        names = [s.name for s in schedules]
        message = (f"Delete {len(names)} schedule(s) from the database?\n\n{self._listed(names)}\n\n"
                   "The macro stops making them. Schedules it already made in Revit stay there until "
                   "you delete them in Revit.")
        if messagebox.askyesno("Delete Schedules", message, icon=messagebox.WARNING, default=messagebox.NO,
                               parent=getattr(self, "root", None)):
            self._delete_schedules(names)

    def _delete_schedules(self, names):
        for name in names:
            self.catalog.remove_schedule(name)
        self.validate_all()
        self.render_tables()
        self._append_message(f"Deleted {len(names)} schedule(s): {', '.join(names)}.")

    def _duplicate_selected_schedule(self):
        """Duplicate Schedule...: copy the schedule selected on the Schedules tab."""
        selection = self.group_tree.selection() if self.group_tree is not None else ()
        if len(selection) != 1:
            messagebox.showwarning(
                "Select a Schedule", "Select one schedule on the Schedules tab to duplicate.",
                parent=getattr(self, "root", None),
            )
            return None
        return self.ask_duplicate_schedule(self.catalog.schedules[int(selection[0])].name)

    def ask_duplicate_schedule(self, schedule_name: str):
        """The Duplicate Schedule box: name the copy; Duplicate makes it and opens it in the Schedule Builder."""
        parent = getattr(self, "root", None)
        dialog = tk.Toplevel(parent)
        dialog.title("Duplicate Schedule")
        owned(dialog, parent)
        grab(dialog)
        dialog.geometry("420x150")
        ttk.Label(dialog, text=f"Copy of: {schedule_name}").pack(anchor="w", padx=10, pady=(10, 2))
        ttk.Label(dialog, text="New Schedule Name:", style="Section.TLabel").pack(anchor="w", padx=10, pady=(4, 4))
        name_var = tk.StringVar(dialog, value=self.catalog.copy_name(schedule_name))
        entry = ttk.Entry(dialog, textvariable=name_var)
        entry.pack(fill="x", padx=10, pady=4)
        entry.focus_set()
        entry.select_range(0, "end")

        def duplicate():
            try:
                copy = self._duplicate_schedule(schedule_name, name_var.get())
            except ValueError as exc:
                messagebox.showwarning("Cannot Duplicate Schedule", str(exc), parent=dialog)
                return
            dialog.destroy()
            self._open_detail_window("schedule", copy.name)

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=10, pady=(4, 8))
        ttk.Button(buttons, text="Duplicate", command=duplicate, style="Action.TButton").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=(0, 6))
        entry.bind("<Return>", lambda _event: duplicate())
        dialog.name_var, dialog.duplicate = name_var, duplicate  # for tests
        return dialog

    def _duplicate_schedule(self, schedule_name: str, new_name: str):
        copy = self.catalog.duplicate_schedule(schedule_name, cell_text(new_name))
        self.validate_all()
        self.render_tables()
        self._append_message(f"Duplicated schedule '{schedule_name}' as '{copy.name}'.")
        return copy


    def _pick_names(self, parent, title: str, choices, on_pick, hint: str = "", single=False, action="Add",
                    other_buttons=(), disabled_names=()):
        """A searchable, multi-select list of ``choices`` (``(name, search text)`` pairs).

        Add (``action``) calls ``on_pick(names)`` with the selected names; double-click adds one.
        Disabled names stay visible but cannot be selected. ``single`` allows only one.
        ``other_buttons``: ``(text, command)`` pairs on the left, which close the list first.
        """
        disabled_names = frozenset(disabled_names)
        picker = tk.Toplevel(parent)
        picker.title(title)
        owned(picker, parent)
        grab(picker)
        picker.geometry("560x520")

        search_bar = ttk.Frame(picker)
        search_bar.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(search_bar, text="Search:").pack(side="left", padx=(0, 6))
        search_var = tk.StringVar()
        search_entry = ttk.Entry(search_bar, textvariable=search_var)
        search_entry.pack(side="left", fill="x", expand=True)
        search_entry.focus_set()

        list_frame = ttk.Frame(picker)
        list_frame.pack(fill="both", expand=True, padx=10, pady=4)
        listbox = tk.Listbox(list_frame, selectmode="browse" if single else "extended", exportselection=False)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
        listbox.configure(yscrollcommand=scroll.set)
        listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        how = (f"Double-click one to {action.lower()} it." if single
               else "Ctrl-click or Shift-click to select several; double-click adds one.")
        help_text = " ".join(filter(None, [hint, how]))
        ttk.Label(picker, text=help_text, wraplength=530).pack(anchor="w", padx=10)

        shown = []

        def refresh(*_args):
            words = search_var.get().casefold().split()
            shown[:] = [name for name, text in choices if all(word in text.casefold() for word in words)]
            listbox.delete(0, "end")
            for index, name in enumerate(shown):
                listbox.insert("end", name)
                if name in disabled_names:
                    listbox.itemconfigure(index, foreground="gray")

        def prevent_disabled_click(event):
            index = listbox.nearest(event.y)
            bounds = listbox.bbox(index)
            if (0 <= index < len(shown) and bounds is not None
                    and bounds[1] <= event.y < bounds[1] + bounds[3]
                    and shown[index] in disabled_names):
                return "break"

        def clear_disabled_selection(_event=None):
            for index in listbox.curselection():
                if index < len(shown) and shown[index] in disabled_names:
                    listbox.selection_clear(index)

        def add(_event=None):
            selected = list(listbox.curselection())
            names = [shown[index] for index in selected if shown[index] not in disabled_names]
            if not names:
                message = "Select one or more available items first." if selected else "Select one or more first."
                messagebox.showinfo(title, message, parent=picker)
                return
            picker.destroy()
            on_pick(names)

        search_var.trace_add("write", refresh)
        listbox.bind("<ButtonPress-1>", prevent_disabled_click, add="+")
        listbox.bind("<<ListboxSelect>>", clear_disabled_selection, add="+")
        listbox.bind("<Double-1>", add)
        refresh()

        buttons = ttk.Frame(picker)
        buttons.pack(fill="x", padx=10, pady=(4, 10))
        ttk.Button(buttons, text=action, command=add, style="Action.TButton").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=picker.destroy).pack(side="right", padx=(0, 6))
        for text, command in other_buttons:
            ttk.Button(
                buttons, text=text, command=lambda command=command: (picker.destroy(), command()),
            ).pack(side="left", padx=(0, 6))
        picker.search_var = search_var  # for tests
        picker.listbox = listbox
        picker.disabled_names = disabled_names  # for tests
        picker.add = add
        return picker


    # --- detail windows ---------------------------------------------------------

    # Long enough to tell a single click from the first click of a double-click.
    _single_click_delay_ms = 300

    def _tree_cell_at(self, tree: ttk.Treeview, table_name: str, event):
        """``(row_id, column_number)`` of the body cell under the event, or ``None``."""
        if tree.identify_region(event.x, event.y) != "cell":
            return None
        row_id = tree.identify_row(event.y)
        try:
            column_number = int(tree.identify_column(event.x).replace("#", "")) - 1
        except ValueError:
            return None
        if not row_id or not 0 <= column_number < len(self._get_table_columns(table_name)):
            return None
        return row_id, column_number

    def _cancel_pending_tree_edit(self):
        pending = getattr(self, "_pending_tree_edit", None)
        if pending is not None:
            self.root.after_cancel(pending)
            self._pending_tree_edit = None

    def _on_tree_click(self, event, table_name: str):
        self._cancel_pending_tree_edit()
        tree = self.param_tree if table_name == "params" else self.family_tree
        cell = self._tree_cell_at(tree, table_name, event)
        if cell is None:
            return
        if table_name == "families":
            # No double-click on the Families tab, so there's nothing to wait for.
            if self._get_table_columns("families")[cell[1]] == "name":
                self._finish_tree_cell_edit(True)
                self._open_family_name_builder(int(cell[0]))
            elif self._get_table_columns("families")[cell[1]] == "parameters":
                self._finish_tree_cell_edit(True)
                self._open_family_params_window(self.catalog.families[int(cell[0])])
            else:
                self._start_tree_cell_edit(tree, table_name, *cell)
            return
        if self._get_table_columns("params")[cell[1]] == "name":
            self._finish_tree_cell_edit(True)
            self._open_param_name_builder(int(cell[0]))
            return

        def start():
            self._pending_tree_edit = None
            self._start_tree_cell_edit(tree, table_name, *cell)

        # Wait in case this is the first click of a double-click.
        self._pending_tree_edit = self.root.after(self._single_click_delay_ms, start)

    def _start_tree_cell_edit(self, tree: ttk.Treeview, table_name: str, row_id: str, column_number: int):
        """Edit one cell of a main table in place: Enter or clicking away saves, Escape cancels."""
        self._finish_tree_cell_edit(False)
        field_name = self._get_table_columns(table_name)[column_number]
        if field_name in self._shown_only_columns or not tree.exists(row_id):
            return
        if self._value_set_by_formula(table_name, row_id, field_name):
            return
        if table_name == "params" and field_name == "formula":
            param = self.catalog.params[int(row_id)]

            def save_formula(text):
                try:
                    self._apply_cell_value("params", int(row_id), "formula", text)
                except ValueError as exc:
                    messagebox.showerror("Invalid value", str(exc), parent=self.root)

            self.open_formula_builder(
                param.formula or "", save_formula, param_name=param.name,
                context="Parameter Default Formula: used by every family and schedule unless they override it.",
            )
            return
        if table_name == "params" and field_name == "unit_format":
            self._open_param_unit_format_editor(self.catalog.params[int(row_id)])
            return
        bbox = tree.bbox(row_id, f"#{column_number + 1}")
        if not bbox:
            return
        row_index = int(row_id)
        values = tree.item(row_id, "values")
        current_value = str(values[column_number]) if column_number < len(values) else ""

        dropdown_values = self._dropdown_values(field_name)
        if dropdown_values:
            editor = SearchableCombobox(tree, values=[""] + dropdown_values, state="readonly")
            editor.set(current_value)
        else:
            editor = ttk.Entry(tree)
            editor.insert(0, current_value)
            editor.selection_range(0, tk.END)
        x, y, width, height = bbox
        editor.place(x=x, y=y, width=width, height=height)
        editor.focus_set()

        finishing = False

        def finish(save: bool):
            nonlocal finishing
            if finishing or not editor.winfo_exists():
                return
            finishing = True
            new_value = editor.get()
            if new_value == ADD_NEW:
                new_value = (self._ask_new_code_entry(field_name, tree) if save else None) or current_value
            if save and new_value != current_value:
                try:
                    self._apply_cell_value(table_name, row_index, field_name, new_value)
                except ValueError as exc:
                    messagebox.showerror("Invalid value", str(exc), parent=self.root)
                    finishing = False
                    if editor.winfo_exists():
                        editor.focus_set()
                    return
            self._tree_cell_editor = None
            editor.destroy()

        self._tree_cell_editor = (editor, finish)
        editor.bind("<Return>", lambda _event: finish(True))
        editor.bind("<KP_Enter>", lambda _event: finish(True))
        editor.bind("<Escape>", lambda _event: finish(False))

        def focus_out(_event):
            # Opening the dropdown list moves focus into the combobox's own popdown.
            def check():
                if editor.winfo_exists() and not str(editor.tk.call("focus")).startswith(str(editor)):
                    finish(True)
            editor.after_idle(check)

        editor.bind("<FocusOut>", focus_out)
        if dropdown_values:
            editor.bind("<<ComboboxSelected>>", lambda _event: finish(True))

    def _finish_tree_cell_edit(self, save: bool):
        cell_editor = getattr(self, "_tree_cell_editor", None)
        if cell_editor is not None:
            cell_editor[1](save)

    def _open_selected_family_window(self, event):
        if self.family_tree is None:
            return
        row_id = self.family_tree.identify_row(event.y)
        if not row_id:
            return
        row_index = int(row_id)
        self._open_detail_window("family", row_index)

    def _open_selected_schedule_window(self, event):
        if self.group_tree is None:
            return
        row_id = self.group_tree.identify_row(event.y)
        if not row_id:
            return
        row_index = int(row_id)
        if row_index < 0 or row_index >= len(self.catalog.schedules):
            return
        self._open_detail_window("schedule", self.catalog.schedules[row_index].name)

    def _open_detail_window(self, item_type: str, row_index_or_name):
        if item_type == "family":
            self._open_family_window(row_index_or_name)
        else:
            self._open_schedule_window(str(row_index_or_name))

    def _open_family_window(self, row_index: int, replacing=None):
        """Family Details. With ``replacing`` (the window it reopens after an undo) it's built hidden and shown in
        that one's place once whole: no flash (user, 2026-12-28)."""
        if row_index < 0 or row_index >= len(self.catalog.families):
            return
        fam = self.catalog.families[row_index]
        columns = self._get_table_columns("families")
        title = "Family Details"

        form = tk.Toplevel(self.root)
        if replacing is not None:
            form.withdraw()
        form.title(title)
        owned(form, self.root)
        if replacing is None:
            grab(form)
        form.geometry("960x760")
        title_bar = ttk.Frame(form)
        title_bar.pack(fill="x", padx=12, pady=(10, 4))
        ttk.Label(title_bar, text=title, style="Title.TLabel").pack(side="left")
        self._info_button(title_bar).pack(side="right")

        def reopen_after_undo():
            # Undo or redo made new database objects: open this family again (by name), in place, built hidden
            # and swapped in for this one (no flash).
            names = [family.name for family in self.catalog.families]
            if fam.name in names:
                self._open_family_window(names.index(fam.name), replacing=form)
            else:
                form.destroy()
            return False

        self.add_undo_controls(form, title_bar, refresh=reopen_after_undo).pack(side="right", padx=(0, 8))

        row = self.families_df.iloc[row_index]
        entries = {}
        for col in columns:
            if col in self._shown_only_columns:
                if col == "schedules":
                    shown = "; ".join(schedule.name for schedule in self.catalog.schedules if fam in schedule.fams)
                elif col == "parameters":
                    shown = self._family_params_text(fam)
                else:
                    shown = row.get(col)
                ttk.Label(
                    form,
                    text=f"{self._humanize_column_name(col)}: {shown}",
                    wraplength=920,
                    justify="left",
                ).pack(anchor="w", padx=12, pady=(6, 0))
                continue
            ttk.Label(form, text=self._humanize_column_name(col), style="Section.TLabel").pack(anchor="w", padx=12, pady=(6, 0))
            dropdown_values = self._dropdown_values(col)
            if dropdown_values:
                combo = SearchableCombobox(form, values=dropdown_values, state="readonly", width=90)
                combo.set((fam.linker_role or "auto").title() if col == "linker_role" else str(row.get(col)))
                entries[col] = combo
                combo.pack(fill="x", padx=12, pady=(0, 4))
                if col in CODE_KINDS:
                    combo.bind("<<ComboboxSelected>>", lambda _event, kind=col: choose_code_entry(kind))
                continue
            value = tk.StringVar(value=str(row.get(col)))
            entries[col] = value
            ttk.Entry(form, textvariable=value, width=90).pack(fill="x", padx=12, pady=(0, 4))

        chosen = {kind: str(row.get(kind)) for kind in CODE_KINDS}

        def choose_code_entry(kind):
            """Handle Add New, and show the chosen client's (or country's) code."""
            combo = entries[kind]
            if combo.get() == ADD_NEW:
                name = self._ask_new_code_entry(kind, form)
                combo.configure(values=self._dropdown_values(kind))
                combo.set(name if name is not None else chosen[kind])
            chosen[kind] = combo.get()
            entries[f"{kind}_code"].set(self.catalog.code(kind, combo.get()))

        def save_changes():
            try:
                # Name first, so a rejected name leaves the other fields untouched.
                self._set_family_field(fam, "name", entries["name"].get())
                for col, widget in entries.items():
                    if col == "name":
                        continue
                    kind = col[:-len("_code")] if col.endswith("_code") else None
                    if kind is not None and widget.get() == self.catalog.code(kind, getattr(fam, kind)):
                        continue  # unchanged; don't touch the shared code
                    self._set_family_field(fam, col, widget.get())
            except ValueError as exc:
                messagebox.showerror("Invalid value", str(exc), parent=form)
                return
            self.validate_all()
            form.destroy()

        ttk.Button(form, text="Save", command=save_changes, style="Action.TButton").pack(pady=(8, 4))

        values_box = ttk.LabelFrame(form, text="Family Default Values (double-click a value to edit it)", padding=8)
        values_box.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        rows_builder = lambda: self._family_window_rows(fam)  # noqa: E731 - rebuilt after each edit
        table = self._build_override_table(
            values_box,
            [param.name for param in fam.custom_params],
            rows_builder(),
            show_header=False,
            on_cell_double_click=lambda row_index, column_index: self._edit_table_cell(
                table, rows_builder, None, row_index, column_index
            ),
        )
        if replacing is not None:
            self._swap_in(form, replacing)
        return form

    # --- files ------------------------------------------------------------------

    def save_checkpoint(self):
        return self._save_to(self.checkpoint_path)

    def save_checkpoint_as(self):
        checkpoint_path = filedialog.asksaveasfilename(
            title="Save DDM Database As",
            initialdir=str(DEFAULT_CHECKPOINT_PATH.parent),
            initialfile=DEFAULT_CHECKPOINT_PATH.name,
            defaultextension=".ddm.json",
            filetypes=[
                ("DDM databases", "*.ddm.json"),
                ("CSV databases", "*.ddm.csv"),
                ("All files", "*.*"),
            ],
        )
        if not checkpoint_path:
            return False
        return self._save_to(checkpoint_path)

    def _save_to(self, database_path) -> bool:
        """Save the catalog as JSON, plus a readable CSV and the Revit exports alongside.
        Returns ``False`` if the database couldn't be written."""
        output_paths = get_database_output_paths(database_path)
        self.checkpoint_path = output_paths["checkpoint"]
        try:
            self._write_checkpoint(output_paths["checkpoint"])
            write_database_csv(self.catalog, output_paths["csv"])
        except OSError as exc:
            messagebox.showerror("Save failed", str(exc), parent=getattr(self, "root", None))
            return False
        self._mark_saved()
        self._append_message(f"Saved readable database CSV to {output_paths['csv']}")
        self._generate_rfps_file()
        self._generate_shared_parameter_file()
        self._generate_schedule_data_file()
        # Last: the macro module's build is the slow part (in the background with a window).
        self._generate_revit_schedule_macro_file()
        return True

    # --- undo and redo (user, 2026-12-11) ------------------------------------------

    def _record_history(self):
        """After a change: the database as it is now becomes the newest undo step."""
        history = getattr(self, "history", None)  # tests may build the app without its __init__
        if history is not None and not getattr(self, "_restoring_history", False):
            history.record(self._catalog_state())

    def _reset_history(self):
        """A database was loaded or imported: nothing to undo yet."""
        if getattr(self, "history", None) is not None:
            self.history.reset(self._catalog_state())

    def undo(self, _event=None):
        """Put the database back one step, in every window."""
        return self._step_history(self.history.undo, "Undo")

    def redo(self, _event=None):
        return self._step_history(self.history.redo, "Redo")

    def _step_history(self, step, label):
        state = step()
        root = getattr(self, "root", None)
        if state is None:
            if root is not None:
                root.bell()
            return "break"
        self._restoring_history = True
        try:
            self.catalog = Catalog.from_dict(json.loads(state))
            session = self._builder_session()
            if session is not None:
                # The Builder's schedule, in the restored database (found by GUID: undo can rename it).
                old = session["schedule"]
                session["schedule"] = next(
                    (schedule for schedule in self.catalog.schedules if schedule.guid == old.guid), old)
            self.validate_all()
        finally:
            self._restoring_history = False
        self._refresh_undo_windows()
        self._append_message(f"{label}: the database is back as it was {'one step earlier' if label == 'Undo' else 'before the undo'}.")
        return "break"

    def add_undo_controls(self, window, bar, refresh=None, local=None):
        """Undo and Redo buttons in ``bar`` (packed by the caller) and Ctrl+Z / Ctrl+Shift+Z in ``window``.

        After an undo or redo the database objects are new, so a window that shows them is redrawn:
        ``refresh()`` redraws (or reopens) it; ``None`` leaves it as it is (the main window redraws
        itself). ``local`` is a window's own draft history (``undo()``, ``redo()``, ``can_undo()``,
        ``can_redo()``), used first while it has steps. Typing in a text box keeps its own keys.
        """
        if getattr(self, "history", None) is None:  # tests may build the app without its __init__
            self.history, self._undo_windows = History(), []
        frame = ttk.Frame(bar)
        undo_button = ttk.Button(frame, text="\u21b6 Undo", width=8)
        redo_button = ttk.Button(frame, text="Redo \u21b7", width=8)
        undo_button.pack(side="left")
        redo_button.pack(side="left", padx=(4, 0))

        def do(which):
            if local is not None and getattr(local, f"can_{which}")():
                getattr(local, which)()
                update()
                return "break"
            return getattr(self, which)()

        def on_key(which, event):
            if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox, tk.Spinbox)):
                return None  # typing: the text box keeps the keys
            return do(which)

        def update():
            if not frame.winfo_exists():
                self.history.forget(update)
                return
            can_undo = self.history.can_undo() or (local is not None and local.can_undo())
            can_redo = self.history.can_redo() or (local is not None and local.can_redo())
            undo_button.state(["!disabled"] if can_undo else ["disabled"])
            redo_button.state(["!disabled"] if can_redo else ["disabled"])

        undo_button.configure(command=lambda: do("undo"))
        redo_button.configure(command=lambda: do("redo"))
        window.bind("<Control-z>", lambda event: on_key("undo", event), add="+")
        # Ctrl+Shift+Z: with Shift held, the key is "Z".
        window.bind("<Control-Z>", lambda event: on_key("redo", event), add="+")
        self.history.listen(update)
        frame.bind("<Destroy>", lambda event: event.widget is frame and self.history.forget(update), add="+")
        if refresh is not None:
            self._undo_windows.append((window, refresh))
        update()
        frame.update_buttons = update
        frame.undo, frame.redo, frame.on_key = (lambda: do("undo")), (lambda: do("redo")), on_key
        return frame

    def _refresh_undo_windows(self):
        """After an undo or redo: redraw (or reopen, or close) each open window that shows the database."""
        windows, self._undo_windows = self._undo_windows, []
        for window, refresh in windows:
            try:
                alive = bool(window.winfo_exists())
            except tk.TclError:
                alive = False
            if not alive:
                continue
            kept = refresh()
            # A window redrawn in place stays registered; one reopened registered itself again.
            if kept:
                self._undo_windows.append((window, refresh))

    def _close_on_undo(self, window, name):
        """For a tool window that works on what it read when it opened: close it after an undo."""
        def refresh():
            window.destroy()
            self._append_message(f"{name} closed: undo or redo changed the database it was showing. Open it again.")
            return False
        return refresh

    # --- unsaved changes ----------------------------------------------------------

    def _catalog_state(self) -> str:
        return json.dumps(self.catalog.to_dict(), sort_keys=True, default=str)

    def _mark_saved(self):
        """Remember the database as saved (or as loaded): later edits are unsaved changes."""
        self._saved_state = self._catalog_state()
        self._show_database_location()
        if hasattr(self, "_update_sync_button"):
            self._update_sync_button()

    def _show_database_location(self):
        """The bottom bar's "Database: <file>", so users can see which database Save writes to."""
        label = getattr(self, "database_label", None)
        if label is not None:
            label.configure(text=f"Database: {self.checkpoint_path}")

    def choose_database_location(self, folder=None):
        """Database Location...: pick the folder holding the database (e.g. the team's synced OneDrive
        folder). Opens the database there, or saves the open one there if it has none, and remembers it:
        later launches open it, and the Revit add-in uses its schedules file. Returns whether it changed."""
        root = getattr(self, "root", None)
        if folder is None:
            folder = filedialog.askdirectory(
                title="Database Location: Pick the Folder With the Database",
                initialdir=str(Path(self.checkpoint_path).parent), parent=root,
            )
        if not folder:
            return False
        if not self._confirm_unsaved_changes("switching databases"):
            return False
        folder = Path(folder).resolve()
        database = folder / DEFAULT_CHECKPOINT_PATH.name
        if database.exists():
            self.load_checkpoint(str(database))
            if Path(self.checkpoint_path).resolve() != database:
                return False  # it couldn't be loaded; the message said why
        else:
            if not messagebox.askyesno(
                "Database Location",
                f"There's no database ({database.name}) in {folder} yet.\n\n"
                "Save the open database there and use it from now on?",
                parent=root,
            ):
                return False
            if not self._save_to(database):
                return False
        self._record_for_revit_addin(
            database_folder=str(folder),
            schedule_data_path=str(get_database_output_paths(database)["schedule_data"]),
            revit_sync_path=str(get_revit_sync_path(database)),
        )
        self._append_message(
            f"Database location: {folder}. The app opens this database from now on, and the Revit add-in uses it."
        )
        return True

    def has_unsaved_changes(self) -> bool:
        saved = getattr(self, "_saved_state", None)
        return saved is not None and saved != self._catalog_state()

    def _confirm_unsaved_changes(self, action: str) -> bool:
        """Before ``action`` ("closing", ...), offer to save unsaved changes.

        Returns ``True`` to go ahead (saved, discarded or nothing to save), ``False`` to stop.
        """
        if not self.has_unsaved_changes():
            return True
        choice = self._ask_save_discard_cancel(action)
        if choice == "save":
            return self.save_checkpoint()
        return choice == "discard"

    def _ask_save_discard_cancel(self, action: str):
        """The Unsaved Changes window: ``"save"``, ``"discard"`` or ``None`` (cancel)."""
        root = self.root
        dialog = tk.Toplevel(root)
        dialog.title("Unsaved Changes")
        owned(dialog, root, fixed_size=True)
        ttk.Label(dialog, text="Unsaved Changes", style="Section.TLabel").pack(anchor="w", padx=14, pady=(12, 4))
        ttk.Label(
            dialog,
            text=f"The database has changes that aren't saved to {Path(self.checkpoint_path).name}. "
                 f"Save them before {action}?",
            wraplength=380, justify="left",
        ).pack(anchor="w", padx=14)
        result = {"choice": None}

        def choose(choice):
            result["choice"] = choice
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=14, pady=12)
        cancel = ttk.Button(buttons, text="Cancel", command=lambda: choose(None))
        cancel.pack(side="right")
        ttk.Button(buttons, text="Discard", command=lambda: choose("discard")).pack(side="right", padx=(0, 6))
        save = ttk.Button(buttons, text="Save", command=lambda: choose("save"), style="Action.TButton")
        save.pack(side="right", padx=(0, 6))
        dialog.bind("<Escape>", lambda _event: choose(None))
        dialog.protocol("WM_DELETE_WINDOW", lambda: choose(None))
        save.focus_set()
        grab(dialog)
        dialog.wait_window()
        return result["choice"]

    def open_database(self):
        """The Load button: ask about unsaved changes, then pick a database to open."""
        if self._confirm_unsaved_changes("opening another database"):
            self.load_checkpoint()

    def import_excel_from_button(self):
        """The Import Excel... button: ask about unsaved changes, then import."""
        if self._confirm_unsaved_changes("importing"):
            self.import_excel_workbook(confirm=False)

    def close(self):
        """Closing the window: ask about unsaved changes, and let a running macro build finish."""
        if not self._confirm_unsaved_changes("closing"):
            return
        if getattr(self, "_macro_build_thread", None) is not None:
            # Quitting now would stop the build part-way.
            self._close_when_built = True
            self._append_message("Closing once the schedule macro has finished building...")
            return
        self.root.destroy()

    def _write_checkpoint(self, checkpoint_path):
        self.catalog.save(str(checkpoint_path))
        self._show_messages([f"Saved database to {checkpoint_path}"])

    def load_checkpoint(self, checkpoint_path=None):
        if checkpoint_path is None:
            checkpoint_path = filedialog.askopenfilename(
                title="Load DDM Database",
                initialdir=str(DEFAULT_CHECKPOINT_PATH.parent),
                filetypes=[
                    ("DDM databases", "*.ddm.json"),
                    ("CSV databases", "*.ddm.csv"),
                    ("Older pickle databases", "*.ddm.pkl"),
                    ("All files", "*.*"),
                ],
            )
        if not checkpoint_path:
            return

        if not os.path.exists(checkpoint_path):
            messagebox.showwarning("Database missing", f"No database found at {checkpoint_path}")
            return

        try:
            catalog, issues = self._read_database(checkpoint_path)
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError,
                pd.errors.ParserError, pickle.UnpicklingError, EOFError) as exc:
            messagebox.showerror("Load error", str(exc), parent=getattr(self, "root", None))
            return

        self.catalog = catalog
        self.load_issues = issues
        self.checkpoint_path = Path(checkpoint_path)
        self.validate_all()
        self._mark_saved()
        self._reset_history()
        lines = [f"Loaded database from {checkpoint_path}"]
        if issues:
            lines.append(f"{len(issues)} problem(s) in the file were fixed or skipped while loading:")
            lines.extend(f"  {issue}" for issue in issues)
        if self.warning_text is not None:
            self.warning_text.insert("1.0", "\n".join(lines) + "\n\n")

    def import_excel_workbook(self, workbook_path=None, confirm=True):
        """Replace the open database with the Excel master workbook's contents.

        Nothing is saved: the import is open like a loaded database, and Save keeps it.
        """
        root = getattr(self, "root", None)
        if workbook_path is None:
            workbook_path = filedialog.askopenfilename(
                title="Import Excel Master Workbook",
                filetypes=[("Excel workbooks", "*.xlsm *.xlsx"), ("All files", "*.*")],
            )
        if not workbook_path:
            return
        if confirm and not messagebox.askyesno(
            "Replace the Open Database?",
            "Importing replaces the open database with the workbook's parameters, families and "
            "schedules. Nothing is saved until you click Save.\n\nImport the Workbook?",
            parent=root,
        ):
            return

        if root is not None:
            root.configure(cursor="watch")
            root.update_idletasks()
        try:
            result = import_workbook(workbook_path)
        except ImportError:
            messagebox.showerror(
                "Import Failed", "Reading Excel workbooks needs the openpyxl package.", parent=root,
            )
            return
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Import Failed", f"The workbook couldn't be imported:\n{exc}", parent=root)
            return
        finally:
            if root is not None:
                root.configure(cursor="")

        self.catalog = result.catalog
        self.load_issues = result.issues
        self.validate_all()
        self._reset_history()
        lines = list(result.summary)
        lines.extend(f"  {correction}" for correction in result.corrections)
        if result.issues:
            lines.append(f"{len(result.issues)} thing(s) in the workbook were fixed or skipped:")
            lines.extend(f"  {issue}" for issue in result.issues)
        lines.append("Click Save to keep the imported database.")
        if self.warning_text is not None:
            self.warning_text.insert("1.0", "\n".join(lines) + "\n\n")
        return result

    @staticmethod
    def _read_database(path):
        """Read a JSON, CSV or older pickle database. Returns ``(catalog, issues)``."""
        suffix = str(path).lower()
        if suffix.endswith(".json"):
            catalog, _extra = Catalog.load(path)
            return catalog, []
        if suffix.endswith(".csv"):
            tables, header_groups = read_database_csv(path)
        else:
            with open(path, "rb") as handle:
                payload = pickle.load(handle)
            tables, header_groups = tables_from_legacy_pickle(payload)
        return catalog_from_tables(header_groups=header_groups, **tables)


def main():
    root = tk.Tk()
    app = DDMGUI(root)
    # So the Revit add-in's Design Data Manager button can open the app, or see it's already open.
    app._record_for_revit_addin(app_command=DDMGUI._app_command(), app_pid=os.getpid())
    # Opened from Revit (or Revit asked while it was open): review the changes made there.
    app.start_revit_review_watch()
    if FROZEN:
        # The packaged .exe: tidy up after an update, bring the Revit add-in up to this version, and
        # quietly check for a newer one.
        remove_old_version(sys.executable)
        root.after(500, app.refresh_revit_addin)
        root.after(1500, lambda: app.check_for_updates(quiet=True))
    root.mainloop()


if __name__ == "__main__":
    main()
