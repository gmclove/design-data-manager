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
            DdmScheduleData? data = LoadScheduleData(application, "Build Schedules", out Result failure);
            if (data == null)
            {
                return failure;
            }
            new DdmScheduleRoutine(data.Schedules, data.Notes)
                .CreateSchedules(application.ActiveUIDocument?.Document, application.MainWindowHandle);
            return Result.Succeeded;
        }

        /// <summary>
        /// The schedules file the Design Data Manager writes on Save, or null (``failure`` says why:
        /// cancelled when it was never found, failed when it couldn't be read).
        /// </summary>
        internal static DdmScheduleData? LoadScheduleData(UIApplication application, string title, out Result failure)
        {
            failure = Result.Cancelled;
            string? path = AddinSettings.FindScheduleData(application.MainWindowHandle);
            if (path == null)
            {
                return null;
            }
            try
            {
                return DdmScheduleData.Load(path);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is InvalidDataException)
            {
                TaskDialog.Show(title, $"Couldn't read the schedules file:\n{path}\n\n{ex.Message}");
                failure = Result.Failed;
                return null;
            }
        }
    }

    /// <summary>
    /// Working Sheets: one sheet per database schedule with its 3D, Working and finished schedules
    /// side by side, numbered by category (W-AC-001) and grouped in Sheet Collections.
    /// </summary>
    [Transaction(TransactionMode.Manual)]
    public sealed class BuildWorkingSheetsCommand : IExternalCommand
    {
        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            UIApplication application = commandData.Application;
            DdmScheduleData? data = BuildSchedulesCommand.LoadScheduleData(application, "Working Sheets", out Result failure);
            if (data == null)
            {
                return failure;
            }
            new DdmScheduleRoutine(data.Schedules, data.Notes)
                .CreateWorkingSheets(application.ActiveUIDocument?.Document, application.MainWindowHandle);
            return Result.Succeeded;
        }
    }

    /// <summary>
    /// Design Data Manager: send this project's schedules to the app and open it on Review Revit
    /// Changes. If the app is already open, it notices the snapshot and opens the review itself.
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
            string? launchError = StartApp(out Result launchFailure);

            Document? doc = application.ActiveUIDocument?.Document;
            string? syncPath = AddinSettings.RevitSyncPath();
            if (doc != null && !doc.IsFamilyDocument && syncPath != null)
            {
                string? dataPath = AddinSettings.FindScheduleData(application.MainWindowHandle);
                if (dataPath != null)
                {
                    try
                    {
                        DdmScheduleData data = DdmScheduleData.Load(dataPath);
                        // Revit requires a modifiable transaction to read schedule table cells.
                        using var tx = new Transaction(doc, "Read Design Data schedules");
                        tx.Start();
                        try
                        {
                            new DdmScheduleRoutine(data.Schedules, data.Notes).SendSchedules(
                                doc, syncPath, quiet: true, review: true);
                        }
                        finally
                        {
                            if (tx.GetStatus() == TransactionStatus.Started)
                            {
                                tx.RollBack();
                            }
                        }
                    }
                    catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is InvalidDataException)
                    {
                        TaskDialog.Show("Design Data Manager", $"Couldn't read the schedules file, so nothing was sent for review:\n{ex.Message}");
                    }
                }
            }
            if (launchError != null)
            {
                TaskDialog.Show("Design Data Manager", launchError);
                return launchFailure;
            }
            return Result.Succeeded;
        }
    }
}
