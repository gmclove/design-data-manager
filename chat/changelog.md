# Changelog

Newest first. One entry per piece of work; link commits where useful.

## 2026-12-29: 0.5.0 Beta release points at the new main
- User: everything to main; get the release out. Merged dev into `main` (0cff5a7; Linker off, 0.5.0 Beta; full
  suite 666 passed, 3 skipped) and moved the published v0.5.0 tag to it (GitHub API, the release kept). Edited the
  release's title ("Design Data Manager 0.5.0") and notes. The user built the .exe on Windows (demo database, 36 MB) and attached it: 0.5.0 is released, and the app's update check offers it.

## 2026-12-29: No flash in three more reopens
- User: check where else the no-flash swap belongs. Three more windows closed and reopened: renaming a schedule in
  the Schedule Builder, Discard Changes in the Builder, and Sync with Revit (after Apply, and when Revit's answer
  arrives). Each now builds the new window hidden and swaps it in (`_swap_in`, with `take_grab=False` for Sync with
  Revit, which isn't modal; `open_sync_from_revit(replacing=)`). The section and combined parameter windows already
  redraw in place on undo.

## 2026-12-29: No question in Revit after a save; Sync with Revit counts what's waiting
- User: move away from the options window Revit shows on every save, towards the sync interface.
- Add-in: `SyncWatcher.CheckAndAsk` returns at once when no Sync request waits and `AddinSettings.AskAfterSave()`
  (`revit_ask_after_save` in settings.json) is off, the default: no schedule check, no question. Requests from Sync
  with Revit (Update, families) work as before.
- DDM: the toolbar's **Sync with Revit (N to Sync)...** (`schedules_to_sync`: schedules with a change either way
  against Revit's latest send; 0.14 s on the live database) updates after Save or load, when the Sync window
  closes, and when Revit sends a new snapshot (`_watch_sync_file`, every 5 s, by file time). **Ask in Revit After
  Each Save** at the top of Sync with Revit brings the old question back.
- The add-in part isn't compiled or run in Revit yet.

## 2026-12-28: Undo no longer flashes the Schedule Builder and Family Details
- User: is it necessary for the window to flash on Undo? Undo makes new database objects, so these two windows
  reopen on them; they closed first and the new one drew in piece by piece. Now the new one is built hidden
  (`view["replacing"]`, `_open_family_window(replacing=)`) and `_swap_in` shows it in the old one's place, scrolled
  back, then closes the old one: one step on screen. The Builder's other reopen (going to or from no columns) does
  the same. Other tool windows still close on undo, as before.

## 2026-12-28: Column headings fit with the sort mark on Windows
- User's Windows test run: `test_every_heading_line_leaves_the_room_tk_needs_to_draw_it` failed, "Country ▲" needing
  74 px where the column left 73. `table_view.fitted_width` added the longest word's width and the mark's; measured
  together on Windows they're a pixel wider, so Tk would draw only the heading's first line. Each word is now
  measured with the wider of the two marks after it, as one piece of text.

## 2026-12-28: Merged dev into main; Release 0.5.0 Beta
- User: merge into main, push and rebuild the .exe; bump to 0.5.0 Beta. `main` f26c177 (merge, Linker still off:
  `FEATURES["linker"]` False, `App.LinkerEnabled` false; database format 6 and schedules file version 1 unchanged,
  so 0.4.0 users can open the database); full suite on merged main: 665 passed, 3 skipped. `APP_VERSION` raised to
  "0.5.0 Beta" on main (8aae5e8) and on dev.
- Not built here: the .exe needs the Windows PC (PyInstaller), with the demo database. New since 0.4.0 that hasn't
  run in Revit: the Families tab, schedule names following renames, Sync's send-back after an update.

## 2026-12-28: Sync with Revit checks that an update went through
- User: after Apply and Update Revit the sync window didn't show the changes; add a check that they were made and
  mark them synced.
- Add-in: after Update (the request) and after Apply (a save), `SyncWatcher.SendBack` sends the database's
  schedules back quietly (`SendSchedules(quiet, no review, no other schedules)`), so DDM's snapshot is current.
- DDM: Apply reopens Sync with Revit on what's left. Sent schedules show "Sent: waiting for Revit" and are locked
  (`awaiting`; also read from a request still waiting, `_waiting_request`). The window checks every two seconds for
  a send newer than the request, then reopens with `checked`: "Synced: Revit updated all N schedule(s)...", or
  which still differ (`sync_status_text`).
- The add-in part isn't compiled or run in Revit yet.

## 2026-12-28: Unit Format rows in Sync with Revit read in words
- User: make the Changes tab's Unit Format rows readable. Both sides showed raw format data; they now read as the
  Schedule Builder shows formats ("Feet, ft, 0.125"; "Project Units, digit grouping"; Project Units for none or
  Revit's "use project settings") (`revit_sync._format_text`, using `describe_unit_format` with the column's data
  type). What Keep Revit's applies is unchanged.

## 2026-12-28: Sheet parts never break up a section; Type/Default Value wording; families first (plan)
- User: sheet parts work well, but the default split should never break up sections.
  `Schedule.auto_sheet_part_breaks` now packs whole units (`column_units`: sections with what's inside them, and
  the schedule's own header groups); one wider than a part breaks at its inner sections' edges, else column by
  column. Breaks set by hand are unchanged. On the 2026-12-28 database (`ddm-data/ddm-data/database.ddm.json`):
  the Enthalpy Energy Recovery AHU's worked-out split had broken section `AHU ER EER (2)`; it now breaks just
  before it, where the user's own first break is. All three split schedules use breaks set by hand, none splitting
  a section, so nothing they build changes.
- Type/Default Value wording also on the Parameters tab column, the Add Parameter field and the Override Rules.
- Plan: families first in the sync process, connected to schedule sync (new parameters must reach families
  before schedules can schedule them).

## 2026-12-28: Family values compare as numbers (1 matches 1.000000)
- User, testing in Revit: DDM's 1 showed as a value difference from Revit's 1.000000 in the Families tab.
- `family_sync.values_match`: text ignoring case, Yes/No as 1/0, numbers by value (a unit on one side only is
  ignored; DDM's number rounded to the decimals Revit shows, so 0.3333 matches 0.333). Keep Revit's stores a bare
  number without trailing zeros (`plain_value`). The add-in's own check before updating a family uses the same rule
  (`FamilySync.SameValue`), so it doesn't reset values that already match.

## 2026-12-28: Schedule names on elements follow renames; primaries only; blanks filled
- User: schedules should show primary elements only, and families should still filter correctly when a schedule
  is renamed; update elements' IPS_GROUP_Schedule_Name whenever the schedule is updated (steps 1, 2 and 3).
- Add-in (`DdmScheduleRoutine.DdmUpdateElementScheduleNames`, run by `DdmBuild` before building, one transaction):
  1. old filter value (last-synced spec) -> new on every element with it; 2. database schedule names cleared on
  linked Detail Items (3D model elements and linked families that are themselves on a schedule keep theirs);
  3. blank names filled for families on exactly one schedule. The routine now takes the Linker data and
  `FamilySchedules` (new optional `family_schedules` in the schedules file, read by `DdmScheduleData`).
- Python: `family_schedule_data` writes `family_schedules`; `linker_tag_parameter_names` never includes the
  schedule name.
- Saved the multi-line `IPS_LINKER_ScheduleFilter` rework as future development in plan.md.
- Not compiled or run in Revit yet.

## 2026-12-28: Type values reach the RF Tools export; Type/Default Value row
- User: type values weren't coming through in the RF Tools export; call the row Type/Default Value and treat it
  as such. Cause: a value set on a schedule's family row was a Schedule Default Value, which the RF Tools export
  (one template per family) never reads; the live database had four on Type parameter `IPS_TAG_EquipID_Abbrev`
  (FUME HOOD SCHEDULE: ARM, BSC, CH, FH), exported as the parameter's `xxx`.
- A Type parameter's value is now the family's: `Catalog.apply_override` sends a schedule-level value on a Type
  parameter (`is_type_value`, the family's own Instance or Type included; not the schedule filter parameter) to
  the family; `Schedule.resolved_family_params` ignores a schedule value on one; loading moves older ones to the
  family (`move_type_values_to_families`, after a JSON or CSV load) unless the family has another value.
- The row label is **Type/Default Value** in the Schedule Builder, family and section tables; the Builder shows
  a Type parameter's value as the family's.

## 2026-12-28: Edit Parameter Instead... opens the Parameter Name Builder
- User: the Rename Parameter Instead button (in the Swap window that clicking a column's Name opens, in the
  Schedule Builder and the section window) should lead to the edit parameter window so the naming scheme is
  followed, and be called Edit Parameter Instead.... It opens `_open_param_name_builder` for that parameter;
  `on_renamed` redraws the table after the rename. Before, it renamed by typing in the cell.
- Fix: a rename from the section window left its unsaved draft with the old name, so saving would have put the
  old name back. The draft now takes the new name, with its hidden state, header and groups (`replace_member`).

## 2026-12-28: Header Group Level rows
- User: the "Group Level N" row labels in the Schedule Builder and section window are now "Header Group Level N",
  next to the "Section Level N" rows.

## 2026-12-28: Remove a parameter from a family in the Schedule Builder
- User: a remove button in the Schedule Builder, not just Add Parameter to Family; option (a), all three:
  - each family's first row is **In This Family**: **Remove** where the family has the column's parameter, the
    Add Parameter to Family button where it doesn't, **Common** for IPS_GROUP_*;
  - right-click a family's cell for Remove (or Add) (`OverrideTable(cell_menu=)`, `_family_cell_menu`);
  - **Edit Parameters...** under the family's name opens the Family Parameters window
    (`family_extra_actions`, `on_family_extra_action`; `_open_family_params_window(on_saved=)`).
- `Catalog.remove_family_param` also clears the family's Schedule Default Values for it on every schedule (they
  were left behind before); the Families tab's remove and Family Parameters window use it.

## 2026-12-28: Duplicate buttons on the Families and Parameters tabs
- User: a duplicate button on the Families and Parameters tabs. **Duplicate Family...** (`ask_duplicate_family`,
  `Catalog.duplicate_family`, `family_copy_name`) copies the selected family right after it, with its overrides,
  and optionally onto its schedules with their Schedule Default Values. On the Parameters tab the existing
  **Copy Parameter...** (the Add Parameter window filled in from the selected one) is renamed **Duplicate
  Parameter...**, matching Duplicate Schedule....
## 2026-12-28: Families tab in Sync with Revit (branch `family-sync-tab`)
- User: tabs for schedules and families; sync a single family at a time. George's choices (as recommended): DDM
  asks Revit for one family and Revit reads it; Revit updates that family in place, keeping instances; Keep
  Revit's writes the family's settings into DDM as the family's own overrides.
- Sync with Revit has **Schedules** (Changes, New Schedules, Column Widths) and **Families** tabs
  (`ddm_sync_window`, `ddm_family_sync.FamilySyncWindows`).
- Python (`family_sync.py`): `family_differences` compares Revit's read family with `family_parameter_data`'s
  entry (by GUID when shared, else name): missing / only in Revit / Instance or Type / Group Under / Formula /
  Value. `take_revit` applies Revit's rows as family overrides (or adds/removes the parameter);
  `update_request` gives the apply request's families with the Revit-only parameters to remove.
  `write_read_request` writes `<database>.family-read.json`; the add-in answers in
  `<database>.revit-families.json`. `sync_choices.write_apply_request` takes `families` and adds to a request
  still waiting for the same project.
- Add-in: `SyncWatcher` watches the read request (`ReadFamilies` → `FamilySync.Read`, merged into the families
  file per project). `AskAboutRequest` also lists the request's families; Update runs `UpdateFamilies` →
  `FamilySync.UpdateInPlace` (EditFamily, `Update` removing only the chosen extras, `LoadFamily` over itself with
  parameter values, record, read again). `AddinSettings.FamilyReadRequestPath` / `RevitFamiliesPath`.
- Not compiled or run in Revit yet.

## 2026-12-28: Add Parameter window scrolls; buttons always in view
- User: the window's fixed size no longer fit its contents. The Add Parameter / Copy Parameter / rename window
  (`_open_param_name_builder`) now keeps its buttons pinned at the bottom and scrolls everything else
  (`_scrolling_body`; the scroll bar shows only when needed). The empty "Long Name Detected" line under "Edit the
  New Name..." no longer leaves a gap: it shows only when the name is too long.

## 2026-12-28: Create New... in the Schedule Builder's Add Parameters
- User: a Create New button in Schedule Builder > Add Parameters that opens the create parameter window. It opens
  the Parameter Name Builder (Add Parameter); the new parameter is added to the schedule after the selected column
  (`_open_param_name_builder(on_added=...)`). Add Families has one too: it opens Add Family, and the new family
  is linked to the schedule (`_open_add_family_window(on_added=...)`).

## 2026-12-28: Nested sections shown like the group levels
- User: a graphic display of nested sections in the Schedule Builder and the section window, similar to the
  group levels. `OverrideTable` draws one Section row per level (`section_bands[*]["level"]`, `section_levels`,
  labelled Section Level N like Group Level N); headers take the innermost section's tint; band names stay in
  view while scrolling (`_place_section_names`). Bands come from `_nested_section_bands` in both windows: in the
  Builder each section a schedule uses with the ones inside it; in the section window the section itself on top.
  Inner bands' menus can't stop or remove the section (the schedule links to the outermost only).
- Merged `complete-sections` into dev and pushed (471c372).

## 2026-12-23: A section comes whole (branch `complete-sections`)
- User: connect sections to schedules as a complete block with all parameters; schedules hide or show them.
- A schedule always has every column of each section it uses (`Schedule._complete_section_block`,
  `_sync_section_uses`, `plan_section` ignores `excluded`). Opening a database brings left-out columns back
  hidden (`Catalog.complete_section_blocks`): in the live database, 429 columns on 118 schedules, and it fixes
  `_Arch - Rooms`'s Revit Admin order. Columns gained from a section a schedule partly has start hidden; the
  section window's checkbox is now **Hide Columns a Schedule Doesn't Have Yet**.
- Schedule Builder: **Remove Parameter** on a section column asks **Hide in This Schedule** or **Remove From
  Section**; the band menu has **Show All Columns Here** / **Hide All Its Columns Here** instead of Columns
  Left Out; the hover says how many are hidden. Sync with Revit: a section column removed in Revit is hidden.

## 2026-12-23: Sections in the Schedule Builder: shown, moved as one, and exchange rules
- User: show which parts of a schedule are sections and move each left and right as one; better data exchange
  rules. Choices taken as recommended: a band row plus tinted headers, jump a whole neighbour per move, Revit's
  order inside a section updates the section, one band per linked section with inner ones on hover.
- **Schedule Builder:** Section row in `OverrideTable` (`section_bands`, `SECTION_COLOURS`); click selects the
  section, right-click menu (Open, Columns Left Out, Stop Using, Remove). Move Left/Right moves whole sections
  (`Schedule.section_blocks`, `column_units`, `move_sections`; `_move_selection`), asking Move Whole Section or
  Move Inside Section when part of one is selected.
- **Sync with Revit:** a section caption Revit changed becomes the schedule's own (was an error); Revit's order
  inside a section updates the section (was an error); a column Revit added inside a section goes after it (was
  an error); rows on a section's columns say which section and what keeping Revit's does.
- **Rules** written in `decisions.md` and the Override Rules window.

## 2026-12-23: Families tab Parameters column and Family Parameters window
- User: "lets add a parameters column as well that leads to a window that allows you to add and delete parameters"
- **Parameters column** (count, then names) after Description; clicking it opens **Family Parameters**
  (`_open_family_params_window`): the family's parameters and the database's others side by side, each searchable,
  with Add / Remove and Save (asks before removing). The **Remove Parameters From Family...** button is now
  **Family Parameters...** and opens the same window.

## 2026-12-23: Add Family button
- User: "can i get an add family button on the DDM GUI?"
- **Families tab, Add Family...** (`_open_add_family_window` in `ddm_gui.py`): Revit Category, Client, Country,
  Category 1 and 2 (with Add New...), Description, and an optional Parameters From family. The Name follows the
  Family Name Builder's format until typed over; a taken name is refused. The new family is selected in the table.

## 2026-12-23: One Sync button and one Sync with Revit window
- User: use "sync" and one window with the choices; no separate send and import buttons or views.
- **Revit:** Send to DDM and Import from DDM are one **Sync with DDM** button (`SyncWithAppCommand`); the
  `review_focus` hint is gone. The Design Data Manager button asks "Sync ... before opening?" (Open without syncing).
  The request question is "Update N schedules from the Design Data Manager?" with **Update**.
- **DDM:** the window and toolbar button are **Sync with Revit**. The table's Use column is **Keep** (Keep Revit's,
  Keep DDM's, Leave), and the button **Apply and Update Revit**. Import and Build keep their names: they make new
  schedules (in DDM and in Revit).

## 2026-12-22: Sync with Revit: one two-way table, and Import from DDM
- User: an Import from DDM button beside Send to DDM, and a better window for accepting changes both ways, like
  the Linker table. Chose one table in DDM over a Revit dialog.
- **`revit_sync`:** changes only the database made are rows of their own (`DATABASE_CHANGED`) instead of one
  information row; `ORIGIN_LABELS`.
- **`sync_choices`:** per row Revit's / DDM's / Leave (`default_choice`: the side that changed it); `sync_plan`
  (a schedule with any DDM's row is sent whole); `take_revit_choices` (a schedule whose Revit change fails isn't
  sent); `write_apply_request` (`<database>.revit-apply.json`).
- **Changes tab (`ddm_revit_sync`):** a tree by schedule with Changed In, DDM Value, Revit Value, Use; Show and
  Search; Use Revit's / DDM's / Leave on the selection, double-click to step; Apply (and Send to Revit: saves and
  writes the request). Opens on To Revit when the snapshot says `review_focus: "to_revit"`.
- **Add-in:** Import from DDM button (`ImportFromAppCommand`: quick send with `review_focus`, then open the app);
  `SendToAppCommand.Prepare` shared. `SyncWatcher.AskAboutRequest`: on the save, a request for this project
  asks Apply (one TransactionGroup) / Discard / Close, instead of the usual question.

## 2026-12-22: Design Data Manager button asks whether to send first
- User: a dialog before opening DDM that offers a send. In a project (once the database is saved), the button asks:
  **Open without sending** (default), database schedules, or database and other schedules, then opens the app.
- `DdmScheduleRoutine.AskWhatToSend` (shared with Send to DDM and the macro) returns a `DdmSendChoice`; Cancel
  opens nothing, and a failed send still opens the app.

## 2026-12-22: Schedule filters like Revit's Filter tab; sending no longer reads schedule rows
- User: step 1 of faster syncing. Stop reading the rows Revit schedules list, and sync filters instead,
  with all of Revit's filter data and an interface like Sorting/Grouping's.
- **Database:** `Schedule.filters` (`schedule_filter` rules: parameter, condition as a ScheduleFilterType name,
  value, optional kind) and `filter_by_sheet`, after the filter value's own rule; at most 8 rules in all.
  - `normalized_filters` compares by meaning (10 = 10.0, Yes = 1).
  - Saved only when set, so other files are unchanged. Also in the CSV (`schedule_filters`).
  - Renames and removals follow through, and a rule on a missing column is a validation error.
- **Schedule Builder:** a **Filter...** button and summary under Schedule Filter. The Filter window has Filter by
  sheet and eight rules, and offers conditions by data type.
- **Revit:**
  - `schedule_specs` sends `filters`/`filter_by_sheet` only when set, so last-synced specs still match.
  - The add-in builds the rules after the filter value (`DdmApplyFilters`; numbers in project units, Yes/No,
    elements by name) and compares them in up-to-date checks (`DdmFilterRulesMatch`).
  - Sends read every rule as data (`DdmReadFilters`) for database and other schedules.
- **Changes tab:** a Filter row, accepted with `set_filters`. **New Schedules** imports rules on matched
  columns and lists the rest.
- **Faster send:** `DdmScheduledElements` is gone, so other schedules no longer list their elements (families and
  schedule-name values). Imported schedules get no families from new sends.
  - The project-wide `schedule_name_values` stays.
  - The file gains `slowest_schedules` (the 25 slowest, with ms).
- Not compiled or tried in Revit yet. To check there: `ScheduleDefinition.IsFilteredBySheet`, filter
  constructors per value type, unit conversion of number rules, and the new send time.

## 2026-12-22: Design Data Manager button only opens; Send to DDM sends; after-save prompt can't hide
- User: Revit froze, and the after-save prompt stopped appearing. Revit's journal: one click of the Design Data
  Manager button kept Revit busy for 1,563 s (14 to 25 GB). The send file's timing: 52 database schedules 65 s,
  140 other schedules 1,497 s. Reading a schedule's table makes Revit recalculate it, and this cloud model's are
  large. The button started DDM first, so it looked like closing DDM froze Revit. The after-save check can't run
  while a command is running.
- **Design Data Manager** now only opens the app, or brings it to the front (`Foreground.Bring`,
  `AddinSettings.AppWindow`).
- New **Send to DDM** button (`SendToAppCommand`). The macro `SendSchedulesToDatabase` now uses the same
  `AskAndSendSchedules`. It asks whether to send the database's schedules, or those and the project's other
  schedules (slow).
  - `SendSchedules(..., includeOthers)`: without them, the project's copy keeps the other schedules it last
    sent (`DdmKeptOtherSchedules`).
  - `other_schedules_sent_at` says when they were sent; `load_project_snapshots` dates them by it.
- After-save prompt:
  - `SyncWatcher.Execute` catches any error and shows it, instead of leaving it to Revit.
  - Before asking, it brings Revit to the front. DDM allows that when it writes the schedules file
    (`revit_addin.allow_revit_forward`, AllowSetForegroundWindow), because the prompt could open hidden
    behind DDM.
- Not compiled or tried in Revit yet.

## 2026-12-21: A rebuilt add-in reaches Revit
- User: no "close Revit" warning when rebuilding. `build_addin.py` only built into `dist/revit-addin`, and DDM
  reinstalled only when APP_VERSION changed, so on dev a rebuild never reached Revit. That's likely why Revit
  ran an add-in from before 12-10.
- `build_addin.py` now installs each year it builds, and prints NOT INSTALLED with the close-Revit message
  when Revit has the add-in open. `--no-install` only builds.
- DDM on start also installs when the installed add-in isn't this copy's build (`outdated_installs`, comparing
  files). If Revit has it open, the warning says a newer build is waiting.

## 2026-12-21: Families only on request after a save
- User: family sync stays untested, so it mustn't ride along with schedule Apply (option 1). Apply and Apply
  Anyway now update schedules only. **Replace Families...** (CommandLink3) is its own choice, behind a Yes/No
  confirmation with No as the default (`ConfirmReplaceFamilies`). Afterwards the prompt is raised again for
  schedules still to decide.
- Revit allows four command links, so Later is now the dialog's Close button (with a footer). Close or the
  window's X both ask again later.

## 2026-12-21: Merged family-sync and revit-sync into dev, and removed duplicates
- `working-sheets` is held back: it moves the database to format 7, which 0.4.0 can't open.
- Fixed leftover conflict markers in this changelog from the 12-14 merge of dev into family-sync.
- Duplicates removed:
  - `DdmFilterMatches` and `DdmViewTemplateMatches` now use `DdmFilterValue` and `DdmViewTemplateName`.
  - The snapshot no longer sends `unlinked`, and Changes no longer lists the project's other schedules,
    which New Schedules already shows.
  - The old entry points `open_revit_changes`, `open_width_review` and `open_schedule_import` are gone:
    everything opens Sync From Revit.

## 2026-12-21: Sync From Revit (branch revit-sync)
- User: the ExportScheduleWidths route isn't how Revit -> DDM should work; build the one sync from plan.md.
  George's decisions:
  - the Design Data Manager button sends the snapshot;
  - first version: the database's schedules and the project's other schedules (families and Linker later);
  - one Sync From Revit window;
  - remove ExportScheduleWidths and revit-widths.
- Add-in (`SendSchedules`):
  - the snapshot adds `other_schedules`, each with full detail: category, families, filters, `filter_value`,
    `view_template`, columns, sorting and header groups. The database's schedules add `filters`,
    `filter_value` and `view_template`.
  - It's written as the latest send and as `revit-sync/<project>.json`.
  - `ExportScheduleWidths` is removed (routine, macro command, `DdmWidthsVersion`).
- Speed (user: the widths export was very slow): one `DdmElementIndex` per send. Each element's family and
  schedule-name value is worked out once, by the shared parameter's GUID, instead of by name for every
  schedule that lists it. The send records `timing` (ms per step), and its message gives the total.
- DDM:
  - `ddm_sync_window.py` has tabs Changes / New Schedules / Column Widths. The three windows build into a tab
    (`_revit_window`, `container=`).
  - `revit_widths.load_project_snapshots` reads `revit-sync/*.json` (`get_revit_snapshots_folder`).
  - Import uses Revit's own filter value and view template.
  - The toolbar button is now Sync From Revit...; the tab buttons open it on their tab.
- Not compiled or run in Revit yet.

## 2026-12-14: Families follow the database on Apply (branch family-sync)
- User: after a Save, Apply also brings the project's families in line with DDM's parameters. George's
  decisions:
  - a family that differs is renamed "Name - OLD date" and keeps its instances;
  - a clean copy with exactly DDM's parameters is loaded under the DDM name;
  - moving instances over is manual for now;
  - extra parameters are removed from the copy;
  - GUID changes aren't swapped yet;
  - families are compared with DDM.
- Python: `family_parameter_data` adds `family_parameters` to the schedules file: the shared parameter file,
  and per family each parameter's GUID, Group (GroupTypeId name), Instance, Value and Formula.
- Add-in: `FamilySync.cs`. `Candidates` uses the entry last applied, stored on each Family element.
  `Apply` uses EditFamily, compares, and updates in the family document (AddParameter from the shared file,
  MakeInstance/MakeType, SetGroupTypeId, SetFormula, values per type, RemoveParameter for extras). It then
  saves to a temp .rfa, renames the old family and loads the copy. `SyncWatcher` lists the families and
  applies them.
- Not compiled or run in Revit yet (Linux). Build the add-in on Windows and try it in a copy of a project.

## 2026-12-14: More saves reach Apply in Revit
- User: many changes never offered Apply. Three fixes in the add-in's after-save check:
  - Schedules in the project with no sync record (built by an older macro, or by hand) were skipped. Now
    they're compared and, if different, listed as "Not yet synced" and applied (`DdmSavedCheck.NotYetSynced`).
  - A change to only the filter value or view template counted as already in Revit and was marked synced
    without a rebuild. `DdmMatches` now compares both (`DdmFilterMatches`, `DdmViewTemplateMatches`; a
    template the project doesn't have counts as matching no template).
  - Schedules changed on both sides had only OK. **Apply Anyway** (CommandLink4) now applies them too,
    replacing Revit's changes.
- Not compiled or run in Revit yet.

## 2026-12-14: Grouping section columns in the Builder can update the section
- User: Group Selected Headers in the Schedule Builder over columns all in one section now asks This Schedule
  Only or Update Section. Before, it always made a schedule-only group. `Catalog.add_section_group` adds it to
  the section, spanning any columns the schedule leaves out, and updates every schedule.
- Fix: a schedule's own group inside a section it already uses used to be dropped the next time the section
  changed (`plan_section` counted it as replaced by the section). It now stays while its columns are side
  by side. A section applied for the first time still replaces groups over its columns.

## 2026-12-14: Copy Parameter
- User: **Copy Parameter...** on the Parameters tab, next to Add Parameter.... It opens the Add Parameter
  window filled in from the selected parameter: name terms, data type, group under, instance or type, header,
  value, formula, column width and unit format. It's grayed out unless one parameter is selected
  (`_update_copy_param_button` on `<<TreeviewSelect>>`). The copy needs a new name and gets a new GUID.

## 2026-12-14: Add Parameter sets every default
- User: the Add Parameter window (Parameter Name Builder, new parameter) now also has Default Header,
  Default Value, Default Formula (with Formula Builder...), Default Column Width and Default Unit Format
  (Unit Format..., for types with units). `_build_new_param_defaults` and `_add_param_from_builder`.
- Blank leaves each default unset. A formula greys out the value. The formula is checked before adding. A
  unit format that no longer fits the chosen data type is dropped.

## 2026-12-14: No Formula for a family
- User: a blank family formula uses the parameter's default formula. Families can now choose **No Formula**
  instead: a Formula Builder button, shown for family formulas only.
- In the model it's an empty formula override (`''`), which `_merge_overrides` keeps. Only `None` clears an
  override. `NO_FORMULA` (`"(No Formula)"`) is how cells, the CSV and the links table show it, and
  `Fam.override_param` turns it back into `''`. The RF Tools export writes an empty formula for it, and no
  "make it the parameter default" question is asked.

## 2026-12-14: A schedule can rename a section's header group for itself
- User: renaming a section header group in the Schedule Builder now asks **This Schedule Only** or **Update
  Section**. Before, only the section could rename it.
- `Schedule.section_caption_overrides` stores captions by section guid, then band key (the section's
  caption and its columns). `set_section_group_caption` sets or clears one. A schedule group showing its own
  caption keeps the section's in `section_caption`, so the section can still find it.
- Captions survive section edits, save, load and the CSV (a `section_caption` column). A caption for a band
  the section renamed or removed is dropped.

## 2026-12-14: Hidden break columns no longer undo sheet parts
- User: rebuilding the MAU updated only 3 schedules, not its parts. Its Part B break was on
  `IPS_COIL_PreClg_Air_Design_CFM`, now hidden. A break on a hidden column was ignored, so the schedule
  counted as unsplit and its parts weren't built. Boiler (Steam) had the same problem.
- `sheet_part_breaks_in_use` now moves a break on a hidden column to the next shown column. The MAU's
  Part B starts at `IPS_COIL_PreClg_QTY` again.

## 2026-12-14: Build summary names its data and code
- User: widths and header groups still didn't come through. The Review Revit Changes file Revit sent at
  15:03 has no header groups, which Revit has sent back since cbd0473 (12-10). So Revit was running a
  macro or add-in build from before then.
- The build summary now ends with where the schedules came from (the file and its save time, or the data
  built into the macro) and the macro's generation time or the add-in's version. An old build in use is
  then plain to see.

## 2026-12-14: Split header groups from Revit column orders
- User: the IPS database wouldn't open ("Header group parameters must be contiguous"). Review Revit Changes
  had accepted Revit's older column order for 22 schedules, which split 3 header groups in 2 schedules
  (`_SPACES - Air Balance`, `DUCT MOUNTED HEATING  COIL (HHW)`). It also broke section order in 16 more.
- Data: restored the 12-11 order for those 18 schedules and kept the 4 clean reorders (MAU, Enthalpy ER
  AHU, AHU Exhaust (SHR), Boiler (Steam)). Backup: `database.ddm.backup-2026-12-14-uploaded.json`.
- Code:
  - A split group now loads and flags the schedule (`allow_split`, `split_header_groups` in validate),
    instead of stopping the load.
  - `set_field_names` refuses an order that splits a group.
  - Review Revit Changes' column order also checks section blocks.
  - A column added from Revit goes through `add_columns`, so it joins the group it lands in.

## 2026-12-14: Header group and width changes reach Revit
- User: header group and width changes weren't always showing in rebuilt schedules. Two causes:
  - **The macro used old data.** The macro carried its schedules data built in, and Revit can keep
    running an older build of the macro module after a save. Each macro run now reads the schedules file
    Save writes (`schedule_data_path`) and falls back to the built-in data only if it can't.
  - **The add-in skipped header groups after a save.** Its after-save check
    (`CheckSaved` → `DdmMatches`, `DdmOtherRolesMatch`, `DdmSheetPartsMatch`) didn't compare header groups.
    A header-group-only change counted as "already in Revit" and was marked synced without a rebuild. They
    now compare the captions over the columns each schedule shows (`DdmHeaderGroupsMatch`), reading the
    table in a rolled-back transaction.

## 2026-12-14: Unit formats only for unit types; Unit Format window like Revit's; add-in skips mismatches
- User: Build Schedules failed whole schedules (MAU, Enthalpy ER AHU) with "specTypeId is not a measurable
  spec identifier". This happens when a column with a number format is Text or Integer in the Revit project.
  The add-in now checks `UnitUtils.IsMeasurableSpec` and skips that column's format. It lists the column and
  its Revit type under Problems and builds the rest. Any other single-column format error is reported the
  same way, instead of stopping the schedule. Format compare and Send Schedules skip such columns too.
- User: unit formats are only for types with units (`can_have_unit_format`, `unit_format_fits`).
  - Param and schedule formats on Text, Integer and Yes/No are refused.
  - A data type change clears formats that no longer fit.
  - Older files drop them on load.
  - `column_format_options` sends none for those types.
  - The Builder's Unit Format rows read "No Unit Format", shaded.
- User: the Unit Format window (`ddm_unit_format.py`) now follows Revit's Format window.
  - Parameter default / Use default settings / This format choices.
  - Units, a Rounding drop-down (Revit's list plus Custom with an increment) and Unit symbol.
  - Checkboxes for the zeros and digit grouping, saved explicitly.
  - Inherited settings show grayed out.
  - A live sample, and OK in place of Save.
- Future task noted in `standardizing-schedules-tasks.md`: TSP and ESP parameters from Text to numbers.

## 2026-12-14: Data Type row in the Parameter section
- User: a gray, information-only Data Type row under Name in the Schedule Builder's and section window's
  Parameter rows. A combined column shows "Combined".

## 2026-12-14: Keep the GUID when changing a data type
- User: the data type warning now offers to keep the same GUID instead of assigning a new one: Yes is a new
  GUID (the default), No keeps the GUID, Cancel. Keeping it opens a second "Keep the Same GUID?" window first,
  and cancelling there changes nothing. `Param.set_dtype(new, keep_guid=False)`.

## 2026-12-11: Undo and redo everywhere; section window Apply Changes and Close
- User: Undo and Redo buttons in every window, with Ctrl+Z and Ctrl+Shift+Z. There's one shared history of
  database steps (`ddm_history.py`, recorded in `validate_all`). Open windows redraw or reopen after an undo,
  and tool windows that work on what they read close. The section window has draft steps until you apply.
  On the IPS database, an undo takes about 2 s, and the Builder reopens the MAU in place.
- User: the section window's Preview Changes... is now Apply Changes.... Close, and the window's X, ask
  Apply/Discard/Keep Editing when there are unapplied changes.

## 2026-12-11: Moved columns join and leave header groups
- User: a column moved left or right should join the header group it ends up under, so the database groups
  what the GUI shows. `regroup_after_move` does this in `Schedule.move_columns` and in the section window's
  move. Moves that would overlap two groups, or leave two over the same columns, are refused. Tests updated
  for the old "split header group" refusal.

## 2026-12-11: Clicking away from a section header edit no longer errors
- The DDM log showed a Tk error: saving a section window edit by clicking elsewhere redrew the window with a new
  table, and the click then reached for the old one. `OverrideTable._on_mouse_down` now stops when its table is
  gone.

## 2026-12-11: The section window catches up with the Schedule Builder
- User: the section window didn't wrap text, its Parameter rows were grayed out, and a parameter couldn't be
  swapped by clicking its name. Now every table window wraps text, except formula rows. The section window's
  Parameter rows can be edited, its Name cell swaps the column (part of the section draft), and clicking a
  header group's caption renames it.
- User: moving a column scrolled the view back to the far left. The section window now keeps its scroll
  position when it redraws. Both it and the Builder follow a moved column once it leaves the view
  (`OverrideTable.see_columns`).

## 2026-12-11: The Schedule Builder asks before changing a section
- User: editing a section's columns in the Builder didn't say whether it reached the section. Header edits
  on a section column now ask: This Schedule Only, or Update Section, which lists the schedules using it.
  Moves inside a section and renaming or ungrouping a section's header group, which were refused, now offer
  to make the change in the section. New `Catalog` helpers: `section_of_column`, `set_section_header`,
  `move_in_section`, `section_group_source` and `change_section_group`. Fixed the user guide, which said
  ungrouping a section's group changed the section when the Builder actually refused it.

## 2026-12-11: Sections can set column headers
- User: under a section's header group, short headers like `QTY` and `FPI` give enough context. A section now
  has its own headers (`ScheduleSection.own_header_texts`, saved as `header_texts` and in the CSV as
  `section_header_texts`). Linking writes them into the schedule's header overrides, a change to the section
  reaches every schedule still showing its old header, and a schedule's own header is kept and listed in the
  preview. The section window edits a header with one click on it. In the Builder, clearing a section
  column's header goes back to the section's header.

## 2026-12-11: Default Header bold updates when a header is cleared
- User: clearing a schedule column header didn't bold the Default Header until something else redrew. The header
  edit now redraws the rows too, as a width edit already did.

## 2026-12-11: Schedule Builder fast on big schedules
- User: the Builder took over a minute to open the Makeup Air Unit master (160 columns) and froze on every click.
  Profiled: 80 of 94 s were 82,648 `Font.measure` calls (about 1 ms each on Linux/Wayland) from wrapping headers
  and cells, and every click redraws the grid. `ddm_override_table.text_width` now sums per-character widths,
  each measured once per font (kerning ignored: a pixel or so, only where lines wrap); line breaks are found by
  binary search; `font_line_height` is cached. Opening the MAU: 94 s -> 3 s; a click's redraw: ~23 s -> 0.26 s.

## 2026-12-11: New windows open in front again
- User: the Schedule Builder didn't show. Since windows stopped being transient (for minimize/maximize), GNOME on
  Wayland opened them behind the app. `ddm_windows.owned` now puts a new window on top for a moment when it first
  shows and gives it the focus. The binding has to come before `lift()`, which shows an unshown window at once.

## 2026-12-11: Header Groups From Revit
- User: copy header groups made in Revit onto an existing schedule without taking anything else; Review Revit
  Changes can't compare schedules it doesn't track (the new MAU master, ones built by hand in Revit). Schedule
  Builder > **Header Groups From Revit...** (`open_header_groups_from_revit` in `ddm_schedule_import.py`) reads the
  ExportScheduleWidths files; `revit_schedule_import.plan_header_groups` / `apply_header_groups` match columns by
  GUID then name, replace the schedule's own groups and keep section groups (skipping ones a section makes or that
  cut across one). A held Builder edit. Chosen over a Revit Helpers macro: the export already carries the groups,
  and the merge needs the database's rules.
- Plan: one "sync" workflow for all Revit <-> DDM data, for the future (user).

## 2026-12-10: Minimize and maximize on every window
- User: every app window gets the title bar's minimize and maximize buttons. Tk drops them from transient
  windows, so `ddm_windows.owned(window, parent)` replaces all 29 `transient()` calls: not transient, grouped with
  the app, raised, `window.owner` kept. A modal window is lifted once it holds its grab, so it can't hide behind
  the app. The four small fixed-size windows stay fixed (user): Unsaved Changes, Unapplied Changes, the Unit Format
  editor and Sorting/Grouping (`fixed_size=True`: minimize and close only).

## 2026-12-10: Header groups read back from Revit
- User: the Revit exports didn't capture header grouping. The add-in (C# not compiled on Linux) reads each
  schedule's groups from its table (`DdmReadHeaderGroups`: the merged caption cells above the heading row,
  innermost first, each over its first-to-last shown column with hidden ones between) into the sync snapshot and
  the ExportScheduleWidths file (`header_groups`, same shape as the schedules file). The widths export now reads in
  a rolled-back transaction, since table cells need one.
- Review Revit Changes: a Header Groups row (`revit_sync.HEADER_GROUPS`) compares groups by the shown columns
  they cover; accepting replaces the schedule's own groups (section groups can't change: a problem). Older
  add-ins send none: not compared.
- Import Schedules From Revit brings groups over matched columns; a group over a left-out column is noted.

## 2026-12-10: Sections no longer decide visibility
- User: a schedule's columns keep their shown/hidden state when it links (or re-applies) a section; the section's
  hidden columns only seed columns the schedule gains. `plan_section` changed; two tests rewritten for the rule.

## 2026-12-10: Schedule-name values in Revit exports
- User: future Revit exports say which IPS_GROUP_Schedule_Name each family's elements carry. The snapshot the Design
  Data Manager button sends (`<database>.revit-sync.json`) and the ExportScheduleWidths file get a top-level
  `schedule_name_values: [{value, family, count}]` over the project's family instances (instance value, else type).
  Readers ignore it so far; no version bump. Prompted by merging the Makeup Air Unit parts: the AMAT export (version 1)
  couldn't say which value the AHUs carry. C# not compiled on Linux.
- Cleanup list for later (user): Text parameters that hold numbers, in the IPS database folder
  (`cleanup-text-to-number.md`).

## 2026-12-07: Linker tab with actions
- User: the Linker table is now a main tab after Families (`LinkerPanel` in `ddm_linker.py`, while the Linker is on),
  replacing the window and the Families button. ID rows open to their elements. It reloads when Revit sends and
  comes forward on the Linker Table button (`"show"`).
- User: buttons to fix problems and edit links: Assign Missing IDs, Renumber Duplicate Primaries, Sync Tag Values,
  Set Linker ID..., Unlink, Select in Revit. They queue changes (`linker_table` `*_action`); **Send to Revit** writes
  `<database>.linker-actions.json` (`write_linker_actions`). Add-in (C# not compiled on Linux):
  `LinkerActionWatcher` notices it, asks Apply/Later/Discard in the project it was made for, applies in one
  transaction (moves, then renumbering, assigning, syncing), selects, removes the file and sends the table back
  (`DdmLinker.WriteTable`, shared with the Linker Table button). Full suite on Linux: 540 passed, 3 skipped.

## 2026-12-07: Fix: the generated macro didn't build ("Newline in constant")
- Reported from George's GLoveMacros module (Revit 2025), via the Revit Helpers session: the macro template is an
  ordinary Python string, so 69465cd's `string.Join("\n", DdmDataLines)` reached the .cs file as a real line
  break inside a C# string. Now written `\\n` in the template. The compile-against-Revit test would have caught it
  but is skipped on Linux; `test_no_string_in_the_generated_macro_runs_onto_the_next_line` now checks every
  generated line for an open string. After updating, Save in DDM to rewrite the macro, then rebuild the module.

## 2026-12-07: Bigger check boxes in tables
- User: the ☑/☐ marks in tables were barely readable. `CheckTable` now draws its boxes as 18 px images
  (`check_box_image`, `CHECK_BOX_SIZE`) in the table's tree column, with taller rows in those tables only
  (`Check.Treeview` style); windows add rows with `CheckTable.insert(item, checked, values)` (`None`: no box).
  Column Widths From Revit, Import Schedules From Revit, Review Revit Changes and Sheet Parts use it.
- Sheet Parts: Repeat on Every Part is the box; Starts a Part shows "Starts PART B" (click to move a break);
  the Part column shows letters, like the part names. Full suite on Linux: 536 passed, 3 skipped.

## 2026-12-07: Linker Table
- User: a table with the Linker ID, the primary family and the linked families. In DDM (user's choice), fed by
  the add-in; with problem rows, element counts and a tag value check (user's choices).
- Add-in (dev only, behind `LinkerEnabled`; C# not compiled on Linux): **Linker Table** button on the Linker panel
  (`LinkerTableCommand`, read-only) writes `<database>.linker.json` (every linker element's family, role, ID and
  tag values, plus `unknown`: elements of families with the parameter that the database doesn't list, which
  `DdmLinker.Read` now records) and starts the app (`OpenAppCommand.StartApp`, shared with the DDM button).
- App: `linker_table.py` groups by ID (ignoring case) into rows with counts and problems; `ddm_linker.py` shows
  them (search, Only Rows With Problems, header sort, details of the selected row) and opens once per send
  (polled with the review snapshot); **Linker Table...** on the Families tab when the Linker is on. Full suite on Linux:
  536 passed, 3 skipped.

## 2026-12-07: Schedule Builder moved out of ddm_gui.py (consolidation #6)
- Pure move, no behaviour change. `ddm_override_table.py`: the grid (`OverrideTable`), `PlaceholderEntry`,
  `_wrap_text_segment`, `PROJECT_UNITS`. `ddm_schedule_builder.py`: `ScheduleBuilderWindows` mixin with the
  Schedule Builder window and its held edits (Apply/Discard), column/family/header-group editing, Schedule
  Settings, Sorting/Grouping and the unit format editor (also used by the Parameters tab). ddm_gui.py went from
  5,814 to 3,413 lines and re-exports `OverrideTable` and `PlaceholderEntry` for the tests.
- Kept in ddm_gui: `_fit_window` and `_pick_names` (used everywhere), delete and duplicate flows, the main
  tables, default value rows (shared with the family window), files and updates.
- Full suite on Linux: 530 passed, 3 skipped.

## 2026-12-07: Digit grouping on by default
- User: every number should use digit grouping by default. `column_format_options` (revit_schedule_macro_generator)
  adds `use_digit_grouping: true` on the way to Revit for columns whose data type has Revit unit formats, unless
  their format sets digit grouping or asks for the project's settings (`use_default`). The database is unchanged;
  `DEFAULT_DIGIT_GROUPING` switches it. The unit format editor's unset choice for it reads "Default (On)".
- Revit gets a format on every number column now (project units, digit grouping on). Projects built before show
  these as database-side changes until the next save and apply.

## 2026-12-07: Consolidation #2 and #3
- #2 (add-in, C# not compiled on Linux): `DdmRoles(spec)` lists a schedule's Revit schedules (model, working,
  finished, sheet parts) for the five places that listed them; `DdmIsCalculated(field)` for the six "skip
  calculated columns" checks; `DdmColumnSettingsMatch` for the three header/width/format checks;
  `DdmSnapshotFormatOptions` reuses `DdmReadFormatOptions`.
- #3: `table_view.CheckTable` (table, scrollbars, header sorting, check column toggled by click or Space,
  ☑/☐ marks) and `select_bar` (Select All, Deselect All, count). Column Widths From Revit, Import Schedules From
  Revit and Review Revit Changes use them; Review now shows ☑ like the others instead of [x]. The section
  pickers stay as they are (rich rows, not a table).
- #4 (part): the export-folder prompt is `_choose_revit_exports`, shared by the two Revit-export windows.
- Full suite on Linux (with digit grouping): 530 passed, 3 skipped.

## 2026-12-07: The macro reads the same schedules data as the add-in (consolidation #1)
- Bug fixed: the macro got its own C# copy of the schedule specs (`_spec_source` and helpers, about 90 lines),
  which never passed unit formats, so macro-built schedules ignored them. Now `generate_schedule_macro_source`
  embeds `generate_schedule_data`'s JSON (as `DdmDataLines`) and the macro parses it with the add-in's
  `DdmScheduleData.Parse`. One format, one reader: new spec settings reach both without extra work.
- Tests read the embedded data back with `embedded_schedule_data(source)` instead of matching C# text.
- The compile-against-Revit test is skipped on Linux; run it on Windows. Full suite on Linux: 528 passed, 3 skipped.

## 2026-12-04: No column header pop-up; unit format rows; only headers frozen
- User: the Schedule Column Settings window (double-click a column header) is gone; it was hard to get up in
  Revit. Its header text is now edited in place with one click on the header (it also selects the column;
  a drag only selects: `OverrideTable.on_header_click`, `header_cell_bbox`); width and
  Hidden Column already had rows; its two unit format buttons are now rows under the headers, **Unit Format**
  (this schedule's, gray when following the default) and **Default Unit Format** (the parameter's), each cell
  opening the editor (`OverrideTable.format_rows`, `DDMGUI._schedule_format_rows`).
- User: only the header groups and column headers stay frozen (`OverrideTable.frozen_bottom`); Hidden Column,
  Column Width and the unit format rows scroll away with the body, under a "Column Settings" section label.
- Fix: on Linux the Schedule Builder (and any modal window) could fail to open with "grab failed: window not
  viewable"; `ddm_windows.grab` retries the grab until the window is on screen, without blocking. Full suite on Linux:
  528 passed, 3 skipped.

## 2026-12-04: Formula rows don't grow to fit
- User: in the Schedule Builder, wrapped values make rows taller; formulas are now the exception. Default
  Formula rows (Parameter, family and All Families sections) carry `"wrap": False`; `OverrideTable` keeps such
  a row one line high and cuts its text with an ellipsis. Clicking still opens the full formula. Full suite on Linux: 527 passed, 3 skipped.

## 2026-12-04: Sheet parts for schedules too wide for a sheet
- User: a wide schedule is split onto sheets in Revit by copying it and hiding, in each copy, the columns
  of the other copies but the tag; keeping the copies in step with a master was the problem. DDM now
  holds the master and builds the copies. Choices (user): breaks worked out from a sheet width, then
  adjustable; repeated columns picked per schedule, the tag column by default; the full finished schedule
  is still built; notes on the last part only.
- Model: `Schedule.sheet_width`, `sheet_repeat_columns`, `sheet_part_breaks` (saved as `sheet_parts`),
  `sheet_parts()`, `auto_sheet_part_breaks()`; renames/removals follow. Not in the readable CSV.
- Schedules file: `sheet_parts: [{name, columns}]` per spec (`{name} (PART A)`, `(PART B)`, ...: user, clash-checked); the macro
  source passes `DdmSheetPart`s too. Add-in: builds role `Part N` per part (other parts' columns hidden,
  notes on the last), sends them for review, skips them in ExportScheduleWidths, and `CheckSaved` rebuilds
  when a part is missing or shows the wrong columns (`DdmSheetPartsMatch`). Review Revit Changes compares
  parts' headers, widths and formats, not what they hide.
- Window: Schedule Builder > Schedule Settings > **Sheet Parts...** (`ddm_sheet_parts.py`).
- C# not compiled on Linux: build the add-in on Windows and try it in Revit. Full suite on Linux: 525 passed, 3 skipped.

## 2026-12-04: Every table sorts by its headers
- User: all tables should sort when a column header is clicked. The main tabs already did; the windows' tables
  didn't. `HeaderSort` in `table_view.py` sorts a table's rows in place (ascending, descending, own order, with
  the mark), and keeps the sort when the window refills it. Added to Review Revit Changes (For Information
  rows stay last), Column Widths From Revit, Import Schedules From Revit, Schedule Notes and its history, and
  the combined parameter window's parts (view only; the parts still combine in order).
- Not changed: the Schedule Builder grid, where a header click selects the column (by design, table_view.py).
- Full suite on Linux: 517 passed, 3 skipped.

## 2026-12-04: Accepted Revit widths no longer come back after a save
- Bug (user): Review Revit Changes offered the same width changes on every open, though they'd been accepted and
  saved. Accepting a width changed on the finished schedule moved the database to it, but the `3D -` and
  `- Working` schedules kept the old width. After the save the add-in's `CheckSaved` compared only the finished
  schedule, found it matching, and just marked it synced, so nothing gave the other two the new width; the
  Review compares all three and offered the old width back each time.
- Fix: `CheckSaved` also checks the model and working schedules' headers, widths and formats
  (`DdmOtherRolesMatch`); when they differ, the schedule is offered to apply (rebuild) instead of only marked
  synced. C# not compiled on Linux: build the add-in on Windows to check it.
- Projects already stuck (marked synced with the old widths still on 3D/Working): run Build Schedules once for
  those schedules, overriding existing, and the Review stops offering them.

## 2026-12-04: Import Schedules From Revit
- Schedules tab: **Import From Revit...** makes database schedules from a project's own (unconnected) Revit
  schedules (user chose option 1: import as new schedules, not adopt in place). `revit_schedule_import.py`
  matches columns by shared parameter GUID then name, families by name; unmatched columns are left out and
  listed. Headings, widths, hidden columns, formats, sorting and itemize come across; the filter value is the
  elements' shared `IPS_GROUP_Schedule_Name` when they agree on one. Window: `ddm_schedule_import.py`.
- `ExportScheduleWidths` (shared C# routine) writes version 2: per schedule itemize, sorting, families,
  `schedule_name_values` and filters in words; per column `format_options`. Version 1 files still import
  (columns only). The C# couldn't be compiled on Linux; build the add-in on Windows to check it.
- Full suite on Linux: 515 passed, 3 skipped.

## 2026-12-04: Quickbase sync removed
- Removed `quickbase_integration.py`, the toolbar's **Sync to Quickbase** button, `sync_to_quickbase`, its test,
  the USER_GUIDE note and the now-unused `requests` dependency (user). See [decisions.md](decisions.md).

## 2026-12-04: Default Unit Format column on the Parameters tab
- The Parameters tab's unit format column (was raw JSON, not editable) is now **Default Unit Format**: a short
  summary such as `Inches, in, 0.01`, and one or two clicks open the Parameter Unit Format editor.
- Pasting a copied summary takes the format from a parameter with the same data type; blank or the saved
  JSON also paste. `describe_unit_format` in `config/revit_unit_format_definitions.py` makes the summary.
- Full suite on Linux: 509 passed, 3 skipped.

## 2026-12-04: Linux machine setup, test fix, crash dump removed
- Third machine (Linux) set up; full suite there: 505 passed, 3 skipped.
- `test_column_and_family_changes_redraw_the_builder_in_place` no longer depends on the platform: the
  Schedule Builder's minimum window width follows its fonts, so on Linux the table fitted and couldn't
  scroll. The test now widens the columns to 8 in so the table always overflows. The schedule-popup test now checks the set column width rather than the on-screen width,
  which the last-column stretch widens. `.0001.dmp` removed from git; `*.dmp` ignored.

## Unreleased: Schedule column unit formatting
- Parameters can have a Revit unit-format default; schedules can override it per column or explicitly
  use Revit project defaults. With neither setting, the project format remains untouched.
- Schedule Column Settings exposes supported units, symbols, accuracy/precision, zero suppression
  and digit grouping. The Revit add-in applies and compares field formatting, exports it in snapshots,
  and supports accepting Revit formatting changes through review sync.
- Focused Python suites pass (291 tests); the Revit 2025 add-in builds, and an API probe verified
  project-default and empty-symbol behavior. The attempted full suite stopped around 85% with
  Windows exit code `1073807364`, so its result is unknown. Live formatting and sync validation in
  Revit is still pending. Work was paused at the user's request on 2026-12-04.

## 2026-12-04: Section Builder parameter editing considered
- Recorded as a possible, undecided enhancement: make parameter properties editable in the Section Builder.
  These settings have global effects across schedules and families; decide which properties to expose and how
  to communicate that scope before implementation. See [plan.md](plan.md).

## Unreleased: Schedule Notes
- Main Parameters, Families, Schedules, Schedule Sections and Combined Parameters tabs now use larger bold labels.
- Shared Schedule/Family/Section tables now stretch the final column to fill available window width; main tab tables
  use the same trailing-column behavior. Narrow windows keep horizontal scrolling.
- Release builds now default to the demo CSV catalog and stage it as JSON; source development continues to use
  the configured `database_folder`, which may be the live catalog.
- Revit's Design Data Manager command starts the GUI before sending its project snapshot. Snapshot lookup now
  indexes project schedules once rather than rebuilding a Revit collector for each database schedule and role;
  the launch-time improvement still needs a live Revit test.
- Python startup avoids per-family schedule validation during catalog loading, reuses a catalog-column map per
  schedule lookup, and skips rendering empty tables before loading the database. DDMGUI initialized in 2.21s
  against the configured live catalog (1,241 parameters, 351 families, 113 schedules); the Revit 2025 add-in
  was rebuilt and installed with all five payload files matching the build. Launch time and stability still need
  verification in Revit; the user will open and close Revit manually.
- Revit's saved startup snapshot contains 333 schedules and 5,564 differences. The old review window created
  separate Tk widgets for each difference and blocked the UI. It now uses a Treeview populated in 200-row batches;
  with that snapshot, opening returned in 0.12s and all 4,844 displayed rows rendered in 1.15s. The configured
  1.60 MB catalog contains no notes, so note history is unrelated to this stall.
- Fixed Revit-launched auxiliary windows appearing behind the app/Revit by removing the temporary topmost root
  override and explicitly owning popup windows; the user confirmed the popups now open. Full schedule and notes
  round-trip testing in Revit remains pending.
- Schedule Builder now manages per-schedule ordered notes, with stable IDs, author/time history,
  position-change events and soft deletion; edits remain held until Apply/Discard.
- Revit receives the active list in compact, numbered Header rows for Model, Working and Finished.
  Revit edits return through Review Revit Changes; divergent variants are exclusive whole-list choices.
- Catalog format 5 keeps prior versions readable. DDM/Revit note conflicts use the existing
  three-way sync review.
- Validated with the full Python suite (499 passed), including the add-in build/schedule-data
  round-trip and generated Revit macro build. The Revit 2025 add-in is installed and loaded, but
  live note rendering/sync testing remains pending; Revit UI automation was stopped before a test build.
- Fixed the Revit "changes are disabled" error when opening DDM: `OpenAppCommand` now reads
  schedule table data in a manual transaction and rolls it back. The targeted build/round-trip check
  passed; the updated Revit 2025 payload was installed on 2026-12-01 and verified against the build.
  The user confirmed the GUI opens from Revit; its slow startup is tracked in `chat/plan.md`, while
  live note rendering/sync remains pending.
- README/INSTALL clarify how a configured database folder overrides local defaults and warn that
  ending a background Revit process can discard unsaved work or interrupt synchronization.
- Removed the temporary Footer/Clean Probe ribbon commands and GLoveMacros footer/header probes
  used during note development. Rebuilt and installed the cleaned Revit 2025 add-in; no project
  elements were changed.

## 2026-11-23: Searchable drop-down lists
- `ddm_dropdown.SearchableCombobox` replaces every `ttk.Combobox` in `ddm_gui.py` (user: typing narrows every
  drop-down). Typing shows a Listbox placed in the same toplevel (no focus change) with `matching()` results
  (starts-with first, case-insensitive) and narrows the arrow's values; Up/Down/Enter/click pick and fire
  `<<ComboboxSelected>>`; first Escape closes the list. Its handlers sit on a per-instance bind tag ahead of the
  widget's, so screens' own (even non-`add`) bindings run after it. `state="readonly"` means strict: on focus-out
  or any click elsewhere (`bind_all` ButtonPress, before a button's command), non-choice text becomes the single
  match or reverts. `state(["readonly"])` is ignored so dialogs re-enabling it keep it typeable.
- Checked with real key events: typing "ty" in a cell's Instance/Type list and Enter commits "Type".

## 2026-11-23: Schedule Builder: click a column's Name to swap its parameter
- `Schedule.swap_column(old, new)` (user): keeps place, header group, hidden, width override and sort levels (via
  `_param_renamed`); drops the old parameter's header override and Schedule Default Values; sort levels go for a
  combined parameter; refuses a section's column, or a parameter of a section the schedule uses.
- A plain click on a Builder Name cell opens a single-pick list (Swap); its **Rename Parameter Instead...** button
  gives the old in-place rename. `_pick_names` gains `single`, `action` and `other_buttons`.

## 2026-11-20: INSTALL.md: For the BIM Lead: Setting Up the Team Database
- What's in ddm-data, where it should live (own OneDrive now; a Teams/SharePoint library long term, and how to
  move it), sharing with Specific people + **Can edit** (everyone: the add-in writes `revit-sync.json` and
  `revit-widths` there), one editor at a time, and restoring from OneDrive version history or a conflict copy.

## 2026-11-20: Database Location... (team database on a new machine)
- Bottom bar: **Database Location...** and a "Database: <file>" label (refreshed by `_mark_saved` and at startup).
  `choose_database_location(folder)`: asks about unsaved changes; opens `<folder>/database.ddm.json`, or offers to
  save the open database there; then records `database_folder`, `schedule_data_path` and `revit_sync_path` in
  settings.json, so later launches (`DATA_DIR`) and the add-in use it.
- INSTALL.md Part 5: add the shared ddm-data folder to OneDrive (Always keep on this device), pick it; one editor
  at a time; troubleshooting for old data. Plan: role-based access and concurrent editing as future development.

## 2026-11-20: Schedule Builder: Standardize Into Schedule Section...
- Title-bar button (user): opens the section window (modal over the Builder) named after the schedule, with
  `use_schedule` already run. `open_section_window(on_saved=)` lets the Builder reopen after a save; the save is a
  held Builder edit (Apply / Discard Changes).

## 2026-11-20: Section window: Start From Schedule...
- New first button under the section's columns (user). Picks schedules (`_pick_names`); `use_schedule` appends each
  one's columns the section lacks, in its order, plus its hidden ones and header groups wholly made of the added
  columns (one over every column becomes the caption; one that `band_issue` rejects is skipped), and ticks it.

## 2026-11-20: Fix: "This ScheduleField is not a schedulable field by type" in Revit
- The user hit it in the add-in. `DdmDescribeSchedule` (Send: the Design Data Manager button, the sync check) called
  `GetSchedulableField()` on every non-formula column, which throws for a combined-parameter column such as TAG.
  It now uses `DdmFieldName`, which also names calculated columns (`IsCalculatedField`) by themselves. Shared
  code, so the macro gets the fix too. Needs the user to retest in Revit.

## 2026-11-20: Linker switch; release 0.2.0 to main without the Linker
- `FEATURES["linker"]` (`config/app_paths.py`, read at run time; tests switch every feature on via conftest) hides
  the Families tab's Linker Role column (`_get_table_columns`, so the detail form too) and the section window's
  Linker Tag Set checkbox. `App.LinkerEnabled` (static readonly, not const: CS0162 is an error) skips the add-in's
  Linker panel and LinkerWatcher. On on `dev`, off on `main`. Linker data still loads and saves.

## 2026-11-20: Updates from GitHub releases
- `app_update.py`: the `.exe` checks the latest GitHub release (tag `v<version>`, asset `DesignDataManager.exe`)
  at startup (quiet) and from **Check for Updates...** (toolbar, right); Update Now downloads it, checks it's an
  .exe, renames the running .exe to `.old` (removed next start), swaps the new one in and restarts it
  (`PYINSTALLER_RESET_ENVIRONMENT`). From source it says to git pull.
- `revit_addin.refresh_installed`: the first start of a new version reinstalls the add-in where it's installed
  (settings `addin_app_version`); if Revit has it open, a warning says to close Revit and click Install.
- INSTALL.md: download from the releases page, Getting Updates; README: how updates work and release steps.

## 2026-11-20: Add-in builds for every Revit 2025 update
- The user's installed add-in was a 2026-11-09 build, before the ribbon icons (`RibbonIcons.cs`), so no icons
  showed; a rebuild and reinstall fixes it.
- Revit 2025 now builds from the `Nice3point.Revit.Api` 2025.4.60 reference package (csproj `RevitApiPackage`;
  `revit_addin.API_PACKAGES`, `buildable_years`) for .NET 8. Before, it built against this PC's Revit 2025.5
  for .NET 10, which wouldn't load on coworkers' earlier 2025 updates. `build_addin.py` and `build_exe.py`
  build 2025 even without it installed. README: Always Load prompt; heading no longer "In Progress".
- Install troubleshooting (user hit it): Revit sessions left running with no window keep the DLL open, so the
  install says Revit is using it. README steps (Task Manager, end Revit entries, or restart) and the same hint in
  the install error message.
- `INSTALL.md` (user: very detailed, for coworkers with no software background): permanent folder, SmartScreen
  "Run anyway", Install Revit Add-in..., Revit's Always Load, updating, troubleshooting, removal. Linked from README.

## 2026-11-17: Linker ID (primary and linked elements)
- Sections get **Linker Tag Set** (`ScheduleSection.linker_tag_set`, JSON and CSV `linker_tag_set`; a checkbox in the
  section window). `Catalog.linker_families()`: a family with `IPS_LINKER_ID` is **primary** when it is a Detail
  Item with parameters beyond its tag-set and common (`IPS_GROUP_...`) parameters, else **linked**; a family's
  `linker_role` (Auto / Primary / Linked, for exceptions such as the PFD Distribution generic boxes) overrides it.
  Prefix = Category 2 code, else Category 1, else ITEM. Families tab: **Linker Role** column, a dropdown (family
  detail window too, which also now shows its Schedules instead of "None").
- The schedules file has an optional `"linker"` block (parameter, GUID, families with role, prefix, tag parameters
  with GUIDs); specs unchanged, version still 1.
- Add-in: `Shared/LinkerPlan.cs` (Revit-free rules: next ID per prefix, duplicates, orphans, values to copy),
  `src/Linker.cs` (reads elements, applies plans; Assign IDs, Link Elements, Sync Linked Elements on a new Linker
  panel), `src/LinkerWatcher.cs` (asks Sync Now / Later when a project opens). The check program prints the plan
  for a JSON list of elements, tested from `tests/test_revit_addin.py`.
- README: stray carriage return in the add-in build path fixed.

## 2026-11-11: Rename header groups in place
- One click on a header group's caption in the Schedule Builder opens an in-place box over it (Enter or
  clicking away saves, Escape cancels). `Schedule.rename_header_group(parameter_names, caption)`;
  `OverrideTable` gets `on_group_click`, `_group_at` and `group_bbox`. Section-made groups say to rename
  them in the section. Held until Apply like other Builder edits.

## 2026-11-11: Schedule Builder no longer flashes on column and family changes
- Add/Remove Parameter, Move Left/Right, Add/Remove Family, Add Section and parameter renames used to destroy
  and rebuild the whole Builder window (`reopen`), which flashed. They now call `refresh_columns`, which gives
  the same `OverrideTable` its new columns and rows (`set_columns`, one draw), keeping scroll and selection.
  `reopen` remains for schedule rename, Discard Changes and an empty schedule's first column.

## 2026-11-11: Sorting/Grouping
- Schedule Settings has a **Sorting/Grouping...** button (Itemize moved into it), opening a copy of Revit's
  Sorting/Grouping tab: Sort by + 3 Then by (column, Ascending/Descending, Header, Footer with Revit's four
  choices, Blank line), Grand totals (choice + custom title), Itemize every instance; OK / Cancel.
- Model mirrors Revit's API: `Schedule.sort_group_fields` (ScheduleSortGroupField: parameter, descending,
  show_header, show_footer, show_footer_title, show_footer_count, show_blank_line), `show_grand_total`,
  `show_grand_total_title`, `show_grand_total_count`, `grand_total_title`. Settings that don't apply are
  normalized to Revit's defaults (both sides) so they compare. Renames and removed columns carry through;
  sorting by a missing column is a validation error. Saved in JSON and as a `sorting` JSON column in the CSV.
- Revit: the schedules file and macro carry `sorting` (only when set, so unsorted specs and old last-sync
  records still match); the add-in clears and re-adds sort levels on all three schedules, sets grand totals,
  compares sorting in DdmMatches, and sends it for Review Revit Changes (new Sorting/Grouping row).
- Add-in project: compile items exclude `obj\**` and `bin\**` (an editor's Debug build broke the per-year build).

## 2026-11-11: Schedule Builder: Apply button, faster checks, fewer reopens
- The Builder holds its edits: the whole-database check (`validate_all`), main tabs and messages wait for
  **Apply**. **Discard Changes** restores a snapshot (`catalog.to_dict()` taken on open and on each Apply);
  **Close** with unapplied edits asks Apply / Discard Changes / Keep Editing. A reopen (columns, families,
  schedule rename) keeps the session. Closing the window any other way applies.
- Default Header and Default Column Width edits in the Parameter section redraw in place (no reopen).
- Speed: `get_dtype_row` is a dict lookup (was a pandas filter, ~60% of check time); `formula.tokenize` is
  cached and matches names by length, not by scanning every name; `Catalog.known_names()` returns a frozenset.
  Live DB (351 families, 113 schedules): full check 8.9 s -> 0.86 s; a Builder edit 9.5 s -> ~0.25 s
  (held), Apply ~0.8 s.

## 2026-11-10: Formula Builder from every formula cell; Formula in Use
- Bug: double-clicking a Default Formula on the Parameters tab opened a plain text box, not the Formula Builder.
  Every other formula entry (single click, paste, Schedule Builder, Family Details) already opened it.
- A Default Value set by a formula (Parameter, Family or Schedule level; Apply to All Families when every family
  uses one) shows "Formula in Use", grayed out and not editable. On the Parameters tab it's the text only (a
  Treeview can't gray out a single cell). A family using a formula no longer makes the Parameter Default Value bold.

## 2026-11-10: Schedule Builder widths typed again (drag parked)
- Took out dragging a column edge to set its width; widths are entered in the Column Width row as before, and
  columns are drawn with the usual 110 px minimum again. The drag code, its test and README text are kept in
  `chat/parked/schedule-builder-drag-column-width.patch` (`git apply` restores them).

## 2026-11-10: Families from the family folder; split header group fix
- Live DB: added the family folder's root families (ACC `X - SMART Workflow Templates\Project Files\Families`;
  skipped `in progress`, `_ss`, `Vendor` and `.0001` backups), read from each .rfa's PartAtom: 120 new families
  (category, name terms, 63 shared type parameters linked by GUID, 44 Family Default Values where every type
  agrees), 19 database families renamed to their file's name (EQUIP_AIR-TERM -> DUCT_AIR-TERM, AHU-SECT -> AHU,
  spelling fixes). 351 families now. `IPS_STD_Tag-Duct_System` has no category (Duct Tags isn't in the list).
- Bug: `Schedule.add_columns` could put new columns inside a header group, splitting it; the save then couldn't
  be loaded ("Header group parameters must be contiguous"). It happened to `_SPACES - Air Balance` (Transfer
  01-15 inside AIRFLOW REQUIREMENTS); repaired by widening that group. Columns added inside a group now join it.

## 2026-11-10: Two-way schedule sync in the add-in (branch `revit-addin`)
- Brought in the `revit-schedule-sync` work: `revit_sync.py` and Review Revit Changes (now `ddm_revit_sync.py`, a
  mixin); Send is in the shared routine (`SendSchedules`), and the macro's `SendSchedulesToDatabase` wraps it.
- Last sync per schedule: a second Extensible Storage schema (`DdmScheduleSynced`) on the tracking element maps
  schedule GUID to the spec last built or accepted; Send includes it; `schedule_differences` labels each change
  Revit changed or Both changed, and counts database-only changes.
- The ribbon's Design Data Manager button sends a snapshot marked for review and opens or wakes the app, which
  checks every 2 s and opens the review once per snapshot.
- `SyncWatcher`: the add-in watches the schedules file; after a Save, Revit asks Apply / Review / Later for the
  schedules changed only in the database; ones changed in both are left for the review; ones Revit already
  matches just move their last sync.
- Ribbon icons (`RibbonIcons.cs`, drawn in code at 16 and 32 px, no image files): a schedule table for Build
  Schedules, a database cylinder for Design Data Manager.
- Not yet verified in Revit.

## 2026-11-09: Revit add-in, first build (branch `revit-addin`)
- `revit-addin/`: a C# add-in with a Design Data ribbon tab (Build Schedules, Design Data Manager). Builds against
  Revit 2025 (.NET 10, read from RevitAPI.dll) with no warnings.
- The schedule routine moved out of the Python string into `revit-addin/Shared/ScheduleRoutine.cs` and
  `ScheduleData.cs`; the generated macro now wraps those files, so the add-in and the macro run the same code.
- Save writes `<database>.schedules.json` and records `schedule_data_path`; the app records `app_command` at
  startup, for the ribbon's button. Install Revit Add-in... installs per user for each Revit 2025+.
- Tests: install, manifest, settings, and a slow test that builds the add-in and reads a real schedules file with
  its own C# reader (`revit-addin/tests/ScheduleDataCheck`).

## 2026-11-09: Column widths from Revit, drag to resize
- `ExportScheduleWidths` in the generated macro: writes every non-DDM schedule's column widths (with shared
  parameter GUIDs) to `revit-widths/<project>.widths.json` next to the database. Builds against Revit 2025.
- `revit_widths.py`: reads the exports, finds each parameter's typical width, applies chosen ones.
- Parameters tab, Column Widths From Revit...: review with Accept checkboxes (`ddm_widths.py`).
- Schedule Builder: drag a column's right edge to set its width (1/16" snap); columns drawn at true width.
- The Sections tab is now Schedule Sections (user).

## 2026-11-09: Delete buttons, formula loops, data type warning, family categories
- Delete Parameters..., Delete Families..., Remove Parameters From Family... and Delete Schedules... on the
  main tabs, each asking first with what it affects (see README, Deleting).
- Formula loops: the Formula Builder refuses a formula that makes a loop, and family validation flags
  one (`find_formula_loop` in `revit_parameter_manager.py`). The live database has none.
- Changing a parameter's data type asks first, since it assigns a new GUID.
- Live database (user, 2026-11-09):
  - `HUM` on the steam humidifier's `IPS_TAG_EquipID_Abbrev` is now the family's Default Value, not a
    formula; the family also gets `IPS_TAG_EquipID_Seq_ALPH`, which its tag suffix formula uses and the
    other 9 families with that suffix have. No schedule is in error now.
  - `Basis Of Design` applied to all 92 schedules with Manufacturer and Model. No columns moved; 13 title
    or `HOUSING` captions no longer span the two columns, and 2 schedules lost separate `MANUF.`/`MODEL`
    captions to the section's.
  - Category 1 and 2 filled for every family from the master workbook (413 values, 54 codes including the
    Revit categories' 2D/3D), without renaming. The Family Name Builder now gives 229 of 231 current names;
    the other two, `IPS-US_EQUIP_BoD-Office_3D` and `IPS-US_EQUIP_BoD-Warehouse_3D`, lack the `AHU` of their
    Category 2.
  - Linked the High-confidence rows of `schedule-family-map.xlsx` (user): 102 new schedule-family links, 10
    already there; 51 of 113 schedules now have families. Skipped the 14 `_AHU Section (...)` rows (sections
    now, not schedules). No columns or statuses changed. Medium, Low and None rows wait on the user's review.
  - Families tab: a read-only Schedules column lists the schedules each family is on.
  - Every `database.before-*` backup in `ddm-data` (24 files, 2026-11-03 to 11-09) deleted at the user's
    request; the backups named in this changelog no longer exist (OneDrive's recycle bin may still have them).

## 2026-11-09: Live database parameter cleanup
- Deleted unused duplicates `IPS_EQUIP_Air_Capacity_Max_CFM` / `_Min_CFM` (kept `CapacityMax`/`CapacityMin`).
- Merged `IPS_COIL_Htg_MaxPD_FT_WC`/`_IN_WC` into `IPS_COIL_Htg_PDMax_*` (Text; headers as the cooling
  coil's); schedules and sections keep their column places.
- Renamed, GUIDs kept: `*_Load_SidePD_*`/`*_LoadSidePD_*` -> `*_LoadSide_PD_*`, `IPS_COIL_Htg_SourceSidePD_FT_WC`
  -> `_SourceSide_PD_`, `IPS_HX_EA_PD_Max_IN_WC` -> `IPS_HX_EA_PDMax_IN_WC`, `IPS_FILTER_PD_DirtyMax_IN_WC`
  -> `IPS_FILTER_PDDirtyMax_IN_WC`. Name Builder terms set to match.
- Backups in `ddm-data`: `database.before-capacity-dedupe`, `.before-dedupe-merge`, `.before-pd-renames`.

## 2026-11-09: Schedule Builder tools and RF Tools exports
- Ungroup Selected Headers in the Schedule Builder; the header group buttons sit above the table
  in the Schedule Builder and section windows, and both windows open wide enough for every button.
- Schedule Builder, family and section tables: the label columns and header rows are frozen while scrolling.
- Scrolling and copy/paste (user, 2026-11-09): one app-wide mouse-wheel handler scrolls the canvas
  under the pointer (grids, checkbox lists; Shift for sideways); Ctrl+C/Ctrl+V and a right-click menu
  in the grids and main tables (`ddm_clipboard.py`); pasting into an empty box no longer pastes into
  its gray hint, which had made the paste save nothing.
- Formula Builder (first pass, user, 2026-11-09): opens wherever a formula is entered, checks as
  you type with `Catalog.formula_issues`, and only saves a valid formula. Lists parameters (the
  family's own in a family row) and functions to insert. `ROUNDUP`/`ROUNDDOWN` added to the known
  functions. Of the live database's 68 formulas, only `HUM` on the steam humidifier's
  `IPS_TAG_EquipID_Abbrev` fails it.
- Schedule Builder and section windows open tall enough for their buttons (capped to the screen),
  with Close and the button row laid out first; fixes the width fit, which read Tk's 1x1 size
  before the window showed and could open it far too short.
- Duplicate Schedule... on the Schedules tab: a full copy with its own GUID, right after the original.
- Save writes two RF Tools files: `.rfps` (one template per family) and `_schedules.rfps` (one
  template per schedule, with each parameter's own settings). Combined parameters are left out.
- RF Tools exports fixed: values are written as they are (CSV quoting had wrapped formulas in quotes
  and doubled theirs, breaking `IPS__PHASE_Classification`), and Group Under is RF Tools' code, the
  Revit 2025 GroupTypeId name in capitals (`Mechanical - Flow` -> `MECHANICALAIRFLOW`,
  `Dimensions` -> `GEOMETRY`). Codes inferred from the user's example and RevitAPI.xml; not yet
  checked against a file RF Tools made.

## 2026-11-09: Section window like the Schedule Builder, with header groups
- Sections hold header groups besides the one over all columns, nested inside it; saved in JSON and CSV.
- The section window shows the Schedule Builder's grid (Group Level rows, headers, Hidden Column, an
  Included From row, the parameters' defaults) with Group Selected Headers and Ungroup Selected Headers.
- Test copy: the AHU sections got back 77 header groups from their old schedules, such as `MOTOR DATA`
  inside `SUPPLY FAN`; 5 old title groups that the new caption replaces were left out.

## 2026-11-09: Combined parameters
- A combined parameter is one schedule column joining several parameters, as Revit's combined
  parameters do (`ScheduleDefinition.InsertCombinedParameterField`). It's a column only: no family
  holds it and it isn't in the shared parameter file.
- Combined Parameters tab and window (name, header, width, parts with prefix, suffix and separator);
  Add Parameter... in the Schedule Builder and in sections offers them; the Schedule Builder shows the
  pattern and each family's resulting value. Saved in the JSON (format 4) and the CSV (`combined_param`).
- The macro builds combined columns; it compiles against Revit 2025. Not yet run in Revit.
- Test copy: `TAG` (terms 1 to 5, `-` before terms 2 and 4) is first in `Equipment Tag` and on the 100
  schedules with all five terms, just before their tag columns.

## 2026-11-06: Schedule sections
- A section is a standard block of columns that schedules link to; changing it changes them all.
- A section can include other sections: `Pump` includes `Electric Motor`, which includes `Electrical
  Data`. A change flows up through every level, and the outermost caption wins.
- Sections tab, section window with a schedule picker, a side by side preview with an accept check for
  each schedule, and Add Section... in the Schedule Builder.
- Catalog format 4; version 3 files still load, but an older app refuses version 4.
- The macro generator didn't change. On the real database its output is identical to `dev`'s, and
  applying the twelve starting sections in memory left no schedule in error and all 5,770 columns in place.
- `Fan` and `Basis Of Design` added to the starting sections in the test copy, after reviewing the user's
  equipment-inventory reference code. No app code changed.
- `Mechanical Equipment` section in the test copy (user, 2026-11-08), from the `_ALL MECH EQUIP FAMILIES`
  schedule's columns: `Equipment Tag`, `IPS_EQUIP_Area_Served`, `Revit Admin`. The schedule stays.
- The 18 `_AHU Section (...)` schedules became sections named `AHU ...` in the test copy and were deleted
  there (user, 2026-11-08). Each holds the schedule's own columns, without the tag and admin ones.

## 2026-11-06: Schedule Builder
- The schedule window is now titled Schedule Builder.
- Column Width (in) row in the Schedule section (this schedule's override; gray when inherited) and
  Default Column Width (in) in the Parameter section (the parameter's own, for every schedule).

## 2026-11-05: Shared table view template
- `table_view.py`: `DEFAULT_TABLE_VIEW` holds the settings for all tables. Bigger heading font,
  click a header to sort (ascending, descending, back to the table's order), columns fitted to their
  longest entry with a cap when a database loads, and dragging an edge changes that column only.
- The schedule window's grid takes the heading font only.
- Headings leave more room: with under about 20 px spare, Tk draws only a heading's first line.

## 2026-11-05: Create GitHub Ticket button
- On the main toolbar. Opens the repo's new issue page with the app version filled in.

## 2026-11-05: Schedules tracked within a Revit project
- `Schedule.guid`: stable through renames, saved in JSON and CSV (`schedule_guid`).
- The macro keeps `GUID|role` to `UniqueId` in Extensible Storage on a `DataStorage` element, and
  matches untracked schedules by name. A changed name prompts: Use Database Name, Keep Revit Name,
  Leave Unchanged, Create New Schedule, with Do the Same for the Rest. Compiled against the Revit
  API; not yet run in Revit.

## 2026-11-05: Parameter Name Builder matches the Family Name Builder
- Use, Prefix, Suffix and Order per term, in a shared `param_name_format` (JSON; like the family
  format, not in CSV). Both windows draw their terms with `_build_name_terms_table`.
- New term Company Code (`IPS`), which was fixed text. A Clarifier with no Descriptor becomes the
  Descriptor (121 parameters); this happens on load, and every name still builds the same.

## 2026-11-05: Parameter Name Builder
- The master workbook's Parameter Name Editor as five terms on `Param`: `IPS_` + Parent Category
  `_` Child Category `_` Descriptor + Clarifier `_` Units (`build_param_name`). Saved in JSON
  (`name_terms`, version unchanged) and CSV; Import Excel reads them.
- One click on a Name on the Parameters tab opens the builder; **Add Parameter...** opens it to add
  a parameter. Dropdowns for Parent Category, Child Category and Units; 30 character warning.
- Recorded the terms in the working database (`excel_import.read_name_terms`, one-time): 1,242
  from the workbook, and the user confirmed the guesses for the 3 parameters it doesn't have. Names
  and GUIDs unchanged, checked by comparing the saved JSON and CSV with the old data; backups are
  `database.before-name-terms.ddm.*` in `ddm-data`.
- Renamed `IPS_SPACE_AirReq_DuctLeak _PRCNT` to `IPS_SPACE_AirReq_DuctLeak_PRCNT` (stray space),
  keeping its GUID; Import Excel corrects it too (`PARAMETER_RENAMES`). Backups are
  `database.before-ductleak-fix.ddm.*`. The `.txt`, `.rfps` and `.cs` in `ddm-data` still have the
  old name until the next Save in the GUI.

## 2026-11-05: Plan consolidated; heading test fixed
- Copied the claude.ai plan's open items into `plan.md`, checked against the code. `plan.md` is now
  the only plan.
- `test_main_tab_table_headings_wrap_after_column_resize` fixed; the app was right. Bottom padding
  has to grow for wrapped headings (at 2 px the first row sits under a 5-line heading), and the
  test's 800 px window squeezed the third of its stacked tables.

## 2026-11-05: Repo off OneDrive; database folder setting
- `config/app_paths.py`: `USER_SETTINGS_PATH` moved here; `DATA_DIR` follows the user's
  `database_folder` setting when set. The repo moved to `C:\Users\glove\gits`, the database to
  OneDrive `_PARAMETERS\ddm-data`.

## 2026-11-04: Schedule window: one-click editing, bold used values, Add All Parameters
- `OverrideTable(edit_on_click=True)` in the schedule window: one click edits any editable cell
  (a Name click also selects the column); every value cell is white.
- A family's Default Formula / Group Under are editable from a schedule (set the family's own).
- Bold marks the value the schedule uses (`_value_source`: schedule / family / parameter).
- "Add All Parameters" button under each family name (while it lacks a column); section label
  column is 150 px.

## 2026-11-04: Default terms in labels
- Parameters tab: Default Header, Default Column Width (in), Default Group Under, Default Formula,
  Instance or Type (shown and edited as Instance / Type; `parse_bool` also reads instance / type).
- Override table rows: Default Formula, Default Group Under (label column 140 px).

## 2026-11-04: Unsaved changes warning
- Close, Load and Import Excel... offer Save / Discard / Cancel when the catalog differs from the
  last load or save (a JSON snapshot of `Catalog.to_dict()`; ~20 ms on the master database).
  Closing mid-build waits for the macro build to finish.

## 2026-11-04: Families: Category 1/2, category codes, Family Name Builder
- New Families columns before Description: Category Code, Category 1, Category 1 Code,
  Category 2, Category 2 Code. Category 1/2 are Add New... lists with unique codes; Category Code
  is per Revit category (2D / 3D / blank, shared). `CODE_KINDS` / `CODED_KINDS` / `CODE_LABELS`.
- Family Name Builder (one click on a Name): terms with Use / Prefix / Suffix / order, shared
  `Catalog.family_name_format`; prefixes act as separators (none on the first term). Rename This
  Family, Rename All Families to Match (skips blank and clashing names). No family double-click.
- Excel import reads Family Category 1/2 (+ famCat1 / FamCat2 code tables) and derives each Revit
  category's code from its families' Revit View (one view: its code; mixed: blank). Applied to
  `data/database.ddm.json` (backup `database.before-family-naming.ddm.json`); 229 of 231 imported
  names match the default format (2 workbook names lack their AHU term).

## 2026-11-04: Schedule macro asks what to build
- Save writes the CSV, `.rfps` and shared parameters first, then the macro; the module build runs
  on a background thread (Tk polled with `after`), and a save made mid-build is queued.
- Schedule window: Parameter section cells edit the parameter itself (name with GUID prompt,
  Default Header, Default Value, Formula, Group Under, Instance or Type).
- Schedule window: Default Header row in the Parameter section (the parameter's header text; gray
  when it's just the name).
- `CreateSchedulesFromDatabase` opens a Windows Forms dialog: Rebuild All Schedules or Rebuild
  Selected Schedules (searchable checklist, Select All / Clear, ✓ for schedules already in the
  project) and Override Existing Schedules With the Same Name (on by default; off leaves
  existing Revit schedules alone and lists them in the summary).
- `build_module` turns on `<UseWindowsForms>` in the module's .csproj once (removing the
  System.Windows.Forms / System.Drawing global usings so `View` etc. don't clash), with `.bak`.
  The macro uses `WinForms` / `Drawing` aliases. Compile test covers it against the Revit API.

## 2026-11-04: Search, schedule families, header groups from merged cells
- Search box on each main tab (every word must match, any column). Rows keep their position in
  the full table as their Treeview ID, so edits and windows reach the right item while filtered.
- Schedule window: Add Parameter..., Remove Parameter, Add Family..., Remove Family under the
  table. Column headers and parameter Name cells select columns; family labels select families
  (Ctrl/Shift). Pickers are searchable and multi-select; new columns go after the selected one.
  Model: `Schedule.add_columns(names, after=)` / `remove_columns(names)`.
- The schedule window's title is the schedule's name, editable (rename reopens the window).
- The All Families section is now titled Apply to All Families, and has Formula and Group Under rows too. They set each family's Family Default
  (Revit keeps them in the family, so every schedule the family is in sees it); Default Value
  still sets each family's Schedule Default Value.
- Instance or Type row (Instance/Type drop-down) under Parameter, Apply to All Families and each
  family; in a schedule it sets the family's own (family-level) setting. The `.rfps` export now
  uses each family's own Instance or Type, Default Value, Formula and Group Under (it used the
  parameter's before), and CSV link rows carry the family's overrides (they were lost before).
- ◀ Move Left / Move Right ▶ reorder the selected columns (`Schedule.move_columns`; refuses to
  split a header group). The schedule window reopens in place: same size, scroll and selection.
- Excel import: a merged caption spans its merged cells (borders inside merges had cut 103 spans
  short or let them run on); plain (not bold) text among the captions is a note, not a group.
  Applied to `data/database.ddm.json` (header groups only; 17 schedules; 698 groups); the prior
  copy is `data/database.before-header-groups.ddm.json`.

## 2026-11-03: Revit macro install and build work on any machine
- `revit_macro_module.py`: finds every Revit 2025+ application macro module under
  `%ProgramData%\Autodesk\Revit\Macros`, reads its namespace, remembers each user's choice in
  `%APPDATA%\DesignDataManager\settings.json`, and builds it. CS1705 (module's .NET older than
  Revit's API) retargets the .csproj (keeping `.csproj.bak`) and rebuilds; a missing SDK is
  explained with the download link.
- The macro is generated in the chosen module's namespace (no more hard-coded GLoveMacros). One
  module: used automatically. Several: Save asks once; **Revit Macro Settings** changes it. None:
  Messages says how to create one.
- Tested the retarget against a real .NET 8 copy of GLoveMacros (CS1705 -> net10 -> builds).

## 2026-11-03: Workbook mistakes corrected on import
- 35 corrections in `excel_import.py` (see `chat/workbook-fixes.md`): 16 stray
  `IPS_SPACE_AirReq_Recirc` columns, 10 columns naming nonexistent parameters, 3 new parameters,
  the `IPS_ROOM_Transfer` formula, the `IPS-US_CTRL` placeholder family. Export leftover columns
  (Name/NAME/Column1) are skipped quietly. Parameters defined from schedule rows get stable GUIDs.
- Formula checker: Revit lengths (`0' 0 1/16"`) are numbers; Revit's built-in `Length` is known.
- Re-imported and saved: 1245 parameters, 231 families, 5768 columns; no formula errors left.

## 2026-11-03: 0.1.0 Beta standalone .exe
- `build_exe.py` (PyInstaller, one file, windowed): bundles the master database as
  `master.ddm.json`, opened on first launch; working data goes to `data/` next to the .exe
  (`config/app_paths.py`: FROZEN, BUNDLE_DIR, STARTER_DATABASE_PATH, APP_VERSION).
- Built from a pip venv in `%LOCALAPPDATA%\ddm-build\venv` (conda's MKL numpy made a 231 MB,
  26 s-startup .exe; pip's gives 37 MB, ~10 s). The build puts the conda `Libraryin` on PATH
  so Tcl/Tk and libffi DLLs get bundled.
- Window title shows the version; first launch says where Save will keep the database.

## 2026-11-03: Excel master workbook import
- `excel_import.py` + **Import Excel...** button: Parameters sheet, Families sheet (codes from
  the abbreviations) and every schedule sheet after Backstage (columns, stacked headings, header
  groups from caption spans, "Hidden ..." columns, itemize, view template; filters blank).
- Schedules can stand alone: with chosen columns, a schedule's parameters can come from the
  catalog without families. CSV gains `schedule_column` records that keep column order (CSV
  loads no longer sort columns).
- A family with no parameters is a Warning, not an Error.
- Imported the real workbook (1242 parameters, 232 families, 130 schedules / 5757 columns,
  2279 hidden, 710 header groups, 40 report lines) into `data/database.ddm.json`; the demo-based
  database was kept as `data/database.before-import.*`. The macro for all 130 schedules builds.

## 2026-11-03: Save builds the macro module
- After installing the macro, Save runs `dotnet build` in the GLoveMacros module
  (`build_macro_module`) and lists the build's errors, warnings and a summary in Messages, so
  Macro Manager shows the new macro without opening VS Code. A failed build also pops up a
  "Macro Build Failed" error listing up to 10 of its errors.

## 2026-11-03: Schedule settings: filter, itemize, view template
- `Schedule.filter_value` (blank means the schedule's name) overrides `IPS_GROUP_Schedule_Name`
  for every family in the schedule (`resolved_family_params`) and is what the macro filters on.
- `Schedule.itemize` (default true) sets Revit's "Itemize every instance".
- `Schedule.view_template`: a Revit schedule view template name, applied to all three Revit
  schedules after they're built (the macro clears it first so it can rebuild fields).
- Schedule window: Schedule Settings box above the table. Saved in JSON and as CSV columns
  `schedule_filter`, `itemize`, `view_template` on schedule entry rows.

## 2026-11-03: Revit schedule macro working (top priority)
- Fixed the compile error that stopped every generated macro building (`SchedulableField.GetName`
  needs the document). A test now builds the macro against the installed Revit 2025 API.
- Each database schedule makes `3D - {name}` (multi-category), `{name} - Working` and `{name}`
  (Detail Items), filtered on `IPS_GROUP_Schedule_Name`; re-running updates them. Header groups
  are applied; missing parameters are reported instead of failing the schedule.
- Hidden columns: `Schedule.hidden_field_names`, a "Hidden Column" row of checkboxes under the
  column headers in the schedule window (one click toggles), also in the column settings
  dialog; saved in JSON and the CSV `hidden` column.
- Save installs `CreateSchedulesFromDatabase.cs` in the GLoveMacros module and removes older
  generated copies. Tests redirect the module folder (`tests/conftest.py`).

## 2026-11-02: Client and country dropdowns and codes
- Client and Country are dropdowns (main Families list and family window) with "Add New...",
  which asks for a name and code.
- New Client Code and Country Code columns. Codes live on the catalog (`Catalog.codes`, one per
  client/country, unique per kind); `Fam.client_code` / `country_code` look them up. Editing a code
  on one family changes it for all families with that client/country.
- Saved in JSON as `clients` / `countries` (format stays version 3; older files load with no
  codes) and in the CSV as family-row columns. Conflicting codes in a CSV are reported on load.

## 2026-11-02: Override Rules info button
- Family window, schedule window and the "where else" override prompt have an
  "ⓘ Override Rules" button that opens a read-only explanation of the override logic
  (`OVERRIDE_RULES` in `ddm_gui.py`). README has a matching "Overriding Default Values" section;
  keep the two in step.

## 2026-11-01: GUI on the catalog, override prompt (branch `gui-on-catalog`)
- Model: schedules pick their columns (`field_names`) and hold per-family value overrides that
  apply in that schedule only; `Catalog.apply_override` / `resolved_value`. Catalog format version 3 (version 2 still loads).
- `ddm_gui.py` holds a `Catalog`; its tables are views and edits go through the model. Saves are
  JSON (`data/database.ddm.json`) plus readable CSV and Revit exports; CSV and older `.ddm.pkl`
  files still load.
- New `ddm_tables.py`: catalog <-> tables, with load problems fixed or skipped and reported.
- Family and schedule detail windows list parameter values; double-click to override. The
  override dialog offers a multi-select of the connected families (from a schedule) or schedules
  (from a family) plus a checkbox to make it the parameter's default.
- Demo database fixed: nine parameters it linked were never defined, and its override values sat
  in the `caption` column so they never loaded.
- Stray labels the family window used to add to the main window are gone.
- Family and schedule windows show one override table each (user's mockup): header groups and
  column headers, Parameter block, one block per family, for Default Value, Formula and Group
  Under. Formula and Group Under are family-level only; schedules show them read-only. Family
  formula overrides are now validated and follow renames.
- Table cells are edited in place (no value pop-up). A family missing a schedule column shows an
  "Add Parameter to Family" button there.
- Schedule table All Families row sets every family's Schedule Default Value at once.
- Main Families and Parameters lists: one click edits the cell in place (Enter or clicking away
  saves, Escape cancels; dropdown columns open a dropdown); a double-click opens the family window
  (Families) or the edit pop-up (Parameters).

## 2026-11-01: Housekeeping
- GUI default save moved from the tracked fixture `data/test_data/test_data.ddm.pkl` to untracked
  `data/database.ddm.pkl`, so saving no longer rewrites test fixtures (the save also writes CSV,
  `.cs`, `.rfps` and `.txt` siblings).
- `.gitattributes` added (`* text=auto`; `.pkl` and the UTF-16 shared-parameter fixture binary).
- All tests moved into `tests/` (`ddm_gui_test.py` is now `tests/test_ddm_gui.py`); `pytest.ini`
  removed, config lives in `pyproject.toml`.
- README: correct conda env name, list the export modules, `tests/`, `data/` and `chat/`.
- `parameter_model_overview.md`: GUI section covers stored GUIDs and rename reference updates.
- Second machine's git identity set to gmclove (repo-local).

## 2026-11-01: AI notes moved to `chat/` folder
- `chat.md` split into `chat/handoff.md`, `plan.md`, `decisions.md` and this changelog, with a
  README explaining how to use them. The plan moved here because the second machine can't open
  the claude.ai plan doc.

## 2026-11-01: Second machine synced
- Local `dev` and `main` fast-forwarded to origin; `dev` and `main` identical at `c927e03`.
  112 tests pass, 1 known failure.

## 2026-11-01: Rename updates every reference (`af1b348`)
- Renaming a parameter in `ddm_gui.py` rewrites the old name in family links, schedule entries,
  schedule header groups and formulas. Header text at its default follows; custom header text is
  kept. Renaming onto a name that's already in use is blocked.

## 2026-11-01: Stored parameter GUIDs and rename prompt (`877a149`)
- `guid` column on parameters, saved with the data and read-only in the GUI. Blank GUIDs default
  to the name-based GUID exports already used.
- Shared-parameter and RF Tools exporters use the stored GUID.
- Rename asks: new GUID (default), keep current GUID, or cancel.

## 2026-11-01: `catalog-model` merged into `dev` (`5a131e9`, merged in `31e7a19`)
- Formula tokenizer and syntax checks (`formula.py`).
- `Catalog` object replaces the global registries; `FamType` no longer adds the common
  `IPS_GROUP_*` params twice.
- JSON `Catalog.save` / `load`; pickle-based state and `picklePath.py` removed.

## 2026-11-01: `foundation-cleanup` merged into `dev` (`687c571`)
- Combined the foundation cleanup (`formula.py`, `rename(keep_guid=...)`, GUID warning,
  `pyproject.toml`, `tests/test_model.py`, rename to `revit_parameter_manager.py`) with the second
  machine's rework (`ddm_gui.py` replacing `parameter_catalog_gui.py`, Revit export tools,
  `config/*_definitions.py`, schedule header groups and column widths).

## 2026-09-22: Initial parameter catalog project (`bffb7f1`)
