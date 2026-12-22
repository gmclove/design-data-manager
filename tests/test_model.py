import json

import pytest

import formula
from revit_parameter_manager import (
	COMMON_PARAMS,
	Catalog,
	Fam,
	FamType,
	Param,
	guid_change_warning,
)


@pytest.fixture
def catalog():
	return Catalog()


def issues_for(formula_text, known=('Width', 'Height')):
	return formula.check_syntax(formula.tokenize(formula_text, set(known)))


# --- formula: reference scanning -----------------------------------------

def test_scan_matches_longest_known_name_first():
	known, unknown = formula.scan_references('Rough Width * 2 + Width', {'Width', 'Rough Width'})
	assert known == {'Rough Width', 'Width'}
	assert unknown == set()


def test_scan_ignores_functions_and_quoted_text():
	known, unknown = formula.scan_references('IF(Width > 1, "Big Thing", "small")', {'Width'})
	assert known == {'Width'}
	assert unknown == set()


def test_scan_reports_unknown_identifiers():
	_, unknown = formula.scan_references('Length * GhostParam', {'Length'})
	assert unknown == {'GhostParam'}


def test_known_name_wins_over_function_name():
	known, _ = formula.scan_references('Min * 2', {'Min'})
	assert known == {'Min'}


def test_rename_reference_only_touches_whole_references():
	names = {'Width', 'GlassWidth', 'Rough Width'}
	result = formula.rename_reference('GlassWidth + Rough Width + Width', 'Width', 'PanelWidth', names)
	assert result == 'GlassWidth + Rough Width + PanelWidth'


def test_rename_reference_leaves_quoted_text():
	result = formula.rename_reference('IF(Width > 1, "Width", "")', 'Width', 'W', {'Width'})
	assert result == 'IF(W > 1, "Width", "")'


# --- formula: tokenizer and syntax checks -------------------------------

def test_tokenize_kinds():
	tokens = formula.tokenize('IF(Rough Width > 1.5, "a", Ghost)', {'Rough Width'})
	assert [token.kind for token in tokens] == [
		formula.FUNCTION, formula.LPAREN, formula.PARAM, formula.OP, formula.NUMBER,
		formula.COMMA, formula.STRING, formula.COMMA, formula.NAME, formula.RPAREN,
	]


def test_tokenize_is_cached_but_follows_the_names():
	first = formula.tokenize('Rough Width + Width', frozenset({'Width', 'Rough Width'}))
	again = formula.tokenize('Rough Width + Width', {'Width', 'Rough Width'})
	assert first == again and first is not again  # each caller gets its own list
	first.clear()
	assert formula.tokenize('Rough Width + Width', {'Width', 'Rough Width'}) == again
	# Different known names give a different answer, not the cached one.
	assert [t.kind for t in formula.tokenize('Rough Width + Width', {'Width'})] == [
		formula.NAME, formula.PARAM, formula.OP, formula.PARAM]
	# A known name inside a longer word isn't a reference.
	assert [t.kind for t in formula.tokenize('Widths', {'Width'})] == [formula.NAME]


def test_dtype_lookup_finds_each_type_by_name_and_api_name():
	from config.revit_dtype_definitions import REVIT_DTYPE_TABLE, get_dtype_row
	for _index, row in REVIT_DTYPE_TABLE.iterrows():
		for key in (row['Data Types'], row['Revit API Name']):
			first = REVIT_DTYPE_TABLE[(REVIT_DTYPE_TABLE['Data Types'] == key)
									  | (REVIT_DTYPE_TABLE['Revit API Name'] == key)].iloc[0]
			assert get_dtype_row(key).equals(first)
	assert get_dtype_row('Not A Type') is None and get_dtype_row(['unhashable']) is None


def test_known_names_follow_a_rename(catalog):
	catalog.add_param('Width', 'Length')
	assert 'Width' in catalog.known_names()
	catalog.get_param('Width').name = 'Breite'
	names = catalog.known_names()
	assert 'Breite' in names and 'Width' not in names


@pytest.mark.parametrize('text', [
	'Width * Height',
	'IF(Width > 1, "a", "b")',
	'PI()',
	'-Width + 2',
	'ROUND(Width / 2)',
	'NOT(Width < 2)',
	'(Width + Height) * 2',
])
def test_valid_formulas_have_no_syntax_issues(text):
	assert issues_for(text) == []


@pytest.mark.parametrize('text, expected', [
	('(Width', "Unclosed '('"),
	('Width)', "Unmatched ')'"),
	('Width +', 'ends with an operator'),
	('* Width', "Operator '*' is missing a value"),
	('Width Height', "Missing operator before 'Height'"),
	('MAX(Width, , 2)', "Missing value before ','"),
	('()', "Missing value before ')'"),
	('Width, 2', 'Comma outside a function call'),
	('"open', 'Unterminated text string'),
	('Width # 2', "Unexpected character '#'"),
])
def test_syntax_problems_are_reported(text, expected):
	issues = issues_for(text)
	assert len(issues) == 1, issues
	assert expected in issues[0]


@pytest.mark.parametrize('text', [
	'Width * 2 + 0\' 0 1/256"',
	'0\' 0 1/16"',
	'0\' 0"',
	'2\' 6" + 3/8" + 1 1/2"',
])
def test_feet_and_inch_lengths_are_numbers(text):
	assert issues_for(text) == []


def test_formulas_may_use_revit_builtin_length(catalog):
	catalog.add_param('Spacing', 'Length')
	param = catalog.add_param('Count', 'Integer', formula='Length / Spacing - 1').validate()
	assert param.status == 'Ready', param.validation_message


def test_param_validate_reports_syntax_errors(catalog):
	catalog.add_param('Width', 'Length')
	param = catalog.add_param('A', 'Length', formula='(Width * 2').validate()
	assert param.status == 'Error'
	assert "Unclosed '('" in param.validation_message


# --- catalog basics -------------------------------------------------------

def test_catalogs_are_isolated():
	first, second = Catalog(), Catalog()
	first.add_param('Width', 'Length')
	user = second.add_param('A', 'Length', formula='Width * 2').validate()
	assert user.status == 'Error'
	assert 'Width' in user.validation_message


def test_duplicate_names_rejected(catalog):
	catalog.add_param('Width', 'Length')
	with pytest.raises(ValueError):
		catalog.add_param('Width', 'Length')

	catalog.add_family('F', ['Width'])
	with pytest.raises(ValueError):
		catalog.add_family('F', ['Width'])

	catalog.add_schedule('S1')
	with pytest.raises(ValueError):
		catalog.add_schedule('S1')


def test_rename_to_existing_name_rejected(catalog):
	catalog.add_param('Width', 'Length')
	catalog.add_param('Height', 'Length')
	with pytest.raises(ValueError):
		catalog.rename_param('Width', 'Height')
	assert catalog.get_param('Width') is not None


def test_families_share_catalog_param_definitions(catalog):
	catalog.add_param('Width', 'Length')
	first = catalog.add_family('F1', ['Width'])
	second = catalog.add_family('F2', ['Width'])

	first.rename_param('Width', 'PanelWidth', keep_guid=True)

	assert 'PanelWidth' in {param.name for param in second.params}


def test_remove_param_detaches_it_from_families(catalog):
	catalog.add_param('Width', 'Length')
	catalog.add_param('Height', 'Length')
	fam = catalog.add_family('F', ['Width', 'Height'])
	fam.override_param('Width', value=3)

	catalog.remove_param('Width')

	assert 'Width' not in {param.name for param in fam.params}
	assert 'Width' not in fam.overrides


def test_remove_family_detaches_it_from_schedules(catalog):
	catalog.add_param('Width', 'Length')
	catalog.add_family('F', ['Width'])
	schedule = catalog.add_schedule('S', ['F'])

	catalog.remove_family('F')

	assert schedule.fams == []


def test_catalog_validate_collects_issues(catalog):
	catalog.add_param('Width', 'Length')
	catalog.add_param('Area', 'Area', formula='Width * Ghost')
	catalog.add_family('F', ['Area'])
	kinds = {(kind, name) for kind, name, _ in catalog.validate()}
	assert ('parameter', 'Area') in kinds
	assert ('family', 'F') in kinds


# --- bug 1: rename corrupted names that contain the old name ---------------

def test_param_rename_does_not_touch_longer_names(catalog):
	width = catalog.add_param('Width', 'Length')
	catalog.add_param('GlassWidth', 'Length')
	area = catalog.add_param('A', 'Length', formula='GlassWidth * Width')

	width.name = 'PanelWidth'

	assert area.formula == 'GlassWidth * PanelWidth'


def test_rename_updates_override_keys(catalog):
	catalog.add_param('Width', 'Length')
	fam = catalog.add_family('F', ['Width'])
	fam.override_param('Width', value=2)

	catalog.rename_param('Width', 'PanelWidth')

	assert fam.overrides == {'PanelWidth': {'value': 2}}


# --- bug 2 / step 6: saving and reloading --------------------------------

def build_sample(catalog):
	catalog.add_param('Width', 'Length')
	catalog.add_param('Height', 'Length', group_under='Dimensions')
	catalog.add_param('Area', 'Area', formula='Width * Height', instance_param=False)
	fam = catalog.add_family('F', ['Width', 'Height', 'Area'], category='Doors', client='Client A')
	fam.override_param('Width', value=3)
	fam.add_param(Param('LocalOnly', 'Number'))
	catalog.add_schedule('S1', ['F'])
	return catalog


def test_catalog_json_round_trip(catalog, tmp_path):
	build_sample(catalog)
	path = catalog.save(tmp_path / 'catalog.json', extra={'note': 'kept'})

	loaded, extra = Catalog.load(path)

	assert extra == {'note': 'kept'}
	assert loaded.to_dict() == catalog.to_dict()
	fam = loaded.get_family('F')
	assert fam.overrides == {'Width': {'value': 3}}
	# Catalog params are shared again after loading, not copied per family.
	assert loaded.get_param('Width') in fam.params
	assert loaded.get_schedule('S1').fams == [fam]


def test_saved_file_is_readable_json(catalog, tmp_path):
	build_sample(catalog)
	path = catalog.save(tmp_path / 'catalog.json')
	data = json.loads(path.read_text() if hasattr(path, 'read_text') else open(path).read())
	assert data['version'] == 6
	assert [param['name'] for param in data['params']] == ['Width', 'Height', 'Area']
	assert data['families'][0]['param_names'] == ['Width', 'Height', 'Area']
	assert [param['name'] for param in data['families'][0]['custom_params']] == ['LocalOnly']


def test_loading_twice_does_not_collide(catalog, tmp_path):
	build_sample(catalog)
	path = catalog.save(tmp_path / 'catalog.json')
	first, _ = Catalog.load(path)
	second, _ = Catalog.load(path)
	assert first.get_schedule('S1') is not second.get_schedule('S1')


def test_unit_format_defaults_and_schedule_overrides_round_trip(catalog, tmp_path):
	from ddm_tables import catalog_from_tables, read_database_csv, write_database_csv

	catalog.add_param('Length', 'Length', unit_format={
		'unit_type_id': 'autodesk.unit.unit:millimeters-1.0.1',
		'accuracy': 1.0,
		'suppress_trailing_zeros': True,
	})
	schedule = catalog.add_schedule('Schedule', field_names=['Length'])
	schedule.set_unit_format_override('Length', {
		'unit_type_id': 'autodesk.unit.unit:feet-1.0.1',
		'symbol_type_id': 'autodesk.unit.symbol:ft-1.0.1',
	})
	assert schedule.unit_format_for_column('Length') == {
		'unit_type_id': 'autodesk.unit.unit:feet-1.0.1',
		'symbol_type_id': 'autodesk.unit.symbol:ft-1.0.1',
	}
	schedule.set_unit_format_override('Length', None)
	assert schedule.unit_format_for_column('Length') == catalog.get_param('Length').unit_format

	loaded = Catalog.from_dict(catalog.to_dict())
	assert loaded.get_param('Length').unit_format == catalog.get_param('Length').unit_format
	assert loaded.get_schedule('Schedule').unit_format_overrides == {}

	loaded_schedule = loaded.get_schedule('Schedule')
	loaded_schedule.set_unit_format_override('Length', {'accuracy': 0.125})
	path = tmp_path / 'catalog.csv'
	write_database_csv(loaded, path)
	tables, header_groups = read_database_csv(path)
	from_csv, issues = catalog_from_tables(header_groups=header_groups, **tables)
	assert issues == []
	assert from_csv.get_param('Length').unit_format == catalog.get_param('Length').unit_format
	assert from_csv.get_schedule('Schedule').unit_format_overrides == {'Length': {'accuracy': 0.125}}

	with pytest.raises(ValueError, match='positive number'):
		Param('Bad', 'Length', unit_format={'accuracy': 0})


def test_unknown_format_version_rejected():
	with pytest.raises(ValueError):
		Catalog.from_dict({'version': 1})


# --- bug 3: names with spaces were split into unknown identifiers ----------

def test_formula_with_spaced_parameter_name_is_valid(catalog):
	catalog.add_param('Rough Width', 'Length')
	param = catalog.add_param('B', 'Length', formula='Rough Width * 2').validate()
	assert param.status == 'Ready', param.validation_message


def test_family_flags_spaced_reference_missing_from_family(catalog):
	catalog.add_param('Rough Width', 'Length')
	catalog.add_param('B', 'Length', formula='Rough Width * 2')
	fam = catalog.add_family('F', ['B'])
	assert fam.status == 'Error'
	assert 'Rough Width' in fam.validation_message


# --- bug 4: common params were shared objects across every family ----------

def test_common_param_rename_stays_in_one_family(catalog):
	catalog.add_param('X', 'Length')
	first = catalog.add_family('F1', ['X'])
	second = catalog.add_family('F2', ['X'])

	first.rename_param('IPS_GROUP_Schedule_Name', 'Renamed')

	assert 'IPS_GROUP_Schedule_Name' in {param.name for param in second.params}
	assert COMMON_PARAMS[4].name == 'IPS_GROUP_Schedule_Name'


def test_common_param_copies_keep_guid(catalog):
	catalog.add_param('X', 'Length')
	fam = catalog.add_family('F', ['X'])
	copy = next(param for param in fam.params if param.name == 'IPS_GROUP_Schedule_Name')
	assert copy is not COMMON_PARAMS[4]
	assert copy.guid == COMMON_PARAMS[4].guid


def test_common_params_cannot_be_removed(catalog):
	catalog.add_param('X', 'Length')
	fam = catalog.add_family('F', ['X'])
	with pytest.raises(ValueError):
		fam.remove_param('IPS_GROUP_Schedule_Name')


# --- FamType ----------------------------------------------------------------

def test_famtype_has_each_common_param_once(catalog):
	catalog.add_param('X', 'Length')
	fam = catalog.add_family('F', ['X'])
	fam_type = FamType(fam, 'Type 1')
	names = [param.name for param in fam_type.params]
	assert len(names) == len(set(names))
	assert fam_type not in catalog.families


def test_famtype_override_layers_on_parent(catalog):
	catalog.add_param('X', 'Length')
	fam = catalog.add_family('F', ['X'])
	fam.override_param('X', group_under='Dimensions')
	fam_type = FamType(fam, 'Type 1')
	fam_type.override_param_value('X', 5)

	resolved = {param.name: param for param in fam_type.resolved_params()}
	assert resolved['X'].value == 5
	assert resolved['X'].group_under == 'Dimensions'


# --- standalone objects (no catalog) ---------------------------------------

def test_standalone_family_validates_against_its_own_params():
	width = Param('Width', 'Length')
	area = Param('Area', 'Area', formula='Width * 2')
	assert Fam(name='F', params=[width, area]).status == 'Ready'


# --- GUID policy: rename assigns a new GUID unless the user keeps it -------

def test_rename_assigns_new_guid_by_default(catalog):
	param = catalog.add_param('Width', 'Length')
	original = param.guid
	param.rename('PanelWidth')
	assert param.guid != original


def test_name_setter_assigns_new_guid(catalog):
	param = catalog.add_param('Width', 'Length')
	original = param.guid
	param.name = 'PanelWidth'
	assert param.guid != original


def test_rename_can_keep_guid(catalog):
	param = catalog.add_param('Width', 'Length')
	user = catalog.add_param('A', 'Length', formula='Width * 2')
	original = param.guid
	param.rename('PanelWidth', keep_guid=True)
	assert param.guid == original
	assert user.formula == 'PanelWidth * 2'


def test_family_and_schedule_rename_pass_keep_guid(catalog):
	param = catalog.add_param('Width', 'Length')
	fam = catalog.add_family('F', ['Width'])
	schedule = catalog.add_schedule('S', ['F'])
	original = param.guid

	schedule.rename_param('Width', 'PanelWidth', keep_guid=True)
	assert param.guid == original

	fam.rename_param('PanelWidth', 'Width')
	assert param.guid != original


def test_schedule_rename_with_shared_param_across_families(catalog):
	catalog.add_param('Width', 'Length')
	catalog.add_family('F1', ['Width'])
	catalog.add_family('F2', ['Width'])
	schedule = catalog.add_schedule('S', ['F1', 'F2'])

	renamed = schedule.rename_param('Width', 'PanelWidth')

	# A schedule lists a shared parameter once; every family sees the new name.
	assert [param.name for param in renamed] == ['PanelWidth']
	for family_name in ('F1', 'F2'):
		assert 'PanelWidth' in {param.name for param in catalog.get_family(family_name).params}


def test_guid_change_warning_mentions_revit_label_remap():
	message = guid_change_warning('Width', 'PanelWidth')
	assert "'Width'" in message and "'PanelWidth'" in message
	assert 'Revit labels' in message
	assert 'remapped to the new parameter GUID' in message


# --- merged from dev: headers, widths and header groups inside a catalog ----

def test_catalog_rename_moves_schedule_overrides_and_header_groups(catalog):
	catalog.add_param('Width', 'Length')
	catalog.add_param('Height', 'Length')
	catalog.add_family('F', ['Width', 'Height'])
	schedule = catalog.add_schedule('S', ['F'])
	schedule.override_param('Width', header_text='W', grid_column_width=2.0)
	schedule.add_header_group('Size', ['Width', 'Height'])

	catalog.rename_param('Width', 'PanelWidth')

	assert schedule.header_text_overrides == {'PanelWidth': 'W'}
	assert schedule.grid_column_width_overrides == {'PanelWidth': 2.0}
	assert schedule.header_groups[0]['parameter_names'][0] == 'PanelWidth'
	header = {param.name: param.header_text for param in schedule.params}
	assert header['PanelWidth'] == 'W'


def test_swap_column_puts_another_parameter_in_its_place(catalog):
	for name in ('Width', 'Height', 'Depth', 'Length'):
		catalog.add_param(name, 'Length')
	catalog.add_family('F', ['Width', 'Height', 'Depth'])
	schedule = catalog.add_schedule('S', ['F'], field_names=['Width', 'Height', 'Depth'])
	schedule.override_param('Width', header_text='W', grid_column_width=2.0)
	schedule.override_family_param('F', 'Width', value='3')
	schedule.add_header_group('Size', ['Width', 'Height'])
	schedule.set_field_hidden('Width', True)
	schedule.set_sorting([{'parameter': 'Width'}])

	schedule.swap_column('Width', 'Length')

	assert [param.name for param in schedule.params] == ['Length', 'Height', 'Depth']
	assert schedule.header_groups[0]['parameter_names'] == ['Length', 'Height']
	assert schedule.hidden_field_names == {'Length'}
	assert schedule.grid_column_width_overrides == {'Length': 2.0}  # the column's width stays
	assert schedule.header_text_overrides == {}  # the old parameter's header override goes
	assert schedule.family_overrides == {}  # and so do its Schedule Default Values
	assert schedule.sort_group_fields[0]['parameter'] == 'Length'
	assert catalog.get_param('Width') is not None  # only the column changed

	with pytest.raises(ValueError, match='already a column'):
		schedule.swap_column('Length', 'Height')
	with pytest.raises(ValueError, match='not a column'):
		schedule.swap_column('Width', 'Height')
	with pytest.raises(ValueError, match='Unknown parameter'):
		schedule.swap_column('Length', 'Nope')

	# A section's columns are changed in the section.
	# (Width is in it but left out of this schedule: swapping it in would skip the section's order.)
	catalog.add_section('Dims', ['Height', 'Depth', 'Width'])
	schedule.apply_section_change(schedule.plan_section(catalog.get_section('Dims'), excluded=['Width']))
	with pytest.raises(ValueError, match="comes from section 'Dims'"):
		schedule.swap_column('Height', 'Width')
	with pytest.raises(ValueError, match="is in section 'Dims'"):
		schedule.swap_column('Length', 'Width')


def test_rename_header_group_changes_only_its_caption(catalog):
	catalog.add_param('Width', 'Length')
	catalog.add_param('Height', 'Length')
	catalog.add_family('F', ['Width', 'Height'])
	schedule = catalog.add_schedule('S', ['F'])
	schedule.add_header_group('Size', ['Width', 'Height'])

	renamed = schedule.rename_header_group(['Width', 'Height'], '  Overall Size ')

	assert renamed['caption'] == 'Overall Size'
	assert schedule.header_groups == [
		{'caption': 'Overall Size', 'parameter_names': ['Width', 'Height'], 'top_row': 0, 'bottom_row': 0}]
	with pytest.raises(ValueError, match='caption is required'):
		schedule.rename_header_group(['Width', 'Height'], '  ')
	with pytest.raises(ValueError, match='No header group'):
		schedule.rename_header_group(['Width'], 'W')
	assert schedule.header_groups[0]['caption'] == 'Overall Size'


def test_catalog_round_trip_keeps_schedule_headers(catalog, tmp_path):
	catalog.add_param('Width', 'Length', header_text='Overall Width', grid_column_width=1.5)
	catalog.add_param('Height', 'Length')
	catalog.add_family('F', ['Width', 'Height'])
	schedule = catalog.add_schedule('S', ['F'])
	schedule.override_param('Height', header_text='H')
	schedule.add_header_group('Size', ['Width', 'Height'])

	loaded, _ = Catalog.load(catalog.save(tmp_path / 'catalog.json'))

	assert loaded.to_dict() == catalog.to_dict()
	restored = loaded.get_schedule('S')
	headers = {param.name: param.header_text for param in restored.params}
	assert headers == {**{name: name for name in headers}, 'Width': 'Overall Width', 'Height': 'H'}
	assert restored.header_groups[0]['caption'] == 'Size'


def test_blank_param_names_rejected_in_catalog(catalog):
	for name in (None, '', '   '):
		with pytest.raises(ValueError):
			catalog.add_param(name, 'Text')
	param = catalog.add_param('  Width  ', 'Length')
	assert param.name == 'Width'


# --- schedule fields and override locations ---------------------------------

@pytest.fixture
def scheduled(catalog):
	catalog.add_param('Width', 'Length', value=1)
	catalog.add_param('Height', 'Length', value=2)
	catalog.add_param('Depth', 'Length')
	catalog.add_family('F1', ['Width', 'Height', 'Depth'])
	catalog.add_family('F2', ['Width'])
	catalog.add_schedule('S1', ['F1', 'F2'], field_names=['Width', 'Height'])
	catalog.add_schedule('S2', ['F1'])
	return catalog


def test_schedule_field_names_pick_and_order_columns(scheduled):
	schedule = scheduled.get_schedule('S1')
	assert [param.name for param in schedule.params] == ['Width', 'Height']
	assert schedule.family_param_names(scheduled.get_family('F2')) == ['Width']

	schedule.set_field_names(['Height', 'Width'])
	assert [param.name for param in schedule.params] == ['Height', 'Width']

	all_fields = scheduled.get_schedule('S2')
	assert {param.name for param in all_fields.params} >= {'Width', 'Height', 'Depth'}


def test_schedule_flags_fields_no_family_has(scheduled):
	schedule = scheduled.get_schedule('S1')
	schedule.set_field_names(['Width', 'Ghost'])
	assert schedule.status == 'Error'
	assert 'Ghost' in schedule.validation_message


def test_schedule_override_beats_family_override_beats_default(scheduled):
	assert scheduled.resolved_value(('F1', 'S1'), 'Width') == 1

	scheduled.apply_override(('F1', None), 'Width', value=5)
	assert scheduled.resolved_value(('F1', None), 'Width') == 5
	assert scheduled.resolved_value(('F1', 'S1'), 'Width') == 5
	assert scheduled.resolved_value(('F1', 'S2'), 'Width') == 5

	scheduled.apply_override(('F1', 'S1'), 'Width', value=9)
	assert scheduled.resolved_value(('F1', 'S1'), 'Width') == 9
	assert scheduled.resolved_value(('F1', 'S2'), 'Width') == 5
	assert scheduled.resolved_value(('F2', 'S1'), 'Width') == 1

	scheduled.apply_override(('F1', 'S1'), 'Width', value=None)
	assert scheduled.resolved_value(('F1', 'S1'), 'Width') == 5
	assert 'F1' not in scheduled.get_schedule('S1').family_overrides
	scheduled.apply_override(('F1', None), 'Width', value=None)
	assert 'Width' not in scheduled.get_family('F1').overrides


def test_schedule_override_requires_family_in_schedule_with_param(scheduled):
	with pytest.raises(ValueError):
		scheduled.apply_override(('F2', 'S2'), 'Width', value=3)
	with pytest.raises(ValueError):
		scheduled.apply_override(('F2', 'S1'), 'Height', value=3)


def test_renames_and_removals_follow_schedule_fields_and_overrides(scheduled):
	scheduled.apply_override(('F1', 'S1'), 'Width', value=9)
	scheduled.get_schedule('S1').add_header_group('Size', ['Width', 'Height'])

	scheduled.rename_param('Width', 'Span', keep_guid=True)
	schedule = scheduled.get_schedule('S1')
	assert schedule.field_names == ['Span', 'Height']
	assert schedule.family_overrides == {'F1': {'Span': {'value': 9}}}

	scheduled.get_family('F1').name = 'Frame'
	assert schedule.family_overrides == {'Frame': {'Span': {'value': 9}}}

	scheduled.remove_param('Height')
	assert schedule.field_names == ['Span']
	assert schedule.header_groups == []


def test_schedule_fields_and_family_overrides_round_trip(scheduled, tmp_path):
	scheduled.apply_override(('F1', 'S1'), 'Width', value=9)
	path = scheduled.save(tmp_path / 'catalog.json')

	loaded, _ = Catalog.load(path)

	schedule = loaded.get_schedule('S1')
	assert schedule.field_names == ['Width', 'Height']
	assert loaded.resolved_value(('F1', 'S1'), 'Width') == 9
	assert loaded.get_schedule('S2').field_names is None


def test_version_2_catalogs_still_load(scheduled):
	data = scheduled.to_dict()
	data['version'] = 2
	for schedule in data['schedules']:
		del schedule['field_names'], schedule['family_overrides']

	loaded = Catalog.from_dict(data)

	assert loaded.get_schedule('S1').field_names is None


# --- formula and group under overrides ----------------------------------------

def test_schedule_overrides_are_values_only(scheduled):
	with pytest.raises(ValueError, match='Only the value'):
		scheduled.apply_override(('F1', 'S1'), 'Width', formula='Height * 2')
	with pytest.raises(ValueError, match='Only the value'):
		scheduled.apply_override(('F1', 'S1'), 'Width', group_under='Dimensions')


def test_family_can_override_formula_and_group_under(scheduled):
	scheduled.apply_override(('F1', None), 'Width', formula='Height * 2', group_under='Dimensions')

	assert scheduled.resolved_value(('F1', None), 'Width', 'formula') == 'Height * 2'
	assert scheduled.resolved_value(('F1', 'S1'), 'Width', 'group_under') == 'Dimensions'
	assert scheduled.resolved_value(('F2', None), 'Width', 'formula') is None


def test_family_formula_override_is_validated(scheduled):
	fam = scheduled.get_family('F1')
	fam.override_param('Width', formula='Height * (2')
	fam.validate()
	assert fam.status == 'Error'
	assert "Formula override for 'Width'" in fam.validation_message

	fam.override_param('Width', formula='Ghost * 2')
	fam.validate()
	assert 'Ghost' in fam.validation_message

	# F2 has Width but not Height, so an override referencing Height is outside the family.
	scheduled.get_family('F2').override_param('Width', formula='Height * 2')
	scheduled.get_family('F2').validate()
	assert 'not associated with family' in scheduled.get_family('F2').validation_message


def test_rename_updates_family_formula_overrides(scheduled):
	scheduled.apply_override(('F1', None), 'Width', formula='Height * 2')

	scheduled.rename_param('Height', 'Tall', keep_guid=True)

	assert scheduled.get_family('F1').overrides['Width']['formula'] == 'Tall * 2'


# --- hidden schedule columns -----------------------------------------------

def test_schedule_columns_are_added_after_a_column_and_removed_with_their_settings(scheduled):
	schedule = scheduled.get_schedule('S1')
	schedule.add_columns(['Depth', 'Width'], after='Width')  # Width is already a column
	assert [param.name for param in schedule.params] == ['Width', 'Depth', 'Height']
	with pytest.raises(ValueError, match="Unknown parameter 'Nope'"):
		schedule.add_columns(['Nope'])

	schedule.override_param('Depth', header_text='DEEP')
	schedule.override_family_param('F1', 'Depth', value='3')
	schedule.set_field_hidden('Depth', True)
	schedule.remove_columns(['Depth'])
	assert [param.name for param in schedule.params] == ['Width', 'Height']
	assert 'Depth' not in schedule.header_text_overrides
	assert 'Depth' not in schedule.family_overrides.get('F1', {})
	assert schedule.hidden_field_names == set()
	assert schedule.status == 'Ready'

	# A schedule showing all its families' parameters keeps the rest when one is removed.
	all_fields = scheduled.get_schedule('S2')
	before = [param.name for param in all_fields.params]
	all_fields.remove_columns(['Height'])
	assert [param.name for param in all_fields.params] == [name for name in before if name != 'Height']


def test_schedule_columns_move_left_and_right_without_splitting_header_groups(scheduled):
	schedule = scheduled.get_schedule('S1')
	schedule.add_columns(['Depth'])
	names = lambda: [param.name for param in schedule.params]  # noqa: E731
	assert names() == ['Width', 'Height', 'Depth']

	assert schedule.move_columns(['Depth'], -1) and names() == ['Width', 'Depth', 'Height']
	assert not schedule.move_columns(['Height'], 1)  # already at the right end
	# Columns that aren't next to each other move together, keeping their order.
	assert schedule.move_columns(['Width', 'Height'], -1) is False  # Width is at the left end
	assert schedule.move_columns(['Depth', 'Height'], -1) and names() == ['Depth', 'Height', 'Width']

	schedule.add_header_group('Pair', ['Depth', 'Height'])
	# Moved under the group, a column joins it (user, 2026-12-11); moved out past its edge, it leaves.
	assert schedule.move_columns(['Width'], -1) and names() == ['Depth', 'Width', 'Height']
	assert schedule.header_groups[0]['parameter_names'] == ['Depth', 'Width', 'Height']
	assert schedule.move_columns(['Depth'], 1) and names() == ['Width', 'Depth', 'Height']
	assert schedule.header_groups[0]['parameter_names'] == ['Width', 'Depth', 'Height']
	assert schedule.move_columns(['Height'], -1) and names() == ['Width', 'Height', 'Depth']
	assert schedule.header_groups[0]['parameter_names'] == ['Width', 'Height', 'Depth']
	assert schedule.move_columns(['Width', 'Height', 'Depth'], 1) is False  # the whole group, at the end


def test_columns_added_inside_a_header_group_join_it(scheduled):
	schedule = scheduled.get_schedule('S1')
	names = lambda: [param.name for param in schedule.params]  # noqa: E731
	schedule.add_header_group('Pair', ['Width', 'Height'])
	# After the group's last column: outside the group.
	schedule.add_columns(['Depth'], after='Height')
	assert names() == ['Width', 'Height', 'Depth']
	assert schedule.header_groups[0]['parameter_names'] == ['Width', 'Height']
	schedule.remove_columns(['Depth'])
	# After a column in the middle: the group takes it in, and the schedule still loads.
	schedule.add_columns(['Depth'], after='Width')
	assert names() == ['Width', 'Depth', 'Height']
	assert schedule.header_groups[0]['parameter_names'] == ['Width', 'Depth', 'Height']
	reloaded = Catalog.from_dict(scheduled.to_dict()).get_schedule('S1')
	assert reloaded.header_groups[0]['parameter_names'] == ['Width', 'Depth', 'Height']


def test_hidden_columns_follow_renames_removals_and_round_trip(scheduled):
	schedule = scheduled.schedules[0]
	names = [param.name for param in schedule.params]
	schedule.set_field_hidden(names[0], True)
	assert schedule.hidden_field_names == {names[0]}
	with pytest.raises(ValueError, match='is not a column'):
		schedule.set_field_hidden('Ghost', True)

	restored = Catalog.from_dict(json.loads(json.dumps(scheduled.to_dict())))
	assert restored.schedules[0].hidden_field_names == {names[0]}

	scheduled.rename_param(names[0], 'Renamed', keep_guid=True)
	assert schedule.hidden_field_names == {'Renamed'}
	schedule.set_field_names([name for name in schedule.field_names if name != 'Renamed'])
	assert schedule.hidden_field_names == set()

	schedule.set_field_hidden(names[1], True)
	scheduled.remove_param(names[1])
	assert schedule.hidden_field_names == set()


# --- Sorting/Grouping --------------------------------------------------------

def test_sorting_round_trips_and_follows_renames_and_removals(scheduled):
	schedule = scheduled.schedules[0]
	names = [param.name for param in schedule.params]
	assert schedule.sorting_dict() == {
		'sort_group_fields': [], 'show_grand_total': False, 'show_grand_total_title': True,
		'show_grand_total_count': True, 'grand_total_title': 'Grand total',
	}
	schedule.set_sorting(
		[{'parameter': names[0], 'descending': True, 'show_footer': True, 'show_footer_count': False},
		 {'parameter': names[1], 'show_blank_line': True}],
		show_grand_total=True, show_grand_total_title=False, grand_total_title='Ignored',
	)
	assert schedule.sort_group_fields[0] == {
		'parameter': names[0], 'descending': True, 'show_header': False, 'show_footer': True,
		'show_footer_title': True, 'show_footer_count': False, 'show_blank_line': False,
	}
	# A title that isn't shown stays at Revit's default.
	assert schedule.grand_total_title == 'Grand total'

	restored = Catalog.from_dict(json.loads(json.dumps(scheduled.to_dict()))).schedules[0]
	assert restored.sorting_dict() == schedule.sorting_dict()
	copy = scheduled.duplicate_schedule(schedule.name, 'Copy')
	assert copy.sorting_dict() == schedule.sorting_dict()

	scheduled.rename_param(names[0], 'Renamed', keep_guid=True)
	assert schedule.sort_group_fields[0]['parameter'] == 'Renamed'
	schedule.remove_columns(['Renamed'])
	assert [field['parameter'] for field in schedule.sort_group_fields] == [names[1]]
	scheduled.remove_param(names[1])
	assert schedule.sort_group_fields == []


def test_schedule_comments_round_trip_edits_moves_and_soft_deletes(scheduled):
	schedule = scheduled.get_schedule('S1')
	first = schedule.add_comment('Check the clearance.', actor='planner', timestamp='2026-11-05T09:00:00-05:00')
	second = schedule.add_comment('Confirm finish.', actor='planner', timestamp='2026-11-05T09:01:00-05:00')
	schedule.edit_comment(first['id'], 'Verify the clearance.', actor='reviewer', timestamp='2026-11-05T10:00:00-05:00')
	schedule.move_comment(second['id'], 1, actor='reviewer', timestamp='2026-11-05T10:01:00-05:00')
	schedule.delete_comment(first['id'], actor='reviewer', timestamp='2026-11-05T10:02:00-05:00')

	assert [(item['position'], item['text']) for item in schedule.active_comments()] == [(1, 'Confirm finish.')]
	assert first['deleted'] is True
	assert [event['action'] for event in first['history']] == ['created', 'edited', 'moved', 'deleted']
	assert first['history'][-1]['actor'] == 'reviewer'

	restored = Catalog.from_dict(json.loads(json.dumps(scheduled.to_dict()))).get_schedule('S1')
	assert restored.to_dict()['comments'] == schedule.to_dict()['comments']
	assert restored.active_comments()[0]['id'] == second['id']


def test_revit_comment_sync_preserves_ids_for_edits_and_reordered_rows(scheduled):
	schedule = scheduled.get_schedule('S1')
	first = schedule.add_comment('First', actor='planner', timestamp='created-1')
	second = schedule.add_comment('Second', actor='planner', timestamp='created-2')
	third = schedule.add_comment('Third', actor='planner', timestamp='created-3')

	assert schedule.sync_comments_from_revit(
		['Third', 'First', 'Second revised', 'Added'],
		actor='revit-user',
		timestamp='synced-at',
	)

	active = schedule.active_comments()
	assert [(item['position'], item['text']) for item in active] == [
		(1, 'Third'), (2, 'First'), (3, 'Second revised'), (4, 'Added'),
	]
	assert [item['id'] for item in active[:3]] == [third['id'], first['id'], second['id']]
	assert active[2]['history'][-2] == {
		'action': 'edited', 'old_text': 'Second', 'new_text': 'Second revised',
		'position': 3, 'source': 'Revit', 'actor': 'revit-user', 'timestamp': 'synced-at',
	}
	assert active[0]['history'][-1]['action'] == 'moved'
	assert active[0]['history'][-1]['old_position'] == 3
	assert active[0]['history'][-1]['new_position'] == 1
	assert active[3]['history'][0]['source'] == 'Revit'


def test_revit_comment_sync_soft_deletes_removed_rows(scheduled):
	schedule = scheduled.get_schedule('S1')
	removed = schedule.add_comment('Remove me', actor='planner', timestamp='created')
	kept = schedule.add_comment('Keep me', actor='planner', timestamp='created')

	schedule.sync_comments_from_revit(['Keep me'], actor='revit-user', timestamp='synced')

	assert [(item['position'], item['text']) for item in schedule.active_comments()] == [(1, 'Keep me')]
	assert removed['deleted'] is True
	assert removed['history'][-1]['action'] == 'deleted'
	assert removed['history'][-1]['actor'] == 'revit-user'
	assert schedule.active_comments()[0]['id'] == kept['id']


def test_sorting_only_by_the_schedules_own_columns(scheduled):
	schedule = scheduled.schedules[0]
	names = [param.name for param in schedule.params]
	with pytest.raises(ValueError, match="Can't sort by 'Ghost'"):
		schedule.set_sorting([{'parameter': 'Ghost'}])
	with pytest.raises(ValueError, match='at most 4 levels'):
		schedule.set_sorting([{'parameter': names[0]}] * 5)
	with pytest.raises(ValueError, match='needs a column'):
		schedule.set_sorting([{'parameter': ' '}])
	# Revit can't sort by a combined parameter.
	scheduled.add_combined_param('TAG', names[:2])
	schedule.add_columns(['TAG'])
	assert 'TAG' not in schedule.sortable_column_names()
	with pytest.raises(ValueError, match="Can't sort by 'TAG'"):
		schedule.set_sorting([{'parameter': 'TAG'}])
	# A loaded schedule sorting by something it no longer has shows as an error.
	data = scheduled.to_dict()
	data['schedules'][0]['sort_group_fields'] = [{'parameter': 'Ghost'}]
	loaded = Catalog.from_dict(data).schedules[0]
	loaded.validate()
	assert loaded.status == 'Error' and "Sorts by Ghost, which isn't a column" in loaded.validation_message


def test_sorting_round_trips_through_the_csv(scheduled, tmp_path):
	from ddm_tables import catalog_from_tables, read_database_csv, write_database_csv
	schedule = scheduled.schedules[0]
	names = [param.name for param in schedule.params]
	schedule.set_sorting([{'parameter': names[0], 'show_header': True}], show_grand_total=True)
	write_database_csv(scheduled, tmp_path / 'db.csv')
	tables, header_groups = read_database_csv(tmp_path / 'db.csv')
	loaded, issues = catalog_from_tables(header_groups=header_groups, **tables)
	assert not [issue for issue in issues if 'Sorting' in issue]
	assert loaded.get_schedule(schedule.name).sorting_dict() == schedule.sorting_dict()


# --- schedules without families --------------------------------------------

def test_a_schedule_can_stand_alone_with_catalog_parameters(scheduled):
	schedule = scheduled.add_schedule('Loose', field_names=['Depth', 'Width'])

	assert [param.name for param in schedule.params] == ['Depth', 'Width']
	assert schedule.status == 'Ready'
	schedule.override_param('Depth', header_text='DEPTH (IN)', grid_column_width=2)
	assert schedule.params[0].header_text == 'DEPTH (IN)'
	schedule.set_field_hidden('Width', True)
	schedule.add_header_group('Size', ['Depth', 'Width'])

	restored = Catalog.from_dict(json.loads(json.dumps(scheduled.to_dict()))).get_schedule('Loose')
	assert [param.name for param in restored.params] == ['Depth', 'Width']
	assert restored.hidden_field_names == {'Width'}

	schedule.set_field_names(['Depth', 'Ghost'])
	assert schedule.status == 'Error'
	assert 'Ghost' in schedule.validation_message

	# Adding a family later links it as usual.
	schedule.set_field_names(['Depth', 'Width'])
	schedule.add_family(scheduled.get_family('F1'))
	assert schedule.family_param_names(scheduled.get_family('F1')) == ['Depth', 'Width']


# --- schedule settings -----------------------------------------------------

def test_schedule_filter_value_overrides_every_family_and_defaults_to_the_name(scheduled):
	schedule = scheduled.get_schedule('S1')
	assert (schedule.filter_value, schedule.itemize, schedule.view_template) == (None, True, None)
	for fam in schedule.fams:
		assert schedule.resolved_family_param(fam, 'IPS_GROUP_Schedule_Name').value == 'S1'

	schedule.name = 'Renamed'
	assert scheduled.resolved_value(('F2', 'Renamed'), 'IPS_GROUP_Schedule_Name') == 'Renamed'

	schedule.filter_value = 'DOORS'
	for fam in schedule.fams:
		assert schedule.resolved_family_param(fam, 'IPS_GROUP_Schedule_Name').value == 'DOORS'
	# Outside the schedule the family keeps its own value.
	assert scheduled.resolved_value(('F2', None), 'IPS_GROUP_Schedule_Name') in (None, '')


def test_schedule_settings_round_trip(scheduled):
	schedule = scheduled.get_schedule('S1')
	schedule.filter_value = 'DOORS'
	schedule.itemize = False
	schedule.view_template = 'IPS Schedule Template'

	restored = Catalog.from_dict(json.loads(json.dumps(scheduled.to_dict()))).get_schedule('S1')
	assert (restored.filter_value, restored.itemize, restored.view_template) == (
		'DOORS', False, 'IPS Schedule Template')

	data = scheduled.to_dict()
	for key in ('filter_value', 'itemize', 'view_template'):
		del data['schedules'][0][key]
	older = Catalog.from_dict(data).get_schedule('S1')
	assert (older.filter_value, older.itemize, older.view_template) == (None, True, None)


# --- client and country codes ----------------------------------------------

def test_client_and_country_codes_belong_to_the_catalog(catalog):
	catalog.add_param('Width', 'Length')
	f1 = catalog.add_family('F1', ['Width'], client='Acme Corp', country='United States')
	f2 = catalog.add_family('F2', ['Width'], client='Acme Corp', country='Canada')

	assert f1.client_code == ''
	catalog.set_code('client', 'Acme Corp', ' ACME ')
	catalog.set_code('country', 'United States', 'USA')
	assert (f1.client_code, f2.client_code) == ('ACME', 'ACME')
	assert (f1.country_code, f2.country_code) == ('USA', '')

	# Listed names include ones a family uses before any code is set.
	assert catalog.names('country') == ['Canada', 'United States']
	catalog.set_code('client', 'Beta Ltd', 'BETA')
	assert catalog.names('client') == ['Acme Corp', 'Beta Ltd']


def test_codes_must_be_unique_and_round_trip(catalog):
	catalog.set_code('client', 'Acme Corp', 'ACME')
	with pytest.raises(ValueError, match="already used by 'Acme Corp'"):
		catalog.set_code('client', 'Another', 'acme')
	with pytest.raises(ValueError, match='Client name is required'):
		catalog.set_code('client', ' ', 'X')
	catalog.set_code('country', 'Canada', 'ACME')  # codes are unique per kind only

	restored = Catalog.from_dict(json.loads(json.dumps(catalog.to_dict())))
	assert restored.codes == catalog.codes

	data = catalog.to_dict()
	del data['clients'], data['countries']
	assert Catalog.from_dict(data).codes == {
		'client': {}, 'country': {}, 'category': {}, 'category_1': {}, 'category_2': {}}


def test_category_codes_are_shared_and_families_build_their_names(catalog):
	catalog.set_code('client', 'IPS', 'IPS')
	catalog.set_code('country', 'United States', 'US')
	catalog.set_code('category_1', 'Control', 'CTRL')
	catalog.set_code('category_2', 'Device', 'Device')
	with pytest.raises(ValueError, match="Category 1 code 'ctrl' is already used by 'Control'"):
		catalog.set_code('category_1', 'Controls', 'ctrl')
	# Categories share their view codes.
	catalog.set_code('category', 'Detail Item', '2D')
	catalog.set_code('category', 'Generic Annotation', '2D')

	fam = catalog.add_family(
		'Old Name', client='IPS', country='United States', category='Detail Item',
		category_1='Control', category_2='Device', description='Pilot Light',
	)
	assert (fam.category_code, fam.category_1_code, fam.category_2_code) == ('2D', 'CTRL', 'Device')
	assert catalog.build_family_name(fam) == 'IPS-US_CTRL_Device_Pilot Light_2D'
	# A blank term is left out with its prefix and suffix; unused terms are skipped.
	fam.category_2 = None
	assert catalog.build_family_name(fam) == 'IPS-US_CTRL_Pilot Light_2D'
	name_format = [
		{'term': 'client_code', 'use': False, 'prefix': '', 'suffix': ''},
		{'term': 'description', 'use': True, 'prefix': '#', 'suffix': ' ('},
		{'term': 'category_1', 'use': True, 'prefix': '', 'suffix': ')'},
	]
	# The first term in the name has no prefix: it separates a term from the one before.
	assert catalog.build_family_name(fam, name_format) == 'Pilot Light (Control)'
	fam.client = None
	assert catalog.build_family_name(fam) == 'US_CTRL_Pilot Light_2D'
	fam.client = 'IPS'

	catalog.set_family_name_format(name_format)
	assert [part['term'] for part in catalog.family_name_format][:3] == ['client_code', 'description', 'category_1']
	assert len(catalog.family_name_format) == 8  # the other terms follow, unused
	with pytest.raises(ValueError, match='Unknown family name term'):
		catalog.set_family_name_format([{'term': 'nope'}])

	restored = Catalog.from_dict(json.loads(json.dumps(catalog.to_dict())))
	assert restored.family_name_format == catalog.family_name_format
	assert restored.codes == catalog.codes
	restored_fam = restored.get_family('Old Name')
	assert (restored_fam.category_1, restored_fam.category_2) == ('Control', None)


def test_duplicate_schedule_copies_everything_under_a_new_name_and_guid():
	from revit_parameter_manager import Catalog
	catalog = Catalog()
	for name in ('Tag', 'Volts', 'Phase', 'Notes'):
		catalog.add_param(name, 'Text', header_text=name.upper())
	catalog.add_family('Fan A', ['Tag', 'Volts', 'Phase', 'Notes'])
	electrical = catalog.add_section('Electrical', ['Volts', 'Phase'], caption='ELEC')
	fan = catalog.add_schedule('Fan', family_names=['Fan A'], field_names=['Tag', 'Notes'])
	catalog.add_schedule('Pump')
	fan.apply_section(electrical)
	fan.header_text_overrides['Tag'] = 'MARK'
	fan.hidden_field_names.add('Notes')
	fan.add_header_group('INFO', ['Tag', 'Notes'])

	assert catalog.copy_name('Fan') == 'Fan Copy'
	copy = catalog.duplicate_schedule('Fan', ' Fan Copy ')
	assert [schedule.name for schedule in catalog.schedules] == ['Fan', 'Fan Copy', 'Pump']
	assert catalog.copy_name('Fan') == 'Fan Copy 2'
	assert copy.guid != fan.guid
	assert copy.catalog is catalog
	original, copied = fan.to_dict(), copy.to_dict()
	del original['name'], original['guid'], copied['name'], copied['guid']
	assert copied == original
	assert copy.status == fan.status

	# The copy is its own schedule: changing it leaves the original alone.
	copy.header_text_overrides['Tag'] = 'TAG'
	copy.hidden_field_names.discard('Notes')
	assert fan.header_text_overrides['Tag'] == 'MARK'
	assert 'Notes' in fan.hidden_field_names

	with pytest.raises(ValueError, match='already exists'):
		catalog.duplicate_schedule('Fan', 'Pump')
	with pytest.raises(ValueError, match='required'):
		catalog.duplicate_schedule('Fan', '  ')
	with pytest.raises(ValueError, match='not found'):
		catalog.duplicate_schedule('Nope', 'Other')


# --- formula loops ------------------------------------------------------------

def test_formula_issues_reports_a_loop(catalog):
	catalog.add_param('A', 'Length', formula='B * 2')
	catalog.add_param('B', 'Length', formula='C + 1')
	catalog.add_param('C', 'Length')

	assert catalog.formula_issues('A / 2', 'C') == ['Formulas go round in a loop: C → A → B → C.']
	assert catalog.formula_issues('B / 2', 'A') == []


def test_formula_issues_uses_the_familys_own_formulas(catalog):
	catalog.add_param('A', 'Length')
	catalog.add_param('B', 'Length')
	fam = catalog.add_family('F', ['A', 'B'])
	fam.override_param('B', formula='A * 2')

	assert catalog.formula_issues('B', 'A') == []
	assert catalog.formula_issues('B', 'A', families=[fam]) == [
		"Formulas go round in a loop: A → B → A in family 'F'."]


def test_family_validation_reports_a_loop(catalog):
	catalog.add_param('A', 'Length', formula='B')
	catalog.add_param('B', 'Length')
	fam = catalog.add_family('F', ['A', 'B'])
	fam.override_param('B', formula='A + 1')

	fam.validate()

	assert fam.status == 'Error'
	assert 'Formulas go round in a loop: A → B → A.' in fam.validation_message


# --- Linker ID ----------------------------------------------------------------

def test_linker_roles_prefixes_and_tag_sets_come_from_families_and_sections(linker_catalog):
	from revit_parameter_manager import LINKER_PARAMETER, linker_role_text
	catalog = linker_catalog

	assert catalog.linker_tag_parameter_names() == ['Seq', 'TAG', 'Space Name']
	families = catalog.linker_families()
	assert families == {
		'AHU 2D': {'role': 'primary', 'prefix': 'AHU', 'tag_parameters': ['Seq', 'TAG'], 'set': False},
		# Not a Detail Item, so linked, though it has CFM.
		'AHU 3D': {'role': 'linked', 'prefix': 'AHU', 'tag_parameters': ['Seq', 'TAG'], 'set': False},
		'Space 2D': {'role': 'primary', 'prefix': 'SPACE', 'tag_parameters': ['Space Name'], 'set': False},
		'Odd 2D': {'role': 'primary', 'prefix': 'ITEM', 'tag_parameters': [], 'set': False},  # no codes at all
		# A Detail Item with its own data, set to Linked by hand.
		'PFD Distribution 2D': {'role': 'linked', 'prefix': 'EQUIP', 'tag_parameters': ['TAG'], 'set': True},
	}
	assert [linker_role_text(families.get(name)) for name in ('AHU 2D', 'AHU 3D', 'PFD Distribution 2D', 'Plain')] == [
		'Primary (AHU)', 'Linked', 'Linked (Set)', '']

	# A Detail Item with nothing but tag values is a linked copy; unmarking the tag set makes its
	# values design data, so it becomes a primary.
	catalog.add_family('AHU Copy 2D', [LINKER_PARAMETER, 'TAG', 'Seq'], category='Detail Item',
					   category_1='Equipment', category_2='Air Handling Unit')
	assert catalog.linker_families()['AHU Copy 2D']['role'] == 'linked'
	catalog.update_section(catalog.get_section('Equipment Tag'), linker_tag_set=False)
	assert catalog.get_section('Equipment Tag').linker_tag_set is False
	assert catalog.linker_families()['AHU Copy 2D']['role'] == 'primary'

	# A role set by hand wins, and round-trips; Auto isn't stored.
	catalog.get_family('AHU 3D').linker_role = 'primary'
	assert catalog.linker_families()['AHU 3D']['role'] == 'primary'
	assert Catalog.from_dict(catalog.to_dict()).get_family('AHU 3D').linker_role == 'primary'
	assert 'linker_role' not in catalog.get_family('AHU 2D').to_dict()


def test_linker_tag_set_round_trips_through_json_and_csv(linker_catalog, tmp_path):
	from ddm_tables import catalog_from_tables, read_database_csv, write_database_csv
	catalog = linker_catalog

	loaded, _ = Catalog.load(catalog.save(tmp_path / 'catalog.json'))
	assert {section.name: section.linker_tag_set for section in loaded.sections} == {
		'Equipment Tag': True, 'Space Tag': True, 'Airflow': False}
	assert Catalog.from_dict({**catalog.to_dict(), 'sections': [
		{key: value for key, value in section.to_dict().items() if key != 'linker_tag_set'}
		for section in catalog.sections]}).sections[0].linker_tag_set is False  # older files

	path = tmp_path / 'catalog.csv'
	write_database_csv(catalog, path)
	tables, header_groups = read_database_csv(path)
	from_csv, issues = catalog_from_tables(header_groups=header_groups, **tables)
	assert not issues
	assert from_csv.linker_families() == catalog.linker_families()
	assert from_csv.get_family('PFD Distribution 2D').linker_role == 'linked'


def test_a_data_type_change_assigns_a_new_guid_unless_kept():
	param = Param('Width', 'Text')
	guid = param.guid
	param.set_dtype('Number', keep_guid=True)
	assert (param.dtype, param.guid) == ('Number', guid)
	param.dtype = 'Text'
	assert param.guid != guid


def test_a_file_with_a_split_header_group_still_opens_and_flags_it():
	"""2026-12-14: a split group used to stop the whole database loading."""
	import json as _json
	catalog = Catalog()
	for name in ('A', 'B', 'C'):
		catalog.add_param(name, 'Text')
	schedule = catalog.add_schedule('S', field_names=['A', 'B', 'C'])
	schedule.add_header_group('AB', ['A', 'B'])
	data = _json.loads(_json.dumps(catalog.to_dict()))
	data['schedules'][0]['field_names'] = ['A', 'C', 'B']

	loaded = Catalog.from_dict(data).get_schedule('S')

	assert "Header group 'AB' isn't over side-by-side columns" in loaded.validation_message
	with pytest.raises(ValueError, match="split header group"):
		loaded.set_field_names(['B', 'C', 'A'])


def test_a_family_can_have_no_formula_whatever_the_default(scheduled):
	"""User, 2026-12-14: blank still means "use the default"; No Formula is the family's own choice."""
	from revit_parameter_manager import NO_FORMULA
	scheduled.get_param('Width').formula = 'Height * 2'
	scheduled.apply_override(('F1', None), 'Width', formula=NO_FORMULA)
	assert scheduled.get_family('F1').overrides['Width']['formula'] == ''
	assert not scheduled.resolved_value(('F1', None), 'Width', 'formula')
	assert scheduled.resolved_value(('F2', None), 'Width', 'formula') == 'Height * 2'
	loaded = Catalog.from_dict(json.loads(json.dumps(scheduled.to_dict())))
	assert not loaded.resolved_value(('F1', None), 'Width', 'formula')
	scheduled.apply_override(('F1', None), 'Width', formula=None)  # cleared: the default again
	assert scheduled.resolved_value(('F1', None), 'Width', 'formula') == 'Height * 2'


def test_no_formula_survives_the_csv(scheduled, tmp_path):
	from ddm_tables import catalog_from_tables, read_database_csv, write_database_csv
	from revit_parameter_manager import NO_FORMULA
	scheduled.get_param('Width').formula = 'Height * 2'
	scheduled.apply_override(('F1', None), 'Width', formula=NO_FORMULA)
	path = tmp_path / 'db.csv'
	write_database_csv(scheduled, path)
	tables, header_groups = read_database_csv(path)
	loaded, issues = catalog_from_tables(header_groups=header_groups, **tables)
	assert loaded.get_family('F1').overrides['Width']['formula'] == ''
	assert loaded.resolved_value(('F2', None), 'Width', 'formula') == 'Height * 2'


# --- Filter (2026-12-22) ------------------------------------------------------

def test_filters_round_trip_and_follow_renames_and_removals(scheduled, tmp_path):
	from ddm_tables import catalog_from_tables, read_database_csv, write_database_csv
	schedule = scheduled.schedules[0]
	names = [param.name for param in schedule.params]
	assert schedule.filters_dict() == {'filters': [], 'filter_by_sheet': False}
	assert 'filters' not in schedule.to_dict() and 'filter_by_sheet' not in schedule.to_dict()
	# The Filter tab's words are accepted; the condition is kept as Revit's ScheduleFilterType name.
	schedule.set_filters(
		[{'parameter': names[0], 'condition': 'equals', 'value': 'L1', 'kind': 'element'},
		 {'parameter': names[1], 'condition': 'HasValue', 'value': 'ignored'}],
		filter_by_sheet=True,
	)
	assert schedule.filters == [
		{'parameter': names[0], 'condition': 'Equal', 'value': 'L1', 'kind': 'element'},
		{'parameter': names[1], 'condition': 'HasValue', 'value': ''},
	]
	assert schedule.filters_summary() == '{} equals L1 And {} has a value; Filtered by Sheet'.format(*names[:2])

	restored = Catalog.from_dict(json.loads(json.dumps(scheduled.to_dict()))).schedules[0]
	assert restored.filters_dict() == schedule.filters_dict()
	assert scheduled.duplicate_schedule(schedule.name, 'Copy').filters_dict() == schedule.filters_dict()
	write_database_csv(scheduled, tmp_path / 'db.csv')
	tables, header_groups = read_database_csv(tmp_path / 'db.csv')
	loaded, issues = catalog_from_tables(header_groups=header_groups, **tables)
	assert not [issue for issue in issues if 'Filter' in issue]
	assert loaded.get_schedule(schedule.name).filters_dict() == schedule.filters_dict()

	scheduled.rename_param(names[0], 'Renamed', keep_guid=True)
	assert schedule.filters[0]['parameter'] == 'Renamed'
	schedule.remove_columns(['Renamed'])
	assert [rule['parameter'] for rule in schedule.filters] == [names[1]]
	scheduled.remove_param(names[1])
	assert schedule.filters == []


def test_filters_only_by_the_schedules_own_columns_and_at_most_eight_rules(scheduled):
	schedule = scheduled.schedules[0]
	names = [param.name for param in schedule.params]
	with pytest.raises(ValueError, match="Can't filter by 'Ghost'"):
		schedule.set_filters([{'parameter': 'Ghost'}])
	# The filter value's own rule is the first of Revit's eight.
	with pytest.raises(ValueError, match='at most 8 rules'):
		schedule.set_filters([{'parameter': names[0], 'condition': 'HasValue'}] * 8)
	schedule.set_filters([{'parameter': names[0], 'condition': 'HasValue'}] * 7)
	scheduled.add_combined_param('TAG', names[:2])
	schedule.add_columns(['TAG'])
	with pytest.raises(ValueError, match="Can't filter by 'TAG'"):
		schedule.set_filters([{'parameter': 'TAG', 'condition': 'HasValue'}])
	data = scheduled.to_dict()
	data['schedules'][0]['filters'] = [{'parameter': 'Ghost', 'condition': 'Equal', 'value': 'x'}]
	loaded = Catalog.from_dict(data).schedules[0]
	loaded.validate()
	assert loaded.status == 'Error' and "Filters by Ghost, which isn't a column" in loaded.validation_message


def test_filters_compare_by_meaning_not_spelling():
	from revit_parameter_manager import filter_conditions_for, normalized_filters
	assert normalized_filters([{'parameter': 'A', 'condition': 'Equal', 'value': '10.0', 'kind': 'number'}]) \
		== normalized_filters([{'parameter': 'A', 'condition': 'equals', 'value': '10'}])
	assert normalized_filters([{'parameter': 'A', 'condition': 'Equal', 'value': 'Yes'}]) \
		== normalized_filters([{'parameter': 'A', 'condition': 'Equal', 'value': '1'}])
	assert normalized_filters([], True) != normalized_filters([], False)
	assert filter_conditions_for('Yes/No') == ['Equal', 'NotEqual', 'HasValue', 'HasNoValue']
	assert 'Contains' in filter_conditions_for('Text') and 'Contains' not in filter_conditions_for('Length')
