"""Schedule categories: the list, each schedule's category, saving, the CSV and the windows."""

import tkinter as tk

import pytest

from ddm_tables import catalog_from_tables, read_database_csv, write_database_csv
from revit_parameter_manager import CATALOG_FORMAT_VERSION, Catalog


@pytest.fixture
def catalog():
    catalog = Catalog()
    catalog.add_param("Tag", "Text")
    catalog.add_family("Fan", ["Tag"])
    catalog.add_schedule("Fans", ["Fan"], category="Airside Terminal")
    catalog.add_schedule("Pumps", ["Fan"])
    return catalog


def test_a_new_database_starts_with_the_four_categories(catalog):
    assert [(c["name"], c["code"]) for c in catalog.schedule_categories] == [
        ("Airside Centralized", "AC"), ("Airside Terminal", "AT"),
        ("Waterside Generation", "WG"), ("Waterside Distribution", "WD")]
    assert catalog.get_schedule("Fans").category == "Airside Terminal"
    assert catalog.get_schedule("Pumps").category is None


def test_adding_suggests_a_free_code_and_refuses_clashes(catalog):
    assert catalog.add_schedule_category("Plumbing Fixtures")["code"] == "PF"
    assert catalog.add_schedule_category("Airside Things")["code"] == "AT2"  # AT is taken
    assert catalog.add_schedule_category("Electrical", "el")["code"] == "EL"
    with pytest.raises(ValueError, match="already a schedule category"):
        catalog.add_schedule_category("airside terminal")
    with pytest.raises(ValueError, match="already has the code"):
        catalog.add_schedule_category("Other", "AC")
    for bad in ("W-1", "TOOLONGX", "é"):
        with pytest.raises(ValueError, match="letters or digits"):
            catalog.add_schedule_category("Bad " + bad, bad)


def test_renaming_follows_through_and_removing_uncategorizes(catalog):
    fans = catalog.get_schedule("Fans")
    catalog.rename_schedule_category("Airside Terminal", "Airside Terminal Units")
    assert fans.category == "Airside Terminal Units"
    catalog.set_schedule_category_code("Airside Terminal Units", "atu")
    assert catalog.get_schedule_category("airside terminal units")["code"] == "ATU"
    assert catalog.move_schedule_category("Airside Terminal Units", -5) == 0
    assert catalog.schedule_categories[0]["name"] == "Airside Terminal Units"
    assert catalog.remove_schedule_category("Airside Terminal Units") == ["Fans"]
    assert fans.category is None


def test_a_schedule_can_only_pick_a_listed_category_and_takes_its_spelling(catalog):
    pumps = catalog.get_schedule("Pumps")
    pumps.category = "waterside generation"
    assert pumps.category == "Waterside Generation"
    with pytest.raises(ValueError, match="Unknown schedule category"):
        pumps.category = "Nope"
    pumps.category = ""
    assert pumps.category is None


def test_categories_are_saved_and_duplicates_keep_theirs(catalog):
    catalog.add_schedule_category("Plumbing", "PL")
    data = catalog.to_dict()
    assert data["version"] == CATALOG_FORMAT_VERSION == 7
    loaded = Catalog.from_dict(data)
    assert [c["code"] for c in loaded.schedule_categories] == ["AC", "AT", "WG", "WD", "PL"]
    assert loaded.get_schedule("Fans").category == "Airside Terminal"
    assert catalog.duplicate_schedule("Fans", "Fans 2").category == "Airside Terminal"


def test_an_older_file_gets_the_default_categories_and_a_named_one_is_added(catalog):
    data = catalog.to_dict()
    del data["schedule_categories"]
    data["version"] = 6
    data["schedules"][1]["category"] = "Plumbing"
    loaded = Catalog.from_dict(data)
    assert [c["name"] for c in loaded.schedule_categories][-1] == "Plumbing"
    assert loaded.get_schedule("Pumps").category == "Plumbing"


def test_the_readable_csv_keeps_each_schedules_category(catalog, tmp_path):
    catalog.get_schedule("Pumps").category = "Waterside Distribution"
    path = tmp_path / "db.ddm.csv"
    write_database_csv(catalog, path)
    tables, header_groups = read_database_csv(path)
    loaded, issues = catalog_from_tables(header_groups=header_groups, **tables)
    assert issues == []
    assert {s.name: s.category for s in loaded.schedules} == {"Fans": "Airside Terminal", "Pumps": "Waterside Distribution"}


def test_the_schedules_tab_sets_a_category_with_add_new(catalog, monkeypatch):
    from test_ddm_gui import make_test_gui
    import ddm_gui as gui_module

    gui = make_test_gui()
    gui.catalog = catalog
    assert gui._get_table_columns("groups")[:2] == ["name", "schedule_category"]
    assert gui._dropdown_values("schedule_category")[-1] == gui_module.ADD_NEW
    df = gui._build_schedule_summary_df()
    assert df.loc[df["name"] == "Fans", "schedule_category"].item() == "Airside Terminal"
    index = [s.name for s in catalog.schedules].index("Pumps")
    gui._apply_cell_value("groups", index, "schedule_category", "Waterside Generation")
    assert catalog.get_schedule("Pumps").category == "Waterside Generation"
    gui._apply_cell_value("groups", index, "schedule_category", "")
    assert catalog.get_schedule("Pumps").category is None
    with pytest.raises(ValueError):
        gui._apply_cell_value("groups", index, "name", "Renamed")  # only the category is edited here


def test_the_categories_window_edits_the_list(catalog, monkeypatch):
    from test_ddm_gui import make_test_gui
    import ddm_categories

    root = tk.Tk()
    root.withdraw()
    try:
        gui = make_test_gui()
        gui.root = root
        gui.catalog = catalog
        window = gui.open_schedule_categories()
        tree = window.tree
        assert [tree.set(item, "code") for item in tree.get_children()] == ["AC", "AT", "WG", "WD"]
        assert tree.set("Airside Terminal", "schedules") == "1"

        tree.selection_set("Airside Terminal")
        root.update()
        window.name_var.set("Airside Terminal Units")
        window.code_var.set("atu")
        window.save()
        assert catalog.get_schedule("Fans").category == "Airside Terminal Units"
        assert tree.set("Airside Terminal Units", "code") == "ATU"
        window.move(1)
        assert [c["name"] for c in catalog.schedule_categories][2] == "Airside Terminal Units"

        # Add New...: the box adds it.
        def fill(dialog):
            dialog.name_entry.insert(0, "Plumbing")
            dialog.add()
        gui._category_dialog_hook = fill
        window.add()
        assert catalog.get_schedule_category("Plumbing")["code"] == "P"
        assert tree.exists("Plumbing")

        monkeypatch.setattr(ddm_categories.messagebox, "askyesno", lambda *args, **kwargs: True)
        tree.selection_set("Airside Terminal Units")
        root.update()
        window.remove()
        assert catalog.get_schedule("Fans").category is None and not tree.exists("Airside Terminal Units")
        window.destroy()
    finally:
        root.destroy()


def test_the_schedules_file_carries_each_schedules_category_for_build_schedules(catalog):
    from revit_schedule_macro_generator import embedded_schedule_data, generate_schedule_macro_source, schedule_specs

    catalog.add_param("Flow", "Text")
    catalog.get_schedule("Fans").set_field_names(["Tag", "Flow"])
    catalog.get_schedule("Pumps").set_field_names(["Tag", "Flow"])
    specs = {spec["name"]: spec for spec in schedule_specs(catalog)[0]}
    assert specs["Fans"]["category"] == {"name": "Airside Terminal", "code": "AT", "order": 1}
    assert "category" not in specs["Pumps"]  # uncategorized
    catalog.move_schedule_category("Airside Terminal", 2)
    assert schedule_specs(catalog)[0][0]["category"]["order"] == 3
    # The macro carries it too, through the same data.
    macro = {spec["name"]: spec for spec in embedded_schedule_data(generate_schedule_macro_source(catalog))["schedules"]}
    assert macro["Fans"]["category"]["code"] == "AT"


def test_the_addin_reads_the_category_but_keeps_it_out_of_the_last_sync_record():
    from revit_schedule_macro_generator import SHARED_SOURCE_DIR

    data = (SHARED_SOURCE_DIR / "ScheduleData.cs").read_text(encoding="utf-8")
    spec_json = data[data.index("public static string SpecJson"):data.index("public static object SortingJson")]
    assert "Category" not in spec_json and '"category"' not in spec_json
    assert 'TryGetProperty("category"' in data
    routine = (SHARED_SOURCE_DIR / "ScheduleRoutine.cs").read_text(encoding="utf-8")
    assert "categoryPick" in routine and '"All Categories"' in routine
