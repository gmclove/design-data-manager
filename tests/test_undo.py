"""Undo and redo (user, 2026-12-11): one shared database history, plus the section window's draft steps."""
import tkinter as tk
from types import SimpleNamespace

import pytest

import ddm_gui as gui_module
from ddm_gui import DDMGUI
from ddm_history import DraftHistory, History
from ddm_override_table import OverrideTable


def test_history_steps_back_and_forward_and_a_new_change_clears_redo():
	history = History(limit=3)
	history.reset('a')
	assert not history.can_undo()
	assert history.record('a') is False  # no change, no step
	history.record('b')
	history.record('c')
	assert history.undo() == 'b' and history.undo() == 'a' and history.undo() is None
	assert history.redo() == 'b'
	history.record('d')
	assert not history.can_redo()
	for state in 'efg':
		history.record(state)
	assert [history.undo() for _ in range(4)] == ['f', 'e', 'd', None]  # only the last 3 steps


def test_draft_history():
	draft = DraftHistory()
	draft.record({'x': 1})
	assert draft.undo({'x': 2}) == {'x': 1}
	assert draft.redo({'x': 1}) == {'x': 2}


@pytest.fixture
def app(tmp_path, monkeypatch):
	monkeypatch.setattr(gui_module, 'DEFAULT_CHECKPOINT_PATH', tmp_path / 'missing' / 'database.ddm.json')
	root = tk.Tk()
	root.withdraw()
	gui = DDMGUI(root)
	for name in ['Volts', 'Phase', 'Hertz', 'Tag']:
		gui.catalog.add_param(name, 'Text', header_text=name.upper())
	gui.catalog.add_schedule('Fan', field_names=['Tag', 'Volts'])
	gui.validate_all()
	gui._reset_history()
	yield gui
	root.destroy()


def test_undo_and_redo_any_database_change(app):
	app.catalog.get_param('Volts').header_text = 'V'
	app.validate_all()
	assert app.history.can_undo()
	app.undo()
	assert app.catalog.get_param('Volts').header_text == 'VOLTS'
	app.redo()
	assert app.catalog.get_param('Volts').header_text == 'V'
	assert app.has_unsaved_changes() is not None


def test_ctrl_z_undoes_and_ctrl_shift_z_redoes_but_not_while_typing(app):
	app.catalog.get_param('Volts').header_text = 'V'
	app.validate_all()
	bar = app.undo_bar
	assert app.root.bind('<Control-z>') and app.root.bind('<Control-Z>')
	entry = tk.Entry(app.root)
	assert bar.on_key('undo', SimpleNamespace(widget=entry)) is None  # typing: the text box keeps the keys
	assert app.catalog.get_param('Volts').header_text == 'V'
	bar.on_key('undo', SimpleNamespace(widget=app.root))
	assert app.catalog.get_param('Volts').header_text == 'VOLTS'
	bar.on_key('redo', SimpleNamespace(widget=app.root))
	assert app.catalog.get_param('Volts').header_text == 'V'
	entry.destroy()


def builder_table(app, name):
	app._open_detail_window('schedule', name)
	app.root.update()
	popup = next(w for w in app.root.winfo_children()
				 if isinstance(w, tk.Toplevel) and w.winfo_exists() and name in w.title())
	stack = [popup]
	while stack:
		widget = stack.pop()
		if isinstance(widget, OverrideTable):
			return popup, widget
		stack.extend(widget.winfo_children())


def test_undo_in_the_schedule_builder_steps_back_its_edits_and_reopens_it(app):
	popup, table = builder_table(app, 'Fan')
	index = table.parameter_names.index('Volts')
	click = SimpleNamespace(x=table.column_offsets[index] + 5, y=table.header_top + 10, state=0)
	table._on_mouse_down(click)
	table._on_mouse_up(click)
	app.root.update()
	entry, finish = table._cell_editor
	entry.insert(0, 'V')
	finish(True)
	schedule = app.catalog.get_schedule('Fan')
	assert schedule.header_text_overrides == {'Volts': 'V'}
	undo_bar = next(w for w in all_widgets(popup) if hasattr(w, 'undo') and hasattr(w, 'update_buttons'))
	geometry = popup.geometry()
	undo_bar.undo()
	app.root.update()
	assert app.catalog.get_schedule('Fan').header_text_overrides == {}
	# No flash (user, 2026-12-28): the reopened window was built hidden and swapped in for the old one, shown,
	# in its place; it's the only one.
	builders = [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_exists()
				and w.title() == 'Schedule Builder: Fan']
	assert len(builders) == 1 and builders[0] is not popup and builders[0].state() == 'normal'
	assert builders[0].geometry().split('+')[0] == geometry.split('+')[0]
	reopened, table = builder_table(app, 'Fan') if not popup.winfo_exists() else (popup, table)
	assert not popup.winfo_exists()
	assert table.header_texts['Volts'] == 'VOLTS'
	assert app._builder_session()['schedule'] is app.catalog.get_schedule('Fan')


def all_widgets(root):
	stack, found = [root], []
	while stack:
		widget = stack.pop()
		found.append(widget)
		stack.extend(widget.winfo_children())
	return found


def test_the_section_window_undoes_draft_steps_then_the_database(app):
	section = app.catalog.add_section('Electrical', ['Volts', 'Phase', 'Hertz'])
	app.validate_all()
	window = app.open_section_window(section)
	window.select(['Hertz'])
	window.move(-1)
	window.move(-1)
	assert window.names == ['Hertz', 'Volts', 'Phase']
	window.draft_undo.undo()
	assert window.names == ['Volts', 'Hertz', 'Phase']
	window.draft_undo.redo()
	assert window.names == ['Hertz', 'Volts', 'Phase']
	# A database undo while the window is open keeps the draft, on the restored section.
	app.catalog.get_param('Volts').header_text = 'V'
	app.validate_all()
	app.undo()
	assert window.names == ['Hertz', 'Volts', 'Phase']
	window.preview()
	app.root.preview_window.apply() if hasattr(app.root, 'preview_window') else None
	assert app.catalog.get_section('Electrical').members == ['Hertz', 'Volts', 'Phase']


def test_closing_the_section_window_with_changes_asks_first(app, monkeypatch):
	section = app.catalog.add_section('Electrical', ['Volts', 'Phase', 'Hertz'])
	window = app.open_section_window(section)
	buttons = [w.cget('text') for w in all_widgets(window) if w.winfo_class() == 'TButton']
	assert 'Apply Changes...' in buttons and 'Close' in buttons and 'Preview Changes...' not in buttons
	answers = []
	monkeypatch.setattr(app, '_ask_section_close', lambda parent: answers.append(True) or answers_value['value'])
	answers_value = {'value': None}
	window.close()  # no changes: closes without asking
	assert answers == [] and not window.winfo_exists()
	window = app.open_section_window(section)
	window.select(['Hertz'])
	window.move(-1)
	window.close()  # Keep Editing
	assert answers == [True] and window.winfo_exists()
	answers_value['value'] = 'discard'
	window.close()
	assert not window.winfo_exists()
	assert section.members == ['Volts', 'Phase', 'Hertz']


def test_loading_a_database_clears_the_history(app, tmp_path):
	app.catalog.get_param('Volts').header_text = 'V'
	app.validate_all()
	path = tmp_path / 'db.ddm.json'
	app.catalog.save(path)
	app.load_checkpoint(str(path))
	assert not app.history.can_undo()
