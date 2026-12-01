# Developer and Release Guide

Build and release notes for the standalone executable. For user installation and operation, see [INSTALL.md](INSTALL.md) and [USER_GUIDE.md](USER_GUIDE.md).

## Standalone .exe (Beta)

`dist/DesignDataManager.exe` runs without Python or conda. Copy it into its own folder and
run it.

- **Database Location...** (bottom left) points the app at a folder holding the database, such as the
  team's synced OneDrive `ddm-data` folder. It opens the database there, or offers to save the open one
  there if the folder has none. The app remembers the folder (`database_folder` in
  `%APPDATA%\DesignDataManager\settings.json`), so later launches and the Revit add-in use it. The
  bottom bar shows which file Save writes to. For now, one person edits at a time (see
  [INSTALL.md](INSTALL.md)).
- **First launch:** with no `database_folder` configured, it opens the master database built into
  the `.exe`; otherwise it opens the configured database.
- **Saving:** with no `database_folder` configured, Save writes `data/database.ddm.json` and the
  exports into a `data` folder next to the `.exe`. If **Database Location...** is set, Save writes
  to that folder instead.
- **Startup:** the packaged `.exe` takes about 10 seconds to unpack on startup.
- **Unsigned:** the `.exe` isn't signed, so Windows SmartScreen may warn the first time. Choose
  **More info > Run anyway**.
- **Revit macro:** see the [Revit Schedule Macro guide](USER_GUIDE.md#revit-schedule-macro). Each user needs a Revit 2025+
  application macro module and the .NET SDK.

To build it, use a pip environment rather than `.conda`. Conda's numpy brings Intel MKL, which
makes the `.exe` about 230 MB. The master database to bundle defaults to
`data/test_data/demo_data.ddm.csv` and is converted to JSON before packaging. The source GUI is
separate: it continues to use the `database_folder` in your settings, so a developer can work with
the live database without bundling it. For a local executable that intentionally uses another
database, pass that JSON file as the first argument; never do this for a release build.

```powershell
.\.conda\python.exe -m venv $env:LOCALAPPDATA\ddm-build\venv
& $env:LOCALAPPDATA\ddm-build\venv\Scripts\pip install pandas==3.0.6 numpy==2.5.3 openpyxl requests pyinstaller
& $env:LOCALAPPDATA\ddm-build\venv\Scripts\python build_exe.py [master database.json] [--console]
```

`--console` builds a version that shows errors in a console window.

**Updates.** Each time the `.exe` starts, it asks GitHub for the repository's latest release. When that
release is newer than `APP_VERSION` (`config/app_paths.py`), it offers **Update Now**. Then it:
1. downloads the release's `DesignDataManager.exe`,
2. renames the running one to `.exe.old` (deleted on the next start) and puts the new one in its place,
3. restarts.

On its first start, the new version reinstalls the Revit add-in wherever the user already has it. If
Revit has the add-in open, it says so. **Check for Updates...** on the toolbar does the same check on
request. Users' installation and update steps are in [INSTALL.md](INSTALL.md).

**Releasing an update (maintainer):**
1. Merge `dev` into `main`.
2. Raise `APP_VERSION` in `config/app_paths.py`, e.g. `"0.2.0 Beta"`, and commit it on `main`. The
   number must go up, or users won't be offered the update.
3. Build the `.exe` as above. It bundles the add-in.
4. Push `main`.
5. On GitHub, open **Releases > Draft a new release**:
   - **Tag:** `v` plus the version number, e.g. `v0.2.0`, created on `main`.
   - **Title:** for example `Design Data Manager 0.2.0`.
   - **Notes:** what's new, in plain words. Users see the first lines in the update box.
   - **Attachment:** drag in `dist\DesignDataManager.exe`. It must keep exactly that name.
   - Leave **Set as the latest release** ticked, then click **Publish release**.

Users get the update the next time they open the app. The repository is public, so they need no
GitHub account.
