# User Guide

Detailed instructions for using the Design Data Manager. For installation and setup, see [INSTALL.md](INSTALL.md); for the project overview and developer setup, see [README.md](README.md).

## Contents
- [Main tabs and tables](#main-tabs-and-tables)
- [Importing the Excel Master Workbook](#importing-the-excel-master-workbook)
- [Column Widths From Revit](#column-widths-from-revit)
- [Import Schedules From Revit](#import-schedules-from-revit)
- [Revit Add-in](#revit-add-in)
- [Linker ID](#linker-id)
- [Revit Schedule Macro](#revit-schedule-macro)
- [Schedule Sections](#schedule-sections)
- [Combined Parameters](#combined-parameters)
- [Drop-Down Lists](#drop-down-lists)
- [Scrolling, Copy and Paste](#scrolling-copy-and-paste)
- [Undo and Redo](#undo-and-redo)
- [Formula Builder](#formula-builder)
- [Deleting](#deleting)
- [Families: Codes and Names](#families-codes-and-names)
- [Overriding Default Values](#overriding-default-values)

## Main Tabs and Tables

Each main tab (Parameters, Families, Schedules) has a **Search** box above its list. A row shows
only if it contains every word typed, in any column; case doesn't matter. Escape or **Clear** shows
every row again. Editing works the same on a filtered list.

Tables share one view template, `DEFAULT_TABLE_VIEW` in `table_view.py`. On the main tabs:
- **Click a column header to sort** by it: ascending, descending, then back to the table's own
  order. Numbers sort by value, and blanks go last. Every table works this way, in the windows too (Review Revit
  Changes, Column Widths From Revit, Import Schedules From Revit, Schedule Notes, a combined
  parameter's parts). Sorting only changes the view: a combined parameter's parts still join in
  their own order, and Sync with Revit's Changes tab keeps its For Information rows at the end. The Schedule
  Builder's grid is the exception: a click on its header selects the column, and its order is the
  Revit schedule's.
- **Columns fit their longest entry,** up to a cap, when a database loads.
- **Drag a column's edge to resize that column only;** the others keep their width, and the table
  scrolls sideways if needed.

The schedule window's grid takes the template's heading font only. A click on its headers selects
the column, and its column order and widths are the Revit schedule's.

## Importing the Excel Master Workbook

**Import Excel...** reads the old master workbook (`REVIT Schedules_Masters_Macro.xlsm`) into a
new database:

- **Parameters** come from the Parameters sheet: name, GUID, data type, instance or type, Group
  Parameter Under, default value and formula. Where the Static and Dynamic formulas differ, the
  Static one is used and the difference is listed.
- **Families** come from the Families sheet, with category, client and country, and the client
  and country abbreviations as codes.
- **Schedules** come from every sheet after **Backstage**. Rows are found by their labels in
  column B, so their positions can vary.
  - **Columns** are the Parameter Name row.
  - **Headings** are the text rows directly above it; stacked lines are joined.
  - **Header groups** are captions spanning several columns above the headings.
  - **Hidden columns** are those under a "Hidden ..." caption.
  - **Settings** are Itemize Every Instance and View Template.

  Schedule filters are left blank, so each defaults to its schedule's name. A column flagged
  REMOVE is left out. A parameter used on a schedule but missing from the Parameters sheet is
  defined from the schedule's own rows.

The workbook doesn't record which families belong to which schedule, or which parameters each
family has. Schedules are therefore imported on their own, with their columns taken straight
from the parameters, and families are imported unlinked. A family without parameters shows a
warning.

To rename a schedule, edit its name at the top of the schedule window. Enter or clicking away
renames it, and Escape undoes the edit. A blank name or one another schedule has is refused. A
blank Schedule Filter follows the new name.

To copy a schedule, select it on the Schedules tab and click **Duplicate Schedule...**. Name the
copy (it suggests "*name* Copy") and click **Duplicate**. The copy gets everything the original
has: columns, families, overrides, header groups, hidden columns, sections and settings. It goes
right after the original and opens in the Schedule Builder. It has its own GUID, so the macro
makes it a new schedule in Revit.

**Standardize Into Schedule Section...** (top right of the Schedule Builder) opens the section window with
this schedule loaded through **Start From Schedule...** (see **Schedule Sections**). The section is named
after the schedule; rename it as needed. Saving the section is one of the Builder's held edits:
**Apply** keeps it, and **Discard Changes** undoes it.

Under the schedule window's table are **Add Parameter...**, **Remove Parameter**, **◀ Move
Left**, **Move Right ▶**, **Add Family...** and **Remove Family**:

- **Frozen labels and headers:** the two label columns on the left and the header rows (header
  groups and column headers) stay in place while the table scrolls. The Column Settings rows under
  them (Hidden Column, Column Width, Unit Format, Default Unit Format) scroll away with the rest.
- **Editing a header:** click a column header and type its text for this schedule, right in
  the header (the click also selects the column; dragging across headers only selects). Enter or clicking away keeps it; Escape cancels; blank goes back to the parameter's
  Default Header.
- **Selecting:** click a column header (which also opens its text for editing) or a parameter's
  Name cell to select a column, or click a
  family's name on the left to select the family. Ctrl-click adds to the selection and
  Shift-click selects a range.
- **Swapping a column's parameter:** a plain click on a column's **Name** cell opens **Swap ... for
  Another Parameter**. It lists the parameters (and combined parameters) that aren't columns yet; pick
  one and click **Swap**, or double-click it.
  - **What the column keeps:** its place, header group, hidden setting, column width and sort levels.
  - **What goes:** the old parameter's header override and its Schedule Default Values.
  - **Sections:** a column from a section is swapped in the section.
  - **Renaming:** to rename the parameter itself everywhere, click **Edit Parameter Instead...** in that
    window. It opens the Parameter Name Builder for the parameter, so the new name follows the naming scheme;
    **Rename This Parameter** there renames it and the table redraws.
- **Add Parameter...** opens a searchable list of the parameters that aren't columns yet; pick
  one or several. They go to the right of the selected column (the rightmost one, if several
  are selected), or at the right end with none selected. **Create New...** in that list opens the
  Add Parameter window: the parameter you make there is added to the database and to this schedule,
  in the same place. **Add Family...** has a **Create New...** button too: it opens the Add Family window,
  and the new family is added to the database and to this schedule.
- **◀ Move Left** and **Move Right ▶** move the selected columns one place; they stay selected,
  so click again to keep moving. The view stays where it is until a moved column would go out of sight;
  then it scrolls along with it.
  - **Header groups follow what you see:** a column moved in between a group's columns joins the group, and
    a group's column moved out past its edge leaves it. Moving a column within its group keeps it there,
    and selecting all of a group's columns moves the group.
  - **Refused moves:** a move that would make two groups overlap, or leave two groups over the same
    columns. A section's groups change only in the section.
- **Group Selected Headers** (above the table, in the Header Groups row) puts a header group over the
  selected columns. **Ungroup Selected
  Headers** removes the innermost group around them. To rename a group, click its name once and type over
  it: Enter or clicking away keeps the new name, Escape cancels. A group that comes from a section can only
  change in the section, so DDM asks first (see **Editing a section's columns in the Schedule Builder**).
- **Header Groups From Revit...** (in the Header Groups row) copies a Revit schedule's header groups onto
  this schedule and changes nothing else: use it for groups made in Revit on a schedule that Review Revit
  Changes can't compare, such as one built by hand in Revit or a new master.
  - **Where the groups come from:** the project snapshots Sync with Revit keeps (see **Sync with Revit**).
  - **Picking:** the left list shows the exported Revit schedules that have groups, starting on the one
    whose name is closest. The right list shows what changes.
  - **What it copies:** Revit's groups replace this schedule's own groups, over the columns this schedule
    has (matched by shared parameter GUID, then name). A group with none of this schedule's shown columns
    is skipped, and so is one a section already makes or one that would cut across a section's group.
    Groups from sections stay.
  - **Keeping it:** **Copy Header Groups**, then **Apply** in the Builder.
- **Add Family...** does the same for families not yet in the schedule. Each linked family is a
  row in the table.
- **Remove Parameter** and **Remove Family** act on the selection and ask first. A removed column
  takes its column settings and Schedule Default Values with it; a removed family takes its
  Schedule Default Values in that schedule.

To set a column's Revit unit formatting, use the two rows under the column headers in the Schedule
Builder. **Unit Format** is the format this schedule uses for the column: its own, or in gray the
parameter's default (or Project Units) it follows; click it to set this schedule's own. **Default Unit
Format** is the parameter's default, used by schedules without their own; click it to change it.
Combined columns have no unit format and are shaded.

**Only number types with units take a unit format:** Number, Length, HVAC Airflow, HVAC Pressure and the
other measured types. Text, Integer and Yes/No columns read **No Unit Format**, shaded, and clicking them
explains why. Revit refuses a format for them. Changing a parameter to one of those types clears its
format and every schedule's format for it. Changing to another unit type keeps only formats whose unit
still fits.

**The Unit Format window** is laid out like Revit's Format window. At the top, choose where the format
comes from:
- **Parameter default** (a schedule's window only): follow the parameter's format, shown in brackets.
- **Use default settings (Revit project units)**.
- **This format** (or **This schedule's own format**): the settings below.

While the format is inherited, the settings show what applies, grayed out. Choosing **This format**
starts from them. The settings are:
- **Units:** the unit, or **Project unit**.
- **Rounding:** Revit's choices (to the nearest 1000, 100 or 10, or 0 to 3 decimal places), **Project
  rounding**, or **Custom**, which turns on **Rounding increment** (for example 0.125).
- **Unit symbol:** the symbol, **No symbol**, or **Project symbol**.
- **Suppress trailing 0's**, **Suppress leading 0's** and **Use digit grouping:** checkboxes, grayed out when
  the unit can't use them. Every checkbox the unit allows is saved, so Revit shows what the window shows.
  Digit grouping starts ticked.

A **Sample** line shows how 1234.5678 and 0.25 will read. **OK** saves.

**Digit grouping is on by default:** every number column shows 1,000 rather than 1000 in Revit, unless
its format unticks **Use digit grouping** or the schedule's format uses the default settings. The
**Parameters** tab's **Default Unit Format** column shows each parameter's default in short form (for
example `Inches, in, 0.01`); click a cell to open the same window. Blank means Revit's project units. Copy
a cell and paste it into another parameter with the same data type to give it the same format. Formatting
changes made in Revit can be reviewed in **Sync with Revit** (Changes tab).

**Build Schedules and a type mismatch:** if a column is a number in the database but a different type in
the Revit project, Build Schedules skips that column's unit format and builds the rest. This happens when a
family or project parameter with the same name is Text or Integer. The Problems list names the schedule,
the parameter and its Revit type. Fix that parameter's type in the family or project, then build again.

Linking families doesn't change the Revit macro: Revit finds a schedule's elements by
`IPS_GROUP_Schedule_Name`.

The import replaces the open database but saves nothing until you click **Save**. Anything that
was fixed or skipped is listed in Messages.

## Sync with Revit

Syncing goes both ways through one button and one window (user, 2026-12-21; one window since 2026-12-23).

**In Revit:** click **Sync with DDM** on the Design Data tab, or run the `SendSchedulesToDatabase` macro. It
changes nothing in Revit by itself. It asks what to send, then sends one snapshot of the project:
- **Database schedules:** the database's schedules as they are in the project, with their filters and view
  template. That's what the Changes tab needs. Usually a minute or two.
- **Database schedules and the project's other schedules:** also the schedules made by hand, not built from
  the database, for New Schedules and Column Widths: columns, sorting, filters and header groups. It's slower,
  and Revit can't be used meanwhile. Since 2026-12-22 it doesn't read the elements each schedule lists (their
  families and schedule-name values): that made Revit work out every row, about 10 seconds a schedule in a big
  model (140 took 25 minutes in a big cloud project). Their filter rules say which elements they list instead.
  A send without them keeps the ones the project sent last.

The latest send is `database.revit-sync.json`. Each project also keeps its own copy in a `revit-sync` folder
next to the database, so DDM learns from every project you've sent. When it's done, the snapshot lists
how long each step took (`timing` in the file) and its 25 slowest schedules (`slowest_schedules`). If sending is
slow in a big project, look at those.
This replaces the `ExportScheduleWidths` macro and its `revit-widths` folder.

**In DDM:** **Sync with Revit...** on the toolbar opens one window with three tabs. Sync with DDM opens it on
Changes:

- **Changes (Sync with Revit):** every difference in the database's schedules between the latest send and the
  database, in both directions (below).
- **New Schedules:** the projects' own schedules, to import as database schedules (below).
- **Column Widths:** each parameter's typical width in those schedules, to take as its Default Column Width
  (below).

**Import From Revit...** (Schedules tab) and **Column Widths From Revit...** (Parameters tab) open the same
window on their tab. Accepting or importing closes the window; open it again to carry on.

### Column widths

Each parameter found shows its current Default Column Width, its **typical** width in Revit, how many columns
agree, and the other widths used. Typical is the most common width among columns someone adjusted: columns
still at Revit's width for a newly added field (1") and hidden columns don't count, and a tie goes to the
wider width. Schedules built from the database are left out: they only repeat the database's widths. Check
**Accept** on the ones to take (or **Select All**; **Show Unchanged** lists the ones that already match),
then **Accept Selected** and **Save**. Schedules without their own width follow the new default; a schedule's
own width equal to it is cleared; other schedule widths stay.

### New schedules (import)

Schedules a Revit project already has, made by hand rather than built from the database, can become database
schedules. Each Revit schedule is listed with how many of its columns are in the database, its families and
notes on what can't come across. Check the ones to import. To give one a different name, select it and type
it in **Database Name**. A name the database already has gets "(Imported)" added. Click **Import Checked**,
then **Save**.

Each import is a new database schedule with:

- the columns that are in the database, matched by shared parameter GUID first, then by name. Columns
  that aren't (calculated values, Revit's own parameters, parameters not in the database) are left out
  and listed in the notes. Add them as parameters first and import again to keep them.
- no families from sends since 2026-12-22 (the elements aren't read any more): add them in the Schedule
  Builder. Older sends' families that are in the database come across, matched by name.
- the Revit headings, widths, hidden columns and number formats, kept as the schedule's own only where
  they differ from the parameter's default; its sorting/grouping and itemize setting; and its header groups
  (exports from 2026-12-10 on). A group over a column that's left out isn't imported and is listed in the notes.
- its Schedule Filter: like every database schedule, it lists the elements whose
  `IPS_GROUP_Schedule_Name` is its filter value. If the Revit schedule already filters on
  `IPS_GROUP_Schedule_Name equals …`, that value is used. Otherwise (older sends: when its elements shared
  one value, that value) it's the schedule's name, and the families need that value before the built schedule
  lists them.
- its other filter rules (such as Level equals L1) and Filter by sheet, on the columns that come across. A rule
  on a left-out column is listed in the notes. Sends before 2026-12-22 had the rules only in words, so they're
  listed instead.
- its view template, if it has one.

The Revit schedule itself
stays as it was. Building the imported schedule makes its own three schedules; if the finished one has the
same name as the old Revit schedule but a different category, the build leaves the old one alone and says
so, so rename or delete the old one once the new one is right.

### Families tab (one family at a time)

Sync with Revit has two tabs: **Schedules** (Changes, New Schedules and Column Widths, as above) and
**Families** (2026-12-28). Families sync one at a time, both ways:

1. Pick a family on the left (Search narrows the list) and click **Read From Revit**. With Revit open and the
   add-in loaded, Revit opens that family in the background in the active project, reads its parameters and
   closes it unchanged. The tab picks up the answer within a few seconds; **Last Read** shows when, and **Changes** how many rows differ.
   A family the project doesn't have says **Not in the project**.
2. The right side lists how Revit's family differs from the database's: parameters **Not in Revit's Family**
   or **Only in Revit's Family**, and **Instance or Type**, **Group Under**, **Formula** and **Value**
   differences. Numbers are compared by value, so DDM's 1 matches Revit's 1.000000 (or 1.000 in); DDM's
   number is rounded to the decimals Revit shows. Keep Revit's stores a plain number (1, not 1.000000).
3. Choose each row (nothing is chosen for you): **Keep DDM's**, **Keep Revit's** or **Leave** (or
   double-click to cycle; **Select All** first to choose them all).
   - **Revit's** goes into the database as the family's own setting (its Family Default Value, Formula,
     Group Under or Instance or Type). A parameter only in Revit is added to the database's family, if the
     database has that parameter; one missing in Revit is taken out of the database's family.
   - **DDM's** updates Revit's family to the database. A parameter only in Revit is removed from it.
   - **Leave**: once any row is DDM's the family is updated to the database as a whole, so a left row takes
     the database's value too, except a parameter only in Revit, which stays.
4. **Apply** takes Revit's rows into the database. With any DDM's row it's **Save and Update Revit**: it also
   saves and asks Revit to update the family. Revit asks first (**Update**, **Discard**, or Close to ask
   later), then edits the family and loads it back over itself, so placed instances stay. It reads the family
   again afterwards, so the tab shows the result.

The older **Replace Families...** choice after a save (rename the old family "OLD" and load a clean copy) is
still there, for every changed family at once.

## Revit Add-in

The add-in puts a **Design Data** tab on Revit's ribbon, so schedules are built without a macro
module, the .NET SDK or the Macro Manager:

- **Build Schedules:** does what the `CreateSchedulesFromDatabase` macro does, from the schedules
  file Save writes next to the database (`<database>.schedules.json`). It finds the file from the
  last Save; if there isn't one, it asks for it and remembers it. It uses the macro's record of which
  Revit schedule is which, so it updates schedules the macro already made.
  - **Schedule names on elements** (2026-12-28): each schedule lists the elements whose
    `IPS_GROUP_Schedule_Name` is its Schedule Filter value (its name, unless you set one). Before building,
    Build Schedules, and Update after a save, also fix that value on the project's elements, as one step:
    - **Renamed schedules take their elements along:** if a schedule's filter value changed since it was
      last synced here (you renamed it, or typed a filter value), every element with the old value gets
      the new one. A schedule never synced here can't tell; it follows renames once it has been updated once.
    - **Primaries only:** linked Detail Items (Linker role Linked, such as tag-only copies on other diagrams)
      have a database schedule's name cleared, so data schedules list only primaries. 3D model elements keep
      theirs (the "3D - name" schedules list them), and so does a linked family that's itself on a schedule.
      The Linker never copies the schedule name from a primary to its copies.
    - **New elements:** a primary element with a blank schedule name gets its family's schedule, when the family
      is on exactly one schedule. Families on several schedules (10 today) still need it set by hand.
    - The summary says how many elements moved, were cleared or were filled in.
- **Design Data Manager:** opens the app, or brings it to the front. In a project it first asks whether to sync:
  **Open without syncing** (the default, instant), or either of Sync with DDM's two choices, then open on
  **Sync with Revit**.
  The app has to have been opened once, so Revit knows where it is.
- **Sync with DDM:** sends this project's schedules to the app and opens it on **Sync with Revit** (Changes
  tab), where you choose what goes each way. It asks whether to send the project's other schedules too (slow;
  see **Sync with Revit**).

**Two-way sync.** Each project remembers, per schedule, what was last synced (built from the database, or
taken back from Revit). So every change knows which side made it:

**Sync with Revit**'s Changes tab lists each change by schedule, like the Linker tab: click a schedule's arrow
for its changes. **Changed In** says which side made it (Revit, DDM, Both, or Not synced yet) and **Keep** which
side wins:

- **Revit's** (the default for changes made in Revit): taken into the database.
- **DDM's** (the default for changes made in the database): Revit's schedule is updated. Revit rebuilds a whole
  schedule from the database, so its rows left alone show *DDM's (schedule updated)*.
- **Leave:** neither. Changes made on both sides, or never synced, start as *Choose* (highlighted): until you
  pick, they're left.

Select rows (or whole schedules) and click **Keep Revit's**, **Keep DDM's** or **Leave**, or double-click a row
to step through them. **Show** narrows the table to what needs a choice, what goes into DDM or what goes to
Revit; **Reset** puts the defaults back. **Apply** takes Revit's into the database (then Save). If any schedule
updates Revit, it's **Apply and Update Revit**: it also saves, and Revit asks *Update N schedules from the Design
Data Manager?* (**Update** as one undo step, **Discard**, or **Close** to ask again later). A schedule where a
Revit change couldn't be taken isn't updated, so Revit keeps it.

**Checking it went through** (2026-12-28): after Apply, Sync with Revit reopens on what's left. Rows kept as
Revit's are gone (the database now matches). Schedules sent to Revit show **Sent: waiting for Revit** and can't be
chosen again. After **Update**, Revit sends the updated schedules back by itself; the window notices within a few
seconds, reopens and checks them: *Synced: Revit updated all N schedule(s)...*, or which still differ (for example
after **Discard**), with their rows. Opening Sync with Revit while a request still waits shows the same.
Revit's **Apply** after a save sends its schedules back the same way.

- **After a Save in the app** (2026-12-29): Revit asks nothing. The toolbar button says how many schedules differ
  from Revit's latest send, e.g. **Sync with Revit (12 to Sync)...**; open it and **Save and Update Revit** sends
  the changes, with one **Update / Discard** question in Revit. The count updates after each Save and whenever Revit
  sends its schedules (it does after every update).
- **The older question** (*Database saved: N schedules changed*: **Apply**, **Review**, **Replace Families...**,
  **Close**) comes back if you tick **Ask in Revit After Each Save** at the top of Sync with Revit. Nothing changes
  in the model without a click either way.
- **Changed on both sides:** the table says so; choose Revit's or DDM's. In the save question,
  Apply leaves those schedules alone; **Apply Anyway** updates them too, replacing Revit's changes.
- **Not yet synced:** a database schedule that's in the project but was never synced there (built by an older
  macro, or by hand under the same name) is compared with the database. If it differs, it's listed under
  "Not yet synced" and Apply updates it. If it matches, it's just recorded.
- **What counts as a change:** columns and their order, headers, widths, Hidden, unit formats, header groups,
  sorting, Itemize, notes, sheet parts, the filter value and the view template. Parameter defaults that
  don't show in a schedule (formulas, values, Group Under) don't prompt for schedules.
- Accepting a Revit change and saving needs nothing more in Revit: the database now matches it, and the
  add-in just records that as the last sync.
- **Families follow the database too (add-in), but only when you ask:** after a Save, the prompt also lists
  the project's families whose parameters changed in DDM. A family matches when its Revit name is a DDM family
  name. **Apply** and **Apply Anyway** update schedules only; they never touch families. **Replace
  Families...** is a separate choice. It asks again (No is the default), then opens each listed family and
  compares it with DDM: its parameters, formulas (including No Formula), Group Under, Instance or Type and
  Default Values. Afterwards the prompt comes back for any schedules still to decide. This hasn't been tried
  in Revit yet, so use a copy of the project first. A family that differs isn't edited in place:
  - it's renamed **"Name - OLD yyyy-mm-dd"** (a second one that day adds " (2)"), and its placed instances
    stay on it;
  - a clean copy is loaded under the DDM name, with exactly DDM's parameters. Parameters DDM doesn't list
    are removed, unless the family still uses one in a dimension, label or formula; those are kept and
    reported.
  - **Moving instances to the new family is manual for now.** Use Revit's Select All Instances on the old
    version and change their type.
  - Parameters come from the shared parameter file Save writes (`database.txt`). A parameter whose GUID
    changed in DDM (a rename or data type change) is added as the new parameter; values aren't copied
    across from the old one yet.
  - A family that already matches just has its record updated. Review covers schedules only.
- **The prompt's buttons:** Apply, Review, Apply Anyway (when a schedule changed in Revit too) and Replace
  Families... (when families are listed). **Close** asks again when a project is next opened or switched to.
- **A column order from Revit is refused** if it would split a header group or break a section's column
  order. The review lists it under the problems instead. A column added in Revit inside a header group
  joins that group, and a section's column goes back into the section's order.
- **A database with a split header group still opens:** that schedule shows an error ("Header group … isn't
  over side-by-side columns"). Move the group's columns together, or remove the group.

Schedules built before this (no last sync yet) get a plain side-by-side comparison until they're next built.

**Installing:** step-by-step instructions for users, with troubleshooting, are in
[INSTALL.md](INSTALL.md). In short: click **Install Revit Add-in...** in the app. It installs the add-in for each Revit
2025 or later on the computer, for you only, in `%APPDATA%\Autodesk\Revit\Addins\<year>`; no admin
rights or .NET SDK needed. Then start Revit. The first time, Revit asks whether to load an add-in it
doesn't know (it isn't signed): choose **Always Load**. Close Revit first when reinstalling.

**If it says Revit is using the add-in after you closed Revit:** a Revit session can keep running in
the background after its window closes, for example while it finishes syncing, and it keeps the
add-in open. Let any save or sync finish first. **End task force-closes Revit and can discard
unsaved changes or interrupt a sync.** If Revit showed a Save/Sync/Discard prompt, choose what you
want before ending its process.
1. Open Task Manager (Ctrl+Shift+Esc).
2. Find the **Revit** process with no project window open. End only that process, and only after
   confirming you do not need to save or sync its changes.
3. Click **Install Revit Add-in...** again.

Restarting the computer also clears them.

**Building it (developers):** close Revit, then run `.conda\python.exe build_addin.py`. It builds the add-in
into `dist\revit-addin\<year>`, then installs it for each Revit year it built, so the next Revit start uses
it. If Revit still has the add-in open, it prints **NOT INSTALLED** and says to close Revit and run it again.
`--no-install` only builds. `build_exe.py` builds too and bundles the builds into the `.exe`. When the
Design Data Manager starts, it also installs a build that's newer than the installed add-in, or warns that
Revit has to be closed first. It needs the .NET SDK. Revit 2025 builds from a Revit API reference package (`Nice3point.Revit.Api`,
set in `revit_addin.API_PACKAGES`) for .NET 8, so one build loads on every Revit 2025 update (2025.5
and later run .NET 10, which still loads it) and Revit 2025 needn't be installed. Later years build
against that Revit, so it has to be installed. The code is in
`revit-addin/`: `Shared/` holds the schedule routine and the schedules file reader, which the
generated macro also uses (copied into it), so the add-in and the macro stay the same.

## Linker ID

One item, such as AHU-1, is often drawn several times: on the airflow diagram, on a flow diagram, and
in the 3D model. Only one of them holds the item's design data. The others show its tag, so their
tag values must match it. `IPS_LINKER_ID` ties them together.

**Not released yet.** The Linker is switched off on `main`, and so in the `.exe`, until it's been tried in
Revit. It stays on in `dev`. Two switches control it:
- **The app:** `FEATURES["linker"]` in `config/app_paths.py` hides the Linker Role column and the Linker Tag
  Set checkbox.
- **The add-in:** `LinkerEnabled` in `revit-addin/src/App.cs` hides the Linker panel and the check when a
  project opens.

Linker data in the database is kept either way.

- **Primary and linked elements:**
  - The **primary** is the main 2D detail item. It holds the design data, and only it shows in data
    schedules.
  - **Linked** elements show the same item elsewhere: on another diagram, or the 3D model element.
- **How a family's role is worked out:** this applies to families that have `IPS_LINKER_ID`.
  - **Primary:** a **Detail Item** family with design data, meaning parameters beyond its tag values,
    `IPS_LINKER_ID` and the common parameters (`IPS_GROUP_...`).
  - **Linked:** any other family, such as a 3D model family or a tag-only 2D copy.
- **Linker Role column:** the Families tab shows each family's role, for example **Primary (AHU)** or
  **Linked**. Click a cell to choose **Auto**, **Primary** or **Linked**.
  - **Auto** works the role out.
  - **Primary** or **Linked** sets it by hand, and the column then shows **(Set)**. Use this for
    exceptions: the generic boxes on utility distribution diagrams (`IPS-US_EQUIP_PFD Distribution -
    ..._2D`) are Detail Items with their own flow data, but they link to the item's primary, so set
    them to **Linked**.
- **Tag values:** these are the parameters in sections ticked **Linker Tag Set**, in the section window.
  - For equipment, tick **Equipment Tag**.
  - For spaces, make a **Space Tag** section, for example with `IPS_SPACE_Name`, `IPS_SPACE_Number`
    and `IPS_LEVEL_Number`, and tick it.
  - A linked element copies the tag values its own family has. All other design data stays on the
    primary.
- **The ID:**
  - **Format:** a prefix and a number, such as `AHU-0001`, `VALVE-0012` or `SPACE-0004`. The prefix is
    the primary family's Category 2 code, or its Category 1 code when it has none.
  - **Numbering:** the add-in gives the next free number for that prefix in the project.
  - **Stability:** once set, the ID never changes, even when the tag or the family does. The ID is
    readable and sorts in schedules before the item is tagged.
  - **Type:** single-line Text. Multi-line Text works poorly in tags and schedules, and an unseen line
    break would stop two IDs matching.
- **Why not the Revit element ID:** Revit gives a deleted and recreated element a new element ID. The
  Linker ID lets you link the new element to its primary yourself.
- **In Revit,** the **Linker** panel on the Design Data tab has three buttons. Each change is one undo
  step.
  - **Assign IDs:** gives every primary without an ID its next one. It also finds primaries that share
    an ID, usually after a copy and paste. It offers to keep the ID on the oldest and renumber the
    others.
  - **Link Elements:** pick the primary, then the elements to link, such as a new or recreated 3D
    element or a copy on another diagram. You can also select them first. They get the primary's ID
    and tag values; the primary gets an ID first if it has none.
  - **Sync Linked Elements:** copies each primary's tag values to its linked elements. It also lists
    linked elements whose primary can't be found, and offers to select them.
  - **Linker Table:** shows the project's Linker IDs in the Design Data Manager (it opens the app if it
    isn't open). Changes nothing in Revit.
- **When a project opens,** Revit asks **Sync Now** or **Later** if any linked elements are out of
  date, or if any primaries have no ID yet.
- **The Linker tab** (after Families in the Design Data Manager) shows what Revit's **Linker Table** button sent
  last, and comes forward when you click it. It has a row for each Linker ID:
  - **Linker ID**, **Primary Family**, and **Linked Families** with how many elements of each, for example
    `AHU 3D (1), PFD Distribution Box (2)`. Click the arrow by an ID to see its elements: each one's family,
    role (Primary, Linked, or Not in Database), Revit element ID and tag values, and whether it's out of sync.
  - **Problems:** primaries sharing an ID, an ID with no primary, a primary with nothing linked, an ID
    on a family that isn't in the database, and tag values out of sync with the primary. Rows with
    problems are red; **Only Rows With Problems** hides the rest, and **Search** filters by any text,
    families included. Elements without an ID get a row per family at the end, marked **(No ID)**.
  - **Select a row** to see which tag values differ from the primary's, and how many elements have each.
- **Fixing problems and editing links from the Linker tab:** the IDs live in the Revit model, so these
  buttons queue changes. **Send to Revit** hands them over: Revit asks **Apply**, **Later** or **Discard** in
  the project they were made for, makes them as one undo step, and sends the Linker table back, which
  refreshes the tab. **Clear Changes** drops what's queued.
  - **Assign Missing IDs:** every primary without an ID gets its next one (as Revit's Assign IDs).
  - **Renumber Duplicate Primaries:** for the selected IDs (or all), the oldest primary keeps the ID and the
    others get new ones.
  - **Sync Tag Values:** for the selected IDs (or all that are out of sync), linked elements copy their
    primary's tag values.
  - **Set Linker ID...:** gives the selected elements (or every element of a selected ID) an ID picked from
    the list or typed: this moves a linked element to another primary.
  - **Unlink:** clears the Linker ID of the selected linked elements. Primaries can't be unlinked; give one a
    new ID with Set Linker ID instead.
  - **Select in Revit:** selects the elements in Revit when the changes are applied.
- **What the add-in never does:** it never adds parameters to the project. A family without
  `IPS_LINKER_ID` isn't linked. The add-in names any family that has the parameter but isn't in the
  database.

### First use on an existing project: read-only audit

**Linker Table** (above) is a read-only overview to start from: it lists every Linker ID with its families
and problems, including IDs on families the database doesn't know. The checklist below is still the
manual, no-write first pass for matching them against the airflow spreadsheet. Do not use **Assign
IDs**, **Link Elements**, **Sync Linked Elements**, or **Sync Now** during the audit. If Revit asks to sync
when the project opens, choose **Later**.

1. Use the existing Space schedules and the external airflow spreadsheet to record the current
   `IPS_LINKER_ID` values and the corresponding 2D Space family/instances. Treat these IDs as stable
   external keys; do not regenerate or renumber them.
2. Record blanks, repeated IDs, and IDs whose family is not listed in DDM's Linker data. A repeated ID
   is a review item, not automatically an error: first establish whether the spreadsheet expects those
   elements to represent the same space.
3. Review, without saving changes, whether DDM's Linker data includes the Space family and the intended
   tag parameters. Confirm which element is the primary and which elements should copy its tags.
4. Stop if an ID is missing from the spreadsheet, appears on an unexpected family, or has an unclear
   primary. Resolve the mapping before running any command that writes to Revit.

**Important:** the current allocator only reserves IDs from families in DDM's Linker family map. Until
that is guarded, a new ID could collide with an existing ID on an unlisted family. The on-open prompt's
**Later** choice is safe; **Sync Now** writes values. Revit transactions provide Undo, but are not a
substitute for protecting the spreadsheet's existing IDs.

An exhaustive automated inventory should be a read-only report command in the Revit add-in, sharing the
Linker's rules—not a separate `GLoveMacros` script. The macro and add-in are separate implementations,
and the Linker currently lives in the add-in.

## Revit Schedule Macro

Saving the database also writes a Revit macro, `CreateSchedulesFromDatabase`. A copy always goes
next to the save as `<database>.cs`. Save also installs the macro in the user's own Revit
application macro module and builds that module, so the macro appears in Macro Manager.

**What each user needs (once):**

1. **A macro module.** If you don't have an application macro module yet, create one in Revit
   2025 or later: **Manage > Macro Manager > Application > Module**, language C#, any name.
2. **The .NET SDK,** from https://dotnet.microsoft.com/download. Save uses it to build the module.
3. **Pick the module.** Save picks it by itself when there's only one. With several, it asks
   once, or you can choose under **Revit Macro Settings**. The choice is remembered per user in
   `%APPDATA%\DesignDataManager\settings.json`.

**What Save does:**

- **Installs:** it writes the macro into the module's source folder,
  `%ProgramData%\Autodesk\Revit\Macros\<year>\Revit\AppHookup\<module>\Source\<module>`, as
  `CreateSchedulesFromDatabase.cs`. The code uses that module's namespace. Any older generated
  macro file there is removed, since two copies would stop the module building.
- **Builds:** it builds the module with `dotnet build`, in the background and after the other
  save files are written, so you can keep working. The build's errors, warnings and a summary
  appear in Messages when it finishes, and a failed build also pops up its errors. If you save
  again while it's building, that save's macro is installed and built once the build finishes.
- **Fixes the .NET version:** Revit updates can need a newer .NET than the module targets. Since
  Revit 2025.5 the API needs .NET 10, and a .NET 8 module fails with error CS1705. Save then
  switches the module to the needed version, keeps the old project file as `.csproj.bak`, and
  builds again. If that .NET SDK isn't installed, Messages says which one to install.

**Running it:** in Revit, open **Manage > Macro Manager**, select `CreateSchedulesFromDatabase`
under your module and click **Run**. If Revit was open when you saved and the macro doesn't
appear, restart Revit. To build by hand instead, open the module with **Edit** and press
**Ctrl+Shift+B**.

**The macro always builds your latest save.** Each run reads the schedules file Save writes
(`database.schedules.json`, next to the database), so new header groups, widths and other changes
apply even when Revit is still running an older build of the module. The data built into the macro
is used only if that file can't be read (for example, Dropbox hasn't synced it to this computer).
You still need to rebuild the module, or restart Revit, after updating DDM, to pick up new macro
code.

When it runs, the macro asks what to build:
- **Rebuild All Schedules** (the default) or **Rebuild Selected Schedules**. Pick schedules from
  the list; the search box narrows it, and **Select All** / **Clear** act on the schedules shown.
  Checking a schedule switches to Rebuild Selected. A ✓ marks schedules already in the project.
- **Override Existing Schedules** (on by default). On, a Revit schedule that already exists is
  updated in place. Off, it's left as it is, and the summary lists it as left unchanged; only
  missing schedules are created.

The project remembers which Revit schedules the macro built, even after a rename in the database
or in Revit. When a schedule's Revit name differs from the database name, the macro asks what to
do with it:
- **Use Database Name:** rename the Revit schedule and update it.
- **Keep Revit Name:** update the Revit schedule and leave its name. The macro asks again next run.
- **Leave Unchanged:** don't change this Revit schedule. Cancel does the same.
- **Create New Schedule:** build a new schedule with the database name. The old one stays in the
  project, no longer tracked.

Tick **Do the Same for the Rest** to apply the choice to every other changed name in that run. The
record belongs to one project: in another project, including a schedule copied there, schedules are
matched by name.

The dialog uses Windows Forms, so the first Save switches it on in the module's project file
(`<UseWindowsForms>`, without its automatic `using`s, so names such as `View` don't clash with
Revit's). The original project file is kept as `.csproj.bak`, and Messages says so.

Each schedule in the database becomes three Revit schedules:

| Revit schedule | Category | Columns |
| --- | --- | --- |
| `3D - {name}` | Multi-Category (model elements) | hidden columns hidden |
| `{name} - Working` | Detail Items | every column shown |
| `{name}` | Detail Items | hidden columns hidden |

- **Schedule Settings,** at the top of the schedule window:
  - **Schedule Filter:** the `IPS_GROUP_Schedule_Name` value. It defaults to the schedule's
    name and overrides that parameter for every family in the schedule. Each Revit schedule
    lists only the elements with that value; the filter column itself is hidden.
  - **Filter...:** opens a window laid out and worded like Revit's Filter tab (2026-12-22); a summary
    under the Schedule Filter shows the other rules.
    - **Filter by sheet,** then eight rules. The first is always `IPS_GROUP_Schedule_Name` equals the
      Schedule Filter (its value can be set here too). Each other rule ("And:") picks a column of the
      schedule (hidden columns too; not combined parameters), a condition offered for that column's data type
      (equals, does not equal, is greater than, contains, begins with, has a value and so on) and a value. A
      rule is available once the one above it filters by something; setting a rule to (none) drops the rules
      below it. Has a value and has no value take no value.
    - **Values** are typed as Revit shows them: numbers in the Revit project's units, Yes/No as Yes or No, a
      level or phase by its name.
    - **In Revit:** all three Revit schedules get these rules after the Schedule Filter. A rule whose column
      Revit can't schedule, or whose value Revit won't take, is left out and listed as a problem. Removing or
      renaming a column updates its rules.
    - **Sync with Revit (Changes):** rules or Filter by sheet changed in Revit show as a Filter row;
      accepting it takes Revit's rules. A rule on a column the database schedule doesn't have can't be
      accepted: add the column first.
  - **Sorting/Grouping...:** opens a window laid out and worded like Revit's Sorting/Grouping tab;
    a summary next to the button shows what's set.
    - **Sort by and three Then by levels:** each picks a column of the schedule (hidden columns too;
      not combined parameters, which Revit can't sort by), Ascending or Descending, and Header,
      Footer (Title, count, and totals; Title and totals; Count and totals; or Totals only) and
      Blank line. A level is available once the one above it sorts by something; setting a level
      to (none) drops the levels below it.
    - **Grand totals:** with the same choices, and a custom grand total title.
    - **Itemize every instance:** on by default.
    - **In Revit:** all three Revit schedules get these settings. A level whose column Revit can't
      schedule is left out and listed as a problem. Removing or renaming a column updates its level.
    - **Sync with Revit (Changes):** sorting changed in Revit shows as a Sorting/Grouping row; accepting
      it takes Revit's settings. Header groups changed in Revit (added, renamed, regrouped or removed)
      show as a Header Groups row; accepting it makes the schedule's groups Revit's. A group that comes
      from a section can't be changed this way: change the section. Needs the add-in from 2026-12-10.
  - **View Template:** the name of a schedule view template in the Revit project. It's applied
    to all three schedules after they're built. If the template controls fields or filters, its
    settings win. A name the project doesn't have is listed as a problem.
  - **Sheet Parts...:** for a schedule too wide for a sheet. Enter the sheet's usable width in
    inches and the schedule is also built as parts, `{name} (PART A)`, `{name} (PART B)`, ... Each
    part is a finished (Detail Items) schedule with every column, but the other parts' columns
    hidden, so its sorting, grouping and filter, and so its rows, are the same as the others'.
    - **Repeat on Every Part:** the columns every part shows, so its rows can be read: the tag
      column (one with TAG in its name or header) by default. Click to change.
    - **Breaks:** worked out from the width: as many columns as fit beside the repeated ones, never
      breaking up a section or a header group (2026-12-28): one that doesn't fit moves to the next part
      whole. A section wider than a whole part is broken at the edges of the sections inside it, else
      column by column. Click
      **Starts a Part** on a column to move a break; **Recalculate Breaks From Width** goes back to
      the worked-out ones. Breaks set by hand stay where they are when widths change; worked-out
      ones move with the widths. If you hide the column a part starts at, the part starts at the
      next shown column instead. The summary lists each part's columns and width, and flags a part
      wider than the sheet.
    - **Keeping them in step:** every change to the schedule (columns, headers, widths, sorting,
      notes) reaches the parts the next time you save and apply in Revit; there's nothing to edit
      in each part. A header or width changed on a part in Revit comes back through Review Revit
      Changes like one on the other schedules. The full `{name}` schedule is still built, and the
      schedule notes go on the last part only.
    - Fewer parts than before leaves the old last part in Revit, no longer updated: delete it.
- **Columns:** every column takes its header text, width and header groups from the database. To
  hide a column, tick its box in the **Hidden Column** row under the column headers in the
  schedule window.
- **Running it again** with Override Existing Schedules on updates the schedules it made
  before: their columns, filter and header groups are rebuilt to match the database, and the
  views keep their place on sheets.
- **When it finishes,** a dialog lists what was created, updated and left unchanged, plus any
  problems. Problems
  include a parameter that isn't loaded in the project's families, or a same-named schedule of a
  different category.

`tests/test_revit_schedule_macro_generator.py` builds the generated macro against the installed
Revit API (it needs Revit 2025+ and the .NET SDK; otherwise it's skipped), so a macro that won't
compile fails the tests.

## Schedule Sections

A section is a standard block of columns that many schedules share, such as electrical data. Change
the section and every schedule using it changes. Sections only change a schedule's columns: they never
add a parameter to the Revit project.

- **What a section decides:** which columns travel together, their order, their header groups and,
  optionally, their headers. Widths come from each parameter.
- **Section headers:** under a header group a short header is often enough, such as `QTY` under
  `COOLING COIL`. Click a column header in the section window to give the section its own header; leave it
  blank to use the parameter's Default Header.
  - Every schedule using the section shows the section's header, and a change to it reaches them all.
  - A schedule can still have its own header for a column, such as the MAU's `DESCRIPTION`. A change to the
    section's header doesn't overwrite it. When you link a section, the preview lists those headers; tick one
    to use the section's header instead.
  - In the Schedule Builder, clearing a header on a section column goes back to the section's header.
- **What it doesn't decide:** which columns a schedule shows. A schedule's own columns keep their shown or
  hidden state when it links a section; the section's hidden columns are only the default for columns the
  schedule gains from it.
- **Schedule Sections tab:** click **Add Section...**, or double-click a section. The window lays out its columns
  like the Schedule Builder: Header Group Level rows, column headers, a Hidden Column row, where each column is
  included from, and the parameters' defaults. On the right, tick the schedules that use it; those with
  the most of its columns are listed first. Long text wraps and rows grow to fit, except formulas, as in
  every table window.
- **Editing in the section window,** as in the Schedule Builder:
  - **Parameter rows:** click a cell to edit the parameter itself, such as its Default Header, Default Column
    Width or formula. This changes it everywhere, at once.
  - **Name:** click to swap the column for another parameter. The swap keeps the column's place, header
    groups and hidden setting. **Edit Parameter Instead...** opens the Parameter Name Builder to rename
    the parameter by the naming scheme.
  - **Header group name:** click it once to rename it.
  - **Saving:** swaps, renames and moves are part of the section, so they reach the schedules when you
    click **Apply Changes...**, which shows what changes in each schedule first.
  - **Close:** with unapplied changes, Close and the window's X ask first: Apply Changes..., Discard
    Changes or Keep Editing.
- **Start From Schedule...:** builds a section from an existing schedule. Pick a schedule, and the section gets:
  - its columns, in its order (columns the section already has stay where they are),
  - which of them are hidden,
  - its header groups over them. One over all of the section's columns becomes **Header Group Over All
    Columns**.

  The schedule is ticked on the right, so saving links it to the section; untick it to leave it alone.
  Then remove, add or move columns as usual.
- **Header groups:** **Header Group Over All Columns** is the one over the whole section. For more, click
  headers to select them and **Group Selected Headers**, as in the Schedule Builder; groups can sit inside
  one another but can't overlap. **Ungroup Selected Headers** removes the innermost group around the
  selected headers. Selecting every column and grouping sets the one over all columns.
- **Sections inside sections:** a section can include others, so `Pump` includes `Electric Motor`, which
  includes `Electrical Data`. Change `Electrical Data` and the preview lists every schedule it reaches, at any
  level. The outermost caption wins: `Electric Motor` shows one `MOTOR DATA` caption over its columns and
  the electrical ones, and `Pump`, having no caption, keeps `MOTOR DATA` and leaves its own columns ungrouped.
- **A section comes whole** (2026-12-23): a schedule using a section has every one of its columns, and
  hides the ones it doesn't want. **Hide Columns a Schedule Doesn't Have Yet** is on by default: the columns
  a schedule gains start hidden, so nothing new shows on its sheets. A schedule with none of the section's
  columns gets them shown or hidden as the section has them. Databases saved before this, where schedules
  left section columns out, get those columns back, hidden, when they open.
- **Preview Changes...** shows each schedule's columns now and after, and which header groups are replaced,
  trimmed or dropped. Nothing changes until **Apply Selected**. If a schedule shows a different header from
  the parameter's, a check lets you go back to the parameter's.
- **In the Schedule Builder:** **Add Section...** adds a whole section after the selected column. **Remove
  Parameter** on a section's column asks: **Hide in This Schedule**, or **Remove From Section**, which takes it
  off every schedule using the section.
  - **Section rows:** above the header groups, a coloured band over each section's columns names it, and the
    column headers under it are tinted the same colour. Sections inside a section sit on the rows below it, one
    row per level, like the Header Group Level rows (**Section Level 2** over **Section Level 1**): `Electric Motor` on
    top, `Electrical Data` under its columns. A header takes the innermost section's colour, and a band's name
    stays in view while you scroll. The section window shows the same rows: the section itself on top, the
    sections inside it below. Clicking a band selects its columns; only the top band (the section the schedule
    uses) can be stopped or removed from the schedule. Columns of the schedule's own stay white. Hover over
    a band to see the section's caption, the sections inside it and how many of its columns are hidden here.
  - **Click a band** to select the whole section. **Right-click** it for **Open Section...**, **Show All
    Columns Here**, **Hide All Its Columns Here**, **Stop Using Section (Keep Columns)...** (the columns stay as
    the schedule's own) and **Remove Section From Schedule...**.
  - **A section moves as one:** with any of its columns selected, **◀ Move Left** and **Move Right ▶** move the
    whole section past the next section, header group or column. If only some of one section's columns are
    selected, DDM asks: **Move Whole Section**, or **Move Inside Section**, which changes the order in the
    section for every schedule using it.
- **Who owns what:** the section owns its columns, their order, its caption and groups, its column headers,
  and which new columns start hidden. The schedule owns where the section sits, which of its columns it shows or hides,
  and its own headers, widths, hidden columns, unit formats and captions. **ⓘ Override Rules** says the same.
- **From Revit (Sync with Revit):** changes to a section's columns stay in that schedule: a removed column is
  hidden there (the next build puts it back hidden), and a changed header, width, hidden setting or group caption becomes the schedule's own. A column
  added in Revit inside a section goes just after it, as the schedule's own. Keeping Revit's order inside a
  section changes the section for every schedule using it; the row's Details say which section and how many
  schedules.
- **Editing a section's columns in the Schedule Builder:** when an edit touches a section, DDM says which
  section it is and which schedules use it, then asks:
  - **Header text:** **This Schedule Only** gives this schedule its own header. **Update Section** changes the
    section's header for every schedule using it. Clearing a header doesn't ask: it goes back to the
    section's header.
  - **Renaming one of its header groups:** **This Schedule Only** shows your caption in this schedule, and
    the other schedules keep the section's. **Update Section** renames it in the section for every schedule,
    including this one. Renaming it back to the section's caption returns this schedule to the section's.
    If the section later renames that group, the section's new caption replaces this schedule's own.
  - **Grouping headers (Group Selected Headers) over columns all in one section:** **This Schedule Only** adds the
    group to this schedule, and it stays through later changes to the section. **Update Section** adds it to the
    section for every schedule using it. If this schedule hides some of the section's columns between the
    ones you picked, the section's group covers them too.
  - **Moving columns inside the section, or ungrouping one of its header groups:** only the section can
    change these, so you choose **Update Section** or **Cancel**.
  - **No question:** hiding or showing a column, and removing one, are for this schedule only.
  - **Discard:** Update Section changes other schedules too, but it's still one of the Builder's held edits,
    so Discard undoes it everywhere.
- **Rules:** a parameter can be in only one section of a schedule. If you don't accept an edit for a schedule,
  it keeps its columns and stops using its section. Deleting a section leaves its columns as ordinary ones,
  and any section including it lists them directly. Adding a section takes over any section inside it that
  the schedule already uses.

## Combined Parameters

A combined parameter is one schedule column that joins several parameters, as Revit's combined
parameters do. `TAG` joins the five tag terms, with a `-` before terms 2 and 4, so it reads like `HW-P-1A`.
It's only a column: no family holds it, it isn't in the shared parameter file, and Revit works out its value.

- **Combined Parameters tab:** click **Add Combined Parameter...**, or double-click one. Give it a name, a
  column header and width, then add the parameters to combine, in order. Select rows to set their
  **Prefix**, **Suffix** and **Separator** (the separator goes before the next part); spaces count.
- **Using it:** **Add Parameter...** in the Schedule Builder lists combined parameters too, and a section can
  list one. When adding a section, a schedule with all of a combined parameter's parts counts as having it.
- **In the Schedule Builder:** its column shows its pattern in the Formula row, and each family's row shows
  the value its Default Values come to. Header, width and hidden work like any column.
- **Renames and deletes:** renaming a part parameter updates it. Deleting one drops that part; a combined
  parameter with no parts left shows an error. Deleting a combined parameter takes it out of every schedule
  and section.

## Drop-Down Lists

Every drop-down list can be searched: start typing, and a list under the box shows only the choices
containing what you typed. Choices that start with it come first, and case doesn't matter.
- **Picking:** use Up and Down to move, then Enter, or click a choice.
- **Escape** closes the list.
- **The arrow** shows the same narrowed choices.
- **Lists of fixed choices** only take one of them. If you leave the box, or click anything else such
  as OK, with text that isn't a choice, the box takes the only match, or goes back to its previous
  value.
- **Lists that allow new values,** such as the name terms in the Parameter Name Builder, keep whatever
  you typed.

## Scrolling, Copy and Paste

- **Mouse wheel:** scrolls the table or list under the pointer, including the Schedule Builder's
  grid and the section window's schedule list. Hold Shift to scroll sideways.
- **Schedule Builder, family and section windows:** click a cell, then Ctrl+C copies it. With
  column headers selected, it copies their parameter names. Ctrl+V pastes into the clicked cell
  as if you had typed it there, so the usual prompts and checks apply; a formula cell opens the
  Formula Builder with the pasted text. From a block copied in Excel, only the first value is used.
- **Main tabs:** Ctrl+C copies the clicked cell, or the selected rows (tab-separated, ready for
  Excel) when several are selected. On the Parameters and Families tabs, Ctrl+V pastes into the
  clicked cell.
- **Right-click** a cell for Copy and Paste (and Copy Rows on the main tabs).
- Pasting into an empty box replaces its gray hint.

## Undo and Redo

- **Buttons and keys:** every window that changes the database has **↶ Undo** and **Redo ↷** buttons.
  Ctrl+Z undoes and Ctrl+Shift+Z redoes. While you're typing in a text box, the keys stay with the box.
- **One shared history:** each change to the database is one step, whichever window made it, so Undo in
  any window steps back the last change anywhere. DDM keeps the last 100 steps. Making a new change after
  an undo drops the steps you could have redone. Loading or importing a database starts a new history.
  Save doesn't, so you can undo past a save, and DDM then shows unsaved changes.
- **After an undo or redo, open windows catch up:**
  - The main tabs redraw.
  - The Schedule Builder and Family Details reopen in place, on the same schedule or family.
  - The section and Combined Parameter windows keep your unsaved draft.
  - Tool windows that read the database when they opened close, with a note in Messages: Review Revit
    Changes, Column Widths, Import Schedules, Header Groups From Revit, Sheet Parts and Schedule Notes.
    Open them again.
- **Schedule Builder:** its edits are steps like any other, and Apply and Discard work as before.
- **Section window:** until you apply, Undo and Redo step through your draft (moves, swaps, headers,
  groups, hidden columns). With no draft steps left, they act on the database. Applying a section change
  is one step.
- **Short prompts,** such as pickers and name boxes, have no undo: nothing changes until you press OK.

## Formula Builder

Clicking (or double-clicking) a formula anywhere (the Default Formula column on the Parameters
tab, or a Default Formula row in a schedule or family window) opens the **Formula Builder**. In the
Schedule Builder, where long values wrap and make their row taller, Default Formula rows stay one
line high: a long formula is cut short with "…", and clicking it shows it whole.

Where a formula is in use, the Type/Default Value shows **Formula in Use** and can't be edited, as in
Revit, where a formula sets the value. In the schedule and family windows it's grayed out. On the
Parameters tab only the text changes, because that table can't gray out a single cell. In Apply to
All Families it shows only when every family uses a formula. Clear the formula to enter a value again.

**A family with no formula.** A family's Default Formula left blank uses the parameter's Default Formula.
To give one family no formula even though the parameter has one, open its Default Formula and click **No
Formula**. The cell then shows **(No Formula)**, its Type/Default Value can be edited, and RF Tools gets an
empty formula for that family. **Clear** and Save go back to the parameter's formula. The button is
there for families, including Apply to All Families, but not for the parameter's own Default Formula.

The Formula Builder:

- Type the formula, or double-click a parameter or function to insert it at the cursor. The
  operator buttons insert `+ - * / ^ = < > & ( ) ,` and **"Text"** a pair of quotation marks.
- In a family's row, the list offers that family's parameters; in Apply to All Families, the
  parameters of every family in the schedule.
- It checks the formula as you type and lists what's wrong. **Save** is only available for a valid
  formula: correct syntax, only real parameters, not the parameter itself, text (quotation marks or
  `&`) only in a Text parameter's formula, for a family, only parameters the family has, and no
  loop (A uses B and B uses A, checked with the family's own formulas in a family row).
- A blank formula is allowed: Save clears it. **Clear** empties the box; **Cancel** changes nothing.

## Deleting

- **Parameters tab, Delete Parameters...:** deletes the selected parameters from the database. The
  question lists the families, schedules, sections and combined parameters that lose them, and the
  formulas that use them (which then show an error). Revit keeps the shared parameter where it's
  already loaded.
- **Families tab, Duplicate Family...:** copies the selected family. Name the copy (it starts as "Name Copy");
  it gets the family's codes, categories, description, Linker role, parameters and its own Default Values,
  Formulas, Group Under and Instance or Type, and goes right after the original. Tick **Also Add It to the
  Schedules This Family Is On** to put it on those schedules too, with the same Schedule Default Values.
- **Families tab, Add Family...:** adds a family to the database. Pick its Revit Category, Client,
  Country, Category 1 and 2 (or Add New...) and type a Description; the Name is built from them with
  the Family Name Builder's format until you type over it. **Parameters From** (optional) gives it
  another family's parameters. Then add it to schedules in the Schedule Builder.
- **Families tab, Delete Families...:** deletes the selected families and takes them off their
  schedules.
- **Families tab, Parameters column:** each family's parameters (how many, then their names, so
  Search finds families by parameter). Click the cell, or select a family and click **Family
  Parameters...**, for the Family Parameters window: the family's parameters on the left, the
  database's other parameters on the right, each with a Search box. Select and click **Add** or
  **Remove** (or double-click one); green are to be added, red to be removed. Nothing changes until
  **Save**, which asks before removing. Removed parameters stay in the database, and the family's
  Default Values for them go.
- **Schedules tab, Delete Schedules...:** the macro stops making them; schedules it already made
  stay in Revit until deleted there.
- Changing a parameter's **Data Type** asks first. Revit ties a shared parameter's GUID to its data type,
  so normally the parameter gets a new GUID.
  - **Yes** (the default): change the data type and assign a new GUID.
  - **No**: change the data type but keep the current GUID. A second warning asks you to confirm, because
    families and projects that already have the parameter under its old data type will clash. Only keep
    the GUID if none has it yet, or you'll replace it in each one.
  - **Cancel**: keep the current data type.

## Families: Codes and Names

On the Families tab, one click on a cell edits it in place; one click on a **Name** opens the Family
Name Builder (below). Double-click does nothing.

A family's **Client**, **Country**, **Category 1** and **Category 2** are picked from dropdowns
listing every one already in the database. To add one that isn't listed, choose **Add New...** and
enter its name and code. The **Client Code**, **Country Code**, **Category 1 Code** and
**Category 2 Code** columns show their abbreviations, for example IPS, US, EQUIP and AHU. A code
belongs to the client (country, ...), not the family, so editing it on one family changes it for
every family with that client. Each code must be unique within its kind.

**Category Code** belongs to the Revit category: **3D** for categories placed in floor plans
(Mechanical Equipment, Duct Accessories, ...), **2D** for those on drafting views (Detail Item,
Generic Annotation, ...), and blank for categories used in both (Multi-Category Tags). Several
categories share a code; editing it on one family changes it for every family of that category.

**Parameter Name Builder:** one click on a Name on the Parameters tab opens it, and **Add
Parameter...** opens it to add a new one. It works like the Family Name Builder below. The terms
are Company Code, Parent Category, Child Category, Descriptor, Clarifier and Units, each with
**Use**, a **Prefix**, a **Suffix** and ▲▼ to reorder it, in one format shared by every parameter.
The default format reproduces the master workbook's names, e.g. `IPS_SPACE_Air_ExhOccMax_CFM`:
nothing separates Descriptor from Clarifier, so a Clarifier like `_TermUnit` brings its own
underscore. Parameters have no other place for their terms, so the Values are edited here: Company
Code, Parent Category, Child Category and Units list the values already in use, and typing adds a
new one. Names over 30 characters get the workbook's long name warning.
- **Rename This Parameter** saves the terms and the format, and renames the parameter if the
  **New Name** differs, asking about the GUID as any parameter rename does. Opening a parameter and
  saving with nothing changed changes nothing.
- Changing the format doesn't rename other parameters. There's no rename-all: when a parameter is
  next opened, the builder shows the name the new format gives it.
- A parameter without recorded terms shows a guess from its name.
- A new parameter's defaults are set in the builder, as on the Parameters tab: Data Type, Default Group
  Under, Instance or Type, Default Header, Type/Default Value, Default Formula (type it, or use **Formula
  Builder...**), Default Column Width and Default Unit Format (**Unit Format...**, for types with units
  only). Anything left blank stays unset. A formula greys out the Type/Default Value, since in Revit a formula
  sets the value. A formula with a mistake is refused before the parameter is added.
- **Duplicate Parameter...** (called Copy Parameter... before 2026-12-28), next to Add Parameter... on the Parameters tab, opens the same window filled in from
  the selected parameter: its name terms and every default. Change a term or the New Name (the copy needs a
  name of its own), adjust anything else, and click Add Parameter. The copy gets its own GUID. The button is
  grayed out unless exactly one parameter is selected.

**Family Name Builder:** builds a family's name from its terms: Client Code, Country Code,
Category 1 Code, Category 2 Code, Description, Category Code, and the Category 1 and Category 2
names. Each term has **Use**, a **Prefix**, a **Suffix** and ▲▼ to reorder it. A used term adds
Prefix + value + Suffix; a blank value is left out with its prefix and suffix, and the first term
in a name has no prefix, so prefixes work as separators. The default format reproduces the master
workbook's names, e.g. `IPS-US_CTRL_Device_Pilot Light_2D`. The **New Name** can be edited before
renaming.
- **Rename This Family** renames the family and saves the format.
- **Rename All Families to Match...** lists the families whose names differ from the format and
  renames them after you confirm. Families whose new name would be blank, or the same as another
  family's, are left as they are and listed in Messages. Only names in the database change.

The format (order, prefixes, suffixes) is shared by every family and saved in the `.ddm.json`
database (not in the CSV copy).

## Overriding Default Values

A parameter's default value, formula and Group Under can be overridden for a family, and its
default value can be overridden for a family in one schedule. The family and schedule windows show
all of this in one table, and their **ⓘ Override Rules** button explains it in the GUI. The
explanation is kept in `OVERRIDE_RULES` in `ddm_gui.py`, so keep it in step with this section.

**Three levels**

| Level | Set on | Applies to |
| --- | --- | --- |
| Parameter Default Value | the parameter | every family and schedule that doesn't override it |
| Family Default Value | one family | that family, in every schedule it's in |
| Schedule Default Value | one family in one schedule | that family, in that schedule only (Instance parameters only) |

**Type parameters** (2026-12-28): a Type parameter's value belongs to the family type, so it's the same in
every schedule. The row is called **Type/Default Value**. In a schedule, editing it for a Type parameter sets
the family's own value (its Family Default Value), which every schedule the family is in uses, and which the
RF Tools export writes. Schedule Default Values saved earlier on Type parameters move to their families when
the database opens (unless the family already has a different value; Revit never used them).

**Which value wins:** the most specific one. A Schedule Default Value beats a Family Default
Value, and a Family Default Value beats the Parameter Default Value. If you clear an override
(delete the value and save), the level above shows through again.

**What can be overridden:**
- **Type/Default Value:** at all three levels (a Type parameter's at the Parameter and Family levels only).
- **Formula, Group Under and Instance or Type:** at the Parameter and Family levels only. They
  describe the family, so in a schedule a family's row sets the family's own, which every schedule
  it's in uses.

**Reading the tables:**
- **Black text:** set at this level.
- **Gray text:** inherited from the level above.
- **Bold text** (schedule window): the value the schedule ends up using. A family's cell is bold
  when the schedule or the family sets its own value; the Parameter cell is bold when a family
  falls back to the parameter's (or the schedule has no family with that column). The Default
  Header is bold unless the schedule overrides the column's header.
- **White cell:** editable. Shaded cells are labels.
- **Shaded value cell:** doesn't apply, because the family doesn't have that parameter. In a
  schedule, an **Add Parameter to Family** button adds the missing parameter to the family, and
  **Add All Parameters** under the family's name adds every column it's missing at once.
- **In This Family** (Schedule Builder, each family's first row): **Remove** where the family has the
  column's parameter, **Add Parameter to Family** where it doesn't, and **Common** for the IPS_GROUP_*
  parameters every family has. **Remove** asks first, then takes the parameter out of the family everywhere,
  with the family's own Default Value, Formula, Group Under and Instance or Type for it and its Schedule
  Default Values. The parameter stays in the database, and the column stays on the schedules, empty for this
  family. Right-click a family's cell for the same Remove (or Add). **Edit Parameters...** under the family's
  name opens the Family Parameters window, to add or remove several at once.
- **Column Width (in)** (Schedule Builder, Schedule section): this column's width in this schedule
  only. Click it and type a width. It's gray while it's the parameter's; clear it to go back to that.
- **Default Column Width (in)** (Schedule Builder, Parameter section): the parameter's own width, used
  by every schedule that doesn't set its own.
- **Data Type** (schedule and section windows, Parameter section): the parameter's data type, in gray, for
  information only. Change it on the Parameters tab, which asks about the GUID. A combined column shows
  Combined.
- **Default Header** (schedule window, Parameter section): the parameter's own header text, which
  a column uses unless the schedule overrides it (click the column header and type). Gray means
  the parameter has none, so the header is its name.
- **Parameter section in the schedule window:** click a cell to edit the parameter itself
  (Name, Default Header, Type/Default Value, Formula, Group Under, Instance or Type). It changes the
  parameter for every family and schedule, as editing it on the Parameters tab does; a rename
  asks about the GUID first. In the family window the section is read-only.

To edit a cell, click it in the schedule window (double-click it in the family window) and type.
Enter or clicking away saves, Tab moves to the next cell, and Escape cancels.

**Apply, Discard Changes and Close** (Schedule Builder, bottom):
- **Edits show at once in the Builder,** and the values you type are checked as you enter them (a bad
  width, a taken name, a formula that isn't valid). The check of the whole database and the main tabs
  and messages wait until you click **Apply**; "Unapplied Changes" shows until you do. This keeps the
  Builder quick.
- **Discard Changes** puts the database back as it was when the Builder opened, or as of the last Apply,
  and reopens the Builder.
- **Close** with unapplied changes asks Apply, Discard Changes or Keep Editing.
- **Status and Validation** at the top of the Builder show the result of the last Apply.
- **Changes redraw the table in place:** editing a Default Header or Default Column Width, renaming a
  parameter, and adding, removing or moving columns and families. The window stays, with its scroll
  position and selected columns. Only renaming the schedule, Discard Changes, and adding the first column
  to an empty schedule rebuild the window (keeping its place and your unapplied changes).

**Apply to All Families rows:** in a schedule, these rows are a shortcut, not another level. They set
every family in the schedule that has that column:
- **Type/Default Value** becomes each family's Schedule Default Value, in this schedule only; for a Type
  parameter, each family's own value.
- **Formula** and **Group Under** become each family's Family Default Formula or Group Under.
  Revit keeps these in the family, so they change the family in every schedule it's in.
- **Instance or Type** (a drop-down) sets each family's own Instance or Type the same way.

**Instance or Type:** each family can make a parameter Instance or Type, whatever the parameter's
own setting. Set it in the family window, or in a schedule on the family's row or the Apply to
All Families row; both set the family itself, so every schedule it's in uses it. Blank uses the
parameter's. The RF Tools export (`.rfps`) uses each family's own Instance or Type, Default
Value, Formula and Group Under, and the CSV keeps them on the family's link rows.

**RF Tools exports:** Save writes two. `database.rfps` has one template per family, with the
family's own parameters and settings. `database_schedules.rfps` keeps the older layout: one
template per schedule, named after it, with the schedule's columns and each parameter's own
settings. Combined parameters are left out of both, since they aren't Revit parameters.

Each cell shows the shared value, **(Varies)** when the families differ, or blank when none is
set. Leaving a (Varies) cell unchanged changes nothing.

**Where else to override:** after you change a Family or Schedule Default Value, a prompt asks
where else it should go.
- **From a schedule:** pick other families in the same schedule to get the same value.
- **From a family:** pick schedules that family is in to get the same value.
- **Override Parameter Default Value?** makes the value the parameter's default for everything
  that doesn't override it.

Formula and Group Under changes offer only the parameter checkbox, because schedules can't hold
them.

**Renames:** overrides follow parameter and family renames. That includes parameter names used
inside formula overrides.

The model behind this is `Catalog.apply_override` and `Catalog.resolved_value` in
`revit_parameter_manager.py`. For how the model fits together, see
`parameter_model_overview.md`.

