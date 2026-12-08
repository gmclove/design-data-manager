# Consolidation review (2026-12-04)

A review of repeated code and chances to consolidate, saved for later (user, 2026-12-04). Items 1-3
and 6 are done, 4 half; the rest isn't yet. Suggested order: 1, then 2 and 3, then 6; 5 needs the user's decision first. About 21,400 lines
at the time (Python app and C# add-in).

1. **Done 2026-12-07.** **The schedule data reaches Revit two ways, and the macro's copy has drifted (a bug).** The add-in reads
   the schedules file as JSON; the macro gets the same data as C# literals written by
   `revit_schedule_macro_generator.py` (`_spec_source`, `_sorting_source`, `_schedule_optional_source`,
   about 150 lines). That copy never passes `format_options`, so the macro builds every column with project
   formats; sheet parts had to be added to it by hand. Fix: embed the same JSON in the macro and have it call
   `DdmScheduleData.Parse`, then delete the literal-writing code.
2. **Done 2026-12-07.** **The add-in repeats itself** (`revit-addin/Shared/ScheduleRoutine.cs`): a schedule's Revit schedules
   (model, working, finished, sheet parts) listed 6 times; the header/width/format check 3 times
   (`DdmMatches`, `DdmOtherRolesMatch`, `DdmSheetPartsMatch`); reading a field's format 3 times; "skip
   formula/percentage fields" 6 times. One helper each. The 3D/Working width bug (changelog 2026-12-04) came
   from one of these copies differing.
3. **Done 2026-12-07** (the section pickers left as they are: rich rows, not a table). **Checklist pop-ups are built by hand each time**: Column Widths From Revit, Import Schedules From Revit,
   Review Revit Changes, the section pickers. Each repeats the table and scrollbar, the check column, Select
   All/Deselect All, a count, OK/Cancel. Review Revit Changes shows `[x]`, the rest ☑. One checklist table in
   `table_view.py` would save 40-60 lines per window and keep them consistent.
4. **Half done 2026-12-07** (the folder prompt is shared; the column matching isn't yet). **Small duplicates from 2026-12-04**: the "find the export folder or ask for one" prompt is the same in
   `ddm_widths.py` and `ddm_schedule_import.py`; matching a Revit column to a parameter by GUID then name is in
   both `revit_widths.py` and `revit_schedule_import.py`.
5. **The database is saved two ways and they've drifted.** JSON (`to_dict`/`from_dict`) is the database; the
   readable CSV (`ddm_tables.py`, 723 lines) is a second full copy of the format that can also be opened as a
   database, and it already lacks schedule notes and sheet parts. Needs the user: make the CSV export-only, or
   generate it from the JSON.
6. **Done 2026-12-07** (ddm_gui.py 5,814 -> 3,413 lines). **`ddm_gui.py` is 5,743 lines, 345 methods.** Largest: `OverrideTable` (~920 lines), `_open_schedule_window`
   (387), `_open_unit_format_editor` (178), `_open_sorting_window` (155). Move the Schedule Builder into its own
   module (as the other windows' mixins are); a pure move, low risk.
7. **Minor**: the three delete flows (parameters, families, schedules) share most of their steps; window setup
   (Escape, OK/Cancel, sizing) is written about 12 times. Worth doing only with 3.
8. **Python/C# shared constants** (3D prefix, Working suffix, filter parameter, width tolerance) are defined in
   both languages, which can't be avoided; a test that they match (as for the version numbers) would catch drift.

Already fine: the Family and Parameter Name Builders share their terms table; the main tabs share one table
builder.
