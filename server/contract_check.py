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
import sys
import urllib.error
import urllib.request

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
        data, _ = self._post(route, params or {})
        if data.get("error"):
            err = data["error"]
            raise CheckFailed("%s: %s" % (route, (err.get("data") or {}).get("message") or err.get("message")))
        return data.get("result")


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
    return "%s #%s, %d fields" % (ctx["model"], rec_id, len(data))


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


# The contract version this check (and the app) speaks, and the requests the app
# sends for each feature. A feature the server reports on must answer all of them.
CONTRACT_VERSION = 1
FEATURE_REQUESTS = {
    "add_edit_sample": ["/mobile/sample_wizard_data", "/mobile/add_sample", "/mobile/update_sample"],
    "sample_allotment": ["/mobile/allot_sample"],
    "documents": ["/mobile/ftp_upload", "/mobile/ftp_download"],
    "pdf_report": ["/mobile/render_pdf", "/mobile/download_report"],
    "group_tabs": ["/mobile/records"],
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
    each handler rejects the call before touching data; a few read-only requests
    are also checked for their real answer."""
    features = need(ctx, "features")
    client, notes = ctx["client"], []
    for feature, routes in FEATURE_REQUESTS.items():
        if not features.get(feature):
            continue
        for route in routes:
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
    on = [f for f in FEATURE_REQUESTS if features.get(f)]
    return "%d feature(s) on, all requests answered%s" % (len(on), "; " + ", ".join(notes) if notes else "")


def run_checks(ctx, allow_writes=False, out=sys.stdout):
    """Run every registered check; print one line per check. Returns the failure count."""
    failures = 0
    for item in CHECKS:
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

    print("Lab %s  %s  db=%s  writes=%s" % (lab["name"], base_url(lab["url"]), lab["db"],
                                             "on" if args.allow_writes else "off"))
    ctx = {"lab": lab, "client": MobileClient(lab["url"]), "preferred_model": "lerm.civil.srf"}
    failures = run_checks(ctx, allow_writes=args.allow_writes)
    print("%s: %d failed" % ("FAIL" if failures else "PASS", failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
