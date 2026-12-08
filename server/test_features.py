"""Offline tests for feature detection (no Odoo, no server needed).

    python3 -m unittest server/test_features.py

The detection function only looks at what the lab's code provides (models and
their operations in the registry, the mobile requests the server answers), so a
fake registry is enough to show each feature turning off when its operation is
missing. Every live lab has all operations today, so this is where the
"operation missing -> feature off" case is demonstrated.
"""

import importlib.util
import os
import unittest

_PATH = os.path.join(os.path.dirname(__file__), "lerm_mobile", "controllers", "features.py")
_spec = importlib.util.spec_from_file_location("lerm_mobile_features", _PATH)
features = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(features)


class FakeModel:
    def __init__(self, methods=(), count=0, wkhtmltopdf="ok"):
        for name in methods:
            setattr(self, name, lambda *a, **k: None)
        self._count = count
        self._wk = wkhtmltopdf

    def sudo(self):
        return self

    def search_count(self, domain):
        return self._count

    def get_wkhtmltopdf_state(self):
        return self._wk


class FakeEnv(dict):
    """`name in env` and `env[name]`, like an Odoo environment."""


ALL_ROUTES = {
    "/mobile/records", "/mobile/render_pdf", "/mobile/download_report",
    "/mobile/allot_sample", "/mobile/ftp_upload", "/mobile/ftp_download",
    "/mobile/sample_wizard_data", "/mobile/add_sample", "/mobile/update_sample",
    "/mobile/call_button",
}


def full_lab():
    """A lab whose code provides every operation the app's features need."""
    return FakeEnv({
        "lerm.civil.srf": FakeModel(["open_new_sample_add_wizard"]),
        "lerm.srf.sample": FakeModel(["edit_sample", "open_request_review"]),
        "sample.request.review": FakeModel(),
        "create.srf.sample.wizard": FakeModel(["add_sample", "edit_current_sample"]),
        "sample.allotment.wizard": FakeModel(["allot_sample"]),
        "sample.reallocation.wizard": FakeModel(["reallocate_current_sample"]),
        "ftp.storage": FakeModel(count=1),
        "ir.actions.report": FakeModel(["_render_qweb_pdf"]),
    })


def detect(env, routes=ALL_ROUTES, libraries=("paramiko",)):
    return features.detect_features(env, routes, has_library=lambda name: name in libraries)


class ContractVersion(unittest.TestCase):
    def test_contract_version_is_1(self):
        self.assertEqual(features.CONTRACT_VERSION, 1)


class FeatureMap(unittest.TestCase):
    def test_a_lab_providing_everything_has_every_feature_on(self):
        self.assertEqual(detect(full_lab()), {
            "add_edit_sample": True,
            "sample_allotment": True,
            "documents": True,
            "pdf_report": True,
            "group_tabs": True,
            "sample_review": True,
        })

    def test_add_sample_off_when_the_lab_has_no_add_sample_operation(self):
        env = full_lab()
        env["create.srf.sample.wizard"] = FakeModel(["edit_current_sample"])
        result = detect(env)
        self.assertFalse(result["add_edit_sample"])
        self.assertTrue(result["sample_allotment"])

    def test_add_sample_off_when_the_wizard_model_is_absent(self):
        env = full_lab()
        del env["create.srf.sample.wizard"]
        self.assertFalse(detect(env)["add_edit_sample"])

    def test_add_sample_off_until_the_mobile_requests_exist(self):
        routes = ALL_ROUTES - {"/mobile/sample_wizard_data"}
        self.assertFalse(detect(full_lab(), routes)["add_edit_sample"])

    def test_allotment_off_without_the_reallocation_operation(self):
        env = full_lab()
        env["sample.reallocation.wizard"] = FakeModel()
        self.assertFalse(detect(env)["sample_allotment"])

    def test_documents_off_without_storage_module(self):
        env = full_lab()
        del env["ftp.storage"]
        self.assertFalse(detect(env)["documents"])

    def test_documents_off_without_the_sftp_library(self):
        self.assertFalse(detect(full_lab(), libraries=())["documents"])

    def test_documents_off_when_no_storage_is_set_up(self):
        env = full_lab()
        env["ftp.storage"] = FakeModel(count=0)
        self.assertFalse(detect(env)["documents"])

    def test_pdf_report_off_when_the_pdf_engine_is_missing(self):
        env = full_lab()
        env["ir.actions.report"] = FakeModel(["_render_qweb_pdf"], wkhtmltopdf="install")
        self.assertFalse(detect(env)["pdf_report"])

    def test_a_failing_probe_turns_only_that_feature_off(self):
        class Denied(FakeModel):
            def search_count(self, domain):
                raise PermissionError("no access")
        env = full_lab()
        env["ftp.storage"] = Denied()
        result = detect(env)
        self.assertFalse(result["documents"])
        self.assertTrue(result["pdf_report"])

    def test_sample_review_off_when_the_lab_has_no_review_request(self):
        lab = full_lab()
        lab["lerm.srf.sample"] = FakeModel(["edit_sample"])
        del lab["sample.request.review"]
        found = detect(lab)
        self.assertFalse(found["sample_review"])
        self.assertTrue(found["add_edit_sample"])

    def test_group_tabs_follow_the_records_request(self):
        self.assertTrue(detect(full_lab())["group_tabs"])
        self.assertFalse(detect(full_lab(), ALL_ROUTES - {"/mobile/records"})["group_tabs"])


class LabProvides(unittest.TestCase):
    """What a request handler asks before calling the lab: the same check as the
    feature map, minus "is the request served" (the handler is the request)."""

    def provides(self, env, feature):
        return features.lab_provides(env, feature, has_library=lambda name: name == "paramiko")

    def test_add_edit_sample_needs_all_four_lab_operations(self):
        self.assertTrue(self.provides(full_lab(), "add_edit_sample"))
        env = full_lab()
        env["create.srf.sample.wizard"] = FakeModel(["add_sample"])
        self.assertFalse(self.provides(env, "add_edit_sample"))

    def test_agrees_with_the_feature_map(self):
        env = full_lab()
        del env["sample.reallocation.wizard"]
        for name in features.FEATURES:
            self.assertEqual(self.provides(env, name), detect(env)[name], name)

    def test_a_failing_probe_means_not_provided(self):
        class Denied(FakeModel):
            def search_count(self, domain):
                raise PermissionError("no access")
        env = full_lab()
        env["ftp.storage"] = Denied()
        self.assertFalse(self.provides(env, "documents"))


if __name__ == "__main__":
    unittest.main()
