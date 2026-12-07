# -*- coding: utf-8 -*-
"""How the app's add/edit-sample screen maps onto the lab's own sample wizard.

Pure Python (no Odoo import) so it can be tested offline. The Odoo side lives in
sample_wizard.py: it fills the lab's wizard field by field, running the lab's
onchanges after each one as the web form does, then presses the lab's button.
Nothing here names a lab.
"""
import xml.etree.ElementTree as ET

# What the screen sends -> the wizard field it fills, in the order a person
# fills the web form (each step's onchanges may reset or prefill later ones).
SCREEN_FIELDS = [
    ('discipline_id', 'discipline_id'),
    ('group_id', 'group_id'),
    ('material_id', 'material_id'),
    ('lab_location_id', 'lab_location'),
    ('casting', 'casting'),
    ('parameter_ids', 'parameters'),
    ('grade_id', 'grade_id'),
    ('size_id', 'size_id'),
    ('days_casting', 'days_casting'),
    ('date_casting', 'date_casting'),
    ('brand', 'brand'),
    ('sample_condition', 'sample_condition'),
    ('scope', 'scope'),
    ('sample_description', 'sample_description'),
    ('sample_qty', 'sample_qty'),
]
SCREEN_WIZARD_FIELDS = {field for _, field in SCREEN_FIELDS}
CASTING_ONLY = ('days_casting', 'date_casting')

# Wizard fields that tie it to the SRF/sample; never taken from the app.
CONTEXT_FIELDS = {'srf_id', 'sample', 'is_update', 'edit_mode', 'sample_id'}


def _as_id(value):
    if isinstance(value, dict):
        return value.get('id')
    if isinstance(value, (list, tuple)) and value and isinstance(value[0], int):
        return value[0]
    return value


def wizard_entries(params):
    """[(wizard field, value)] in fill order, from the screen's request.

    Keys the screen didn't send are left to the wizard. Parameters may come as
    ids or as records ({id, ...}). Testing days and casting date only count for
    a casting sample. `extra_values` (fields the lab's wizard asks for beyond the
    screen, see `required_fields` in the wizard data) come last, so the lab's
    onchanges don't overwrite what the user typed.
    """
    entries = []
    casting = bool(params.get('casting'))
    for key, field in SCREEN_FIELDS:
        if key not in params:
            continue
        value = params[key]
        if field in CASTING_ONLY and not casting:
            continue
        if field == 'parameters':
            value = [i for i in (_as_id(v) for v in (value or [])) if i]
        elif key.endswith('_id'):
            value = _as_id(value) or False
        entries.append((field, value))
    for field, value in (params.get('extra_values') or {}).items():
        if field in SCREEN_WIZARD_FIELDS or field in CONTEXT_FIELDS:
            continue
        entries.append((field, value))
    return entries


def _apply_commands(ids, commands):
    ids = list(ids or [])
    for cmd in commands or []:
        if isinstance(cmd, int):            # plain id list
            if cmd not in ids:
                ids.append(cmd)
            continue
        code = cmd[0]
        if code == 5:                       # clear
            ids = []
        elif code == 6:                     # set
            ids = list(cmd[2] or [])
        elif code == 4 and cmd[1] not in ids:   # link
            ids.append(cmd[1])
        elif code in (2, 3) and cmd[1] in ids:  # delete / unlink
            ids.remove(cmd[1])
    return ids


def merge_values(state, values, types):
    """Fold an onchange/read answer into `state` (many2one -> id, x2many -> ids)."""
    for name, value in (values or {}).items():
        ftype = types.get(name)
        if ftype == 'many2one':
            state[name] = _as_id(value) or False
        elif ftype in ('many2many', 'one2many'):
            if value and all(isinstance(v, int) for v in value):
                state[name] = list(value)
            else:
                state[name] = _apply_commands(state.get(name), value)
        else:
            state[name] = value
    return state


def is_static_true(expr):
    return isinstance(expr, str) and expr.strip() in ('1', 'True', 'true')


def view_fields(arch):
    """Form-level <field> nodes of a form view: name -> its attributes.

    Fields inside a field's own sub-view (e.g. a list of parameters) are skipped.
    """
    root = ET.fromstring(arch) if isinstance(arch, str) else arch
    found = {}

    def walk(node):
        for child in node:
            if child.tag == 'field':
                found.setdefault(child.get('name'), dict(child.attrib))
                continue                     # don't descend into sub-views
            walk(child)
    walk(root)
    return found


SIMPLE_TYPES = ('char', 'text', 'date', 'datetime', 'integer', 'float', 'monetary',
                'selection', 'boolean', 'many2one')


def extra_required_fields(model_fields, view):
    """Fields the lab's wizard view requires that the screen doesn't collect.

    Required = required on the model, or `required="1"` in the view. Not asked
    for: fields the screen fills, fields the view always hides or makes read-only,
    and kinds of field the screen can't show. Returned in view order.
    """
    names = []
    for name, attrs in view.items():
        info = model_fields.get(name)
        if not info or name in SCREEN_WIZARD_FIELDS or name in CONTEXT_FIELDS:
            continue
        if info.get('type') not in SIMPLE_TYPES:
            continue
        if is_static_true(attrs.get('invisible')) or is_static_true(attrs.get('readonly')):
            continue
        if info.get('required') or is_static_true(attrs.get('required')):
            names.append(name)
    return names


def added_samples_domain(sample_fields, srf_model, srf_id, uid, created_at, after_id):
    """Domain for the samples one add request created.

    The lab's "add" button returns nothing that identifies them, so they are
    found by what only this request's samples share: newer than the last sample
    seen before pressing, created by this user, in this transaction (Odoo stamps
    `create_date` with the transaction's start time), and on this SRF (via the
    sample's link to the SRF model, when it has exactly one). Another user's
    samples, or the same user's from another request, never match all of them.

    `sample_fields` maps field name -> (type, comodel name).
    """
    domain = [('id', '>', after_id), ('create_uid', '=', uid), ('create_date', '=', created_at)]
    links = [name for name, (ftype, comodel) in sample_fields.items()
             if ftype == 'many2one' and comodel == srf_model]
    if len(links) == 1:
        domain.append((links[0], '=', srf_id))
    return domain
