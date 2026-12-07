"""Offline tests for the contract check's own safety rules (no server needed).

    python3 -m unittest server/test_contract_check.py
"""

import io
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


if __name__ == "__main__":
    unittest.main()
