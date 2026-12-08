"""Offline tests for the contract check's own safety rules (no server needed).

    python3 -m unittest server/test_contract_check.py
"""

import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import contract_check as cc  # noqa: E402

LOGINS = """Structwel
url: structwel.example.in
db: test_db_copy
login: tester@example.org
password: remote-secret

Knack
url: localhost:8080
db: knack1
login: tester@example.org
password: local-secret
"""


class ChoosingALab(unittest.TestCase):
    def setUp(self):
        self.labs = cc.parse_labs(LOGINS)

    def test_default_is_the_lab_on_this_machine(self):
        self.assertEqual(cc.choose_lab(self.labs)["name"], "Knack")

    def test_remote_lab_only_when_named(self):
        lab = cc.choose_lab(self.labs, "structwel")
        self.assertEqual((lab["url"], lab["db"]), ("structwel.example.in", "test_db_copy"))

    def test_no_local_lab_and_no_name_refuses(self):
        remote_only = cc.parse_labs(LOGINS.split("\n\n")[0])
        with self.assertRaises(SystemExit):
            cc.choose_lab(remote_only)

    def test_unknown_lab_refuses(self):
        with self.assertRaises(SystemExit):
            cc.choose_lab(self.labs, "nowhere")


class Writes(unittest.TestCase):
    def run_main(self, *args):
        with tempfile.NamedTemporaryFile("w", suffix="_logins", delete=False) as f:
            f.write(LOGINS)
        self.addCleanup(os.unlink, f.name)
        return cc.main(["--logins", f.name, *args])

    def test_writes_refused_against_a_remote_lab(self):
        with self.assertRaises(SystemExit):
            self.run_main("--lab", "Structwel", "--allow-writes")

    def test_write_checks_are_skipped_unless_enabled(self):
        calls = []
        saved = cc.CHECKS[:]
        cc.CHECKS[:] = [{"name": "makes a record", "fn": lambda ctx: calls.append(1), "writes": True}]
        try:
            out = io.StringIO()
            self.assertEqual(cc.run_checks({}, allow_writes=False, out=out), 0)
            self.assertEqual(calls, [])
            self.assertIn("SKIP", out.getvalue())
            cc.run_checks({}, allow_writes=True, out=io.StringIO())
            self.assertEqual(calls, [1])
        finally:
            cc.CHECKS[:] = saved


class Reporting(unittest.TestCase):
    def test_each_check_reports_pass_fail_or_skip_and_failures_are_counted(self):
        def broken(ctx):
            raise cc.CheckFailed("answer had no records")

        saved = cc.CHECKS[:]
        cc.CHECKS[:] = [
            {"name": "ok", "fn": lambda ctx: "fine", "writes": False},
            {"name": "broken", "fn": broken, "writes": False},
            {"name": "crashes", "fn": lambda ctx: {}["records"], "writes": False},
            {"name": "depends", "fn": lambda ctx: cc.need(ctx, "records"), "writes": False},
        ]
        try:
            out = io.StringIO()
            failures = cc.run_checks({}, out=out)
        finally:
            cc.CHECKS[:] = saved
        lines = out.getvalue().splitlines()
        self.assertEqual(failures, 2)
        self.assertEqual([l.split()[0] for l in lines], ["PASS", "FAIL", "FAIL", "SKIP"])

    def test_passwords_never_printed(self):
        labs = cc.parse_labs(LOGINS)
        self.assertEqual(labs["knack"]["password"], "local-secret")
        out = io.StringIO()
        sys_stdout, sys.stdout = sys.stdout, out
        try:
            with tempfile.NamedTemporaryFile("w", delete=False) as f:
                f.write(LOGINS)
            saved = cc.CHECKS[:]
            cc.CHECKS[:] = []
            cc.main(["--logins", f.name])
        finally:
            sys.stdout = sys_stdout
            cc.CHECKS[:] = saved
            os.unlink(f.name)
        self.assertNotIn("secret", out.getvalue())
        self.assertNotIn("tester@", out.getvalue())


class FakeRecordsServer:
    """Answers /mobile/records over an in-memory list, with or without group support."""

    def __init__(self, states, groups=True, honours_filter=True):
        self.rows = [{"id": i + 1, "state": st} for i, st in enumerate(states)]
        self.groups, self.honours_filter = groups, honours_filter

    def call(self, route, params=None):
        assert route == "/mobile/records", route
        rows = self.rows
        result = {"success": True, "fields": {"state": {"label": "Status", "type": "selection"}}}
        if self.groups and params.get("group_by") == "state":
            titles = sorted({r["state"] for r in rows})
            result["groups"] = [{"title": t, "count": sum(r["state"] == t for r in rows),
                                 "domain": [["state", "=", t]]} for t in titles]
        if self.honours_filter and params.get("group_domain"):
            wanted = params["group_domain"][0][2]
            rows = [r for r in rows if r["state"] == wanted]
        start = params.get("offset", 0)
        result.update(records=rows[start:start + params.get("limit", 20)], total_count=len(rows))
        return result


class StatusGroups(unittest.TestCase):
    STATES = ["1-draft", "1-draft", "1-draft", "2-confirm"]

    def run_group_checks(self, server):
        ctx = {"client": server, "uid": 2}
        return cc.check_status_groups(ctx), cc.check_group_filter(ctx)

    def test_groups_and_group_filter_pass_on_a_server_that_supports_them(self):
        groups_detail, filter_detail = self.run_group_checks(FakeRecordsServer(self.STATES))
        self.assertIn("1-draft 3", groups_detail)
        self.assertIn("2-confirm", filter_detail)

    def test_server_without_groups_fails(self):
        with self.assertRaises(cc.CheckFailed):
            cc.check_status_groups({"client": FakeRecordsServer(self.STATES, groups=False), "uid": 2})

    def test_server_ignoring_the_group_filter_fails(self):
        with self.assertRaises(cc.CheckFailed):
            self.run_group_checks(FakeRecordsServer(self.STATES, honours_filter=False))


class RecordingServer:
    """Answers every request with a rejection-shaped result and records what was called."""

    def __init__(self):
        self.calls = []

    def call(self, route, params=None):
        self.calls.append(route)
        if route == "/mobile/records":
            return {"success": True, "records": [], "total_count": 0, "fields": {}, "groups": []}
        return {"success": False, "error": "missing parameters"}


ALL_ON = {name: True for name in cc.FEATURE_REQUESTS}


class ReadOnlyByDefault(unittest.TestCase):
    def test_features_check_calls_no_write_request_in_read_only_mode(self):
        server = RecordingServer()
        cc.check_features_consistent({"client": server, "features": ALL_ON, "allow_writes": False})
        self.assertTrue(server.calls, "nothing was probed")
        self.assertFalse(set(server.calls) & cc.WRITE_REQUESTS, server.calls)

    def test_with_writes_enabled_write_requests_are_probed_too(self):
        server = RecordingServer()
        cc.check_features_consistent({"client": server, "features": ALL_ON, "allow_writes": True})
        self.assertIn("/mobile/add_sample", server.calls)

    def test_known_write_requests_are_classed_as_writes(self):
        for route in ("/mobile/allot_sample", "/mobile/ftp_upload", "/mobile/add_sample",
                      "/mobile/update_sample", "/mobile/record_create", "/mobile/record_update",
                      "/mobile/call_button"):
            self.assertIn(route, cc.WRITE_REQUESTS)

    def test_run_checks_tells_checks_whether_writes_are_on(self):
        seen = []
        saved = cc.CHECKS[:]
        cc.CHECKS[:] = [{"name": "peek", "fn": lambda ctx: seen.append(ctx.get("allow_writes")), "writes": False}]
        try:
            cc.run_checks({}, allow_writes=False, out=io.StringIO())
            cc.run_checks({}, allow_writes=True, out=io.StringIO())
        finally:
            cc.CHECKS[:] = saved
        self.assertEqual(seen, [False, True])


class PerRequestReport(unittest.TestCase):
    def report(self, ctx, allow_writes=False):
        out = io.StringIO()
        failures = cc.request_report(ctx, allow_writes=allow_writes, out=out)
        lines = {l.split()[1]: l for l in out.getvalue().splitlines() if l.split()[0] in ("PASS", "FAIL", "SKIP")}
        return failures, lines

    def test_every_contract_request_gets_a_line(self):
        _, lines = self.report({})
        self.assertEqual(set(lines), set(cc.CONTRACT_REQUESTS))

    def test_requests_are_reported_with_the_outcome_of_the_checks_that_called_them(self):
        server = RecordingServer()
        saved = cc.CHECKS[:]
        cc.CHECKS[:] = [
            {"name": "reads", "fn": lambda ctx: ctx["client"].call("/mobile/record_read"), "writes": False},
            {"name": "breaks", "fn": lambda ctx: (ctx["client"].call("/mobile/name_search"),
                                                  cc.expect(False, "bad answer")), "writes": False},
        ]
        try:
            ctx = {"client": server}
            cc.run_checks(ctx, out=io.StringIO())
        finally:
            cc.CHECKS[:] = saved
        failures, lines = self.report(ctx)
        self.assertTrue(lines["/mobile/record_read"].startswith("PASS"))
        self.assertIn("reads", lines["/mobile/record_read"])
        self.assertTrue(lines["/mobile/name_search"].startswith("FAIL"))
        self.assertTrue(lines["/mobile/model_fields"].startswith("FAIL"), "an unexercised read request fails")
        self.assertGreaterEqual(failures, 2)

    def test_writes_skipped_unless_enabled_and_deliberate_skips_give_a_reason(self):
        _, lines = self.report({})
        self.assertTrue(lines["/mobile/record_create"].startswith("SKIP"))
        self.assertIn("--allow-writes", lines["/mobile/record_create"])
        for route, reason in cc.NOT_EXERCISED.items():
            self.assertTrue(lines[route].startswith("SKIP"), route)
            self.assertIn(reason, lines[route])

    def test_deliberate_skips_are_not_failures(self):
        failures, _ = self.report({})
        reads = [r for r in cc.CONTRACT_REQUESTS if r not in cc.WRITE_REQUESTS and r not in cc.NOT_EXERCISED]
        self.assertEqual(failures, len(reads))


class ModelFieldsServer:
    """Answers /mobile/model_fields with given selection choices per model."""

    def __init__(self, choices):
        self.choices = choices   # model -> {field: [values]}

    def call(self, route, params=None):
        assert route == "/mobile/model_fields", route
        fields = {name: {"type": "selection", "selection": [[v, v.title()] for v in values]}
                  for name, values in self.choices.get(params["model"], {}).items()}
        return {"success": True, "fields": fields, "layout": []}


def app_choices():
    with open(cc.APP_CHOICES) as f:
        spec = json.load(f)
    return spec["models"], {name: [v for v, _ in field["choices"]] for name, field in spec["fields"].items()}


class SampleChoices(unittest.TestCase):
    def test_a_lab_with_the_apps_choices_passes(self):
        models, fields = app_choices()
        detail = cc.check_sample_choices({"client": ModelFieldsServer({m: fields for m in models})})
        self.assertIn("same as the app", detail)

    def test_a_lab_with_its_own_choices_passes_and_names_them(self):
        models, fields = app_choices()
        own = dict(fields, sample_condition=["acceptable", "non_acceptable"])
        detail = cc.check_sample_choices({"client": ModelFieldsServer({m: own for m in models})})
        self.assertIn("sample_condition", detail)
        self.assertIn("acceptable, non_acceptable", detail)

    def test_a_lab_without_a_field_the_app_sends_fails(self):
        models, fields = app_choices()
        fewer = {k: v for k, v in fields.items() if k != "scope"}
        with self.assertRaisesRegex(cc.CheckFailed, "scope"):
            cc.check_sample_choices({"client": ModelFieldsServer({m: fewer for m in models})})


if __name__ == "__main__":
    unittest.main()
