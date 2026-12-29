using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;
using DesignDataManager.Schedules;
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;

namespace DesignDataManager.Revit
{
    /// <summary>Build Schedules: create or update the database's schedules in the open project.</summary>
    [Transaction(TransactionMode.Manual)]
    public sealed class BuildSchedulesCommand : IExternalCommand
    {
        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            UIApplication application = commandData.Application;
            string? path = AddinSettings.FindScheduleData(application.MainWindowHandle);
            if (path == null)
            {
                return Result.Cancelled;
            }
            DdmScheduleData data;
            try
            {
                data = DdmScheduleData.Load(path);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is InvalidDataException)
            {
                TaskDialog.Show("Build Schedules", $"Couldn't read the schedules file:\n{path}\n\n{ex.Message}");
                return Result.Failed;
            }
            var routine = new DdmScheduleRoutine(data.Schedules, data.Notes, data.Linker, data.FamilySchedules)
            {
                DataLabel = $"Built from {path}, saved {data.SavedAt}. Add-in "
                    + $"{typeof(BuildSchedulesCommand).Assembly.GetName().Version}.",
            };
            routine.CreateSchedules(application.ActiveUIDocument?.Document, application.MainWindowHandle);
            return Result.Succeeded;
        }
    }

    /// <summary>
    /// Design Data Manager: open the app, or bring it to the front if it's already open. In a project it first
    /// asks whether to sync (user, 2026-12-22); opening without syncing is the default, since sending every
    /// schedule once kept Revit busy for 26 minutes.
    /// </summary>
    [Transaction(TransactionMode.Manual)]
    public sealed class OpenAppCommand : IExternalCommand
    {
        /// <summary>
        /// Start the app unless it's running. Returns what went wrong, or null; ``failure`` is the
        /// result to return then. A running app notices what Revit sent and opens the right window.
        /// </summary>
        internal static string? StartApp(out Result failure)
        {
            failure = Result.Cancelled;
            if (AddinSettings.AppIsRunning())
            {
                return null;
            }
            string[]? command = AddinSettings.AppCommand();
            if (command == null || command.Length == 0 || !File.Exists(command[0]))
            {
                return "Revit doesn't know where the Design Data Manager is yet. Open it once yourself; after that, this button opens it.";
            }
            var start = new ProcessStartInfo(command[0]) { UseShellExecute = false };
            foreach (string argument in command.Skip(1))
            {
                start.ArgumentList.Add(argument);
            }
            try
            {
                Process.Start(start);
            }
            catch (Win32Exception ex)
            {
                failure = Result.Failed;
                return $"Couldn't start {command[0]}:\n{ex.Message}";
            }
            return null;
        }

        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            UIApplication application = commandData.Application;
            Document? doc = application.ActiveUIDocument?.Document;
            string? syncPath = AddinSettings.RevitSyncPath();
            // Nothing to send outside a project, or before the database has been saved once.
            if (doc != null && !doc.IsFamilyDocument && syncPath != null
                && !AskAndSend(application, doc, syncPath))
            {
                return Result.Cancelled;
            }
            if (AddinSettings.AppIsRunning())
            {
                Foreground.Bring(AddinSettings.AppWindow());
                return Result.Succeeded;
            }
            string? launchError = StartApp(out Result launchFailure);
            if (launchError != null)
            {
                TaskDialog.Show("Design Data Manager", launchError);
                return launchFailure;
            }
            return Result.Succeeded;
        }

        /// <summary>
        /// Ask whether to send first, and send if chosen. Returns false on Cancel; a failed send still opens the
        /// app (the send says what went wrong).
        /// </summary>
        private static bool AskAndSend(UIApplication application, Document doc, string syncPath)
        {
            string? dataPath = AddinSettings.FindScheduleData(application.MainWindowHandle);
            if (dataPath == null)
            {
                return true;
            }
            DdmScheduleData data;
            try
            {
                data = DdmScheduleData.Load(dataPath);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is InvalidDataException)
            {
                TaskDialog.Show("Design Data Manager", $"Couldn't read the schedules file, so nothing was synced:\n{ex.Message}");
                return true;
            }
            var routine = new DdmScheduleRoutine(data.Schedules, data.Notes, data.Linker, data.FamilySchedules);
            DdmScheduleRoutine.DdmSendChoice choice = routine.AskWhatToSend(doc, beforeOpening: true);
            if (choice == DdmScheduleRoutine.DdmSendChoice.Cancel)
            {
                return false;
            }
            if (choice != DdmScheduleRoutine.DdmSendChoice.Nothing)
            {
                // review: the app opens Sync with Revit on it.
                routine.SendSchedules(doc, syncPath, review: true,
                    includeOthers: choice == DdmScheduleRoutine.DdmSendChoice.AllSchedules);
            }
            return true;
        }
    }

    /// <summary>
    /// Sync with DDM: send this project's schedules to the app and open its Sync with Revit window, where each
    /// change in either direction is chosen (user, 2026-12-23: one button and one window for both ways). It asks
    /// first whether to include the project's other schedules, which are slow.
    /// </summary>
    [Transaction(TransactionMode.Manual)]
    public sealed class SyncWithAppCommand : IExternalCommand
    {
        private const string Title = "Sync with DDM";

        /// <summary>
        /// The open project, where to send and the database's schedules; null (after saying why) if one is missing.
        /// </summary>
        internal static (Document Doc, string SyncPath, DdmScheduleRoutine Routine)? Prepare(UIApplication application, string title)
        {
            Document? doc = application.ActiveUIDocument?.Document;
            if (doc == null || doc.IsFamilyDocument)
            {
                TaskDialog.Show(title, "Open a project first.");
                return null;
            }
            string? syncPath = AddinSettings.RevitSyncPath();
            if (syncPath == null)
            {
                TaskDialog.Show(title, "Revit doesn't know where the database is yet. Save it in the Design Data Manager first.");
                return null;
            }
            string? dataPath = AddinSettings.FindScheduleData(application.MainWindowHandle);
            if (dataPath == null)
            {
                return null;
            }
            try
            {
                DdmScheduleData data = DdmScheduleData.Load(dataPath);
                return (doc, syncPath, new DdmScheduleRoutine(data.Schedules, data.Notes, data.Linker, data.FamilySchedules));
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is InvalidDataException)
            {
                TaskDialog.Show(title, $"Couldn't read the schedules file, so nothing was synced:\n{ex.Message}");
                return null;
            }
        }

        /// <summary>Open the app (it notices the send and opens Sync with Revit).</summary>
        internal static Result Open(string title)
        {
            string? launchError = OpenAppCommand.StartApp(out Result launchFailure);
            if (launchError != null)
            {
                TaskDialog.Show(title, launchError);
                return launchFailure;
            }
            return Result.Succeeded;
        }

        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            var prepared = Prepare(commandData.Application, Title);
            if (prepared == null)
            {
                return Result.Cancelled;
            }
            (Document doc, string syncPath, DdmScheduleRoutine routine) = prepared.Value;
            // review: the app opens Sync with Revit on it.
            if (!routine.AskAndSendSchedules(doc, syncPath, review: true))
            {
                return Result.Cancelled;
            }
            return Open(Title);
        }
    }
}
