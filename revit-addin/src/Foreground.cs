using System;
using System.Runtime.InteropServices;

namespace DesignDataManager.Revit
{
    /// <summary>
    /// Bringing a window to the front. Windows lets a program do that only when it's the one in front, or the one
    /// in front allowed it: the Design Data Manager allows it when it saves (user, 2026-12-22: the after-save
    /// prompt opened behind it, unseen, and Revit seemed frozen).
    /// </summary>
    internal static class Foreground
    {
        private const int SwRestore = 9;

        [DllImport("user32.dll")]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool SetForegroundWindow(IntPtr window);

        [DllImport("user32.dll")]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool IsIconic(IntPtr window);

        [DllImport("user32.dll")]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool ShowWindow(IntPtr window, int command);

        /// <summary>Restore <paramref name="window"/> if minimized and bring it to the front; quietly does nothing if
        /// Windows won't.</summary>
        public static void Bring(IntPtr window)
        {
            if (window == IntPtr.Zero)
            {
                return;
            }
            if (IsIconic(window))
            {
                ShowWindow(window, SwRestore);
            }
            SetForegroundWindow(window);
        }
    }
}
