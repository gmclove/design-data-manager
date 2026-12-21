"""Build the Revit add-in for Revit 2025 and each later Revit installed on this machine, and install it.

    .conda\\python.exe build_addin.py [--no-install] [year ...]

Each build goes to dist/revit-addin/<year>, which build_exe.py bundles into the .exe so users can
install the add-in without the .NET SDK. Revit 2025 builds from a Revit API reference package
(revit_addin.API_PACKAGES); other years need that Revit installed here.

Each year that builds is then installed for this user (user, 2026-12-21: a build alone never reached Revit).
If Revit has the add-in open, it says to close Revit and run this again. ``--no-install`` only builds.
"""

import sys

from revit_addin import AddinError, build_addin, buildable_years, install_addin


def main(years, install=True):
    years = years or buildable_years()
    if not years:
        raise SystemExit("No Revit 2025 or later is installed here, so there's nothing to build against.")
    failed = False
    for year in years:
        try:
            print(f"Built the add-in for Revit {year}: {build_addin(year)}")
        except AddinError as exc:
            failed = True
            print(exc)
            continue
        if not install:
            continue
        try:
            print(f"Installed it for Revit {year}: {install_addin(year)}. Start Revit {year} to use it.")
        except AddinError as exc:
            failed = True
            print("NOT INSTALLED: " + str(exc))
    return 1 if failed else 0


if __name__ == "__main__":
    arguments = sys.argv[1:]
    raise SystemExit(main([int(arg) for arg in arguments if arg != "--no-install"], install="--no-install" not in arguments))
