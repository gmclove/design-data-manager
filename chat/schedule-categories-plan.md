# Plan: schedule categories and working sheets

## Context
George wants DDM's ~90 schedules grouped into categories (Airside Centralized, Airside Terminal, Waterside
Generation, Waterside Distribution, ...). He also wants DDM to make **working sheets**: one Revit sheet per database
schedule, with its three Revit schedules (`3D - name`, `name - Working`, `name`) side by side, so they can be
checked together.

Today schedules have no category (`Schedule` in `revit_parameter_manager.py`), and the add-in never makes sheets.

George's decisions (2026-12-08):
- **Categories:** an editable list managed in DDM (add, rename, reorder, each with a short code), starting with the
  four above. Each schedule picks one.
- **Sheets:** one working sheet per schedule.
- **Numbering:** `W-<code>-001`, e.g. `W-AC-001`, numbered in the category's schedule order. Sheet name
  `Working - <schedule name>`.
- **Build Schedules:** can pick a whole category at once.
- **Project Browser:** working sheets go into a Revit 2025 **Sheet Collection** named after their category. No
  project parameter on schedules, so schedules stay in Revit's flat list.
- **Title block:** none for now. Picking a title block per project is noted as possible future development.

## Approach (three steps, each tested before the next)
Branches (user, 2026-12-08): steps 1 and 2 on `schedule-categories`; step 3 on its own `working-sheets` branch, started
from `schedule-categories` because sheet numbers use category codes. The spec's `working_sheet` fields move to step 3.

### Step 1: categories in the database (Python, fully testable here)
- **`revit_parameter_manager.py`:**
  - `Catalog.schedule_categories`: an ordered list of `{"name", "code"}`, defaulting to
    `Airside Centralized/AC`, `Airside Terminal/AT`, `Waterside Generation/WG`, `Waterside Distribution/WD`.
  - Category methods: add, rename, set code, move and remove. A rename updates every schedule that uses the
    category; removing a category leaves its schedules uncategorized. Names and codes must be unique, and codes
    must be valid in a Revit sheet number (letters and digits).
  - `Schedule.category`: a category name, or `None`.
  - Saved in `to_dict`/`from_dict` with the existing optional-key pattern, as `sheet_parts` was. Follow the file's
    rule on bumping `CATALOG_FORMAT_VERSION` (currently 6).
  - `duplicate_schedule` keeps the category.
- **`ddm_tables.py`:** a `schedule_category` column in the readable CSV, so the CSV doesn't drift further
  (consolidation item 5). Category codes aren't in the CSV; loading a CSV rebuilds the list from the names it finds.
- **Schedules tab (`ddm_gui.py`):**
  - Add `category` to `_schedule_summary_columns`, edited with a drop-down. Reuse the client/country drop-down
    pattern (`_dropdown_values`, `ADD_NEW`) so "Add New..." creates a category.
  - New **Schedule Categories...** button: a small window with a `CheckTable`-style table (Name, Code), using
    `table_view` helpers, with Add, Rename, Move Up/Down and Remove.
- **Schedule Builder:** a Category drop-down in Schedule Settings (`_build_schedule_settings` in
  `ddm_schedule_builder.py`), beside Sheet Parts.
- **Tests:**
  - model: rename and remove follow through to schedules, uniqueness, round trip, duplicate keeps it, old files
    load with no category
  - CSV round trip
  - GUI: drop-down edit and the categories window

### Step 2: categories reach Revit (Python spec, plus add-in Build Schedules)
- **`schedule_specs` (`revit_schedule_macro_generator.py`):** each spec gets `"category": {"name", "code"}` (or
  none) and `"working_sheet": {"number", "name", "collection"}`.
  - Number and name are computed in Python: `W-<code>-NNN` by schedule order within its category, and
    `Working - <name>`.
  - Uncategorized schedules get `W-UC-NNN` in the collection "Uncategorized".
  - Clash checks also cover sheet numbers.
  - This keeps the numbering logic testable here. The macro gets it automatically through the embedded JSON
    (`embedded_schedule_data`).
- **Add-in `ScheduleData.cs`:** parse `category` and `working_sheet` into `DdmSchedule`, as optional properties
  like `SheetParts`. **Leave them out of `SpecJson`:** a category change mustn't make every schedule look changed
  since the last sync.
- **Add-in Build Schedules dialog (`DdmAskWhatToBuild` in `ScheduleRoutine.cs`):** a "Category:" drop-down with
  All and each category, plus a **Select Category** button that ticks that category's schedules in the existing
  checked list.

### Step 3: Build Working Sheets (add-in)
- **New command `BuildWorkingSheetsCommand`:** a **Working Sheets** button on the Design Data panel (`App.cs`). It
  opens the same chooser as Build Schedules (all, a category, or picked schedules).
- **For each chosen spec** (new routine methods in `ScheduleRoutine.cs`, reusing `DdmRoles`, `DdmFindSchedule`,
  `DdmTracker`):
  - **Find the sheet:** use the one recorded for this schedule (new tracker role `Sheet`), or one with its number.
    Otherwise create it with `ViewSheet.Create(doc, ElementId.InvalidElementId)` (no title block).
  - **Number and name:** set them from `working_sheet`. When the order of schedules changes, numbers move up or
    down. To avoid number clashes along the way, first give every changed sheet a temporary number, then its
    final one.
  - **Place the schedules:** remove this schedule's old `ScheduleSheetInstance`s from the sheet, then place the
    model, working and finished schedules left to right with `ScheduleSheetInstance.Create`. Each one's left
    edge is the previous one's right edge plus a 1/2" gap, measured with `get_BoundingBox(sheet)` after it's
    placed. Rows start at the sheet's top left. A schedule can be on several sheets, so working sheets don't
    stop it going on real drawing sheets later.
  - **Collection:** put the sheet in the category's Sheet Collection, creating it if it doesn't exist. **Check
    the Revit 2025 API on Windows first** (`SheetCollection.Create`, `ViewSheet.SheetCollectionId`). If they
    aren't there or can't be set, skip collections with a note.
  - **Missing schedules:** a schedule whose Revit schedules aren't built yet is skipped and listed ("Build
    Schedules first").
  - The whole run is one transaction and ends with a summary.
- **Records:** the tracker records each sheet, so renaming a schedule updates its sheet rather than making a new
  one. Leave the sheets out of Review Revit Changes and `SendSchedules`.

## Not in scope (noted in `chat/plan.md` as possible future development)
- picking a title block per project
- grouping schedules in the Project Browser with a project parameter
- laying out final schedules on real drawing sheets
- sheet parts on working sheets

## Critical files
- `revit_parameter_manager.py`: `Catalog`, `Schedule` (categories, saving)
- `ddm_tables.py`: CSV column
- `ddm_gui.py`: Schedules tab column, drop-down, Schedule Categories... window (or a new `ddm_categories.py` mixin,
  following the other `ddm_*` window modules)
- `ddm_schedule_builder.py`: Category in Schedule Settings
- `revit_schedule_macro_generator.py`: `schedule_specs` category and working sheet fields, sheet-number helpers
- `revit-addin/Shared/ScheduleData.cs`, `revit-addin/Shared/ScheduleRoutine.cs`: parse, chooser, working sheets
- `revit-addin/src/App.cs`, `revit-addin/src/Commands.cs`: Working Sheets button and command
- `USER_GUIDE.md`, `chat/changelog.md`, `chat/plan.md`, `chat/decisions.md`

## Verification
- **Linux:** `./.conda/bin/python -m pytest -q -p no:cacheprovider` after each step.
  - New tests cover categories (model, CSV, GUI) and spec numbering: order within a category, uncategorized
    sheets, renumbering after a reorder, and sheet-number clashes.
  - The open-string check on the generated macro (`test_no_string_in_the_generated_macro_runs_onto_the_next_line`)
    keeps covering the template.
- **Windows (George):**
  1. Pull `dev`, run `build_addin.py`, install the add-in, Save in DDM, rebuild GLoveMacros.
  2. Run the macro compile test (`pytest tests/test_revit_schedule_macro_generator.py`; it runs there).
  3. In a copy of a project:
     - Build Schedules for one category.
     - Run Working Sheets and check numbers, names, the side-by-side layout and Sheet Collections.
     - Reorder schedules in DDM, Save, run Working Sheets again, and check the renumbering and that nothing is
       duplicated.
