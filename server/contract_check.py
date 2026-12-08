#!/usr/bin/env python3
"""Mobile contract check: talks to one lab's Odoo server exactly as the phone does.

Usage (see server/README.md):
    python3 server/contract_check.py                  # knack17 on this machine
    python3 server/contract_check.py --lab Structwel  # a remote lab, only when named
    python3 server/contract_check.py --allow-writes   # also run checks that change data (local only)

Lab addresses and logins come from the git-ignored `database_copy_info` file.
Nothing it reads from that file is ever printed except the lab name, url and db.
Standard library only.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

import throwaway

LOGINS_FILENAME = "database_copy_info"
LOCAL_HOSTS = ("localhost", "127.0.0.1")


# --------------------------------------------------------------------------
# Labs (the local logins file)
# --------------------------------------------------------------------------

def parse_labs(text):
    """Parse the logins file: blocks of `Name` followed by `key: value` lines."""
    labs, current = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            current = None
            continue
        key, sep, value = line.partition(":")
        if current is not None and sep and key.strip().lower() in ("url", "db", "login", "password"):
            current[key.strip().lower()] = value.strip()
        elif not sep or current is None:
            current = {"name": line}
            labs[line.lower()] = current
    return labs


def find_logins_file(start=None):
    """Walk up from this script's folder to the first `database_copy_info`."""
    folder = os.path.abspath(start or os.path.dirname(__file__))
    while True:
        candidate = os.path.join(folder, LOGINS_FILENAME)
        if os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def base_url(url):
    """Same normalisation as the app's sign-in screen."""
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")):
        url = "http://" + url
    return url.rstrip("/")


def is_local(url):
    host = base_url(url).split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
    return host in LOCAL_HOSTS


def choose_lab(labs, name=None):
    """Named lab if given, otherwise the one on this machine. Never a remote lab by default."""
    if name:
        lab = labs.get(name.lower())
        if not lab:
            raise SystemExit("No lab named %r in the logins file. Known: %s"
                             % (name, ", ".join(l["name"] for l in labs.values())))
        return lab
    local = [l for l in labs.values() if is_local(l.get("url", ""))]
    if not local:
        raise SystemExit("No lab on localhost in the logins file; name one with --lab.")
    return local[0]


# --------------------------------------------------------------------------
# HTTP client: the requests the phone sends
# --------------------------------------------------------------------------

class MobileClient:
    def __init__(self, url, timeout=60):
        self.url = base_url(url)
        self.timeout = timeout
        self.session_id = ""
        self.calls = []     # every /mobile request sent, for the per-request report

    def _post(self, path, params):
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "ngrok-skip-browser-warning": "true",
        }
        if self.session_id:
            headers["Cookie"] = "session_id=%s" % self.session_id
        body = json.dumps({"jsonrpc": "2.0", "params": params}).encode()
        req = urllib.request.Request(self.url + path, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode() or "null"), resp.headers
        except urllib.error.HTTPError as e:
            raise CheckFailed("HTTP %s from %s" % (e.code, path))
        except urllib.error.URLError as e:
            raise CheckFailed("cannot reach %s: %s" % (self.url, e.reason))

    def database_list(self):
        data, _ = self._post("/web/database/list", {})
        result = data.get("result")
        return result if isinstance(result, list) else (result or {}).get("databases", [])

    def authenticate(self, db, login, password):
        data, headers = self._post("/web/session/authenticate",
                                   {"db": db, "login": login, "password": password})
        if data.get("error"):
            err = data["error"]
            raise CheckFailed((err.get("data") or {}).get("message") or err.get("message") or "login refused")
        result = data.get("result") or {}
        session_id = result.get("session_id") or ""
        if not session_id:
            for cookie in headers.get_all("Set-Cookie") or []:
                if cookie.startswith("session_id="):
                    session_id = cookie.split(";", 1)[0].split("=", 1)[1]
        self.session_id = session_id
        return result

    def call(self, route, params=None):
        """A /mobile/* request. Returns `result`; a JSON-RPC error is a failure."""
        self.calls.append(route)
        data, _ = self._post(route, params or {})
        if data.get("error"):
            err = data["error"]
            raise CheckFailed("%s: %s" % (route, (err.get("data") or {}).get("message") or err.get("message")))
        result = data.get("result")
        ignored = isinstance(result, dict) and result.get("ignored_params")
        if ignored:
            raise CheckFailed("%s ignored parameter(s) %s: the request did not do what was asked"
                              % (route, ", ".join(ignored)))
        return result


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

class CheckFailed(Exception):
    pass


class Skipped(Exception):
    pass


CHECKS = []


def check(name, writes=False):
    """Register a contract check. Checks run in registration order and share `ctx`.

    A check returns a short detail string, raises CheckFailed (fail) or Skipped.
    `writes=True` marks a check that creates or changes data: it runs only with --allow-writes.
    """
    def register(fn):
        CHECKS.append({"name": name, "fn": fn, "writes": writes})
        return fn
    return register


def expect(condition, message):
    if not condition:
        raise CheckFailed(message)


def need(ctx, key):
    if ctx.get(key) is None:
        raise Skipped("needs %s from an earlier check" % key)
    return ctx[key]


def expect_success(result, route):
    expect(isinstance(result, dict), "%s: no result object" % route)
    expect(result.get("success") is True, "%s: %s" % (route, result.get("error") or "success is not true"))
    return result


@check("database list")
def check_database_list(ctx):
    dbs = ctx["client"].database_list()
    expect(ctx["lab"]["db"] in dbs, "database %r not offered (got %d databases)" % (ctx["lab"]["db"], len(dbs)))
    return "%d database(s), %s present" % (len(dbs), ctx["lab"]["db"])


@check("login")
def check_login(ctx):
    lab = ctx["lab"]
    result = ctx["client"].authenticate(lab["db"], lab["login"], lab["password"])
    expect(result.get("uid"), "no uid in login answer")
    expect(ctx["client"].session_id, "no session_id cookie or field")
    ctx["uid"] = result["uid"]
    return "uid %s" % result["uid"]


@check("installed apps")
def check_installed_apps(ctx):
    need(ctx, "uid")
    result = expect_success(ctx["client"].call("/mobile/installed_apps"), "installed_apps")
    apps = result.get("apps")
    expect(isinstance(apps, list) and apps, "no apps listed")
    for app in apps:
        expect(isinstance(app.get("menu_id"), int) and "display_name" in app,
               "app entry without menu_id/display_name: %r" % app)
    ctx["apps"] = apps
    return "%d app(s) for %s" % (len(apps), result.get("user_name") or "?")


def _leaf_menus(menus):
    for menu in menus:
        if menu.get("children"):
            yield from _leaf_menus(menu["children"])
        else:
            yield menu


@check("menus")
def check_menus(ctx):
    """Walks the apps' menus until it finds a records menu, preferring SRFs."""
    apps = need(ctx, "apps")
    found, seen = None, 0
    for app in apps:
        result = expect_success(ctx["client"].call("/mobile/app_menus", {"menu_id": app["menu_id"]}),
                                "app_menus(%s)" % app["display_name"])
        menus = result.get("menus")
        expect(isinstance(menus, list), "app_menus(%s): menus is not a list" % app["display_name"])
        seen += 1
        for menu in _leaf_menus(menus):
            expect({"id", "name", "model", "action_id", "children"} <= set(menu),
                   "menu entry missing keys: %r" % sorted(menu))
            preferred = menu["model"] == ctx["preferred_model"]
            if menu["model"] and (found is None or (preferred and found["model"] != menu["model"])):
                found = menu
        if found and found["model"] == ctx["preferred_model"]:
            break
    expect(found, "no menu leads to a records list (%d app(s) checked)" % seen)
    ctx["menu"] = found
    return "%d app(s) walked; using %r -> %s" % (seen, found["name"], found["model"])


@check("records list")
def check_records(ctx):
    menu = need(ctx, "menu")
    params = {"model": menu["model"], "limit": 5, "offset": 0, "search": "", "search_field": "", "group_by": ""}
    if menu.get("action_id") and menu["action_id"] > 0:
        params["action_id"] = menu["action_id"]
    result = expect_success(ctx["client"].call("/mobile/records", params), "records")
    records = result.get("records")
    expect(isinstance(records, list), "records is not a list")
    expect(isinstance(result.get("total_count"), int), "total_count is not a number")
    expect(len(records) <= 5, "limit ignored: %d records for limit 5" % len(records))
    expect(isinstance(result.get("fields"), dict), "fields is not an object")
    expect(all(isinstance(r.get("id"), int) for r in records), "a record has no id")
    ctx["model"], ctx["records"], ctx["list_fields"] = menu["model"], records, result["fields"]
    return "%s: %d of %d" % (menu["model"], len(records), result["total_count"])


@check("record read")
def check_record_read(ctx):
    records = need(ctx, "records")
    if not records:
        raise Skipped("records list is empty")
    rec_id = records[0]["id"]
    result = expect_success(ctx["client"].call("/mobile/record_read", {"model": ctx["model"], "id": rec_id}),
                            "record_read")
    data = result.get("data")
    expect(isinstance(data, dict), "data is not an object")
    expect(data.get("id") == rec_id, "asked for id %s, got %r" % (rec_id, data.get("id")))
    missing = [f for f in ctx["list_fields"] if f not in data]
    expect(not missing, "fields shown in the list missing from the read: %s" % missing)
    ctx["record"] = data
    return "%s #%s, %d fields" % (ctx["model"], rec_id, len(data))


@check("name search")
def check_name_search(ctx):
    """A many2one picker's search: results have id and name, the limit holds, and
    searching one result's name finds that record again (read-only)."""
    model = need(ctx, "model")

    def search(query, limit):
        result = expect_success(ctx["client"].call("/mobile/name_search", {
            "model": model, "query": query, "limit": limit, "domain": []}), "name_search")
        found = result.get("records")
        expect(isinstance(found, list) and len(found) <= limit, "records missing or limit %d ignored" % limit)
        expect(all(isinstance(r.get("id"), int) and isinstance(r.get("name"), str) for r in found),
               "a result without id/name")
        return found
    first = search("", 3)
    if not first:
        raise Skipped("%s has no records to search" % model)
    target = first[0]
    again = search(target["name"], 20)
    expect(target["id"] in [r["id"] for r in again], "%r did not find #%s" % (target["name"], target["id"]))
    return "%r -> %d match(es)" % (target["name"], len(again))


@check("model fields")
def check_model_fields(ctx):
    """The form layout lists fields, and every field it places is described (read-only)."""
    model = need(ctx, "model")
    result = expect_success(ctx["client"].call("/mobile/model_fields", {"model": model}), "model_fields")
    fields, layout = result.get("fields"), result.get("layout")
    expect(isinstance(fields, dict) and fields, "fields missing or empty")
    expect(isinstance(layout, list) and layout, "layout missing or empty")
    expect(all({"type", "string", "required", "readonly"} <= set(f) for f in fields.values()),
           "a field lacks type/string/required/readonly")

    def placed(nodes):
        for node in nodes or []:
            if node.get("type") == "field" and node.get("name"):
                yield node["name"]
            yield from placed(node.get("children"))
    undescribed = sorted(set(placed(layout)) - set(fields))
    expect(not undescribed, "layout places undescribed fields: %s" % undescribed[:5])
    ctx["form_fields"] = fields
    return "%s: %d field(s)" % (model, len(fields))


# The sample choice lists the app has built in (and the defaults it starts a sample with).
APP_CHOICES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "constants", "sample-choices.json")


@check("sample choices")
def check_sample_choices(ctx):
    """Every choice field the app sends on a sample exists on the lab, with choices (read-only).
    A lab's own choices pass, since the app shows the lab's list, and are named so they're seen."""
    with open(APP_CHOICES) as f:
        spec = json.load(f)
    missing, own = [], []
    for model in spec["models"]:
        fields = expect_success(ctx["client"].call("/mobile/model_fields", {"model": model}),
                                "model_fields").get("fields") or {}
        for name, app in spec["fields"].items():
            lab = [str(value) for value, _ in (fields.get(name) or {}).get("selection") or []]
            if not lab:
                missing.append("%s.%s" % (model, name))
            elif lab != [value for value, _ in app["choices"]]:
                own.append("%s.%s: %s" % (model, name, ", ".join(lab)))
    expect(not missing, "no choices on the lab for %s, which the app sends" % ", ".join(missing))
    return "lab's own: " + "; ".join(own) if own else "same as the app's built-in lists"


@check("onchange")
def check_onchange(ctx):
    """Changing a field on an existing record answers the recomputed values without
    saving anything (no methods_to_call, so only Odoo's in-memory record is used)."""
    record, fields = need(ctx, "record"), need(ctx, "form_fields")
    simple = [n for n, f in fields.items() if f["type"] in ("char", "text") and not f["readonly"] and n in record]
    if not simple:
        raise Skipped("form has no editable text field")
    values = {n: record[n] for n in fields if n in record}
    result = expect_success(ctx["client"].call("/mobile/onchange", {
        "model": ctx["model"], "record_id": record["id"], "values": values,
        "field_name": simple[0], "field_names": list(fields)}), "onchange")
    expect(isinstance(result.get("changes"), dict), "changes is not an object")
    after = expect_success(ctx["client"].call("/mobile/record_read", {"model": ctx["model"], "id": record["id"]}),
                           "record_read")["data"]
    changed = sorted(k for k in record if after.get(k) != record[k])
    expect(not changed, "onchange changed the saved record: %s" % changed[:5])
    return "%s changed -> %d recomputed value(s)" % (simple[0], len(result["changes"]))


# The lists the app opens with status tabs, and the field it groups them by.
STATUS_MODELS = ("lerm.civil.srf", "lerm.srf.sample", "lerm.eln")
STATUS_FIELD = "state"


def _status_list(ctx, model, **extra):
    params = {"model": model, "limit": 20, "offset": 0, "search": "", "search_field": "",
              "group_by": STATUS_FIELD}
    params.update(extra)
    return expect_success(ctx["client"].call("/mobile/records", params), "records(%s)" % model)


@check("status groups")
def check_status_groups(ctx):
    """Grouped records answer with one tab per status: title, count over the whole search, filter."""
    need(ctx, "uid")
    found, details = {}, []
    for model in STATUS_MODELS:
        result = _status_list(ctx, model)
        groups = result.get("groups")
        expect(isinstance(groups, list), "%s: no groups in a grouped records answer" % model)
        expect(groups or not result.get("total_count"), "%s: %d records but no groups"
               % (model, result.get("total_count") or 0))
        for g in groups:
            expect(isinstance(g.get("title"), str) and isinstance(g.get("count"), int)
                   and isinstance(g.get("domain"), list), "%s: malformed group %r" % (model, g))
        total = sum(g["count"] for g in groups)
        expect(total == result.get("total_count"), "%s: group counts add up to %d, total_count is %r"
               % (model, total, result.get("total_count")))
        found[model] = groups
        details.append("%s: %s" % (model, ", ".join("%s %d" % (g["title"], g["count"]) for g in groups) or "empty"))
    ctx["status_groups"] = found
    return "; ".join(details)


@check("group filter")
def check_group_filter(ctx):
    """Sending one tab's filter narrows the records and total_count to that status (read-only)."""
    status_groups = need(ctx, "status_groups")
    details = []
    for model, groups in status_groups.items():
        nonempty = [g for g in groups if g["count"]]
        if not nonempty:
            details.append("%s: no records" % model)
            continue
        group = min(nonempty, key=lambda g: g["count"])
        result = _status_list(ctx, model, group_domain=group["domain"], limit=group["count"] + 5)
        expect(result.get("total_count") == group["count"], "%s tab %s: total_count %r, tab says %d"
               % (model, group["title"], result.get("total_count"), group["count"]))
        records = result.get("records") or []
        expect(len(records) == group["count"], "%s tab %s: %d records, tab says %d"
               % (model, group["title"], len(records), group["count"]))
        other = [r.get(STATUS_FIELD) for r in records
                 if (str(r.get(STATUS_FIELD)) if r.get(STATUS_FIELD) else "None") != group["title"]]
        expect(not other, "%s tab %s: records from other statuses %r" % (model, group["title"], other[:3]))
        details.append("%s: %s -> %d" % (model, group["title"], len(records)))
    return "; ".join(details)


# Every request in the mobile contract (what the app sends, plus model_fields).
CONTRACT_REQUESTS = (
    "/mobile/capabilities", "/mobile/installed_apps", "/mobile/app_menus", "/mobile/records",
    "/mobile/record_read", "/mobile/name_search", "/mobile/model_fields", "/mobile/onchange",
    "/mobile/sample_wizard_data", "/mobile/record_create", "/mobile/record_update",
    "/mobile/call_button", "/mobile/add_sample", "/mobile/update_sample", "/mobile/allot_sample",
    "/mobile/render_pdf", "/mobile/download_report", "/mobile/ftp_upload", "/mobile/ftp_download",
)
# Requests that can create or change data on the server. Read-only mode never
# sends them, not even with empty params.
WRITE_REQUESTS = {
    "/mobile/record_create", "/mobile/record_update", "/mobile/call_button",
    "/mobile/add_sample", "/mobile/update_sample", "/mobile/allot_sample", "/mobile/ftp_upload",
    "/mobile/render_pdf",       # a report may store its PDF as an attachment
    "/mobile/download_report",  # runs a record's print button, which may write
}
# Requests no check exercises on purpose, and why.
NOT_EXERCISED = {
    "/mobile/allot_sample": "assigns real samples to technicians",
    "/mobile/render_pdf": "a report may store its PDF as an attachment on a real record",
    "/mobile/download_report": "runs a real record's print button, which may change it",
    "/mobile/ftp_upload": "writes to the lab's external file store",
    "/mobile/ftp_download": "needs a known file on the lab's external file store",
}

# The contract version this check (and the app) speaks, and the requests the app
# sends for each feature. A feature the server reports on must answer all of them.
CONTRACT_VERSION = 1
FEATURE_REQUESTS = {
    "add_edit_sample": ["/mobile/sample_wizard_data", "/mobile/add_sample", "/mobile/update_sample"],
    "sample_allotment": ["/mobile/allot_sample"],
    "documents": ["/mobile/ftp_upload", "/mobile/ftp_download"],
    "pdf_report": ["/mobile/render_pdf", "/mobile/download_report"],
    "group_tabs": ["/mobile/records"],
    "sample_review": ["/mobile/call_button"],
}


@check("capabilities")
def check_capabilities(ctx):
    need(ctx, "uid")
    result = expect_success(ctx["client"].call("/mobile/capabilities"), "capabilities")
    version = result.get("contract_version")
    expect(version == CONTRACT_VERSION, "contract_version %r, expected %d" % (version, CONTRACT_VERSION))
    features = result.get("features")
    expect(isinstance(features, dict), "features is not an object")
    missing = sorted(set(FEATURE_REQUESTS) - set(features))
    expect(not missing, "features missing from the map: %s" % missing)
    not_bool = sorted(k for k, v in features.items() if not isinstance(v, bool))
    expect(not not_bool, "features not on/off: %s" % not_bool)
    ctx["features"] = features
    on = sorted(k for k, v in features.items() if v)
    off = sorted(k for k, v in features.items() if not v)
    return "v%d; on: %s; off: %s" % (version, ", ".join(on) or "-", ", ".join(off) or "-")


@check("features consistent")
def check_features_consistent(ctx):
    """Every request of a feature that is on is answered. Empty params only, so
    each handler rejects the call before touching data; requests that can write
    are sent only with --allow-writes. A few read-only requests are also checked
    for their real answer."""
    features = need(ctx, "features")
    client, notes, held_back = ctx["client"], [], []
    for feature, routes in FEATURE_REQUESTS.items():
        if not features.get(feature):
            continue
        for route in routes:
            if route in WRITE_REQUESTS and not ctx.get("allow_writes"):
                held_back.append(route)
                continue
            try:
                result = client.call(route, {})
            except CheckFailed as e:
                raise CheckFailed("%s is on but %s is not answered (%s)" % (feature, route, e))
            expect(isinstance(result, dict), "%s: %s gave no result object" % (feature, route))
    if features.get("group_tabs") and ctx.get("model"):
        result = expect_success(client.call("/mobile/records", {
            "model": ctx["model"], "limit": 1, "offset": 0, "search": "", "search_field": "",
            "group_by": "state"}), "records(group_by)")
        groups = result.get("groups")
        expect(isinstance(groups, list), "group_tabs is on but records has no groups list")
        expect(all({"title", "count", "domain"} <= set(g) for g in groups), "a group lacks title/count/domain")
        notes.append("%d group(s)" % len(groups))
    if features.get("add_edit_sample") and ctx.get("model") == "lerm.civil.srf" and ctx.get("records"):
        expect_success(client.call("/mobile/sample_wizard_data", {"srf_id": ctx["records"][0]["id"]}),
                       "sample_wizard_data")
        notes.append("wizard data ok")
    if held_back:
        notes.append("not sent (can write): %s" % ", ".join(r.rsplit("/", 1)[1] for r in held_back))
    on = [f for f in FEATURE_REQUESTS if features.get(f)]
    return "%d feature(s) on, requests answered%s" % (len(on), "; " + "; ".join(notes) if notes else "")


SAMPLE_MODEL = "lerm.srf.sample"
SRF_MODEL = "lerm.civil.srf"
WIZARD_LISTS = ("disciplines", "groups", "materials", "grades", "sizes", "parameters", "lab_locations")


def _m2o_id(value):
    return value[0] if isinstance(value, (list, tuple)) and value else (value or False)


def _ids(values):
    return [v["id"] if isinstance(v, dict) else (v[0] if isinstance(v, (list, tuple)) else v) for v in values or []]


def _wizard_data(client, params):
    result = expect_success(client.call("/mobile/sample_wizard_data", params), "sample_wizard_data")
    data = result.get("data")
    expect(isinstance(data, dict), "sample_wizard_data: data is not an object")
    for key in WIZARD_LISTS:
        items = data.get(key)
        expect(isinstance(items, list), "sample_wizard_data: %s is not a list" % key)
        expect(all(isinstance(i.get("id"), int) and isinstance(i.get("name"), str) for i in items),
               "sample_wizard_data: %s has an item without id/name" % key)
    expect(isinstance(data.get("grade_required"), bool), "sample_wizard_data: grade_required is not on/off")
    expect(isinstance(data.get("required_fields"), list)
           and all({"name", "label", "type"} <= set(f) for f in data["required_fields"]),
           "sample_wizard_data: required_fields malformed")
    return data


@check("sample wizard data")
def check_sample_wizard_data(ctx):
    """The add-sample screen's choices come from the lab: an existing sample's
    discipline, material and parameters are offered for its SRF (read-only)."""
    features = need(ctx, "features")
    if not features.get("add_edit_sample"):
        raise Skipped("add_edit_sample is off")
    client = ctx["client"]
    listed = expect_success(client.call("/mobile/records", {
        "model": SAMPLE_MODEL, "limit": 20, "offset": 0, "search": "", "search_field": "", "group_by": ""}),
        "records(%s)" % SAMPLE_MODEL)
    sample = None
    for rec in listed.get("records") or []:
        data = expect_success(client.call("/mobile/record_read", {"model": SAMPLE_MODEL, "id": rec["id"]}),
                              "record_read(sample)")["data"]
        if data.get("srf_id") and data.get("discipline_id") and data.get("group_id") and data.get("material_id"):
            sample = data
            break
    if not sample:
        raise Skipped("no sample with SRF, discipline, group and material to compare with")
    srf_id = _m2o_id(sample["srf_id"])
    first = _wizard_data(client, {"srf_id": srf_id, "discipline_id": False, "group_id": False, "material_id": False})
    expect(_m2o_id(sample["discipline_id"]) in _ids(first["disciplines"]),
           "sample #%s's discipline not offered" % sample["id"])
    cascade = {"srf_id": srf_id, "discipline_id": _m2o_id(sample["discipline_id"]),
               "group_id": _m2o_id(sample["group_id"]), "material_id": _m2o_id(sample["material_id"])}
    full = _wizard_data(client, cascade)
    expect(cascade["group_id"] in _ids(full["groups"]), "sample #%s's group not offered" % sample["id"])
    offered = _ids(full["parameters"])
    expect(offered, "no parameters offered for sample #%s's material" % sample["id"])
    # Independent source: the material's own parameter table, as the web wizard offers.
    material = expect_success(client.call("/mobile/record_read", {
        "model": "product.template", "id": cascade["material_id"]}), "record_read(material)")["data"]
    if "parameter_table1" in material:
        table = set(_ids(material["parameter_table1"]))
        expect(set(offered) == table, "parameters offered (%d) differ from the material's table (%d)"
               % (len(offered), len(table)))
    expect(not first["groups"] and not first["materials"] and not first["parameters"],
           "choices offered before a discipline/material is picked")
    values = full.get("values") or {}
    expect(set(values.get("parameter_ids") or []) <= set(offered),
           "preselected parameters %r not among those offered" % values.get("parameter_ids"))
    in_material = [p for p in _ids(sample.get("parameters")) if p in offered]
    ctx["sample_choice"] = dict(cascade, sample_id=sample["id"],
                                parameter_ids=in_material or offered[:1],
                                grade_id=(full["grades"][0]["id"] if full["grade_required"] and full["grades"] else False),
                                lab_location_id=values.get("lab_location_id") or False,
                                material_listed=cascade["material_id"] in _ids(full["materials"]),
                                required_fields=full["required_fields"])
    return ("SRF #%s: %d discipline(s); material #%s%s; %d parameter(s), %d preselected; asks also for: %s"
            % (srf_id, len(first["disciplines"]), cascade["material_id"],
               "" if ctx["sample_choice"]["material_listed"] else " (not in this user's list)",
               len(offered), len(values.get("parameter_ids") or []),
               ", ".join(f["name"] for f in full["required_fields"]) or "-"))


THROWAWAY_MARK = "THROWAWAY mobile contract check - safe to delete"


@check("add and edit sample", writes=True)
def check_add_and_edit_sample(ctx):
    """On a throwaway SRF it creates (record_create) and updates (record_update):
    the lab refuses a sample without parameters (readable error), adds one through
    the lab's wizard (reporting exactly that sample), edits it, then deletes
    everything it created (call_button unlink)."""
    choice = need(ctx, "sample_choice")
    client = ctx["client"]
    srf_id = throwaway.create_throwaway_srf(client, choice["srf_id"], mark=THROWAWAY_MARK)
    notes, leftovers = [], []
    try:
        renamed = THROWAWAY_MARK + " (updated)"
        expect_success(client.call("/mobile/record_update", {
            "model": SRF_MODEL, "id": srf_id, "values": {"client_refrence": renamed}}), "record_update(srf)")
        srf = expect_success(client.call("/mobile/record_read", {"model": SRF_MODEL, "id": srf_id}),
                             "record_read(srf)")["data"]
        expect(srf.get("client_refrence") == renamed, "record_update not saved: %r" % srf.get("client_refrence"))
        notes.append("created and updated SRF #%s" % srf_id)

        extra = {f["name"]: f.get("value") or (time.strftime("%Y-%m-%d") if f["type"] == "date" else False)
                 for f in choice["required_fields"]}
        base = {"srf_id": srf_id, "discipline_id": choice["discipline_id"], "group_id": choice["group_id"],
                "material_id": choice["material_id"], "grade_id": choice["grade_id"], "size_id": False,
                "brand": "contract-check", "sample_condition": "satisfactory", "scope": "nabl",
                "casting": False, "days_casting": "3", "date_casting": False,
                "sample_description": THROWAWAY_MARK, "lab_location_id": choice["lab_location_id"],
                "extra_values": extra}

        refused = client.call("/mobile/add_sample", dict(base, parameter_ids=[], sample_qty=1))
        expect(isinstance(refused, dict) and refused.get("success") is False and refused.get("error"),
               "a sample without parameters was not refused: %r" % refused)
        notes.append("no parameters -> %r" % refused["error"])

        added = expect_success(client.call("/mobile/add_sample", dict(
            base, parameter_ids=choice["parameter_ids"], sample_qty=1)), "add_sample")
        sample_ids = list(added.get("sample_ids") or [])
        srf = expect_success(client.call("/mobile/record_read", {"model": SRF_MODEL, "id": srf_id}),
                             "record_read(srf)")["data"]
        on_srf = _ids(srf.get("samples"))
        reported = sample_ids
        expect(len(on_srf) == 1, "SRF has %d samples after adding one" % len(on_srf))
        expect(reported == on_srf, "add_sample reported %r, the SRF has %r" % (reported, on_srf))
        sample = expect_success(client.call("/mobile/record_read", {"model": SAMPLE_MODEL, "id": on_srf[0]}),
                                "record_read(sample)")["data"]
        expect(_m2o_id(sample.get("material_id")) == choice["material_id"], "added sample has another material")
        expect(set(_ids(sample.get("parameters"))) == set(choice["parameter_ids"]),
               "added sample's parameters %r, sent %r" % (_ids(sample.get("parameters")), choice["parameter_ids"]))
        notes.append("added #%s (%s)" % (sample["id"], added.get("message")))

        edit = dict(base, sample_id=str(sample["id"]), parameter_ids=sample.get("parameters"),
                    brand="contract-check-edited")
        edit.pop("srf_id")
        refused = client.call("/mobile/update_sample", dict(edit, parameter_ids=[]))
        expect(isinstance(refused, dict) and refused.get("success") is False and refused.get("error"),
               "an edit removing every parameter was not refused: %r" % refused)
        expect_success(client.call("/mobile/update_sample", edit), "update_sample")
        sample = expect_success(client.call("/mobile/record_read", {"model": SAMPLE_MODEL, "id": sample["id"]}),
                                "record_read(sample)")["data"]
        expect(sample.get("brand") == "contract-check-edited", "edit not saved: brand %r" % sample.get("brand"))
        expect(set(_ids(sample.get("parameters"))) == set(choice["parameter_ids"]), "edit changed the parameters")
        notes.append("edited #%s" % sample["id"])
    finally:
        try:
            leftovers = throwaway.delete_throwaway_srf(client, srf_id)
        except (throwaway.UnsafeDelete, throwaway.NotThrowaway) as e:
            leftovers = ["SRF #%s (%s)" % (srf_id, e)]
        if leftovers:
            print("      left on the server, delete by hand: %s" % ", ".join(leftovers))
    expect(not leftovers, "could not delete: %s" % ", ".join(leftovers))
    return "; ".join(notes) + "; throwaway SRF #%s and its records deleted" % srf_id


def run_checks(ctx, allow_writes=False, out=sys.stdout):
    """Run every registered check; print one line per check. Returns the failure count."""
    failures = 0
    ctx["allow_writes"] = allow_writes
    by_request = ctx.setdefault("by_request", {})
    for item in CHECKS:
        calls = getattr(ctx.get("client"), "calls", None)
        before = len(calls) if calls is not None else 0
        if item["writes"] and not allow_writes:
            status, detail = "SKIP", "changes data; enable with --allow-writes"
        else:
            try:
                status, detail = "PASS", item["fn"](ctx) or ""
            except Skipped as e:
                status, detail = "SKIP", str(e)
            except CheckFailed as e:
                status, detail = "FAIL", str(e)
            except Exception as e:  # a broken answer shape is a failure, not a crash
                status, detail = "FAIL", "%s: %s" % (type(e).__name__, e)
        failures += status == "FAIL"
        print("%-4s  %-22s %s" % (status, item["name"], detail), file=out)
        for route in dict.fromkeys((calls or [])[before:]):
            by_request.setdefault(route, []).append((status, item["name"]))
    return failures


def request_report(ctx, allow_writes=False, out=None):
    """One line per contract request: the outcome of the checks that sent it, or
    why it was not sent. A read-only request no check sent is a failure."""
    failures, by_request, out = 0, ctx.get("by_request") or {}, out or sys.stdout
    print("Per request:", file=out)
    for route in CONTRACT_REQUESTS:
        seen = by_request.get(route, [])
        names = ", ".join(name for _, name in seen)
        if route in NOT_EXERCISED:
            status, detail = "SKIP", NOT_EXERCISED[route] + (
                "; answers an empty request (%s)" % names if seen else "")
        elif any(s == "FAIL" for s, _ in seen):
            status, detail = "FAIL", "by " + names
        elif any(s == "PASS" for s, _ in seen):
            status, detail = "PASS", "by " + names
        elif route in WRITE_REQUESTS and not allow_writes:
            status, detail = "SKIP", "changes data; enable with --allow-writes"
        else:
            status, detail = "FAIL", "not exercised by any check" + (" (%s skipped)" % names if seen else "")
        failures += status == "FAIL"
        print("%-4s  %-28s %s" % (status, route, detail), file=out)
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check a lab's server honours the mobile contract.")
    parser.add_argument("--lab", help="lab name from the logins file (default: the one on localhost)")
    parser.add_argument("--logins", help="path to the logins file (default: nearest %s above this script)"
                        % LOGINS_FILENAME)
    parser.add_argument("--allow-writes", action="store_true",
                        help="also run checks that create or change data (localhost labs only)")
    args = parser.parse_args(argv)

    path = args.logins or find_logins_file()
    if not path or not os.path.isfile(path):
        raise SystemExit("Logins file %s not found; pass --logins." % LOGINS_FILENAME)
    with open(path) as f:
        lab = choose_lab(parse_labs(f.read()), args.lab)
    if args.allow_writes and not is_local(lab["url"]):
        raise SystemExit("--allow-writes is only allowed against a lab on this machine.")

    if args.allow_writes:
        try:
            print("Snapshot before writes: %s" % throwaway.snapshot_db(lab))
        except (throwaway.NoSnapshot, OSError, subprocess.CalledProcessError) as e:
            raise SystemExit("No snapshot, so no writes: %s" % e)
    print("Lab %s  %s  db=%s  writes=%s" % (lab["name"], base_url(lab["url"]), lab["db"],
                                             "on" if args.allow_writes else "off"))
    ctx = {"lab": lab, "client": MobileClient(lab["url"]), "preferred_model": "lerm.civil.srf"}
    failures = run_checks(ctx, allow_writes=args.allow_writes)
    failures += request_report(ctx, allow_writes=args.allow_writes)
    print("%s: %d failed" % ("FAIL" if failures else "PASS", failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
