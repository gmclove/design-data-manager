using Autodesk.Revit.DB;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;
using DesignDataManager.Schedules;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace DesignDataManager.Revit
{
    /// <summary>
    /// Brings a save in the Design Data Manager into the open project. The app's Save rewrites the
    /// schedules file; this notices, and on Revit's own thread (an external event) sorts the
    /// project's schedules against their last sync and asks: Apply, Review or Later. Nothing in the
    /// model changes without a click. Later asks again when a project is next opened or activated.
    /// </summary>
    internal sealed class SyncWatcher : IExternalEventHandler, IDisposable
    {
        private const string Title = "Design Data Sync";
        // OneDrive and editors write a file in bursts; wait for the last write.
        private const int SettleMilliseconds = 1500;

        private readonly ExternalEvent _event;
        private FileSystemWatcher? _dataWatcher;
        // The app's Families tab asking for families to be read (user, 2026-12-23).
        private FileSystemWatcher? _readWatcher;
        private volatile bool _readPending;
        private FileSystemWatcher? _settingsWatcher;
        private System.Threading.Timer? _settle;
        private string? _watchedPath;
        // A save hasn't been dealt with yet (not checked, or the user chose Later).
        private volatile bool _pending;

        public SyncWatcher()
        {
            _event = ExternalEvent.Create(this);
        }

        public void Start(UIControlledApplication application)
        {
            Retarget();
            // The app records where it saves in settings.json; follow it if that changes.
            string settingsFolder = Path.GetDirectoryName(AddinSettings.SettingsPath)!;
            if (Directory.Exists(settingsFolder))
            {
                _settingsWatcher = new FileSystemWatcher(settingsFolder, Path.GetFileName(AddinSettings.SettingsPath))
                {
                    NotifyFilter = NotifyFilters.LastWrite | NotifyFilters.FileName,
                    EnableRaisingEvents = true,
                };
                _settingsWatcher.Changed += (_, _) => Retarget();
                _settingsWatcher.Created += (_, _) => Retarget();
            }
            application.ControlledApplication.DocumentOpened += (_, _) =>
            {
                if (_pending || _readPending)
                {
                    _event.Raise();
                }
            };
            application.ViewActivated += OnViewActivated;
        }

        private void OnViewActivated(object? sender, ViewActivatedEventArgs e)
        {
            if ((_pending || _readPending)
                && e.PreviousActiveView?.Document?.PathName != e.CurrentActiveView?.Document?.PathName)
            {
                _event.Raise();
            }
        }

        private void Retarget()
        {
            string? path = AddinSettings.ScheduleDataPath();
            if (path == null || path == _watchedPath)
            {
                return;
            }
            string? folder = Path.GetDirectoryName(path);
            if (folder == null || !Directory.Exists(folder))
            {
                return;
            }
            _dataWatcher?.Dispose();
            _watchedPath = path;
            _dataWatcher = new FileSystemWatcher(folder, Path.GetFileName(path))
            {
                NotifyFilter = NotifyFilters.LastWrite | NotifyFilters.FileName | NotifyFilters.Size,
                EnableRaisingEvents = true,
            };
            _dataWatcher.Changed += (_, _) => Saved();
            _dataWatcher.Created += (_, _) => Saved();
            _dataWatcher.Renamed += (_, _) => Saved();

            _readWatcher?.Dispose();
            _readWatcher = null;
            string? readRequest = AddinSettings.FamilyReadRequestPath();
            string? readFolder = readRequest == null ? null : Path.GetDirectoryName(readRequest);
            if (readRequest != null && readFolder != null && Directory.Exists(readFolder))
            {
                _readWatcher = new FileSystemWatcher(readFolder, Path.GetFileName(readRequest))
                {
                    NotifyFilter = NotifyFilters.LastWrite | NotifyFilters.FileName | NotifyFilters.Size,
                    EnableRaisingEvents = true,
                };
                _readWatcher.Changed += (_, _) => ReadRequested();
                _readWatcher.Created += (_, _) => ReadRequested();
                _readWatcher.Renamed += (_, _) => ReadRequested();
                if (File.Exists(readRequest))
                {
                    ReadRequested();  // asked for while Revit was closed
                }
            }
        }

        private void ReadRequested()
        {
            _readPending = true;
            _settle?.Dispose();
            _settle = new System.Threading.Timer(_ => _event.Raise(), null, SettleMilliseconds, System.Threading.Timeout.Infinite);
        }

        private void Saved()
        {
            _pending = true;
            _settle?.Dispose();
            _settle = new System.Threading.Timer(_ => _event.Raise(), null, SettleMilliseconds, System.Threading.Timeout.Infinite);
        }

        public void Execute(UIApplication application)
        {
            if (_readPending)
            {
                try
                {
                    ReadFamilies(application);
                }
                catch (Exception ex)
                {
                    _readPending = false;
                    TaskDialog.Show(Title, "Reading families for the Design Data Manager went wrong:\n\n"
                        + ex.GetType().Name + ": " + ex.Message + "\n\nNothing was changed.");
                }
            }
            // Any error is shown, not left to Revit (user, 2026-12-22: it froze or closed Revit, with no message).
            try
            {
                CheckAndAsk(application);
            }
            catch (Exception ex)
            {
                _pending = false;
                TaskDialog.Show(Title, "The database was saved, but checking this project's schedules went wrong:\n\n"
                    + ex.GetType().Name + ": " + ex.Message
                    + "\n\nNothing was changed. Use Build Schedules to update schedules by hand.");
            }
        }

        private void CheckAndAsk(UIApplication application)
        {
            Document? doc = application.ActiveUIDocument?.Document;
            if (!_pending || doc == null || doc.IsFamilyDocument || doc.IsReadOnly)
            {
                return;  // stays pending for the next project activated
            }
            // Nothing to ask and no request from Sync with Revit: don't even check the schedules (user, 2026-12-28).
            string? request = AddinSettings.RevitApplyPath();
            if (!AddinSettings.AskAfterSave() && (request == null || !File.Exists(request)))
            {
                _pending = false;
                return;
            }
            string? path = AddinSettings.ScheduleDataPath();
            if (path == null)
            {
                _pending = false;
                return;
            }
            DdmScheduleData data;
            try
            {
                data = DdmScheduleData.Load(path);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is InvalidDataException)
            {
                return;  // mid-write or unreadable; the next write raises again
            }

            var routine = new DdmScheduleRoutine(data.Schedules, data.Notes, data.Linker, data.FamilySchedules);
            DdmSavedCheck check;
            try
            {
                check = routine.CheckSaved(doc);
                if (check.AlreadyInRevit.Count > 0)
                {
                    routine.MarkSynced(doc, check.AlreadyInRevit);
                }
            }
            catch (Autodesk.Revit.Exceptions.ApplicationException ex)
            {
                // e.g. a workshared project where someone else has the sync record checked out.
                TaskDialog.Show(Title, "The database was saved, but this project's schedules couldn't be checked:\n" + ex.Message);
                _pending = false;
                return;
            }
            // Families whose database parameters changed since they were last applied here (user, 2026-12-14).
            DdmFamilyData? familyData = null;
            var families = new List<(Family Family, DdmFamilySpec Spec)>();
            try
            {
                familyData = DdmFamilyData.Load(path);
                if (familyData != null)
                {
                    families = FamilySync.Candidates(doc, familyData);
                }
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is System.Text.Json.JsonException
                || ex is KeyNotFoundException || ex is InvalidOperationException)
            {
                families.Clear();  // an older or unreadable file: schedules only
            }
            _pending = false;
            // Sent from the app's Sync with Revit table: the user already chose these schedules there.
            if (AskAboutRequest(application, doc, routine, check))
            {
                return;
            }
            // A plain save asks nothing (user, 2026-12-28): Sync with Revit sends updates. The old question comes
            // back only with "Ask in Revit after each save" on, in the app's Revit Macro Settings.
            if (!AddinSettings.AskAfterSave())
            {
                return;
            }
            if (check.ToApply.Count == 0 && check.ChangedInBoth.Count == 0 && families.Count == 0)
            {
                return;
            }

            int scheduleCount = check.ToApply.Count + check.ChangedInBoth.Count;
            var changed = new List<string>();
            if (scheduleCount > 0)
            {
                changed.Add($"{scheduleCount} schedule(s)");
            }
            if (families.Count > 0)
            {
                changed.Add($"{families.Count} famil{(families.Count == 1 ? "y" : "ies")}");
            }
            var dialog = new TaskDialog(Title)
            {
                MainInstruction = $"Database saved: {string.Join(" and ", changed)} changed",
                MainContent = Describe(check, families),
                // Revit allows four command links, so Later is the dialog's own Close.
                CommonButtons = TaskDialogCommonButtons.Close,
                FooterText = "Close: ask again when a project is next opened or switched to.",
            };
            // Schedules and families are separate choices (user, 2026-12-21): family replacement is still
            // untested in Revit, so applying schedules never touches families.
            if (check.ToApply.Count > 0)
            {
                dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink1, "Apply",
                    check.ChangedInBoth.Count > 0
                        ? "Update the schedules changed only in the Design Data Manager now. Families aren't changed."
                        : "Update these schedules in this project now. Families aren't changed.");
                dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink2, "Review", "Choose which schedules to update.");
            }
            if (check.ChangedInBoth.Count > 0)
            {
                // Changed in Revit too (user, 2026-12-14): the database's version can still win.
                dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink4, "Apply Anyway",
                    "Update every schedule listed, including those changed in Revit: Revit's changes to them are replaced. "
                    + "Families aren't changed.");
            }
            if (families.Count > 0)
            {
                dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink3, "Replace Families...",
                    "Replace the families listed with clean copies from the database. Asks first. Schedules aren't changed.");
            }
            // The app was in front when it saved, and allowed Revit to come forward, so the question isn't hidden
            // behind it.
            Foreground.Bring(application.MainWindowHandle);
            TaskDialogResult result = dialog.Show();
            switch (result)
            {
                case TaskDialogResult.CommandLink1:
                case TaskDialogResult.CommandLink4:
                    // Apply Anyway also takes the schedules changed in Revit too.
                    List<DdmSchedule> schedules = result == TaskDialogResult.CommandLink4
                        ? check.ToApply.Concat(check.ChangedInBoth).ToList() : check.ToApply;
                    TaskDialog.Show(Title, routine.ApplySaved(doc, schedules) + SendBack(doc, routine));
                    break;
                case TaskDialogResult.CommandLink2:
                    routine.CreateSchedules(doc, application.MainWindowHandle, check.ToApply.Select(spec => spec.Name));
                    break;
                case TaskDialogResult.CommandLink3:
                    if (familyData != null && ConfirmReplaceFamilies(families.Count))
                    {
                        TaskDialog.Show(Title, FamilySync.Apply(doc, families, familyData));
                    }
                    if (scheduleCount > 0)
                    {
                        // The schedules are still to decide: ask about them again straight away.
                        _pending = true;
                        _event.Raise();
                    }
                    break;
                default:
                    // Close (or the window's X): later.
                    _pending = true;
                    break;
            }
        }

        /// <summary>
        /// The schedules the app's Sync with Revit window chose to update in this project (user, 2026-12-22): ask
        /// once, then apply the database's version of each as one undo step and remove the request. Returns
        /// whether there was a request for this project (so the usual question isn't asked as well).
        /// </summary>
        private bool AskAboutRequest(UIApplication application, Document doc, DdmScheduleRoutine routine, DdmSavedCheck check)
        {
            string? path = AddinSettings.RevitApplyPath();
            if (path == null || !File.Exists(path))
            {
                return false;
            }
            string project, sentBy;
            var guids = new HashSet<string>();
            // The Families tab's families (user, 2026-12-23): each with the parameters to remove from it.
            var familyRequests = new Dictionary<string, HashSet<string>>();
            try
            {
                using JsonDocument json = JsonDocument.Parse(File.ReadAllText(path));
                JsonElement root = json.RootElement;
                if (!root.TryGetProperty("version", out JsonElement version) || version.GetInt32() != 1)
                {
                    TaskDialog.Show(Title, "Schedules were sent from a different version of the Design Data Manager; "
                        + "update the add-in or the app so they match.");
                    return false;
                }
                project = root.TryGetProperty("project", out JsonElement name) ? name.GetString() ?? "" : "";
                sentBy = root.TryGetProperty("sent_by", out JsonElement by) ? by.GetString() ?? "" : "";
                foreach (JsonElement item in root.GetProperty("schedules").EnumerateArray())
                {
                    guids.Add(item.GetProperty("guid").GetString() ?? "");
                }
                if (root.TryGetProperty("families", out JsonElement families) && families.ValueKind == JsonValueKind.Array)
                {
                    foreach (JsonElement item in families.EnumerateArray())
                    {
                        var remove = new HashSet<string>();
                        if (item.TryGetProperty("remove", out JsonElement names) && names.ValueKind == JsonValueKind.Array)
                        {
                            foreach (JsonElement removed in names.EnumerateArray())
                            {
                                remove.Add(removed.GetString() ?? "");
                            }
                        }
                        familyRequests[item.GetProperty("name").GetString() ?? ""] = remove;
                    }
                }
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is JsonException
                || ex is KeyNotFoundException || ex is InvalidOperationException || ex is FormatException)
            {
                return false;  // mid-write or unreadable: the usual question instead
            }
            if (project.Length > 0 && project != doc.Title)
            {
                return false;  // for another project: asked when that one is active
            }
            List<DdmSchedule> chosen = check.ToApply.Concat(check.ChangedInBoth)
                .Where(spec => guids.Contains(spec.Guid)).ToList();
            if (chosen.Count == 0 && familyRequests.Count == 0)
            {
                // Already as the database has them.
                TryDelete(path);
                return true;
            }
            List<DdmSchedule> alsoInRevit = chosen.Where(check.ChangedInBoth.Contains).ToList();
            var what = new List<string>();
            if (chosen.Count > 0)
            {
                what.Add($"{chosen.Count} schedule(s)");
            }
            if (familyRequests.Count > 0)
            {
                what.Add($"{familyRequests.Count} famil{(familyRequests.Count == 1 ? "y" : "ies")}");
            }
            string familyText = familyRequests.Count == 0 ? "" :
                "\n\nFamilies, updated in place to the database's parameters (placed instances stay):\n"
                + string.Join("\n", familyRequests.Select(pair => "  " + pair.Key
                    + (pair.Value.Count > 0 ? $" (removing {string.Join(", ", pair.Value)})" : "")));
            var dialog = new TaskDialog(Title)
            {
                MainInstruction = $"Update {string.Join(" and ", what)} from the Design Data Manager?",
                MainContent = (sentBy.Length > 0 ? $"Chosen by {sentBy} in Sync with Revit:\n" : "Chosen in Sync with Revit:\n")
                    + (chosen.Count > 0 ? ShortList(chosen) : "")
                    + (alsoInRevit.Count > 0
                        ? "\n\nAlso changed in Revit since the last sync; Revit's changes to them are replaced:\n" + ShortList(alsoInRevit)
                        : "")
                    + familyText,
                CommonButtons = TaskDialogCommonButtons.Close,
                FooterText = "Close: ask again when a project is next opened or switched to.",
            };
            dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink1, "Update",
                familyRequests.Count == 0
                    ? "Update these schedules to the database's version now, as one undo step."
                    : "Update these to the database's version now. Schedules are one undo step; each family is its own.");
            dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink2, "Discard",
                "Leave them as they are and forget this request.");
            Foreground.Bring(application.MainWindowHandle);
            switch (dialog.Show())
            {
                case TaskDialogResult.CommandLink1:
                {
                    string summary = "";
                    if (chosen.Count > 0)
                    {
                        using (var group = new TransactionGroup(doc, "Sync with Revit"))
                        {
                            group.Start();
                            summary = routine.ApplySaved(doc, chosen);
                            group.Assimilate();
                        }
                    }
                    // Families after the schedules, outside any transaction: each is edited and loaded back on its own.
                    if (familyRequests.Count > 0)
                    {
                        summary = (summary.Length > 0 ? summary + "\n\n" : "") + UpdateFamilies(doc, familyRequests);
                    }
                    TryDelete(path);
                    summary = (summary.Length > 0 ? summary : "Nothing needed updating.") + SendBack(doc, routine);
                    TaskDialog.Show(Title, summary);
                    break;
                }
                case TaskDialogResult.CommandLink2:
                    TryDelete(path);
                    break;
                default:
                    _pending = true;
                    break;
            }
            return true;
        }

        /// <summary>
        /// Update the Families tab's families in place (user, 2026-12-23), then read them again so the app shows
        /// the result. Returns the summary.
        /// </summary>
        private static string UpdateFamilies(Document doc, Dictionary<string, HashSet<string>> requests)
        {
            string? dataPath = AddinSettings.ScheduleDataPath();
            DdmFamilyData? data;
            try
            {
                data = dataPath == null ? null : DdmFamilyData.Load(dataPath);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is JsonException
                || ex is KeyNotFoundException || ex is InvalidOperationException)
            {
                return "Families weren't updated: the database's family data couldn't be read (" + ex.Message + ").";
            }
            if (data == null)
            {
                return "Families weren't updated: the database's family data isn't there. Save in the Design Data Manager first.";
            }
            var updated = new List<string>();
            var problems = new List<string>();
            var read = new Dictionary<string, JsonObject>();
            foreach (KeyValuePair<string, HashSet<string>> pair in requests)
            {
                Family? family = FindFamily(doc, pair.Key);
                if (family == null)
                {
                    problems.Add($"{pair.Key}: not in this project.");
                    continue;
                }
                if (!data.Families.TryGetValue(pair.Key, out DdmFamilySpec? spec))
                {
                    problems.Add($"{pair.Key}: not in the database.");
                    continue;
                }
                try
                {
                    updated.Add(FamilySync.UpdateInPlace(doc, family, spec, data, pair.Value, problems));
                    Family? after = FindFamily(doc, pair.Key);
                    if (after != null)
                    {
                        read[pair.Key] = FamilySync.Read(doc, after);
                    }
                }
                catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException || ex is InvalidOperationException)
                {
                    problems.Add($"{pair.Key}: {ex.Message} Left as it is.");
                }
            }
            WriteFamilies(doc, read);
            var message = new List<string>();
            if (updated.Count > 0)
            {
                message.Add("Families updated in place:\n" + string.Join("\n", updated.Select(line => "  " + line)));
            }
            if (problems.Count > 0)
            {
                message.Add("Family problems:\n" + string.Join("\n", problems.Select(line => "  " + line)));
            }
            return string.Join("\n\n", message);
        }

        /// <summary>
        /// The Families tab's read request (user, 2026-12-23): read each family it names in the active project and
        /// write them to the families file, added to those read before for this project. Reading changes nothing.
        /// </summary>
        private void ReadFamilies(UIApplication application)
        {
            string? path = AddinSettings.FamilyReadRequestPath();
            if (path == null || !File.Exists(path))
            {
                _readPending = false;
                return;
            }
            Document? doc = application.ActiveUIDocument?.Document;
            if (doc == null || doc.IsFamilyDocument)
            {
                return;  // stays pending for the next project activated
            }
            string project;
            var names = new List<string>();
            try
            {
                using JsonDocument json = JsonDocument.Parse(File.ReadAllText(path));
                JsonElement root = json.RootElement;
                if (!root.TryGetProperty("version", out JsonElement version) || version.GetInt32() != 1)
                {
                    _readPending = false;
                    TaskDialog.Show(Title, "Families were asked for by a different version of the Design Data Manager; "
                        + "update the add-in or the app so they match.");
                    return;
                }
                project = root.TryGetProperty("project", out JsonElement name) ? name.GetString() ?? "" : "";
                foreach (JsonElement item in root.GetProperty("families").EnumerateArray())
                {
                    names.Add(item.GetString() ?? "");
                }
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is JsonException
                || ex is KeyNotFoundException || ex is InvalidOperationException || ex is FormatException)
            {
                return;  // mid-write: the next change tries again
            }
            if (project.Length > 0 && project != doc.Title)
            {
                return;  // for another project: read when that one is active
            }
            _readPending = false;
            var read = new Dictionary<string, JsonObject>();
            var problems = new List<string>();
            foreach (string name in names.Where(name => name.Length > 0).Distinct())
            {
                Family? family = FindFamily(doc, name);
                if (family == null)
                {
                    read[name] = new JsonObject
                    {
                        ["found"] = false,
                        ["read_at"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm"),
                        ["read_by"] = Environment.UserName,
                    };
                    continue;
                }
                try
                {
                    read[name] = FamilySync.Read(doc, family);
                }
                catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException || ex is InvalidOperationException)
                {
                    problems.Add($"{name}: {ex.Message}");
                }
            }
            WriteFamilies(doc, read);
            TryDelete(path);
            if (problems.Count > 0)
            {
                TaskDialog.Show(Title, "Some families couldn't be read for the Design Data Manager:\n" + string.Join("\n", problems));
            }
        }

        private static Family? FindFamily(Document doc, string name) =>
            new FilteredElementCollector(doc).OfClass(typeof(Family)).Cast<Family>()
                .FirstOrDefault(family => family.Name == name && !family.IsInPlace && family.IsEditable);

        /// <summary>Add ``read`` to the families file, replacing the file when it was for another project.</summary>
        private static void WriteFamilies(Document doc, Dictionary<string, JsonObject> read)
        {
            string? output = AddinSettings.RevitFamiliesPath();
            if (output == null || read.Count == 0)
            {
                return;
            }
            JsonObject? root = null;
            try
            {
                if (File.Exists(output))
                {
                    root = JsonNode.Parse(File.ReadAllText(output)) as JsonObject;
                }
                if (root != null && (root["project"]?.GetValue<string>() != doc.Title || root["families"] is not JsonObject))
                {
                    root = null;  // for another project: start again
                }
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is JsonException
                || ex is InvalidOperationException || ex is FormatException)
            {
                root = null;
            }
            if (root == null)
            {
                root = new JsonObject { ["version"] = 1, ["project"] = doc.Title, ["families"] = new JsonObject() };
            }
            var families = (JsonObject)root["families"]!;
            foreach (KeyValuePair<string, JsonObject> pair in read)
            {
                families[pair.Key] = pair.Value;
            }
            string temporary = output + ".tmp";
            File.WriteAllText(temporary, root.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
            File.Copy(temporary, output, true);
            TryDelete(temporary);
        }

        /// <summary>
        /// After an update, send the database's schedules back to the Design Data Manager quietly (user, 2026-12-28),
        /// so Sync with Revit sees them as they are now and can check the update went through. Returns a line for the
        /// summary (blank when it couldn't send; an update isn't undone for that).
        /// </summary>
        private static string SendBack(Document doc, DdmScheduleRoutine routine)
        {
            string? syncPath = AddinSettings.RevitSyncPath();
            if (syncPath == null)
            {
                return "";
            }
            try
            {
                return routine.SendSchedules(doc, syncPath, quiet: true, review: false, includeOthers: false)
                    ? "\n\nSent the updated schedules back to the Design Data Manager: Sync with Revit checks them."
                    : "";
            }
            catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException || ex is IOException
                || ex is UnauthorizedAccessException || ex is InvalidOperationException)
            {
                return "\n\nCouldn't send the updated schedules back to the Design Data Manager (" + ex.Message
                    + "); click Sync with DDM to check them.";
            }
        }

        private static void TryDelete(string path)
        {
            try
            {
                File.Delete(path);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException)
            {
                // Asked again next time; Discard then removes it.
            }
        }

        /// <summary>The extra question before any family is opened or replaced.</summary>
        private static bool ConfirmReplaceFamilies(int count)
        {
            var confirm = new TaskDialog(Title)
            {
                MainInstruction = $"Replace {count} famil{(count == 1 ? "y" : "ies")}?",
                MainContent = "Each listed family is opened and compared with the database. One that differs is renamed "
                    + "\"Name - OLD date\", keeping its placed instances, and a clean copy with exactly the database's "
                    + "parameters is loaded under its name. Moving instances to the new family is manual.\n\n"
                    + "This hasn't been tried in Revit yet: use a copy of the project first.",
                CommonButtons = TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No,
                DefaultButton = TaskDialogResult.No,
            };
            return confirm.Show() == TaskDialogResult.Yes;
        }

        private static string Describe(DdmSavedCheck check, List<(Family Family, DdmFamilySpec Spec)> families)
        {
            var parts = new List<string>();
            if (families.Count > 0)
            {
                const int shown = 12;
                string list = string.Join("\n", families.Take(shown).Select(pair => "  " + pair.Family.Name));
                parts.Add("Families whose parameters changed in the Design Data Manager. Apply leaves them alone; "
                    + "Replace Families... (it asks first) renames each one that differs to \"Name - OLD date\" and "
                    + "loads a clean copy:\n" + list
                    + (families.Count > shown ? $"\n  ...and {families.Count - shown} more" : ""));
            }
            List<DdmSchedule> synced = check.ToApply.Where(spec => !check.NotYetSynced.Contains(spec)).ToList();
            if (synced.Count > 0)
            {
                parts.Add("Changed in the Design Data Manager:\n" + ShortList(synced));
            }
            if (check.NotYetSynced.Count > 0)
            {
                parts.Add("Not yet synced with the database in this project (built by an older macro, or by hand), and "
                    + "different from it:\n" + ShortList(check.NotYetSynced));
            }
            if (check.ChangedInBoth.Count > 0)
            {
                parts.Add("Also changed in Revit since the last sync. Apply leaves them as they are: review them in the "
                    + "Design Data Manager (Design Data tab), or Apply Anyway to replace Revit's changes.\n"
                    + ShortList(check.ChangedInBoth));
            }
            return string.Join("\n\n", parts);
        }

        private static string ShortList(List<DdmSchedule> specs)
        {
            const int shown = 12;
            string list = string.Join("\n", specs.Take(shown).Select(spec => "  " + spec.Name));
            return specs.Count > shown ? list + $"\n  ...and {specs.Count - shown} more" : list;
        }

        public string GetName() => Title;

        public void Dispose()
        {
            _settle?.Dispose();
            _dataWatcher?.Dispose();
            _readWatcher?.Dispose();
            _settingsWatcher?.Dispose();
        }
    }
}
