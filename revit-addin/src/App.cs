using Autodesk.Revit.UI;
using System.Reflection;

namespace DesignDataManager.Revit
{
    /// <summary>
    /// The add-in: a Design Data tab on Revit's ribbon. Build Schedules builds the database's
    /// schedules in the open project; Design Data Manager opens the desktop app.
    /// </summary>
    public sealed class App : IExternalApplication
    {
        public const string TabName = "Design Data";

        // The Linker panel and its check on open: on for dev, off for releases (main) until it's tried
        // in Revit. The app's switch is FEATURES["linker"] in config/app_paths.py. (Not const: the
        // build treats the unreachable code a const would make as an error.)
        private static readonly bool LinkerEnabled = true;

        // Notices saves in the app and offers them to the open project.
        private SyncWatcher? _sync;
        // Offers to sync linked elements when a project opens.
        private LinkerWatcher? _linker;
        private LinkerActionWatcher? _linkerActions;

        public Result OnStartup(UIControlledApplication application)
        {
            try
            {
                application.CreateRibbonTab(TabName);
            }
            catch (Autodesk.Revit.Exceptions.ArgumentException)
            {
                // The tab is already there.
            }
            RibbonPanel panel = application.CreateRibbonPanel(TabName, "Schedules");
            string assembly = Assembly.GetExecutingAssembly().Location;
            panel.AddItem(new PushButtonData(
                "DdmBuildSchedules", "Build\nSchedules", assembly, typeof(BuildSchedulesCommand).FullName)
            {
                Image = RibbonIcons.Schedule(16),
                LargeImage = RibbonIcons.Schedule(32),
                ToolTip = "Create or update this project's schedules from the Design Data Manager database.",
                LongDescription = "Each database schedule makes three Revit schedules: \"3D - name\" (all model "
                    + "categories), \"name - Working\" (every column) and \"name\" (hidden columns hidden). "
                    + "It reads the schedules file the Design Data Manager writes when you Save.",
            });
            panel.AddItem(new PushButtonData(
                "DdmOpenApp", "Design Data\nManager", assembly, typeof(OpenAppCommand).FullName)
            {
                Image = RibbonIcons.Database(16),
                LargeImage = RibbonIcons.Database(32),
                ToolTip = "Open the Design Data Manager, or bring it to the front. In a project it first asks whether to send its schedules.",
            });
            panel.AddItem(new PushButtonData(
                "DdmSendToApp", "Send to\nDDM", assembly, typeof(SendToAppCommand).FullName)
            {
                Image = RibbonIcons.SyncLinked(16),
                LargeImage = RibbonIcons.SyncLinked(32),
                ToolTip = "Send this project's schedules to the Design Data Manager and open Sync From Revit.",
                LongDescription = "Asks first: the database's schedules (for Changes, usually a minute or two), or those "
                    + "and the project's other schedules too (for New Schedules and Column Widths; slow, about 10 seconds "
                    + "a schedule in a big model). Revit can't be used while it sends. Changes nothing in Revit.",
            });
            panel.AddItem(new PushButtonData(
                "DdmImportFromApp", "Import\nfrom DDM", assembly, typeof(ImportFromAppCommand).FullName)
            {
                Image = RibbonIcons.SyncLinked(16),
                LargeImage = RibbonIcons.SyncLinked(32),
                ToolTip = "See what the Design Data Manager would change in this project's schedules, and choose what to apply.",
                LongDescription = "Sends the database's schedules as they are here (usually a minute or two), then opens "
                    + "Sync with Revit in the Design Data Manager on the changes going to Revit. Its Send to Revit saves, and "
                    + "Revit asks before applying the schedules chosen, as one undo step.",
            });
            _sync = new SyncWatcher();
            _sync.Start(application);
            if (LinkerEnabled)
            {
                AddLinker(application, assembly);
            }
            return Result.Succeeded;
        }

        private void AddLinker(UIControlledApplication application, string assembly)
        {
            // Linker ID: link each item's primary (the 2D detail item with the design data) to the
            // elements showing it elsewhere, which share its tag values.
            RibbonPanel linker = application.CreateRibbonPanel(TabName, "Linker");
            linker.AddItem(new PushButtonData(
                "DdmAssignLinkerIds", "Assign\nIDs", assembly, typeof(AssignLinkerIdsCommand).FullName)
            {
                Image = RibbonIcons.LinkerId(16),
                LargeImage = RibbonIcons.LinkerId(32),
                ToolTip = "Give each primary element without a Linker ID the next one for its type, e.g. AHU-0001.",
                LongDescription = "A primary is the 2D detail item that holds an item's design data. Its Linker ID "
                    + "never changes, so elements showing the same item elsewhere stay linked to it. Also finds "
                    + "primaries sharing an ID (usually a copy-paste) and offers to renumber the newer ones.",
            });
            linker.AddItem(new PushButtonData(
                "DdmLinkElements", "Link\nElements", assembly, typeof(LinkElementsCommand).FullName)
            {
                Image = RibbonIcons.Link(16),
                LargeImage = RibbonIcons.Link(32),
                ToolTip = "Pick a primary, then the elements showing the same item elsewhere; they get its Linker ID and tag values.",
                LongDescription = "Use it for a new or recreated element: a 3D model element or a tag-only copy on "
                    + "another diagram. You can also select the primary and the elements first.",
            });
            linker.AddItem(new PushButtonData(
                "DdmSyncLinked", "Sync Linked\nElements", assembly, typeof(SyncLinkedElementsCommand).FullName)
            {
                Image = RibbonIcons.SyncLinked(16),
                LargeImage = RibbonIcons.SyncLinked(32),
                ToolTip = "Copy each primary's tag values to the elements linked to it.",
                LongDescription = "The tag values are the parameters in sections marked Linker Tag Set in the "
                    + "Design Data Manager. Also lists linked elements whose primary can't be found.",
            });
            linker.AddItem(new PushButtonData(
                "DdmLinkerTable", "Linker\nTable", assembly, typeof(LinkerTableCommand).FullName)
            {
                Image = RibbonIcons.LinkerId(16),
                LargeImage = RibbonIcons.LinkerId(32),
                ToolTip = "Show every Linker ID in the Design Data Manager: its primary, its linked families and any problems.",
                LongDescription = "Sends this project's Linker elements to the Design Data Manager and opens its Linker "
                    + "Table. Changes nothing in Revit.",
            });
            _linker = new LinkerWatcher();
            _linker.Start(application);
            _linkerActions = new LinkerActionWatcher();
            _linkerActions.Start(application);
        }

        public Result OnShutdown(UIControlledApplication application)
        {
            _sync?.Dispose();
            _linkerActions?.Dispose();
            System.GC.KeepAlive(_linker);  // its external event lives as long as the add-in
            return Result.Succeeded;
        }
    }
}
