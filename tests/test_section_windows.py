"""The Sections tab, its windows and the Schedule Builder's Add Section."""
import tkinter as tk

import pytest

import ddm_gui as gui_module
from ddm_gui import DDMGUI
from revit_schedule_macro_generator import embedded_schedule_data, generate_schedule_macro_source

ELECTRICAL = ['Volts', 'Phase', 'Hertz']


@pytest.fixture
def app(tmp_path, monkeypatch):
	monkeypatch.setattr(gui_module, 'DEFAULT_CHECKPOINT_PATH', tmp_path / 'missing' / 'database.ddm.json')
	root = tk.Tk()
	root.withdraw()
	gui = DDMGUI(root)
	catalog = gui.catalog
	for name in ELECTRICAL + ['Tag', 'Flow', 'Linker']:
		catalog.add_param(name, 'Text', header_text=name.upper())
	catalog.add_schedule('Fan', field_names=['Tag', 'Hertz', 'Volts'])
	catalog.add_schedule('Pump', field_names=['Tag', 'Volts'])
	catalog.add_schedule('Tank', field_names=['Tag'])
	yield gui
	root.destroy()


def columns(gui, name):
	return [param.name for param in gui.catalog.get_schedule(name).params]


def define(gui, picked, name='Electrical', caption='ELEC DATA', names=ELECTRICAL, section=None):
	window = gui.open_section_window(section)
	window.name_var.set(name)
	window.caption_var.set(caption)
	window.names[:] = names
	window.render_columns()
	for schedule_name, var in window.schedule_vars.items():
		var.set(schedule_name in picked)
	return window


def accept(preview, *schedules):
	for row, var in preview.accepted_vars:
		var.set(row.schedule.name in schedules)
	preview.apply()


def test_the_sections_tab_lists_sections(app):
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	app.catalog.get_schedule('Fan').apply_section(section)
	app.validate_all()
	tree = app.section_tree
	assert app.notebook.tab(app.sections_tab, 'text') == 'Schedule Sections'
	values = tree.item(tree.get_children()[0], 'values')
	assert list(values) == ['Electrical', 'ELEC DATA', '', '3', '1']


def test_preview_changes_nothing_until_applied_and_only_accepted_schedules_change(app):
	window = define(app, {'Fan', 'Pump'})
	preview = window.preview()
	assert app.catalog.get_section('Electrical') is None
	assert columns(app, 'Fan') == ['Tag', 'Hertz', 'Volts']
	assert [row.schedule.name for row, _var in preview.accepted_vars] == ['Fan', 'Pump']

	accept(preview, 'Fan')
	section = app.catalog.get_section('Electrical')
	assert columns(app, 'Fan') == ['Tag', 'Volts', 'Phase', 'Hertz'], 'a section comes whole'
	assert 'Phase' in app.catalog.get_schedule('Fan').hidden_field_names, "what it didn't have starts hidden"
	assert columns(app, 'Pump') == ['Tag', 'Volts']
	assert app.catalog.schedules_using(section) == [app.catalog.get_schedule('Fan')]
	assert app.catalog.get_schedule('Fan').section_uses[0]['excluded'] == []
	assert not window.winfo_exists()


def test_adding_every_column_when_asked(app):
	window = define(app, {'Pump'})
	window.only_existing_var.set(False)
	accept(window.preview(), 'Pump')
	assert columns(app, 'Pump') == ['Tag'] + ELECTRICAL
	assert not app.catalog.get_schedule('Pump').hidden_field_names, 'unticked: shown, as the section has them'


def test_a_schedule_with_none_of_the_columns_gets_them_all(app):
	window = define(app, {'Tank'})
	accept(window.preview(), 'Tank')
	assert columns(app, 'Tank') == ['Tag'] + ELECTRICAL


def test_a_section_with_no_schedules_saves_without_a_preview(app):
	window = define(app, set())
	assert window.preview() is None
	assert app.catalog.get_section('Electrical') is not None
	assert not window.winfo_exists()


def test_bad_definitions_are_refused_with_a_message(app, monkeypatch):
	warnings = []
	monkeypatch.setattr(gui_module.messagebox, 'showwarning', lambda _title, text, **_kw: warnings.append(text))
	window = define(app, set(), names=[])
	assert window.preview() is None
	assert 'at least one' in warnings[-1]
	assert window.winfo_exists()


def test_clearing_a_swapped_local_header_from_the_preview(app):
	schedule = app.catalog.get_schedule('Fan')
	schedule.override_header_text('Hertz', 'PHASE')
	schedule.override_header_text('Volts', 'VOLTAGE')
	window = define(app, {'Fan'})
	preview = window.preview()
	assert [name for _row, name, _var in preview.header_vars] == ['Volts', 'Hertz']
	next(var for _row, name, var in preview.header_vars if name == 'Hertz').set(True)
	accept(preview, 'Fan')
	assert 'Hertz' not in schedule.header_text_overrides
	assert schedule.header_text_overrides['Volts'] == 'VOLTAGE'


def test_editing_a_section_previews_its_schedules_and_unaccepted_ones_stop_using_it(app):
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan, pump = app.catalog.get_schedule('Fan'), app.catalog.get_schedule('Pump')
	fan.apply_section(section)
	pump.apply_section(section)
	window = define(app, {'Fan', 'Pump'}, section=section, names=['Volts', 'Phase'])
	preview = window.preview()
	assert all(row.kind == 'update' for row, _var in preview.accepted_vars)
	accept(preview, 'Fan')
	assert section.parameter_names == ['Volts', 'Phase']
	assert columns(app, 'Fan') == ['Tag', 'Volts', 'Phase']
	assert columns(app, 'Pump') == ['Tag'] + ELECTRICAL
	assert app.catalog.schedules_using(section) == [fan]


def test_unticking_a_schedule_stops_it_using_the_section_and_keeps_its_columns(app):
	section = app.catalog.add_section('Electrical', ELECTRICAL)
	fan = app.catalog.get_schedule('Fan')
	fan.apply_section(section)
	window = define(app, set(), section=section, caption='')
	preview = window.preview()
	assert [row.kind for row, _var in preview.accepted_vars] == ['stop']
	preview.apply()
	assert fan.section_uses == []
	assert columns(app, 'Fan') == ['Tag'] + ELECTRICAL


def test_a_schedule_with_nothing_to_change_stays_linked_without_a_row(app):
	section = app.catalog.add_section('Electrical', ELECTRICAL)
	fan = app.catalog.get_schedule('Fan')
	fan.apply_section(section)
	window = define(app, {'Fan', 'Pump'}, section=section, caption='')
	preview = window.preview()
	assert [row.schedule.name for row, _var in preview.accepted_vars] == ['Pump']
	preview.apply()
	assert app.catalog.schedules_using(section) == [fan, app.catalog.get_schedule('Pump')]


def test_a_schedule_it_cant_be_added_to_is_listed_not_offered(app):
	other = app.catalog.add_section('Other', ['Volts'])
	app.catalog.get_schedule('Pump').apply_section(other)
	window = define(app, {'Pump', 'Fan'})
	preview = window.preview()
	assert [row.schedule.name for row, _var in preview.accepted_vars] == ['Fan']
	assert 'Pump' in preview.problems[0]


def test_reordering_hiding_and_deleting_in_the_section_window(app, monkeypatch):
	monkeypatch.setattr(gui_module.messagebox, 'askyesno', lambda *_args, **_kw: True)
	section = app.catalog.add_section('Electrical', ELECTRICAL)
	fan = app.catalog.get_schedule('Fan')
	fan.apply_section(section)
	window = app.open_section_window(section)
	window.select(['Hertz'])
	window.move(-1)
	assert window.names == ['Volts', 'Hertz', 'Phase']
	window.toggle_hidden()
	assert window.hidden == {'Hertz'}
	window.delete()
	assert app.catalog.sections == []
	assert fan.section_uses == []


def test_add_parameters_offers_only_those_not_in_the_section(app):
	window = define(app, set(), names=['Volts'])
	picker = window.add_parameters()
	assert 'Volts' not in picker.listbox.get(0, 'end')
	assert 'Phase' in picker.listbox.get(0, 'end')
	picker.destroy()


def test_schedule_builder_adds_a_section(app):
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	tank = app.catalog.get_schedule('Tank')
	calls = []
	bar = app._build_schedule_edit_buttons(app.root, tank, lambda: None, lambda: calls.append(True))
	picker = bar.add_section()
	assert list(picker.listbox.get(0, 'end')) == ['Electrical']
	picker.listbox.selection_set(0)
	picker.add()
	preview = app.root.preview_window
	assert columns(app, 'Tank') == ['Tag']
	preview.apply()
	assert columns(app, 'Tank') == ['Tag'] + ELECTRICAL
	assert calls == [True]
	assert app.catalog.schedules_using(section) == [tank]


def test_schedule_builder_says_which_sections_are_used_and_explains_a_refused_column(app, monkeypatch):
	warnings = []
	monkeypatch.setattr(gui_module.messagebox, 'showwarning', lambda _title, text, **_kw: warnings.append(text))
	section = app.catalog.add_section('Electrical', ELECTRICAL)
	tank = app.catalog.get_schedule('Tank')
	tank.apply_section(section)

	class Table:
		@staticmethod
		def get_selected_parameter_names():
			return ['Volts']

	bar = app._build_schedule_edit_buttons(app.root, tank, Table, lambda: None)
	labels = [child.cget('text') for child in bar.winfo_children() if child.winfo_class() == 'TLabel']
	assert labels == ['Sections: 1 (named in the Section row)']
	picker = bar.add_parameters()
	picker.search_var.set('Flow')
	picker.listbox.selection_set(0)
	picker.add()
	assert 'Section' in warnings[-1]
	assert 'Flow' not in columns(app, 'Tank')


def test_sections_reach_the_macro_and_a_database_without_them_is_unchanged(app):
	catalog = app.catalog
	before = generate_schedule_macro_source(catalog)
	section = catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA', hidden_parameter_names=['Hertz'])
	assert generate_schedule_macro_source(catalog) == before, 'defining a section changes nothing yet'
	tank = catalog.get_schedule('Tank')
	tank.apply_section(section)
	source = generate_schedule_macro_source(catalog)
	assert source != before
	assert 'ELEC DATA' in source

	# The macro only sees ordinary columns, so a hand-made equal schedule generates the same code.
	catalog.remove_section('Electrical')
	assert generate_schedule_macro_source(catalog) == source


# --- sections that include sections ---------------------------------------

@pytest.fixture
def hierarchy(app):
	electrical = app.catalog.add_section('Electrical Data', ELECTRICAL, caption='ELEC DATA')
	motor = app.catalog.add_section('Electric Motor', ['Flow', {'section': electrical.guid}], caption='MOTOR DATA')
	return electrical, motor


def test_the_tab_and_window_show_an_included_section_as_one_row(app, hierarchy):
	electrical, motor = hierarchy
	app.validate_all()
	tree = app.section_tree
	row = next(item for item in tree.get_children() if tree.item(item, 'values')[0] == 'Electric Motor')
	assert list(tree.item(row, 'values')) == ['Electric Motor', 'MOTOR DATA', 'Electrical Data', '4', '0']
	window = app.open_section_window(motor)
	table = window.table()
	assert table.parameter_names == ['Flow'] + ELECTRICAL
	included_from = table.rows[0]
	assert included_from['label'] == 'Included From'
	assert [cell['text'] for cell in included_from['cells']] == [''] + ['Electrical Data'] * 3
	# The outermost caption wins, as in a schedule using it.
	assert [group['caption'] for group in table.groups] == ['MOTOR DATA']
	window.select(['Phase'])
	window.move(-1)
	assert window.names == [{'section': electrical.guid}, 'Flow'], 'an included section moves as one'


def test_a_new_section_can_include_another_from_the_window(app, hierarchy):
	_electrical, motor = hierarchy
	window = define(app, {'Tank'}, name='Pump', caption='', names=['Linker'])
	picker = window.add_section()
	assert 'Electric Motor' in picker.listbox.get(0, 'end')
	picker.listbox.selection_set(list(picker.listbox.get(0, 'end')).index('Electric Motor'))
	picker.add()
	assert window.names == ['Linker', {'section': motor.guid}]
	window.only_existing_var.set(False)
	accept(window.preview(), 'Tank')
	section = app.catalog.get_section('Pump')
	assert section.parameter_names == ['Linker', 'Flow'] + ELECTRICAL
	assert columns(app, 'Tank') == ['Tag', 'Linker', 'Flow'] + ELECTRICAL
	assert {group['caption'] for group in app.catalog.get_schedule('Tank').header_groups} == {'MOTOR DATA'}


def test_the_picker_wont_offer_a_section_that_would_make_a_loop(app, hierarchy):
	electrical, _motor = hierarchy
	picker = app.open_section_window(electrical).add_section()
	assert 'Electric Motor' not in picker.listbox.get(0, 'end')
	assert 'Electrical Data' not in picker.listbox.get(0, 'end')


def test_editing_an_included_section_previews_the_schedules_above_it(app, hierarchy):
	electrical, motor = hierarchy
	tank = app.catalog.get_schedule('Tank')
	tank.apply_section(motor)
	window = app.open_section_window(electrical)
	assert window.schedule_vars['Tank'].get()
	window.names[:] = ['Volts', 'Hertz']
	preview = window.preview()
	assert [(row.schedule.name, row.kind, row.through) for row, _var in preview.accepted_vars] == [('Tank', 'update', True)]
	assert columns(app, 'Tank') == ['Tag', 'Flow'] + ELECTRICAL, 'nothing yet'
	preview.apply()
	assert columns(app, 'Tank') == ['Tag', 'Flow', 'Volts', 'Hertz']
	assert motor.parameter_names == ['Flow', 'Volts', 'Hertz']


def test_not_accepting_an_edit_stops_the_schedule_using_the_top_section(app, hierarchy):
	electrical, motor = hierarchy
	tank = app.catalog.get_schedule('Tank')
	tank.apply_section(motor)
	window = app.open_section_window(electrical)
	window.names[:] = ['Volts']
	accept(window.preview())
	assert tank.section_uses == []
	assert columns(app, 'Tank') == ['Tag', 'Flow'] + ELECTRICAL
	assert electrical.parameter_names == ['Volts']


def test_adding_a_section_can_take_over_one_inside_it_from_the_builder(app, hierarchy):
	electrical, motor = hierarchy
	tank = app.catalog.get_schedule('Tank')
	tank.apply_section(electrical)
	bar = app._build_schedule_edit_buttons(app.root, tank, lambda: None, lambda: None)
	picker = bar.add_section()
	assert list(picker.listbox.get(0, 'end')) == ['Electric Motor']
	picker.listbox.selection_set(0)
	picker.add()
	app.root.preview_window.apply()
	assert [use['section_guid'] for use in tank.section_uses] == [motor.guid]
	assert [group['caption'] for group in tank.header_groups] == ['MOTOR DATA']


# --- header groups in the section window -----------------------------------


def test_the_section_window_looks_like_the_schedule_builder(app):
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA', hidden_parameter_names=['Hertz'])
	window = app.open_section_window(section)
	table = window.table()
	assert table.header_label == 'Section'
	assert table.header_texts == {'Volts': 'VOLTS', 'Phase': 'PHASE', 'Hertz': 'HERTZ'}
	assert table.hidden_names == {'Hertz'}
	labels = [row['label'] for row in table.rows]
	assert labels[:5] == ['Included From', 'Name', 'Data Type', 'Default Header', 'Default Column Width (in)']
	# The Parameter rows edit the parameters themselves, as in the Schedule Builder (user, 2026-12-11).
	assert not any(cell['editable'] for cell in table.rows[0]['cells'])
	assert all(cell['editable'] for cell in table.rows[1]['cells'])
	# Data Type is for information only, in gray (user, 2026-12-14).
	data_type = table.rows[2]
	assert [cell['text'] for cell in data_type['cells']] == ['Text', 'Text', 'Text']
	assert not any(cell['editable'] for cell in data_type['cells'])
	assert all(cell['state'] == 'inherited' for cell in data_type['cells'])
	assert table.wrap_body
	table.on_hidden_toggle('Volts')
	assert window.hidden == {'Hertz', 'Volts'}


def test_grouping_headers_in_a_section_reaches_its_schedules(app):
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan = app.catalog.get_schedule('Fan')
	fan.apply_section(section, excluded=[])
	window = app.open_section_window(section)
	window.select(['Phase', 'Hertz'])
	window.group_selected('POWER')
	assert window.header_groups == [{'caption': 'POWER', 'parameter_names': ['Phase', 'Hertz']}]
	assert [group['caption'] for group in window.table().groups] == ['ELEC DATA', 'POWER']
	accept(window.preview(), 'Fan')
	assert section.header_groups == [{'caption': 'POWER', 'parameter_names': ['Phase', 'Hertz']}]
	groups = {group['caption']: group['parameter_names'] for group in fan.header_groups}
	assert groups == {'ELEC DATA': ELECTRICAL, 'POWER': ['Phase', 'Hertz']}
	macro_specs = embedded_schedule_data(generate_schedule_macro_source(app.catalog))['schedules']
	fan_spec = next(spec for spec in macro_specs if spec['name'] == 'Fan')
	assert {'caption': 'POWER', 'parameters': ['Phase', 'Hertz']} in fan_spec['header_groups']


def test_ungrouping_takes_the_innermost_group_and_grouping_everything_sets_the_caption(app):
	section = app.catalog.add_section(
		'Electrical', ELECTRICAL, caption='ELEC DATA',
		header_groups=[{'caption': 'POWER', 'parameter_names': ['Phase', 'Hertz']}],
	)
	window = app.open_section_window(section)
	window.select(['Hertz'])
	window.ungroup_selected()
	assert window.header_groups == []
	window.select(['Hertz'])
	window.ungroup_selected()
	assert window.caption_var.get() == ''
	window.select(ELECTRICAL)
	window.group_selected('ELECTRICAL')
	assert window.caption_var.get() == 'ELECTRICAL' and window.header_groups == []


def test_a_header_group_must_nest_or_stay_apart(app, monkeypatch):
	warnings = []
	monkeypatch.setattr(gui_module.messagebox, 'showwarning', lambda _title, text, **_kw: warnings.append(text))
	section = app.catalog.add_section(
		'Electrical', ELECTRICAL, header_groups=[{'caption': 'A', 'parameter_names': ['Volts', 'Phase']}],
	)
	window = app.open_section_window(section)
	window.select(['Phase', 'Hertz'])
	window.group_selected('B')
	assert 'overlap' in warnings[-1]
	assert [group['caption'] for group in window.header_groups] == ['A']
	window.select(['Volts', 'Phase'])
	window.group_selected('C')
	assert 'same columns' in warnings[-1]


def test_header_groups_survive_saving_renames_and_removals(app, tmp_path):
	catalog = app.catalog
	section = catalog.add_section(
		'Electrical', ELECTRICAL, caption='ELEC DATA',
		header_groups=[{'caption': 'POWER', 'parameter_names': ['Phase', 'Hertz']}],
	)
	loaded, _extra = type(catalog).load(catalog.save(tmp_path / 'db.ddm.json'))
	assert loaded.get_section('Electrical').header_groups == section.header_groups
	from ddm_tables import catalog_from_tables, read_database_csv, write_database_csv
	write_database_csv(catalog, tmp_path / 'db.csv')
	tables, header_groups = read_database_csv(tmp_path / 'db.csv')
	from_csv, issues = catalog_from_tables(header_groups=header_groups, **tables)
	assert issues == [] and from_csv.get_section('Electrical').header_groups == section.header_groups
	catalog.rename_param('Phase', 'Phases')
	assert section.header_groups[0]['parameter_names'] == ['Phases', 'Hertz']
	catalog.remove_param('Hertz')
	assert section.header_groups[0]['parameter_names'] == ['Phases']
	catalog.remove_param('Phases')
	assert section.header_groups == []


def test_deleting_an_included_section_keeps_its_header_groups(app, hierarchy):
	electrical, _motor = hierarchy
	pump = app.catalog.add_section('Pump', ['Linker', {'section': electrical.guid}])
	app.catalog.remove_section('Electrical Data')
	assert pump.bands() == [('ELEC DATA', ELECTRICAL)]


def test_start_from_schedule_copies_its_columns_hidden_columns_and_header_groups(app):
	fan = app.catalog.get_schedule('Fan')  # Tag, Hertz, Volts
	fan.add_header_group('POWER', ['Hertz', 'Volts'])
	fan.hidden_field_names.add('Hertz')
	window = app.open_section_window(None)
	window.names[:] = ['Phase']  # already there: kept, and not added twice

	window.use_schedule(['Fan'])

	assert window.names == ['Phase', 'Tag', 'Hertz', 'Volts']
	assert window.hidden == {'Hertz'}
	assert window.header_groups == [{'caption': 'POWER', 'parameter_names': ['Hertz', 'Volts']}]
	assert window.schedule_vars['Fan'].get() is True
	assert window.schedule_vars['Pump'].get() is False
	assert window.table().get_selected_parameter_names() == ['Tag', 'Hertz', 'Volts']

	# Picking another adds only what's new; a group over all its columns on an empty section is the caption.
	app.catalog.get_schedule('Pump').add_header_group('PUMP DATA', ['Tag', 'Volts'])
	window.use_schedule(['Pump'])
	assert window.names == ['Phase', 'Tag', 'Hertz', 'Volts']  # Pump's columns were all there
	other = app.open_section_window(None)
	other.use_schedule(['Pump'])
	assert other.names == ['Tag', 'Volts']
	assert other.caption_var.get() == 'PUMP DATA' and other.header_groups == []

	# Saving makes a normal section.
	window.name_var.set('Fan Start')
	window.schedule_vars['Fan'].set(False)
	window.schedule_vars['Pump'].set(False)  # ticked by picking it; no schedules, so it saves at once
	window.preview()
	assert app.catalog.get_section('Fan Start').parameter_names == ['Phase', 'Tag', 'Hertz', 'Volts']


def test_the_linker_switch_hides_it_in_the_app(tmp_path, monkeypatch):
	from config.app_paths import FEATURES
	monkeypatch.setitem(FEATURES, 'linker', False)  # as the app starts
	monkeypatch.setattr(gui_module, 'DEFAULT_CHECKPOINT_PATH', tmp_path / 'missing' / 'database.ddm.json')
	root = tk.Tk()
	root.withdraw()
	app = DDMGUI(root)

	assert 'linker_role' not in app._get_table_columns('families')
	assert 'linker_role' not in app.family_tree['columns']
	window = app.open_section_window(None)

	def texts(widget):
		found = [str(widget.cget('text'))] if 'text' in widget.keys() else []
		for child in widget.winfo_children():
			found += texts(child)
		return found

	assert not any(text.startswith('Linker Tag Set') for text in texts(window))
	root.destroy()


def test_linker_tag_set_checkbox_saves_and_sets_linker_roles_on_the_families_tab(app):
	from revit_parameter_manager import LINKER_PARAMETER
	catalog = app.catalog
	catalog.add_param(LINKER_PARAMETER, 'Text')
	catalog.set_code('category_2', 'Pump', 'PUMP')
	catalog.add_family('Pump 2D', [LINKER_PARAMETER, 'Tag', 'Flow'], category='Detail Item', category_2='Pump')
	catalog.add_family('Pump Copy 2D', [LINKER_PARAMETER, 'Tag'], category='Detail Item', category_2='Pump')

	def roles():
		app.validate_all()
		tree = app.family_tree
		names = app._get_table_columns('families')
		return {
			tree.item(item, 'values')[names.index('name')]: tree.item(item, 'values')[names.index('linker_role')]
			for item in tree.get_children()
			if tree.item(item, 'values')[names.index('name')].startswith('Pump ')
		}

	# With no tag set, Tag is design data, so both are primaries.
	assert roles() == {'Pump 2D': 'Primary (PUMP)', 'Pump Copy 2D': 'Primary (PUMP)'}

	window = define(app, set(), name='Equipment Tag', caption='', names=['Tag'])
	assert window.linker_var.get() is False
	window.linker_var.set(True)
	window.preview()  # no schedules use it, so it saves at once
	section = catalog.get_section('Equipment Tag')
	assert section.linker_tag_set is True
	assert roles() == {'Pump 2D': 'Primary (PUMP)', 'Pump Copy 2D': 'Linked'}

	# The column sets a role by hand (Auto works it out again), e.g. for a generic distribution box.
	row = catalog.families.index(catalog.get_family('Pump 2D'))
	app._apply_cell_value('families', row, 'linker_role', 'Linked')
	assert catalog.get_family('Pump 2D').linker_role == 'linked'
	assert roles()['Pump 2D'] == 'Linked (Set)'
	app._apply_cell_value('families', row, 'linker_role', 'Auto')
	assert catalog.get_family('Pump 2D').linker_role is None
	assert app._dropdown_values('linker_role') == ['Auto', 'Primary', 'Linked']
	with pytest.raises(ValueError, match='Auto, Primary or Linked'):
		app._apply_cell_value('families', row, 'linker_role', 'Sometimes')

	window = app.open_section_window(section)
	assert window.linker_var.get() is True
	window.linker_var.set(False)
	window.preview()
	assert section.linker_tag_set is False
	assert roles()['Pump Copy 2D'] == 'Primary (PUMP)'


def test_the_section_window_edits_the_sections_headers(app):
	# One click on a header edits the section's header (user, 2026-12-11); blank goes back to the parameter's.
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan = app.catalog.get_schedule('Fan')
	fan.apply_section(section)
	window = app.open_section_window(section)
	window.edit_header('Volts')
	entry, finish = window.table()._cell_editor
	assert entry.placeholder == 'VOLTS'
	entry.insert(0, 'V')
	finish(True)
	assert window.headers == {'Volts': 'V'}
	assert window.table().header_texts['Volts'] == 'V'
	preview = window.preview()
	accept(preview, 'Fan')
	assert section.own_header_texts == {'Volts': 'V'}
	assert fan.header_text_overrides == {'Volts': 'V'}


def test_clearing_a_header_in_the_builder_goes_back_to_the_sections(app):
	from types import SimpleNamespace
	from ddm_override_table import OverrideTable
	section = app.catalog.add_section('Electrical', ELECTRICAL, header_texts={'Volts': 'V'})
	fan = app.catalog.get_schedule('Fan')
	fan.apply_section(section)
	fan.override_param('Volts', header_text='VOLTAGE')
	app._open_detail_window('schedule', 'Fan')
	app.root.update()
	popup = next(w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel) and 'Fan' in w.title())
	stack = [popup]
	while stack:
		widget = stack.pop()
		if isinstance(widget, OverrideTable):
			table = widget
			break
		stack.extend(widget.winfo_children())
	index = table.parameter_names.index('Volts')
	click = SimpleNamespace(x=table.column_offsets[index] + 5, y=table.header_top + 10, state=0)
	table._on_mouse_down(click)
	table._on_mouse_up(click)
	app.root.update()
	entry, finish = table._cell_editor
	assert entry.placeholder == 'V'
	entry.delete(0, tk.END)
	finish(True)
	assert fan.header_text_overrides == {'Volts': 'V'}
	assert table.header_texts['Volts'] == 'V'


def open_builder_table(app, name):
	from ddm_override_table import OverrideTable
	app._open_detail_window('schedule', name)
	app.root.update()
	popup = next(w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel) and name in w.title())
	stack = [popup]
	while stack:
		widget = stack.pop()
		if isinstance(widget, OverrideTable):
			return popup, widget
		stack.extend(widget.winfo_children())


def click_header(app, table, name):
	from types import SimpleNamespace
	index = table.parameter_names.index(name)
	click = SimpleNamespace(x=table.column_offsets[index] + 5, y=table.header_top + 10, state=0)
	table._on_mouse_down(click)
	table._on_mouse_up(click)
	app.root.update()
	return table._cell_editor


def test_a_builder_header_edit_on_a_section_column_asks_schedule_or_section(app, monkeypatch):
	# User, 2026-12-11: a Builder edit to a section's columns asks whether it's for this schedule only.
	section = app.catalog.add_section('Electrical', ELECTRICAL)
	fan, pump = app.catalog.get_schedule('Fan'), app.catalog.get_schedule('Pump')
	fan.apply_section(section)
	pump.apply_section(section)
	asked = []
	answer = {'value': 'schedule'}
	monkeypatch.setattr(app, '_ask_section_scope', lambda *args, **kw: asked.append(args[3].name) or answer['value'])
	_popup, table = open_builder_table(app, 'Fan')
	entry, finish = click_header(app, table, 'Volts')
	entry.insert(0, 'V')
	finish(True)
	assert asked == ['Electrical']
	assert fan.header_text_overrides == {'Volts': 'V'} and pump.header_text_overrides == {}
	answer['value'] = 'section'
	entry, finish = click_header(app, table, 'Volts')
	entry.delete(0, tk.END)
	entry.insert(0, 'VOLTAGE')
	finish(True)
	assert section.own_header_texts == {'Volts': 'VOLTAGE'}
	assert fan.header_text_overrides == {'Volts': 'VOLTAGE'} and pump.header_text_overrides == {'Volts': 'VOLTAGE'}
	answer['value'] = None  # cancel changes nothing
	entry, finish = click_header(app, table, 'Volts')
	entry.delete(0, tk.END)
	entry.insert(0, 'X')
	finish(True)
	assert fan.header_text_overrides == {'Volts': 'VOLTAGE'}


def test_a_builder_move_inside_a_section_offers_to_reorder_the_section(app, monkeypatch):
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan, pump = app.catalog.get_schedule('Fan'), app.catalog.get_schedule('Pump')
	fan.apply_section(section)
	pump.apply_section(section)
	asked = []
	monkeypatch.setattr(app, '_ask_move_in_section', lambda *args, **kw: asked.append(args) or 'inside')
	from types import SimpleNamespace
	table = SimpleNamespace(get_selected_parameter_names=lambda: ['Hertz'], get_selected_family_names=lambda: [])
	changed = []
	bar = app._build_schedule_edit_buttons(app.root, fan, lambda: table, lambda *args: changed.append(args))
	bar.move(-1)
	assert asked and changed == [(['Hertz'],)]
	# Fan hides Phase (it didn't have it), so Hertz moves past the next column Fan shows: Volts.
	assert 'Phase' in fan.hidden_field_names
	assert section.members == ['Hertz', 'Volts', 'Phase']
	assert columns(app, 'Pump')[-3:] == ['Hertz', 'Volts', 'Phase']


def test_removing_a_section_column_in_the_builder_hides_it_or_takes_it_out_of_the_section(app, monkeypatch):
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan, pump = app.catalog.get_schedule('Fan'), app.catalog.get_schedule('Pump')
	fan.apply_section(section)
	pump.apply_section(section)
	monkeypatch.setattr(gui_module.messagebox, 'askyesno', lambda *a, **k: True)
	from types import SimpleNamespace
	answers = iter(['hide', 'section'])

	def fake_wait(self, window=None):
		target = window or self
		target.choose(next(answers))

	monkeypatch.setattr(tk.Misc, 'wait_window', fake_wait)
	table = SimpleNamespace(get_selected_parameter_names=lambda: ['Volts'], get_selected_family_names=lambda: [])
	bar = app._build_schedule_edit_buttons(app.root, fan, lambda: table, lambda *args: None)
	bar.remove_parameters()
	assert 'Volts' in columns(app, 'Fan') and 'Volts' in fan.hidden_field_names
	assert 'Volts' not in pump.hidden_field_names
	bar.remove_parameters()
	assert 'Volts' not in section.members
	assert 'Volts' not in columns(app, 'Pump')


def test_a_builder_move_takes_the_whole_section_past_the_next_section(app, monkeypatch):
	electrical = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan = app.catalog.get_schedule('Fan')
	fan.apply_section(electrical)
	before = columns(app, 'Fan')
	block = [name for name in before if name in ELECTRICAL]
	other = before[:before.index(block[0])]
	assert other, 'the test needs a column left of the section'
	sizing = app.catalog.add_section('Sizing', [other[-1]])
	fan.apply_section(sizing)
	assert [s.name for s, _names in fan.section_blocks()] == ['Sizing', 'Electrical']
	from types import SimpleNamespace
	changed = []

	# The whole section selected moves past the whole neighbouring section, without asking.
	table = SimpleNamespace(get_selected_parameter_names=lambda: list(block), get_selected_family_names=lambda: [])
	bar = app._build_schedule_edit_buttons(app.root, fan, lambda: table, lambda *args: changed.append(args))
	bar.move(-1)
	assert [s.name for s, _names in fan.section_blocks()] == ['Electrical', 'Sizing']
	assert changed and set(changed[0][0]) == set(block)

	# Part of it, choosing Move Whole Section: the whole section moves back.
	monkeypatch.setattr(app, '_ask_move_in_section', lambda *args, **kw: 'whole')
	table = SimpleNamespace(get_selected_parameter_names=lambda: [block[0]], get_selected_family_names=lambda: [])
	bar = app._build_schedule_edit_buttons(app.root, fan, lambda: table, lambda *args: changed.append(args))
	bar.move(1)
	assert [s.name for s, _names in fan.section_blocks()] == ['Sizing', 'Electrical']
	assert electrical.members == list(ELECTRICAL)


def test_section_bands_show_each_section_over_its_columns(app):
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan = app.catalog.get_schedule('Fan')
	fan.apply_section(section)
	popup, table = open_builder_table(app, 'Fan')
	assert [band['name'] for band in table.section_bands] == ['Electrical']
	band = table.section_bands[0]
	assert band['parameter_names'] == [name for name in columns(app, 'Fan') if name in ELECTRICAL]
	assert 'Caption: ELEC DATA' in band['tooltip']
	assert table.section_row_height and table.header_top >= table.section_row_height + table.group_row_height
	table.select_section(band)
	assert table.get_selected_parameter_names() == band['parameter_names']


def test_nested_sections_show_one_row_per_level_in_the_builder_and_the_section_window(app):
	"""User, 2026-12-28: sections inside sections, shown like the Header Group Level rows."""
	electrical = app.catalog.add_section('Electrical', ['Volts', 'Phase'], caption='ELEC DATA')
	motor = app.catalog.add_section('Motor', ['Hertz', {'section': electrical.guid}])
	fan = app.catalog.get_schedule('Fan')
	fan.apply_section(motor)
	popup, table = open_builder_table(app, 'Fan')
	bands = {band['name']: band for band in table.section_bands}
	assert (bands['Motor']['level'], bands['Electrical']['level']) == (0, 1)
	assert bands['Motor']['top'] and not bands['Electrical']['top']
	assert bands['Electrical']['parameter_names'] == ['Volts', 'Phase']
	assert table.section_levels == 2 and table.section_row_height == 2 * table.section_lane_height
	# The header takes the innermost section's tint; a click on the lower row picks the inner section.
	index = table.parameter_names.index('Volts')
	assert table.section_of_index(index)[3]['name'] == 'Electrical'
	assert table.section_of_index(index, 0)[3]['name'] == 'Motor'

	window = app.open_section_window(motor)
	app.root.update()
	from ddm_override_table import OverrideTable
	stack, found = [window], None
	while stack and found is None:
		widget = stack.pop()
		found = widget if isinstance(widget, OverrideTable) else None
		stack.extend(widget.winfo_children())
	assert [(band['name'], band['level']) for band in found.section_bands] == [('Motor', 0), ('Electrical', 1)]
	window.destroy()


def test_create_new_in_the_builders_add_parameters_makes_a_parameter_and_adds_it(app, monkeypatch):
	"""User, 2026-12-28: Create New... in the Schedule Builder's Add Parameters opens Add Parameter."""
	monkeypatch.setattr(gui_module.messagebox, 'askyesnocancel', lambda *a, **k: True)
	from types import SimpleNamespace
	fan = app.catalog.get_schedule('Fan')
	table = SimpleNamespace(get_selected_parameter_names=lambda: ['Tag'], get_selected_family_names=lambda: [])
	bar = app._build_schedule_edit_buttons(app.root, fan, lambda: table, lambda *args: None)
	picker = bar.add_parameters()
	buttons = [w for w in picker.winfo_children()[-1].winfo_children() if w.winfo_class() == 'TButton']
	assert 'Create New...' in [str(w.cget('text')) for w in buttons]
	window = picker.create_new()
	window.name_var.set('Brand_New_Thing')
	window.save()
	assert app.catalog.get_param('Brand_New_Thing') is not None
	assert columns(app, 'Fan')[:2] == ['Tag', 'Brand_New_Thing'], 'added after the selected column'


def test_create_new_in_the_builders_add_families_makes_a_family_and_links_it(app):
	"""User, 2026-12-28: Create New... in the Schedule Builder's Add Families opens Add Family."""
	from types import SimpleNamespace
	fan = app.catalog.get_schedule('Fan')
	table = SimpleNamespace(get_selected_parameter_names=lambda: [], get_selected_family_names=lambda: [])
	bar = app._build_schedule_edit_buttons(app.root, fan, lambda: table, lambda *args: None)
	picker = bar.add_families()
	buttons = [w for w in picker.winfo_children()[-1].winfo_children() if w.winfo_class() == 'TButton']
	assert 'Create New...' in [str(w.cget('text')) for w in buttons]
	window = picker.create_new()
	window.name_var.set('Brand New Fan')
	fam = window.add()
	assert fam is not None and app.catalog.get_family('Brand New Fan') is fam
	assert fam in fan.fams


def test_a_builder_ungroup_of_a_section_group_offers_to_change_the_section(app, monkeypatch):
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan, pump = app.catalog.get_schedule('Fan'), app.catalog.get_schedule('Pump')
	fan.apply_section(section)
	pump.apply_section(section)
	monkeypatch.setattr(app, '_ask_section_scope', lambda *args, **kw: 'section')
	popup, table = open_builder_table(app, 'Fan')
	source, group = popup.section_group(fan.header_groups[0])
	assert source is section and group is None
	table.selected_indices = {table.parameter_names.index('Volts')}
	ungroup = next(w for w in all_widgets(popup) if w.winfo_class() == 'TButton' and w.cget('text') == 'Ungroup Selected Headers')
	ungroup.invoke()
	assert section.caption is None
	assert fan.header_groups == [] and pump.header_groups == []


def all_widgets(root):
	stack, found = [root], []
	while stack:
		widget = stack.pop()
		found.append(widget)
		stack.extend(widget.winfo_children())
	return found


def test_edit_parameter_instead_renames_by_the_name_builder_and_the_draft_follows(app, monkeypatch):
	"""User, 2026-12-28: Edit Parameter Instead... opens the Parameter Name Builder; the section window's draft
	takes the new name (it kept the old one before), with its hidden state and header."""
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA', hidden_parameter_names=['Phase'],
									  header_texts={'Phase': 'PH'})
	window = app.open_section_window(section)
	table = window.table()
	picked = {}
	monkeypatch.setattr(app, '_pick_names', lambda parent, title, choices, on_pick, *args, **kw: picked.update(
		other=kw.get('other_buttons')))
	name_row = next(index for index, row in enumerate(table.rows) if row.get('param_field') == 'name')
	window.edit_cell(name_row, table.parameter_names.index('Phase'))
	[(text, edit)] = picked['other']
	assert text == 'Edit Parameter Instead...'
	builder = edit()
	assert builder.title() == 'Parameter Name Builder'
	builder.name_var.set('Phases')
	monkeypatch.setattr(app, '_confirm_param_rename', lambda old, new: True)
	builder.save()
	app.root.update()
	assert app.catalog.get_param('Phases') is not None
	assert window.names == ['Volts', 'Phases', 'Hertz']
	assert window.hidden == {'Phases'} and window.headers == {'Phases': 'PH'}


def test_the_section_window_edits_parameters_swaps_columns_and_renames_groups(app, monkeypatch):
	section = app.catalog.add_section(
		'Electrical', ELECTRICAL, caption='ELEC DATA', hidden_parameter_names=['Phase'],
		header_groups=[{'caption': 'POWER', 'parameter_names': ['Volts', 'Phase']}], header_texts={'Phase': 'PH'})
	window = app.open_section_window(section)
	table = window.table()
	# A Default Header cell edits the parameter.
	row = next(index for index, row in enumerate(table.rows) if row.get('param_field') == 'header_text')
	window.edit_cell(row, table.parameter_names.index('Hertz'))
	entry, finish = window.table()._cell_editor
	entry.delete(0, tk.END)
	entry.insert(0, 'HZ')
	finish(True)
	assert app.catalog.get_param('Hertz').header_text == 'HZ'
	# The Name cell swaps the column for another parameter, keeping its place, groups and hidden state.
	picked = {}
	monkeypatch.setattr(app, '_pick_names', lambda parent, title, choices, on_pick, *args, **kw: picked.update(
		on_pick=on_pick, disabled=kw.get('disabled_names')))
	name_row = next(index for index, row in enumerate(table.rows) if row.get('param_field') == 'name')
	window.edit_cell(name_row, window.table().parameter_names.index('Phase'))
	assert picked['disabled'] == set(ELECTRICAL)
	picked['on_pick'](['Flow'])
	assert window.names == ['Volts', 'Flow', 'Hertz']
	assert window.hidden == {'Flow'} and window.headers == {}
	assert window.table().groups and 'POWER' in [group['caption'] for group in window.table().groups]
	# One click on a group's caption renames it.
	group = next(group for group in window.table().groups if group['caption'] == 'POWER')
	window.rename_group(group)
	entry, finish = window.table()._cell_editor
	entry.delete(0, tk.END)
	entry.insert(0, 'SUPPLY')
	finish(True)
	assert [group['caption'] for group in window.table().groups] == ['ELEC DATA', 'SUPPLY']
	group = next(group for group in window.table().groups if group['caption'] == 'ELEC DATA')
	window.rename_group(group)
	entry, finish = window.table()._cell_editor
	entry.delete(0, tk.END)
	entry.insert(0, 'ELECTRICAL')
	finish(True)
	assert window.caption_var.get() == 'ELECTRICAL'


def test_moving_in_the_section_window_keeps_the_view_and_follows_the_column(app):
	names = [f'P{index:02d}' for index in range(40)]
	for name in names:
		app.catalog.add_param(name, 'Text', header_text=name)
	window = app.open_section_window(app.catalog.add_section('Big', names))
	app.root.update()
	window.table().xview_moveto(0.5)
	app.root.update()
	window.select(['P25'])
	window.move(1)
	app.root.update()
	assert window.table().xview()[0] == pytest.approx(0.5, abs=0.01)
	for _ in range(15):
		window.move(1)
	app.root.update()
	table = window.table()
	index = table.parameter_names.index('P25')
	left = table.column_offsets[index] - table.canvasx(0)
	assert table.left <= left and left + table.column_widths[index] <= table.winfo_width() + 1


def test_moving_in_the_builder_keeps_the_view_and_follows_the_column(app):
	names = [f'P{index:02d}' for index in range(40)]
	for name in names:
		app.catalog.add_param(name, 'Text', header_text=name)
	app.catalog.add_schedule('Big', field_names=names)
	popup, table = open_builder_table(app, 'Big')
	bar = next(w for w in all_widgets(popup) if hasattr(w, 'move') and hasattr(w, 'add_section'))
	table.xview_moveto(0.5)
	app.root.update()
	table.selected_indices = {25}
	bar.move(1)
	app.root.update()
	assert table.xview()[0] == pytest.approx(0.5, abs=0.01)
	for _ in range(15):
		bar.move(1)
	app.root.update()
	index = table.parameter_names.index('P25')
	left = table.column_offsets[index] - table.canvasx(0)
	assert table.left <= left and left + table.column_widths[index] <= table.winfo_width() + 1


def test_clicking_away_from_a_header_edit_in_the_section_window_is_safe(app):
	# Committing the edit redraws the section window with a new table; the click mustn't touch the old one.
	from types import SimpleNamespace
	section = app.catalog.add_section('Electrical', ELECTRICAL)
	window = app.open_section_window(section)
	window.edit_header('Volts')
	table = window.table()
	entry, _finish = table._cell_editor
	entry.insert(0, 'V')
	table._on_mouse_down(SimpleNamespace(x=table.column_offsets[1] + 5, y=table.header_top + 10, state=0))
	assert window.headers == {'Volts': 'V'}
	assert window.table() is not table


def test_a_column_moved_in_the_section_window_joins_the_group_it_lands_under(app):
	section = app.catalog.add_section(
		'Electrical', ELECTRICAL + ['Flow'], header_groups=[{'caption': 'POWER', 'parameter_names': ['Phase', 'Hertz']}])
	window = app.open_section_window(section)
	window.select(['Volts'])
	window.move(1)
	assert window.names == ['Phase', 'Volts', 'Hertz', 'Flow']
	assert [group['parameter_names'] for group in window.own_groups] == [['Phase', 'Volts', 'Hertz']]
	window.select(['Hertz'])
	window.move(1)
	assert [group['parameter_names'] for group in window.own_groups] == [['Phase', 'Volts']]


def test_the_builder_shows_each_columns_data_type_for_information(app):
	app.catalog.add_param('Count', 'Integer', header_text='COUNT')
	fan = app.catalog.get_schedule('Fan')
	fan.add_columns(['Count'])
	_popup, table = open_builder_table(app, 'Fan')
	labels = [row['label'] for row in table.rows]
	assert labels[labels.index('Name') + 1] == 'Data Type'
	row = table.rows[labels.index('Data Type')]
	texts = dict(zip(table.parameter_names, (cell['text'] for cell in row['cells'])))
	assert texts['Count'] == 'Integer' and texts['Tag'] == 'Text'
	assert not any(cell['editable'] for cell in row['cells'])


def test_a_builder_rename_of_a_section_group_offers_this_schedule_or_every_one(app, monkeypatch):
	"""User, 2026-12-14: a section header group can be renamed for one schedule, or in the section."""
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan, pump = app.catalog.get_schedule('Fan'), app.catalog.get_schedule('Pump')
	fan.apply_section(section)
	pump.apply_section(section)
	asked = []
	answer = {'value': 'schedule'}
	monkeypatch.setattr(app, '_ask_section_scope', lambda *args, **kw: asked.append(kw) or answer['value'])
	popup, table = open_builder_table(app, 'Fan')
	popup.rename_section_group(fan.header_groups[0], 'MOTOR DATA')
	assert asked == [{}]  # both choices offered (schedule_only left on)
	assert [group['caption'] for group in fan.header_groups] == ['MOTOR DATA']
	assert [group['caption'] for group in pump.header_groups] == ['ELEC DATA']
	assert section.caption == 'ELEC DATA'

	answer['value'] = 'section'
	popup.rename_section_group(fan.header_groups[0], 'ELECTRICAL')
	assert section.caption == 'ELECTRICAL'
	assert [group['caption'] for group in fan.header_groups] == ['ELECTRICAL']
	assert [group['caption'] for group in pump.header_groups] == ['ELECTRICAL']
	assert fan.section_caption_overrides == {}


def builder_group(app, name, names, caption):
	popup, table = open_builder_table(app, name)
	table.selected_indices = {table.parameter_names.index(column) for column in names}
	next(w for w in all_widgets(popup) if w.winfo_class() == 'TButton' and w.cget('text') == 'Group Selected Headers').invoke()
	editor = next(w for w in all_widgets(popup) if w.winfo_class() == 'Toplevel' and w.title() == 'Name Header Group')
	next(w for w in all_widgets(editor) if w.winfo_class() == 'TEntry').insert(0, caption)
	next(w for w in all_widgets(editor) if w.winfo_class() == 'TButton' and w.cget('text') == 'Group').invoke()


@pytest.mark.parametrize('scope', ['section', 'schedule'])
def test_grouping_section_columns_in_the_builder_asks_this_schedule_or_the_section(app, monkeypatch, scope):
	"""User, 2026-12-14: a new header group over a section's columns can go to the section."""
	section = app.catalog.add_section('Electrical', ELECTRICAL, caption='ELEC DATA')
	fan, pump = app.catalog.get_schedule('Fan'), app.catalog.get_schedule('Pump')
	fan.apply_section(section)
	pump.apply_section(section)
	monkeypatch.setattr(app, '_ask_section_scope', lambda *args, **kw: scope)
	builder_group(app, 'Fan', ['Volts', 'Phase'], 'POWER')
	assert 'POWER' in [g['caption'] for g in fan.header_groups]
	in_section = scope == 'section'
	assert ([g['caption'] for g in section.header_groups] == ['POWER']) is in_section
	assert ('POWER' in [g['caption'] for g in pump.header_groups]) is in_section
