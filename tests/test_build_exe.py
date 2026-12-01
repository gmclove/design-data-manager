from build_exe import DEFAULT_MASTER_DATABASE, stage_master_database
from config.app_paths import DEMO_DATA_PATH
from ddm_tables import catalog_from_tables, read_database_csv
from revit_parameter_manager import Catalog


def _without_guids(value):
    if isinstance(value, dict):
        return {key: _without_guids(item) for key, item in value.items() if key != "guid"}
    if isinstance(value, list):
        return [_without_guids(item) for item in value]
    return value


def test_default_build_master_is_the_demo_catalog():
    assert DEFAULT_MASTER_DATABASE == DEMO_DATA_PATH


def test_demo_csv_is_staged_as_a_valid_json_catalog(tmp_path):
    staged = tmp_path / "master.ddm.json"
    tables, header_groups = read_database_csv(DEMO_DATA_PATH)
    expected, issues = catalog_from_tables(header_groups=header_groups, **tables)
    assert not issues

    stage_master_database(DEMO_DATA_PATH, staged)
    actual, _extra = Catalog.load(staged)

    assert _without_guids(actual.to_dict()) == _without_guids(expected.to_dict())
