"""Offline tests for throwaway records and the safety nets around them (no server needed).

    cd server && python3 -m unittest test_*.py
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import contract_check as cc  # noqa: E402
import throwaway as tw  # noqa: E402

MARK = tw.THROWAWAY_MARK


class FakeLab:
    """Answers the few requests the throwaway helper sends, and records every unlink."""

    def __init__(self, srf_ref=MARK, samples=(501,), registers=None, ranges=None):
        self.srf = {"id": 900, "client_refrence": srf_ref, "samples": [{"id": s} for s in samples]}
        # register rows: id -> sample id; by default one row per sample
        self.registers = registers if registers is not None else {7000 + s: s for s in samples}
        self.ranges = ranges if ranges is not None else {s: 3000 + s for s in samples}
        self.unlinked = []

    def call(self, route, params=None):
        params = params or {}
        if route == "/mobile/record_read":
            if params["model"] == tw.SRF_MODEL:
                return {"success": True, "data": self.srf}
            if params["model"] == tw.REGISTER_MODEL:
                return {"success": True, "data": {"id": params["id"], "sample": [self.registers[params["id"]], "New"]}}
            sid = params["id"]
            return {"success": True, "data": {"id": sid, "sample_range_id": [self.ranges[sid], "range"]}}
        if route == "/mobile/records":
            (field, op, sid), = params["action_domain"]
            assert (field, op) == ("sample", "=")
            # like the real server: linked records appear by display name, not id
            rows = [{"id": rid, "sample": "New"} for rid, s in self.registers.items() if s == sid]
            return {"success": True, "records": rows}
        if route == "/mobile/call_button":
            self.unlinked.append((params["model"], params["id"]))
            return {"success": True}
        raise AssertionError("unexpected request %s" % route)


class DeletingAThrowawaySrf(unittest.TestCase):
    def test_deletes_registers_samples_ranges_then_the_srf(self):
        lab = FakeLab(samples=(501, 502))
        left = tw.delete_throwaway_srf(lab, 900)
        self.assertEqual(left, [])
        self.assertEqual(lab.unlinked, [
            ("lerm.sample.register", 7501), ("lerm.sample.register", 7502),
            (tw.SAMPLE_MODEL, 501), (tw.SAMPLE_MODEL, 502),
            ("sample.range.line", 3501), ("sample.range.line", 3502),
            (tw.SRF_MODEL, 900)])

    def test_refuses_an_srf_not_marked_throwaway_and_deletes_nothing(self):
        lab = FakeLab(srf_ref="PO 4411 from a real customer")
        with self.assertRaises(tw.NotThrowaway):
            tw.delete_throwaway_srf(lab, 900)
        self.assertEqual(lab.unlinked, [])

    def test_a_register_row_for_another_sample_aborts_before_any_delete(self):
        class Unfiltered(FakeLab):
            def call(self, route, params=None):
                if route == "/mobile/records":   # a server that ignored the filter
                    return {"success": True, "records": [{"id": 1, "sample": "New"}, {"id": 7501, "sample": "New"}]}
                return super().call(route, params)
        lab = Unfiltered()
        lab.registers[1] = 17977   # a real sample's register row
        with self.assertRaises(tw.UnsafeDelete):
            tw.delete_throwaway_srf(lab, 900)
        self.assertEqual(lab.unlinked, [])

    def test_reports_what_could_not_be_deleted(self):
        class Stubborn(FakeLab):
            def call(self, route, params=None):
                if route == "/mobile/call_button" and params["model"] == tw.SAMPLE_MODEL:
                    self.unlinked.append((params["model"], params["id"]))
                    return {"success": False, "error": "locked"}
                return super().call(route, params)
        self.assertEqual(tw.delete_throwaway_srf(Stubborn(), 900), ["%s #501" % tw.SAMPLE_MODEL])


class IgnoredParameters(unittest.TestCase):
    def client_answering(self, result):
        client = cc.MobileClient("localhost:8080")
        client._post = lambda path, params: ({"result": result}, None)
        return client

    def test_a_request_whose_parameters_the_server_ignored_fails(self):
        client = self.client_answering({"success": True, "records": [], "ignored_params": ["domain"]})
        with self.assertRaisesRegex(cc.CheckFailed, "ignored.*domain"):
            client.call("/mobile/records", {"model": "x", "domain": []})

    def test_a_request_with_nothing_ignored_passes(self):
        client = self.client_answering({"success": True, "records": [], "ignored_params": []})
        self.assertEqual(client.call("/mobile/records", {"model": "x"})["records"], [])


class SnapshotBeforeWrites(unittest.TestCase):
    def docker(self, answers):
        sent = []

        def run(cmd, **kw):
            sent.append(cmd)
            for prefix, out in answers:
                if cmd[:len(prefix)] == prefix:
                    return out
            raise AssertionError("unexpected command %r" % (cmd,))
        return run, sent

    def test_dumps_the_database_from_the_db_container_beside_the_web_one(self):
        ps = json.dumps({"ID": "w", "Names": "demo17-web-1", "Ports": "0.0.0.0:8080->8069/tcp",
                         "Labels": "com.docker.compose.project=demo17,com.docker.compose.service=web"})
        db = json.dumps({"ID": "d", "Names": "demo17-db-1", "Ports": "5432/tcp",
                         "Labels": "com.docker.compose.project=demo17,com.docker.compose.service=db"})
        run, sent = self.docker([(["docker", "ps"], ps + "\n" + db + "\n"),
                                 (["docker", "exec"], b"PGDMP...")])
        path = tw.snapshot_db({"url": "localhost:8080", "db": "knack1"}, "/tmp/snaps", run=run,
                              write=lambda p, data: None, stamp="20261207-1500")
        self.assertEqual(path, "/tmp/snaps/knack1-20261207-1500.dump")
        self.assertEqual(sent[-1], ["docker", "exec", "demo17-db-1", "pg_dump", "-U", "odoo", "-Fc", "knack1"])

    def test_no_database_container_found_refuses(self):
        run, _ = self.docker([(["docker", "ps"], "")])
        with self.assertRaises(tw.NoSnapshot):
            tw.snapshot_db({"url": "localhost:8080", "db": "knack1"}, "/tmp/snaps", run=run,
                           write=lambda p, data: None, stamp="x")


if __name__ == "__main__":
    unittest.main()
