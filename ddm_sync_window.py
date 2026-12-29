"""Sync with Revit (user, 2026-12-21; named 2026-12-23): one window for syncing with Revit, both ways.

The add-in's Sync with DDM button (or the ``SendSchedulesToDatabase`` macro) sends one snapshot of a Revit
project: the database's schedules as they are there, and, when chosen (slow), the project's other schedules. The latest
send is ``<database>.revit-sync.json``, and each project keeps its own copy in the ``revit-sync`` folder. This
window has two tabs (user, 2026-12-23), **Schedules** and **Families**; Schedules sorts the send into three:

- **Changes:** Sync with Revit, every difference in the database's schedules in both directions, with which side
  to keep (the latest send; ``ddm_revit_sync``).
- **New Schedules:** the project's own schedules, to import as database schedules (every project's copy).
- **Column Widths:** each parameter's typical width across those schedules (every project's copy).

**Families** syncs one family at a time (``ddm_family_sync``).
"""

import json
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from config.app_paths import get_revit_apply_path, get_revit_snapshots_folder, get_revit_sync_path
from ddm_windows import owned
from ddm_revit_sync import sync_status_text
from revit_sync import SyncFileError, read_sync_file, schedule_differences
from revit_widths import load_project_snapshots

SYNC_TITLE = "Sync with Revit"
SYNC_TABS = ("changes", "new", "widths", "families")
WATCH_MS = 2000


def _waiting_request(path, latest):
    """The schedules a request still waiting in ``path`` asks the latest send's project to update, as
    ``{"sent_at", "schedules": {guid: name}}``, or ``None``."""
    try:
        with open(path, encoding="utf-8") as handle:
            request = json.load(handle)
    except (OSError, ValueError):
        return None
    if request.get("project") and request.get("project") != latest.get("project"):
        return None
    schedules = {item.get("guid", ""): item.get("name", "") for item in request.get("schedules") or ()}
    if not schedules:
        return None
    return {"sent_at": request.get("sent_at", ""), "schedules": schedules}


SYNC_BUTTON_TEXT = "Sync with Revit..."
SYNC_POLL_MS = 5000


def schedules_to_sync(catalog, database_path):
    """How many database schedules differ from Revit's latest send (either way), or ``None`` without one."""
    path = Path(get_revit_sync_path(database_path))
    if not path.exists():
        return None
    try:
        data = read_sync_file(path)
        differences = schedule_differences(catalog, data)
    except (SyncFileError, KeyError, TypeError, ValueError):
        return None
    return len({difference.schedule_guid for difference in differences if difference.can_apply})


class SyncFromRevitWindows:
    """Mixin for ``DDMGUI``: the Sync with Revit window."""

    def _update_sync_button(self):
        """The toolbar's Sync with Revit... button shows how many schedules differ from Revit's latest send
        (user, 2026-12-28: instead of Revit asking after every save)."""
        button = getattr(self, "sync_button", None)
        if button is None or not button.winfo_exists():
            return None
        count = schedules_to_sync(self.catalog, self.checkpoint_path)
        button.configure(text=f"Sync with Revit ({count} to Sync)..." if count else SYNC_BUTTON_TEXT)
        return count

    def _watch_sync_file(self):
        """Every few seconds: when Revit sends a new snapshot, update the button's count."""
        root = getattr(self, "root", None)
        if root is None or not root.winfo_exists():
            return
        path = Path(get_revit_sync_path(self.checkpoint_path))
        try:
            stamp = path.stat().st_mtime if path.exists() else None
        except OSError:
            stamp = None
        if stamp != getattr(self, "_sync_file_stamp", "unset"):
            self._sync_file_stamp = stamp
            self._update_sync_button()
        root.after(SYNC_POLL_MS, self._watch_sync_file)

    def _ask_after_save_var(self, parent):
        """The "Ask in Revit After Each Save" switch, shared with the add-in in settings.json."""
        var = tk.BooleanVar(parent, value=bool(self._addin_setting("revit_ask_after_save")))
        var.trace_add("write", lambda *_args: self._record_for_revit_addin(revit_ask_after_save=bool(var.get())))
        return var

    def _revit_window(self, title, container=None):
        """Where a Revit window builds: ``(window, close, in_tab)``. Without ``container``, a window of its own;
        with one, that frame (a Sync with Revit tab), and closing closes Sync with Revit."""
        if container is not None:
            return container, container.winfo_toplevel().destroy, True
        parent = getattr(self, "root", None)
        window = tk.Toplevel(parent)
        window.title(title)
        if parent is not None:
            owned(window, parent)
        return window, window.destroy, False

    def open_sync_from_revit(self, tab="changes", show="All", awaiting=None, checked=None, replacing=None):
        """The Sync with Revit window, on ``tab`` ("changes", "new" or "widths" under Schedules, or
        "families"). ``show`` is what the Changes table shows first (``ddm_revit_sync.SHOW_OPTIONS``).

        ``awaiting``: schedules just sent to Revit (``{"sent_at", "schedules": {guid: name}}``); without it, a
        request still waiting for this project is read from its file. While something waits, the window checks
        every two seconds for Revit's new send and then reopens with ``checked`` (user, 2026-12-28).
        ``replacing``: the Sync with Revit window this reopens; built hidden and swapped in for it (no flash)."""
        parent = getattr(self, "root", None)
        window = tk.Toplevel(parent)
        if replacing is not None:
            window.withdraw()  # shown when it's whole, in place of the old one
        window.title(SYNC_TITLE)
        if parent is not None:
            owned(window, parent)
        window.geometry("1250x740")

        latest_path = Path(get_revit_sync_path(self.checkpoint_path))
        folder = Path(get_revit_snapshots_folder(Path(self.checkpoint_path).resolve()))
        exports, problems = load_project_snapshots(folder) if folder.is_dir() else ([], [])
        latest = None
        latest_error = None
        if latest_path.exists():
            try:
                latest = read_sync_file(latest_path)
            except SyncFileError as exc:
                latest_error = str(exc)
        if awaiting is None and latest is not None:
            awaiting = _waiting_request(get_revit_apply_path(self.checkpoint_path), latest)
        if awaiting is not None and latest is not None and (latest.get("sent_at") or "") > (awaiting.get("sent_at") or ""):
            # Revit has already sent its schedules back since the request: check them now.
            checked, awaiting = awaiting, None

        heading = ttk.Frame(window)
        heading.pack(fill="x", padx=12, pady=(10, 4))
        ttk.Label(heading, text=SYNC_TITLE, style="Title.TLabel").pack(anchor="w")
        projects = sorted({data.get("project") or path.stem for path, data in exports})
        if latest is not None:
            summary = f"Latest from Revit: {latest.get('project', 'a project')}, sent {latest.get('sent_at', '')}"
        else:
            summary = "Nothing sent from Revit yet"
        summary += f". Projects sent: {len(projects)}" + (f" ({', '.join(projects)})" if projects else "") + "."
        ttk.Label(heading, text=summary, wraplength=1200, justify="left").pack(anchor="w", pady=(2, 0))
        if problems:
            ttk.Label(heading, foreground="#b45309", wraplength=1200, justify="left",
                      text="Couldn't read: " + "; ".join(f"{path.name} ({error})" for path, error in problems)).pack(
                anchor="w", pady=(2, 0))
        # Revit no longer asks after every save (user, 2026-12-28): updates go from here. The old question can come
        # back while the new way is being tried.
        ask_var = self._ask_after_save_var(window)
        ttk.Checkbutton(heading, variable=ask_var,
                        text="Ask in Revit After Each Save (the older question; Apply and Update Revit here does the "
                             "same)").pack(anchor="w", pady=(4, 0))

        bottom = ttk.Frame(window)
        bottom.pack(side="bottom", fill="x", padx=12, pady=(6, 10))
        if hasattr(self, "add_undo_controls"):
            self.add_undo_controls(window, bottom, refresh=self._close_on_undo(window, SYNC_TITLE)).pack(side="left")
        ttk.Button(bottom, text="Close", command=window.destroy).pack(side="right")
        window.bind("<Escape>", lambda _event: window.destroy())

        # Two tabs: Schedules (its own three) and Families (user, 2026-12-23).
        top_notebook = ttk.Notebook(window)
        top_notebook.pack(fill="both", expand=True, padx=12, pady=(4, 0))
        schedules_tab = ttk.Frame(top_notebook)
        top_notebook.add(schedules_tab, text="Schedules")
        families_tab = ttk.Frame(top_notebook)
        top_notebook.add(families_tab, text="Families")
        notebook = ttk.Notebook(schedules_tab)
        notebook.pack(fill="both", expand=True, pady=(6, 0))
        tabs = {}
        how_to_send = ("In Revit, click Sync with DDM on the Design Data tab (or run the SendSchedulesToDatabase macro). "
                       "New Schedules and Column Widths need its second choice, which also sends the project's other "
                       "schedules (slow).")

        def message(frame, text):
            ttk.Label(frame, text=text, wraplength=1100, justify="left").pack(anchor="w", padx=12, pady=12)

        # Changes: the latest send.
        frame = ttk.Frame(notebook)
        notebook.add(frame, text="Changes")
        tabs["changes"] = frame
        if latest is None:
            message(frame, (f"Couldn't read {latest_path}:\n{latest_error}" if latest_error
                            else f"Nothing has been sent from Revit yet. {how_to_send}"))
        else:
            try:
                differences = schedule_differences(self.catalog, latest)
            except (KeyError, TypeError) as exc:
                differences = None
                message(frame, f"Couldn't read {latest_path}:\n{exc}")
            if differences is not None and not differences:
                status = sync_status_text([], awaiting, checked)
                message(frame, (status + "\n\n" if status else "")
                        + f"The database's schedules in {latest.get('project', 'the project')} match the database.")
            elif differences:
                self._build_revit_changes_window(latest, differences, container=frame, show=show,
                                                 awaiting=awaiting, checked=checked)

        # New Schedules and Column Widths: every project's copy.
        for key, text, build in (
            ("new", "New Schedules", self._schedule_import_window),
            ("widths", "Column Widths", self._width_review_window),
        ):
            frame = ttk.Frame(notebook)
            notebook.add(frame, text=text)
            tabs[key] = frame
            if exports:
                build(exports, folder, container=frame)
            else:
                message(frame, f"No project has been sent from Revit yet (looked in {folder}). {how_to_send}")

        self._build_family_sync_tab(families_tab)
        tabs["families"] = families_tab

        if tab == "families":
            top_notebook.select(families_tab)
        else:
            notebook.select(tabs.get(tab, tabs["changes"]))
        window.lift()

        def watch():
            # Waiting for Revit: when its new send arrives (newer than the request), reopen and check.
            if not window.winfo_exists():
                return
            try:
                newest = read_sync_file(latest_path) if latest_path.exists() else None
            except SyncFileError:
                newest = None
            if newest is not None and (newest.get("sent_at") or "") > (awaiting.get("sent_at") or ""):
                self.open_sync_from_revit("changes", show=show, checked=awaiting, replacing=window)
                return
            window.after(WATCH_MS, watch)

        if awaiting is not None:
            window.after(WATCH_MS, watch)
        # For tests.
        window.notebook, window.tabs, window.top_notebook = notebook, tabs, top_notebook
        window.awaiting, window.checked, window.watch = awaiting, checked, watch
        window.ask_after_save = ask_var
        window.bind("<Destroy>", lambda event: event.widget is window and self._update_sync_button(), add="+")
        if replacing is not None:
            self._swap_in(window, replacing, take_grab=False)
        return window
