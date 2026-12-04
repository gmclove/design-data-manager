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

## Install DDM

These steps install the released Windows application. You do **not** need Git, Python, or the
source code.

1. Open the [latest DDM release](https://github.com/gmclove/design-data-manager/releases/latest).
   Under **Assets**, download **DesignDataManager.exe**. You do not need a GitHub account; do not
   download the source-code ZIP.
2. Move the downloaded file from **Downloads** into a permanent folder, such as
   `Documents\Design Data Manager`. Revit uses the program's location to find it later.
3. Double-click **DesignDataManager.exe** to open DDM. If Windows shows **Windows protected your
   PC**, choose **More info > Run anyway**. The first launch may take about 10 seconds.
4. To use the team's catalog, click **Database Location...** in DDM and select the shared
   `ddm-data` folder provided by your BIM lead. Until then, DDM uses its starter catalog.
5. To add the **Design Data** tab to Revit, close Revit, click **Install Revit Add-in...** in DDM,
   then reopen Revit and choose **Always Load** if asked.

The app checks for published updates when it starts and prompts you to install them; GitHub Desktop
is not needed. For the full OneDrive setup, detailed Revit steps, and troubleshooting, see
[INSTALL.md](INSTALL.md).

## Developer setup

To clone the repository and run DDM from source, follow the
[developer setup, build, and release guide](DEVELOPMENT.md).

## Documentation

- [Installation and shared database setup](INSTALL.md)
- [Detailed feature and navigation guide](USER_GUIDE.md)
- [Developer setup, build, and release guide](DEVELOPMENT.md)
- [Model and validation overview](parameter_model_overview.md)
