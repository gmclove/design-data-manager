# Design Data Manager

Design Data Manager (DDM) is a desktop application for cataloging, validating, and synchronizing
Revit parameters, families, and schedules.

## What it does

- Maintains a catalog of parameters, families, schedules, formulas, and default values.
- Builds and updates Revit schedules through a Revit add-in or application macro, then reviews
  changes made on either side.
- Stores ordered, history-backed notes with each schedule and mirrors them in Revit schedule headers.
- Organizes schedules with reusable sections and combined-parameter columns.
- Imports the legacy Excel master workbook and exports Revit shared parameters and RF Tools files.
- Includes a Linker ID feature for connecting Revit elements that represent the same item. It is
  enabled in development and disabled in the public release until validated in Revit.

## Setup: Choose One Path

### Path 1: Install the desktop app (recommended for most users)

If you only want to use DDM, you do **not** need Git, Python, or the source code. Follow
[INSTALL.md](INSTALL.md) to download the app and connect it to the shared database. The installed
app checks for published updates when it starts and prompts you to install one; you do not need
GitHub Desktop to update it.

### Path 2: Download the source and run it (for developers)

Follow these steps if you want to explore or change the code. This example is for Windows.

#### 1. Install GitHub Desktop

GitHub Desktop downloads the repository and keeps it connected to GitHub, so you can get later
updates without downloading the files again.

1. In your web browser, go to **https://desktop.github.com/** and download GitHub Desktop for
   Windows.
2. Open the downloaded installer and follow its instructions.
3. Start GitHub Desktop. Sign in if prompted; the DDM repository is public.

#### 2. Download (clone) this repository

1. In GitHub Desktop, choose **File > Clone repository...**.
2. Select the **URL** tab.
3. Paste this address:

   `https://github.com/gmclove/design-data-manager.git`

4. Choose a folder on your computer that is not synchronized to the cloud. For example:
   `C:\Projects`. GitHub Desktop will create a `design-data-manager` folder inside it.
   - Do **not** put it in OneDrive, Dropbox, or another synchronized folder. Syncing the large
     Python environment can break Tkinter.
5. Click **Clone** and wait for the download to finish.
6. In GitHub Desktop, click **Open in Visual Studio Code**. If you do not have Visual Studio Code,
   install it from **https://code.visualstudio.com/** first, then reopen the repository.

#### 3. Install Conda

The project uses Conda to install Python and the packages it needs.

1. In your browser, go to **https://github.com/conda-forge/miniforge**.
2. Download and run the latest **Windows x86_64** Miniforge installer. Accept the default options.
3. When installation finishes, close and reopen Visual Studio Code so it can find Conda.

#### 4. Create the project environment

1. In Visual Studio Code, choose **Terminal > New Terminal**. The terminal should open in the
   `design-data-manager` folder.
2. Copy and run this command:

   ```powershell
   conda env create -f environment.yml -p .conda
   ```

   Wait for Conda to finish; this can take several minutes. You only need to do this once.

#### 5. Start DDM or run its tests

In the same terminal, run either command:

```powershell
.\.conda\python.exe ddm_gui.py
```

To run the automated tests instead:

```powershell
.\.conda\python.exe -m pytest
```

If PowerShell says `conda` is not recognized, open **Miniforge Prompt** from the Windows Start
menu. In that window, go to the repository folder (replace the example path if you chose a
different location):

```text
cd /d "C:\Projects\design-data-manager"
```

Then run the environment-creation command there. You can also use this prompt to start DDM or run
the tests with the commands above.

#### 6. Get source-code updates

This step is only for people running DDM from the source code. It does not update the installed
desktop application; that app checks for published releases automatically when it starts.

1. Open GitHub Desktop and select **design-data-manager**.
2. Make sure the branch shown at the top is the one you want.
   - **main** is the public-release version.
   - **dev** has work-in-progress features and may be less stable.
3. Click **Fetch origin**, then click **Pull origin** if GitHub Desktop offers it.

The working database is not stored in this public repository. On first run, the source GUI opens
its demo catalog; local saves go to `data\database.ddm.json`. To use the team's database, choose
**Database Location...** in DDM or set `database_folder` in
`%APPDATA%\DesignDataManager\settings.json`; see [INSTALL.md](INSTALL.md). Coordinate with your
team before making changes to a shared live database.

## Documentation

- [Installation and shared database setup](INSTALL.md)
- [Detailed feature and navigation guide](USER_GUIDE.md)
- [Standalone build and release instructions](DEVELOPMENT.md)
- [Model and validation overview](parameter_model_overview.md)
