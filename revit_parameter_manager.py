"""The parameter model: parameters, families, family types and schedules.

A ``Catalog`` owns everything that belongs together: the parameter definitions,
the families that use them, and the schedules that group families. Validation,
renames and persistence go through the catalog, so separate catalogs never see
each other's names. Objects built without a catalog are standalone and validate
against their own contents only.
"""

import contextlib
import copy
import difflib
import getpass
import json
import math
import os
import uuid
from datetime import datetime

from config.revit_dtype_definitions import get_dtype_row
from config.revit_family_category_definitions import get_family_category_row
from config.revit_unit_format_definitions import get_format_options_definition
from formula import FORMULA_FUNCTIONS, check_syntax, rename_reference, scan_references, tokenize

CATALOG_FORMAT_VERSION = 6


def can_have_unit_format(dtype):
	"""Whether Revit can format this data type's values with units: Number, Length, HVAC Airflow and the
	other unit-based types. Text, Integer, Yes/No and the like can't (Revit refuses a format for them)."""
	return get_format_options_definition(dtype) is not None


def unit_format_fits(dtype, options):
	"""Whether ``options`` can apply to a ``dtype`` value: the type takes a format and any unit set is one
	of its units. Project defaults (``use_default``) fit every type that takes a format."""
	if options is None:
		return True
	definition = get_format_options_definition(dtype)
	if definition is None:
		return False
	unit = options.get('unit_type_id')
	units = definition.get('units') or []
	return unit is None or not units or any(choice['unit_type_id'] == unit for choice in units)


def _check_unit_format_fits(dtype, options, what):
	if options is not None and not can_have_unit_format(dtype):
		raise ValueError(
			"{} is a {} parameter, which can't have a unit format: Revit only formats numbers with units "
			"(Number, Length, HVAC Airflow and the like).".format(what, dtype))
	if not unit_format_fits(dtype, options):
		raise ValueError("That unit isn't one of the {} units.".format(dtype))
# Version 2 files lack schedule field lists and per-schedule family overrides; both default.
# Client and country codes were added within version 3; files without them load with none.
# Version 3 files have no schedule sections. Version 4 added combined parameters; version 5 adds
# schedule notes and their history. Older apps must refuse newer versions rather than drop data.
READABLE_CATALOG_FORMAT_VERSIONS = (2, 3, 4, 5, 6)

# Families name a client, a country, a Category 1 and a Category 2, each picked from a list
# the user adds to; the catalog keeps one code (abbreviation) for each, unique per kind.
CODE_KINDS = ('client', 'country', 'category_1', 'category_2')
# The Revit category also has a code: 3D for families placed in floor plans, 2D for those on
# drafting views, blank for both. Many categories share one, so it isn't unique.
CODED_KINDS = CODE_KINDS + ('category',)
CODE_LABELS = {
	'client': 'Client', 'country': 'Country', 'category': 'Category',
	'category_1': 'Category 1', 'category_2': 'Category 2',
}
# JSON keys of each kind's codes.
_CODE_KEYS = {
	'client': 'clients', 'country': 'countries', 'category': 'category_codes',
	'category_1': 'category_1_codes', 'category_2': 'category_2_codes',
}

# What a family name can be built from: the attribute and its label, in the builder's order.
FAMILY_NAME_TERMS = (
	('client_code', 'Client Code'),
	('country_code', 'Country Code'),
	('category_1_code', 'Category 1 Code'),
	('category_2_code', 'Category 2 Code'),
	('description', 'Description'),
	('category_code', 'Category Code'),
	('category_1', 'Category 1'),
	('category_2', 'Category 2'),
)
# The master workbook's naming, e.g. IPS-US_CTRL_Device_Pilot Light_2D. A blank term is left
# out with its prefix and suffix, and a prefix separates a term from the one before it, so the
# first term in a name has none (as the workbook's TEXTJOIN does).
DEFAULT_FAMILY_NAME_FORMAT = (
	{'term': 'client_code', 'use': True, 'prefix': '', 'suffix': ''},
	{'term': 'country_code', 'use': True, 'prefix': '-', 'suffix': ''},
	{'term': 'category_1_code', 'use': True, 'prefix': '_', 'suffix': ''},
	{'term': 'category_2_code', 'use': True, 'prefix': '_', 'suffix': ''},
	{'term': 'description', 'use': True, 'prefix': '_', 'suffix': ''},
	{'term': 'category_code', 'use': True, 'prefix': '_', 'suffix': ''},
	{'term': 'category_1', 'use': False, 'prefix': '_', 'suffix': ''},
	{'term': 'category_2', 'use': False, 'prefix': '_', 'suffix': ''},
)

# Parameter names are built like family names, from terms and a shared format. Terms keep their
# own underscores and spaces (a Clarifier of "_TermUnit").
PARAM_NAME_COMPANY = 'IPS'
PARAM_NAME_PREFIX = PARAM_NAME_COMPANY + '_'
PARAM_NAME_TERMS = (
	('company_code', 'Company Code'),
	('parent_category', 'Parent Category'),
	('child_category', 'Child Category'),
	('descriptor', 'Descriptor'),
	('clarifier', 'Clarifier'),
	('units', 'Units'),
)
# The master workbook's naming, e.g. IPS_SPACE_Air_ExhOccMax_CFM. Nothing separates Descriptor
# from Clarifier.
DEFAULT_PARAM_NAME_FORMAT = (
	{'term': 'company_code', 'use': True, 'prefix': '', 'suffix': ''},
	{'term': 'parent_category', 'use': True, 'prefix': '_', 'suffix': ''},
	{'term': 'child_category', 'use': True, 'prefix': '_', 'suffix': ''},
	{'term': 'descriptor', 'use': True, 'prefix': '_', 'suffix': ''},
	{'term': 'clarifier', 'use': True, 'prefix': '', 'suffix': ''},
	{'term': 'units', 'use': True, 'prefix': '_', 'suffix': ''},
)
# The workbook flags longer names: "LONG NAME DETECTED, CONSIDER SHORTENING".
PARAM_NAME_LONG_LENGTH = 30


def _join_name_terms(name_format, value_of):
	"""A name from a format: each used, non-blank term with its prefix and suffix, except that
	the first term in the name has no prefix."""
	parts = []
	for part in name_format:
		value = value_of(part['term'])
		if part.get('use', True) and value:
			parts.append((part.get('prefix', '') if parts else '') + value + part.get('suffix', ''))
	return ''.join(parts)


def build_param_name(terms, name_format=None):
	"""The parameter name for ``terms`` (``{term: text}``); ``''`` when every used term is blank."""
	return _join_name_terms(name_format or DEFAULT_PARAM_NAME_FORMAT, lambda term: terms.get(term) or '')


def upgrade_name_terms(terms):
	"""Terms in the workbook's shape as this format needs them, building the same name.

	The workbook has no Company Code, and its formula gives a Clarifier without a Descriptor a
	separator, which a Clarifier has no prefix for, so such a Clarifier becomes the Descriptor.
	"""
	upgraded = {term: terms.get(term) or '' for term, _label in PARAM_NAME_TERMS}
	upgraded['company_code'] = upgraded['company_code'] or PARAM_NAME_COMPANY
	if not upgraded['descriptor'] and upgraded['clarifier']:
		upgraded['descriptor'], upgraded['clarifier'] = upgraded['clarifier'], ''
	return upgraded


def split_param_name(name, known_units=()):
	"""A best guess at the terms that build ``name``, or ``None`` if none can.

	Whatever it guesses always builds exactly ``name`` in the default format. Units are the
	longest ending in ``known_units``, else a last part in capitals; a Clarifier is never guessed.
	"""
	if not name.startswith(PARAM_NAME_PREFIX) or name == PARAM_NAME_PREFIX:
		return None
	rest = name[len(PARAM_NAME_PREFIX):]
	segments = rest.split('_')
	if not segments[0] and len(segments) > 1:  # IPS__ARROW_End: the underscore is the Parent's
		segments = ['_' + segments[1]] + segments[2:]
	others = segments[1:]
	units = ''
	for index in range(len(others)):
		ending = '_'.join(others[index:])
		if ending in known_units or (index == len(others) - 1 and ending.isupper()):
			units, others = ending, others[:index]
			break
	terms = {term: '' for term, _label in PARAM_NAME_TERMS}
	terms.update(company_code=PARAM_NAME_COMPANY, parent_category=segments[0], units=units)
	if len(others) == 1:
		terms['descriptor'] = others[0]
	elif others:
		terms.update(child_category=others[0], descriptor='_'.join(others[1:]))
	if build_param_name(terms) != name:  # e.g. a double underscore mid-name
		terms = {term: '' for term, _label in PARAM_NAME_TERMS}
		terms.update(company_code=PARAM_NAME_COMPANY, parent_category=rest)
	return terms


GUID_CHANGE_WARNING = (
	"Renaming parameter '{old_name}' to '{new_name}' will assign it a new GUID. "
	"Any Revit labels that use this parameter will need to be remapped to the new "
	"parameter GUID. You can keep the current GUID instead."
)


def guid_change_warning(old_name, new_name):
	"""The warning to show before a rename assigns a new GUID."""
	return GUID_CHANGE_WARNING.format(old_name=old_name, new_name=new_name)


def _clean_name(name, label='Parameter'):
	if name is None or not str(name).strip():
		raise ValueError('{} name is required.'.format(label))
	return str(name).strip()


def _clean_optional(text):
	"""Stripped text, or ``None`` when blank."""
	if text is None or not str(text).strip():
		return None
	return str(text).strip()


# A family's formula override of "no formula" (user, 2026-12-14), as tables and cells show it. In the
# model it's an empty formula override: unlike no override, it doesn't fall back to the default formula.
NO_FORMULA = '(No Formula)'


def _merge_overrides(existing, overrides):
	"""Apply ``overrides`` on top of ``existing``; a ``None`` value clears that override."""
	merged = dict(existing)
	for attribute, value in overrides.items():
		if value is None:
			merged.pop(attribute, None)
		else:
			merged[attribute] = value
	return merged


class Param(object):
	FORMULA_ALLOWED_IDENTIFIERS = FORMULA_FUNCTIONS
	OVERRIDABLE_ATTRIBUTES = (
		'group_under',
		'value',
		'formula',
		'instance_param',
		'header_text',
		'grid_column_width',
	)

	def __init__(self, name, dtype, guid=None, group_under=None, value=None,
				 formula=None, instance_param=True, header_text=None,
				 grid_column_width=1.0, catalog=None, unit_format=None):
		self._name = _clean_name(name)
		self._header_text = None
		self._grid_column_width = self._coerce_grid_column_width(grid_column_width)
		self._validate_dtype_name(dtype)
		self._dtype = dtype
		self.unit_format = unit_format
		self.guid = guid or str(uuid.uuid4())
		self.group_under = group_under
		self.value = value
		self.formula = formula
		self.instance_param = instance_param
		self.header_text = header_text
		self.status = 'Ready'
		self.validation_message = ''
		self.catalog = None
		self._name_terms = None
		if catalog is not None:
			catalog._register_param(self)

	@property
	def name(self):
		return self._name

	@name.setter
	def name(self, new_name):
		self.rename(new_name)

	def rename(self, new_name, keep_guid=False):
		"""Rename this parameter and update every formula that references it.

		By default a rename assigns a new GUID. Pass ``keep_guid=True`` to keep the
		current one; see ``guid_change_warning`` for what to tell the user first.
		"""
		new_name = _clean_name(new_name)
		if new_name == self._name:
			return self
		if self.catalog is not None:
			self.catalog._check_param_name_free(new_name, ignore=self)

		old_name = self._name
		self._name = new_name
		self._name_terms = None  # they described the old name
		if not keep_guid:
			self.guid = str(uuid.uuid4())
		if self.catalog is not None:
			self.catalog._param_renamed(old_name, new_name)
		return self

	@property
	def has_name_terms(self):
		"""Whether terms were recorded for the current name (a rename clears them).

		They can build another name once the shared format has changed, as a family's can.
		"""
		return self._name_terms is not None

	@property
	def name_terms(self):
		"""This parameter's name terms: as recorded, else a guess from its name, else all blank."""
		if self.has_name_terms:
			return dict(self._name_terms)
		known_units = self.catalog.recorded_param_units() if self.catalog is not None else ()
		guess = split_param_name(self._name, known_units)
		return guess or {term: '' for term, _label in PARAM_NAME_TERMS}

	def set_name_terms(self, terms):
		"""Record ``terms`` if they build this parameter's name; never renames. Returns whether they did."""
		cleaned = {term: terms.get(term) or '' for term, _label in PARAM_NAME_TERMS}
		name_format = self.catalog.param_name_format if self.catalog is not None else None
		if build_param_name(cleaned, name_format) != self._name:
			return False
		self._name_terms = cleaned
		return True

	def load_name_terms(self, terms):
		"""Restore saved terms, as they were saved. Ones from before Company Code are upgraded."""
		if not any(terms.values()):
			return
		if 'company_code' not in terms:
			terms = upgrade_name_terms(terms)
		self._name_terms = {term: terms.get(term) or '' for term, _label in PARAM_NAME_TERMS}

	@property
	def header_text(self):
		return self.name if self._header_text is None else self._header_text

	@header_text.setter
	def header_text(self, new_header_text):
		if new_header_text is None or not str(new_header_text).strip():
			self._header_text = None
			return
		self._header_text = str(new_header_text).strip()

	@property
	def grid_column_width(self):
		return self._grid_column_width

	@grid_column_width.setter
	def grid_column_width(self, new_width):
		self._grid_column_width = self._coerce_grid_column_width(new_width)

	@staticmethod
	def _coerce_grid_column_width(width):
		try:
			coerced_width = float(width)
		except (TypeError, ValueError):
			raise ValueError('Grid column width must be a number in inches.')
		if not math.isfinite(coerced_width) or coerced_width <= 0:
			raise ValueError('Grid column width must be a finite, positive number of inches.')
		return coerced_width

	@staticmethod
	def _coerce_unit_format(options):
		"""Validate optional Revit FormatOptions values; ``None`` means project defaults."""
		if options is None:
			return None
		if not isinstance(options, dict):
			raise ValueError('Unit format must be a mapping.')
		allowed = {
			'use_default', 'unit_type_id', 'symbol_type_id', 'accuracy',
			'suppress_leading_zeros', 'suppress_trailing_zeros', 'use_digit_grouping',
		}
		unknown = set(options) - allowed
		if unknown:
			raise ValueError('Unknown unit format option(s): {}'.format(', '.join(sorted(unknown))))
		if 'use_default' in options:
			if options['use_default'] is not True or set(options) != {'use_default'}:
				raise ValueError('Project-default formatting must be the only unit format option.')
			return {'use_default': True}
		cleaned = {}
		for key in ('unit_type_id', 'symbol_type_id'):
			value = options.get(key)
			if key == 'symbol_type_id':
				if key in options and value is not None:
					cleaned[key] = str(value).strip()
			elif value is not None:
				if not str(value).strip():
					raise ValueError('Unit type ID must be a non-empty string.')
				cleaned[key] = str(value).strip()
		if options.get('accuracy') is not None:
			try:
				accuracy = float(options['accuracy'])
			except (TypeError, ValueError):
				raise ValueError('Unit format accuracy must be a positive number.') from None
			if not math.isfinite(accuracy) or accuracy <= 0:
				raise ValueError('Unit format accuracy must be a positive number.')
			cleaned['accuracy'] = accuracy
		for key in ('suppress_leading_zeros', 'suppress_trailing_zeros', 'use_digit_grouping'):
			value = options.get(key)
			if value is not None:
				if not isinstance(value, bool):
					raise ValueError('{} must be true or false.'.format(key.replace('_', ' ').capitalize()))
				cleaned[key] = value
		if not cleaned:
			raise ValueError('Unit format must set at least one option.')
		return cleaned

	@property
	def dtype(self):
		return self._dtype

	@dtype.setter
	def dtype(self, new_dtype):
		self.set_dtype(new_dtype)

	def set_dtype(self, new_dtype, keep_guid=False):
		"""Change the data type. Revit ties a shared parameter's GUID to its data type, so this assigns
		a new GUID unless ``keep_guid`` (the user overrode it, after a second warning: user, 2026-12-14)."""
		if new_dtype == self._dtype:
			return

		self._validate_dtype_name(new_dtype)
		self._validate_formula_compatibility(new_dtype)
		self._dtype = new_dtype
		if not keep_guid:
			self.guid = str(uuid.uuid4())
		# A format that can't apply to the new type goes (user, 2026-12-14): Revit would refuse it.
		if not unit_format_fits(new_dtype, self._unit_format):
			self._unit_format = None
		for schedule in getattr(self.catalog, 'schedules', None) or []:
			options = schedule.unit_format_overrides.get(self.name)
			if options is not None and not unit_format_fits(new_dtype, options):
				del schedule.unit_format_overrides[self.name]

	@property
	def unit_format(self):
		return self._unit_format

	@unit_format.setter
	def unit_format(self, options):
		options = self._coerce_unit_format(options)
		_check_unit_format_fits(self._dtype, options, "'{}'".format(self.name))
		self._unit_format = options

	def _validate_dtype_name(self, dtype):
		if get_dtype_row(dtype) is None:
			raise ValueError(
				"Unknown dtype '{}'. Update the definitions or choose a valid Revit dtype.".format(dtype)
			)

	def known_names(self):
		"""Parameter names this parameter's formula may reference."""
		if self.catalog is not None:
			return self.catalog.known_names()
		return {self.name} | COMMON_PARAM_NAMES | REVIT_BUILTIN_PARAM_NAMES

	def validate(self):
		self.status = 'Ready'
		self.validation_message = ''
		if not self.formula:
			return self

		known_names = self.known_names()
		issues = check_syntax(tokenize(self.formula, known_names))
		_, unknown = scan_references(self.formula, known_names)
		if unknown:
			issues.append('Formula references parameter(s) that do not exist yet: {}'.format(
				', '.join(sorted(unknown))
			))
		if issues:
			self.status = 'Error'
			self.validation_message = '; '.join(issues)
		return self

	def _validate_formula_compatibility(self, new_dtype):
		if self.catalog is None:
			return

		known_names = self.catalog.known_names()
		for param in self.catalog.params:
			if not param.formula:
				continue

			referenced, _ = scan_references(param.formula, known_names)
			if self.name not in referenced:
				continue

			if self._formula_is_incompatible_with_dtype(param.formula, new_dtype):
				raise ValueError(
					"Formula for '{}' is incompatible with dtype '{}': {}".format(
						param.name,
						new_dtype,
						param.formula,
					)
				)

	@staticmethod
	def _formula_is_incompatible_with_dtype(formula, dtype):
		if not formula:
			return False

		dtype_row = get_dtype_row(dtype)
		if dtype_row is None:
			return False

		dtype_label = dtype_row['Data Types']
		if dtype_label == 'Text':
			return False

		text_indicators = ('&', '"', "'")
		return any(indicator in formula for indicator in text_indicators)

	@classmethod
	def validate_overrides(cls, overrides):
		invalid_attributes = set(overrides) - set(cls.OVERRIDABLE_ATTRIBUTES)
		if invalid_attributes:
			raise ValueError('Cannot override: {}'.format(
				', '.join(sorted(invalid_attributes))))
		if 'grid_column_width' in overrides and overrides['grid_column_width'] is not None:
			cls._coerce_grid_column_width(overrides['grid_column_width'])

	def with_overrides(self, **overrides):
		"""An unregistered copy of this parameter with ``overrides`` applied."""
		self.validate_overrides(overrides)
		result = Param(
			self.name,
			self.dtype,
			guid=self.guid,
			group_under=self.group_under,
			value=self.value,
			formula=self.formula,
			instance_param=self.instance_param,
			header_text=self._header_text,
			grid_column_width=self.grid_column_width,
			unit_format=self.unit_format,
		)
		for attribute, value in overrides.items():
			setattr(result, attribute, value)
		return result

	def to_dict(self):
		data = {
			'name': self.name,
			'dtype': self.dtype,
			'guid': self.guid,
			'group_under': self.group_under,
			'value': self.value,
			'formula': self.formula,
			'instance_param': self.instance_param,
			'header_text': self._header_text,
			'grid_column_width': self.grid_column_width,
		}
		if self.unit_format is not None:
			data['unit_format'] = dict(self.unit_format)
		if self.has_name_terms:
			data['name_terms'] = dict(self._name_terms)
		return data

	@classmethod
	def from_dict(cls, data, catalog=None):
		param = cls(
			data['name'],
			data['dtype'],
			guid=data.get('guid'),
			group_under=data.get('group_under'),
			value=data.get('value'),
			formula=data.get('formula'),
			instance_param=data.get('instance_param', True),
			header_text=data.get('header_text'),
			grid_column_width=data.get('grid_column_width', 1.0),
			# An older file may hold a format its type can't use; Revit would refuse it, so it's dropped.
			unit_format=data.get('unit_format') if unit_format_fits(data['dtype'], data.get('unit_format')) else None,
			catalog=catalog,
		)
		param.load_name_terms(data.get('name_terms') or {})
		return param


# Templates for the parameters every family carries. Each family gets its own
# copies (same GUIDs), so these objects are never edited directly.
COMMON_PARAMS = (
	Param('IPS_GROUP_ConnectTo_Elect', 'Yes/No', instance_param=True),
	Param('IPS_GROUP_ConnectTo_Plumb', 'Yes/No', instance_param=True),
	Param('IPS_GROUP_Mech_Airside', 'Yes/No', instance_param=True),
	Param('IPS_GROUP_Mech_Waterside', 'Yes/No', instance_param=True),
	Param('IPS_GROUP_Schedule_Name', 'Text', instance_param=True),
)
COMMON_PARAM_NAMES = frozenset(param.name for param in COMMON_PARAMS)

# --- Linker ID: one primary element holds the design data; its copies share its tag values ------

# The parameter that links a primary (the main 2D detail item) to its tag-only copies: other
# diagrams' detail items and the 3D model element. Text, so it survives delete and recreate.
LINKER_PARAMETER = 'IPS_LINKER_ID'
LINKER_PRIMARY = 'primary'
LINKER_LINKED = 'linked'
LINKER_ROLES = (LINKER_PRIMARY, LINKER_LINKED)
# Only this category holds design data; other categories' linker families are linked copies.
LINKER_PRIMARY_CATEGORY = 'Detail Item'
# The prefix when a family has neither a Category 2 nor a Category 1 code.
LINKER_DEFAULT_PREFIX = 'ITEM'
# Revit's own family parameters that formulas may use (Length: line-based families).
REVIT_BUILTIN_PARAM_NAMES = frozenset({'Length'})
# Revit schedules list the elements whose value of this parameter matches the schedule's filter.
SCHEDULE_FILTER_PARAM = 'IPS_GROUP_Schedule_Name'


class Fam(object):
	def __init__(self, name=None, client=None, country=None, description=None,
				 category=None, params=None, overrides=None, catalog=None, category_1=None, category_2=None,
				 linker_role=None):
		self._name = name
		# The Linker role set by hand ('primary' or 'linked'); None works it out (Catalog.linker_family).
		self.linker_role = linker_role if linker_role in LINKER_ROLES else None
		self.client = client
		self.country = country
		self.category_1 = category_1
		self.category_2 = category_2
		self.description = description
		self._validate_category_name(category)
		self.category = category
		self.status = 'Ready'
		self.validation_message = ''
		# Copies, not the shared templates: a rename or edit in one family must not
		# leak into every other family. GUIDs are kept.
		self.params = [common.with_overrides() for common in COMMON_PARAMS]
		self.params.extend(params or [])
		self.overrides = dict(overrides) if overrides is not None else {}
		self.catalog = None
		if catalog is not None:
			catalog._register_family(self)
		self.validate()

	@property
	def name(self):
		return self._name

	@name.setter
	def name(self, new_name):
		if new_name == self._name:
			return
		if self.catalog is not None:
			self.catalog._check_family_name_free(new_name, ignore=self)
		old_name = self._name
		self._name = new_name
		if self.catalog is not None:
			self.catalog._family_renamed(old_name, new_name)

	def _validate_category_name(self, category):
		if category is None:
			return

		if get_family_category_row(category) is None:
			raise ValueError(
				"Unknown family category '{}'. Update the category definitions or choose a valid family category.".format(category)
			)

	def set_category(self, category):
		self._validate_category_name(category)
		self.category = category

	@property
	def client_code(self):
		return self.catalog.code('client', self.client) if self.catalog is not None else ''

	@property
	def country_code(self):
		return self.catalog.code('country', self.country) if self.catalog is not None else ''

	@property
	def category_code(self):
		return self.catalog.code('category', self.category) if self.catalog is not None else ''

	@property
	def category_1_code(self):
		return self.catalog.code('category_1', self.category_1) if self.catalog is not None else ''

	@property
	def category_2_code(self):
		return self.catalog.code('category_2', self.category_2) if self.catalog is not None else ''

	@property
	def custom_params(self):
		"""The family's parameters other than the common IPS_GROUP_* ones."""
		return [param for param in self.params if param.name not in COMMON_PARAM_NAMES]

	def known_names(self):
		if self.catalog is not None:
			return self.catalog.known_names()
		return {param.name for param in self.params} | REVIT_BUILTIN_PARAM_NAMES

	def validate(self):
		self.status = 'Ready'
		self.validation_message = ''
		if self.name is None or not str(self.name).strip():
			self.status = 'Error'
			self.validation_message = 'Family name is required.'
			return self

		if not self.custom_params:
			# A warning, not an error: imported families start without parameters.
			self.status = 'Warning'
			self.validation_message = 'Family has no associated parameters.'
			return self

		issues = []
		seen_param_names = set()
		duplicate_param_names = set()
		for param in self.params:
			if param.name in seen_param_names:
				duplicate_param_names.add(param.name)
			seen_param_names.add(param.name)
		if duplicate_param_names:
			issues.append(
				"Duplicate parameter(s) in family '{}': {}".format(
					self.name,
					', '.join(sorted(duplicate_param_names)),
				)
			)

		issues.extend(self._validate_formula_overrides())
		issues.extend(self._validate_formula_references(self.resolved_params()))
		issues.extend(self._validate_formula_loops())
		if issues:
			self.status = 'Error'
			self.validation_message = '; '.join(issues)
		return self

	def _validate_formula_loops(self):
		"""Formulas that, with this family's overrides, end up using themselves."""
		formulas = {param.name: param.formula for param in self.resolved_params()}
		known_names = self.known_names()
		issues, looped = [], set()
		for name in sorted(formulas):
			if name in looped or not formulas[name]:
				continue
			loop = find_formula_loop(formulas, name, known_names)
			if loop:
				looped.update(loop)
				issues.append(describe_formula_loop(loop))
		return issues

	def _validate_formula_overrides(self):
		"""Check the formulas this family overrides, like ``Param.validate`` checks its own."""
		known_names = self.known_names()
		issues = []
		for param_name, overrides in self.overrides.items():
			formula = overrides.get('formula')
			if not formula:
				continue
			problems = check_syntax(tokenize(formula, known_names))
			_, unknown = scan_references(formula, known_names)
			if unknown:
				problems.append('references parameter(s) that do not exist yet: {}'.format(
					', '.join(sorted(unknown))))
			if problems:
				issues.append("Formula override for '{}': {}".format(param_name, '; '.join(problems)))
		return issues

	def _validate_formula_references(self, params_to_validate):
		known_param_names = self.known_names()
		family_param_names = {param.name for param in self.params}
		issues = []
		for param in params_to_validate:
			if not param.formula:
				continue

			referenced, _ = scan_references(param.formula, known_param_names)
			family_missing_identifiers = sorted(referenced - family_param_names)

			if family_missing_identifiers:
				issues.append(
					"Formula for '{}' references parameter(s) not associated with family '{}': {}".format(
						param.name,
						self.name,
						', '.join(family_missing_identifiers),
					)
				)
		return issues

	def add_param(self, param):
		if any(existing.name == param.name for existing in self.params):
			raise ValueError("Family '{}' already has parameter '{}'.".format(self.name, param.name))
		self.params.append(param)
		return param

	def remove_param(self, param_name):
		param = self._find_param(param_name)
		if param.name in COMMON_PARAM_NAMES:
			raise ValueError("'{}' is a common parameter and can't be removed.".format(param_name))
		self.params.remove(param)
		self.overrides.pop(param_name, None)
		return param

	def override_param(self, param_name, **overrides):
		"""Override attributes of a parameter in this family. ``None`` clears an override; a formula of
		``NO_FORMULA`` (or ``''``) means no formula here, whatever the parameter's default."""
		Param.validate_overrides(overrides)
		if 'formula' in overrides and overrides['formula'] is not None and (
				str(overrides['formula']).strip() in ('', NO_FORMULA)):
			overrides = dict(overrides, formula='')

		self._find_param(param_name)
		param_overrides = _merge_overrides(self.overrides.get(param_name, {}), overrides)
		if param_overrides:
			self.overrides[param_name] = param_overrides
		else:
			self.overrides.pop(param_name, None)
		resolved_param = self._find_param(param_name).with_overrides(
			**param_overrides)
		self._validate_formula_references(self.resolved_params())
		return resolved_param

	def resolved_params(self):
		return [
			param.with_overrides(**self.overrides.get(param.name, {}))
			for param in self.params
		]

	def _param_renamed(self, old_name, new_name, known_names):
		"""Keep family-local formulas and override keys in step with a rename."""
		for param in self.params:
			if param.catalog is None and param.formula:
				param.formula = rename_reference(param.formula, old_name, new_name, known_names)
		for overrides in self.overrides.values():
			if overrides.get('formula'):
				overrides['formula'] = rename_reference(overrides['formula'], old_name, new_name, known_names)
		if old_name in self.overrides:
			overrides = self.overrides.pop(old_name)
			self.overrides.setdefault(new_name, {}).update(overrides)

	def to_dict(self):
		"""Serialize the family. Catalog parameters are stored by name; others in full."""
		return {
			'name': self.name,
			'client': self.client,
			'country': self.country,
			'category_1': self.category_1,
			'category_2': self.category_2,
			'description': self.description,
			'category': self.category,
			'param_names': [param.name for param in self.custom_params if param.catalog is not None],
			'custom_params': [param.to_dict() for param in self.custom_params if param.catalog is None],
			'overrides': {name: dict(overrides) for name, overrides in self.overrides.items()},
			**({'linker_role': self.linker_role} if self.linker_role else {}),
		}

	@classmethod
	def from_dict(cls, data, catalog=None):
		params = [Param.from_dict(param_data) for param_data in data.get('custom_params', [])]
		for param_name in data.get('param_names', []):
			param = catalog.get_param(param_name) if catalog is not None else None
			if param is None:
				raise ValueError("Family '{}' uses unknown parameter '{}'.".format(data.get('name'), param_name))
			params.append(param)
		return cls(
			name=data.get('name'),
			client=data.get('client'),
			country=data.get('country'),
			category_1=data.get('category_1'),
			category_2=data.get('category_2'),
			description=data.get('description'),
			category=data.get('category'),
			params=params,
			overrides=data.get('overrides', {}),
			catalog=catalog,
			linker_role=data.get('linker_role'),
		)

	def _find_param(self, param_name):
		for param in self.params:
			if param.name == param_name:
				return param

		raise ValueError('Parameter not found: {}'.format(param_name))

	def rename_param(self, current_name, new_name, keep_guid=False):
		"""Rename a parameter of this family.

		A catalog parameter is a shared definition, so renaming it here renames it
		for every family in the catalog.
		"""
		param = self._find_param(current_name)
		if current_name == new_name:
			return param

		if any(existing.name == new_name for existing in self.params
			   if existing is not param):
			raise ValueError('Parameter already exists: {}'.format(new_name))

		if param.catalog is not None:
			param.rename(new_name, keep_guid=keep_guid)
			return param

		param.rename(new_name, keep_guid=keep_guid)
		self._param_renamed(current_name, new_name, self.known_names() | {new_name})
		return param


class FamType(Fam):
	def __init__(self, fam, type_name):
		# Set before the base constructor, whose validate() resolves params through the parent.
		self.parent_fam = fam
		super(FamType, self).__init__(fam.name, fam.client, fam.country,
									 fam.description, fam.category, fam.custom_params)
		self.type_name = type_name
		# Validate against the parent's catalog without registering the type as a
		# separate family (it shares the parent's name).
		self.catalog = fam.catalog
		self.validate()

	def override_param_value(self, param_name, value):
		return self.override_param(param_name, value=value)

	def resolved_params(self):
		return [
			param.with_overrides(**self.overrides.get(param.name, {}))
			for param in self.parent_fam.resolved_params()
		]


def find_formula_loop(formulas, start, known_names):
	"""A loop of formulas through ``start``, as names from ``start`` back to it; else ``None``.

	``formulas`` maps each parameter name to its formula (blank for none).
	"""
	references = {}

	def uses(name):
		if name not in references:
			formula = formulas.get(name)
			references[name] = sorted(scan_references(formula, known_names)[0]) if formula else []
		return references[name]

	path, seen = [start], set()

	def walk(name):
		for used in uses(name):
			if used == start:
				return path + [start]
			if used in seen:
				continue
			seen.add(used)
			path.append(used)
			found = walk(used)
			if found:
				return found
			path.pop()
		return None

	return walk(start)


def describe_formula_loop(loop):
	return 'Formulas go round in a loop: {}.'.format(' → '.join(loop))


def _clean_combined_part(part):
	"""One part of a combined parameter: ``{'parameter', 'prefix', 'suffix', 'separator'}``.
	Prefix, suffix and separator keep their spaces: they are printed as typed."""
	if isinstance(part, str):
		part = {'parameter': part}
	if not isinstance(part, dict):
		raise ValueError('A combined parameter part is a parameter name with a prefix, suffix and separator.')
	cleaned = {'parameter': _clean_name(part.get('parameter'))}
	for key in ('prefix', 'suffix', 'separator'):
		value = part.get(key)
		cleaned[key] = '' if value is None else str(value)
	return cleaned


class CombinedParam(object):
	"""A schedule column that joins several parameters into one cell, as Revit's combined
	parameters do: ``TAG`` from the tag terms. It is only a column: no family holds it, it isn't
	in the shared parameter file, and Revit works out its value from its parts.

	``parts`` lists ``{'parameter', 'prefix', 'suffix', 'separator'}`` in order. Each part shows as
	prefix, value, suffix; its separator goes between it and the next part.
	"""

	is_combined = True
	# Read like a parameter's, so tables that list columns can show one.
	dtype = 'Text'
	group_under = None
	value = None
	formula = None
	instance_param = True

	def __init__(self, name, parts=(), header_text=None, grid_column_width=1.0, guid=None, catalog=None):
		self._name = _clean_name(name, 'Combined parameter')
		self.catalog = None
		self.guid = _clean_optional(guid) or str(uuid.uuid4())
		self.parts = [_clean_combined_part(part) for part in parts]
		self._header_text = None
		self.header_text = header_text
		self._grid_column_width = Param._coerce_grid_column_width(grid_column_width)
		self.status = 'Ready'
		self.validation_message = ''
		if catalog is not None:
			catalog._register_combined_param(self)

	@property
	def name(self):
		return self._name

	@name.setter
	def name(self, new_name):
		"""Rename; schedules and sections that list it follow."""
		cleaned = _clean_name(new_name, 'Combined parameter')
		if cleaned == self._name:
			return
		old_name = self._name
		if self.catalog is not None:
			self.catalog._check_column_name_free(cleaned, ignore=self)
		self._name = cleaned
		if self.catalog is not None:
			self.catalog._param_renamed(old_name, cleaned)

	@property
	def header_text(self):
		return self.name if self._header_text is None else self._header_text

	@header_text.setter
	def header_text(self, new_header_text):
		self._header_text = _clean_optional(new_header_text)

	@property
	def grid_column_width(self):
		return self._grid_column_width

	@grid_column_width.setter
	def grid_column_width(self, new_width):
		self._grid_column_width = Param._coerce_grid_column_width(new_width)

	@property
	def parameter_names(self):
		return [part['parameter'] for part in self.parts]

	def set_parts(self, parts):
		parts = [_clean_combined_part(part) for part in parts]
		if self.catalog is not None:
			self.catalog._check_combined_parts(self.name, parts)
		self.parts = parts

	def pattern(self):
		"""The parts as text: ``[IPS_TAG_TERM_1]-[IPS_TAG_TERM_2]...``."""
		text = ''
		for index, part in enumerate(self.parts):
			text += '{}[{}]{}'.format(part['prefix'], part['parameter'], part['suffix'])
			if index < len(self.parts) - 1:
				text += part['separator']
		return text

	def sample(self, values):
		"""The value from ``values`` (parameter name to text). A part with no value is left out,
		with its prefix, suffix and separator; check Revit agrees before relying on it."""
		shown = [(part, str(values.get(part['parameter']) or '')) for part in self.parts]
		shown = [(part, value) for part, value in shown if value]
		text = ''
		for index, (part, value) in enumerate(shown):
			text += part['prefix'] + value + part['suffix']
			if index < len(shown) - 1:
				text += part['separator']
		return text

	def validate(self):
		self.status = 'Ready'
		self.validation_message = ''
		issues = []
		if not self.parts:
			issues.append('No parameters to combine.')
		if self.catalog is not None:
			unknown = [name for name in self.parameter_names if self.catalog.get_param(name) is None]
			if unknown:
				issues.append('Unknown parameter(s): {}'.format(', '.join(unknown)))
		if issues:
			self.status = 'Error'
			self.validation_message = ' '.join(issues)
		return self

	def with_overrides(self, **overrides):
		"""An unregistered copy with a schedule's header text or column width."""
		not_allowed = set(overrides) - {'header_text', 'grid_column_width'}
		if not_allowed:
			raise ValueError('A combined parameter has only a header and a column width to override.')
		result = CombinedParam(
			self.name, self.parts, header_text=self._header_text,
			grid_column_width=self.grid_column_width, guid=self.guid,
		)
		for attribute, value in overrides.items():
			setattr(result, attribute, value)
		return result

	def to_dict(self):
		return {
			'name': self.name,
			'guid': self.guid,
			'parts': [dict(part) for part in self.parts],
			'header_text': self._header_text,
			'grid_column_width': self.grid_column_width,
		}

	@classmethod
	def from_dict(cls, data, catalog=None):
		return cls(
			data.get('name'), data.get('parts', []), header_text=data.get('header_text'),
			grid_column_width=data.get('grid_column_width', 1.0), guid=data.get('guid'), catalog=catalog,
		)


def regroup_after_move(order, moving, groups, fixed=lambda group: False):
	"""The header groups' columns after the columns ``moving`` moved, so the database groups what the
	table shows (user, 2026-12-11). ``order`` is the new column order; ``groups`` are lists of column
	names, which aren't changed. Returns the new lists, in ``order``.

	A moved column joins a group when it lands between the group's columns that stayed put; one of
	the group's own columns stays in it while nothing outside the group comes between them, and
	leaves it when it moves past the group's edge. A group whose columns all moved moves with them.
	A ``fixed`` group (a section's) keeps its columns. Raises ``ValueError`` if a group would no
	longer be side by side, two groups would overlap without one inside the other, or two that
	covered different columns would cover the same ones.
	"""
	position = {name: index for index, name in enumerate(order)}
	moving = set(moving)
	result = []
	for group in groups:
		names = [name for name in group if name in position]
		stayed = [name for name in names if name not in moving]
		if fixed(group) or not stayed:
			result.append(sorted(names, key=position.get))
			continue
		low = min(position[name] for name in stayed)
		high = max(position[name] for name in stayed)
		while low > 0 and order[low - 1] in moving and order[low - 1] in names:
			low -= 1
		while high + 1 < len(order) and order[high + 1] in moving and order[high + 1] in names:
			high += 1
		result.append(order[low:high + 1])
	for names in result:
		indices = sorted(position[name] for name in names)
		if indices and indices[-1] - indices[0] + 1 != len(indices):
			raise ValueError('That would split a header group. Select all of its columns to move it, or remove the group first.')
	spans = [set(names) for names in result]
	for first in range(len(spans)):
		for second in range(first + 1, len(spans)):
			a, b = spans[first], spans[second]
			if a & b and not (a <= b or b <= a):
				raise ValueError('That would make two header groups overlap. Select all of their columns to move them.')
			if a and a == b and spans[first] is not spans[second] and set(groups[first]) != set(groups[second]):
				raise ValueError('That would leave two header groups over the same columns. Remove one first.')
	return result


def _band_key(caption, names):
	"""A section band's key for a schedule's caption override: its caption and its columns."""
	return '{}\x1f{}'.format(caption, '\x1e'.join(names))


def split_header_groups(order, groups):
	"""Captions of the header groups whose columns aren't side by side in ``order``."""
	position = {name: index for index, name in enumerate(order)}
	split = []
	for group in groups:
		indices = sorted(position[name] for name in group['parameter_names'] if name in position)
		if indices and indices[-1] - indices[0] + 1 != len(indices):
			split.append(group['caption'])
	return split


def _section_block_issue(section, order):
	"""Why columns ``order`` break ``section``'s block (together, in its order), or ``None``."""
	columns = [order.index(name) for name in section.parameter_names if name in order]
	if columns and columns != list(range(columns[0], columns[0] + len(columns))):
		return "Section '{}' sets the order of its columns and keeps them together.".format(section.name)
	return None


def _clean_section_groups(groups):
	"""A section's own header groups: ``[{'caption', 'parameter_names'}]``."""
	cleaned = []
	for group in groups or ():
		caption = _clean_optional(group.get('caption'))
		if not caption:
			raise ValueError('A header group needs a caption.')
		names = [_clean_name(name) for name in group.get('parameter_names', ())]
		if not names:
			raise ValueError("Header group '{}' needs at least one column.".format(caption))
		cleaned.append({'caption': caption, 'parameter_names': names})
	return cleaned


def _clean_section_member(member):
	"""A member is a parameter name, or ``{'section': guid}`` for an included section."""
	if isinstance(member, dict):
		guid = _clean_optional(member.get('section'))
		if not guid:
			raise ValueError('An included section needs its GUID.')
		return {'section': guid}
	return _clean_name(member)


class ScheduleSection(object):
	"""A standard block of columns that many schedules share, such as electrical data.

	Schedules link to a section, and their own columns, header groups and hidden columns hold
	the result, so nothing downstream needs to know sections exist. Changing a section changes
	every schedule that uses it. A section decides which columns travel together, their order,
	their caption and which are hidden. Headers come from the parameters unless the section sets
	its own (user, 2026-12-11: under a header group a short header is enough, e.g. "QTY" under
	COOLING COIL); widths always come from the parameters.

	``members`` are the section's contents, in order: parameter names and other sections, so
	Pump can include Electric Motor, which includes Electrical Data. ``parameter_names`` is the
	resolved list of columns. An included section needs its catalog to resolve.
	"""

	def __init__(self, name, members=(), caption=None, hidden_parameter_names=(), guid=None, catalog=None,
				 header_groups=(), linker_tag_set=False, header_texts=None):
		self.catalog = None
		# Its parameters are tag values: Revit copies them from a primary to its linked elements.
		self.linker_tag_set = bool(linker_tag_set)
		self.guid = _clean_optional(guid) or str(uuid.uuid4())
		self._name = None
		self.name = name
		# The header group over all its columns.
		self.caption = _clean_optional(caption)
		# Header groups over some of its columns, inside the caption: [{'caption', 'parameter_names'}].
		self.header_groups = _clean_section_groups(header_groups)
		self.members = [_clean_section_member(member) for member in members]
		if not self.members:
			raise ValueError("Section '{}' needs at least one parameter.".format(self.name))
		own = self.own_parameter_names
		duplicates = sorted({param_name for param_name in own if own.count(param_name) > 1})
		if duplicates:
			raise ValueError("Section '{}' lists a parameter twice: {}".format(self.name, ', '.join(duplicates)))
		# Only its own columns: an included section says which of its columns are hidden.
		self.own_hidden = {_clean_name(param_name) for param_name in hidden_parameter_names}
		strays = sorted(self.own_hidden - set(own))
		if strays:
			raise ValueError("Section '{}' hides a parameter it doesn't list: {}".format(self.name, ', '.join(strays)))
		# Column headers for its own columns, in place of the parameters' (``{parameter: text}``).
		self.own_header_texts = {}
		for param_name, text in (header_texts or {}).items():
			param_name, text = _clean_name(param_name), _clean_optional(text)
			if text:
				self.own_header_texts[param_name] = text
		strays = sorted(set(self.own_header_texts) - set(own))
		if strays:
			raise ValueError("Section '{}' has a header for a parameter it doesn't list: {}".format(
				self.name, ', '.join(strays)))
		if catalog is not None:
			catalog._register_section(self)

	@property
	def name(self):
		return self._name

	@name.setter
	def name(self, new_name):
		cleaned_name = '' if new_name is None else str(new_name).strip()
		if not cleaned_name:
			raise ValueError('Section name is required.')
		if self.catalog is not None:
			self.catalog._check_section_name_free(cleaned_name, ignore=self)
		self._name = cleaned_name

	@property
	def own_parameter_names(self):
		return [member for member in self.members if not isinstance(member, dict)]

	def included_sections(self):
		"""The sections listed directly in this one."""
		included = []
		for member in self.members:
			if isinstance(member, dict):
				section = self.catalog.get_section_by_guid(member['section']) if self.catalog is not None else None
				if section is None:
					raise ValueError("Section '{}' includes a section that isn't in the database.".format(self.name))
				included.append(section)
		return included

	def included_guids(self):
		"""The GUID of every section inside this one, at any depth."""
		found = set()
		waiting = [self]
		while waiting:
			for member in waiting.pop().members:
				if isinstance(member, dict) and member['section'] not in found:
					found.add(member['section'])
					section = self.catalog.get_section_by_guid(member['section']) if self.catalog is not None else None
					if section is not None:
						waiting.append(section)
		return found

	def _resolved_names(self, path=()):
		if self.guid in path:
			raise ValueError("Section '{}' can't include itself, directly or through another section.".format(self.name))
		names = []
		included = iter(self.included_sections())
		for member in self.members:
			if isinstance(member, dict):
				names.extend(next(included)._resolved_names(path + (self.guid,)))
			else:
				names.append(member)
		return names

	@property
	def parameter_names(self):
		"""Every column, in order, with included sections expanded."""
		return self._resolved_names()

	@property
	def hidden_parameter_names(self):
		hidden = set(self.own_hidden)
		for section in self.included_sections():
			hidden |= section.hidden_parameter_names
		return hidden

	@property
	def header_texts(self):
		"""``{parameter: header}`` for every column with a section header, included sections' too."""
		texts = {}
		for section in self.included_sections():
			texts.update(section.header_texts)
		texts.update(self.own_header_texts)
		return texts

	def bands(self):
		"""``(caption, columns)`` for each header group, outermost first. The outermost caption wins:
		a section with a caption covers everything inside it, so its included sections' header groups
		don't show; one without leaves theirs showing. Its own header groups always show."""
		names = self.parameter_names
		own = [
			(group['caption'], [name for name in names if name in group['parameter_names']])
			for group in self.header_groups
		]
		if self.caption:
			return [(self.caption, names)] + own
		bands = list(own)
		for section in self.included_sections():
			bands.extend(section.bands())
		return bands

	def band_issue(self):
		"""Why its header groups can't all be built, or ``None``: each needs its columns side by
		side, and two must be one inside the other or apart, never the same columns."""
		names = self.parameter_names
		spans = []
		for group in self.header_groups:
			missing = [name for name in group['parameter_names'] if name not in names]
			if missing:
				return "Header group '{}' lists columns not in the section: {}".format(
					group['caption'], ', '.join(missing))
		for caption, columns in self.bands():
			indices = sorted(names.index(name) for name in columns)
			if indices[-1] - indices[0] + 1 != len(indices):
				return "Header group '{}' needs its columns side by side.".format(caption)
			spans.append((caption, indices[0], indices[-1]))
		for index, (caption, start, end) in enumerate(spans):
			for other, other_start, other_end in spans[index + 1:]:
				if (start, end) == (other_start, other_end):
					return "Header groups '{}' and '{}' cover the same columns.".format(caption, other)
				inside = (start <= other_start and other_end <= end) or (other_start <= start and end <= other_end)
				apart = end < other_start or other_end < start
				if not inside and not apart:
					return "Header groups '{}' and '{}' overlap; one must be inside the other.".format(caption, other)
		return None

	def edited(self, **changes):
		"""A proposed version of this section, outside the catalog, to preview before committing."""
		if 'parameter_names' in changes:
			changes['members'] = changes.pop('parameter_names')
		fields = dict(
			name=self.name, members=self.members, caption=self.caption,
			hidden_parameter_names=self.own_hidden, guid=self.guid, header_groups=self.header_groups,
			linker_tag_set=self.linker_tag_set, header_texts=self.own_header_texts,
		)
		fields.update(changes)
		proposed = ScheduleSection(**fields)
		proposed.catalog = self.catalog
		return proposed

	def to_dict(self):
		return {
			'name': self.name,
			'guid': self.guid,
			'caption': self.caption,
			'members': [dict(member) if isinstance(member, dict) else member for member in self.members],
			'hidden_parameter_names': [
				param_name for param_name in self.own_parameter_names if param_name in self.own_hidden
			],
			'header_groups': [
				{'caption': group['caption'], 'parameter_names': list(group['parameter_names'])}
				for group in self.header_groups
			],
			'linker_tag_set': self.linker_tag_set,
			# Added within format 6 (2026-12-11); a file without it has no section headers.
			'header_texts': {
				param_name: self.own_header_texts[param_name]
				for param_name in self.own_parameter_names if param_name in self.own_header_texts
			},
		}

	@classmethod
	def from_dict(cls, data, catalog=None):
		return cls(
			name=data.get('name'),
			members=data.get('members', data.get('parameter_names', [])),
			caption=data.get('caption'),
			hidden_parameter_names=data.get('hidden_parameter_names', []),
			guid=data.get('guid'),
			catalog=catalog,
			header_groups=data.get('header_groups', []),
			linker_tag_set=bool(data.get('linker_tag_set', False)),
			header_texts=data.get('header_texts') or {},
		)


class SectionChange(object):
	"""What applying a section would do to one schedule, worked out without changing anything.

	``order``, ``header_groups``, ``hidden`` and ``excluded`` are the schedule's new state. The
	rest describes it for a preview: the section's columns ``before`` and after (``block``), the
	``captions`` of its header groups, the sections it ``absorbs`` (used here and now inside this
	one), columns ``added``, ``moved`` and ``removed``, columns newly
	``hidden`` and ``shown``, the captions of header groups ``replaced``, ``trimmed`` and ``dropped``,
	and ``local_headers``, ``(parameter, schedule header, parameter header)`` for each section
	column whose header in this schedule differs from the parameter's.
	"""

	def __init__(self, schedule, section, **fields):
		self.schedule = schedule
		self.section = section
		for name, value in fields.items():
			setattr(self, name, value)

	@property
	def changes_anything(self):
		return bool(
			self.added or self.moved or self.removed or self.hidden_now or self.shown_now
			or self.replaced or self.trimmed or self.dropped or self.caption_changed or self.absorbs
			or getattr(self, 'headers_changed', None)
		)


def linker_role_text(info):
	"""The Families tab's Linker Role: "Primary (AHU)", "Linked", "Linked (Set)" (chosen by hand,
	not worked out) or blank."""
	if not info:
		return ''
	text = 'Primary ({})'.format(info['prefix']) if info['role'] == LINKER_PRIMARY else 'Linked'
	return text + ' (Set)' if info.get('set') else text


# --- Sorting/Grouping: Revit's ScheduleSortGroupField and the definition's grand totals ---------

# Revit's Sort by and three Then by levels.
MAX_SORT_GROUP_FIELDS = 4
# The Footer and Grand totals choices, as Revit words them: (show the title, show the count).
TOTALS_OPTIONS = {
	'Title, count, and totals': (True, True),
	'Title and totals': (True, False),
	'Count and totals': (False, True),
	'Totals only': (False, False),
}
DEFAULT_GRAND_TOTAL_TITLE = 'Grand total'


def totals_option(show_title, show_count):
	"""The Footer or Grand totals choice for the title and count flags."""
	return next(label for label, flags in TOTALS_OPTIONS.items() if flags == (bool(show_title), bool(show_count)))


def sort_group_field(parameter, descending=False, show_header=False, show_footer=False,
					 show_footer_title=True, show_footer_count=True, show_blank_line=False):
	"""One Sort by / Then by level, as Revit's ``ScheduleSortGroupField`` holds it."""
	parameter = _clean_optional(parameter)
	if parameter is None:
		raise ValueError('A sort level needs a column to sort by.')
	return {
		'parameter': parameter,
		'descending': bool(descending),
		'show_header': bool(show_header),
		'show_footer': bool(show_footer),
		# Without a footer, its title and count don't apply: kept at Revit's default, so levels that
		# look the same in Revit compare the same (the add-in's DdmSortLevel does the same).
		'show_footer_title': not show_footer or bool(show_footer_title),
		'show_footer_count': not show_footer or bool(show_footer_count),
		'show_blank_line': bool(show_blank_line),
	}


def normalized_sorting(data):
	"""Sorting settings (``Schedule.sorting_dict``'s shape, maybe partial or from Revit) with the
	same defaults and rules as a schedule applies, so two can be compared."""
	data = data or {}
	show = bool(data.get('show_grand_total', False))
	show_title = not show or bool(data.get('show_grand_total_title', True))
	title = _clean_optional(data.get('grand_total_title'))
	return {
		'sort_group_fields': [sort_group_field(**field) for field in data.get('sort_group_fields') or []],
		'show_grand_total': show,
		'show_grand_total_title': show_title,
		'show_grand_total_count': not show or bool(data.get('show_grand_total_count', True)),
		'grand_total_title': title if title and show and show_title else DEFAULT_GRAND_TOTAL_TITLE,
	}


def sorting_summary(data):
	"""Sorting settings in a line: "Sort by A, Then by B (Descending); Grand Totals"."""
	data = normalized_sorting(data)
	levels = [
		'{} {}{}'.format('Sort by' if index == 0 else 'Then by', field['parameter'],
						 ' (Descending)' if field['descending'] else '')
		for index, field in enumerate(data['sort_group_fields'])
	]
	parts = [', '.join(levels) if levels else 'Not Sorted']
	if data['show_grand_total']:
		parts.append('Grand Totals')
	return '; '.join(parts)


# --- Filter: Revit's ScheduleFilter rules and the Filter tab's Filter by sheet (user, 2026-12-22) ----------

# Revit's Filter tab has eight rules. The first is always the schedule's own "IPS_GROUP_Schedule_Name equals
# <filter value>", which picks its families' elements; the rest are the schedule's ``filters``.
MAX_SCHEDULE_FILTERS = 8
# Revit's ScheduleFilterType names, with the words its Filter tab uses.
FILTER_CONDITIONS = {
	'Equal': 'equals',
	'NotEqual': 'does not equal',
	'GreaterThan': 'is greater than',
	'GreaterThanOrEqual': 'is greater than or equal to',
	'LessThan': 'is less than',
	'LessThanOrEqual': 'is less than or equal to',
	'Contains': 'contains',
	'NotContains': 'does not contain',
	'BeginsWith': 'begins with',
	'NotBeginsWith': 'does not begin with',
	'EndsWith': 'ends with',
	'NotEndsWith': 'does not end with',
	'HasValue': 'has a value',
	'HasNoValue': 'has no value',
	'IsAssociatedWithGlobalParameter': 'is associated with global parameter',
	'IsNotAssociatedWithGlobalParameter': 'is not associated with global parameter',
}
# Conditions with no value to compare with.
VALUELESS_FILTER_CONDITIONS = ('HasValue', 'HasNoValue', 'HasParameter')
# How Revit holds a rule's value: text, a whole number (Yes/No too), a number in the project's units, or an
# element (a level, phase or global parameter) by name. Blank: worked out from the column in Revit.
FILTER_VALUE_KINDS = ('text', 'integer', 'number', 'element')
_TEXT_DTYPES = ('Text', 'Multiline Text', 'URL')
_COMPARISONS = ('Equal', 'NotEqual', 'GreaterThan', 'GreaterThanOrEqual', 'LessThan', 'LessThanOrEqual')
_TEXT_CONDITIONS = ('Contains', 'NotContains', 'BeginsWith', 'NotBeginsWith', 'EndsWith', 'NotEndsWith')


def filter_condition_label(condition):
	"""The Filter tab's words for a condition; a condition Revit adds later shows as its name."""
	return FILTER_CONDITIONS.get(condition, condition)


def filter_conditions_for(dtype):
	"""The conditions Revit offers for a column of this data type, in its order."""
	if dtype in _TEXT_DTYPES:
		return list(_COMPARISONS + _TEXT_CONDITIONS) + ['HasValue', 'HasNoValue']
	if dtype == 'Yes/No':
		return ['Equal', 'NotEqual', 'HasValue', 'HasNoValue']
	if dtype == 'Integer' or can_have_unit_format(dtype):
		return list(_COMPARISONS) + ['HasValue', 'HasNoValue']
	return list(_COMPARISONS + _TEXT_CONDITIONS) + ['HasValue', 'HasNoValue']


def schedule_filter(parameter, condition='Equal', value='', kind=None):
	"""One Filter tab rule, as Revit's ``ScheduleFilter`` holds it: ``{"parameter", "condition", "value"}``,
	plus ``"kind"`` when known (``FILTER_VALUE_KINDS``). The condition is a ScheduleFilterType name; the
	Filter tab's words are accepted too."""
	parameter = _clean_optional(parameter)
	if parameter is None:
		raise ValueError('A filter needs a column to filter by.')
	condition = str(condition or '').strip()
	condition = {label: name for name, label in FILTER_CONDITIONS.items()}.get(condition, condition)
	if not condition:
		raise ValueError("The filter on '{}' needs a condition.".format(parameter))
	rule = {
		'parameter': parameter,
		'condition': condition,
		'value': '' if condition in VALUELESS_FILTER_CONDITIONS or value is None else str(value),
	}
	kind = _clean_optional(kind)
	if kind is not None:
		if kind not in FILTER_VALUE_KINDS:
			raise ValueError("Unknown filter value kind '{}'.".format(kind))
		rule['kind'] = kind
	return rule


def _filter_value_key(value):
	"""A rule's value as compared: Yes/No as 1/0, numbers as numbers (10 and 10.0 are the same)."""
	text = value.strip()
	if text.lower() in ('yes', 'no'):
		return '1' if text.lower() == 'yes' else '0'
	try:
		return '{:.9g}'.format(float(text))
	except ValueError:
		return text


def normalized_filters(filters, filter_by_sheet=False):
	"""A schedule's filters as compared (the database's and Revit's): each rule without its kind, values
	compared as ``_filter_value_key`` does, and Filter by sheet."""
	rules = [schedule_filter(**rule) for rule in filters or []]
	return {
		'filters': [
			{'parameter': rule['parameter'], 'condition': rule['condition'], 'value': _filter_value_key(rule['value'])}
			for rule in rules
		],
		'filter_by_sheet': bool(filter_by_sheet),
	}


def filter_rule_text(rule):
	"""One rule in words: "Level equals L1", "Mark has a value"."""
	text = '{} {}'.format(rule['parameter'], filter_condition_label(rule['condition']))
	return text if rule['condition'] in VALUELESS_FILTER_CONDITIONS else '{} {}'.format(text, rule['value'])


def filters_summary(filters, filter_by_sheet=False):
	"""The schedule's own rules in a line: "Level equals L1 And Mark has a value; Filtered by Sheet"."""
	parts = [' And '.join(filter_rule_text(schedule_filter(**rule)) for rule in filters or []) or 'No Other Filters']
	if filter_by_sheet:
		parts.append('Filtered by Sheet')
	return '; '.join(parts)


class Schedule(object):
	"""Families scheduled together.

	``field_names`` picks the schedule's columns, in order; ``None`` shows every
	parameter of every family. ``family_overrides`` holds values overridden for one
	family in this schedule only (``{family: {parameter: {attribute: value}}}``);
	they take precedence over the family's own overrides. Only the value can be
	overridden in a schedule: formula and group under belong to the family in Revit.
	"""

	FAMILY_OVERRIDABLE_ATTRIBUTES = ('value',)

	def __init__(self, name=None, fams=None, header_text_overrides=None,
				 header_groups=None, grid_column_width_overrides=None, catalog=None,
				 field_names=None, family_overrides=None, hidden_field_names=None,
				 filter_value=None, itemize=True, view_template=None, guid=None, section_uses=None,
				 sort_group_fields=None, show_grand_total=False, show_grand_total_title=True,
				 show_grand_total_count=True, grand_total_title=None, comments=None,
				 unit_format_overrides=None, sheet_parts=None, section_caption_overrides=None, filters=None,
				 filter_by_sheet=False):
		self._name = None
		self.catalog = None
		# This schedule's own captions for section header groups (user, 2026-12-14):
		# {section guid: {band key: caption}}, the band key being the section's caption and columns.
		self.section_caption_overrides = {
			guid: dict(captions) for guid, captions in (section_caption_overrides or {}).items() if captions
		}
		# Sections this schedule links to: [{'section_guid', 'excluded'}]. A section comes whole (user,
		# 2026-12-23): 'excluded' stays empty and is kept only so older files and apps still read it; a
		# schedule hides the section columns it doesn't want (Catalog.complete_section_blocks).
		self.section_uses = [
			{'section_guid': use['section_guid'], 'excluded': list(use.get('excluded', []))}
			for use in section_uses or []
		]
		# Stays the same through renames, so a Revit project can tell which schedule this is.
		self.guid = _clean_optional(guid) or str(uuid.uuid4())
		self.name = name
		self.fams = []
		self.params = []
		self.field_names = None if field_names is None else [_clean_name(name) for name in field_names]
		self.header_text_overrides = dict(header_text_overrides or {})
		self.grid_column_width_overrides = {
			param_name: Param._coerce_grid_column_width(width)
			for param_name, width in (grid_column_width_overrides or {}).items()
		}
		self.unit_format_overrides = {
			param_name: Param._coerce_unit_format(options)
			for param_name, options in (unit_format_overrides or {}).items()
			if options is not None
		}
		self.family_overrides = {}
		for family_name, param_overrides in (family_overrides or {}).items():
			for param_name, overrides in param_overrides.items():
				self._validate_family_overrides(overrides)
				self.family_overrides.setdefault(family_name, {})[param_name] = dict(overrides)
		self.header_groups = []
		# Columns hidden in the finished Revit schedule (the working schedule shows them).
		self.hidden_field_names = set(hidden_field_names or ())
		# Value of IPS_GROUP_Schedule_Name for every family here; None means the schedule's name.
		self.filter_value = _clean_optional(filter_value)
		# The rest of Revit's Filter tab (user, 2026-12-22): rules after the filter value's own
		# (``schedule_filter`` dicts, on the schedule's columns) and Filter by sheet.
		self.filters = []
		self.filter_by_sheet = False
		self._set_filter_values(filters or [], filter_by_sheet)
		# Revit's "Itemize every instance".
		self.itemize = bool(itemize)
		# The rest of Revit's Sorting/Grouping tab: Sort by and Then by levels (``sort_group_field``
		# dicts, on the schedule's columns) and the grand totals.
		self.sort_group_fields = []
		self.show_grand_total = False
		self.show_grand_total_title = True
		self.show_grand_total_count = True
		self.grand_total_title = DEFAULT_GRAND_TOTAL_TITLE
		self._set_sorting_values(sort_group_fields or [], show_grand_total, show_grand_total_title,
								 show_grand_total_count, grand_total_title)
		# Name of a Revit schedule view template to apply, if any.
		self.view_template = _clean_optional(view_template)
		# Sheet parts (user, 2026-12-04): a schedule too wide for a sheet is built as extra finished
		# schedules, one per part, each hiding the columns of the other parts but the repeated ones
		# (the tag), so the rows line up from sheet to sheet. None width: not split.
		self.sheet_width = None
		self.sheet_repeat_columns = None  # None: the tag column (default_repeat_columns)
		self.sheet_part_breaks = None  # None: worked out from the width (auto_sheet_part_breaks)
		if sheet_parts:
			self.set_sheet_parts(sheet_parts.get('width'), sheet_parts.get('repeat'), sheet_parts.get('breaks'))
		self.comments = self._load_comments(comments or [])
		self.status = 'Ready'
		self.validation_message = ''
		if catalog is not None:
			catalog._register_schedule(self)
		self.fams.extend(fams or [])
		self.refresh_params()
		for group in header_groups or []:
			self.add_header_group(
				group.get('caption'),
				group.get('parameter_names', []),
				top_row=group.get('top_row', 0),
				bottom_row=group.get('bottom_row', group.get('top_row', 0)),
				section_guid=group.get('section_guid'),
				allow_split=True,
				section_caption=group.get('section_caption'),
			)
		self.validate()

	@staticmethod
	def _load_comments(comments):
		if not isinstance(comments, (list, tuple)):
			raise ValueError('Schedule comments must be a list.')
		loaded = []
		active_position = 0
		for item in comments:
			if not isinstance(item, dict):
				raise ValueError('Each schedule comment must be an object.')
			text = str(item.get('text') or '').strip()
			if not text:
				raise ValueError('Schedule comments cannot be blank.')
			deleted = item.get('deleted', False)
			if not isinstance(deleted, bool):
				raise ValueError('Schedule comment deletion state must be true or false.')
			position = None
			if not deleted:
				active_position += 1
				position = item.get('position', active_position)
				if type(position) is not int or position < 1:
					raise ValueError('Schedule comment positions must be positive integers.')
			history = item.get('history', [])
			if not isinstance(history, list) or not all(isinstance(event, dict) for event in history):
				raise ValueError('Schedule comment history must be a list of objects.')
			loaded.append({
				'id': _clean_optional(item.get('id')) or str(uuid.uuid4()),
				'text': text,
				'created_by': str(item.get('created_by') or ''),
				'created_at': str(item.get('created_at') or ''),
				'modified_by': item.get('modified_by'),
				'modified_at': item.get('modified_at'),
				'deleted': deleted,
				'deleted_by': item.get('deleted_by'),
				'deleted_at': item.get('deleted_at'),
				'position': position,
				'history': [dict(event) for event in history],
			})
		positions = sorted(comment['position'] for comment in loaded if not comment['deleted'])
		if positions != list(range(1, len(positions) + 1)):
			raise ValueError('Active schedule comment positions must be consecutive.')
		ids = [comment['id'] for comment in loaded]
		if len(ids) != len(set(ids)):
			raise ValueError('Schedule comment IDs must be unique.')
		return loaded

	def active_comments(self):
		"""The live comments in their numbered schedule order."""
		return sorted(
			(comment for comment in self.comments if not comment['deleted']),
			key=lambda comment: comment['position'],
		)

	@staticmethod
	def _comment_actor(actor):
		return str(actor or getpass.getuser()).strip() or 'Unknown'

	@staticmethod
	def _comment_timestamp(timestamp):
		return str(timestamp or datetime.now().astimezone().isoformat(timespec='seconds'))

	@staticmethod
	def _comment_text(text):
		cleaned = '' if text is None else str(text).strip()
		if not cleaned:
			raise ValueError('A schedule comment cannot be blank.')
		return cleaned

	@staticmethod
	def _append_comment_event(comment, event, actor, timestamp):
		event['actor'] = actor
		event['timestamp'] = timestamp
		comment['history'].append(event)
		comment['modified_by'] = actor
		comment['modified_at'] = timestamp

	def _find_active_comment(self, comment_id):
		comment = next((item for item in self.comments if item['id'] == comment_id), None)
		if comment is None or comment['deleted']:
			raise ValueError('Schedule comment not found.')
		return comment

	def _record_comment_positions(self, old_positions, actor, timestamp, source):
		for position, comment in enumerate(self.active_comments(), 1):
			old_position = old_positions.get(comment['id'])
			comment['position'] = position
			if old_position is not None and old_position != position:
				event = {
					'action': 'moved',
					'old_position': old_position,
					'new_position': position,
					'source': source,
				}
				self._append_comment_event(comment, event, actor, timestamp)

	def add_comment(self, text, actor=None, timestamp=None, source='DDM'):
		"""Add a numbered comment and its creation event; return the new comment."""
		cleaned = self._comment_text(text)
		actor = self._comment_actor(actor)
		timestamp = self._comment_timestamp(timestamp)
		position = len(self.active_comments()) + 1
		comment = {
			'id': str(uuid.uuid4()),
			'text': cleaned,
			'created_by': actor,
			'created_at': timestamp,
			'modified_by': None,
			'modified_at': None,
			'deleted': False,
			'deleted_by': None,
			'deleted_at': None,
			'position': position,
			'history': [{
				'action': 'created', 'text': cleaned, 'position': position, 'source': source,
				'actor': actor, 'timestamp': timestamp,
			}],
		}
		self.comments.append(comment)
		return comment

	def edit_comment(self, comment_id, text, actor=None, timestamp=None, source='DDM'):
		"""Change one live comment while retaining its ID and old text in history."""
		comment = self._find_active_comment(comment_id)
		cleaned = self._comment_text(text)
		if cleaned == comment['text']:
			return False
		actor = self._comment_actor(actor)
		timestamp = self._comment_timestamp(timestamp)
		old_text = comment['text']
		comment['text'] = cleaned
		self._append_comment_event(comment, {
			'action': 'edited', 'old_text': old_text, 'new_text': cleaned,
			'position': comment['position'], 'source': source,
		}, actor, timestamp)
		return True

	def delete_comment(self, comment_id, actor=None, timestamp=None, source='DDM'):
		"""Soft-delete one live comment and retain its full history."""
		comment = self._find_active_comment(comment_id)
		actor = self._comment_actor(actor)
		timestamp = self._comment_timestamp(timestamp)
		old_positions = {item['id']: item['position'] for item in self.active_comments()}
		position = comment['position']
		comment['deleted'] = True
		comment['deleted_by'] = actor
		comment['deleted_at'] = timestamp
		comment['position'] = None
		self._append_comment_event(comment, {
			'action': 'deleted', 'text': comment['text'], 'position': position, 'source': source,
		}, actor, timestamp)
		self._record_comment_positions(old_positions, actor, timestamp, source)
		return True

	def move_comment(self, comment_id, new_position, actor=None, timestamp=None, source='DDM'):
		"""Move a live comment to a 1-based position, recording every resulting position change."""
		comments = self.active_comments()
		comment = self._find_active_comment(comment_id)
		if type(new_position) is not int or not 1 <= new_position <= len(comments):
			raise ValueError('Schedule comment position is out of range.')
		old_position = comment['position']
		if old_position == new_position:
			return False
		actor = self._comment_actor(actor)
		timestamp = self._comment_timestamp(timestamp)
		old_positions = {item['id']: item['position'] for item in comments}
		comments.remove(comment)
		comments.insert(new_position - 1, comment)
		for position, item in enumerate(comments, 1):
			item['position'] = position
		self._record_comment_positions(old_positions, actor, timestamp, source)
		return True

	def sync_comments_from_revit(self, texts, actor=None, timestamp=None):
		"""Reconcile Revit's ordered header rows with stable IDs and append audit events."""
		new_texts = [self._comment_text(text) for text in texts]
		actor = self._comment_actor(actor)
		timestamp = self._comment_timestamp(timestamp)
		old_comments = self.active_comments()
		old_texts = [comment['text'] for comment in old_comments]
		matches = {}
		matched_old = set()
		matched_new = set()

		for old_start, new_start, length in difflib.SequenceMatcher(
			None, old_texts, new_texts, autojunk=False,
		).get_matching_blocks():
			for offset in range(length):
				old_index, new_index = old_start + offset, new_start + offset
				matches[new_index] = old_comments[old_index]
				matched_old.add(old_index)
				matched_new.add(new_index)

		# Preserve IDs for unchanged text that moved across other rows.
		for old_index, comment in enumerate(old_comments):
			if old_index in matched_old:
				continue
			new_index = next((
				index for index, text in enumerate(new_texts)
				if index not in matched_new and text == comment['text']
			), None)
			if new_index is not None:
				matches[new_index] = comment
				matched_old.add(old_index)
				matched_new.add(new_index)

		# A changed line at the same remaining position is an edit, not a delete plus an add.
		unmatched_old = [index for index in range(len(old_comments)) if index not in matched_old]
		unmatched_new = [index for index in range(len(new_texts)) if index not in matched_new]
		for old_index, new_index in zip(unmatched_old, unmatched_new):
			matches[new_index] = old_comments[old_index]
			matched_old.add(old_index)
			matched_new.add(new_index)

		for old_index, comment in enumerate(old_comments):
			if old_index in matched_old:
				continue
			position = comment['position']
			comment['deleted'] = True
			comment['deleted_by'] = actor
			comment['deleted_at'] = timestamp
			comment['position'] = None
			self._append_comment_event(comment, {
				'action': 'deleted', 'text': comment['text'], 'position': position, 'source': 'Revit',
			}, actor, timestamp)

		result = []
		for new_index, text in enumerate(new_texts):
			comment = matches.get(new_index)
			if comment is None:
				comment = self.add_comment(text, actor, timestamp, source='Revit')
				comment['position'] = new_index + 1
				comment['history'][0]['position'] = new_index + 1
			elif comment['text'] != text:
				old_text = comment['text']
				comment['text'] = text
				self._append_comment_event(comment, {
					'action': 'edited', 'old_text': old_text, 'new_text': text,
					'position': new_index + 1, 'source': 'Revit',
				}, actor, timestamp)
			result.append(comment)

		retained_ids = {comment['id'] for comment in matches.values()}
		old_positions = {
			comment['id']: comment['position']
			for comment in old_comments if comment['id'] in retained_ids
		}
		for position, comment in enumerate(result, 1):
			comment['position'] = position
		self._record_comment_positions(old_positions, actor, timestamp, 'Revit')
		return old_texts != new_texts

	@property
	def name(self):
		return self._name

	@name.setter
	def name(self, new_name):
		if new_name is None:
			self._name = None
			return

		cleaned_name = str(new_name).strip()
		if not cleaned_name:
			raise ValueError('Schedule name is required.')

		if self.catalog is not None:
			self.catalog._check_schedule_name_free(cleaned_name, ignore=self)
		self._name = cleaned_name

	def add_family(self, fam):
		self.fams.append(fam)
		self.refresh_params()
		self.validate()

	def remove_family(self, family_name):
		self.fams = [fam for fam in self.fams if fam.name != family_name]
		self.family_overrides.pop(family_name, None)
		self.refresh_params()
		self.validate()

	def get_family(self, family_name):
		return next((fam for fam in self.fams if fam.name == family_name), None)

	def set_field_names(self, field_names):
		if field_names is not None:
			names = [_clean_name(name) for name in field_names]
			kept_groups = [group for group in self.header_groups if set(group['parameter_names']) <= set(names)]
			split = split_header_groups(names, kept_groups)
			if split:
				# A split group can't be loaded again (2026-12-14: an order accepted from Revit did this).
				raise ValueError("That column order would split header group(s) {}. Move each group's columns "
								 "together, or remove the group first.".format(', '.join("'{}'".format(c) for c in split)))
		self.field_names = None if field_names is None else [_clean_name(name) for name in field_names]
		if self.field_names is not None:
			# A header group can't span a field that is no longer in the schedule.
			kept = set(self.field_names)
			self.header_groups = [
				group for group in self.header_groups if set(group['parameter_names']) <= kept
			]
			self.hidden_field_names &= kept
			self.sort_group_fields = [field for field in self.sort_group_fields if field['parameter'] in kept]
			self.filters = [rule for rule in getattr(self, 'filters', []) if rule['parameter'] in kept]
			for names in (getattr(self, 'sheet_repeat_columns', None), getattr(self, 'sheet_part_breaks', None)):
				if names is not None:
					names[:] = [name for name in names if name in kept]
		self.refresh_params()
		self._sync_section_uses()
		self.validate()

	def add_columns(self, param_names, after=None):
		"""Add catalog parameters as columns, after column ``after`` or at the end.
		Columns already in the schedule are left where they are. A column its section
		lists goes back in the section's order, wherever ``after`` says."""
		current = [param.name for param in self.params]
		added = [name for name in dict.fromkeys(param_names) if name not in current]
		for name in added:
			if self.catalog is None or self.catalog.get_column(name) is None:
				raise ValueError("Unknown parameter '{}' for schedule '{}'.".format(name, self.name))
		position = current.index(after) + 1 if after in current else len(current)
		order = current[:position] + added + current[position:]
		restored_hidden = set()
		for section, _use in self._used_sections():
			restored = set(added) & set(section.parameter_names)
			if not restored:
				continue
			restored_hidden |= restored & section.hidden_parameter_names
			block = [name for name in section.parameter_names if name in order]
			kept = [name for name in block if name not in restored]
			first = kept[0] if kept else block[0]
			others = [name for name in order if name not in block]
			position = sum(1 for name in order[:order.index(first)] if name not in block)
			order = others[:position] + block + others[position:]
		self._check_section_blocks(order)
		# Columns added inside a header group join it, as in Revit; a split group can't be loaded.
		for group in self.header_groups:
			names = group['parameter_names']
			span = sorted(order.index(name) for name in names if name in order)
			inside = [name for name in order[span[0]:span[-1] + 1] if name not in names] if span else []
			if inside and set(inside) <= set(added):
				names.extend(inside)
				names.sort(key=order.index)
		self.set_field_names(order)
		self.hidden_field_names |= restored_hidden

	# --- sections ---------------------------------------------------------

	def _used_sections(self):
		"""``(section, use)`` for each section this schedule links to."""
		if self.catalog is None:
			return []
		used = []
		for use in self.section_uses:
			section = self.catalog.get_section_by_guid(use['section_guid'])
			if section is not None:
				used.append((section, use))
		return used

	def _section_use(self, section_guid):
		return next((use for use in self.section_uses if use['section_guid'] == section_guid), None)

	def _section_groups(self, section_guid):
		return [group for group in self.header_groups if group.get('section_guid') == section_guid]

	def _prune_section_captions(self, section):
		"""A caption of its own for a band the section no longer has (renamed or removed there) goes."""
		captions = self.section_caption_overrides.get(section.guid)
		if not captions:
			return
		keys = {_band_key(caption, names) for caption, names in section.bands()}
		for key in [key for key in captions if key not in keys]:
			del captions[key]
		if not captions:
			del self.section_caption_overrides[section.guid]

	def section_band_caption(self, section_guid, caption, names):
		"""The caption this schedule shows for a section band: its own, or the section's."""
		return self.section_caption_overrides.get(section_guid, {}).get(_band_key(caption, names), caption)

	def set_section_group_caption(self, parameter_names, caption):
		"""Show ``caption`` over the section header group spanning exactly ``parameter_names`` in this
		schedule only; the section's own caption (or a blank) goes back to the section's
		(user, 2026-12-14). Returns the group."""
		names = list(parameter_names)
		group = next((group for group in self.header_groups
					  if group['parameter_names'] == names and group.get('section_guid')), None)
		if group is None:
			raise ValueError('No section header group spans exactly those headers.')
		section = self.catalog.get_section_by_guid(group['section_guid']) if self.catalog is not None else None
		if section is None:
			raise ValueError("Header group '{}' comes from a section that is no longer in the database.".format(
				group['caption']))
		section_caption = group.get('section_caption', group['caption'])
		band = next((band_names for band_caption, band_names in section.bands()
					 if band_caption == section_caption and set(names) <= set(band_names)), None)
		if band is None:
			raise ValueError("Header group '{}' isn't one of section '{}''s header groups.".format(
				section_caption, section.name))
		caption = (caption or '').strip()
		captions = self.section_caption_overrides.setdefault(section.guid, {})
		key = _band_key(section_caption, band)
		if not caption or caption == section_caption:
			captions.pop(key, None)
			group['caption'] = section_caption
			group.pop('section_caption', None)
		else:
			captions[key] = caption
			group['caption'] = caption
			group['section_caption'] = section_caption
		if not captions:
			del self.section_caption_overrides[section.guid]
		self.validate()
		return dict(group)

	def section_header_text(self, param_name):
		"""The header a section this schedule uses gives ``param_name``, or ``None``."""
		for section, use in self._used_sections():
			if param_name in section.parameter_names and param_name not in use['excluded']:
				text = section.header_texts.get(param_name)
				if text:
					return text
		return None

	def sections_through(self, section):
		"""The sections used here that are ``section`` or include it."""
		return [
			used for used, _use in self._used_sections()
			if used.guid == section.guid or section.guid in used.included_guids()
		]

	def _check_section_blocks(self, order):
		"""Raise ``ValueError`` if ``order`` splits a section or changes its order."""
		for section, _use in self._used_sections():
			issue = _section_block_issue(section, order)
			if issue:
				raise ValueError("{} Move all of its columns together, or change the order in the section.".format(issue))

	def _complete_section_block(self, section, order):
		"""``order`` with every column of ``section`` (user, 2026-12-23: a section comes whole), the
		missing ones put back in the section's order next to those it has. Returns ``(order, added)``;
		the caller hides the added ones."""
		names = section.parameter_names
		missing = [name for name in names if name not in order and self.catalog.get_column(name) is not None]
		if not missing:
			return order, []
		present = [name for name in order if name in names]
		others = [name for name in order if name not in names]
		position = sum(1 for name in order[:order.index(present[0])] if name not in names) if present else len(others)
		block = [name for name in names if name in present or name in missing]
		return others[:position] + block + others[position:], missing

	def _sync_section_uses(self):
		"""After the columns change: a section with none of its columns left is no longer used; one
		missing only some gets them back, hidden (a section comes whole, user 2026-12-23). Keeps each
		section's header group on its columns."""
		order = [param.name for param in self.params]
		for use in list(self.section_uses):
			section = self.catalog.get_section_by_guid(use['section_guid']) if self.catalog is not None else None
			if section is None and self.catalog is None:
				continue
			groups = self._section_groups(use['section_guid'])
			block = [name for name in section.parameter_names if name in order] if section is not None else []
			if not block:
				self.section_uses.remove(use)
				self.header_groups = [group for group in self.header_groups if group not in groups]
				continue
			use['excluded'] = []
			if self.field_names is not None:
				completed, added = self._complete_section_block(section, order)
				if added:
					self.field_names = completed
					self.hidden_field_names |= set(added)
					self.refresh_params()
					order = [param.name for param in self.params]
			if section is not None:
				self._prune_section_captions(section)
			bands = [
				(caption, self.section_band_caption(section.guid, caption, names), [name for name in names if name in order])
				for caption, names in section.bands()
			]
			bands = [band for band in bands if band[2]]
			if sorted(
				(group.get('section_caption', group['caption']), group['caption'], sorted(group['parameter_names']))
				for group in groups
			) == sorted((caption, shown, sorted(names)) for caption, shown, names in bands):
				continue
			self.header_groups = [group for group in self.header_groups if group not in groups]
			if not _section_block_issue(section, order):
				for caption, shown, names in bands:
					self.add_header_group(shown, names, section_guid=section.guid, section_caption=caption)

	def plan_section(self, section, excluded=None, after=None, previous=None, previous_headers=None,
					 gained_hidden=True):
		"""Work out what applying ``section`` would do here, changing nothing.

		``excluded`` lists the section's columns this schedule leaves out; by default, what it
		leaves out already. The block goes where its first column already is, otherwise after
		column ``after`` or at the end. A section used here that ``section`` includes is absorbed
		into it. ``previous`` is the section's columns before an edit, when they've changed, and
		``previous_headers`` its headers then. Raises ``ValueError`` if it can't be applied.

		Headers: a column shows the section's header (or, with none, the parameter's) unless this
		schedule has its own. A schedule header that is the parameter's, or what the section said
		before, isn't its own: it follows the section.
		"""
		if self.catalog is None:
			raise ValueError('A schedule needs a catalog to use a section.')
		use = self._section_use(section.guid)
		included = section.included_guids()
		absorbs = [other for other, _use in self._used_sections() if other.guid in included]
		# A section comes whole (user, 2026-12-23): ``excluded`` is no longer used.
		block = list(section.parameter_names)
		if not block:
			raise ValueError("Schedule '{}' would have no columns from section '{}'.".format(self.name, section.name))
		for name in block:
			if self.catalog.get_column(name) is None:
				raise ValueError("Unknown parameter '{}' in section '{}'.".format(name, section.name))
		current = [param.name for param in self.params]
		for other, other_use in self._used_sections():
			if other.guid == section.guid or other.guid in included:
				continue
			shared = (set(other.parameter_names) - set(other_use['excluded'])) & set(block)
			if shared:
				raise ValueError("Schedule '{}' already has {} in section '{}'.".format(
					self.name, ', '.join(sorted(shared)), other.name))

		linked = self.catalog.get_section_by_guid(section.guid) if use else None
		if previous is None:
			previous = set(linked.parameter_names) if linked is not None else set()
		if previous_headers is None:
			previous_headers = dict(linked.header_texts) if linked is not None else {}
		for other in absorbs:
			for name, text in other.header_texts.items():
				previous_headers.setdefault(name, text)
		removed = [name for name in current if name in previous and name not in block]
		others = [name for name in current if name not in removed and name not in block]
		first = next((name for name in current if name in block), None)
		if first is not None:
			position = sum(1 for name in current[:current.index(first)] if name in others)
		elif after in others:
			position = others.index(after) + 1
		else:
			position = len(others)
		order = others[:position] + block + others[position:]
		self._check_section_blocks_except(section, order)

		replaced, trimmed, dropped, groups = [], [], [], []
		block_names = set(block)
		already_used = self._section_use(section.guid) is not None
		for group in self.header_groups:
			if group.get('section_guid') == section.guid or group.get('section_guid') in included:
				continue
			names = [name for name in group['parameter_names'] if name not in removed]
			rest = [name for name in names if name not in block_names]
			if not rest and already_used and not group.get('section_guid'):
				# This schedule's own group inside a section it already uses stays through the section's
				# changes, if its columns are still side by side (user, 2026-12-14).
				inside = sorted((name for name in names if name in order), key=order.index)
				if inside and order.index(inside[-1]) - order.index(inside[0]) + 1 == len(inside):
					groups.append(dict(group, parameter_names=inside))
				else:
					dropped.append(group['caption'])
				continue
			if not rest:
				replaced.append(group['caption'])
				continue
			columns = sorted(order.index(name) for name in rest)
			if columns[-1] - columns[0] + 1 != len(columns):
				dropped.append(group['caption'])
				continue
			if len(rest) != len(group['parameter_names']):
				trimmed.append(group['caption'])
			groups.append(dict(group, parameter_names=sorted(rest, key=order.index)))
		captions = []
		for caption, names in section.bands():
			shown = self.section_band_caption(section.guid, caption, names)
			names = [name for name in names if name in block_names]
			if names:
				captions.append(shown)
				groups.append({
					'caption': shown, 'parameter_names': names,
					'top_row': 0, 'bottom_row': 0, 'section_guid': section.guid,
					**({'section_caption': caption} if shown != caption else {}),
				})

		# A section doesn't decide what its schedules show (user, 2026-12-10): a column the schedule
		# already has keeps its shown/hidden state. Columns it gains start hidden when it already has
		# some of the section (adopting a section, or a column added to it: user, 2026-12-23), so
		# nothing new shows on sheets; a schedule new to the section takes the section's hidden columns.
		gained = block_names - set(current)
		has_some = gained_hidden and bool(block_names & set(current))
		hidden = (self.hidden_field_names - set(removed)) | (gained if has_some else section.hidden_parameter_names & gained)
		kept = [name for name in current if name in order]
		new_kept = [name for name in order if name in current]
		local_headers = []
		header_texts = {}
		section_headers = section.header_texts
		for name in block:
			local = self.header_text_overrides.get(name)
			param = self.catalog.get_column(name)
			standard = section_headers.get(name) or param.header_text
			if local is None or local in (param.header_text, previous_headers.get(name), standard):
				header_texts[name] = section_headers.get(name)
			else:
				header_texts[name] = local
				local_headers.append((name, local, standard))
		return SectionChange(
			self, section,
			order=order,
			block=block,
			before=[name for name in current if name in block_names or name in removed],
			header_groups=groups,
			hidden=hidden,
			excluded=[],
			added=[name for name in block if name not in current],
			removed=removed,
			moved=[
				name for name in block
				if name in current and kept.index(name) != new_kept.index(name)
			],
			hidden_now=sorted(hidden - self.hidden_field_names),
			shown_now=sorted((self.hidden_field_names - hidden) - set(removed)),
			replaced=replaced,
			trimmed=trimmed,
			dropped=dropped,
			caption_changed=sorted(group['caption'] for group in self._section_groups(section.guid)) != sorted(captions),
			captions=captions,
			absorbs=absorbs,
			local_headers=local_headers,
			header_texts=header_texts,
			section_headers={name: section_headers[name] for name in block if name in section_headers},
			headers_changed=[
				name for name in block if (header_texts.get(name) or None) != self.header_text_overrides.get(name)
			],
		)

	def _check_section_blocks_except(self, section, order):
		for other, _use in self._used_sections():
			if other.guid != section.guid:
				issue = _section_block_issue(other, order)
				if issue:
					raise ValueError(issue)

	def apply_section_change(self, change, clear_headers=()):
		"""Commit a change from ``plan_section``. ``clear_headers`` lists columns to give back
		the parameter's own header."""
		for name in change.removed:
			self.header_text_overrides.pop(name, None)
			self.grid_column_width_overrides.pop(name, None)
			self.unit_format_overrides.pop(name, None)
			for param_overrides in self.family_overrides.values():
				param_overrides.pop(name, None)
		self.family_overrides = {
			family_name: param_overrides
			for family_name, param_overrides in self.family_overrides.items() if param_overrides
		}
		section_headers = getattr(change, 'section_headers', {})
		for name, text in getattr(change, 'header_texts', {}).items():
			if name in clear_headers:
				text = section_headers.get(name)
			if text:
				self.header_text_overrides[name] = text
			else:
				self.header_text_overrides.pop(name, None)
		for name in clear_headers:
			if name not in getattr(change, 'header_texts', {}):
				self.header_text_overrides.pop(name, None)
		self.field_names = list(change.order)
		self.header_groups = [dict(group, parameter_names=list(group['parameter_names'])) for group in change.header_groups]
		self.hidden_field_names = set(change.hidden)
		use = self._section_use(change.section.guid)
		if use is None:
			use = {'section_guid': change.section.guid, 'excluded': []}
			self.section_uses.append(use)
		use['excluded'] = list(change.excluded)
		absorbed = {other.guid for other in change.absorbs}
		self.section_uses = [other for other in self.section_uses if other['section_guid'] not in absorbed]
		for guid in absorbed:
			self.section_caption_overrides.pop(guid, None)
		self._prune_section_captions(change.section)
		self.refresh_params()
		self.validate()

	def apply_section(self, section, excluded=None, after=None, clear_headers=()):
		"""Use ``section`` in this schedule, or bring it back in line with the section."""
		self.apply_section_change(self.plan_section(section, excluded=excluded, after=after), clear_headers=clear_headers)

	def detach_section(self, section):
		"""Stop using ``section`` and keep its columns as ordinary ones."""
		use = self._section_use(section.guid)
		if use is None:
			return
		self.section_uses.remove(use)
		for group in self._section_groups(section.guid):
			del group['section_guid']

	def remove_section(self, section):
		"""Stop using ``section`` and take its columns out of the schedule."""
		if self._section_use(section.guid) is None:
			return
		current = {param.name for param in self.params}
		names = [name for name in section.parameter_names if name in current]
		# Stop using it first: removing some of a used section's columns would bring them back.
		self.detach_section(section)
		self.remove_columns(names)

	def move_columns(self, param_names, step):
		"""Move columns one place left (``step`` -1) or right (+1), keeping them in order.

		Returns ``False`` when they're already at that end. A column moved under a header group
		joins it and one moved out from under it leaves it (``regroup_after_move``). Raises
		``ValueError`` if the move would split a section or a header group.
		"""
		order = [param.name for param in self.params]
		moving = set(param_names) & set(order)
		indices = [index for index, name in enumerate(order) if name in moving]
		if not indices or (step < 0 and indices[0] == 0) or (step > 0 and indices[-1] == len(order) - 1):
			return False
		for index in (indices if step < 0 else reversed(indices)):
			if order[index + step] not in moving:
				order[index], order[index + step] = order[index + step], order[index]
		self._check_section_blocks(order)
		# A column moved under a header group joins it; one moved out from under it leaves it.
		regrouped = regroup_after_move(
			order, moving, [group['parameter_names'] for group in self.header_groups],
			fixed=lambda names: any(group.get('section_guid') for group in self.header_groups
								  if group['parameter_names'] is names))
		for group, names in zip(self.header_groups, regrouped):
			group['parameter_names'] = list(names)
		self.header_groups = [group for group in self.header_groups if group['parameter_names']]
		self.set_field_names(order)
		return True

	def section_blocks(self):
		"""``[(section, [column names])]``: each section this schedule links to, with its columns
		here, in column order (a section's columns sit together)."""
		order = [param.name for param in self.params]
		position = {name: index for index, name in enumerate(order)}
		blocks = []
		for section, use in self._used_sections():
			names = [name for name in section.parameter_names if name in position and name not in use['excluded']]
			if names:
				blocks.append((section, sorted(names, key=position.get)))
		blocks.sort(key=lambda block: position[block[1][0]])
		return blocks

	def column_units(self):
		"""The schedule's columns as the units that move together (user, 2026-12-23): each section
		block, each header group of the schedule's own, merged where they overlap, and every other
		column on its own. A list of lists of names, in column order."""
		order = [param.name for param in self.params]
		position = {name: index for index, name in enumerate(order)}
		spans = [(position[names[0]], position[names[-1]]) for _section, names in self.section_blocks()]
		for group in self.header_groups:
			indices = [position[name] for name in group['parameter_names'] if name in position]
			if indices and not group.get('section_guid'):
				spans.append((min(indices), max(indices)))
		spans.sort()
		merged = []
		for start, end in spans:
			if merged and start <= merged[-1][1]:
				merged[-1][1] = max(merged[-1][1], end)
			else:
				merged.append([start, end])
		units, index = [], 0
		for start, end in merged:
			units.extend([name] for name in order[index:start])
			units.append(order[start:end + 1])
			index = end + 1
		units.extend([name] for name in order[index:])
		return units

	def move_sections(self, param_names, step):
		"""Move each section holding one of ``param_names``, as a whole, one unit left (``step`` -1) or
		right (+1): past the next section, header group or single column (``column_units``). Other
		selected columns move with them. Returns ``False`` when they're already at that end."""
		selected = set(param_names)
		units = self.column_units()
		moving = [index for index, unit in enumerate(units) if selected & set(unit)]
		if not moving or (step < 0 and moving[0] == 0) or (step > 0 and moving[-1] == len(units) - 1):
			return False
		moving_set = set(moving)
		for index in (moving if step < 0 else reversed(moving)):
			if index + step not in moving_set:
				units[index], units[index + step] = units[index + step], units[index]
				moving_set.discard(index)
				moving_set.add(index + step)
		order = [name for unit in units for name in unit]
		self._check_section_blocks(order)
		if self.field_names is None:
			self.field_names = [param.name for param in self.params]
		self.set_field_names(order)
		return True

	def swap_column(self, old_name, new_name):
		"""Put parameter ``new_name`` in place of column ``old_name``. The column keeps its place,
		header group, hidden setting, width and sort levels; its header override and Schedule Default
		Values belonged to the old parameter, so they go. Raises ``ValueError``."""
		order = [param.name for param in self.params]
		if old_name not in order:
			raise ValueError("'{}' is not a column in schedule '{}'.".format(old_name, self.name))
		if new_name == old_name:
			return
		if new_name in order:
			raise ValueError("'{}' is already a column in schedule '{}'.".format(new_name, self.name))
		if self.catalog is None or self.catalog.get_column(new_name) is None:
			raise ValueError("Unknown parameter '{}' for schedule '{}'.".format(new_name, self.name))
		for section, _use in self._used_sections():
			if old_name in section.parameter_names:
				raise ValueError("'{}' comes from section '{}': change it in the section.".format(old_name, section.name))
			if new_name in section.parameter_names:
				raise ValueError("'{}' is in section '{}', which this schedule uses: add it with Add Parameter... "
								 "so it goes in the section's place.".format(new_name, section.name))
		if self.field_names is None:
			self.field_names = order  # columns from the families: fix them, so the swap holds
		self.header_text_overrides.pop(old_name, None)
		self.unit_format_overrides.pop(old_name, None)
		for param_overrides in self.family_overrides.values():
			param_overrides.pop(old_name, None)
		self.family_overrides = {name: overrides for name, overrides in self.family_overrides.items() if overrides}
		self._param_renamed(old_name, new_name)
		if getattr(self.catalog.get_column(new_name), 'is_combined', False):
			# Revit can't sort or group by a combined parameter.
			self.sort_group_fields = [field for field in self.sort_group_fields if field['parameter'] != new_name]
			self.filters = [rule for rule in self.filters if rule['parameter'] != new_name]
		self.refresh_params()
		self.validate()

	def remove_columns(self, param_names):
		"""Take columns out of the schedule, with their settings and Schedule Default Values."""
		if self.field_names is None:
			# Columns from the families: fix the rest so the removed ones stay out.
			self.field_names = [param.name for param in self.params]
		names = set(param_names)
		# All at once: removing a whole section's columns one by one would bring the rest back.
		self.field_names = [name for name in self.field_names if name not in names]
		for name in param_names:
			self._param_removed(name)
		self.validate()

	def set_field_hidden(self, param_name, hidden):
		"""Hide (or show) a column in the finished Revit schedule."""
		if param_name not in {param.name for param in self.params}:
			raise ValueError("'{}' is not a column in schedule '{}'.".format(param_name, self.name))
		if hidden:
			self.hidden_field_names.add(param_name)
		else:
			self.hidden_field_names.discard(param_name)

	def unit_format_for_column(self, param_name):
		"""The schedule override, parameter default, or ``None`` for Revit project defaults."""
		options = self.unit_format_overrides.get(param_name)
		if options is not None:
			return dict(options)
		param = next((candidate for candidate in self.params if candidate.name == param_name), None)
		options = getattr(param, 'unit_format', None)
		return dict(options) if options is not None else None

	def set_unit_format_override(self, param_name, options):
		"""Set one schedule column's format override, or clear it to inherit the parameter default."""
		param = next((candidate for candidate in self.params if candidate.name == param_name), None)
		if param is None:
			raise ValueError("'{}' is not a column in schedule '{}'.".format(param_name, self.name))
		if getattr(param, 'is_combined', False):
			raise ValueError("Combined column '{}' does not have a Revit unit format.".format(param_name))
		if options is None:
			self.unit_format_overrides.pop(param_name, None)
		else:
			options = Param._coerce_unit_format(options)
			_check_unit_format_fits(param.dtype, options, "'{}'".format(param_name))
			self.unit_format_overrides[param_name] = options
		self.validate()

	# --- sheet parts ---------------------------------------------------------------

	def set_sheet_parts(self, width, repeat=None, breaks=None):
		"""Split the finished schedule into sheet parts no wider than ``width`` inches (``None``:
		don't split). ``repeat`` lists the columns on every part (``None``: the tag column);
		``breaks`` the columns that start a new part (``None``: worked out from the width)."""
		if width is None or (isinstance(width, str) and not width.strip()):
			self.sheet_width = None
			self.sheet_repeat_columns = None
			self.sheet_part_breaks = None
			return
		self.sheet_width = Param._coerce_grid_column_width(width)
		self.sheet_repeat_columns = None if repeat is None else [_clean_name(name) for name in repeat]
		self.sheet_part_breaks = None if breaks is None else [_clean_name(name) for name in breaks]

	def _sheet_columns(self, columns=None):
		"""The columns sheet parts share out, as ``[(name, width in inches)]``: the finished
		schedule's shown columns, in order."""
		if columns is not None:
			return list(columns)
		return [
			(param.name, param.grid_column_width) for param in self.params
			if param.name not in self.hidden_field_names
			and (self.field_names is not None or param.name not in COMMON_PARAM_NAMES)
		]

	def default_repeat_columns(self, columns=None):
		"""The tag column: the first shown column with TAG in its name or header, else the first."""
		columns = self._sheet_columns(columns)
		if not columns:
			return []
		headers = {param.name: param.header_text or '' for param in self.params}
		for name, _width in columns:
			if 'tag' in name.casefold() or 'tag' in headers.get(name, '').casefold():
				return [name]
		return [columns[0][0]]

	def sheet_repeat_names(self, columns=None):
		columns = self._sheet_columns(columns)
		shown = {name for name, _width in columns}
		names = self.default_repeat_columns(columns) if self.sheet_repeat_columns is None else self.sheet_repeat_columns
		return [name for name in names if name in shown]

	def auto_sheet_part_breaks(self, columns=None):
		"""The columns that start parts 2, 3, ...: as much as fits the sheet width beside the repeated columns,
		in order, never breaking up a section or a header group (user, 2026-12-28): those move to the next part
		whole (``column_units``). One wider than a whole part is broken at the edges of the sections inside it,
		else column by column. A column wider than the room left gets a part of its own."""
		if self.sheet_width is None:
			return []
		columns = self._sheet_columns(columns)
		widths = dict(columns)
		repeat = set(self.sheet_repeat_names(columns))
		base = sum(width for name, width in columns if name in repeat)
		room = self.sheet_width - base
		shown = [name for name, _width in columns if name not in repeat]
		units = self._sheet_units(shown)
		breaks, used, started = [], 0.0, False

		def place(unit):
			nonlocal used, started
			width = sum(widths[name] for name in unit)
			if started and used + width > room + 1e-9:
				breaks.append(unit[0])
				used = 0.0
			used += width
			started = True

		for unit in units:
			if sum(widths[name] for name in unit) <= room + 1e-9 or len(unit) == 1:
				place(unit)
				continue
			# Wider than a whole part: its inner sections whole where they fit, else its columns one by one.
			for inner in self._sheet_inner_units(unit):
				if sum(widths[name] for name in inner) <= room + 1e-9:
					place(inner)
				else:
					for name in inner:
						place([name])
		return breaks

	def _sheet_units(self, shown):
		"""``shown`` (the columns sheet parts share out) grouped as they move: sections and header groups whole."""
		shown_set = set(shown)
		units = []
		for unit in self.column_units():
			names = [name for name in unit if name in shown_set]
			if names:
				units.append(names)
		placed = {name for unit in units for name in unit}
		# A column column_units doesn't know (e.g. passed in by a caller): on its own, in order.
		for name in shown:
			if name not in placed:
				units.append([name])
		order = {name: index for index, name in enumerate(shown)}
		return sorted(units, key=lambda unit: order[unit[0]])

	def _sheet_inner_units(self, unit):
		"""A section block wider than a sheet, as the blocks of the sections inside it and its own columns."""
		names = set(unit)
		block_section = next((section for section, block in self.section_blocks() if names & set(block)), None)
		if block_section is None or self.catalog is None:
			return [[name] for name in unit]
		inner = []
		for member in block_section.members:
			if isinstance(member, dict):
				included = self.catalog.get_section_by_guid(member['section'])
				part = [name for name in (included.parameter_names if included else []) if name in names]
			else:
				part = [member] if member in names else []
			if part:
				inner.append(part)
		placed = {name for part in inner for name in part}
		inner += [[name] for name in unit if name not in placed]
		order = {name: index for index, name in enumerate(unit)}
		return sorted(inner, key=lambda part: order[part[0]])

	def sheet_part_breaks_in_use(self, columns=None):
		if self.sheet_width is None:
			return []
		if self.sheet_part_breaks is None:
			return self.auto_sheet_part_breaks(columns)
		columns = self._sheet_columns(columns)
		repeat = set(self.sheet_repeat_names(columns))
		others = [name for name, _width in columns if name not in repeat]
		# A break on a column that is now hidden starts its part at the next shown column, so hiding a
		# column doesn't undo the split (2026-12-14: the MAU's parts vanished that way). A break on the
		# first column, a repeated one or one no longer in the schedule does nothing.
		shown = set(others)
		order = [param.name for param in self.params]
		breaks = set()
		for name in self.sheet_part_breaks:
			if name in shown:
				breaks.add(name)
			elif name in order:
				following = next((later for later in order[order.index(name) + 1:] if later in shown), None)
				if following is not None:
					breaks.add(following)
		return [name for name in others[1:] if name in breaks]

	def sheet_parts(self, columns=None):
		"""The parts, as ``[{"columns": [names shown, in order], "width": inches}]``; empty when the
		schedule isn't split or fits one part."""
		if self.sheet_width is None:
			return []
		columns = self._sheet_columns(columns)
		repeat = set(self.sheet_repeat_names(columns))
		breaks = set(self.sheet_part_breaks_in_use(columns))
		groups = [[]]
		for name, _width in columns:
			if name in repeat:
				continue
			if name in breaks and groups[-1]:
				groups.append([])
			groups[-1].append(name)
		if len(groups) < 2:
			return []
		widths = dict(columns)
		parts = []
		for group in groups:
			shown = [name for name, _width in columns if name in repeat or name in group]
			parts.append({'columns': shown, 'width': round(sum(widths[name] for name in shown), 4)})
		return parts

	def sheet_parts_summary(self):
		"""A line for the Schedule Settings box: "Not Split", "3 Parts on a 10.5 in Sheet", ..."""
		if self.sheet_width is None:
			return 'Not Split'
		count = len(self.sheet_parts())
		width = '{:g} in'.format(self.sheet_width)
		if count == 0:
			return 'Fits One {} Sheet: Not Split'.format(width)
		manual = '' if self.sheet_part_breaks is None else ' (Breaks Set by Hand)'
		return '{} Parts on a {} Sheet{}'.format(count, width, manual)

	# --- Sorting/Grouping ---------------------------------------------------------

	def sortable_column_names(self):
		"""Columns a level can sort by: every column, hidden ones too, but not combined parameters
		(Revit can't sort or group by those)."""
		return [param.name for param in self.params if not getattr(param, 'is_combined', False)]

	def _set_sorting_values(self, fields, show_grand_total, show_grand_total_title, show_grand_total_count,
							grand_total_title):
		# Settings that don't apply stay at Revit's defaults (as the add-in's DdmSorting does).
		data = normalized_sorting({
			'sort_group_fields': list(fields), 'show_grand_total': show_grand_total,
			'show_grand_total_title': show_grand_total_title, 'show_grand_total_count': show_grand_total_count,
			'grand_total_title': grand_total_title,
		})
		if len(data['sort_group_fields']) > MAX_SORT_GROUP_FIELDS:
			raise ValueError('Revit sorts by at most {} levels.'.format(MAX_SORT_GROUP_FIELDS))
		self.sort_group_fields = data['sort_group_fields']
		self.show_grand_total = data['show_grand_total']
		self.show_grand_total_title = data['show_grand_total_title']
		self.show_grand_total_count = data['show_grand_total_count']
		self.grand_total_title = data['grand_total_title']

	def set_sorting(self, sort_group_fields=(), show_grand_total=False, show_grand_total_title=True,
					show_grand_total_count=True, grand_total_title=None, itemize=None):
		"""Set the Sorting/Grouping tab: its levels sort by the schedule's own columns."""
		sortable = set(self.sortable_column_names())
		for field in sort_group_fields:
			name = _clean_optional(field.get('parameter'))
			if name is not None and name not in sortable:
				raise ValueError("Can't sort by '{}': it isn't a column of schedule '{}' that Revit can sort by."
								 .format(name, self.name))
		self._set_sorting_values(sort_group_fields, show_grand_total, show_grand_total_title,
								 show_grand_total_count, grand_total_title)
		if itemize is not None:
			self.itemize = bool(itemize)

	def sorting_dict(self):
		"""The Sorting/Grouping settings (but Itemize), as saved."""
		return {
			'sort_group_fields': [dict(field) for field in self.sort_group_fields],
			'show_grand_total': self.show_grand_total,
			'show_grand_total_title': self.show_grand_total_title,
			'show_grand_total_count': self.show_grand_total_count,
			'grand_total_title': self.grand_total_title,
		}

	# --- Filter ----------------------------------------------------------------------

	def filterable_column_names(self):
		"""Columns a rule can filter by: every column, hidden ones too, but not combined parameters (Revit's
		Filter tab lists the schedule's fields, and a combined parameter has no value to compare)."""
		return self.sortable_column_names()

	def _set_filter_values(self, filters, filter_by_sheet):
		rules = [schedule_filter(**rule) for rule in filters]
		if len(rules) > MAX_SCHEDULE_FILTERS - 1:
			raise ValueError('Revit filters by at most {} rules, and the first is the filter value.'.format(
				MAX_SCHEDULE_FILTERS))
		self.filters = rules
		self.filter_by_sheet = bool(filter_by_sheet)

	def set_filters(self, filters=(), filter_by_sheet=None):
		"""Set the Filter tab's rules (after the filter value's own) and, unless None, Filter by sheet."""
		filterable = set(self.filterable_column_names())
		for rule in filters:
			name = _clean_optional(rule.get('parameter'))
			if name is not None and name not in filterable:
				raise ValueError("Can't filter by '{}': it isn't a column of schedule '{}' that Revit can filter by."
								 .format(name, self.name))
		self._set_filter_values(list(filters), self.filter_by_sheet if filter_by_sheet is None else filter_by_sheet)

	def filters_dict(self):
		"""The Filter tab but the filter value: ``{"filters": [...], "filter_by_sheet"}``."""
		return {'filters': [dict(rule) for rule in self.filters], 'filter_by_sheet': self.filter_by_sheet}

	def filters_summary(self):
		"""A line for the Schedule Settings box."""
		return filters_summary(self.filters, self.filter_by_sheet)

	def sorting_summary(self):
		"""A line for the Schedule Settings box: "Sort by A, Then by B (Descending); Grand Totals; Itemized"."""
		return '{}; {}'.format(sorting_summary(self.sorting_dict()), 'Itemized' if self.itemize else 'Not Itemized')

	def family_param_names(self, fam):
		"""The schedule's columns that ``fam`` has, in schedule order."""
		names = [param.name for param in fam.params]
		if self.field_names is None:
			return names
		return [name for name in self.field_names if name in names]

	def override_family_param(self, family_name, param_name, **overrides):
		"""Override a parameter for one family in this schedule only. ``None`` clears."""
		self._validate_family_overrides(overrides)
		fam = self.get_family(family_name)
		if fam is None:
			raise ValueError("Family '{}' is not in schedule '{}'.".format(family_name, self.name))
		fam._find_param(param_name)
		family_overrides = self.family_overrides.setdefault(family_name, {})
		param_overrides = _merge_overrides(family_overrides.get(param_name, {}), overrides)
		if param_overrides:
			family_overrides[param_name] = param_overrides
		else:
			family_overrides.pop(param_name, None)
		if not family_overrides:
			self.family_overrides.pop(family_name, None)
		return self.resolved_family_param(fam, param_name)

	@classmethod
	def _validate_family_overrides(cls, overrides):
		Param.validate_overrides(overrides)
		not_allowed = set(overrides) - set(cls.FAMILY_OVERRIDABLE_ATTRIBUTES)
		if not_allowed:
			raise ValueError(
				'Only the value can be overridden in a schedule; {} belong to the family.'.format(
					', '.join(sorted(not_allowed)))
			)

	@property
	def resolved_filter_value(self):
		"""The IPS_GROUP_Schedule_Name value this schedule's families get and Revit filters on."""
		return self.filter_value or self.name

	def resolved_family_params(self, fam):
		"""``fam``'s parameters with family and then schedule overrides applied.

		The schedule filter value overrides IPS_GROUP_Schedule_Name for every family.
		"""
		schedule_overrides = self.family_overrides.get(fam.name, {})
		resolved = []
		for param in fam.resolved_params():
			overrides = dict(schedule_overrides.get(param.name, {}))
			if not param.instance_param and param.name != SCHEDULE_FILTER_PARAM:
				# A Type parameter's value is the family type's, the same in every schedule (user, 2026-12-28).
				overrides.pop('value', None)
			if param.name == SCHEDULE_FILTER_PARAM:
				overrides['value'] = self.resolved_filter_value
			resolved.append(param.with_overrides(**overrides))
		return resolved

	def resolved_family_param(self, fam, param_name):
		return next(param for param in self.resolved_family_params(fam) if param.name == param_name)

	def validate(self):
		self.status = 'Ready'
		self.validation_message = ''
		if not self.name:
			self.status = 'Error'
			self.validation_message = 'Schedule name is required.'
			return self

		issues = []
		order = [param.name for param in self.params]
		for caption in split_header_groups(order, self.header_groups):
			issues.append("Header group '{}' isn't over side-by-side columns; move its columns together or "
						  "remove the group".format(caption))
		for fam in self.fams:
			fam.validate()
			if fam.status == 'Error':
				issues.append(f"Family '{fam.name}': {fam.validation_message}")

		if self.field_names is not None:
			available = set(self._available_params())
			missing = [name for name in self.field_names if name not in available]
			if missing:
				issues.append('Field(s) not on any family in the schedule or in the catalog: {}'.format(
					', '.join(missing)))
			duplicates = sorted({name for name in self.field_names if self.field_names.count(name) > 1})
			if duplicates:
				issues.append('Duplicate field(s): {}'.format(', '.join(duplicates)))

		order = [param.name for param in self.params]
		for section, _use in self._used_sections():
			issue = _section_block_issue(section, order)
			if issue:
				issues.append(issue)

		for family_name, param_overrides in self.family_overrides.items():
			fam = self.get_family(family_name)
			if fam is None:
				issues.append("Overrides for family '{}', which is not in the schedule".format(family_name))
				continue
			family_names = {param.name for param in fam.params}
			for param_name in param_overrides:
				if param_name not in family_names:
					issues.append("Override for '{}' on family '{}', which doesn't have it".format(
						param_name, family_name))

		for param_name in self.unit_format_overrides:
			param = next((candidate for candidate in self.params if candidate.name == param_name), None)
			if param is None:
				issues.append("Unit format override for '{}', which isn't a schedule column".format(param_name))
			elif getattr(param, 'is_combined', False):
				issues.append("Unit format override for combined column '{}', which has no Revit unit format".format(
					param_name))
			elif not unit_format_fits(param.dtype, self.unit_format_overrides[param_name]):
				issues.append("Unit format override for '{}', a {} column, which can't use it".format(
					param_name, param.dtype))

		sortable = set(self.sortable_column_names())
		unsortable = [field['parameter'] for field in self.sort_group_fields if field['parameter'] not in sortable]
		if unsortable:
			issues.append('Sorts by {}, which {} a column it can sort by (edit Sorting/Grouping)'.format(
				', '.join(unsortable), "isn't" if len(unsortable) == 1 else "aren't"))
		unfilterable = [rule['parameter'] for rule in self.filters if rule['parameter'] not in sortable]
		if unfilterable:
			issues.append('Filters by {}, which {} a column it can filter by (edit Filter)'.format(
				', '.join(unfilterable), "isn't" if len(unfilterable) == 1 else "aren't"))

		if issues:
			self.status = 'Error'
			self.validation_message = '; '.join(issues)
		return self

	def _available_params(self):
		"""Parameters this schedule can show, by name: its families' parameters, then the
		catalog's. A schedule with chosen columns can stand alone, without families."""
		params_by_name = {}
		for fam in self.fams:
			for param in fam.resolved_params():
				params_by_name.setdefault(param.name, param)
		if self.field_names is not None and self.catalog is not None:
			catalog_columns = {param.name: param for param in self.catalog.params}
			catalog_columns.update({
				combined.name: combined for combined in self.catalog.combined_params
			})
			for name in self.field_names:
				if name not in params_by_name:
					# A combined parameter is only ever a chosen column.
					param = catalog_columns.get(name)
					if param is not None:
						params_by_name[name] = param
		return params_by_name

	def refresh_params(self):
		params_by_name = self._available_params()
		order = list(params_by_name) if self.field_names is None else [
			name for name in self.field_names if name in params_by_name
		]

		self.params = []
		for param_name in dict.fromkeys(order):
			param = params_by_name[param_name]
			param_overrides = {}
			if param.name in self.header_text_overrides:
				param_overrides['header_text'] = self.header_text_overrides[param.name]
			if param.name in self.grid_column_width_overrides:
				param_overrides['grid_column_width'] = self.grid_column_width_overrides[param.name]
			if param_overrides:
				param = param.with_overrides(**param_overrides)
			self.params.append(param)

	def add_header_group(self, caption, parameter_names, top_row=0, bottom_row=0, section_guid=None,
						 allow_split=False, section_caption=None):
		"""``allow_split``: loading a file whose group isn't side by side keeps it and flags the schedule,
		so the database still opens and the group can be fixed (user, 2026-12-14)."""
		clean_caption = '' if caption is None else str(caption).strip()
		if not clean_caption:
			raise ValueError('Header group caption is required.')

		group_parameter_names = [str(name).strip() for name in parameter_names]
		if not group_parameter_names or any(not name for name in group_parameter_names):
			raise ValueError('Header groups must include parameter names.')
		if len(group_parameter_names) != len(set(group_parameter_names)):
			raise ValueError('Header groups cannot include duplicate parameters.')

		parameter_order = []
		for param in self.params:
			if param.name not in parameter_order:
				parameter_order.append(param.name)
		missing_parameters = set(group_parameter_names) - set(parameter_order)
		if missing_parameters:
			raise ValueError('Parameter not found in schedule: {}'.format(
				', '.join(sorted(missing_parameters))))

		group_parameter_names.sort(key=parameter_order.index)
		column_indices = [parameter_order.index(name) for name in group_parameter_names]
		if column_indices[-1] - column_indices[0] + 1 != len(column_indices) and not allow_split:
			raise ValueError('Header group parameters must be contiguous in the schedule.')

		if not isinstance(top_row, int) or not isinstance(bottom_row, int):
			raise ValueError('Header group row bounds must be integers.')
		if top_row < 0 or bottom_row < top_row:
			raise ValueError('Header group row bounds are invalid.')

		group = {
			'caption': clean_caption,
			'parameter_names': group_parameter_names,
			'top_row': top_row,
			'bottom_row': bottom_row,
		}
		# Marks a group a section made, so changing the section can rebuild it.
		if section_guid:
			group['section_guid'] = section_guid
			# The section's own caption, when this schedule shows its own instead.
			if section_caption and section_caption != clean_caption:
				group['section_caption'] = section_caption
		self.header_groups.append(group)
		return dict(group)

	def rename_header_group(self, parameter_names, caption):
		"""Give the header group over exactly ``parameter_names`` a new caption and return it.

		Raises ``ValueError`` for a blank caption, when no group spans exactly those headers, or
		when the group comes from a section, which names its own header groups.
		"""
		clean_caption = '' if caption is None else str(caption).strip()
		if not clean_caption:
			raise ValueError('Header group caption is required.')
		names = list(parameter_names)
		group = next((group for group in self.header_groups if group['parameter_names'] == names), None)
		if group is None:
			raise ValueError('No header group spans exactly those headers.')
		if group.get('section_guid'):
			section = self.catalog.get_section_by_guid(group['section_guid']) if self.catalog is not None else None
			name = section.name if section is not None else 'a section'
			raise ValueError("Header group '{}' comes from section '{}'; change it there.".format(
				group['caption'], name))
		group['caption'] = clean_caption
		return dict(group)

	def remove_header_group(self, parameter_names):
		"""Remove the innermost header group around ``parameter_names`` and return it.

		Raises ``ValueError`` when no group holds all of them, or when that group comes from a
		section, which decides its own header groups.
		"""
		names = set(parameter_names)
		if not names:
			raise ValueError('Select a header in the group to remove first.')
		around = [group for group in self.header_groups if names <= set(group['parameter_names'])]
		if not around:
			raise ValueError('No header group holds all the selected headers.')
		group = min(around, key=lambda group: (len(group['parameter_names']), -group['top_row']))
		if group.get('section_guid'):
			section = self.catalog.get_section_by_guid(group['section_guid']) if self.catalog is not None else None
			name = section.name if section is not None else 'a section'
			raise ValueError("Header group '{}' comes from section '{}'; change it there.".format(
				group['caption'], name))
		self.header_groups.remove(group)
		return dict(group)

	def to_dict(self):
		"""Serialize the schedule.

		In a catalog, families are stored by name (the catalog stores them in
		full). A standalone schedule embeds its families.
		"""
		data = {'name': self.name, 'guid': self.guid}
		if self.catalog is not None:
			data['family_names'] = [fam.name for fam in self.fams]
		else:
			data['fams'] = [fam.to_dict() for fam in self.fams]
		data.update({
			'field_names': None if self.field_names is None else list(self.field_names),
			'family_overrides': {
				family_name: {param_name: dict(overrides) for param_name, overrides in param_overrides.items()}
				for family_name, param_overrides in self.family_overrides.items()
			},
			'header_text_overrides': dict(self.header_text_overrides),
			'grid_column_width_overrides': dict(self.grid_column_width_overrides),
			'header_groups': [
				{
					'caption': group['caption'],
					'parameter_names': list(group['parameter_names']),
					'top_row': group['top_row'],
					'bottom_row': group['bottom_row'],
					**({'section_guid': group['section_guid']} if group.get('section_guid') else {}),
					**({'section_caption': group['section_caption']} if group.get('section_caption') else {}),
				}
				for group in self.header_groups
			],
			'hidden_field_names': [param.name for param in self.params if param.name in self.hidden_field_names],
			'filter_value': self.filter_value,
			'itemize': self.itemize,
			**self.sorting_dict(),
			'view_template': self.view_template,
		})
		if self.filters:
			data['filters'] = [dict(rule) for rule in self.filters]
		if self.filter_by_sheet:
			data['filter_by_sheet'] = True
		if self.comments:
			data['comments'] = [
				{
					'id': comment['id'],
					'text': comment['text'],
					'created_by': comment['created_by'],
					'created_at': comment['created_at'],
					'modified_by': comment['modified_by'],
					'modified_at': comment['modified_at'],
					'deleted': comment['deleted'],
					'deleted_by': comment['deleted_by'],
					'deleted_at': comment['deleted_at'],
					'position': comment['position'],
					'history': [dict(event) for event in comment['history']],
				}
				for comment in self.comments
			]
		if self.sheet_width is not None:
			data['sheet_parts'] = {
				'width': self.sheet_width,
				'repeat': None if self.sheet_repeat_columns is None else list(self.sheet_repeat_columns),
				'breaks': None if self.sheet_part_breaks is None else list(self.sheet_part_breaks),
			}
		if self.unit_format_overrides:
			data['unit_format_overrides'] = {
				param_name: dict(options) for param_name, options in self.unit_format_overrides.items()
			}
		if self.section_uses:
			data['section_uses'] = [
				{'section_guid': use['section_guid'], 'excluded': list(use['excluded'])}
				for use in self.section_uses
			]
		if self.section_caption_overrides:
			data['section_caption_overrides'] = {
				guid: dict(captions) for guid, captions in self.section_caption_overrides.items()
			}
		return data

	@classmethod
	def from_dict(cls, data, catalog=None):
		fams = [Fam.from_dict(fam_data) for fam_data in data.get('fams', [])]
		for family_name in data.get('family_names', []):
			fam = catalog.get_family(family_name) if catalog is not None else None
			if fam is None:
				raise ValueError("Schedule '{}' uses unknown family '{}'.".format(data.get('name'), family_name))
			fams.append(fam)
		for use in data.get('section_uses', []):
			if catalog is None or catalog.get_section_by_guid(use.get('section_guid')) is None:
				raise ValueError("Schedule '{}' uses unknown section '{}'.".format(data.get('name'), use.get('section_guid')))
		return cls(
			section_uses=data.get('section_uses'),
			name=data.get('name'),
			fams=fams,
			header_text_overrides=data.get('header_text_overrides', {}),
			header_groups=data.get('header_groups', []),
			grid_column_width_overrides=data.get('grid_column_width_overrides', {}),
			unit_format_overrides=data.get('unit_format_overrides', {}),
			section_caption_overrides=data.get('section_caption_overrides', {}),
			catalog=catalog,
			field_names=data.get('field_names'),
			family_overrides=data.get('family_overrides', {}),
			hidden_field_names=data.get('hidden_field_names', []),
			filter_value=data.get('filter_value'),
			itemize=data.get('itemize', True),
			view_template=data.get('view_template'),
			guid=data.get('guid'),
			sort_group_fields=data.get('sort_group_fields', []),
			show_grand_total=data.get('show_grand_total', False),
			show_grand_total_title=data.get('show_grand_total_title', True),
			show_grand_total_count=data.get('show_grand_total_count', True),
			grand_total_title=data.get('grand_total_title'),
			comments=data.get('comments', []),
			sheet_parts=data.get('sheet_parts'),
			filters=data.get('filters', []),
			filter_by_sheet=data.get('filter_by_sheet', False),
		)

	def override_param(self, param_name, **overrides):
		Param.validate_overrides(overrides)
		matching_families = []
		for fam in self.fams:
			try:
				fam._find_param(param_name)
			except ValueError:
				continue
			matching_families.append(fam)

		if not matching_families and param_name not in {param.name for param in self.params}:
			raise ValueError('Parameter not found: {}'.format(param_name))

		if 'header_text' in overrides:
			header_text = overrides.pop('header_text')
			if header_text is None or not str(header_text).strip():
				self.header_text_overrides.pop(param_name, None)
			else:
				self.header_text_overrides[param_name] = str(header_text).strip()

		if 'grid_column_width' in overrides:
			grid_column_width = overrides.pop('grid_column_width')
			if grid_column_width is None:
				self.grid_column_width_overrides.pop(param_name, None)
			else:
				self.grid_column_width_overrides[param_name] = Param._coerce_grid_column_width(
					grid_column_width
				)

		for fam in matching_families:
			if overrides:
				fam.override_param(param_name, **overrides)

		self.refresh_params()
		return [
			param for param in self.params if param.name == param_name
		]

	def override_header_text(self, param_name, header_text):
		return self.override_param(param_name, header_text=header_text)

	def _param_renamed(self, old_name, new_name):
		"""Move schedule-level overrides and header groups to a renamed parameter."""
		if old_name in self.header_text_overrides:
			self.header_text_overrides[new_name] = self.header_text_overrides.pop(old_name)
		if old_name in self.grid_column_width_overrides:
			self.grid_column_width_overrides[new_name] = self.grid_column_width_overrides.pop(old_name)
		if old_name in self.unit_format_overrides:
			self.unit_format_overrides[new_name] = self.unit_format_overrides.pop(old_name)
		for group in self.header_groups:
			group['parameter_names'] = [
				new_name if name == old_name else name
				for name in group['parameter_names']
			]
		if self.field_names is not None:
			self.field_names = [new_name if name == old_name else name for name in self.field_names]
		for param_overrides in self.family_overrides.values():
			if old_name in param_overrides:
				param_overrides[new_name] = param_overrides.pop(old_name)
		if old_name in self.hidden_field_names:
			self.hidden_field_names.discard(old_name)
			self.hidden_field_names.add(new_name)
		for use in self.section_uses:
			use['excluded'] = [new_name if name == old_name else name for name in use['excluded']]
		for guid, captions in self.section_caption_overrides.items():
			renamed = {}
			for key, caption in captions.items():
				band_caption, _, names = key.partition('\x1f')
				renamed[_band_key(band_caption, [new_name if name == old_name else name
												  for name in names.split('\x1e')])] = caption
			self.section_caption_overrides[guid] = renamed
		for field in self.sort_group_fields:
			if field['parameter'] == old_name:
				field['parameter'] = new_name
		for rule in self.filters:
			if rule['parameter'] == old_name:
				rule['parameter'] = new_name
		for names in (self.sheet_repeat_columns, self.sheet_part_breaks):
			if names is not None:
				names[:] = [new_name if name == old_name else name for name in names]

	def _param_removed(self, param_name):
		if self.field_names is not None:
			self.set_field_names([name for name in self.field_names if name != param_name])
			if param_name in self.field_names:
				return  # a section's column: it came back, hidden (a section comes whole), with its settings
		for family_name in list(self.family_overrides):
			self.family_overrides[family_name].pop(param_name, None)
			if not self.family_overrides[family_name]:
				del self.family_overrides[family_name]
		self.header_text_overrides.pop(param_name, None)
		self.grid_column_width_overrides.pop(param_name, None)
		self.unit_format_overrides.pop(param_name, None)
		self.hidden_field_names.discard(param_name)
		# A level can't sort by a column the schedule no longer has.
		self.sort_group_fields = [field for field in self.sort_group_fields if field['parameter'] != param_name]
		self.filters = [rule for rule in self.filters if rule['parameter'] != param_name]
		for names in (self.sheet_repeat_columns, self.sheet_part_breaks):
			if names is not None and param_name in names:
				names.remove(param_name)
		self.refresh_params()
		self._sync_section_uses()

	def _family_renamed(self, old_name, new_name):
		if old_name in self.family_overrides:
			self.family_overrides[new_name] = self.family_overrides.pop(old_name)

	def rename_param(self, current_name, new_name, keep_guid=False):
		renamed = []
		for fam in self.fams:
			try:
				fam._find_param(current_name)
			except ValueError:
				# Already renamed through a shared catalog parameter?
				if any(param.name == new_name for param in fam.params):
					renamed.append(fam)
				continue

			fam.rename_param(current_name, new_name, keep_guid=keep_guid)
			renamed.append(fam)

		if not renamed:
			raise ValueError('Parameter not found: {}'.format(current_name))

		# In a catalog, the rename already reached every schedule.
		if self.catalog is None:
			self._param_renamed(current_name, new_name)

		self.refresh_params()
		return [
			param for param in self.params if param.name == new_name
		]


class Catalog(object):
	"""Owns parameter definitions, families and schedules, and validates them together."""

	def __init__(self):
		self.params = []
		self.families = []
		self.schedules = []
		self.sections = []
		# Schedule columns joining several parameters (CombinedParam).
		self.combined_params = []
		# A section being previewed, by GUID: lookups see it instead of the saved one.
		self._proposed_sections = {}
		# Code (abbreviation) of each client, country, category, ... by name: {'client': {name: code}, ...}.
		self.codes = {kind: {} for kind in CODED_KINDS}
		# How family names are built: [{'term', 'use', 'prefix', 'suffix'}, ...] (FAMILY_NAME_TERMS).
		self.family_name_format = [dict(part) for part in DEFAULT_FAMILY_NAME_FORMAT]
		self.param_name_format = [dict(part) for part in DEFAULT_PARAM_NAME_FORMAT]

	# --- lookups ----------------------------------------------------------

	def param_names(self):
		return {param.name for param in self.params}

	def known_names(self):
		"""Every name a formula in this catalog may reference."""
		names = self.param_names() | COMMON_PARAM_NAMES | REVIT_BUILTIN_PARAM_NAMES
		for fam in self.families:
			names.update(param.name for param in fam.params)
		return frozenset(names)  # hashable: formula tokenizing is cached by it

	def formula_issues(self, formula, param_name=None, families=()):
		"""Why ``formula`` can't be the formula of parameter ``param_name``; empty when it can.

		Checks what validation would flag as an error: the syntax, names that aren't parameters,
		the parameter using itself, text in a formula for a parameter that isn't Text, and, for
		each of ``families``, parameters the family doesn't have. A blank formula is fine: it
		means no formula.
		"""
		formula = '' if formula is None else str(formula).strip()
		if not formula:
			return []
		known = self.known_names()
		issues = check_syntax(tokenize(formula, known))
		referenced, unknown = scan_references(formula, known)
		if unknown:
			issues.append('Not a parameter: {}'.format(', '.join(sorted(unknown))))
		if param_name and param_name in referenced:
			issues.append("A formula can't use its own parameter, '{}'.".format(param_name))
		param = self.get_param(param_name) if param_name else None
		# Text is a quoted string or joining with &; a length like 2' 6" is a number.
		has_text = any(
			token.kind == 'STRING' or (token.kind == 'OP' and token.text == '&')
			for token in tokenize(formula, known)
		)
		dtype_row = get_dtype_row(param.dtype) if param is not None else None
		if has_text and dtype_row is not None and dtype_row['Data Types'] != 'Text':
			issues.append(
				"Text (quotation marks or &) can only go in a formula for a Text parameter; "
				"'{}' is {}.".format(param.name, param.dtype)
			)
		for fam in families:
			missing = sorted(referenced - {fam_param.name for fam_param in fam.params})
			if missing:
				issues.append("Family '{}' doesn't have: {}".format(fam.name, ', '.join(missing)))
		if param_name and not issues:
			# Each family has its own formulas (its overrides); without families, the parameters'.
			contexts = [
				({param.name: param.formula for param in fam.resolved_params()}, " in family '{}'".format(fam.name))
				for fam in families
			] or [({param.name: param.formula for param in self.params}, '')]
			for formulas, where in contexts:
				loop = find_formula_loop(dict(formulas, **{param_name: formula}), param_name, known)
				if loop:
					issues.append(describe_formula_loop(loop)[:-1] + where + '.')
					break
		return issues

	def get_param(self, name):
		return next((param for param in self.params if param.name == name), None)

	def get_combined_param(self, name):
		return next((combined for combined in self.combined_params if combined.name == name), None)

	def get_column(self, name):
		"""What a schedule column named ``name`` shows: a parameter or a combined parameter."""
		return self.get_param(name) or self.get_combined_param(name)

	def column_present(self, name, names):
		"""Whether columns ``names`` already give column ``name``: it is among them, or it is a
		combined parameter and all its parts are."""
		if name in names:
			return True
		combined = self.get_combined_param(name)
		return combined is not None and bool(combined.parts) and set(combined.parameter_names) <= set(names)

	def get_family(self, name):
		return next((fam for fam in self.families if fam.name == name), None)

	def get_schedule(self, name):
		return next((schedule for schedule in self.schedules if schedule.name == name), None)

	def get_section(self, name):
		return next((section for section in self.sections if section.name == name), None)

	def get_section_by_guid(self, guid):
		proposed = self._proposed_sections.get(guid)
		if proposed is not None:
			return proposed
		return next((section for section in self.sections if section.guid == guid), None)

	@contextlib.contextmanager
	def proposing(self, proposed):
		"""While previewing: sections that include ``proposed`` resolve with it, not the saved one."""
		self._proposed_sections = {proposed.guid: proposed}
		try:
			yield
		finally:
			self._proposed_sections = {}

	def sections_including(self, section):
		"""Every section with ``section`` inside it, at any depth."""
		return [other for other in self.sections if section.guid in other.included_guids()]

	def linker_tag_parameter_names(self):
		"""Every parameter in a section marked Linker Tag Set, in section order."""
		names = []
		for section in self.sections:
			if section.linker_tag_set:
				# Never the schedule name (user, 2026-12-28): data schedules show primaries only, so linked copies
				# mustn't copy it from their primary.
				names.extend(name for name in section.parameter_names
							 if name not in names and name != SCHEDULE_FILTER_PARAM)
		return names

	def linker_family(self, fam, tag_names=None):
		"""How ``fam`` takes part in linking, or ``None`` when it has no Linker ID parameter:
		``{'role', 'prefix', 'tag_parameters', 'set'}``.

		The primary, which holds an item's design data, is a Detail Item family with parameters beyond
		its tag values, the Linker ID and the common parameters. Every other linker family (the 3D
		model element, a tag-only copy on another diagram) is linked. ``fam.linker_role`` overrides
		this for exceptions, such as the generic boxes on utility distribution diagrams, which are
		Detail Items that link to an item's primary; ``set`` says it did.
		"""
		names = [param.name for param in fam.params]
		if LINKER_PARAMETER not in names:
			return None
		if tag_names is None:
			tag_names = self.linker_tag_parameter_names()
		tags = [name for name in tag_names if name in names]
		# Every family has the common parameters (schedule name, IPS_GROUP flags); they aren't design data.
		others = [
			name for name in names
			if name != LINKER_PARAMETER and name not in tags and name not in COMMON_PARAM_NAMES
		]
		if fam.linker_role in LINKER_ROLES:
			role = fam.linker_role
		elif fam.category == LINKER_PRIMARY_CATEGORY and others:
			role = LINKER_PRIMARY
		else:
			role = LINKER_LINKED
		prefix = (fam.category_2_code or fam.category_1_code or LINKER_DEFAULT_PREFIX).strip().upper()
		return {
			'role': role,
			'prefix': prefix or LINKER_DEFAULT_PREFIX,
			'tag_parameters': tags,
			'set': fam.linker_role in LINKER_ROLES,
		}

	def linker_families(self):
		"""``{family name: linker_family(...)}`` for every family with the Linker ID parameter."""
		tag_names = self.linker_tag_parameter_names()
		found = {}
		for fam in self.families:
			info = self.linker_family(fam, tag_names)
			if info is not None:
				found[fam.name] = info
		return found

	# --- section edits started from a schedule (user, 2026-12-11) ----------------

	def section_owning(self, section, param_name):
		"""The section, ``section`` or one inside it at any depth, that lists ``param_name`` itself."""
		if param_name in section.own_parameter_names:
			return section
		for inner in section.included_sections():
			found = self.section_owning(inner, param_name)
			if found is not None:
				return found
		return None

	def section_of_column(self, schedule, param_name):
		"""The section ``schedule`` uses that holds its column ``param_name`` (the one listing it
		itself, inside the linked one), or ``None``."""
		for section, use in schedule._used_sections():
			if param_name in section.parameter_names and param_name not in use['excluded']:
				return self.section_owning(section, param_name)
		return None

	def set_section_header(self, section, param_name, text):
		"""Give ``param_name`` the header ``text`` in ``section`` (blank, or the parameter's own
		header, removes the section's), and update every schedule using it."""
		texts = dict(section.own_header_texts)
		text = '' if text is None else str(text).strip()
		if text and text != self.get_column(param_name).header_text:
			texts[param_name] = text
		else:
			texts.pop(param_name, None)
		self.update_section(section, header_texts=texts)

	def move_in_section(self, section, param_names, step, shown=None):
		"""Move ``param_names``, which ``section`` lists itself, one place left (``step`` -1) or right
		(+1) in the section, and update every schedule using it. ``shown`` are the columns a
		schedule has: the move passes one of those (or an included section), not a column the
		schedule leaves out. Returns ``False`` when they're already at that end of the section."""
		moving = [name for name in param_names if name in section.own_parameter_names]
		if not moving or len(moving) != len(set(param_names)):
			raise ValueError("Only columns that section '{}' lists itself can be moved in it.".format(section.name))
		members = list(section.members)
		indices = [index for index, member in enumerate(members) if member in moving]
		ends = (indices[0], indices[-1])
		edge = ends[0] if step < 0 else ends[1]
		neighbors = range(edge - 1, -1, -1) if step < 0 else range(edge + 1, len(members))
		target = next((index for index in neighbors
					   if members[index] not in moving
					   and (shown is None or isinstance(members[index], dict) or members[index] in shown)), None)
		if target is None:
			return False
		block = [members[index] for index in indices]
		rest = [member for member in members if member not in moving]
		anchor = members[target]
		position = rest.index(anchor) + (0 if step < 0 else 1)
		self.update_section(section, members=rest[:position] + block + rest[position:])
		return True

	def section_group_source(self, section, caption, param_names):
		"""Where a schedule's header group ``caption`` over ``param_names`` comes from in
		``section``: ``(section it's in, None)`` for a caption over a whole section, or ``(section,
		group)`` for one of its own groups. ``(None, None)`` if it isn't found."""
		names = set(param_names)
		if section.caption == caption and names <= set(section.parameter_names):
			return section, None
		for group in section.header_groups:
			if group['caption'] == caption and names <= set(group['parameter_names']):
				return section, group
		if section.caption is None:
			for inner in section.included_sections():
				found = self.section_group_source(inner, caption, param_names)
				if found[0] is not None:
					return found
		return None, None

	def change_section_group(self, section, group, caption):
		"""Rename a header group in ``section`` (``group`` ``None`` means its caption over all
		columns), or remove it when ``caption`` is blank, and update every schedule using it."""
		caption = (caption or '').strip() or None
		if group is None:
			self.update_section(section, caption=caption)
			return
		groups = []
		for own in section.header_groups:
			if own is group:
				if caption is None:
					continue
				own = dict(own, caption=caption)
			groups.append(dict(own, parameter_names=list(own['parameter_names'])))
		self.update_section(section, header_groups=groups)

	def complete_section_blocks(self):
		"""Give every schedule all of each section it uses (user, 2026-12-23: a section comes whole).
		Columns an older database left out come back hidden. Returns ``[(schedule name, section name,
		[columns brought back])]``."""
		brought = []
		for schedule in self.schedules:
			for section, use in schedule._used_sections():
				had = set(use.get('excluded') or ())
				use['excluded'] = []
				if schedule.field_names is None:
					continue
				order = [param.name for param in schedule.params]
				completed, added = schedule._complete_section_block(section, order)
				if added:
					schedule.field_names = completed
					schedule.hidden_field_names |= set(added)
					schedule.refresh_params()
					# The section's header groups cover the columns brought back.
					schedule._sync_section_uses()
					brought.append((schedule.name, section.name, added))
				elif had:
					brought.append((schedule.name, section.name, []))
		return brought

	def schedules_using(self, section):
		"""The schedules that use ``section``, directly or through a section that includes it."""
		return [schedule for schedule in self.schedules if schedule.sections_through(section)]

	# --- sections ---------------------------------------------------------

	def add_section(self, name, members=(), **kwargs):
		section = ScheduleSection(name, members, **kwargs)
		section.catalog = self
		self._check_section_definition(section)
		section.catalog = None
		self._register_section(section)
		return section

	def _check_section_definition(self, section):
		"""Raise ``ValueError`` for an unknown parameter or section, a loop or a repeated column."""
		names = section.parameter_names
		unknown = [name for name in names if self.get_column(name) is None]
		if unknown:
			raise ValueError("Unknown parameter(s) for section '{}': {}".format(section.name, ', '.join(unknown)))
		repeated = sorted({name for name in names if names.count(name) > 1})
		if repeated:
			raise ValueError("Section '{}' would list a parameter twice: {}".format(section.name, ', '.join(repeated)))
		issue = section.band_issue()
		if issue:
			raise ValueError("Section '{}': {}".format(section.name, issue))

	def plan_section_update(self, section, proposed):
		"""What changing ``section`` to ``proposed`` (from ``section.edited``) would do: a list of
		``SectionChange``, one per schedule and section it uses that has ``section`` inside.
		``change.section`` says which that is. Changes nothing."""
		self._check_section_name_free(proposed.name, ignore=section)
		previous = {other.guid: set(other.parameter_names) for other in self.sections}
		previous_headers = {other.guid: dict(other.header_texts) for other in self.sections}
		changes = []
		with self.proposing(proposed):
			self._check_section_definition(proposed)
			for other in self.sections_including(section):
				self._check_section_definition(other)
			for schedule in self.schedules:
				for used in schedule.sections_through(section):
					changes.append(schedule.plan_section(
						used, previous=previous[used.guid], previous_headers=previous_headers[used.guid]))
		return changes

	def commit_section_update(self, section, proposed, changes, clear_headers=None):
		"""Change ``section`` to ``proposed`` and apply ``changes``, the accepted ones from
		``plan_section_update``. A schedule with no accepted change keeps its columns, and stops
		using the section that reached it. ``clear_headers`` maps schedule name to columns."""
		accepted = {(change.schedule.name, change.section.guid) for change in changes}
		for schedule in self.schedules:
			for used in schedule.sections_through(section):
				if (schedule.name, used.guid) not in accepted:
					schedule.detach_section(used)
		# The definition first: applying a change validates the schedule against its section.
		section.name = proposed.name
		section.caption = proposed.caption
		section.members = [dict(member) if isinstance(member, dict) else member for member in proposed.members]
		section.own_hidden = set(proposed.own_hidden)
		section.header_groups = [dict(group, parameter_names=list(group['parameter_names'])) for group in proposed.header_groups]
		section.linker_tag_set = proposed.linker_tag_set
		section.own_header_texts = dict(proposed.own_header_texts)
		for change in changes:
			change.schedule.apply_section_change(change, (clear_headers or {}).get(change.schedule.name, ()))

	def add_section_group(self, section, caption, param_names):
		"""Add header group ``caption`` to ``section`` over ``param_names`` and every column of the section
		between them (a schedule may leave some out), and update every schedule using it."""
		caption = (caption or '').strip()
		if not caption:
			raise ValueError('Header group caption is required.')
		names = section.parameter_names
		indices = [names.index(name) for name in param_names if name in names]
		if len(indices) != len(set(param_names)):
			raise ValueError("Those columns aren't all in section '{}'.".format(section.name))
		span = names[min(indices):max(indices) + 1]
		groups = [dict(group, parameter_names=list(group['parameter_names'])) for group in section.header_groups]
		groups.append({'caption': caption, 'parameter_names': span})
		self.update_section(section, header_groups=groups)

	def update_section(self, section, **changes):
		"""Change ``section`` and every schedule using it."""
		proposed = section.edited(**changes)
		self.commit_section_update(section, proposed, self.plan_section_update(section, proposed))

	def remove_section(self, name):
		"""Delete a section. Schedules using it keep its columns as ordinary ones, and sections
		including it take in its members, so their columns stay the same."""
		section = self.get_section(name)
		if section is None:
			raise ValueError('Section not found: {}'.format(name))
		including = self.sections_including(section)
		for schedule in self.schedules:
			schedule.detach_section(section)
		for other in including:
			members = []
			for member in other.members:
				if member == {'section': section.guid}:
					members.extend(section.members)
					other.own_hidden |= section.own_hidden
					for param_name, text in section.own_header_texts.items():
						other.own_header_texts.setdefault(param_name, text)
					if not other.caption:
						other.header_groups.extend(
							{'caption': caption, 'parameter_names': list(columns)}
							for caption, columns in section.bands()
						)
				else:
					members.append(member)
			other.members = members
		self.sections.remove(section)
		section.catalog = None
		# Its caption went with it, so the header groups of those sections may change.
		for other in including:
			for schedule in self.schedules:
				if schedule._section_use(other.guid) is not None:
					schedule.apply_section(other)
		return section

	def _drop_empty_sections(self):
		"""After a parameter is removed: a section with nothing left goes, and leaves those including it."""
		empty = [section for section in self.sections if not section.members]
		while empty:
			for section in empty:
				self.sections.remove(section)
				section.catalog = None
				for other in self.sections:
					other.members = [member for member in other.members if member != {'section': section.guid}]
			empty = [section for section in self.sections if not section.members]

	# --- building ---------------------------------------------------------

	def add_param(self, name, dtype, **kwargs):
		return Param(name, dtype, catalog=self, **kwargs)

	# --- combined parameters ----------------------------------------------

	def add_combined_param(self, name, parts=(), **kwargs):
		"""Define a combined parameter. Add it to schedules as a column, or to a section."""
		self._check_combined_parts(name, [_clean_combined_part(part) for part in parts])
		return CombinedParam(name, parts, catalog=self, **kwargs)

	def _check_combined_parts(self, name, parts):
		if not parts:
			raise ValueError("Combined parameter '{}' needs at least one parameter.".format(name))
		unknown = [part['parameter'] for part in parts if self.get_param(part['parameter']) is None]
		if unknown:
			raise ValueError("Unknown parameter(s) for combined parameter '{}': {}".format(name, ', '.join(unknown)))

	def remove_combined_param(self, name):
		"""Delete a combined parameter: it leaves every schedule and section that lists it."""
		combined = self.get_combined_param(name)
		if combined is None:
			raise ValueError('Combined parameter not found: {}'.format(name))
		self.combined_params.remove(combined)
		combined.catalog = None
		self._column_removed(name)
		return combined

	def schedules_with_column(self, name):
		return [schedule for schedule in self.schedules if name in {param.name for param in schedule.params}]

	def recorded_param_units(self):
		"""Every Units term recorded on a parameter."""
		return {
			param._name_terms['units'] for param in self.params
			if param._name_terms is not None and param._name_terms['units']
		}

	def set_param_name_format(self, name_format):
		"""Set the shared parameter name format: a list of {'term', 'use', 'prefix', 'suffix'}."""
		self.param_name_format = self._clean_name_format(name_format, PARAM_NAME_TERMS, 'parameter')

	def param_term_values(self, term):
		"""The values of name term ``term`` across the catalog's parameters, sorted for a dropdown."""
		known_units = self.recorded_param_units()
		values = set()
		for param in self.params:
			terms = param._name_terms if param.has_name_terms else split_param_name(param.name, known_units)
			if terms and terms[term]:
				values.add(terms[term])
		return sorted(values, key=str.lower)

	def add_family(self, name, param_names=(), **kwargs):
		params = []
		for param_name in param_names:
			param = self.get_param(param_name)
			if param is None:
				raise ValueError("Unknown parameter '{}' for family '{}'.".format(param_name, name))
			params.append(param)
		return Fam(name=name, params=params, catalog=self, **kwargs)

	def add_schedule(self, name, family_names=(), **kwargs):
		fams = []
		for family_name in family_names:
			fam = self.get_family(family_name)
			if fam is None:
				raise ValueError("Unknown family '{}' for schedule '{}'.".format(family_name, name))
			fams.append(fam)
		return Schedule(name=name, fams=fams, catalog=self, **kwargs)

	def remove_param(self, name):
		"""Remove a parameter definition and detach it from every family."""
		param = self.get_param(name)
		if param is None:
			raise ValueError('Parameter not found: {}'.format(name))
		self.params.remove(param)
		param.catalog = None
		for fam in self.families:
			if param in fam.params:
				fam.params.remove(param)
				fam.overrides.pop(name, None)
		# A combined parameter loses that part; with none left, it shows as an error.
		for combined in self.combined_params:
			combined.parts = [part for part in combined.parts if part['parameter'] != name]
		self._column_removed(name)
		return param

	def _column_removed(self, name):
		"""A parameter or combined parameter is gone: sections and schedules drop it."""
		for section in self.sections:
			if name in section.members:
				section.members.remove(name)
				section.own_hidden.discard(name)
				section.own_header_texts.pop(name, None)
			for group in section.header_groups:
				if name in group['parameter_names']:
					group['parameter_names'].remove(name)
			section.header_groups = [group for group in section.header_groups if group['parameter_names']]
		self._drop_empty_sections()
		for schedule in self.schedules:
			schedule._param_removed(name)

	def remove_family(self, name):
		fam = self.get_family(name)
		if fam is None:
			raise ValueError('Family not found: {}'.format(name))
		self.families.remove(fam)
		fam.catalog = None
		for schedule in self.schedules:
			if fam in schedule.fams:
				schedule.remove_family(name)
		return fam

	# --- codes and family names -------------------------------------------

	def names(self, kind):
		"""Every client (country, Category 1, ...) name with a code or used by a family, sorted."""
		used = {getattr(fam, kind) for fam in self.families if getattr(fam, kind)}
		return sorted(set(self.codes[kind]) | used, key=str.lower)

	def code(self, kind, name):
		"""The code of client (country, category, ...) ``name``; ``''`` when it has none."""
		return self.codes[kind].get(name, '') if name else ''

	def set_code(self, kind, name, code):
		"""Add client (country, Category 1, ...) ``name`` or change its code.

		Codes are unique per kind, except category codes (2D, 3D), which categories share.
		"""
		name = (name or '').strip()
		code = (code or '').strip()
		label = CODE_LABELS[kind]
		if not name:
			raise ValueError('{} name is required.'.format(label))
		if code and kind in CODE_KINDS:
			for other_name, other_code in self.codes[kind].items():
				if other_name != name and other_code.lower() == code.lower():
					raise ValueError("{} code '{}' is already used by '{}'.".format(label, code, other_name))
		self.codes[kind][name] = code
		return code

	def set_family_name_format(self, name_format):
		"""Set the shared family name format: a list of {'term', 'use', 'prefix', 'suffix'}."""
		self.family_name_format = self._clean_name_format(name_format, FAMILY_NAME_TERMS, 'family')

	@staticmethod
	def _clean_name_format(name_format, known_terms, kind):
		terms = {term for term, _label in known_terms}
		cleaned = []
		for part in name_format:
			if part.get('term') not in terms:
				raise ValueError("Unknown {} name term: {}".format(kind, part.get('term')))
			cleaned.append({
				'term': part['term'], 'use': bool(part.get('use', True)),
				'prefix': str(part.get('prefix') or ''), 'suffix': str(part.get('suffix') or ''),
			})
		# Terms the format doesn't mention go at the end, unused.
		listed = {part['term'] for part in cleaned}
		cleaned.extend(
			{'term': term, 'use': False, 'prefix': '', 'suffix': ''}
			for term, _label in known_terms if term not in listed
		)
		return cleaned

	def build_family_name(self, fam, name_format=None):
		"""``fam``'s name from the name format: each used, non-blank term with its prefix and
		suffix, except that the first term in the name has no prefix."""
		return _join_name_terms(
			name_format or self.family_name_format,
			lambda term: str(getattr(fam, term) or '').strip(),
		)

	def copy_name(self, name):
		"""A free name for a copy of schedule ``name``: ``name Copy``, then ``name Copy 2``, ..."""
		candidate = '{} Copy'.format(name)
		number = 2
		while self.get_schedule(candidate) is not None:
			candidate = '{} Copy {}'.format(name, number)
			number += 1
		return candidate

	def is_type_value(self, family_name, param_name):
		"""Whether ``param_name`` is a Type parameter in family ``family_name`` (its own Instance or Type
		included), so its value is the family type's, not a schedule's. The schedule filter parameter isn't:
		each schedule sets it."""
		fam = self.get_family(family_name)
		if fam is None or param_name == SCHEDULE_FILTER_PARAM:
			return False
		param = next((item for item in fam.resolved_params() if item.name == param_name), None)
		return param is not None and not param.instance_param

	def move_type_values_to_families(self):
		"""Schedule Default Values on Type parameters become the family's own value (user, 2026-12-28: a type
		value is the same in every schedule, and the RF Tools export takes the family's). One whose family
		already has another value, or that schedules disagree on, stays where it is (Revit never used it).
		Returns ``[(family, parameter, value)]`` moved."""
		moved = []
		for schedule in self.schedules:
			for family_name, overrides in list(schedule.family_overrides.items()):
				for param_name, attributes in list(overrides.items()):
					if 'value' not in attributes or not self.is_type_value(family_name, param_name):
						continue
					fam = self.get_family(family_name)
					value = attributes['value']
					own = fam.overrides.get(param_name, {})
					if 'value' in own and own['value'] != value:
						continue
					others = {other.family_overrides.get(family_name, {}).get(param_name, {}).get('value', value)
							  for other in self.schedules}
					if len(others) > 1:
						continue
					if 'value' not in own:
						fam.override_param(param_name, value=value)
						moved.append((family_name, param_name, value))
					del attributes['value']
					if not attributes:
						del overrides[param_name]
				if not overrides:
					del schedule.family_overrides[family_name]
		for schedule in self.schedules:
			schedule.refresh_params()
		return moved

	def remove_family_param(self, family_name, param_name):
		"""Take ``param_name`` out of family ``family_name`` (the parameter stays in the database), with the
		family's own settings for it and its Schedule Default Values for it on every schedule (user,
		2026-12-28). Raises ``ValueError`` for a common parameter."""
		fam = self.get_family(family_name)
		if fam is None:
			raise ValueError('Family not found: {}'.format(family_name))
		fam.remove_param(param_name)
		for schedule in self.schedules:
			overrides = schedule.family_overrides.get(family_name)
			if overrides and param_name in overrides:
				del overrides[param_name]
				if not overrides:
					del schedule.family_overrides[family_name]
			if fam in schedule.fams:
				schedule.refresh_params()

	def family_copy_name(self, name):
		"""A free name for a copy of family ``name``: ``name Copy``, then ``name Copy 2``, ..."""
		candidate = '{} Copy'.format(name)
		number = 2
		while self.get_family(candidate) is not None:
			candidate = '{} Copy {}'.format(name, number)
			number += 1
		return candidate

	def duplicate_family(self, name, new_name, on_schedules=False):
		"""Copy family ``name`` as ``new_name``, right after it in the list, and return the copy (user,
		2026-12-28). The copy has the family's codes, categories, description, Linker role, parameters and its
		own overrides (Default Values, Formulas, Group Under, Instance or Type). With ``on_schedules`` it also
		joins the schedules the family is on, with the same Schedule Default Values there."""
		fam = self.get_family(name)
		if fam is None:
			raise ValueError('Family not found: {}'.format(name))
		new_name = _clean_name(new_name, 'Family')
		self._check_family_name_free(new_name)
		params = [param if param.catalog is not None else copy.deepcopy(param) for param in fam.custom_params]
		copied = Fam(
			name=new_name, client=fam.client, country=fam.country, description=fam.description,
			category=fam.category, params=params, overrides=copy.deepcopy(fam.overrides), catalog=self,
			category_1=fam.category_1, category_2=fam.category_2, linker_role=fam.linker_role,
		)
		self.families.remove(copied)
		self.families.insert(self.families.index(fam) + 1, copied)
		if on_schedules:
			for schedule in self.schedules:
				if fam in schedule.fams:
					schedule.add_family(copied)
					if name in schedule.family_overrides:
						schedule.family_overrides[new_name] = copy.deepcopy(schedule.family_overrides[name])
		return copied

	def duplicate_schedule(self, name, new_name):
		"""Copy schedule ``name`` as ``new_name``, right after it in the list, and return the copy.

		The copy has everything the original has (columns, families, overrides, header groups,
		hidden columns, sections used, settings) and its own GUID, so Revit makes it a new schedule.
		"""
		schedule = self.get_schedule(name)
		if schedule is None:
			raise ValueError('Schedule not found: {}'.format(name))
		new_name = '' if new_name is None else str(new_name).strip()
		if not new_name:
			raise ValueError('Schedule name is required.')
		self._check_schedule_name_free(new_name)
		data = schedule.to_dict()
		data['name'] = new_name
		data['guid'] = None
		copy = Schedule.from_dict(data, catalog=self)
		self.schedules.remove(copy)
		self.schedules.insert(self.schedules.index(schedule) + 1, copy)
		return copy

	def remove_schedule(self, name):
		schedule = self.get_schedule(name)
		if schedule is None:
			raise ValueError('Schedule not found: {}'.format(name))
		self.schedules.remove(schedule)
		schedule.catalog = None
		return schedule

	def rename_param(self, current_name, new_name, keep_guid=False):
		param = self.get_param(current_name)
		if param is None:
			raise ValueError('Parameter not found: {}'.format(current_name))
		return param.rename(new_name, keep_guid=keep_guid)

	# --- overrides --------------------------------------------------------

	def apply_override(self, location, param_name, **overrides):
		"""Set (or, with ``None`` values, clear) overrides at one location.

		A location is ``(family_name, None)`` for the family everywhere, or
		``(family_name, schedule_name)`` for that family in one schedule only.
		"""
		family_name, schedule_name = location
		if schedule_name is not None and 'value' in overrides and self.is_type_value(family_name, param_name):
			# A Type parameter's value is the family type's (user, 2026-12-28): it goes to the family itself, the
			# same in every schedule, and so to the RF Tools export.
			value_only = {'value': overrides.pop('value')}
			self.get_family(family_name).override_param(param_name, **value_only)
			if not overrides:
				for schedule in self.schedules:
					schedule.refresh_params()
				return None
		if schedule_name is None:
			fam = self.get_family(family_name)
			if fam is None:
				raise ValueError('Family not found: {}'.format(family_name))
			result = fam.override_param(param_name, **overrides)
		else:
			schedule = self.get_schedule(schedule_name)
			if schedule is None:
				raise ValueError('Schedule not found: {}'.format(schedule_name))
			result = schedule.override_family_param(family_name, param_name, **overrides)
		for schedule in self.schedules:
			schedule.refresh_params()
		return result

	def resolved_value(self, location, param_name, attribute='value'):
		"""The effective value of ``attribute`` at a location, after overrides."""
		family_name, schedule_name = location
		fam = self.get_family(family_name)
		if fam is None:
			raise ValueError('Family not found: {}'.format(family_name))
		if schedule_name is None:
			params = fam.resolved_params()
		else:
			params = self.get_schedule(schedule_name).resolved_family_params(fam)
		param = next((param for param in params if param.name == param_name), None)
		if param is None:
			raise ValueError("Family '{}' has no parameter '{}'.".format(family_name, param_name))
		return getattr(param, attribute)

	# --- registration (called by the model constructors) -----------------

	def _check_param_name_free(self, name, ignore=None):
		name = _clean_name(name)
		if any(param is not ignore and param.name == name for param in self.params):
			raise ValueError("Parameter '{}' already exists.".format(name))
		# A schedule column name means one thing.
		if any(combined is not ignore and combined.name == name for combined in self.combined_params):
			raise ValueError("A combined parameter is already called '{}'.".format(name))

	def _check_column_name_free(self, name, ignore=None):
		self._check_param_name_free(name, ignore=ignore)

	def _register_combined_param(self, combined):
		self._check_column_name_free(combined.name)
		if any(other.guid == combined.guid for other in self.combined_params):
			combined.guid = str(uuid.uuid4())
		combined.catalog = self
		self.combined_params.append(combined)

	def _check_family_name_free(self, name, ignore=None):
		if any(fam is not ignore and fam.name == name for fam in self.families):
			raise ValueError("Family '{}' already exists.".format(name))

	def _check_schedule_name_free(self, name, ignore=None):
		if any(schedule is not ignore and schedule.name == name for schedule in self.schedules):
			raise ValueError("Schedule name '{}' already exists.".format(name))

	def _register_param(self, param):
		self._check_param_name_free(param.name)
		param.catalog = self
		self.params.append(param)

	def _register_family(self, fam):
		self._check_family_name_free(fam.name)
		fam.catalog = self
		self.families.append(fam)

	def _register_schedule(self, schedule):
		if schedule.name is not None:
			self._check_schedule_name_free(schedule.name)
		# A shared GUID (a hand-edited file) would make two schedules fight over one Revit schedule.
		if any(other.guid == schedule.guid for other in self.schedules):
			schedule.guid = str(uuid.uuid4())
		schedule.catalog = self
		self.schedules.append(schedule)

	def _check_section_name_free(self, name, ignore=None):
		if any(section is not ignore and section.name == name for section in self.sections):
			raise ValueError("Section name '{}' already exists.".format(name))

	def _register_section(self, section):
		self._check_section_name_free(section.name)
		# A shared GUID (a hand-edited file) would link schedules to the wrong section.
		if self.get_section_by_guid(section.guid) is not None:
			section.guid = str(uuid.uuid4())
		section.catalog = self
		self.sections.append(section)

	def _param_renamed(self, old_name, new_name):
		for combined in self.combined_params:
			for part in combined.parts:
				if part['parameter'] == old_name:
					part['parameter'] = new_name
		for section in self.sections:
			section.members = [new_name if member == old_name else member for member in section.members]
			for group in section.header_groups:
				group['parameter_names'] = [new_name if name == old_name else name for name in group['parameter_names']]
			if old_name in section.own_hidden:
				section.own_hidden.discard(old_name)
				section.own_hidden.add(new_name)
			if old_name in section.own_header_texts:
				section.own_header_texts[new_name] = section.own_header_texts.pop(old_name)
		known_names = self.known_names() | {old_name}
		for param in self.params:
			if param.formula:
				param.formula = rename_reference(param.formula, old_name, new_name, known_names)
		for fam in self.families:
			fam._param_renamed(old_name, new_name, known_names)
		for schedule in self.schedules:
			schedule._param_renamed(old_name, new_name)
			schedule.refresh_params()

	def _family_renamed(self, old_name, new_name):
		for schedule in self.schedules:
			schedule._family_renamed(old_name, new_name)

	# --- validation -------------------------------------------------------

	def validate(self):
		"""Validate everything; return ``(kind, name, message)`` for each error."""
		issues = []
		for param in self.params:
			param.validate()
			if param.status == 'Error':
				issues.append(('parameter', param.name, param.validation_message))
		for fam in self.families:
			fam.validate()
			if fam.status == 'Error':
				issues.append(('family', fam.name, fam.validation_message))
		for combined in self.combined_params:
			combined.validate()
			if combined.status == 'Error':
				issues.append(('combined parameter', combined.name, combined.validation_message))
		for schedule in self.schedules:
			schedule.validate()
			if schedule.status == 'Error':
				issues.append(('schedule', schedule.name, schedule.validation_message))
		return issues

	# --- persistence ------------------------------------------------------

	def to_dict(self):
		return {
			'version': CATALOG_FORMAT_VERSION,
			'params': [param.to_dict() for param in self.params],
			'families': [fam.to_dict() for fam in self.families],
			'schedules': [schedule.to_dict() for schedule in self.schedules],
			**{key: dict(self.codes[kind]) for kind, key in _CODE_KEYS.items()},
			'family_name_format': [dict(part) for part in self.family_name_format],
			'param_name_format': [dict(part) for part in self.param_name_format],
			**({'sections': [section.to_dict() for section in self.sections]} if self.sections else {}),
			**({'combined_params': [combined.to_dict() for combined in self.combined_params]}
			   if self.combined_params else {}),
		}

	@classmethod
	def from_dict(cls, data):
		version = data.get('version')
		if version not in READABLE_CATALOG_FORMAT_VERSIONS:
			raise ValueError('Unsupported catalog format version: {}'.format(version))

		catalog = cls()
		for kind, key in _CODE_KEYS.items():
			for name, code in (data.get(key) or {}).items():
				catalog.set_code(kind, name, code)
		if data.get('family_name_format'):
			catalog.set_family_name_format(data['family_name_format'])
		if data.get('param_name_format'):
			catalog.set_param_name_format(data['param_name_format'])
		for param_data in data.get('params', []):
			Param.from_dict(param_data, catalog=catalog)
		for fam_data in data.get('families', []):
			Fam.from_dict(fam_data, catalog=catalog)
		# Before sections and schedules, which list them as columns.
		for combined_data in data.get('combined_params', []):
			CombinedParam.from_dict(combined_data, catalog=catalog)
		for section_data in data.get('sections', []):
			ScheduleSection.from_dict(section_data, catalog=catalog)
		# After all are loaded: a section can include one listed later.
		for section in catalog.sections:
			catalog._check_section_definition(section)
		for schedule_data in data.get('schedules', []):
			Schedule.from_dict(schedule_data, catalog=catalog)
		catalog.complete_section_blocks()
		catalog.move_type_values_to_families()
		# An older file may hold a schedule format its column's type can't use; Revit would refuse it.
		for schedule in catalog.schedules:
			for param in schedule.params:
				options = schedule.unit_format_overrides.get(param.name)
				if options is not None and not getattr(param, 'is_combined', False) \
						and not unit_format_fits(param.dtype, options):
					del schedule.unit_format_overrides[param.name]
		return catalog

	def save(self, path, extra=None):
		"""Write the catalog as JSON. ``extra`` is stored alongside, untouched."""
		data = self.to_dict()
		if extra:
			data['extra'] = extra
		path = os.path.abspath(path)
		os.makedirs(os.path.dirname(path), exist_ok=True)
		temp_path = path + '.tmp'
		with open(temp_path, 'w', encoding='utf-8') as handle:
			json.dump(data, handle, indent=2, ensure_ascii=False)
			handle.write('\n')
		os.replace(temp_path, path)
		return path

	@classmethod
	def load(cls, path):
		"""Read a catalog saved with ``save``. Returns ``(catalog, extra)``."""
		with open(path, encoding='utf-8') as handle:
			data = json.load(handle)
		return cls.from_dict(data), data.get('extra', {})
