using Autodesk.Revit.DB;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;
using DesignDataManager.Schedules;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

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
                if (_pending)
                {
                    _event.Raise();
                }
            };
            application.ViewActivated += OnViewActivated;
        }

        private void OnViewActivated(object? sender, ViewActivatedEventArgs e)
        {
            if (_pending && e.PreviousActiveView?.Document?.PathName != e.CurrentActiveView?.Document?.PathName)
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
        }

        private void Saved()
        {
            _pending = true;
            _settle?.Dispose();
            _settle = new System.Threading.Timer(_ => _event.Raise(), null, SettleMilliseconds, System.Threading.Timeout.Infinite);
        }

        public void Execute(UIApplication application)
        {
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

            var routine = new DdmScheduleRoutine(data.Schedules, data.Notes);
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
                    TaskDialog.Show(Title, routine.ApplySaved(doc, schedules));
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
        /// The schedules the app's Sync with Revit table sent to this project (its Send to Revit, user 2026-12-22):
        /// ask once, then apply the database's version of each as one undo step and remove the request. Returns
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
            if (chosen.Count == 0)
            {
                // Already as the database has them.
                TryDelete(path);
                return true;
            }
            List<DdmSchedule> alsoInRevit = chosen.Where(check.ChangedInBoth.Contains).ToList();
            var dialog = new TaskDialog(Title)
            {
                MainInstruction = $"Apply {chosen.Count} schedule(s) sent from the Design Data Manager?",
                MainContent = (sentBy.Length > 0 ? $"Sent by {sentBy} from Sync with Revit:\n" : "Sent from Sync with Revit:\n")
                    + ShortList(chosen)
                    + (alsoInRevit.Count > 0
                        ? "\n\nAlso changed in Revit since the last sync; Revit's changes to them are replaced:\n" + ShortList(alsoInRevit)
                        : ""),
                CommonButtons = TaskDialogCommonButtons.Close,
                FooterText = "Close: ask again when a project is next opened or switched to.",
            };
            dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink1, "Apply",
                "Update these schedules to the database's version now, as one undo step.");
            dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink2, "Discard",
                "Leave them as they are and forget this request.");
            Foreground.Bring(application.MainWindowHandle);
            switch (dialog.Show())
            {
                case TaskDialogResult.CommandLink1:
                    string summary;
                    using (var group = new TransactionGroup(doc, "Sync with Revit"))
                    {
                        group.Start();
                        summary = routine.ApplySaved(doc, chosen);
                        group.Assimilate();
                    }
                    TryDelete(path);
                    TaskDialog.Show(Title, summary);
                    break;
                case TaskDialogResult.CommandLink2:
                    TryDelete(path);
                    break;
                default:
                    _pending = true;
                    break;
            }
            return true;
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
            _settingsWatcher?.Dispose();
        }
    }
}
