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

## Setup

### Install the desktop application

For the standalone application, Revit add-in, and shared database setup, follow
[INSTALL.md](INSTALL.md).

### Run from source

The project environment is stored in `.conda` in the repository. Create it with:

```powershell
conda env create -f environment.yml -p ./.conda
```

Run the GUI or tests with the project interpreter:

```powershell
.\.conda\python.exe ddm_gui.py
.\.conda\python.exe -m pytest
```

Alternatively, install the project with `pip install -e ".[dev]"` using Python 3.12+ with Tk
available. Keep the repository outside OneDrive or other synchronized folders; syncing the large
environment can disrupt Tkinter.

The working database is not stored in this public repository. On first run, the source GUI opens its
demo catalog; local saves go to `data/database.ddm.json`. To use the team's database, choose
**Database Location...** in DDM or set `database_folder` in
`%APPDATA%\DesignDataManager\settings.json`; see [INSTALL.md](INSTALL.md).

## Documentation

- [Installation and shared database setup](INSTALL.md)
- [Detailed feature and navigation guide](USER_GUIDE.md)
- [Standalone build and release instructions](DEVELOPMENT.md)
- [Model and validation overview](parameter_model_overview.md)
