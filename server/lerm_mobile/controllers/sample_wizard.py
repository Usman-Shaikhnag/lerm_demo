# -*- coding: utf-8 -*-
"""Add and edit samples from the phone, through the lab's own sample wizard.

Thin on purpose: each request opens the lab's wizard exactly as the web's button
does (the SRF's "new sample" operation, the sample's "edit" operation), fills it
field by field running the lab's own onchanges after each one (the same
`onchange()` the web form calls), then presses the lab's own button. Every rule
(which products, which parameters, what is required, what gets created or
written) stays in the lab's code. Nothing here names a lab.

Requests (shapes follow components/AddEditSampleWizard.tsx in the app):
  /mobile/sample_wizard_data {srf_id, discipline_id?, group_id?, material_id?}
      -> {success, data: {disciplines, groups, materials, grades, sizes, parameters,
                          lab_locations: [{id, name}], grade_required,
                          values: {casting, parameter_ids, lab_location_id},
                          required_fields: [{name, label, type, value, options?}]}}
  /mobile/add_sample    {srf_id, <screen fields>, sample_qty, extra_values?}
      -> {success, message, sample_ids} | {success: False, error}
  /mobile/update_sample {sample_id, <screen fields>, extra_values?}
      -> {success, message, sample_id} | {success: False, error}
"""
import logging

from odoo import fields as odoo_fields, http
from odoo.exceptions import AccessError, MissingError, UserError, ValidationError
from odoo.http import request
from odoo.tools.safe_eval import datetime as safe_datetime, safe_eval, time as safe_time

from .features import lab_provides
from .sample_form import (added_samples_domain, extra_required_fields,
                          merge_values, view_fields, wizard_entries)

_logger = logging.getLogger(__name__)

SRF_MODEL = 'lerm.civil.srf'
SAMPLE_MODEL = 'lerm.srf.sample'
OPEN_ADD = 'open_new_sample_add_wizard'      # on the SRF, the web's "New Sample" button
OPEN_EDIT = 'edit_sample'                     # on the sample, the web's "Edit" button
PRESS_ADD = 'add_sample'                      # the wizard's footer buttons
PRESS_EDIT = 'edit_current_sample'

# wizard field -> list in the wizard data
OPTION_LISTS = [
    ('discipline_id', 'disciplines'),
    ('group_id', 'groups'),
    ('material_id', 'materials'),
    ('grade_id', 'grades'),
    ('size_id', 'sizes'),
    ('parameters', 'parameters'),
    ('lab_location', 'lab_locations'),
]
CASCADE_KEYS = ('discipline_id', 'group_id', 'material_id')
LAB_ERRORS = (UserError, ValidationError, AccessError, MissingError)
NOT_WRITTEN = {'id', 'display_name', 'create_uid', 'create_date', 'write_uid', 'write_date'}


class LabRefused(Exception):
    """A readable reason the request can't go ahead, shown to the user as is."""


def _empty(value):
    return value is None or value is False or value == '' or value == []


class LabWizard:
    """The lab's wizard as the web form holds it: values, onchanges, buttons."""

    def __init__(self, env, action, active):
        if not isinstance(action, dict) or not action.get('res_model') or action['res_model'] not in env:
            raise LabRefused("The lab's operation did not open a form.")
        ctx = action.get('context') or {}
        if isinstance(ctx, str):
            ctx = safe_eval(ctx, {'uid': env.uid, 'context': dict(env.context)})
        self.env = env
        self.ctx = dict(env.context)
        self.ctx.update(ctx)
        self.ctx.update(active_id=active.id, active_ids=active.ids, active_model=active._name)
        self.model = env[action['res_model']].with_context(self.ctx)
        view_id = action.get('view_id') or False
        if isinstance(view_id, (list, tuple)):
            view_id = view_id[0]
        arch = self.model.get_views([(view_id, 'form')])['views']['form']['arch']
        self.view = view_fields(arch)
        mf = self.model._fields
        self.types = {name: f.type for name, f in mf.items()}
        # Every field, not just the visible ones: view expressions (domains,
        # modifiers) refer to helper fields the view hides.
        self.spec = {name: {} for name, f in mf.items()
                     if name not in NOT_WRITTEN and f.type != 'one2many'}
        # empty x2many values are left out of a first onchange answer
        self.state = {name: ([] if self.types[name] == 'many2many' else False) for name in self.spec}
        self.record = self.model.browse(action.get('res_id') or [])
        if self.record and self.record.exists():
            [values] = self.record.web_read(self.spec)
            values.pop('id', None)
        else:                                   # a new form: defaults + their onchanges
            self.record = self.model.browse()
            values = self.model.onchange({}, [], self.spec).get('value') or {}
        merge_values(self.state, values, self.types)

    # -- filling the form -------------------------------------------------
    def _payload(self):
        payload = {}
        for name in self.spec:
            value = self.state.get(name, False)
            if self.types[name] in ('many2many', 'one2many'):
                value = [(6, 0, list(value or []))]
            payload[name] = value
        return payload

    def _same(self, name, value):
        current = self.state.get(name)
        if self.types.get(name) in ('many2many', 'one2many'):
            return set(current or []) == set(value or [])
        if _empty(current) and _empty(value):
            return True
        return current == value

    def set(self, name, value):
        """Set one field as a person would, then run the lab's onchanges for it."""
        if name not in self.spec or self._same(name, value):
            return
        self.state[name] = value
        target = self.record if self.record else self.model
        result = target.onchange(self._payload(), [name], self.spec) or {}
        merge_values(self.state, result.get('value'), self.types)

    def fill(self, entries):
        for name, value in entries:
            self.set(name, value)

    # -- what the screen shows --------------------------------------------
    def _eval_context(self):
        ctx = dict(self.state)
        ctx.update(context=self.ctx, uid=self.env.uid, datetime=safe_datetime, time=safe_time,
                   context_today=lambda: odoo_fields.Date.context_today(self.model),
                   current_date=odoo_fields.Date.to_string(odoo_fields.Date.context_today(self.model)))
        return ctx

    def _eval(self, expr, default, strict=False):
        """Evaluate a view expression on the form's values, as the web client does.

        `strict`: a domain that can't be evaluated is an error, never "no filter".
        """
        if not isinstance(expr, str) or not expr.strip():
            return default
        try:
            return safe_eval(expr, self._eval_context())
        except Exception as e:
            _logger.warning("mobile sample wizard: cannot evaluate %r: %s", expr, e)
            if strict:
                raise LabRefused("Cannot work out the lab's choices (%s)." % expr)
            return default

    def _domain(self, name):
        field = self.model._fields[name]
        domain = field.domain
        if callable(domain):
            domain = domain(self.model)
        domain = list(self._eval(domain, [], strict=True)) if isinstance(domain, str) else list(domain or [])
        return domain + list(self._eval(self.view.get(name, {}).get('domain'), [], strict=True))

    def options(self, name):
        """The records the web form offers for a relational field, [{id, name}]."""
        field = self.model._fields.get(name)
        if not field or not field.comodel_name:
            return []
        ctx = self._eval(self.view.get(name, {}).get('context'), {}) or {}
        comodel = self.env[field.comodel_name].with_context(**ctx)
        return [{'id': r.id, 'name': r.display_name} for r in comodel.search(self._domain(name))]

    def required_fields(self):
        """Fields the lab's wizard requires that the screen doesn't collect."""
        mf = self.model._fields
        info = {n: {'type': f.type, 'required': f.required} for n, f in mf.items()}
        out = []
        for name in extra_required_fields(info, self.view):
            field = mf[name]
            entry = {'name': name, 'label': field.string, 'type': field.type,
                     'value': self.state.get(name, False)}
            if field.type == 'selection':
                entry['options'] = [{'id': k, 'name': v}
                                    for k, v in field._description_selection(self.env)]
            elif field.type == 'many2one':
                entry['options'] = self.options(name)
            out.append(entry)
        return out

    def missing_required(self):
        """Labels of required fields still empty, as the web form would refuse to save."""
        mf = self.model._fields
        missing = []
        for name, field in mf.items():
            if name in NOT_WRITTEN or field.type == 'one2many':
                continue
            attrs = self.view.get(name)
            if attrs is None:
                required = field.required and not field.compute and field.default is None
            else:
                if self._eval(attrs.get('invisible'), False) or self._eval(attrs.get('readonly'), False):
                    continue
                required = field.required or bool(self._eval(attrs.get('required'), False))
            if required and _empty(self.state.get(name)):
                missing.append(field.string or name)
        return missing

    # -- pressing the lab's button ----------------------------------------
    def _writable(self):
        mf = self.model._fields
        vals = {}
        for name, value in self.state.items():
            field = mf.get(name)
            if (not field or name in NOT_WRITTEN or field.type == 'one2many'
                    or (field.compute and not field.inverse)):
                continue
            vals[name] = [(6, 0, list(value or []))] if field.type == 'many2many' else value
        return vals

    def press(self, button):
        missing = self.missing_required()
        if missing:
            raise LabRefused("Please fill in: %s." % ", ".join(missing))
        if self.record:
            self.record.write(self._writable())
            wizard = self.record
        else:
            wizard = self.model.create(self._writable())
        return getattr(wizard.with_context(self.ctx), button)()


def _record(env, model, raw_id, label):
    try:
        rec_id = int(raw_id or 0)
    except (TypeError, ValueError):
        rec_id = 0
    if not rec_id:
        raise LabRefused("%s is required." % label)
    record = env[model].browse(rec_id)
    if not record.exists():
        raise LabRefused("%s %s not found." % (label, rec_id))
    return record


def _error_text(e):
    if isinstance(e, LAB_ERRORS) and e.args:
        return str(e.args[0])
    return str(e) or type(e).__name__


def _answer(work):
    """Run `work` in a savepoint; lab errors roll back and come back readable."""
    env = request.env
    if not lab_provides(env, 'add_edit_sample'):
        return {'success': False, 'error': 'Adding and editing samples is not supported by this server.'}
    try:
        with env.cr.savepoint():
            return work(env)
    except LabRefused as e:
        return {'success': False, 'error': str(e)}
    except LAB_ERRORS as e:
        return {'success': False, 'error': _error_text(e)}
    except Exception as e:
        _logger.exception("mobile sample wizard failed")
        return {'success': False, 'error': _error_text(e)}


class MobileSampleWizardController(http.Controller):

    @http.route('/mobile/sample_wizard_data', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def sample_wizard_data(self, **params):
        def work(env):
            srf = _record(env, SRF_MODEL, params.get('srf_id'), 'SRF')
            form = LabWizard(env, getattr(srf, OPEN_ADD)(), srf)
            form.fill(wizard_entries({k: params[k] for k in CASCADE_KEYS if params.get(k)}))
            data = {key: form.options(name) for name, key in OPTION_LISTS}
            data['grade_required'] = bool(form.state.get('grade_required'))
            data['values'] = {
                'casting': bool(form.state.get('casting')),
                'parameter_ids': list(form.state.get('parameters') or []),
                'lab_location_id': form.state.get('lab_location') or False,
            }
            data['required_fields'] = form.required_fields()
            return {'success': True, 'data': data}
        return _answer(work)

    @http.route('/mobile/add_sample', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def add_sample(self, **params):
        def work(env):
            srf = _record(env, SRF_MODEL, params.get('srf_id'), 'SRF')
            form = LabWizard(env, getattr(srf, OPEN_ADD)(), srf)
            form.fill(wizard_entries(params))
            Sample = env[SAMPLE_MODEL]
            last = Sample.search([], order='id desc', limit=1).id or 0
            form.press(PRESS_ADD)
            sample_fields = {n: (f.type, f.comodel_name) for n, f in Sample._fields.items()}
            added = Sample.search(added_samples_domain(
                sample_fields, SRF_MODEL, srf.id, env.uid, env.cr.now(), last), order='id')
            return {'success': True, 'message': '%d sample(s) added.' % len(added),
                    'sample_ids': added.ids}
        return _answer(work)

    @http.route('/mobile/update_sample', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def update_sample(self, **params):
        def work(env):
            sample = _record(env, SAMPLE_MODEL, params.get('sample_id'), 'Sample')
            form = LabWizard(env, getattr(sample, OPEN_EDIT)(), sample)
            form.fill(wizard_entries({k: v for k, v in params.items() if k != 'sample_qty'}))
            form.press(PRESS_EDIT)
            return {'success': True, 'message': 'Sample updated.', 'sample_id': sample.id}
        return _answer(work)
