// Shared by the Design Data Manager's Revit add-in and the schedule macro it generates; edit it
// here. The macro generator (revit_schedule_macro_generator.py) copies it into the macro.
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.ExtensibleStorage;
using Autodesk.Revit.UI;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Drawing = System.Drawing;
using WinForms = System.Windows.Forms;

namespace DesignDataManager.Schedules
{
    /// <summary>
    /// Builds the database's schedules in a Revit project, and exports the column widths of the
    /// project's own schedules. The add-in and the macro both run it.
    /// </summary>
    public sealed class DdmScheduleRoutine
    {
        private const string DdmTitle = "Schedule Generator";

        // A schedule lists the elements whose value of this parameter is the schedule's filter value.
        private const string DdmFilterParameter = "IPS_GROUP_Schedule_Name";
        private const string DdmModelPrefix = "3D - ";
        private const string DdmWorkingSuffix = " - Working";

        // The version of the snapshot SendSchedules writes (read by revit_sync.py).
        private const int DdmSyncVersion = 1;


        // Which of a database schedule's three Revit schedules this is, in the project's record.
        private const string DdmModelRole = "Model";
        private const string DdmWorkingRole = "Working";
        private const string DdmFinishedRole = "Finished";
        // Sheet part N of a schedule too wide for a sheet, in the project's record: "Part 1", "Part 2", ...
        // (its Revit name, "name (PART A)", comes from the schedules file).
        private static string DdmPartRole(int number) => "Part " + number;

        // The database's schedules, and the notes on database schedules left out.
        private readonly DdmSchedule[] DdmSchedules;
        private readonly string[] DdmGeneratorNotes;
        // Which families are linked copies, and the schedules each family is on (user, 2026-12-28): for the
        // schedule name on elements (DdmUpdateElementScheduleNames). Empty with an older schedules file.
        private readonly DdmLinkerData DdmLinker;
        private readonly Dictionary<string, string[]> DdmFamilySchedules;

        public DdmScheduleRoutine(DdmSchedule[] schedules, string[] notes, DdmLinkerData? linker = null,
            Dictionary<string, string[]>? familySchedules = null)
        {
            DdmSchedules = schedules;
            DdmGeneratorNotes = notes;
            DdmLinker = linker ?? DdmLinkerData.Empty;
            DdmFamilySchedules = familySchedules ?? new Dictionary<string, string[]>();
        }

        /// <summary>
        /// Which data and code did the build, ending its summary (2026-12-14): an older macro or data
        /// file in use is then plain to see.
        /// </summary>
        public string DataLabel { get; set; } = "";

        /// <summary>
        /// Create or update three Revit schedules for each database schedule chosen: a
        /// multi-category model schedule ("3D - name"), a Detail Items working schedule showing
        /// every column ("name - Working") and a Detail Items schedule with hidden columns
        /// hidden ("name"). A dialog asks which schedules to build and whether to override
        /// schedules that already exist. The project records which Revit schedules are which, so
        /// a rename on either side finds the same schedules, and the macro asks what to do.
        /// </summary>
        public void CreateSchedules(Document? doc, IntPtr owner, IEnumerable<string>? preselected = null)
        {
            if (doc == null)
            {
                TaskDialog.Show(DdmTitle, "No active Revit document is open.");
                return;
            }

            var tracker = new DdmTracker(doc, DdmSchedules);
            DdmChoice? choice = DdmAskWhatToBuild(doc, tracker, owner, preselected);
            if (choice == null)
            {
                return;
            }
            TaskDialog.Show(DdmTitle, DdmBuild(doc, tracker, DdmSchedules.Where(spec => choice.Names.Contains(spec.Name)), choice.OverrideExisting));
        }

        /// <summary>
        /// Build or update the three Revit schedules of each of <paramref name="specs"/>; returns the
        /// summary to show. The finished schedule's spec is remembered as the last sync.
        /// </summary>
        private string DdmBuild(Document doc, DdmTracker tracker, IEnumerable<DdmSchedule> specs, bool overrideExisting)
        {
            var created = new List<string>();
            var updated = new List<string>();
            var renamed = new List<string>();
            var namePrompt = new DdmNamePrompt();
            var skipped = new List<string>();
            var problems = new List<string>(DdmGeneratorNotes);
            ElementId detailItems = new ElementId(BuiltInCategory.OST_DetailComponents);
            List<DdmSchedule> chosen = specs.ToList();
            // The elements first, so the schedules built next list the right ones.
            string elementSummary = DdmUpdateElementScheduleNames(doc, tracker, chosen, problems);

            foreach (DdmSchedule spec in chosen)
            {
                DdmBuildSchedule(doc, tracker, namePrompt, DdmModelRole, DdmModelPrefix + spec.Name, ElementId.InvalidElementId, spec, true, overrideExisting, created, updated, renamed, skipped, problems);
                DdmBuildSchedule(doc, tracker, namePrompt, DdmWorkingRole, spec.Name + DdmWorkingSuffix, detailItems, spec, false, overrideExisting, created, updated, renamed, skipped, problems);
                DdmBuildSchedule(doc, tracker, namePrompt, DdmFinishedRole, spec.Name, detailItems, spec, true, overrideExisting, created, updated, renamed, skipped, problems);
                // Sheet parts: finished schedules that each hide the other parts' columns; the notes
                // go on the last part only.
                for (int index = 0; index < spec.SheetParts.Length; index++)
                {
                    DdmSheetPart part = spec.SheetParts[index];
                    DdmBuildSchedule(doc, tracker, namePrompt, DdmPartRole(index + 1), part.Name, detailItems, spec, true, overrideExisting, created, updated, renamed, skipped, problems,
                        new HashSet<string>(part.Columns), index == spec.SheetParts.Length - 1);
                }
            }

            string message = $"Created {created.Count} schedule(s), updated {updated.Count}.";
            if (elementSummary.Length > 0)
            {
                message += "\n\n" + elementSummary;
            }
            if (renamed.Count > 0)
            {
                message += $"\n\nRenamed {renamed.Count} to the database's name:\n" + DdmShortList(renamed);
            }
            if (skipped.Count > 0)
            {
                message += $"\n\nLeft {skipped.Count} existing schedule(s) as they were:\n"
                    + DdmShortList(skipped);
            }
            if (problems.Count > 0)
            {
                message += "\n\nProblems:\n" + string.Join("\n", problems);
            }
            if (DataLabel.Length > 0)
            {
                message += "\n\n" + DataLabel;
            }
            return message;
        }

        /// <summary>
        /// Keep the schedule name on elements right for <paramref name="specs"/> (user, 2026-12-28), in one
        /// transaction, before the schedules are built:
        /// 1. Renames: a schedule whose filter value changed since the last sync takes its elements along; every
        ///    element with the old value gets the new one.
        /// 2. Primaries only: a linked Detail Item (a tag-only copy on another diagram) has a database schedule's
        ///    name cleared, so data schedules list only primaries. 3D model elements keep theirs (the "3D - name"
        ///    schedules list them), and so does a linked family that is itself on a database schedule.
        /// 3. New elements: a primary with a blank schedule name gets the schedule of a family on exactly one.
        /// Returns the summary lines (blank when nothing changed); elements it can't change go to problems.
        /// </summary>
        private string DdmUpdateElementScheduleNames(Document doc, DdmTracker tracker, List<DdmSchedule> specs, List<string> problems)
        {
            // Old filter value -> new, from the last sync; a value two schedules both left is ambiguous: left alone.
            var moves = new Dictionary<string, string>(StringComparer.Ordinal);
            var ambiguous = new HashSet<string>(StringComparer.Ordinal);
            foreach (DdmSchedule spec in specs)
            {
                string old = DdmSyncedFilterValue(tracker.Synced(spec.Guid));
                if (old.Length == 0 || old == spec.FilterValue || spec.FilterValue.Length == 0)
                {
                    continue;
                }
                if (moves.ContainsKey(old))
                {
                    ambiguous.Add(old);
                }
                moves[old] = spec.FilterValue;
            }
            foreach (string old in ambiguous)
            {
                moves.Remove(old);
                problems.Add($"Elements named for schedule '{old}' weren't moved: two schedules were called that.");
            }
            // The database's schedule names, now and before: only those are cleared from linked copies.
            var databaseNames = new HashSet<string>(DdmSchedules.Select(spec => spec.FilterValue).Where(name => name.Length > 0),
                StringComparer.Ordinal);
            databaseNames.UnionWith(moves.Keys);
            // Schedules being built, by GUID: a blank is filled only for a family on exactly one of the database's
            // schedules, and only when that one is among them.
            var building = new Dictionary<string, string>();
            foreach (DdmSchedule spec in specs)
            {
                building[spec.Guid] = spec.FilterValue;
            }
            ElementId detailItems = new ElementId(BuiltInCategory.OST_DetailComponents);

            var sets = new List<(Parameter Parameter, string Value)>();
            int renamedCount = 0, clearedCount = 0, filledCount = 0, readOnly = 0;
            foreach (FamilyInstance instance in new FilteredElementCollector(doc).OfClass(typeof(FamilyInstance)).Cast<FamilyInstance>())
            {
                Parameter? parameter = instance.LookupParameter(DdmFilterParameter);
                if (parameter == null || parameter.StorageType != StorageType.String)
                {
                    continue;
                }
                string value = parameter.AsString() ?? "";
                string family = instance.Symbol?.FamilyName ?? "";
                bool linked = DdmLinker.Families.TryGetValue(family, out DdmLinkerFamily? info) && !info.IsPrimary;
                bool detailItem = instance.Category != null && instance.Category.Id == detailItems;
                // A linked family that is itself on a database schedule (such as the distribution boxes on
                // utility diagrams) keeps its elements' schedule name: that schedule lists them.
                bool scheduledItself = DdmFamilySchedules.ContainsKey(family);
                string? wanted = null;
                int kind = 0;  // 1 renamed, 2 cleared, 3 filled
                if (linked && detailItem && !scheduledItself)
                {
                    if (value.Length > 0 && databaseNames.Contains(value))
                    {
                        wanted = "";
                        kind = 2;
                    }
                }
                else if (value.Length > 0 && moves.TryGetValue(value, out string? moved))
                {
                    wanted = moved;
                    kind = 1;
                }
                else if (value.Length == 0 && !linked && DdmFamilySchedules.TryGetValue(family, out string[]? guids)
                    && guids.Length == 1 && building.TryGetValue(guids[0], out string? only) && only.Length > 0)
                {
                    wanted = only;
                    kind = 3;
                }
                if (wanted == null)
                {
                    continue;
                }
                if (parameter.IsReadOnly)
                {
                    readOnly++;
                    continue;
                }
                sets.Add((parameter, wanted));
                if (kind == 1)
                {
                    renamedCount++;
                }
                else if (kind == 2)
                {
                    clearedCount++;
                }
                else
                {
                    filledCount++;
                }
            }
            if (sets.Count > 0)
            {
                using var tx = new Transaction(doc, "Schedule names on elements");
                tx.Start();
                foreach ((Parameter parameter, string value) in sets)
                {
                    parameter.Set(value);
                }
                tx.Commit();
            }
            if (readOnly > 0)
            {
                problems.Add($"{readOnly} element(s) kept their schedule name: the parameter is read-only on them.");
            }
            var lines = new List<string>();
            if (renamedCount > 0)
            {
                lines.Add($"Moved {renamedCount} element(s) to their schedule's new name: "
                    + string.Join(", ", moves.Select(pair => $"'{pair.Key}' to '{pair.Value}'")) + ".");
            }
            if (clearedCount > 0)
            {
                lines.Add($"Cleared the schedule name on {clearedCount} linked detail item(s), so schedules list primaries only.");
            }
            if (filledCount > 0)
            {
                lines.Add($"Gave {filledCount} new element(s) their family's schedule.");
            }
            return string.Join("\n", lines);
        }

        /// <summary>The filter value in a last-synced spec (its JSON), or "" when there's none.</summary>
        private static string DdmSyncedFilterValue(string? synced)
        {
            if (string.IsNullOrEmpty(synced))
            {
                return "";
            }
            try
            {
                using JsonDocument json = JsonDocument.Parse(synced);
                return json.RootElement.TryGetProperty("filter_value", out JsonElement value) && value.ValueKind == JsonValueKind.String
                    ? value.GetString() ?? ""
                    : "";
            }
            catch (JsonException)
            {
                return "";
            }
        }

        // --- a save in the Design Data Manager --------------------------------------------

        /// <summary>
        /// Sort this project's database schedules after a save in the Design Data Manager, against
        /// the last sync. Changed in the database only: offered to apply. Changed in Revit too: left
        /// for Review Revit Changes. Already the same in Revit (accepted from Revit): the last sync
        /// just moves up. Schedules never built here, or unchanged, aren't listed.
        /// </summary>
        public DdmSavedCheck CheckSaved(Document doc)
        {
            var tracker = new DdmTracker(doc, DdmSchedules);
            var check = new DdmSavedCheck();
            // Revit reads schedule table cells (the header groups) only in an open transaction;
            // nothing is changed, and it's rolled back.
            using var reading = doc.IsModifiable ? null : new Transaction(doc, "Read schedules");
            reading?.Start();
            try
            {
                DdmSortSaved(doc, tracker, check);
            }
            finally
            {
                if (reading != null && reading.GetStatus() == TransactionStatus.Started)
                {
                    reading.RollBack();
                }
            }
            return check;
        }

        private void DdmSortSaved(Document doc, DdmTracker tracker, DdmSavedCheck check)
        {
            foreach (DdmSchedule spec in DdmSchedules)
            {
                string? synced = tracker.Synced(spec.Guid);
                if (synced == DdmScheduleData.SpecJson(spec))
                {
                    continue;
                }
                ViewSchedule? finished = DdmFindSchedule(doc, tracker, DdmTracker.Key(spec, DdmFinishedRole), spec.Name);
                if (finished == null)
                {
                    continue;
                }
                if (synced == null)
                {
                    // Built before sync records (an older macro) or by hand under the database's name: no last
                    // sync to tell which side changed (2026-12-14: these were never listed). Offer the database's.
                    if (DdmMatches(doc, finished, spec, compareComments: false)
                        && DdmCommentsMatchAllRoles(doc, tracker, spec)
                        && DdmOtherRolesMatch(doc, tracker, spec))
                    {
                        check.AlreadyInRevit.Add(spec);
                    }
                    else
                    {
                        check.ToApply.Add(spec);
                        check.NotYetSynced.Add(spec);
                    }
                    continue;
                }
                DdmSchedule baseline = DdmScheduleData.ParseSpec(synced);
                bool finishedMatches = DdmMatches(doc, finished, spec, compareComments: false);
                if (finishedMatches
                    && DdmCommentsMatchAllRoles(doc, tracker, spec)
                    && DdmOtherRolesMatch(doc, tracker, spec))
                {
                    check.AlreadyInRevit.Add(spec);
                }
                // A header, width or format accepted from the finished schedule is in the database
                // now, but the model and working schedules still have the old one: rebuilding gives
                // them the database's, or Review Revit Changes would offer the old value back every time.
                else if ((finishedMatches || DdmMatches(doc, finished, baseline, compareComments: false))
                    && DdmCommentsMatchCurrentOrBaseline(doc, tracker, spec, baseline))
                {
                    check.ToApply.Add(spec);
                }
                else
                {
                    check.ChangedInBoth.Add(spec);
                }
            }
        }

        /// <summary>Apply a save: rebuild <paramref name="specs"/>' schedules. Returns the summary.</summary>
        public string ApplySaved(Document doc, IEnumerable<DdmSchedule> specs)
        {
            return DdmBuild(doc, new DdmTracker(doc, DdmSchedules), specs, true);
        }

        /// <summary>Make <paramref name="specs"/> the last sync, without changing the schedules.</summary>
        public void MarkSynced(Document doc, IEnumerable<DdmSchedule> specs)
        {
            var tracker = new DdmTracker(doc, DdmSchedules);
            using var tx = new Transaction(doc, "Design Data Sync");
            tx.Start();
            foreach (DdmSchedule spec in specs)
            {
                tracker.RecordSynced(spec.Guid, DdmScheduleData.SpecJson(spec));
            }
            tx.Commit();
        }

        /// <summary>
        /// Whether a Revit schedule shows what <paramref name="spec"/> says: its name, Itemize, and
        /// each column's parameter, order, header, width and Hidden. Notes are included unless
        /// <paramref name="compareComments"/> is false. Columns Revit can't schedule here, and the
        /// filter column the routine adds itself, don't count.
        /// </summary>
        private static bool DdmMatches(Document doc, ViewSchedule schedule, DdmSchedule spec, bool compareComments = true)
        {
            ScheduleDefinition definition = schedule.Definition;
            if (schedule.Name != spec.Name || definition.IsItemized != spec.Itemize)
            {
                return false;
            }
            var wanted = spec.Columns.ToDictionary(column => column.Parameter);
            var revit = new List<ScheduleField>();
            foreach (ScheduleFieldId id in definition.GetFieldOrder())
            {
                ScheduleField field = definition.GetField(id);
                string name = DdmFieldName(doc, field);
                if (DdmIsCalculated(field)
                    || (name == DdmFilterParameter && !wanted.ContainsKey(name)))
                {
                    continue;
                }
                revit.Add(field);
            }
            IList<SchedulableField> schedulable = definition.GetSchedulableFields();
            List<DdmColumn> expected = spec.Columns
                .Where(column => column.Parts.Length > 0 || revit.Any(field => DdmFieldName(doc, field) == column.Parameter)
                    || DdmFindField(doc, schedulable, column.Parameter) != null)
                .ToList();
            if (expected.Count != revit.Count)
            {
                return false;
            }
            for (int index = 0; index < revit.Count; index++)
            {
                ScheduleField field = revit[index];
                DdmColumn column = expected[index];
                if (DdmFieldName(doc, field) != column.Parameter || !DdmColumnSettingsMatch(doc, field, column)
                    // The finished schedule hides the hidden columns.
                    || field.IsHidden != column.Hidden)
                {
                    return false;
                }
            }
            // Sorting, leaving out levels on columns Revit can't schedule here (the build does too).
            var names = new HashSet<string>(revit.Select(field => DdmFieldName(doc, field)));
            var wantedSorting = new DdmSorting(
                spec.Sorting.Levels.Where(level => names.Contains(level.Parameter)).ToArray(),
                spec.Sorting.ShowGrandTotal, spec.Sorting.ShowGrandTotalTitle, spec.Sorting.ShowGrandTotalCount,
                spec.Sorting.GrandTotalTitle);
            return JsonSerializer.Serialize(DdmScheduleData.SortingJson(wantedSorting))
                == JsonSerializer.Serialize(DdmScheduleData.SortingJson(DdmReadSorting(doc, definition)))
                && DdmFilterMatches(doc, definition, schedulable, spec)
                && DdmFilterRulesMatch(doc, definition, spec, names)
                && DdmViewTemplateMatches(doc, schedule, spec)
                && DdmHeaderGroupsMatch(doc, schedule, spec)
                && (!compareComments || DdmCommentsMatch(schedule, spec));
        }

        /// <summary>
        /// Whether the schedule filters on the database's filter value (2026-12-14: a filter-only change used to
        /// count as already in Revit). A project where the filter parameter can't be scheduled has no filter.
        /// </summary>
        private static bool DdmFilterMatches(
            Document doc, ScheduleDefinition definition, IList<SchedulableField> schedulable, DdmSchedule spec)
        {
            string value = DdmFilterValue(doc, definition);
            if (value.Length > 0)
            {
                return value == spec.FilterValue;
            }
            return DdmFindField(doc, schedulable, DdmFilterParameter) == null;
        }

        /// <summary>
        /// Whether the schedule has the database's other Filter tab rules and Filter by sheet (2026-12-22), leaving
        /// out rules on columns Revit can't schedule here (the build does too).
        /// </summary>
        private static bool DdmFilterRulesMatch(Document doc, ScheduleDefinition definition, DdmSchedule spec, HashSet<string> names)
        {
            if (DdmIsFilteredBySheet(definition) != spec.FilterBySheet)
            {
                return false;
            }
            List<string> wanted = spec.Filters.Where(rule => names.Contains(rule.Parameter)).Select(DdmFilterKey).ToList();
            List<string> current = DdmReadFilters(doc, definition).Select(DdmFilterKey).ToList();
            return wanted.SequenceEqual(current);
        }

        /// <summary>A rule as compared: Yes/No as 1/0 and numbers as numbers, as revit_sync's normalized_filters does.</summary>
        private static string DdmFilterKey(DdmFilter rule)
        {
            string value = DdmFilterValueless(rule.Condition) ? "" : rule.Value.Trim();
            if (string.Equals(value, "yes", StringComparison.OrdinalIgnoreCase))
            {
                value = "1";
            }
            else if (string.Equals(value, "no", StringComparison.OrdinalIgnoreCase))
            {
                value = "0";
            }
            else if (double.TryParse(value, System.Globalization.NumberStyles.Float,
                System.Globalization.CultureInfo.InvariantCulture, out double number))
            {
                value = number.ToString("G9", System.Globalization.CultureInfo.InvariantCulture);
            }
            return rule.Parameter + "\u001f" + rule.Condition + "\u001f" + value;
        }

        private static bool DdmFilterValueless(string condition) =>
            condition == "HasValue" || condition == "HasNoValue" || condition == "HasParameter";

        private static bool DdmIsFilteredBySheet(ScheduleDefinition definition)
        {
            try
            {
                return definition.IsFilteredBySheet;
            }
            catch (Autodesk.Revit.Exceptions.ApplicationException)
            {
                return false;
            }
        }

        /// <summary>
        /// Whether the schedule has the database's view template (2026-12-14). One the project doesn't have can't
        /// be applied, so then no template matches.
        /// </summary>
        private static bool DdmViewTemplateMatches(Document doc, ViewSchedule schedule, DdmSchedule spec)
        {
            string current = DdmViewTemplateName(doc, schedule);
            if (current == spec.ViewTemplate)
            {
                return true;
            }
            bool available = spec.ViewTemplate.Length > 0 && new FilteredElementCollector(doc)
                .OfClass(typeof(ViewSchedule)).Cast<ViewSchedule>()
                .Any(view => view.IsTemplate && view.Name == spec.ViewTemplate);
            return !available && current.Length == 0;
        }

        /// <summary>
        /// Whether the schedule's header groups are the database's, over the columns it shows: same
        /// captions over the same shown columns (2026-12-14: a header-group-only change used to count as
        /// already in Revit, so a save never rebuilt it). Needs an open transaction to read the table.
        /// </summary>
        private static bool DdmHeaderGroupsMatch(Document doc, ViewSchedule schedule, DdmSchedule spec)
        {
            ScheduleDefinition definition = schedule.Definition;
            List<string> shown = definition.GetFieldOrder()
                .Select(id => definition.GetField(id))
                .Where(field => !field.IsHidden)
                .Select(field => DdmFieldName(doc, field))
                .ToList();
            string Key(string caption, IEnumerable<string> parameters) =>
                caption.Trim() + "\u0001" + string.Join("\u0002", parameters.Where(shown.Contains).OrderBy(shown.IndexOf));
            List<string> expected = spec.HeaderGroups
                .Where(group => group.Parameters.Any(shown.Contains))
                .Select(group => Key(group.Caption, group.Parameters))
                .OrderBy(key => key, StringComparer.Ordinal)
                .ToList();
            List<string> actual = DdmHeaderGroupList(schedule, field => DdmFieldName(doc, field))
                .Select(group => Key(group.Caption, group.Parameters))
                .OrderBy(key => key, StringComparer.Ordinal)
                .ToList();
            return expected.SequenceEqual(actual);
        }

        /// <summary>
        /// Whether the model and working schedules show the database's header, width and format for
        /// each of their columns (what Review Revit Changes compares on them; columns and their
        /// order come from the finished schedule only).
        /// </summary>
        private static bool DdmOtherRolesMatch(Document doc, DdmTracker tracker, DdmSchedule spec)
        {
            var wanted = spec.Columns.ToDictionary(column => column.Parameter);
            foreach (var (role, name) in DdmRoles(spec, withParts: false).Where(entry => entry.Role != DdmFinishedRole))
            {
                ViewSchedule? schedule = DdmFindSchedule(doc, tracker, DdmTracker.Key(spec, role), name);
                if (schedule == null)
                {
                    continue;
                }
                ScheduleDefinition definition = schedule.Definition;
                foreach (ScheduleFieldId id in definition.GetFieldOrder())
                {
                    ScheduleField field = definition.GetField(id);
                    if (DdmIsCalculated(field)
                        || !wanted.TryGetValue(DdmFieldName(doc, field), out DdmColumn? column))
                    {
                        continue;
                    }
                    if (!DdmColumnSettingsMatch(doc, field, column))
                    {
                        return false;
                    }
                }
                if (!DdmHeaderGroupsMatch(doc, schedule, spec))
                {
                    return false;
                }
            }
            return DdmSheetPartsMatch(doc, tracker, spec);
        }

        /// <summary>
        /// Whether every sheet part exists and shows its columns, with the database's header, width
        /// and format, and hides the rest. A part missing or showing other columns (its breaks moved)
        /// means the save has to be applied.
        /// </summary>
        private static bool DdmSheetPartsMatch(Document doc, DdmTracker tracker, DdmSchedule spec)
        {
            var wanted = spec.Columns.ToDictionary(column => column.Parameter);
            for (int index = 0; index < spec.SheetParts.Length; index++)
            {
                DdmSheetPart part = spec.SheetParts[index];
                ViewSchedule? schedule = DdmFindSchedule(doc, tracker, DdmTracker.Key(spec, DdmPartRole(index + 1)), part.Name);
                if (schedule == null || schedule.Name != part.Name)
                {
                    return false;
                }
                var shown = new HashSet<string>(part.Columns);
                ScheduleDefinition definition = schedule.Definition;
                foreach (ScheduleFieldId id in definition.GetFieldOrder())
                {
                    ScheduleField field = definition.GetField(id);
                    if (DdmIsCalculated(field))
                    {
                        continue;
                    }
                    string name = DdmFieldName(doc, field);
                    if (!wanted.TryGetValue(name, out DdmColumn? column))
                    {
                        continue;
                    }
                    if (!DdmColumnSettingsMatch(doc, field, column)
                        || field.IsHidden != (column.Hidden || !shown.Contains(name)))
                    {
                        return false;
                    }
                }
                if (!DdmHeaderGroupsMatch(doc, schedule, spec))
                {
                    return false;
                }
            }
            return true;
        }

        private static bool DdmCommentsMatchAllRoles(Document doc, DdmTracker tracker, DdmSchedule spec)
        {
            foreach (var (role, name) in DdmRoles(spec, withParts: false))
            {
                ViewSchedule? schedule = DdmFindSchedule(doc, tracker, DdmTracker.Key(spec, role), name);
                if (schedule != null && !DdmCommentsMatch(schedule, spec))
                {
                    return false;
                }
            }
            return true;
        }

        private static bool DdmCommentsMatchCurrentOrBaseline(
            Document doc, DdmTracker tracker, DdmSchedule current, DdmSchedule baseline)
        {
            foreach (var (role, name) in DdmRoles(current, withParts: false))
            {
                ViewSchedule? schedule = DdmFindSchedule(doc, tracker, DdmTracker.Key(current, role), name);
                if (schedule != null
                    && !DdmCommentsMatch(schedule, current)
                    && !DdmCommentsMatch(schedule, baseline))
                {
                    return false;
                }
            }
            return true;
        }

        private static bool DdmCommentsMatch(ViewSchedule schedule, DdmSchedule spec)
        {
            var read = DdmReadComments(schedule);
            return read.Error.Length == 0
                && read.Comments.SequenceEqual(spec.Comments.Select(comment => comment.Text));
        }

        private static (List<string> Comments, string Error) DdmReadComments(ViewSchedule schedule)
        {
            TableSectionData? section = schedule.GetTableData().GetSectionData(SectionType.Header);
            if (section == null)
            {
                return (new List<string>(), "");
            }
            List<int> rows = DdmFindCommentRows(section, out string error);
            if (error.Length > 0)
            {
                return (new List<string>(), error);
            }
            return (rows.Select(row =>
            {
                DdmTryParseCommentRow(section.GetCellText(row, 0), out _, out string text);
                return text;
            }).ToList(), "");
        }

        private static List<int> DdmFindCommentRows(TableSectionData section, out string error)
        {
            error = "";
            var rows = new List<int>();
            int row = section.NumberOfRows - 1;
            if (row < 0 || !DdmTryParseCommentRow(section.GetCellText(row, 0), out int number, out _))
            {
                return rows;
            }

            int expected = number;
            for (; row >= 0; row--)
            {
                if (!DdmTryParseCommentRow(section.GetCellText(row, 0), out int current, out string text))
                {
                    break;
                }
                if (current != expected || text.Trim().Length == 0)
                {
                    error = "Revit schedule notes must be nonblank and numbered consecutively from 1.";
                    return new List<int>();
                }
                rows.Add(row);
                expected--;
                if (expected == 0)
                {
                    rows.Reverse();
                    return rows;
                }
            }
            error = "Revit schedule notes must be numbered consecutively from 1.";
            return new List<int>();
        }

        private static bool DdmTryParseCommentRow(string value, out int number, out string text)
        {
            number = 0;
            text = "";
            int separator = value.IndexOf(". ", StringComparison.Ordinal);
            if (separator <= 0
                || !int.TryParse(value.Substring(0, separator), out number)
                || number < 1)
            {
                return false;
            }
            text = value.Substring(separator + 2);
            return true;
        }

        private static void DdmRemoveCommentRows(ViewSchedule schedule)
        {
            TableSectionData? section = schedule.GetTableData().GetSectionData(SectionType.Header);
            if (section == null)
            {
                return;
            }
            List<int> rows = DdmFindCommentRows(section, out string error);
            if (error.Length > 0)
            {
                throw new InvalidOperationException(error);
            }
            foreach (int row in rows.OrderByDescending(row => row))
            {
                if (!section.CanRemoveRow(row))
                {
                    throw new InvalidOperationException("Revit wouldn't allow the previous schedule notes to be removed.");
                }
                section.RemoveRow(row);
            }
        }

        private static void DdmWriteComments(Document doc, ViewSchedule schedule, DdmSchedule spec, string viewName)
        {
            if (spec.Comments.Length == 0)
            {
                return;
            }
            doc.Regenerate();
            TableSectionData? section = schedule.GetTableData().GetSectionData(SectionType.Header);
            if (section == null || section.NumberOfRows == 0 || section.NumberOfColumns == 0)
            {
                throw new InvalidOperationException($"{viewName}: Revit's Header section is unavailable for schedule notes.");
            }

            using TableCellStyle titleStyle = section.GetTableCellStyle(0, 0);
            for (int index = 0; index < spec.Comments.Length; index++)
            {
                int row = section.NumberOfRows;
                if (!section.CanInsertRow(row))
                {
                    throw new InvalidOperationException($"{viewName}: Revit wouldn't allow another schedule note row.");
                }
                section.InsertRow(row);
                if (section.NumberOfColumns > 1)
                {
                    section.MergeCells(new TableMergedCell(row, 0, row, section.NumberOfColumns - 1));
                }
                section.SetCellText(row, 0, $"{index + 1}. {spec.Comments[index].Text}");

                using TableCellStyle style = section.GetTableCellStyle(row, 0);
                style.FontHorizontalAlignment = HorizontalAlignmentStyle.Left;
                style.TextSize = titleStyle.TextSize * 0.75;
                style.IsFontBold = false;
                using TableCellStyleOverrideOptions options = style.GetCellStyleOverrideOptions();
                options.HorizontalAlignment = true;
                options.FontSize = true;
                options.Bold = true;
                if (index > 0)
                {
                    style.BorderTopLineStyle = ElementId.InvalidElementId;
                    options.BorderTopLineStyle = true;
                }
                if (index < spec.Comments.Length - 1)
                {
                    style.BorderBottomLineStyle = ElementId.InvalidElementId;
                    options.BorderBottomLineStyle = true;
                }
                style.SetCellStyleOverrideOptions(options);
                section.SetCellStyle(row, 0, style);

                double noteTextHeightFeet = style.TextSize / 72.0 / 12.0;
                double targetHeight = Math.Max(section.GetRowHeight(row) * 0.5, noteTextHeightFeet * 1.15);
                section.SetRowHeight(row, targetHeight);
            }
            doc.Regenerate();
        }

        private static string DdmFieldName(Document doc, ScheduleField field)
        {
            // A combined column is named after its combined parameter, and a calculated one after itself;
            // Revit has no schedulable field for either (asking throws "not a schedulable field").
            return field.IsCombinedParameterField || field.IsCalculatedField
                || field.FieldType == ScheduleFieldType.CombinedParameter
                ? field.GetName()
                : field.GetSchedulableField().GetName(doc);
        }

        /// <summary>What to send to the Design Data Manager (Sync with DDM, or before opening it).</summary>
        public enum DdmSendChoice
        {
            Cancel,
            Nothing,
            DatabaseSchedules,
            AllSchedules,
        }

        /// <summary>
        /// Sync with DDM: ask whether to send the database's schedules only, or the project's other schedules too,
        /// then send. The other schedules are slow (user, 2026-12-22: 140 took 25 minutes in a big cloud model,
        /// while 52 database schedules took a minute), so they're only sent on request. Returns whether it sent.
        /// </summary>
        public bool AskAndSendSchedules(Document? doc, string syncPath, bool review = false)
        {
            if (doc == null)
            {
                TaskDialog.Show(DdmTitle, "No active Revit document is open.");
                return false;
            }
            DdmSendChoice choice = AskWhatToSend(doc, beforeOpening: false);
            if (choice != DdmSendChoice.DatabaseSchedules && choice != DdmSendChoice.AllSchedules)
            {
                return false;
            }
            return SendSchedules(doc, syncPath, review: review, includeOthers: choice == DdmSendChoice.AllSchedules);
        }

        /// <summary>
        /// Ask what to send. <paramref name="beforeOpening"/> (the Design Data Manager button, user 2026-12-22)
        /// also offers opening it without sending, the default.
        /// </summary>
        public DdmSendChoice AskWhatToSend(Document doc, bool beforeOpening)
        {
            int others = new FilteredElementCollector(doc).OfClass(typeof(ViewSchedule)).Cast<ViewSchedule>()
                .Count(view => !view.IsTemplate && !view.IsTitleblockRevisionSchedule && !view.IsInternalKeynoteSchedule);
            var dialog = new TaskDialog(beforeOpening ? "Design Data Manager" : "Sync with DDM")
            {
                MainInstruction = beforeOpening
                    ? "Sync this project's schedules before opening the Design Data Manager?"
                    : "Sync this project's schedules with the Design Data Manager",
                MainContent = "Revit sends its schedules, then Sync with Revit shows every change both ways to choose from. "
                    + "Revit can't be used while it sends.",
                CommonButtons = TaskDialogCommonButtons.Cancel,
            };
            if (beforeOpening)
            {
                dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink3, "Open without syncing",
                    "Opens it straight away. Sync with Revit shows the last sync.");
                dialog.DefaultButton = TaskDialogResult.CommandLink3;
            }
            string then = beforeOpening ? ", then open" : "";
            dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink1, "Database schedules" + then,
                $"The database's {DdmSchedules.Length} schedules as they are here, for Changes in Sync with Revit. "
                + "Usually a minute or two.");
            dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink2, "Database schedules and the project's other schedules" + then,
                $"Also every other schedule in the project (about {others} in all), for New Schedules and Column Widths. "
                + "Slower: a few minutes in a big model. The file lists the slowest schedules.");
            switch (dialog.Show())
            {
                case TaskDialogResult.CommandLink1:
                    return DdmSendChoice.DatabaseSchedules;
                case TaskDialogResult.CommandLink2:
                    return DdmSendChoice.AllSchedules;
                case TaskDialogResult.CommandLink3:
                    return DdmSendChoice.Nothing;
                default:
                    return DdmSendChoice.Cancel;
            }
        }

        /// <summary>
        /// Write what this project's database schedules look like to <paramref name="syncPath"/>, so the
        /// Design Data Manager can show what changed in Revit. Changes nothing in Revit. With
        /// <paramref name="quiet"/>, it reports only problems. With <paramref name="includeOthers"/>, the
        /// project's other schedules are described too (slow); otherwise the last ones sent for this project are
        /// kept. Returns whether the file was written.
        /// </summary>
        public bool SendSchedules(Document? doc, string syncPath, bool quiet = false, bool review = false,
            bool includeOthers = false)
        {
            if (doc == null)
            {
                TaskDialog.Show(DdmTitle, "No active Revit document is open.");
                return false;
            }
            if (syncPath.Length == 0)
            {
                TaskDialog.Show(DdmTitle, "This doesn't know where the database is. Save the database in the Design Data Manager first.");
                return false;
            }

            var tracker = new DdmTracker(doc, DdmSchedules);
            List<ViewSchedule> projectSchedules = new FilteredElementCollector(doc)
                .OfClass(typeof(ViewSchedule))
                .Cast<ViewSchedule>()
                .ToList();
            var schedulesByName = new Dictionary<string, ViewSchedule>(StringComparer.Ordinal);
            foreach (ViewSchedule view in projectSchedules)
            {
                if (!view.IsTemplate)
                {
                    schedulesByName.TryAdd(view.Name, view);
                }
            }
            var found = new List<object>();
            var foundIds = new HashSet<ElementId>();
            var missing = new List<string>();
            // Revit reads schedule table cells (the header groups) only in an open transaction;
            // nothing is changed, and it's rolled back.
            using var reading = doc.IsModifiable ? null : new Transaction(doc, "Read schedules");
            reading?.Start();
            // How long each step took, in the file, to find what's slow in a big project (2026-12-21).
            var timing = new Dictionary<string, long>();
            // Each schedule's time, to find the slow ones (2026-12-22).
            var perSchedule = new List<(string Name, string Kind, long Ms)>();
            var clock = System.Diagnostics.Stopwatch.StartNew();
            var each = new System.Diagnostics.Stopwatch();
            foreach (DdmSchedule spec in DdmSchedules)
            {
                foreach (var (role, name) in DdmRoles(spec))
                {
                    ViewSchedule? schedule = DdmFindSchedule(
                        doc, tracker, DdmTracker.Key(spec, role), name, schedulesByName);
                    if (schedule == null)
                    {
                        missing.Add(name);
                        continue;
                    }
                    foundIds.Add(schedule.Id);
                    each.Restart();
                    found.Add(DdmDescribeSchedule(doc, schedule, spec, role));
                    perSchedule.Add((schedule.Name, "database", each.ElapsedMilliseconds));
                }
            }
            timing["database_schedules_ms"] = clock.ElapsedMilliseconds;
            clock.Restart();
            string projectFile = string.Concat(doc.Title.Select(c => Path.GetInvalidFileNameChars().Contains(c) ? '_' : c));
            string projectFolder = Path.Combine(Path.GetDirectoryName(syncPath) ?? "", "revit-sync");
            string projectPath = Path.Combine(projectFolder, projectFile + ".json");
            // The project's other schedules in full (user, 2026-12-21), to import as database schedules and to
            // learn typical column widths. Only on request (2026-12-22: about 10 s each in a big model, before their
            // rows stopped being read); otherwise
            // the ones this project last sent are kept, so New Schedules and Column Widths don't lose them.
            object otherSchedules;
            int otherCount;
            string? othersSentAt;
            if (includeOthers)
            {
                var described = new List<object>();
                foreach (ViewSchedule view in projectSchedules
                    .Where(other => !other.IsTemplate && !other.IsTitleblockRevisionSchedule && !other.IsInternalKeynoteSchedule && !foundIds.Contains(other.Id))
                    .OrderBy(other => other.Name))
                {
                    each.Restart();
                    object? schedule = DdmDescribeOther(doc, view);
                    perSchedule.Add((view.Name, "other", each.ElapsedMilliseconds));
                    if (schedule != null)
                    {
                        described.Add(schedule);
                    }
                }
                timing["other_schedules_ms"] = clock.ElapsedMilliseconds;
                clock.Restart();
                otherSchedules = described;
                otherCount = described.Count;
                othersSentAt = DateTimeOffset.Now.ToString("yyyy-MM-dd HH:mm:ss");
            }
            else
            {
                (System.Text.Json.Nodes.JsonArray kept, othersSentAt) = DdmKeptOtherSchedules(projectPath);
                otherSchedules = kept;
                otherCount = kept.Count;
            }
            List<object> scheduleNameValues = DdmScheduleNameValues(doc, new DdmElementIndex(doc));
            timing["schedule_name_values_ms"] = clock.ElapsedMilliseconds;
            if (reading != null && reading.GetStatus() == TransactionStatus.Started)
            {
                reading.RollBack();
            }

            try
            {
                string json = JsonSerializer.Serialize(new
                {
                    version = DdmSyncVersion,
                    project = doc.Title,
                    sent_at = DateTimeOffset.Now.ToString("yyyy-MM-dd HH:mm:ss"),
                    sent_by = Environment.UserName,
                    review,
                    schedules = found,
                    other_schedules = otherSchedules,
                    // When the other schedules were described (null: never sent from this project).
                    other_schedules_sent_at = othersSentAt,
                    // Which IPS_GROUP_Schedule_Name values the project's elements carry, per family.
                    schedule_name_values = scheduleNameValues,
                    other_schedule_count = otherCount,
                    timing,
                    // The 25 slowest schedules, slowest first.
                    slowest_schedules = perSchedule.OrderByDescending(item => item.Ms).Take(25)
                        .Select(item => new { name = item.Name, kind = item.Kind, ms = item.Ms }).ToList(),
                    // What was last synced, per schedule GUID, for a three-way comparison.
                    synced = tracker.AllSynced().ToDictionary(
                        pair => pair.Key, pair => System.Text.Json.Nodes.JsonNode.Parse(pair.Value)),
                }, new JsonSerializerOptions { WriteIndented = true });
                // Through a temporary file, so the app never reads a half-written one. The latest send is what
                // the review opens on; each project also keeps its own copy, in the revit-sync folder next to
                // it, so the app can learn from every project's schedules.
                DdmWriteThrough(syncPath, json);
                Directory.CreateDirectory(projectFolder);
                DdmWriteThrough(projectPath, json);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException)
            {
                TaskDialog.Show(DdmTitle, $"Couldn't write {syncPath}:\n{ex.Message}");
                return false;
            }

            if (!quiet)
            {
                long seconds = timing.Values.Sum() / 1000;
                string message = includeOthers
                    ? $"Sent {found.Count} database schedule(s) and {otherCount} of the project's own schedule(s) in {seconds} s to:\n{syncPath}"
                    : $"Sent {found.Count} database schedule(s) in {seconds} s to:\n{syncPath}";
                message += "\n\nIn the Design Data Manager, click Sync with Revit.";
                if (missing.Count > 0)
                {
                    message += $"\n\nNot in this project ({missing.Count}):\n" + DdmShortList(missing);
                }
                TaskDialog.Show(DdmTitle, message);
            }
            return true;
        }

        /// <summary>The other schedules this project last sent, and when; none if it never sent them.</summary>
        private static (System.Text.Json.Nodes.JsonArray Schedules, string? SentAt) DdmKeptOtherSchedules(string projectPath)
        {
            try
            {
                if (File.Exists(projectPath)
                    && System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(projectPath)) is System.Text.Json.Nodes.JsonObject last
                    && last["other_schedules"] is System.Text.Json.Nodes.JsonArray schedules
                    && schedules.Count > 0)
                {
                    string? sentAt = last["other_schedules_sent_at"]?.GetValue<string>() ?? last["sent_at"]?.GetValue<string>();
                    last.Remove("other_schedules");  // detached, so it can go in the new file
                    return (schedules, sentAt);
                }
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is JsonException
                || ex is InvalidOperationException || ex is FormatException)
            {
                // Unreadable: start again without them.
            }
            return (new System.Text.Json.Nodes.JsonArray(), null);
        }

        private static void DdmWriteThrough(string path, string text)
        {
            string temporary = path + ".tmp";
            File.WriteAllText(temporary, text);
            File.Move(temporary, path, true);
        }

        /// <summary>
        /// One of the project's own schedules (not built from the database), for import and typical widths: its
        /// category, families, filters, columns, sorting and header groups. Null when it has no parameter columns.
        /// Reading header groups needs an open transaction.
        /// </summary>
        private static object? DdmDescribeOther(Document doc, ViewSchedule view)
        {
            List<object> columns = DdmDescribeWidths(doc, view.Definition);
            if (columns.Count == 0)
            {
                return null;
            }
            // 2026-12-22: the elements it lists (their families and schedule-name values) aren't read any more;
            // that made Revit work out every row, about 10 s a schedule in a big model. Its filters say instead
            // which elements it lists.
            return new
            {
                name = view.Name,
                category = Category.GetCategory(doc, view.Definition.CategoryId)?.Name ?? "Multi-Category",
                itemize = view.Definition.IsItemized,
                sorting = DdmScheduleData.SortingJson(DdmReadSorting(doc, view.Definition)),
                filters = DdmScheduleData.FiltersJson(DdmReadFilters(doc, view.Definition)),
                filter_by_sheet = DdmIsFilteredBySheet(view.Definition),
                filter_value = DdmFilterValue(doc, view.Definition),
                view_template = DdmViewTemplateName(doc, view),
                columns,
                header_groups = DdmReadHeaderGroups(view, field => field.GetName()),
            };
        }

        /// <summary>The value of an "IPS_GROUP_Schedule_Name equals X" filter, or "" when there's none.</summary>
        private static string DdmFilterValue(Document doc, ScheduleDefinition definition)
        {
            for (int index = 0; index < definition.GetFilterCount(); index++)
            {
                ScheduleFilter filter = definition.GetFilter(index);
                if (filter.FilterType == ScheduleFilterType.Equal && filter.IsStringValue
                    && DdmFieldName(doc, definition.GetField(filter.FieldId)) == DdmFilterParameter)
                {
                    return filter.GetStringValue();
                }
            }
            return "";
        }

        private static string DdmViewTemplateName(Document doc, ViewSchedule view) =>
            view.ViewTemplateId == ElementId.InvalidElementId ? "" : doc.GetElement(view.ViewTemplateId)?.Name ?? "";

        private static object DdmDescribeSchedule(Document doc, ViewSchedule schedule, DdmSchedule spec, string role)
        {
            ScheduleDefinition definition = schedule.Definition;
            var columns = new List<object>();
            var names = new HashSet<string>();
            foreach (ScheduleFieldId id in definition.GetFieldOrder())
            {
                ScheduleField field = definition.GetField(id);
                // Only parameters: calculated values and the like have no database column.
                if (DdmIsCalculated(field))
                {
                    continue;
                }
                // DdmFieldName: a combined column (e.g. TAG) has no schedulable field to ask.
                string parameter = DdmFieldName(doc, field);
                names.Add(parameter);
                var columnData = new Dictionary<string, object>
                {
                    ["parameter"] = parameter,
                    ["heading"] = field.ColumnHeading,
                    ["width_feet"] = field.GridColumnWidth,
                    ["hidden"] = field.IsHidden,
                };
                object? formatOptions = DdmSnapshotFormatOptions(doc, field, spec, parameter);
                if (formatOptions != null)
                {
                    columnData["format_options"] = formatOptions;
                }
                columns.Add(columnData);
            }
            IList<SchedulableField> schedulable = definition.GetSchedulableFields();
            List<string> unavailable = spec.Columns
                .Select(column => column.Parameter)
                .Where(parameter => !names.Contains(parameter) && DdmFindField(doc, schedulable, parameter) == null)
                .ToList();
            var comments = DdmReadComments(schedule);
            return new
            {
                guid = spec.Guid,
                role,
                name = schedule.Name,
                itemize = definition.IsItemized,
                sorting = DdmScheduleData.SortingJson(DdmReadSorting(doc, definition)),
                columns,
                comments = comments.Comments,
                comments_error = comments.Error,
                unavailable,
                header_groups = DdmReadHeaderGroups(schedule, field => DdmFieldName(doc, field)),
                // Read back so the review sees them changed in Revit (2026-12-21: export gaps).
                filters = DdmScheduleData.FiltersJson(DdmReadFilters(doc, definition)),
                filter_by_sheet = DdmIsFilteredBySheet(definition),
                filter_value = DdmFilterValue(doc, definition),
                view_template = DdmViewTemplateName(doc, schedule),
            };
        }

        private static ViewSchedule? DdmScheduleNamed(Document doc, string name)
        {
            return new FilteredElementCollector(doc)
                .OfClass(typeof(ViewSchedule))
                .Cast<ViewSchedule>()
                .FirstOrDefault(view => !view.IsTemplate && view.Name == name);
        }

        /// <summary>
        /// The recorded Revit schedule, whatever it's called now; otherwise the one with this
        /// name, unless it's recorded as another database schedule's.
        /// </summary>
        private static ViewSchedule? DdmFindSchedule(
            Document doc,
            DdmTracker tracker,
            string key,
            string name,
            IReadOnlyDictionary<string, ViewSchedule>? schedulesByName = null)
        {
            ViewSchedule? recorded = tracker.Find(key);
            if (recorded != null)
            {
                return recorded;
            }
            ViewSchedule? named;
            if (schedulesByName == null)
            {
                named = DdmScheduleNamed(doc, name);
            }
            else
            {
                schedulesByName.TryGetValue(name, out named);
            }
            return named != null && !tracker.IsAnothersSchedule(named, key) ? named : null;
        }

        /// <summary>A schedule's parameter columns: name, shared parameter GUID, heading, width, hidden, format.</summary>
        private static List<object> DdmDescribeWidths(Document doc, ScheduleDefinition definition)
        {
            var columns = new List<object>();
            foreach (ScheduleFieldId id in definition.GetFieldOrder())
            {
                ScheduleField field = definition.GetField(id);
                // Only parameters: calculated values and the like have no database parameter.
                if (DdmIsCalculated(field)
                    || field.FieldType == ScheduleFieldType.Count)
                {
                    continue;
                }
                string? guid = (doc.GetElement(field.ParameterId) as SharedParameterElement)?.GuidValue.ToString();
                var column = new Dictionary<string, object?>
                {
                    ["parameter"] = field.GetName(),
                    ["guid"] = guid,
                    ["heading"] = field.ColumnHeading,
                    ["width_feet"] = field.GridColumnWidth,
                    ["hidden"] = field.IsHidden,
                };
                object? format = DdmReadFormatOptions(field);
                if (format != null)
                {
                    column["format_options"] = format;
                }
                columns.Add(column);
            }
            return columns;
        }

        /// <summary>A column's own number format, or null when it uses the project's.</summary>
        private static object? DdmReadFormatOptions(ScheduleField field)
        {
            try
            {
                FormatOptions actual = field.GetFormatOptions();
                if (actual.UseDefault)
                {
                    return null;
                }
                ForgeTypeId? symbol = actual.GetSymbolTypeId();
                return DdmScheduleData.FormatOptionsJson(new DdmFormatOptions(
                    actual.GetUnitTypeId().TypeId, symbol?.TypeId, actual.Accuracy,
                    actual.SuppressLeadingZeros, actual.SuppressTrailingZeros, actual.UseDigitGrouping));
            }
            catch (Autodesk.Revit.Exceptions.ApplicationException)
            {
                // Text and other columns without units have no format to read.
                return null;
            }
        }

        /// <summary>
        /// Each element's family and IPS_GROUP_Schedule_Name value, worked out once per send however many
        /// schedules list it (2026-12-21: sending looked them up again for every schedule, which was slow). The
        /// value is read by the shared parameter's GUID when the project has it, else by name; on the element,
        /// else on its type.
        /// </summary>
        private sealed class DdmElementIndex
        {
            private readonly Document _doc;
            private readonly Guid? _guid;
            private readonly Dictionary<ElementId, (string Family, string Value, bool Has)> _elements =
                new Dictionary<ElementId, (string, string, bool)>();
            private readonly Dictionary<ElementId, (string Family, string Value, bool Has)> _types =
                new Dictionary<ElementId, (string, string, bool)>();

            public DdmElementIndex(Document doc)
            {
                _doc = doc;
                _guid = new FilteredElementCollector(doc).OfClass(typeof(SharedParameterElement))
                    .Cast<SharedParameterElement>()
                    .Where(element => element.Name == DdmFilterParameter)
                    .Select(element => (Guid?)element.GuidValue)
                    .FirstOrDefault();
            }

            private Parameter? FilterParameterOf(Element element) =>
                _guid != null ? element.get_Parameter(_guid.Value) : element.LookupParameter(DdmFilterParameter);

            private (string Family, string Value, bool Has) Type(ElementId typeId)
            {
                if (typeId == ElementId.InvalidElementId)
                {
                    return ("", "", false);
                }
                if (!_types.TryGetValue(typeId, out var known))
                {
                    if (_doc.GetElement(typeId) is ElementType type)
                    {
                        Parameter? parameter = FilterParameterOf(type);
                        known = (type.FamilyName ?? "", parameter?.AsString() ?? "", parameter != null);
                    }
                    else
                    {
                        known = ("", "", false);
                    }
                    _types[typeId] = known;
                }
                return known;
            }

            /// <summary>The element's family, its schedule-name value, and whether it has that parameter at all.</summary>
            public (string Family, string Value, bool Has) Get(ElementId id)
            {
                if (_elements.TryGetValue(id, out var known))
                {
                    return known;
                }
                Element? element = _doc.GetElement(id);
                if (element == null)
                {
                    return ("", "", false);
                }
                var type = Type(element.GetTypeId());
                string family = element is FamilyInstance instance ? instance.Symbol?.FamilyName ?? type.Family : type.Family;
                Parameter? parameter = FilterParameterOf(element);
                string value = parameter?.AsString() ?? "";
                known = (family, value.Length > 0 ? value : type.Value, parameter != null || type.Has);
                _elements[id] = known;
                return known;
            }
        }

        /// <summary>
        /// Every IPS_GROUP_Schedule_Name value the project's family instances carry (on the
        /// instance, else its type), with how many elements of each family have it, so the Design
        /// Data Manager can tell which schedule each family's elements are set up for:
        /// <c>[{"value", "family", "count"}]</c>, by value then family. Blank values are counted as "".
        /// Only instances that have the parameter count.
        /// </summary>
        private static List<object> DdmScheduleNameValues(Document doc, DdmElementIndex index)
        {
            var counts = new SortedDictionary<(string Value, string Family), int>();
            foreach (ElementId id in new FilteredElementCollector(doc).OfClass(typeof(FamilyInstance)).ToElementIds())
            {
                (string family, string value, bool has) = index.Get(id);
                if (!has)
                {
                    continue;
                }
                var key = (value, family);
                counts[key] = counts.TryGetValue(key, out int count) ? count + 1 : 1;
            }
            return counts.Select(pair => (object)new { value = pair.Key.Value, family = pair.Key.Family, count = pair.Value }).ToList();
        }

        /// <summary>
        /// The schedule's header groups, read from the table: the captions in the rows above the
        /// column headings, each with the columns under it, innermost first, as the schedules file
        /// lists them: <c>[{"caption", "parameters"}]</c>. A group's columns run from its first to its
        /// last shown column, with any hidden columns between (Revit groups ranges of fields).
        /// Empty if the headings can't be found. Reading table cells needs an open transaction.
        /// </summary>
        private static List<object> DdmReadHeaderGroups(ViewSchedule schedule, Func<ScheduleField, string> nameOf) =>
            DdmHeaderGroupList(schedule, nameOf)
                .Select(group => (object)new { caption = group.Caption, parameters = group.Parameters }).ToList();

        /// <summary><see cref="DdmReadHeaderGroups"/> as captions and column names.</summary>
        private static List<(string Caption, List<string> Parameters)> DdmHeaderGroupList(
            ViewSchedule schedule, Func<ScheduleField, string> nameOf)
        {
            ScheduleDefinition definition = schedule.Definition;
            List<ScheduleField> fields = definition.GetFieldOrder().Select(id => definition.GetField(id)).ToList();
            List<ScheduleField> shown = fields.Where(field => !field.IsHidden).ToList();
            var groups = new List<(int Row, int Span, string Caption, List<string> Parameters)>();
            if (shown.Count == 0)
            {
                return new List<(string, List<string>)>();
            }
            TableData table = schedule.GetTableData();
            // The headings are in the body section's first rows; look in the header section too.
            foreach (SectionType type in new[] { SectionType.Body, SectionType.Header })
            {
                TableSectionData? section = table.GetSectionData(type);
                if (section == null || section.NumberOfColumns != shown.Count)
                {
                    continue;
                }
                int firstRow = section.FirstRowNumber;
                int firstColumn = section.FirstColumnNumber;
                int lastColumn = firstColumn + shown.Count - 1;
                // The heading row: most cells read the columns' headings.
                int headingRow = -1;
                for (int row = firstRow; row <= Math.Min(section.LastRowNumber, firstRow + 12) && headingRow < 0; row++)
                {
                    int matches = 0;
                    for (int index = 0; index < shown.Count; index++)
                    {
                        if (section.GetCellText(row, firstColumn + index).Trim() == shown[index].ColumnHeading.Trim())
                        {
                            matches++;
                        }
                    }
                    if (matches * 2 > shown.Count)
                    {
                        headingRow = row;
                    }
                }
                if (headingRow < 0)
                {
                    continue;
                }
                for (int row = firstRow; row < headingRow; row++)
                {
                    int column = firstColumn;
                    while (column <= lastColumn)
                    {
                        TableMergedCell merged = section.GetMergedCell(row, column);
                        int left = Math.Max(Math.Min(merged.Left, column), firstColumn);
                        int right = Math.Min(Math.Max(merged.Right, column), lastColumn);
                        // A caption cell starts on this row and ends above the headings; an ungrouped
                        // column's heading cell reaches down to the heading row instead.
                        string caption = merged.Top == row || merged.Top > row ? section.GetCellText(row, left).Trim() : "";
                        if (caption.Length > 0 && Math.Max(merged.Bottom, row) < headingRow)
                        {
                            int start = fields.IndexOf(shown[left - firstColumn]);
                            int end = fields.IndexOf(shown[right - firstColumn]);
                            groups.Add((row, right - left, caption,
                                fields.GetRange(start, end - start + 1).Select(nameOf).ToList()));
                        }
                        column = right + 1;
                    }
                }
                break;
            }
            // Innermost (lowest, then narrowest) first, as the database lists them.
            return groups.OrderByDescending(group => group.Row).ThenBy(group => group.Span)
                .Select(group => (group.Caption, group.Parameters)).ToList();
        }

        /// <summary>
        /// The schedule's Filter tab rules but the filter value's own (the first "IPS_GROUP_Schedule_Name equals X";
        /// <see cref="DdmFilterValue"/>), in order (user, 2026-12-22). Numbers are in the project's units, Yes/No as
        /// Yes or No, and elements (a level, a phase) by name.
        /// </summary>
        private static List<DdmFilter> DdmReadFilters(Document doc, ScheduleDefinition definition)
        {
            var rules = new List<DdmFilter>();
            bool skippedOwn = false;
            for (int index = 0; index < definition.GetFilterCount(); index++)
            {
                ScheduleFilter filter = definition.GetFilter(index);
                ScheduleField field = definition.GetField(filter.FieldId);
                string parameter = DdmFieldName(doc, field);
                if (!skippedOwn && filter.FilterType == ScheduleFilterType.Equal && filter.IsStringValue
                    && parameter == DdmFilterParameter)
                {
                    skippedOwn = true;
                    continue;
                }
                string condition = filter.FilterType.ToString();
                var invariant = System.Globalization.CultureInfo.InvariantCulture;
                if (filter.IsStringValue)
                {
                    rules.Add(new DdmFilter(parameter, condition, filter.GetStringValue(), "text"));
                }
                else if (filter.IsIntegerValue)
                {
                    int value = filter.GetIntegerValue();
                    string text = DdmFieldSpec(field)?.Equals(SpecTypeId.Boolean.YesNo) == true
                        ? (value != 0 ? "Yes" : "No") : value.ToString(invariant);
                    rules.Add(new DdmFilter(parameter, condition, text, "integer"));
                }
                else if (filter.IsDoubleValue)
                {
                    double value = filter.GetDoubleValue();
                    ForgeTypeId? spec = DdmFieldSpec(field);
                    if (spec != null && UnitUtils.IsMeasurableSpec(spec))
                    {
                        value = UnitUtils.ConvertFromInternalUnits(value, doc.GetUnits().GetFormatOptions(spec).GetUnitTypeId());
                    }
                    rules.Add(new DdmFilter(parameter, condition, value.ToString("0.##########", invariant), "number"));
                }
                else if (filter.IsElementIdValue)
                {
                    ElementId id = filter.GetElementIdValue();
                    rules.Add(new DdmFilter(parameter, condition, doc.GetElement(id)?.Name ?? "", "element"));
                }
                else
                {
                    // Has a value, has no value: nothing to compare with.
                    rules.Add(new DdmFilter(parameter, condition, ""));
                }
            }
            return rules;
        }

        /// <summary>The column's data type, or null when Revit can't say (some built-in fields).</summary>
        private static ForgeTypeId? DdmFieldSpec(ScheduleField field)
        {
            try
            {
                ForgeTypeId spec = field.GetSpecTypeId();
                return spec == null || spec.Empty() ? null : spec;
            }
            catch (Autodesk.Revit.Exceptions.ApplicationException)
            {
                return null;
            }
        }

        /// <summary>
        /// Adds the spec's Filter tab rules after the filter value's own, and sets Filter by sheet (user,
        /// 2026-12-22). A rule on a column Revit didn't get, or with a value Revit won't take, is skipped and listed.
        /// </summary>
        private static void DdmApplyFilters(Document doc, ScheduleDefinition definition, DdmSchedule spec,
            Dictionary<string, ScheduleFieldId> fieldIds, string viewName, List<string> problems)
        {
            foreach (DdmFilter rule in spec.Filters)
            {
                string described = $"{rule.Parameter} {rule.Condition} {rule.Value}".TrimEnd();
                if (!fieldIds.TryGetValue(rule.Parameter, out ScheduleFieldId? fieldId))
                {
                    problems.Add($"{viewName}: filter '{described}' skipped: '{rule.Parameter}' isn't a column here.");
                    continue;
                }
                if (!Enum.TryParse(rule.Condition, out ScheduleFilterType type))
                {
                    problems.Add($"{viewName}: filter '{described}' skipped: this Revit has no condition '{rule.Condition}'.");
                    continue;
                }
                bool added = false;
                string reason = "Revit won't take that value for this column";
                foreach (ScheduleFilter filter in DdmFilterCandidates(doc, definition.GetField(fieldId), fieldId, type, rule))
                {
                    try
                    {
                        definition.AddFilter(filter);
                        added = true;
                        break;
                    }
                    catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ArgumentException
                        || ex is Autodesk.Revit.Exceptions.InvalidOperationException)
                    {
                        reason = ex.Message;
                    }
                }
                if (!added)
                {
                    problems.Add($"{viewName}: filter '{described}' skipped: {reason}");
                }
            }
            try
            {
                if (definition.IsFilteredBySheet != spec.FilterBySheet)
                {
                    definition.IsFilteredBySheet = spec.FilterBySheet;
                }
            }
            catch (Autodesk.Revit.Exceptions.ApplicationException ex)
            {
                if (spec.FilterBySheet)
                {
                    problems.Add($"{viewName}: Filter by sheet not set. {ex.Message}");
                }
            }
        }

        /// <summary>
        /// The ways to give Revit a rule's value, best first: its recorded kind, else the column's data type, else
        /// as text and then as an element named that. Numbers are in the project's units.
        /// </summary>
        private static IEnumerable<ScheduleFilter> DdmFilterCandidates(
            Document doc, ScheduleField field, ScheduleFieldId fieldId, ScheduleFilterType type, DdmFilter rule)
        {
            if (DdmFilterValueless(rule.Condition))
            {
                yield return new ScheduleFilter(fieldId, type);
                yield break;
            }
            var invariant = System.Globalization.CultureInfo.InvariantCulture;
            ForgeTypeId? spec = DdmFieldSpec(field);
            string kind = rule.Kind;
            if (kind.Length == 0 && spec != null)
            {
                if (spec.Equals(SpecTypeId.Boolean.YesNo) || spec.Equals(SpecTypeId.Int.Integer))
                {
                    kind = "integer";
                }
                else if (UnitUtils.IsMeasurableSpec(spec))
                {
                    kind = "number";
                }
            }
            string value = rule.Value.Trim();
            if (kind == "integer")
            {
                int? number = string.Equals(value, "yes", StringComparison.OrdinalIgnoreCase) ? 1
                    : string.Equals(value, "no", StringComparison.OrdinalIgnoreCase) ? 0
                    : int.TryParse(value, System.Globalization.NumberStyles.Integer, invariant, out int parsed) ? parsed : (int?)null;
                if (number != null)
                {
                    yield return new ScheduleFilter(fieldId, type, number.Value);
                }
            }
            else if (kind == "number")
            {
                if (double.TryParse(value, System.Globalization.NumberStyles.Float, invariant, out double number))
                {
                    if (spec != null && UnitUtils.IsMeasurableSpec(spec))
                    {
                        number = UnitUtils.ConvertToInternalUnits(number, doc.GetUnits().GetFormatOptions(spec).GetUnitTypeId());
                    }
                    yield return new ScheduleFilter(fieldId, type, number);
                }
            }
            if (kind != "element")
            {
                yield return new ScheduleFilter(fieldId, type, rule.Value);
            }
            ElementId? element = DdmElementNamed(doc, rule.Value);
            if (element != null)
            {
                yield return new ScheduleFilter(fieldId, type, element);
            }
        }

        /// <summary>An element a filter can name (a level, a phase, a global parameter, else anything), or null.</summary>
        private static ElementId? DdmElementNamed(Document doc, string name)
        {
            if (name.Length == 0)
            {
                return null;
            }
            foreach (System.Type kind in new[] { typeof(Level), typeof(Phase), typeof(GlobalParameter) })
            {
                Element? found = new FilteredElementCollector(doc).OfClass(kind).FirstOrDefault(element => element.Name == name);
                if (found != null)
                {
                    return found.Id;
                }
            }
            return new FilteredElementCollector(doc).WhereElementIsNotElementType().FirstOrDefault(element => element.Name == name)?.Id
                ?? new FilteredElementCollector(doc).WhereElementIsElementType().FirstOrDefault(element => element.Name == name)?.Id;
        }

        private static string DdmShortList(List<string> names)
        {
            const int shown = 15;
            string list = string.Join("\n", names.Take(shown));
            return names.Count > shown ? list + $"\n...and {names.Count - shown} more" : list;
        }

        /// <summary>
        /// Ask which schedules to build (all, or those checked in a searchable list) and whether
        /// to override Revit schedules that already exist. Returns null if the user cancels.
        /// </summary>
        private DdmChoice? DdmAskWhatToBuild(Document doc, DdmTracker tracker, IntPtr owner, IEnumerable<string>? preselected = null)
        {
            var inProject = new HashSet<string>(new FilteredElementCollector(doc)
                .OfClass(typeof(ViewSchedule))
                .Cast<ViewSchedule>()
                .Where(view => !view.IsTemplate)
                .Select(view => view.Name));
            var alreadyBuilt = new HashSet<string>(DdmSchedules
                .Where(spec => DdmRevitNames(spec.Name).Any(inProject.Contains) || tracker.HasAny(spec))
                .Select(spec => spec.Name));
            List<string> names = DdmSchedules.Select(spec => spec.Name).ToList();
            var chosen = new HashSet<string>(preselected ?? Enumerable.Empty<string>());

            using var form = new WinForms.Form
            {
                Text = DdmTitle,
                Font = new Drawing.Font("Segoe UI", 9F),
                AutoScaleMode = WinForms.AutoScaleMode.Font,
                StartPosition = WinForms.FormStartPosition.CenterParent,
                Size = new Drawing.Size(560, 680),
                MinimumSize = new Drawing.Size(420, 420),
                MinimizeBox = false,
                MaximizeBox = false,
                ShowInTaskbar = false,
            };
            var allRadio = new WinForms.RadioButton { Text = $"Rebuild All Schedules ({names.Count})", Checked = true, AutoSize = true };
            var selectedRadio = new WinForms.RadioButton { Text = "Rebuild Selected Schedules:", AutoSize = true };
            var search = new WinForms.TextBox { PlaceholderText = "Search", Dock = WinForms.DockStyle.Fill };
            var list = new WinForms.CheckedListBox { CheckOnClick = true, IntegralHeight = false, Dock = WinForms.DockStyle.Fill };
            var selectAll = new WinForms.Button { Text = "Select All", AutoSize = true };
            var clear = new WinForms.Button { Text = "Clear", AutoSize = true };
            var note = new WinForms.Label
            {
                Text = "\u2713 = already in this project (its 3 Revit schedules, or some of them).",
                AutoSize = true,
                ForeColor = Drawing.SystemColors.GrayText,
            };
            var overrideBox = new WinForms.CheckBox { Text = "Override Existing Schedules", Checked = true, AutoSize = true };
            var build = new WinForms.Button { DialogResult = WinForms.DialogResult.OK, AutoSize = true };
            var cancel = new WinForms.Button { Text = "Cancel", DialogResult = WinForms.DialogResult.Cancel, AutoSize = true };

            var listButtons = new WinForms.FlowLayoutPanel { AutoSize = true, Dock = WinForms.DockStyle.Fill, Margin = WinForms.Padding.Empty };
            listButtons.Controls.AddRange(new WinForms.Control[] { selectAll, clear, note });
            var buttons = new WinForms.FlowLayoutPanel
            {
                FlowDirection = WinForms.FlowDirection.RightToLeft,
                AutoSize = true,
                Dock = WinForms.DockStyle.Fill,
                Margin = WinForms.Padding.Empty,
            };
            buttons.Controls.AddRange(new WinForms.Control[] { cancel, build });
            var layout = new WinForms.TableLayoutPanel { Dock = WinForms.DockStyle.Fill, ColumnCount = 1, Padding = new WinForms.Padding(10) };
            layout.ColumnStyles.Add(new WinForms.ColumnStyle(WinForms.SizeType.Percent, 100));
            WinForms.Control[] rows = { allRadio, selectedRadio, search, list, listButtons, overrideBox, buttons };
            foreach (WinForms.Control control in rows)
            {
                layout.RowStyles.Add(control == list
                    ? new WinForms.RowStyle(WinForms.SizeType.Percent, 100)
                    : new WinForms.RowStyle(WinForms.SizeType.AutoSize));
                layout.Controls.Add(control);
            }
            form.Controls.Add(layout);
            form.AcceptButton = build;
            form.CancelButton = cancel;

            bool filling = false;
            void UpdateBuildButton()
            {
                build.Text = allRadio.Checked ? $"Build All ({names.Count})" : $"Build Selected ({chosen.Count})";
                build.Enabled = allRadio.Checked || chosen.Count > 0;
            }
            void FillList()
            {
                filling = true;
                list.BeginUpdate();
                list.Items.Clear();
                string[] words = search.Text.ToLowerInvariant().Split(' ', StringSplitOptions.RemoveEmptyEntries);
                foreach (string name in names.Where(name => words.All(word => name.ToLowerInvariant().Contains(word))))
                {
                    list.Items.Add(new DdmListItem(name, alreadyBuilt.Contains(name)), chosen.Contains(name));
                }
                list.EndUpdate();
                filling = false;
            }
            void CheckShown(bool check)
            {
                for (int index = 0; index < list.Items.Count; index++)
                {
                    list.SetItemChecked(index, check);
                }
            }

            list.ItemCheck += (_, e) =>
            {
                if (filling)
                {
                    return;
                }
                string name = ((DdmListItem)list.Items[e.Index]).Name;
                if (e.NewValue == WinForms.CheckState.Checked)
                {
                    chosen.Add(name);
                }
                else
                {
                    chosen.Remove(name);
                }
                // Picking schedules means building the picked ones.
                selectedRadio.Checked = true;
                // ItemCheck comes before the change; count it once the change is made.
                form.BeginInvoke(new Action(UpdateBuildButton));
            };
            search.TextChanged += (_, _) => FillList();
            allRadio.CheckedChanged += (_, _) => UpdateBuildButton();
            selectAll.Click += (_, _) => CheckShown(true);
            clear.Click += (_, _) => CheckShown(false);
            if (chosen.Count > 0)
            {
                selectedRadio.Checked = true;
            }
            FillList();
            UpdateBuildButton();

            if (form.ShowDialog(new DdmOwner(owner)) != WinForms.DialogResult.OK)
            {
                return null;
            }
            return new DdmChoice(allRadio.Checked ? new HashSet<string>(names) : chosen, overrideBox.Checked);
        }

        private static IEnumerable<string> DdmRevitNames(string name)
        {
            yield return DdmModelPrefix + name;
            yield return name + DdmWorkingSuffix;
            yield return name;
        }

        /// <summary>
        /// A database schedule's Revit schedules, by role and name: model, working, finished, then
        /// (unless <paramref name="withParts"/> is false) its sheet parts.
        /// </summary>
        private static IEnumerable<(string Role, string Name)> DdmRoles(DdmSchedule spec, bool withParts = true)
        {
            yield return (DdmModelRole, DdmModelPrefix + spec.Name);
            yield return (DdmWorkingRole, spec.Name + DdmWorkingSuffix);
            yield return (DdmFinishedRole, spec.Name);
            if (!withParts)
            {
                yield break;
            }
            for (int index = 0; index < spec.SheetParts.Length; index++)
            {
                yield return (DdmPartRole(index + 1), spec.SheetParts[index].Name);
            }
        }

        /// <summary>A calculated value or percentage column: no database parameter behind it.</summary>
        private static bool DdmIsCalculated(ScheduleField field) =>
            field.FieldType == ScheduleFieldType.Formula || field.FieldType == ScheduleFieldType.Percentage;

        /// <summary>Whether a column shows the database's header, width (to 0.01 in) and format.</summary>
        private static bool DdmColumnSettingsMatch(Document doc, ScheduleField field, DdmColumn column) =>
            field.ColumnHeading == column.Header
            && Math.Abs(field.GridColumnWidth - column.WidthFeet) * 12 <= 0.01
            && DdmFormatMatches(doc, field, column.FormatOptions);

        private static void DdmBuildSchedule(
            Document doc, DdmTracker tracker, DdmNamePrompt namePrompt, string role, string viewName, ElementId categoryId, DdmSchedule spec, bool hideHiddenColumns,
            bool overrideExisting, List<string> created, List<string> updated, List<string> renamed, List<string> skipped, List<string> problems,
            ISet<string>? shownColumns = null, bool writeComments = true)
        {
            string key = DdmTracker.Key(spec, role);
            ViewSchedule? named = new FilteredElementCollector(doc)
                .OfClass(typeof(ViewSchedule))
                .Cast<ViewSchedule>()
                .FirstOrDefault(view => !view.IsTemplate && view.Name == viewName);
            // The recorded schedule, whatever it's called now; otherwise take over the one with
            // this name, unless it's recorded as another database schedule's.
            ViewSchedule? existing = tracker.Find(key);
            if (existing == null && named != null && !tracker.IsAnothersSchedule(named, key))
            {
                existing = named;
            }
            if (existing != null && !overrideExisting)
            {
                skipped.Add(existing.Name);
                return;
            }

            string finalName = viewName;
            if (existing != null && existing.Name != viewName)
            {
                switch (namePrompt.Ask(existing.Name, viewName))
                {
                    case DdmNameChoice.LeaveUnchanged:
                        skipped.Add(existing.Name);
                        return;
                    case DdmNameChoice.KeepRevitName:
                        finalName = existing.Name;
                        break;
                    case DdmNameChoice.CreateNew:
                        // The old schedule stays in the project, no longer tracked.
                        existing = null;
                        break;
                }
            }
            if (finalName == viewName && named != null && (existing == null || !named.Id.Equals(existing.Id)))
            {
                problems.Add($"{viewName}: another Revit schedule already has this name; left unchanged.");
                return;
            }
            if (existing != null && !existing.Definition.CategoryId.Equals(categoryId))
            {
                problems.Add($"{viewName}: a schedule with this name lists a different category; left unchanged.");
                return;
            }

            using (var tx = new Transaction(doc, (existing == null ? "Create" : "Update") + " Schedule - " + viewName))
            {
                try
                {
                    tx.Start();
                    ViewSchedule schedule = existing ?? ViewSchedule.CreateSchedule(doc, categoryId);
                    string oldName = schedule.Name;
                    if (oldName != finalName)
                    {
                        schedule.Name = finalName;
                    }

                    // A template that controls fields or filters would block the rebuild; reapplied below.
                    schedule.ViewTemplateId = ElementId.InvalidElementId;
                    ScheduleDefinition definition = schedule.Definition;
                    DdmRemoveCommentRows(schedule);
                    definition.IsItemized = spec.Itemize;
                    definition.ClearSortGroupFields();
                    definition.ClearFilters();
                    definition.ClearFields();
                    IList<SchedulableField> schedulable = definition.GetSchedulableFields();

                    var visible = new List<string>();
                    // Each column's field, for the sort levels.
                    var fieldIds = new Dictionary<string, ScheduleFieldId>();
                    ScheduleField? filterField = null;
                    foreach (DdmColumn column in spec.Columns)
                    {
                        ScheduleField? field;
                        if (column.Parts.Length > 0)
                        {
                            field = DdmAddCombinedField(doc, definition, schedulable, column, viewName, problems);
                            if (field == null)
                            {
                                continue;
                            }
                        }
                        else
                        {
                            SchedulableField? candidate = DdmFindField(doc, schedulable, column.Parameter);
                            if (candidate == null)
                            {
                                problems.Add($"{viewName}: no schedulable parameter '{column.Parameter}'; column left out.");
                                continue;
                            }
                            field = definition.AddField(candidate);
                        }
                        field.ColumnHeading = column.Header;
                        field.GridColumnWidth = column.WidthFeet;
                        // A sheet part also hides the columns of the other parts.
                        field.IsHidden = (hideHiddenColumns && column.Hidden)
                            || (shownColumns != null && !shownColumns.Contains(column.Parameter));
                        try
                        {
                            DdmApplyFormatOptions(doc, field, column.FormatOptions, viewName, column.Parameter, problems);
                        }
                        catch (Exception ex) when (ex is ArgumentException || ex is InvalidOperationException
                            || ex is Autodesk.Revit.Exceptions.ApplicationException)
                        {
                            // One column's format mustn't stop the whole schedule (user, 2026-12-14).
                            problems.Add($"{viewName}: {column.Parameter}: unit format skipped. {ex.Message}");
                        }
                        try
                        {
                            field.HorizontalAlignment = ScheduleHorizontalAlignment.Center;
                        }
                        catch (Autodesk.Revit.Exceptions.ApplicationException)
                        {
                            // Some fields can't be centered; keep the default alignment.
                        }
                        if (!field.IsHidden)
                        {
                            visible.Add(column.Parameter);
                        }
                        if (column.Parts.Length == 0)
                        {
                            fieldIds[column.Parameter] = field.FieldId;
                        }
                        if (column.Parameter == DdmFilterParameter)
                        {
                            filterField = field;
                        }
                    }
                    if (definition.GetFieldCount() == 0)
                    {
                        tx.RollBack();
                        problems.Add($"{viewName}: none of its parameters can be scheduled here; not {(existing == null ? "created" : "updated")}.");
                        return;
                    }

                    if (filterField == null)
                    {
                        SchedulableField? candidate = DdmFindField(doc, schedulable, DdmFilterParameter);
                        if (candidate != null)
                        {
                            filterField = definition.AddField(candidate);
                            filterField.IsHidden = true;
                        }
                    }
                    if (filterField == null)
                    {
                        problems.Add($"{viewName}: no '{DdmFilterParameter}' parameter to filter on; it lists every element of its category.");
                    }
                    else
                    {
                        definition.AddFilter(new ScheduleFilter(filterField.FieldId, ScheduleFilterType.Equal, spec.FilterValue));
                    }
                    DdmApplyFilters(doc, definition, spec, fieldIds, viewName, problems);
                    DdmApplySorting(definition, spec.Sorting, fieldIds, viewName, problems);

                    foreach (DdmHeaderGroup group in spec.HeaderGroups)
                    {
                        List<int> columns = group.Parameters
                            .Select(parameter => visible.IndexOf(parameter))
                            .Where(index => index >= 0)
                            .OrderBy(index => index)
                            .ToList();
                        if (columns.Count == 0)
                        {
                            continue;
                        }
                        int left = columns[0];
                        int right = columns[columns.Count - 1];
                        if (right - left + 1 != columns.Count || !schedule.CanGroupHeaders(0, left, 0, right))
                        {
                            problems.Add($"{viewName}: couldn't group headers under '{group.Caption}'.");
                            continue;
                        }
                        schedule.GroupHeaders(0, left, 0, right, group.Caption);
                    }

                    if (spec.ViewTemplate.Length > 0)
                    {
                        ViewSchedule? template = new FilteredElementCollector(doc)
                            .OfClass(typeof(ViewSchedule))
                            .Cast<ViewSchedule>()
                            .FirstOrDefault(view => view.IsTemplate && view.Name == spec.ViewTemplate);
                        if (template == null)
                        {
                            problems.Add($"{viewName}: no schedule view template named '{spec.ViewTemplate}'; none applied.");
                        }
                        else
                        {
                            schedule.ViewTemplateId = template.Id;
                        }
                    }

                    if (writeComments)
                    {
                        DdmWriteComments(doc, schedule, spec, viewName);
                    }

                    tracker.Record(key, schedule);
                    if (role == DdmFinishedRole)
                    {
                        tracker.RecordSynced(spec.Guid, DdmScheduleData.SpecJson(spec));
                    }
                    tx.Commit();
                    (existing == null ? created : updated).Add(finalName);
                    if (existing != null && oldName != finalName)
                    {
                        renamed.Add($"{oldName} -> {finalName}");
                    }
                }
                catch (Exception ex)
                {
                    if (tx.GetStatus() == TransactionStatus.Started)
                    {
                        tx.RollBack();
                    }
                    problems.Add($"{viewName}: {ex.Message}");
                }
            }
        }

        /// <summary>
        /// Set the Sorting/Grouping tab (but Itemize): a level sorts by one of the columns just added;
        /// one whose column couldn't be added is left out, with a problem noted.
        /// </summary>
        private static void DdmApplySorting(
            ScheduleDefinition definition, DdmSorting sorting, Dictionary<string, ScheduleFieldId> fieldIds,
            string viewName, List<string> problems)
        {
            definition.ClearSortGroupFields();
            foreach (DdmSortLevel level in sorting.Levels)
            {
                if (!fieldIds.TryGetValue(level.Parameter, out ScheduleFieldId? fieldId))
                {
                    problems.Add($"{viewName}: can't sort by '{level.Parameter}': it isn't a column here.");
                    continue;
                }
                var sort = new ScheduleSortGroupField(
                    fieldId, level.Descending ? ScheduleSortOrder.Descending : ScheduleSortOrder.Ascending)
                {
                    ShowHeader = level.ShowHeader,
                    ShowFooter = level.ShowFooter,
                    ShowBlankLine = level.ShowBlankLine,
                };
                if (level.ShowFooter)
                {
                    sort.ShowFooterTitle = level.ShowFooterTitle;
                    sort.ShowFooterCount = level.ShowFooterCount;
                }
                definition.AddSortGroupField(sort);
            }
            definition.ShowGrandTotal = sorting.ShowGrandTotal;
            if (sorting.ShowGrandTotal)
            {
                definition.ShowGrandTotalTitle = sorting.ShowGrandTotalTitle;
                definition.ShowGrandTotalCount = sorting.ShowGrandTotalCount;
                if (sorting.ShowGrandTotalTitle)
                {
                    definition.GrandTotalTitle = sorting.GrandTotalTitle;
                }
            }
        }

        /// <summary>A Revit schedule's Sorting/Grouping (but Itemize), as the database holds it.</summary>
        private static DdmSorting DdmReadSorting(Document doc, ScheduleDefinition definition)
        {
            var levels = new List<DdmSortLevel>();
            for (int index = 0; index < definition.GetSortGroupFieldCount(); index++)
            {
                ScheduleSortGroupField sort = definition.GetSortGroupField(index);
                ScheduleField field = definition.GetField(sort.FieldId);
                string name = DdmIsCalculated(field)
                    ? field.GetName()
                    : DdmFieldName(doc, field);
                levels.Add(new DdmSortLevel(
                    name, sort.SortOrder == ScheduleSortOrder.Descending, sort.ShowHeader, sort.ShowFooter,
                    sort.ShowFooterTitle, sort.ShowFooterCount, sort.ShowBlankLine));
            }
            return new DdmSorting(
                levels.ToArray(), definition.ShowGrandTotal, definition.ShowGrandTotalTitle,
                definition.ShowGrandTotalCount, definition.GrandTotalTitle ?? "");
        }

        /// <summary>
        /// Add a combined parameter column: one cell joining its parts' values, each with its
        /// prefix and suffix, and its separator before the next part. Null, with a problem noted,
        /// when a part can't be scheduled here or Revit refuses the parts.
        /// </summary>
        private static ScheduleField? DdmAddCombinedField(
            Document doc, ScheduleDefinition definition, IList<SchedulableField> schedulable, DdmColumn column,
            string viewName, List<string> problems)
        {
            var data = new List<TableCellCombinedParameterData>();
            foreach (DdmPart part in column.Parts)
            {
                SchedulableField? candidate = DdmFindField(doc, schedulable, part.Parameter);
                if (candidate == null)
                {
                    problems.Add($"{viewName}: no schedulable parameter '{part.Parameter}' for combined column '{column.Parameter}'; column left out.");
                    return null;
                }
                TableCellCombinedParameterData item = TableCellCombinedParameterData.Create();
                item.ParamId = candidate.ParameterId;
                item.Prefix = part.Prefix;
                item.Suffix = part.Suffix;
                item.Separator = part.Separator;
                data.Add(item);
            }
            if (!definition.IsValidCombinedParameters(data))
            {
                problems.Add($"{viewName}: Revit won't combine the parts of '{column.Parameter}'; column left out.");
                return null;
            }
            return definition.InsertCombinedParameterField(data, column.Parameter, definition.GetFieldCount());
        }

        /// <summary>Whether Revit can give this column a unit format: a number with units (Number, Length,
        /// Airflow...). Text, Integer and Yes/No columns can't; asking Revit to format them throws
        /// "specTypeId is not a measurable spec identifier".</summary>
        private static bool DdmCanFormat(ScheduleField field)
        {
            try
            {
                ForgeTypeId spec = field.GetSpecTypeId();
                return spec != null && UnitUtils.IsMeasurableSpec(spec);
            }
            catch (Exception ex) when (ex is ArgumentException || ex is InvalidOperationException
                || ex is Autodesk.Revit.Exceptions.ApplicationException)
            {
                return false;
            }
        }

        /// <summary>A column's type as Revit names it, e.g. "Integer" or "Text".</summary>
        private static string DdmSpecLabel(ScheduleField field)
        {
            try
            {
                ForgeTypeId spec = field.GetSpecTypeId();
                string label = spec == null || string.IsNullOrEmpty(spec.TypeId) ? "" : LabelUtils.GetLabelForSpec(spec);
                return string.IsNullOrEmpty(label) ? "not a number with units" : label;
            }
            catch (Exception ex) when (ex is ArgumentException || ex is InvalidOperationException
                || ex is Autodesk.Revit.Exceptions.ApplicationException)
            {
                return "not a number with units";
            }
        }

        private static void DdmApplyFormatOptions(
            Document doc, ScheduleField field, DdmFormatOptions? requested, string viewName, string parameter, List<string> problems)
        {
            if (requested == null)
            {
                return;
            }
            if (!DdmCanFormat(field))
            {
                // The database formats it as a number, but in this project it's another type: usually a family
                // or project parameter of the same name with a different type. Build the rest; say which.
                if (requested.UseDefault != true)
                {
                    problems.Add($"{viewName}: {parameter} is {DdmSpecLabel(field)} in Revit, so its unit format "
                        + "was skipped. Check that parameter's type in the families or project parameters.");
                }
                return;
            }
            if (requested.UseDefault == true)
            {
                field.SetFormatOptions(new FormatOptions());
                return;
            }
            field.SetFormatOptions(DdmCreateFormatOptions(doc, field, requested));
        }

        private static FormatOptions DdmCreateFormatOptions(Document doc, ScheduleField field, DdmFormatOptions requested)
        {
            ForgeTypeId spec = field.GetSpecTypeId();
            FormatOptions projectDefaults = doc.GetUnits().GetFormatOptions(spec);
            ForgeTypeId unit = requested.UnitTypeId == null
                ? projectDefaults.GetUnitTypeId()
                : new ForgeTypeId(requested.UnitTypeId);
            if (!UnitUtils.GetValidUnits(spec).Any(valid => valid.TypeId == unit.TypeId))
            {
                throw new InvalidOperationException($"Unit '{unit.TypeId}' is not valid for '{field.GetName()}'.");
            }

            var options = new FormatOptions(unit);
            ForgeTypeId projectSymbol = projectDefaults.GetSymbolTypeId();
            if (requested.SymbolTypeId != null)
            {
                options.SetSymbolTypeId(new ForgeTypeId(requested.SymbolTypeId));
            }
            else if (projectSymbol != null && string.IsNullOrEmpty(projectSymbol.TypeId))
            {
                options.SetSymbolTypeId(new ForgeTypeId(string.Empty));
            }
            else if (projectSymbol != null && FormatOptions.IsValidSymbol(unit, projectSymbol))
            {
                options.SetSymbolTypeId(projectSymbol);
            }

            bool usesProjectUnit = unit.TypeId == projectDefaults.GetUnitTypeId().TypeId;
            if (requested.Accuracy != null)
            {
                options.Accuracy = requested.Accuracy.Value;
                if (Math.Abs(options.Accuracy - requested.Accuracy.Value) > 1e-12)
                {
                    throw new InvalidOperationException(
                        $"Accuracy {requested.Accuracy.Value:G} is not supported for '{field.GetName()}'; "
                        + $"Revit supports {options.Accuracy:G} for this unit.");
                }
            }
            else if (usesProjectUnit)
            {
                options.Accuracy = projectDefaults.Accuracy;
            }
            options.SuppressLeadingZeros = requested.SuppressLeadingZeros ?? (usesProjectUnit && projectDefaults.SuppressLeadingZeros);
            options.SuppressTrailingZeros = requested.SuppressTrailingZeros ?? (usesProjectUnit && projectDefaults.SuppressTrailingZeros);
            options.UseDigitGrouping = requested.UseDigitGrouping ?? (usesProjectUnit && projectDefaults.UseDigitGrouping);
            return options;
        }

        private static bool DdmFormatMatches(Document doc, ScheduleField field, DdmFormatOptions? requested)
        {
            if (!DdmCanFormat(field))
            {
                // No format is possible, so there's nothing to update (the build reports it).
                return true;
            }
            FormatOptions actual = field.GetFormatOptions();
            if (requested == null)
            {
                return actual.UseDefault;
            }
            if (requested.UseDefault == true)
            {
                return actual.UseDefault;
            }
            if (actual.UseDefault)
            {
                return false;
            }
            FormatOptions expected = DdmCreateFormatOptions(doc, field, requested);
            ForgeTypeId? actualSymbol = actual.GetSymbolTypeId();
            ForgeTypeId? expectedSymbol = expected.GetSymbolTypeId();
            return actual.GetUnitTypeId().TypeId == expected.GetUnitTypeId().TypeId
                && (actualSymbol?.TypeId ?? "") == (expectedSymbol?.TypeId ?? "")
                && Math.Abs(actual.Accuracy - expected.Accuracy) <= 1e-12
                && actual.SuppressLeadingZeros == expected.SuppressLeadingZeros
                && actual.SuppressTrailingZeros == expected.SuppressTrailingZeros
                && actual.UseDigitGrouping == expected.UseDigitGrouping;
        }

        private static object? DdmSnapshotFormatOptions(
            Document doc, ScheduleField field, DdmSchedule spec, string parameter)
        {
            DdmFormatOptions? requested = spec.Columns.FirstOrDefault(column => column.Parameter == parameter)?.FormatOptions;
            if (!DdmCanFormat(field))
            {
                return null;
            }
            if (DdmFormatMatches(doc, field, requested))
            {
                return requested == null ? null : DdmScheduleData.FormatOptionsJson(requested);
            }
            return DdmReadFormatOptions(field);
        }

        private static SchedulableField? DdmFindField(Document doc, IList<SchedulableField> fields, string parameter)
        {
            // Prefer the instance parameter when a name is schedulable more than one way.
            return fields
                .Where(field => field.GetName(doc) == parameter)
                .OrderBy(field => field.FieldType == ScheduleFieldType.Instance ? 0 : 1)
                .FirstOrDefault();
        }

        private enum DdmNameChoice
        {
            UseDatabaseName,
            KeepRevitName,
            LeaveUnchanged,
            CreateNew,
        }

        /// <summary>Asks what to do about a schedule whose name differs from the database's.</summary>
        private sealed class DdmNamePrompt
        {
            private DdmNameChoice? _forTheRest;

            public DdmNameChoice Ask(string revitName, string databaseName)
            {
                if (_forTheRest != null)
                {
                    return _forTheRest.Value;
                }
                var dialog = new TaskDialog(DdmTitle)
                {
                    MainInstruction = "Schedule Name Has Changed",
                    MainContent = $"Revit Name: {revitName}\nDatabase Name: {databaseName}",
                    VerificationText = "Do the Same for the Rest",
                    CommonButtons = TaskDialogCommonButtons.Cancel,
                };
                dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink1, "Use Database Name", "Rename the Revit schedule and update it.");
                dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink2, "Keep Revit Name", "Update the Revit schedule and leave its name.");
                dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink3, "Leave Unchanged", "Don't change this Revit schedule.");
                dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink4, "Create New Schedule", "Build a new schedule with the database name. The old one stays, no longer tracked.");
                TaskDialogResult result = dialog.Show();
                DdmNameChoice choice = result switch
                {
                    TaskDialogResult.CommandLink1 => DdmNameChoice.UseDatabaseName,
                    TaskDialogResult.CommandLink2 => DdmNameChoice.KeepRevitName,
                    TaskDialogResult.CommandLink4 => DdmNameChoice.CreateNew,
                    // Cancel changes nothing.
                    _ => DdmNameChoice.LeaveUnchanged,
                };
                if (result != TaskDialogResult.Cancel && dialog.WasVerificationChecked())
                {
                    _forTheRest = choice;
                }
                return choice;
            }
        }

        /// <summary>
        /// The project's record of which Revit schedule is which: "database GUID|role" to the
        /// Revit schedule's UniqueId, in Extensible Storage on one DataStorage element.
        /// </summary>
        private sealed class DdmTracker
        {
            private const string FieldName = "ScheduleIds";
            private static readonly Guid SchemaId = new Guid("b7d4e2a6-5c1f-4f83-9a2e-6d0c8e3f1a57");

            // The last sync: schedule GUID to the spec (JSON) last built or accepted. Its own schema,
            // since a schema can't gain a field; it sits on the same DataStorage element.
            private const string SyncedFieldName = "Specs";
            private static readonly Guid SyncedSchemaId = new Guid("3c9a5e71-8d2f-4b6a-a1c4-7e0f2d9b8a63");

            private readonly Document _doc;
            private readonly Dictionary<string, string> _ids = new Dictionary<string, string>();
            private readonly Dictionary<string, string> _synced = new Dictionary<string, string>();
            private readonly HashSet<string> _databaseGuids;
            private DataStorage? _storage;

            public DdmTracker(Document doc, IEnumerable<DdmSchedule> schedules)
            {
                _doc = doc;
                _databaseGuids = new HashSet<string>(schedules.Select(spec => spec.Guid));
                Schema? schema = Schema.Lookup(SchemaId);
                if (schema == null)
                {
                    return;
                }
                _storage = new FilteredElementCollector(doc)
                    .OfClass(typeof(DataStorage))
                    .Cast<DataStorage>()
                    .FirstOrDefault(element => element.GetEntity(schema).IsValid());
                if (_storage != null)
                {
                    foreach (KeyValuePair<string, string> pair in _storage.GetEntity(schema).Get<IDictionary<string, string>>(FieldName))
                    {
                        _ids[pair.Key] = pair.Value;
                    }
                    Schema? syncedSchema = Schema.Lookup(SyncedSchemaId);
                    Entity? synced = syncedSchema == null ? null : _storage.GetEntity(syncedSchema);
                    if (synced != null && synced.IsValid())
                    {
                        foreach (KeyValuePair<string, string> pair in synced.Get<IDictionary<string, string>>(SyncedFieldName))
                        {
                            _synced[pair.Key] = pair.Value;
                        }
                    }
                }
            }

            /// <summary>The spec last synced for a database schedule, or null.</summary>
            public string? Synced(string guid) => _synced.TryGetValue(guid, out string? spec) ? spec : null;

            public IReadOnlyDictionary<string, string> AllSynced() => _synced;

            /// <summary>Remember <paramref name="spec"/> as the last sync; needs an open transaction.</summary>
            public void RecordSynced(string guid, string spec)
            {
                _synced[guid] = spec;
                Schema schema = Schema.Lookup(SyncedSchemaId) ?? BuildSyncedSchema();
                if (_storage == null || !_storage.IsValidObject)
                {
                    _storage = DataStorage.Create(_doc);
                    // The schedule record lives on the same element.
                    var ids = new Entity(Schema.Lookup(SchemaId) ?? BuildSchema());
                    ids.Set<IDictionary<string, string>>(FieldName, _ids);
                    _storage.SetEntity(ids);
                }
                var entity = new Entity(schema);
                entity.Set<IDictionary<string, string>>(SyncedFieldName, _synced);
                _storage.SetEntity(entity);
            }

            private static Schema BuildSyncedSchema()
            {
                var builder = new SchemaBuilder(SyncedSchemaId);
                builder.SetSchemaName("DdmScheduleSynced");
                builder.SetReadAccessLevel(AccessLevel.Public);
                builder.SetWriteAccessLevel(AccessLevel.Public);
                builder.AddMapField(SyncedFieldName, typeof(string), typeof(string));
                return builder.Finish();
            }

            public static string Key(DdmSchedule spec, string role) => spec.Guid + "|" + role;

            /// <summary>The UniqueIds of every Revit schedule in the record.</summary>
            public HashSet<string> RecordedIds() => new HashSet<string>(_ids.Values);

            /// <summary>The recorded Revit schedule, or null if none or it has been deleted.</summary>
            public ViewSchedule? Find(string key)
            {
                return _ids.TryGetValue(key, out string? id) ? _doc.GetElement(id) as ViewSchedule : null;
            }

            public bool HasAny(DdmSchedule spec)
            {
                return new[] { DdmModelRole, DdmWorkingRole, DdmFinishedRole }.Any(role => Find(Key(spec, role)) != null);
            }

            /// <summary>
            /// Whether the record has this Revit schedule under another key of a schedule still in
            /// the database. Keys of schedules no longer in the database don't count: re-importing
            /// the workbook gives its schedules new GUIDs, and they take over by name.
            /// </summary>
            public bool IsAnothersSchedule(ViewSchedule schedule, string key)
            {
                return _ids.Any(pair => pair.Key != key
                    && pair.Value == schedule.UniqueId
                    && _databaseGuids.Contains(pair.Key.Split('|')[0]));
            }

            /// <summary>Record a Revit schedule; needs an open transaction.</summary>
            public void Record(string key, ViewSchedule schedule)
            {
                _ids[key] = schedule.UniqueId;
                Schema schema = Schema.Lookup(SchemaId) ?? BuildSchema();
                // Not valid if the transaction that created it was rolled back.
                if (_storage == null || !_storage.IsValidObject)
                {
                    _storage = DataStorage.Create(_doc);
                }
                var entity = new Entity(schema);
                entity.Set<IDictionary<string, string>>(FieldName, _ids);
                _storage.SetEntity(entity);
            }

            private static Schema BuildSchema()
            {
                var builder = new SchemaBuilder(SchemaId);
                builder.SetSchemaName("DdmScheduleTracking");
                builder.SetReadAccessLevel(AccessLevel.Public);
                builder.SetWriteAccessLevel(AccessLevel.Public);
                builder.AddMapField(FieldName, typeof(string), typeof(string));
                return builder.Finish();
            }
        }

        private sealed class DdmChoice
        {
            public DdmChoice(HashSet<string> names, bool overrideExisting)
            {
                Names = names;
                OverrideExisting = overrideExisting;
            }

            public HashSet<string> Names { get; }
            public bool OverrideExisting { get; }
        }

        private sealed class DdmListItem
        {
            public DdmListItem(string name, bool inProject)
            {
                Name = name;
                InProject = inProject;
            }

            public string Name { get; }
            public bool InProject { get; }

            public override string ToString() => InProject ? Name + "   \u2713" : Name;
        }

        // Revit's main window, so the dialog opens over it.
        private sealed class DdmOwner : WinForms.IWin32Window
        {
            public DdmOwner(IntPtr handle)
            {
                Handle = handle;
            }

            public IntPtr Handle { get; }
        }
    }

    /// <summary>What a save in the Design Data Manager means for this project's schedules.</summary>
    public sealed class DdmSavedCheck
    {
        // Changed in the database only since the last sync: apply them.
        public List<DdmSchedule> ToApply { get; } = new List<DdmSchedule>();
        // Changed in Revit too: review them in the Design Data Manager first.
        public List<DdmSchedule> ChangedInBoth { get; } = new List<DdmSchedule>();
        // Revit already shows the database's version (accepted from Revit): just mark them synced.
        public List<DdmSchedule> AlreadyInRevit { get; } = new List<DdmSchedule>();
        // In ToApply too: in the project, but never synced with the database here, and different from it.
        public List<DdmSchedule> NotYetSynced { get; } = new List<DdmSchedule>();
    }
}
