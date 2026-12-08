# -*- coding: utf-8 -*-
"""What this lab's server supports: the contract version and the feature map.

Pure Python (no Odoo import) so it can be tested offline with a fake registry.
A feature is on only when everything it needs is present right now:
  - the mobile requests the app sends for it are answered by this server,
  - the lab's own models and operations it calls exist in the registry,
  - any library it needs is importable,
  - and, for features that need setting up, the lab has set it up.
Nothing here names a lab; nothing is listed per lab by hand.
"""
import importlib.util

# Grows only for breaking changes (see GLOSSARY.md "Contract version").
CONTRACT_VERSION = 1


def _documents_set_up(env):
    return env['ftp.storage'].sudo().search_count(
        [('active', '=', True), ('host', '!=', False), ('username', '!=', False)]) > 0


def _pdf_engine_ready(env):
    return env['ir.actions.report'].get_wkhtmltopdf_state() == 'ok'


# feature -> requests the app sends, (model, operation) pairs from the lab's code,
# libraries, and an optional "is it set up" probe.
FEATURES = {
    'add_edit_sample': {
        'requests': ['/mobile/sample_wizard_data', '/mobile/add_sample', '/mobile/update_sample'],
        'operations': [('lerm.civil.srf', 'open_new_sample_add_wizard'),
                       ('lerm.srf.sample', 'edit_sample'),
                       ('create.srf.sample.wizard', 'add_sample'),
                       ('create.srf.sample.wizard', 'edit_current_sample')],
    },
    'sample_allotment': {
        'requests': ['/mobile/allot_sample'],
        'operations': [('sample.allotment.wizard', 'allot_sample'),
                       ('sample.reallocation.wizard', 'reallocate_current_sample')],
    },
    'documents': {
        'requests': ['/mobile/ftp_upload', '/mobile/ftp_download'],
        'operations': [('ftp.storage', None)],
        'libraries': ['paramiko'],
        'ready': _documents_set_up,
    },
    'pdf_report': {
        'requests': ['/mobile/render_pdf', '/mobile/download_report'],
        'operations': [('ir.actions.report', '_render_qweb_pdf')],
        'ready': _pdf_engine_ready,
    },
    # Per-group titles/counts and the group filter are part of the records request,
    # which this module itself provides (no lab operation needed), so on every
    # server running this module it is on. Kept as a feature so the app can tell
    # these servers from older ones that answer /mobile/records without groups.
    'group_tabs': {
        'requests': ['/mobile/records'],
    },
    # A sample's review request: the lab's own form, where reviewers assign Lab IDs.
    # The app opens it on the web form, so it needs only the generic button request.
    'sample_review': {
        'requests': ['/mobile/call_button'],
        'operations': [('lerm.srf.sample', 'open_request_review'),
                       ('sample.request.review', None)],
    },
}


def _importable(name):
    return importlib.util.find_spec(name) is not None


def _lab_code_provides(env, has_library, needs):
    for model, operation in needs.get('operations', ()):
        if model not in env:
            return False
        if operation and not callable(getattr(env[model], operation, None)):
            return False
    if not all(has_library(name) for name in needs.get('libraries', ())):
        return False
    ready = needs.get('ready')
    return bool(ready(env)) if ready else True


def lab_provides(env, feature, has_library=_importable):
    """Does this lab's code provide what `feature` calls, right now?

    The feature map's check without the "request is served" part, for the
    request handlers themselves: one source of truth for both. A probe that
    fails counts as not provided.
    """
    try:
        return _lab_code_provides(env, has_library, FEATURES[feature])
    except Exception:
        return False


def _feature_on(env, served_routes, has_library, needs):
    if not all(route in served_routes for route in needs.get('requests', ())):
        return False
    return _lab_code_provides(env, has_library, needs)


def detect_features(env, served_routes, has_library=_importable):
    """Feature name -> on/off for this lab, computed from what its code provides.

    `env` is an Odoo environment (or anything with `in` and `[]` over model names),
    `served_routes` the set of URL paths this server answers. A probe that fails
    (missing access, broken setup) turns only its own feature off.
    """
    result = {}
    for name, needs in FEATURES.items():
        try:
            result[name] = _feature_on(env, served_routes, has_library, needs)
        except Exception:
            result[name] = False
    return result
