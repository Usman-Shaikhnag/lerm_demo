"""Offline tests for the read-only lab lookup (no server needed).

    cd server && python3 -m unittest test_lab.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import lab  # noqa: E402


class FakeServer:
    def __init__(self):
        self.calls = []

    def call(self, route, params=None):
        self.calls.append((route, params))
        if route == "/mobile/record_read":
            return {"success": True, "data": {"id": params["id"], "state": "1-draft", "start_date": False,
                                              "srf_id": [7, "SRF/001"]}}
        if route == "/mobile/records":
            return {"success": True, "records": [{"id": 1, "display_name": "A"}, {"id": 2, "display_name": "B"}]}
        return {"success": True}


class ReadOnly(unittest.TestCase):
    def test_reads_one_record_and_keeps_only_the_fields_asked_for(self):
        server = FakeServer()
        record = lab.read(lab.ReadOnlyClient(server), "lerm.eln", 1622, ["state", "start_date"])
        self.assertEqual(record, {"id": 1622, "state": "1-draft", "start_date": False})

    def test_finds_records_with_the_domain_the_server_actually_filters_by(self):
        server = FakeServer()
        rows = lab.find(lab.ReadOnlyClient(server), "lerm.eln", [["state", "=", "1-draft"]], limit=5)
        self.assertEqual([r["id"] for r in rows], [1, 2])
        route, params = server.calls[-1]
        self.assertEqual(route, "/mobile/records")
        self.assertEqual(params["action_domain"], [["state", "=", "1-draft"]])
        self.assertEqual(params["limit"], 5)

    def test_any_request_that_could_change_data_is_refused_before_it_is_sent(self):
        server = FakeServer()
        client = lab.ReadOnlyClient(server)
        for route in ("/mobile/record_update", "/mobile/call_button", "/mobile/record_create"):
            with self.assertRaises(lab.NotReadOnly):
                client.call(route, {"model": "lerm.eln", "id": 1})
        self.assertEqual(server.calls, [])

    def test_a_failed_read_says_why(self):
        class Denied(FakeServer):
            def call(self, route, params=None):
                return {"success": False, "error": "Record does not exist"}
        with self.assertRaisesRegex(SystemExit, "does not exist"):
            lab.read(lab.ReadOnlyClient(Denied()), "lerm.eln", 9, None)


if __name__ == "__main__":
    unittest.main()
