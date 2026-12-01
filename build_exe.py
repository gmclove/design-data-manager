"""Build the standalone DesignDataManager.exe with PyInstaller.

    <build python> build_exe.py [master database] [--console]

The demo catalog (``data/test_data/demo_data.ddm.csv``) is the default master database and is
converted to JSON before being bundled. Pass a JSON database explicitly for a local development
build. The .exe is written to ``dist/``; ``--console`` builds one that shows errors in a console
window.

Build with a pip environment, not the project's ``.conda`` one: conda's numpy uses Intel
MKL, which makes a 230 MB .exe that takes ~25 s to start. A venv made from the conda
Python with pip's numpy/pandas gives ~35 MB:

    .\\.conda\\python.exe -m venv %LOCALAPPDATA%\\ddm-build\\venv
    %LOCALAPPDATA%\\ddm-build\\venv\\Scripts\\pip install pandas numpy openpyxl requests pyinstaller

PyInstaller works in a temporary folder outside OneDrive, whose syncing otherwise
interferes with the build.
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
APP_NAME = "DesignDataManager"
DEFAULT_MASTER_DATABASE = PROJECT_ROOT / "data" / "test_data" / "demo_data.ddm.csv"


def stage_master_database(master_database, destination):
    """Validate and stage a JSON database or convert a readable database CSV to JSON."""
    master_database = Path(master_database).resolve()
    destination = Path(destination)
    if not master_database.exists():
        raise SystemExit(f"No master database at {master_database}.")

    if master_database.suffix.lower() == ".csv":
        from ddm_tables import catalog_from_tables, read_database_csv

        tables, header_groups = read_database_csv(master_database)
        catalog, issues = catalog_from_tables(header_groups=header_groups, **tables)
        if issues:
            raise SystemExit(
                f"Cannot bundle {master_database}: the catalog has import issues:\n"
                + "\n".join(issues)
            )
        catalog.save(destination)
        return

    if master_database.suffix.lower() != ".json":
        raise SystemExit(f"Master database must be a .csv or .json file: {master_database}")

    from revit_parameter_manager import Catalog

    Catalog.load(master_database)
    shutil.copy2(master_database, destination)


def build(master_database=None, console=False):
    import PyInstaller.__main__

    master_database = Path(master_database or DEFAULT_MASTER_DATABASE).resolve()
    # A venv made from a conda Python still loads Tcl/Tk, libffi and friends from the conda
    # environment's Library\bin; put it on PATH so PyInstaller finds and bundles them.
    conda_bin = Path(sys.base_prefix) / "Library" / "bin"
    if conda_bin.is_dir():
        os.environ["PATH"] = f"{conda_bin}{os.pathsep}{os.environ.get('PATH', '')}"
    # The Revit add-in, built for each Revit here, goes in too, so users can install it without the
    # .NET SDK; and the C# the schedule macro is made from.
    from revit_addin import AddinError, build_addin, buildable_years, built_years

    addin_builds = PROJECT_ROOT / "dist" / "revit-addin"
    for year in buildable_years():
        try:
            build_addin(year, addin_builds)
        except AddinError as exc:
            raise SystemExit(str(exc)) from exc
    if not built_years(addin_builds):
        print("No Revit 2025 or later here: the .exe won't be able to install the Revit add-in.")
    with tempfile.TemporaryDirectory(prefix="ddm-build-") as work:
        work = Path(work)
        staged = work / "master.ddm.json"
        stage_master_database(master_database, staged)
        PyInstaller.__main__.run([
            str(PROJECT_ROOT / "ddm_gui.py"),
            "--name", APP_NAME,
            "--onefile",
            "--console" if console else "--windowed",
            "--noconfirm",
            "--clean",
            "--add-data", f"{staged};.",
            "--add-data", f"{PROJECT_ROOT / 'revit-addin' / 'Shared'};revit-addin/Shared",
            *(["--add-data", f"{addin_builds};revit-addin-build"] if built_years(addin_builds) else []),
            "--hidden-import", "openpyxl",
            "--exclude-module", "pytest",
            "--workpath", str(work / "build"),
            "--specpath", str(work),
            "--distpath", str(PROJECT_ROOT / "dist"),
        ])
    exe = PROJECT_ROOT / "dist" / f"{APP_NAME}.exe"
    print(f"\nBuilt {exe} ({exe.stat().st_size / 1e6:.0f} MB) with {master_database.name} as its master database.")
    return exe


if __name__ == "__main__":
    args = [arg for arg in sys.argv[1:] if arg != "--console"]
    build(args[0] if args else DEFAULT_MASTER_DATABASE, console="--console" in sys.argv)
