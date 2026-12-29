# Decisions

Design decisions and the reasons for them. Append new ones; if one is reversed, mark it
superseded rather than deleting it.

## Design criteria
Standing rules that every design has to meet. Check new work against them.
- **Stay away from project parameters as much as possible** (user, 2026-11-06). Parameters belong in
  families, for two reasons:
  - **Control of formulas:** the database has to stay in control of each parameter's formula.
  - **A usable Properties palette:** a project parameter shows on every family in its categories.
    Enough of them crowd the palette of all families until it's a useless interface.

  So the macro doesn't bind shared parameters to the project, even behind an option. A column that
  can't be scheduled because a parameter is missing is reported, and the fix is to add that parameter
  to the families that need it. Anything that would add a project parameter needs the user's approval
  first, for that specific case.

## Revit add-in (user, 2026-11-09)
- **A compiled C# add-in plus the existing desktop app** (user), not a WPF rewrite or pyRevit. First scope: Build
  Schedules (user). Revit 2025+, per-user install from the app (user). Its own branch, `revit-addin` (user).
- **The add-in reads `<database>.schedules.json`, made by `schedule_specs`** (my call): sections, combined parameters
  and overrides are resolved in Python once, not again in C#.
- **One copy of the routine** (my call): it lives in `revit-addin/Shared/*.cs`; the macro generator copies those files
  into the macro, instead of keeping the C# in a Python string. The macro stays until the add-in is verified.
- **Same Extensible Storage schema as the macro** (my call), so the add-in updates the schedules the macro made.
- **The .NET version comes from RevitAPI.dll** (my call): Revit 2025.5's API targets .NET 10, so the add-in does too.
- **Two-way sync remembers the last sync per schedule** (user, 2026-11-10): each change is labelled Revit changed,
  Database changed or Both changed; only Both changed asks to choose.
- **A save in the app makes Revit ask before applying** (user): Apply / Review / Later; the model never changes
  without a click.
- **Families: read them into the database and push the database into them** (user); reloading into projects, with
  an option to delete old parameters, is future development (user). Schedules sync first (user).

## Column widths from Revit (user, 2026-11-09)
- **Accepting a typical width changes the parameter's Default Column Width** (user): schedules without their
  own width follow it; existing schedule widths stay, except ones equal to the new default, which are cleared.
- **Only schedules the app didn't build count** (user): the macro's `3D - X`, `X - Working` and `X` echo the
  database. Found by the tracking record, with the names as a fallback. Hidden columns don't count.
- **Typical = the most common width among adjusted columns** (user): columns at Revit's width for a new field
  are left out. That width is assumed 1" (`REVIT_DEFAULT_COLUMN_WIDTH_IN`); check it on the first real export.
  Ties go to the wider width (my call). Widths compare in 1/16" steps (my call).
- **Columns match by shared parameter GUID first, then name** (my call), so renamed parameters with kept GUIDs count.
- **Nothing starts selected in the review** (my call, as in the sync review).
- **Dragging a column edge sets this schedule's width, snapped to 1/16"** (user); back at the parameter's width
  it clears the override. Dragging only works in the Schedule Builder, where columns are now drawn at their
  true width (no 1.5" minimum; at least 1/4") so the drag shows what it sets (my call).
  **Reversed 2026-11-10 (user):** drag taken out, widths are typed in the Column Width row again; the drag
  work is kept as `chat/parked/schedule-builder-drag-column-width.patch` for possible later use.

## Schedule sections
- **A section is a catalog definition that schedules link to, not a copy** (user asked for a data
  structure; link is my call): the 130 imported schedules show copies drift, e.g. `MOTOR DATA` has 18
  variants across 22 uses.
- **Schedules keep their resolved columns, header groups and hidden columns** (my call). A section writes
  into them, so the macro, CSV and sync read what they always read.
- **One section per standard, and a schedule can leave columns out** (my call), instead of a variant
  for each combination. Removing a section's column from a schedule records it as excluded.
- **The section owns order, caption and which columns are hidden; parameters own headers and widths; a
  schedule can still override a header** (my call). A local header stays until the preview's check clears it.
- **A parameter can be in only one section per schedule** (my call), because Revit can't repeat a column.
- **Sections can include other sections** (user, 2026-11-06): electrical data -> electric motor -> pump.
  Members are parameters or sections, so a change to `Electrical Data` flows up without repeating it.
  Includes rather than single-parent inheritance (my call), so `Pump` could also include `Vibration
  Isolation`. Loops, and a column listed twice through includes, are refused.
- **The outermost caption wins** (my call): a section with a caption covers everything inside it, and one
  without leaves its included sections' captions showing. That gives today's Pump layout: `MOTOR DATA` over
  the motor and electrical columns, and the pump's own columns ungrouped.
- **A schedule links to its top section only** (my call). Applying a section takes over any section inside
  it that the schedule already uses. A schedule reaching a section through another can't be unticked in that
  section's window; change it on the section it uses.
- **Deleting an included section lists its columns directly in the sections including it** (my call), so
  their schedules keep the same columns.
- **No separate equipment type list** (user, 2026-11-06): whether a schedule is electrical or motor-driven
  follows from the sections it uses.
- **Prefixes are future development** (user, 2026-11-06), see [plan.md](plan.md).
- **Took ideas, not code, from the user's equipment-inventory reference** (user approved, 2026-11-06). Its
  components are what includes already do. Taken: `Fan` beside `Pump` under `Electric Motor`, `Basis Of
  Design` from `Manuf`, and one component in two roles as the design for prefixes. Skipped: the class tree as
  a type list (decided against above); `serial`, `status`, `qty` and `aka`, which describe one real unit, while
  this app defines schedules and values live in Revit (no schedule has a serial or status column); `Glycol`
  (no such columns). `abbrev` as a default per schedule is left for the user to raise.
- **`Mechanical Equipment` section from `_ALL MECH EQUIP FAMILIES`** (user, 2026-11-08). It includes
  `Equipment Tag` and `Revit Admin` rather than listing their columns again (my call). Its tag columns are
  hidden, as `Equipment Tag` hides them on most schedules; the schedule shows them. The user first had the
  schedule deleted, then kept it as a schedule too, as with `_MECH EQUIP - Elect Connections`, which is
  made of sections too but stays a schedule.
- **A section's header groups sit inside its caption; the outermost caption still wins over included
  sections** (my call, 2026-11-09). A section's own groups always show; an included section's show only
  when the section including it has no caption, as before. Groups nest or stay apart, never overlap or
  repeat the same columns, since Revit can't build that.
- **Ungroup removes the innermost group around the selected headers** (my call); grouping every column
  sets the caption instead of adding a group.
- **In the section window, a column from an included section is hidden or grouped in that section**
  (my call): the window says where.
- **Combined parameters are columns, not parameters** (my call, 2026-11-09): kept in their own list
  so they never reach families, the shared parameter file or the RFPS export, but a schedule lists one
  by name like any column, so order, hiding, header groups, widths and sections work unchanged. One name
  space: a combined parameter can't share a name with a parameter.
- **A schedule with all of a combined parameter's parts has it by default** (my call), for Only Add
  Columns a Schedule Already Has when adding a section.
- **Deleting a part parameter drops that part** (my call); with no parts left it shows an error rather
  than disappearing from schedules.
- **The preview of a combined value leaves out an empty part with its prefix** (my call, unverified):
  check against Revit.
- **TAG goes just before a schedule's tag columns, and first in `Equipment Tag`** (my call, 2026-11-09);
  the user asked for terms 1 to 5 with a `-` before 2 and 4.
- **`_AHU Section (...)` schedules are sections only** (user, 2026-11-08): each became an `AHU ...`
  section and the schedule was deleted, in the test copy. The tag and admin columns stay out, since
  `Equipment Tag` and `Revit Admin` hold them and a column can be in only one section of a schedule (my
  call). Each has a header group like `COOLING COIL` and `PRE-COOLING COIL` (user), using wording already
  on the user's schedules where there was one, such as `SUPPLY FAN` and `HEATING COIL` (my call). Header
  groups inside the old schedules aren't kept (such as `MOTOR DATA` on the fans and `SUMMER`, `WINTER` on
  energy recovery), since a section has one header group and the outer one wins. No families were linked. The live database still has the schedules.
- **A fan with its own `IPS_FAN_HP` doesn't use `Fan`** (my call): it's one part of something larger, such as
  a boiler or cooling tower, and the `IPS_EQUIP_Elec_*` columns there describe the whole unit.
- **Not accepting an edit to a section stops that schedule using it, keeping its columns** (my call):
  a schedule can't stay linked and differ.
- **Preview adds only columns a schedule already has by default** (my call), so adopting a section
  doesn't add empty columns. A schedule with none of them gets them all.
- **The starting sections went in a separate file, not the live database** (my call, a change from the
  approved plan): format 4 would stop any copy of the app without this work opening the database.

- **A section comes whole** (user, 2026-12-23; branch `complete-sections`). A schedule using a section has
  all of its columns and hides the ones it doesn't want; nothing is left out (`use['excluded']` stays empty,
  kept so older apps read the file). Recommended choices taken: columns brought back from older databases
  come back hidden (`Catalog.complete_section_blocks`, on load); columns a schedule gains from a section it
  partly has start hidden (`plan_section(gained_hidden=True)`; a schedule new to the section takes the
  section's hidden columns); Remove Parameter on a section column asks Hide in This Schedule or Remove From
  Section. A section column removed by any other route (Revit sync, `remove_columns`) comes back hidden with
  its settings; removing all of a section's columns at once ends the use. Moves inside a section from a
  schedule pass the next column that schedule shows. This replaces "One section per standard, and a schedule
  can leave columns out" and "Preview adds only columns a schedule already has" above.
- **Who owns what: sections and schedules** (user, 2026-12-23; also in the app's Override Rules). The section owns
  its columns, their order, its caption and header groups, its column headers, and which new columns start
  hidden. The schedule owns where the section sits, which section columns it shows or hides, its own headers,
  widths, unit formats and captions. Revit changes stay in the schedule (a removed column is hidden; a header,
  width, hidden setting or caption becomes the schedule's own; a column added inside a section goes after it),
  except an order change inside a section: keeping Revit's changes the section for every schedule using it.
- **A section moves as one** (user, 2026-12-23). Move Left/Right with any of a section's columns selected moves the
  whole section past the next unit: another section, a header group of the schedule's own, or one column
  (`Schedule.column_units`, `move_sections`). Part of one section selected asks: Move Whole Section, or Move
  Inside Section (every schedule). The Schedule Builder shows a Section row (one band per section the schedule
  links to; sections inside it are listed on hover).

- **A Type parameter's value is the family's, for now** (user, 2026-12-28). A schedule can't give a Type parameter a
  value of its own: it goes to the family (one value per family), so the RF Tools export takes it. Interim: family
  types are planned for the database (see plan.md), and this may have to be undone when each type holds its own
  values.

- **The add-in keeps the schedule name on elements right** (user, 2026-12-28). Before building, it moves elements
  to a schedule's new filter value (from the last-synced spec's `filter_value`), clears database schedule names
  from linked Detail Items (not 3D model elements, which the "3D - name" schedules list, and not a linked family
  that's itself on a schedule), and fills blanks for families on exactly one schedule (`family_schedules` in the
  schedules file, outside the specs). The schedule name is never a Linker tag parameter. Interim until the
  multi-line `IPS_LINKER_ScheduleFilter` rework (plan.md).

- **Revit doesn't ask after every save** (user, 2026-12-29). Sync with Revit is the one place updates go from:
  its toolbar button counts the schedules that differ from Revit's latest send, and Save and Update Revit asks once
  in Revit. The add-in skips its after-save check unless a Sync request waits or `revit_ask_after_save` is on
  (settings.json; the switch at the top of Sync with Revit, off by default) while the new flow is tried.

## Model
- **Model objects are the source of truth; the GUI should be a view on them.** The `Catalog`
  object owns params, families and schedules (no more class-level `_instances` registries).
- **Versioned JSON replaces pickle for saves** (`Catalog.save` / `Catalog.load`).
- **Client and country codes belong to the client/country, not the family** (2026-11-02). The
  catalog keeps one code per name; families look it up. Codes must be unique per kind. Countries
  aren't pre-seeded with an ISO list; the dropdown lists what's in the database plus "Add New...".

## Overrides
- **Overriding a value offers the connected places and the parameter default** (user decision,
  2026-11-01). The levels are parameter default value, family override (`Fam.overrides`) and
  schedule override for one family (`Schedule.family_overrides`); the most specific wins.
  - Override in a schedule: a multi-select list of the other families in that schedule that show
    the parameter; picked ones get the same override in that schedule.
  - Override in a family: a multi-select list of the schedules that family is in; picked ones get
    the value as their schedule override (replacing any value set there, which would otherwise
    hide the family value).
  - Both: a checkbox to also make it the parameter's default value.
  - Nothing picked by default; Cancel changes nothing; clearing works the same way. Wording lives
    in `DDMGUI._override_questions`.
- **What can be overridden where** (user decision, 2026-11-01): Value at all three levels;
  Formula and Group Under at Parameter and Family level only. In Revit they belong to the
  family, so a schedule shows them read-only (`Schedule.FAMILY_OVERRIDABLE_ATTRIBUTES`).
  Formula and Group Under overrides offer only the Parameter checkbox (schedules can't hold them).
- **Override windows are one table each** (`OverrideTable`), from the user's mockup: columns are
  parameters; rows are the schedule's Header Group Level N..1 and Column Header (schedule window
  only), a Parameter block (Name, Default Value, Formula, Group Under; read-only), then one block
  per family (Default Value, Formula, Group Under). Values set at that level are black,
  inherited ones gray, columns a family doesn't have are shaded. Double-click a value to
  edit it in place (Enter/Tab/click away commits, Escape cancels; the override prompt follows),
  a header for column settings.
- **A family missing a schedule column gets an "Add Parameter to Family" button** (user's
  mockup, 2026-11-01), merged over that family's rows in the column. Clicking it links the
  parameter to the family.
- **The schedule table has an All Families row** (user's mockup, 2026-11-01) between the
  Parameter block and the families. It's a shortcut, not a new level: setting a value there sets
  the Schedule Default Value of every family in the schedule with that column. It shows the shared
  value, "(Varies)" when families differ, or blank. Its prompt offers only the Parameter Default
  Value checkbox. Committing an unchanged cell does nothing, so opening a "(Varies)" cell can't
  wipe the families' values.
- **Main lists: one click edits in place, two clicks open a window** (user, 2026-11-01/02):
  the family window from Families, the edit pop-up from Parameters. A single click waits 300 ms before opening the editor so a double-click can cancel it.
- Rejected along the way: a list of every family and schedule in the catalog, and a yes/no
  "also override for the family in every schedule" question.

## GUI style guide
User's rules for GUI text (prompts, checkboxes, window sections, column headings):
- **Short Title Case questions or headings**, each followed by a `Parameter = value` line
  (`(no value)` when clearing). Example: "Override Parameter Default Value?" / "Length = 7".
- **No "Also ..." sentences.**
- **Fixed terms for the three override levels:**
  - **Parameter Default Value**: the parameter's own value (Parameters tab).
  - **Family Default Value**: a family's override, used in every schedule the family is in.
  - **Schedule Default Value**: one family's value in one schedule.
  The verb is "Override" or "Clear", e.g. "Override Schedule Default Value for These Families?".
- **Context lines name the place plainly:** `Family_A`, or `Schedule A: Family_A`.
- **Instructions inside a text box are gray placeholder text** (`PlaceholderEntry`), in Title Case,
  e.g. "Blank Uses Family Default Value", or the default the box falls back to (`Width`, `1`).
  The hint clears when typing starts and returns when the box is emptied.
- Keep wording in one place (`DDMGUI._override_questions`) so it's easy to adjust.

## GUI
- **The GUI's catalog is the source of truth; tables are views.** Edits go through model methods
  and invalid edits are rejected. Loading a file fixes or skips what the model can't hold (unknown
  links, bad widths, duplicate names) and lists each problem, instead of storing bad data and
  flagging it at validation.
- **Schedules pick their columns** (`Schedule.field_names`), ordered alphabetically when loaded
  from schedule entries, as the GUI always showed them.
- **The Schedule Builder holds its edits until Apply (user, 2026-11-11).** Edits go into the live
  catalog at once (the Builder and the setters' immediate checks need them), but `validate_all()` only
  refreshes the open schedule while a Builder session is open. Apply runs the full check; Discard
  Changes rebuilds the catalog from the snapshot. Close with unapplied edits asks Apply / Discard /
  Keep Editing (user's choice over discarding silently or keeping without asking).

## Parameter GUIDs and renames
- **Renaming a parameter assigns a new GUID by default.** The user is warned that Revit labels
  must be remapped to the new GUID, and can choose to keep the current GUID or cancel. See
  `guid_change_warning` in `revit_parameter_manager.py`.
- **Each parameter stores its GUID** (`guid` column in the GUI tables, saved with the data). A
  blank GUID defaults to the name-based `uuid5` the exporters always produced
  (`parameter_guid` in `revit_shared_parameter_export.py`), so files exported before GUIDs were
  stored stay consistent. Both exporters use the stored GUID; without that, "keep the current
  GUID" would have no effect, since the exported GUID was derived from the name.
- **A rename updates every reference to the old name:** family links, schedule entries, schedule
  header groups and other parameters' formulas. Formulas use `formula.rename_reference`, which
  matches whole names only (`Width` doesn't touch `GlassWidth`).
- **Header text still equal to the old name follows the rename; custom header text is kept.**
- **Renaming onto a name another parameter already uses is rejected,** because the reference
  updates would merge the two parameters irreversibly.
- **Superseded: link by GUID instead of by name.** Once the catalog became the GUI's source of
  truth, families and schedules hold parameter objects, so renames need no reference updates.
  The GUI's own reference-rewriting code was replaced by `Catalog.rename_param`.

## Repo
- **AI chat notes live in `chat/`** in the repo, so both machines share them through git (moved
  from the single `chat.md`, originally `CLAUDE.md`).
- **`__pycache__` and `.pyc` files are not tracked.**
- **Working data stays out of git.** The GUI saves to `data/` (ignored); `data/test_data/` is
  tracked fixtures that the app never writes to by default.
- **All tests live in `tests/`, named `test_*.py`;** pytest config lives only in `pyproject.toml`.
- **Line endings are normalized by `.gitattributes`** (LF in the repo), since the machines differ.

## Revit schedule macro
- **Three Revit schedules per database schedule** (user, 2026-11-03): `3D - {name}` multi-category
  for the model; two Detail Items schedules because multi-category schedules can't hold detail
  items: `{name} - Working` shows every column, `{name}` hides the columns marked hidden. The 3D
  schedule hides hidden columns too (my default; not specified).
- **Filter on `IPS_GROUP_Schedule_Name` equal to the database schedule name** (user). The filter
  field is added hidden when it isn't a column.
- **Re-running updates existing schedules** (user): fields and filters are cleared and rebuilt, so
  the view and its sheet placements stay. A same-named schedule of another category is left alone.
- **Save installs the macro into the GLoveMacros module** (user), as
  `CreateSchedulesFromDatabase.cs`; other files starting with the generated header are deleted
  so the method isn't defined twice.
- **Schedule filter value overrides `IPS_GROUP_Schedule_Name` for every family in the schedule**
  (user, 2026-11-03), default the schedule's name. It is forced, not per family: a family's own
  schedule override of that parameter is ignored inside the schedule.
- **Itemize Every Instance defaults to on** (user). **View template** is a name typed in the
  GUI (the database can't see the Revit project); applied to all three Revit schedules last.
- **Sorting/Grouping copies Revit's tab verbatim (user, 2026-11-11):** its own window named
  Sorting/Grouping, Revit's wording (sentence case, an exception to the Title Case style guide), four
  levels, Itemize moved into it. The data mirrors the API (ScheduleSortGroupField + the definition's grand
  totals). Levels sort only by the schedule's own columns, not combined parameters; Revit-only fields
  (Family and Type, Count, ...) aren't offered. Applied to all three Revit schedules.

## Schedule notes
- **One ordered note list per DDM schedule** (user): the Schedule Builder owns it, and all three
  Revit variants show the same active list. DDM numbers entries by their current position.
- **Keep stable note IDs and record position changes** (user): Revit header rows map unchanged text
  to its existing ID across insertions/reordering; unmatched changed rows at the same position edit
  that ID. Position moves are history events, supporting a future schedule Notes column.
- **Keep author, time and edit history; delete softly** (user): DDM actions use the Windows
  username and local time; Revit edits use the Windows username and timestamp from the Revit sync.
- **Revit notes live in Header rows** (user approved after Footer/Summary were unavailable): left
  aligned, regular weight, 75% of the title text size, compact rows and no divider between entries.
- **If Revit variants disagree, review one whole list per variant and accept at most one** (user).
  DDM/Revit simultaneous changes use the existing three-way review; accepted Revit edits are then
  applied to all three variants on the next save.

## Excel import (user, 2026-11-03)
- **Schedules stand alone**: the workbook doesn't link families to schedules or parameters, so
  schedule columns come straight from catalog parameters and families import unlinked.
- **Schedule filters import blank** (default to the schedule name), even where the sheet has one.
- **"Hidden Parameters" captions mark Hidden Columns**, not header groups.
- **Only sheets after Backstage are schedules** (the AHU sheets before it aren't imported).
- Formulas: Static over Dynamic when both exist (my default; differences are reported).

## Parameter names (user, 2026-11-05)
- **The scheme is the workbook's Parameter Name Editor,** and it must not change any existing name
  (user). Names it can't reproduce get sorted through one by one; there is no rename-all.
- **Superseded: the scheme is fixed, not a format like families'.** The user wants the two windows
  very similar, so parameters have a shared format too. It reproduces every name once `IPS` is a
  term (Company Code) and a Clarifier with no Descriptor is stored as the Descriptor.
- **No rename-all for parameters,** unlike families (the user's rule that names get sorted through
  one by one, and each rename touches a GUID). Changing the format renames nothing by itself.
- **A parameter's Values are edited in its builder;** a family's come from its table columns.
- **Terms are kept verbatim** (underscores and spaces), since the names depend on them.
- **The stray space in `IPS_SPACE_AirReq_DuctLeak _PRCNT` was removed** (user), keeping the GUID
  (my call: the same parameter, and Revit links hold). This is the exception to the default of a
  new GUID on rename.
- **A rename clears a parameter's recorded terms,** so a rename from anywhere else (a schedule
  window's Name cell) leaves no stale terms; the builder then shows a guess from the new name.
- **Parent Category, Child Category and Units are dropdowns of the values in use;** typing adds a
  new one, with no separate list to maintain (user chose dropdowns; typing is my call).

## Schedule tracking (user, 2026-11-05)
- **Track within one project first** (user), by Revit `UniqueId`. Tracking across projects is not
  built.
- **A changed name prompts the user** (user). The four options are my reading: the user asked for
  "the options" without listing them. Keep Revit Name isn't remembered, so it asks again next run.
- **The record lives in the project, not the database** (my call): the database is shared across
  projects, and the macro can't write back to it. One `DataStorage` element holds the whole map.
- **Records for schedules no longer in the database don't block a name match** (my call), so
  re-importing the workbook, which makes new GUIDs, takes over the same Revit schedules by name.

## Linker ID (user, 2026-11-13 to 2026-11-17)
- **A Text ID the add-in assigns, not the Revit element ID** (user): users must be able to link an element that was
  deleted and recreated.
- **Single-line Text, not Multi-line** (user, on my recommendation): IDs never need line breaks; multi-line text is
  poorly supported in tags and schedules.
- **Format `PREFIX-NNNN`, prefix = Category 2 code, else Category 1** (user): readable and sortable before tagging;
  covers spaces and rooms (no Category 2). Next number per prefix in the project; zero-padded to 4, grows past
  9999. Never renumbered except to split a copy-pasted duplicate (oldest keeps it).
- **The primary is decided by its family** (user): a **Detail Item** family (user, 2026-11-17: the primary is
  almost always a detail item) with parameters beyond the tag set. Copies use separate tag-only families, so no
  role flag parameter. The common parameters (`IPS_GROUP_...`) don't count (my call: every family has them).
- **Exceptions are set per family** (user, 2026-11-17: the generic boxes on utility flow distribution diagrams
  are detail items but not primaries): `Fam.linker_role` = Auto (None) / Primary / Linked, edited in the Families
  tab's Linker Role column, saved in JSON (`linker_role`, only when set) and CSV (`linker_role_setting`). My call
  over detecting them by name, which would be fragile.
- **Tag set = sections marked Linker Tag Set** (user), by membership, not by which sections a schedule uses
  (my call: e.g. Pump lists the Equipment Tag parameters as plain columns).
- **Copy on a button plus a check on open, not automatically** (user): predictable, one undo step each.
- **Matching in Revit by shared-parameter GUID, then name** (my call), so renamed parameters still match.
- **Linker logic only in the add-in, not the macro** (my call); the macro builds schedules only.

## Table view template (user, 2026-11-05)
- **One set of defaults in code, `DEFAULT_TABLE_VIEW`; nothing is stored** (user). A saved template is
  possible future work (see plan.md). Sort and dragged widths are not remembered between runs.
- **The schedule window's grid takes the heading font only** (my call): a click on its headers selects
  the column, its order is the Revit column order, and its widths are the Revit widths.
- **Columns fit once per database** (my call), so an edit or validation never undoes a dragged width.
- **A third header click returns to the table's own order** (my call), since that order is otherwise lost.
- **Revit 2025 add-in builds from an API reference package for .NET 8** (2026-11-20; user: coworkers use Revit 2025).
  One build then loads on every 2025 update (.NET 8 before 2025.5, .NET 10 after), and needs no Revit installed to build.
  The package is `Nice3point.Revit.Api` (Autodesk's reference DLLs, community-packaged); Autodesk publishes none.
- **Unreleased features are switched off on main, not cut out** (2026-11-20; user: keep the Linker on dev, merge the
  rest). It was in the same commit and files as everything else; removing it on main would make a later dev
  merge delete it. Main's commit flips the switches to off; dev never touches those lines, so later dev merges keep
  main's off until it's flipped on main. Don't merge main back into dev without setting them on again.
- **Coworkers update through GitHub releases, not git** (2026-11-20; user wanted regular updates, via git unless easier).
  Running from source needs Python, the conda env and the .NET SDK, and the .exe isn't in git; the public repo's
  releases need no account. The app checks at startup and swaps its own .exe, then refreshes the add-in.
- **One editor at a time; everyone is an admin for now** (user, 2026-11-20). The team database is one JSON file in a
  shared OneDrive folder, picked with Database Location...; editing is coordinated by people, not locked. Role-based
  access is future development (plan.md).
- **Quickbase sync removed** (user, 2026-12-04). It never worked (wrong auth header, mappers got empty values,
  nothing was sent) and was the lowest priority. `quickbase_integration.py`, the **Sync to Quickbase** button,
  its test and the `requests` dependency are gone; recover them from git history (before the removal commit) if a
  Quickbase link is wanted again. Supersedes the "Lowest priority" Quickbase items in plan.md.
- **Unconnected Revit schedules import as new database schedules** (user, 2026-12-04: option 1). Adopting the Revit
  schedule in place was riskier: its category and filters don't fit the database's three-schedule design. Columns
  not in the database are left out and listed rather than added as parameters (the export can't tell a data type);
  the imported schedule keeps the `IPS_GROUP_Schedule_Name` filter, set to the elements' shared value when they
  have one. Revit filters aren't imported. Defaults chosen by Claude; the user only chose option 1.
- **Wide schedules split into sheet parts built from the master** (user, 2026-12-04). Each part is a copy of the
  finished schedule with the other parts' columns hidden (the user's Revit method), so rows line up; DDM keeps
  the one master and rebuilds every part from it. Breaks are worked out from a sheet width and can be moved by
  hand; repeated columns are per schedule (tag by default); the full schedule stays; notes on the last part.
- **Sections don't decide what a schedule shows** (user, 2026-12-10). Linking a section keeps each of the
  schedule's columns shown or hidden as it was; the section's hidden columns are only the default for columns
  the schedule gains from it (`Schedule.plan_section`). Before, linking applied the section's hidden set, which
  would have shown columns schedules hide on purpose (most data sections hide nothing).
- **Every window has minimize and maximize** (user, 2026-12-10), so none is transient (Tk removes those buttons
  from transient windows); small prompts and forms may stay fixed size. Use `ddm_windows.owned` for new windows.
- **Sections can set column headers** (user, 2026-12-11). Under a section's header group a short header is
  enough (e.g. `QTY` under COOLING COIL), so a section can override the parameter's Default Header for its
  columns (`ScheduleSection.own_header_texts`). The result is still kept in each schedule's
  `header_text_overrides`, so nothing downstream needs to know about sections. A schedule header counts as the
  schedule's own unless it matches the parameter's header or what the section said before. Section edits don't
  overwrite a schedule's own headers. Saved as `header_texts` within format 6 (format 7 is taken by categories),
  so an older DDM drops the section's headers when it saves, but keeps the schedules' headers.
- **Every table window wraps text** (user, 2026-12-11). Body text wraps and rows grow to fit in every
  `OverrideTable` window (`_build_override_table` defaults `wrap_body` on); formula rows stay one line. The
  main tabs' lists are Tk Treeviews, which can't wrap per row.
- **Moving columns keeps the view** (user, 2026-12-11): the scroll stays put until a moved column would leave
  the view, then follows it (`OverrideTable.see_columns`).
- **The section window edits like the Schedule Builder** (user, 2026-12-11): editable Parameter rows, Name
  swaps the column, and a click on a group caption renames it. Schedule-only rows (width, unit format,
  families) stay out: sections don't hold them.
- **Moved columns join and leave header groups** (user, 2026-12-11), so the database groups what the table shows.
  A moved column joins a group when it lands between the group's columns that stayed put. A group's own column
  stays while it stays next to the rest of the group, and leaves when it moves past the edge
  (`regroup_after_move`, used by `Schedule.move_columns` and the section window). Before, these moves were
  refused. Section groups still change only in the section.
- **Undo and redo: one shared database history** (user, 2026-12-11). `DDMGUI.validate_all` runs after every
  edit, so it records each step, compressed (`ddm_history.History`, last 100 steps). Undo rebuilds the catalog
  from the step, and every open window that shows the database redraws, reopens or closes
  (`add_undo_controls` `refresh`). The section window's unsaved draft has its own steps first (user's choice);
  the Combined Parameter window keeps its draft but has no draft steps. Load and Import start a new history.
  Short modal prompts have no undo.
- **Section window buttons** (user, 2026-12-11): Preview Changes... became **Apply Changes...**. Cancel became
  **Close**, which, like the window's X, asks Apply/Discard/Keep Editing when the draft has changes.
- **A data type change can keep the GUID** (user, 2026-12-14). A new GUID stays the default
  (`Param.set_dtype`). The warning offers No: keep the GUID, behind a second confirmation that explains the
  clash with families and projects that already have the parameter, mirroring the rename prompt.
- **Unit formats only for types with units** (user, 2026-12-14). DDM refuses a unit format on Text, Integer
  or Yes/No, and clears formats a data type change makes unusable. The add-in still checks Revit's own type
  (`UnitUtils.IsMeasurableSpec`), because a project can hold a same-named parameter of another type. It
  skips and reports that column instead of failing the schedule.
- **Unit Format window mirrors Revit's** (user, 2026-12-14). It has Revit's names and order, and a Rounding
  drop-down with Custom. Checkboxes are saved explicitly, so the format no longer depends on the project's
  zero settings. Inherited settings are shown grayed out, with a sample.
- **Section header groups can be renamed per schedule** (user, 2026-12-14). The Builder offers This Schedule
  Only or Update Section. A schedule's own caption is keyed to the section's caption and columns, so a
  section rename of that group replaces it, since the section owner chose a new name for everyone.
- **Families follow the database through old versions, not in-place edits** (user, 2026-12-14). On Apply a
  differing family is renamed "Name - OLD date" with its instances, and a clean copy is loaded under the DDM
  name. Instance change-over stays manual for now; automating it is future work.
