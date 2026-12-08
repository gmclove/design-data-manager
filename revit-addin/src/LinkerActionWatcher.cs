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
    /// Applies the Linker changes sent from the Design Data Manager's Linker tab (Send to Revit): it
    /// notices the file, and on Revit's own thread (an external event) asks Apply, Later or Discard in
    /// the project they were made for. Apply makes them one undo step, sends the Linker table back and
    /// removes the file. Nothing changes without a click. The file's shape is write_linker_actions in
    /// linker_table.py.
    /// </summary>
    internal sealed class LinkerActionWatcher : IExternalEventHandler, IDisposable
    {
        private const int Version = 1;
        // OneDrive writes a file in bursts; wait for the last write.
        private const int SettleMilliseconds = 1500;

        private readonly ExternalEvent _event;
        private FileSystemWatcher? _watcher;
        private System.Threading.Timer? _settle;
        private string? _watchedPath;

        public LinkerActionWatcher()
        {
            _event = ExternalEvent.Create(this);
        }

        public void Start(UIControlledApplication application)
        {
            Retarget();
            // Changes sent while another project was active, or Later: asked again on the next project.
            application.ControlledApplication.DocumentOpened += (_, _) => RaiseIfWaiting();
            application.ViewActivated += (_, args) =>
            {
                if (args.PreviousActiveView?.Document?.PathName != args.CurrentActiveView?.Document?.PathName)
                {
                    RaiseIfWaiting();
                }
            };
        }

        private void RaiseIfWaiting()
        {
            Retarget();
            if (_watchedPath != null && File.Exists(_watchedPath))
            {
                _event.Raise();
            }
        }

        private void Retarget()
        {
            string? path = AddinSettings.LinkerActionsPath();
            if (path == null || path == _watchedPath)
            {
                return;
            }
            string? folder = Path.GetDirectoryName(path);
            if (folder == null || !Directory.Exists(folder))
            {
                return;
            }
            _watcher?.Dispose();
            _watchedPath = path;
            _watcher = new FileSystemWatcher(folder, Path.GetFileName(path))
            {
                NotifyFilter = NotifyFilters.LastWrite | NotifyFilters.FileName | NotifyFilters.Size,
                EnableRaisingEvents = true,
            };
            _watcher.Changed += (_, _) => Sent();
            _watcher.Created += (_, _) => Sent();
            _watcher.Renamed += (_, _) => Sent();
        }

        private void Sent()
        {
            _settle?.Dispose();
            _settle = new System.Threading.Timer(_ => _event.Raise(), null, SettleMilliseconds, System.Threading.Timeout.Infinite);
        }

        private sealed class LinkerAction
        {
            public string Type = "";
            public string LinkerId = "";
            public List<string> LinkerIds = new List<string>();
            public List<long> Elements = new List<long>();
        }

        private static List<LinkerAction> ReadActions(JsonElement root)
        {
            var actions = new List<LinkerAction>();
            foreach (JsonElement item in root.GetProperty("actions").EnumerateArray())
            {
                var action = new LinkerAction { Type = item.GetProperty("type").GetString() ?? "" };
                if (item.TryGetProperty("linker_id", out JsonElement id))
                {
                    action.LinkerId = (id.GetString() ?? "").Trim();
                }
                if (item.TryGetProperty("linker_ids", out JsonElement ids))
                {
                    action.LinkerIds = ids.EnumerateArray().Select(value => value.GetString() ?? "").ToList();
                }
                if (item.TryGetProperty("elements", out JsonElement elements))
                {
                    action.Elements = elements.EnumerateArray().Select(value => value.GetInt64()).ToList();
                }
                actions.Add(action);
            }
            return actions;
        }

        private static string Describe(LinkerAction action) => action.Type switch
        {
            "assign" => "Assign IDs to primaries without one",
            "renumber" => $"Renumber the newer primaries sharing {action.LinkerId}",
            "sync" => $"Sync tag values for {string.Join(", ", action.LinkerIds)}",
            "set_id" when action.LinkerId.Length == 0 => $"Unlink {action.Elements.Count} element(s)",
            "set_id" => $"Set the Linker ID of {action.Elements.Count} element(s) to {action.LinkerId}",
            "select" => $"Select {action.Elements.Count} element(s)",
            _ => $"Unknown change '{action.Type}' (skipped)",
        };

        public void Execute(UIApplication application)
        {
            UIDocument? uiDoc = application.ActiveUIDocument;
            Document? doc = uiDoc?.Document;
            string? path = _watchedPath;
            string? dataPath = AddinSettings.ScheduleDataPath();
            if (uiDoc == null || doc == null || doc.IsFamilyDocument || doc.IsReadOnly || path == null || dataPath == null
                || !File.Exists(path))
            {
                return;
            }
            string project;
            List<LinkerAction> actions;
            try
            {
                using JsonDocument file = JsonDocument.Parse(File.ReadAllText(path));
                JsonElement root = file.RootElement;
                if (root.GetProperty("version").GetInt32() != Version)
                {
                    TaskDialog.Show(DdmLinker.Title, "The Linker changes were sent by a different version of the Design Data Manager; update the add-in or the app so they match.");
                    return;
                }
                project = root.TryGetProperty("project", out JsonElement name) ? name.GetString() ?? "" : "";
                actions = ReadActions(root);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is JsonException
                                       || ex is KeyNotFoundException || ex is InvalidOperationException || ex is FormatException)
            {
                return;  // mid-write or unreadable; the next write raises again
            }
            if (project.Length > 0 && project != doc.Title)
            {
                return;  // made for another project: asked when that one is active
            }
            DdmLinkerData data;
            try
            {
                data = DdmScheduleData.Load(dataPath).Linker;
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is InvalidDataException)
            {
                return;
            }

            var dialog = new TaskDialog(DdmLinker.Title)
            {
                MainInstruction = $"Apply {actions.Count} Linker change(s) from the Design Data Manager?",
                MainContent = string.Join("\n", actions.Select(Describe)),
            };
            dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink1, "Apply", "Make the changes in this project, as one undo step.");
            dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink2, "Later", "Leave them; asked again when a project is next opened or activated.");
            dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink3, "Discard", "Throw the changes away.");
            TaskDialogResult answer = dialog.Show();
            if (answer == TaskDialogResult.CommandLink3)
            {
                TryDelete(path);
                return;
            }
            if (answer != TaskDialogResult.CommandLink1)
            {
                return;
            }

            var linker = new DdmLinker(doc, data);
            var select = new List<ElementId>();
            int skipped = 0;
            using (var tx = new Transaction(doc, "Design Data Linker Changes"))
            {
                try
                {
                    tx.Start();
                    // Moves first, so renumbering, IDs and tag values see the links as they now are.
                    foreach (LinkerAction action in actions.Where(action => action.Type == "set_id"))
                    {
                        foreach (long id in action.Elements)
                        {
                            Element? element = doc.GetElement(new ElementId(id));
                            if (element == null || !linker.SetLinkerId(element, action.LinkerId))
                            {
                                skipped++;
                            }
                        }
                    }
                    foreach (LinkerAction action in actions.Where(action => action.Type == "renumber"))
                    {
                        List<DdmLinkerElement> read = linker.Read();
                        var sharing = new HashSet<long>(read
                            .Where(element => string.Equals(element.LinkerId, action.LinkerId, StringComparison.OrdinalIgnoreCase))
                            .Select(element => element.Id));
                        DdmLinkerPlan all = DdmLinkerPlan.Make(data, read, renumberDuplicates: true);
                        var plan = new DdmLinkerPlan();
                        foreach (KeyValuePair<long, string> assign in all.Assign.Where(assign => sharing.Contains(assign.Key)))
                        {
                            plan.Assign[assign.Key] = assign.Value;
                        }
                        skipped += linker.Apply(plan);
                    }
                    if (actions.Any(action => action.Type == "assign"))
                    {
                        skipped += linker.Apply(DdmLinkerPlan.Make(data, linker.Read(), renumberDuplicates: false).AssignOnly());
                    }
                    foreach (LinkerAction action in actions.Where(action => action.Type == "sync"))
                    {
                        List<DdmLinkerElement> read = linker.Read();
                        var ids = new HashSet<string>(action.LinkerIds, StringComparer.OrdinalIgnoreCase);
                        var targets = new HashSet<long>(read.Where(element => ids.Contains(element.LinkerId)).Select(element => element.Id));
                        skipped += linker.Apply(DdmLinkerPlan.Make(data, read, renumberDuplicates: false).CopiesOnly(), targets);
                    }
                    tx.Commit();
                }
                catch (Autodesk.Revit.Exceptions.ApplicationException ex)
                {
                    if (tx.GetStatus() == TransactionStatus.Started)
                    {
                        tx.RollBack();
                    }
                    // e.g. a workshared project where someone else has the elements checked out.
                    TaskDialog.Show(DdmLinker.Title, "The Linker changes couldn't be made; nothing changed:\n" + ex.Message);
                    return;
                }
            }
            foreach (LinkerAction action in actions.Where(action => action.Type == "select"))
            {
                select.AddRange(action.Elements.Select(id => new ElementId(id)).Where(id => doc.GetElement(id) != null));
            }
            TryDelete(path);
            string? tablePath = AddinSettings.LinkerTablePath();
            string? error = tablePath == null ? null : DdmLinker.WriteTable(doc, data, tablePath, show: false);
            if (select.Count > 0)
            {
                uiDoc.Selection.SetElementIds(select);
            }
            string summary = $"Made {actions.Count(action => action.Type != "select")} Linker change(s).";
            if (skipped > 0)
            {
                summary += $"\n\n{skipped} value(s) couldn't be set (read-only, or the element no longer exists).";
            }
            if (error != null)
            {
                summary += "\n\nThe Linker table couldn't be sent back: " + error;
            }
            TaskDialog.Show(DdmLinker.Title, summary);
        }

        private static void TryDelete(string path)
        {
            try
            {
                File.Delete(path);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException)
            {
                // Left; Discard or Apply again clears it.
            }
        }

        public string GetName() => DdmLinker.Title + " Changes";

        public void Dispose()
        {
            _watcher?.Dispose();
            _settle?.Dispose();
        }
    }
}
