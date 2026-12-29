# Handoff

Current state of the project for the next AI session. See [README.md](README.md) for how this
folder works.

## Workflow
- `dev` is the integration branch. Branch features off `dev`, merge finished work back into `dev`,
  then merge `dev` into `main`.
- Commit/push only when the user asks.
- Build the `.exe` (`build_exe.py`, see the README) only when merging `dev` into `main`, never for
  a `dev` push; then check it starts (with `$env:APPDATA` set to a scratch folder, so it doesn't
  touch the user's settings or installed add-in). Release `.exe`s go on the public GitHub releases
  page, so build them with the **demo** database as master (convert `data/test_data/demo_data.ddm.csv`
  to JSON first), never the live one. Releases: README "Releasing an update"; main carries
  unreleased features switched off (`FEATURES`, `App.LinkerEnabled`).
- Always `git fetch` first: work happens on two machines.
- Run tests with `pytest`. All tests live in `tests/`; config is `[tool.pytest.ini_options]` in
  `pyproject.toml`. On the second machine use the project env: `./.conda/python.exe -m pytest`.
- The repo lives off OneDrive (this machine: `C:\Users\glove\gits\design-data-manager`); OneDrive
  syncing `.conda` broke Tk. The working database is untracked and stays on OneDrive:
  `%APPDATA%\DesignDataManager\settings.json` has `database_folder` =
  `...\OneDrive - IPS\Documents\_BIM\_PARAMETERS\ddm-data`. `data/test_data/` is fixtures only.
- The old OneDrive repo folder was deleted on 2026-11-05. The `.exe` build venv
  (`%LOCALAPPDATA%\ddm-build\venv`) was recreated from this repo's `.conda\python.exe` the same day
  (pandas 3.0.6, numpy 2.5.3, PyInstaller 6.22.3). The latest demo-data build is in the ignored
  `dist/`; it has not been published as a GitHub release.

## Design criteria
Read "Design criteria" at the top of [decisions.md](decisions.md) before designing anything. The main
one: stay away from project parameters, and add parameters to families instead.

## Machines
- **First machine:** pushes over SSH; commits authored as George.
- **Second machine** (Windows, OneDrive path, HTTPS remote): commits before 2026-11-01's
  housekeeping are authored as "GitHub Copilot" (its old git identity), not a separate person.
  Its repo-local git identity is now gmclove <george.love077@gmail.com>. The Artifact tool cannot
  reach claude.ai artifacts from it (corporate TLS inspection: `UNABLE_TO_VERIFY_LEAF_SIGNATURE`),
  which is why the plan moved into this folder; the Claude Docs connector does work. Fix would be
  `NODE_EXTRA_CA_CERTS` pointing at the IPS root certificate.
- A new machine needs its own SSH key added at https://github.com/settings/keys.

## Latest state (2026-12-28)
- **Released 0.5.0 Beta (2026-12-29):** the .exe (36 MB, demo database) is attached and v0.5.0 is the latest release. History: `dev` was merged into `main`
  again (0cff5a7, with the Windows heading fix, no-flash reopens and no after-save question in Revit); Linker stays
  off on `main`. Full suite on merged `main` (Linux): 666 passed, 3 skipped. The v0.5.0 release on GitHub is
  published with its title and notes, and its tag was moved to 0cff5a7; it has no .exe yet, so the app's update
  check doesn't offer it. On the Windows PC:
  1. `git fetch`, `git checkout main`, `git pull`; rerun `.conda\python.exe -m pytest -q`.
  2. Build with the demo database (DEVELOPMENT.md): `& $env:LOCALAPPDATA\ddm-build\venv\Scripts\python build_exe.py`,
     then smoke-test `dist\DesignDataManager.exe` with `$env:APPDATA` set to a scratch folder.
  3. GitHub > Releases > v0.5.0 > Edit: attach `dist\DesignDataManager.exe` (exact name) and Update release. Suggested notes: "Sync
     with Revit: one window with Schedules and Families tabs, two-way choices, and a check that Revit's update went
     through. Schedule Builder: sections shown and moved as one, nested section rows, complete sections, Remove /
     Edit Parameters for families, Create New and Duplicate buttons. Type values reach the RF Tools export. Sheet
     parts keep sections whole."
  4. Then update this handoff and changelog.md to say 0.5.0 was released.

## Latest state (2026-12-04)
- **Release 0.3.0 Beta: build and publish on Windows (user, 2026-12-04).** `dev` was merged into
  `main` on the Linux machine and `APP_VERSION` raised to `"0.3.0 Beta"`; Linker stays off on `main`.
  Full suite on merged `main` (Linux): 505 passed, 3 skipped. The `.exe` and add-in can't be built
  on Linux, so on the Windows PC:
  1. `git fetch`, `git checkout main`, `git pull`. Rerun `.conda\python.exe -m pytest -q` (the last
     Windows full run stopped at ~85%).
  2. Recommended first: a quick Revit check of unit formatting (see [plan.md](plan.md)), since this
     release ships it to coworkers untested in Revit.
  3. Build with the demo database (DEVELOPMENT.md): `& $env:LOCALAPPDATA\ddm-build\venv\Scripts\python build_exe.py`,
     then smoke-test `dist\DesignDataManager.exe` with `$env:APPDATA` set to a scratch folder.
  4. GitHub > Releases > Draft a new release: tag `v0.3.0` on `main`, title `Design Data Manager 0.3.0`,
     attach `dist\DesignDataManager.exe` (exact name), keep "Set as the latest release", publish.
     Suggested notes: "Schedule columns can now set Revit unit formatting (units, symbol, precision,
     zero suppression, digit grouping) per parameter or per schedule column, and sync it with Revit.
     Larger tab labels; tables stretch their last column to fill the window."
  5. Then update this handoff and [changelog.md](changelog.md) to say 0.3.0 was released.
- **Third machine (Linux, Claude Code):** repo at `~/code/design-data-manager`, SSH remote as gmclove,
  conda-forge env in `.conda` (`./.conda/bin/python -m pytest -q`). No Revit or Windows builds here:
  use it for Python/GUI work, tests and review; Revit checks and releases stay on Windows.
- The unit-formatting work was committed and pushed to `dev` as `2978e74` (empty message), including the
  crash dump `.0001.dmp`. The dump is now untracked and `*.dmp` ignored. The outdated
  schedule-popup width test now checks the set width, since the last column stretches on screen.
- **Schedule unit formatting (paused at user request; uncommitted on `dev`):** implementation is
  present across `revit_parameter_manager.py`, `ddm_tables.py`,
  `config/revit_unit_format_definitions.py`, `ddm_gui.py`,
  `revit_schedule_macro_generator.py`, `revit-addin/Shared/ScheduleData.cs`,
  `revit-addin/Shared/ScheduleRoutine.cs`, `revit_sync.py`, and their focused tests. The
  user-facing guide and this chat folder were updated. Do not continue implementation unless asked.
  No commit was made.
  - Format fields: `unit_type_id`, `symbol_type_id`, `accuracy`, `suppress_leading_zeros`,
    `suppress_trailing_zeros`, `use_digit_grouping`; schedule override `use_default: true`
    explicitly returns a column to Revit project defaults. No schedule override inherits the
    parameter default; no parameter setting leaves Revit unchanged. Combined columns cannot have
    format overrides.
  - API findings: Revit 2025 probe produced 127 unit choices for 22 measurable DDM data types.
    `FormatOptions.Accuracy` is precision; schedule fields use Revit's default rounding method.
    An empty symbol ID means no symbol; a new `FormatOptions()` uses project defaults. The
    temporary probe files were removed after verification.
  - Verification: focused Python tests passed (291); `build_addin.py 2025` succeeded. The attempted
    full Python suite did **not** finish successfully: it stopped around 85% with Windows exit code
    `1073807364`; treat the full-suite result as unknown, not passing. Live Revit application,
    snapshot and review-sync checks remain undone; use the add-in, not MCP.
  - Resume by first reviewing the current diff and rerunning the full suite with
    `.conda\python.exe -m pytest -q`; then, if it passes, validate format apply/project defaults/
    snapshot export/accepted Revit edits in Revit. Update the status here and in [plan.md](plan.md).
- The worktree also contains other uncommitted changes from earlier tasks and an untracked `.0001.dmp`;
  preserve all of them. Do not clean/reset or commit as part of this handoff. Current branch: `dev`.
- **2026-12-04 main tabs:** the five main notebook tabs use a dedicated larger bold font for prominence.
- **2026-12-04 table layout:** all shared detail grids and main tab tables now extend their final column to the
  available window edge and track resizing. When content exceeds a narrow viewport, horizontal scrolling remains.
- **2026-12-04 Section Builder follow-up:** the user wants to consider making parameter properties editable in the
  Section Builder. This is only a future possibility, not a decision or implementation; the settings affect
  parameters globally across schedules and families. Define scope and communicate that effect before building it;
  see [plan.md](plan.md).
- The Schedule Notes and launch improvements were committed as `32e716a`, merged into `dev`, then merged
  into `main` as `3244836`; both branches are pushed. `main` retains `APP_VERSION = "0.2.0 Beta"` and
  Linker off; `dev` retains its development version and Linker on.
- The full Python suite passes on both `dev` and merged `main` (499 tests). `build_addin.py 2025` succeeds.
  `dist/DesignDataManager.exe` was rebuilt with the default demo CSV (37 MB) and smoke-tested with isolated
  `APPDATA`; it opened successfully. No GitHub release was published.
- The user confirmed popup windows now open from Revit after the transient-owner/z-order fix. Still pending
  before distribution: measure launch time and Revit stability, verify schedule/section behavior in Revit,
  and complete schedule-width/header and Schedule Notes round-trip checks. See [plan.md](plan.md).

## State (2026-11-05)
- **Current session, branch `schedule-notes`:** implemented Schedule Notes in the model, Schedule
  Builder and Revit sync. Notes have stable IDs, explicit 1-based positions, author/time history,
  move/edit/delete events and soft deletion. The Revit add-in writes numbered, compact Header rows
  to all three schedule variants and sends their ordered text back for review. Divergent variants
  are exclusive choices; accepting a Revit list records the Windows user and sync timestamp.
  Validation: full suite passed (496 tests), including the latest add-in build/schedule-data
  round-trip and generated macro build. Rebuilt and installed the Revit 2025 add-in; the user
  manually resolved the unsigned-add-in warning and reopened the scratch project. Live note
  rendering/sync was not completed. The temporary schedules-file setting was restored, and no
  test schedule was built. The Design Data Manager command later failed because Revit requires a
  modifiable transaction for schedule table reads; `OpenAppCommand` now reads within a manual
  transaction and rolls it back. The targeted add-in build/round-trip check passed, and the updated
  Revit 2025 payload was installed on 2026-12-01 with all five files verified against the build.
  The user confirmed the installed command opens the Python GUI; launch was slow. Current uninstalled
  changes start the GUI before sending the Revit snapshot and reuse one schedule collection. The
  targeted packaging/add-in tests pass (10); rebuild, reinstall, measure the launch, and investigate
  the reported crashes in Revit. Live note rendering/sync remains untested. Temporary note-development
  probes were removed from the GLoveMacros source/list and add-in; the cleaned add-in was rebuilt,
  installed and hash-verified. No Revit project elements were changed during cleanup.
  No commit or push was made.
- **2026-12-01 startup follow-up:** `Schedule` now loads its family list in one batch and uses a per-lookup catalog
  column map; `DDMGUI` skips an empty render before it loads the database. Full suite: 498 passed. Measured DDMGUI
  initialization at 2.21s with the configured live catalog (1,241 parameters, 351 families, 113 schedules), and
  `build_addin.py 2025` succeeds. The add-in was installed for Revit 2025 and all five payload files hash-match the
  build. The user will open/close Revit manually; launch time and runtime/crash behavior remain unverified. No
  commit or push was made.
- **2026-12-01 review-window follow-up:** The saved Revit snapshot contains 333 schedules, 5,564 differences
  (4,840 actionable). The old review dialog built thousands of Tk widgets on the UI thread; it now renders one
  Treeview in batches of 200. On the saved snapshot, the window returns in 0.12s and renders 4,844 rows in 1.15s.
  The configured live catalog is 1.60 MB and has zero notes, so author/history tracking is not causing the crash;
  no tracking fields were removed. All 499 Python tests pass. The user confirmed popup windows now open when DDM
  is launched from Revit after removing the temporary root topmost behavior and assigning transient owners to
  auxiliary windows. Broader startup-time, stability and schedule/note round-trip checks remain pending; the user
  handles Revit testing.
- **2026-11-23 handoff update:** uncommitted work adds searchable drop-down lists across the GUI and
  lets a Schedule Builder Name cell swap it for another parameter. The swap keeps column position,
  header group, hidden state, width and sort settings. The search box supports keyboard and click
  selection, strict fixed-choice settlement, and Escape-first behavior. Documentation and tests were
  updated. Validation: targeted dropdown/model/GUI tests pass (228), and the full pytest suite passes
  (486). No commit or push was made.
- Schedule sections and combined parameters are in `main` since 2026-11-09 (`dev` merged into `main`; `.exe` rebuilt with the live database, format 4). The live `database.ddm.json` now has them (user, 2026-11-09): format 4, 31 sections, TAG on 100 schedules, `Exhaust Equip` using `Equipment Tag`. The test copy was merged into it and removed. The `.exe` in `dist/` (built 2026-11-09 from `29c60f0`) opens it; the older beta `.exe` testers have doesn't.
- The user's `reference code/equipment-inventory.zip` was reviewed and then deleted with the user's approval (2026-11-08): ideas taken, no code ported, see [decisions.md](decisions.md) and the roles entry in [plan.md](plan.md).
- Next time the user saves in the GUI, the `.txt`, `.rfps` and `.cs` in `ddm-data` pick up the
  `IPS_SPACE_AirReq_DuctLeak_PRCNT` rename (GUID kept). In Revit it keeps the old name until its
  shared parameter is updated. Fix it in the workbook too; import corrects it either way.
- `main` carries the 0.2.0 release settings; `dev`/`schedule-notes` remain on the development settings.
  Source development uses the configured `database_folder`, which may point to the live catalog.
  `build_exe.py` now defaults to the demo CSV and converts it for packaging; do not redistribute an
  older executable without verifying its bundled master database.
- Latest work (see [changelog.md](changelog.md)): unsaved-changes warning (close / Load / Import);
  Families tab: Category 1/2 + codes, Category Code (2D/3D per Revit category), Family Name Builder
  (one click on a Name; shared `family_name_format`), no family double-click window; schedule
  window edits Parameter properties and shows Default Header; macro asks Rebuild All / Selected and
  Override Existing (Windows Forms, turned on in the module's .csproj); Save builds the macro in
  the background after the other files.
- Open questions for the user: the database's country code is USA but family names use US; the
  family window (family Default Values, a family's parameter list) is now unreachable.
- Imported families have no parameters yet (the workbook doesn't record them).
- Parameter Name Builder added, with the same Use / Prefix / Suffix / Order table as the Family Name
  Builder (uncommitted); every parameter now has recorded name terms. The database file gets the
  new term shape at the next Save; loading upgrades it.
- Revit add-in: planned on its own branch `revit-addin` (user, 2026-11-09), off `dev`; see the plan in [plan.md](plan.md).
- Rename All Families would now only rename 2 families: see Known issues in [plan.md](plan.md).
- 2026-11-09: HUM fixed, Basis Of Design on all 92 schedules, family categories filled (live database; see
  [changelog.md](changelog.md)). Quickbase sync was removed on 2026-12-04 (user).
- 2026-12-04 (dev only): Import Schedules From Revit (Schedules tab) turns hand-made Revit schedules into
  database schedules from the ExportScheduleWidths file, now version 2. Its C# is untested: build the add-in on
  Windows and try it in Revit (plan.md).
- 253 tests; the heading wrap failure is fixed (the test was out of date, not the app). On this
  machine Tk sometimes fails to start in full runs, failing a random window test; rerun it alone.
  Moving off OneDrive didn't cure it (see [plan.md](plan.md)).
- Schedule tracking within a project added (uncommitted): see [changelog.md](changelog.md). The
  rename prompt's four options are my reading of the user's request; confirm them.
- The Schedule Builder lives in `ddm_schedule_builder.py` (a mixin) and its grid in `ddm_override_table.py`
  (2026-12-07); ddm_gui.py holds the main window, tables, files and the shared helpers.
- Tables share `DEFAULT_TABLE_VIEW` in `table_view.py`. Storing a template is possible future work
  (see [plan.md](plan.md)).
- Top priority is still the real Revit run of the schedule macro, which needs the user.
