"""Offline tests for the sample wizard's request mapping (no Odoo, no server needed).

    python3 -m unittest server/test_sample_form.py

`sample_form.py` turns what the app's add/edit-sample screen sends into the
order a person fills the lab's own wizard on the web, folds the wizard's
onchange answers back into its state, and reads which fields the lab's wizard
view asks for. The Odoo side (calling the lab's operations) is checked over
HTTP by contract_check.py.
"""

import importlib.util
import os
import unittest

_PATH = os.path.join(os.path.dirname(__file__), "lerm_mobile", "controllers", "sample_form.py")
_spec = importlib.util.spec_from_file_location("lerm_mobile_sample_form", _PATH)
sf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sf)


APP_ADD = {
    "srf_id": 7, "discipline_id": 1, "group_id": 2, "material_id": 3,
    "parameter_ids": [10, 11], "grade_id": False, "size_id": 5, "brand": "ACC",
    "sample_condition": "satisfactory", "scope": "nabl", "casting": False,
    "days_casting": "3", "date_casting": False, "sample_description": "cubes",
    "lab_location_id": 4, "sample_qty": 2,
}


class FillOrder(unittest.TestCase):
    def test_cascade_fields_come_first_in_web_order(self):
        names = [name for name, _ in sf.wizard_entries(APP_ADD)]
        self.assertEqual(names[:3], ["discipline_id", "group_id", "material_id"])

    def test_app_keys_become_wizard_fields(self):
        entries = dict(sf.wizard_entries(APP_ADD))
        self.assertEqual(entries["parameters"], [10, 11])
        self.assertEqual(entries["lab_location"], 4)
        self.assertEqual(entries["sample_qty"], 2)
        self.assertNotIn("parameter_ids", entries)
        self.assertNotIn("srf_id", entries)

    def test_parameters_may_arrive_as_records(self):
        entries = dict(sf.wizard_entries(dict(APP_ADD, parameter_ids=[{"id": 10, "display_name": "x"}, 11])))
        self.assertEqual(entries["parameters"], [10, 11])

    def test_casting_days_and_date_ignored_when_not_casting(self):
        entries = dict(sf.wizard_entries(APP_ADD))
        self.assertNotIn("days_casting", entries)
        self.assertNotIn("date_casting", entries)

    def test_casting_days_and_date_kept_when_casting(self):
        entries = dict(sf.wizard_entries(dict(APP_ADD, casting=True, date_casting="2026-12-01")))
        self.assertEqual(entries["days_casting"], "3")
        self.assertEqual(entries["date_casting"], "2026-12-01")

    def test_missing_keys_are_left_to_the_wizard(self):
        entries = dict(sf.wizard_entries({"discipline_id": 1, "material_id": 3, "parameter_ids": [9]}))
        self.assertEqual(set(entries), {"discipline_id", "material_id", "parameters"})

    def test_extra_values_come_last(self):
        entries = sf.wizard_entries(dict(APP_ADD, extra_values={"report_due_date": "2026-12-20"}))
        self.assertEqual(entries[-1], ("report_due_date", "2026-12-20"))

    def test_extra_values_cannot_override_screen_fields(self):
        entries = sf.wizard_entries(dict(APP_ADD, extra_values={"material_id": 99, "srf_id": 1}))
        self.assertEqual(dict(entries)["material_id"], 3)
        self.assertNotIn("srf_id", dict(entries))


class OnchangeMerge(unittest.TestCase):
    TYPES = {"group_id": "many2one", "parameters": "many2many", "brand": "char"}

    def test_many2one_as_id_or_record(self):
        state = {}
        sf.merge_values(state, {"group_id": {"id": 4, "display_name": "G"}}, self.TYPES)
        self.assertEqual(state["group_id"], 4)
        sf.merge_values(state, {"group_id": False}, self.TYPES)
        self.assertEqual(state["group_id"], False)

    def test_x2many_commands_applied_to_current_ids(self):
        state = {"parameters": [1, 2]}
        sf.merge_values(state, {"parameters": [(3, 1), (4, 5, {}), [4, 6]]}, self.TYPES)
        self.assertEqual(state["parameters"], [2, 5, 6])
        sf.merge_values(state, {"parameters": [(5,)]}, self.TYPES)
        self.assertEqual(state["parameters"], [])
        sf.merge_values(state, {"parameters": [(6, 0, [8, 9])]}, self.TYPES)
        self.assertEqual(state["parameters"], [8, 9])

    def test_x2many_plain_id_list(self):
        state = {}
        sf.merge_values(state, {"parameters": [3, 4]}, self.TYPES)
        self.assertEqual(state["parameters"], [3, 4])

    def test_scalars_copied(self):
        state = {}
        sf.merge_values(state, {"brand": "X"}, self.TYPES)
        self.assertEqual(state, {"brand": "X"})


ARCH = """<form>
  <sheet><group>
    <field name="discipline_id" options="{'no_create': True}"/>
    <field name="material_id" context="{'lab_name': True}" domain="[('id', 'in', material_ids)]"/>
    <field name="material_ids" invisible='1'/>
    <field name="report_due_date" required="1" readonly="casting" force_save="1"/>
    <field name="sample_received_date" readonly="1"/>
    <field name="witness" invisible="show_witness == False"/>
    <field name="parameters" domain="[('id', 'in', available_parameter_ids)]">
      <tree><field name="parameter_name"/><field name="test_method" required="1"/></tree>
    </field>
  </group></sheet>
</form>"""


class ViewFields(unittest.TestCase):
    def test_reads_form_level_fields_only(self):
        fields = sf.view_fields(ARCH)
        self.assertIn("parameters", fields)
        self.assertNotIn("parameter_name", fields)
        self.assertNotIn("test_method", fields)

    def test_keeps_domain_context_and_modifiers(self):
        fields = sf.view_fields(ARCH)
        self.assertEqual(fields["material_id"]["domain"], "[('id', 'in', material_ids)]")
        self.assertEqual(fields["material_id"]["context"], "{'lab_name': True}")
        self.assertEqual(fields["report_due_date"]["required"], "1")
        self.assertEqual(fields["report_due_date"]["readonly"], "casting")
        self.assertEqual(fields["discipline_id"].get("required"), None)

    def test_static_flags(self):
        self.assertTrue(sf.is_static_true("1"))
        self.assertTrue(sf.is_static_true(" True "))
        self.assertFalse(sf.is_static_true("casting"))
        self.assertFalse(sf.is_static_true(None))
        self.assertFalse(sf.is_static_true("0"))


class ExtraFields(unittest.TestCase):
    """Fields the lab's wizard requires that the screen does not collect."""

    MODEL = {
        "discipline_id": {"type": "many2one", "required": False, "string": "Discipline"},
        "report_due_date": {"type": "date", "required": False, "string": "Report Due Date"},
        "sample_received_date": {"type": "date", "required": True, "string": "Received"},
        "lab_id": {"type": "many2one", "required": True, "string": "Lab"},
        "material_ids": {"type": "many2many", "required": True, "string": "Materials"},
        "witness": {"type": "char", "required": True, "string": "Witness"},
        "material_id": {"type": "many2one", "required": True, "string": "Material"},
    }

    def test_required_by_view_or_model_and_not_collected_by_the_screen(self):
        view = sf.view_fields(ARCH)
        view["lab_id"] = {}
        names = sf.extra_required_fields(self.MODEL, view)
        # report_due_date: view required; lab_id: model required.
        # material_id is collected by the screen; sample_received_date is
        # view-readonly; material_ids is invisible; witness only conditionally visible
        # but required in the model, so it is asked for.
        self.assertEqual(names, ["report_due_date", "witness", "lab_id"])

    def test_field_not_in_view_is_not_asked(self):
        view = sf.view_fields(ARCH)
        self.assertNotIn("lab_id", sf.extra_required_fields(self.MODEL, view))


SAMPLE_FIELDS = {  # lerm.srf.sample field -> (type, comodel)
    "srf_id": ("many2one", "lerm.civil.srf"),
    "sample_range_id": ("many2one", "sample.range.line"),
    "create_uid": ("many2one", "res.users"),
    "name": ("char", None),
}


class AddedSamples(unittest.TestCase):
    """Which samples an add request reports: only the ones this request made."""

    def domain(self, fields=SAMPLE_FIELDS):
        return sf.added_samples_domain(fields, "lerm.civil.srf", srf_id=7, uid=2,
                                       created_at="2026-12-07 10:00:00.123456", after_id=40)

    def test_only_this_srf_this_user_this_transaction_after_the_last_id(self):
        self.assertEqual(sorted(self.domain()), sorted([
            ("id", ">", 40),
            ("srf_id", "=", 7),
            ("create_uid", "=", 2),
            ("create_date", "=", "2026-12-07 10:00:00.123456"),
        ]))

    def test_another_users_sample_on_the_same_srf_does_not_match(self):
        theirs = {"id": 41, "srf_id": 7, "create_uid": 3, "create_date": "2026-12-07 10:00:00.123456"}
        mine = dict(theirs, id=42, create_uid=2)
        def matches(rec):
            return all(rec[f] > v if op == ">" else rec[f] == v for f, op, v in self.domain())
        self.assertFalse(matches(theirs))
        self.assertTrue(matches(mine))

    def test_without_a_link_to_the_srf_still_narrowed_by_user_and_transaction(self):
        fields = {k: v for k, v in SAMPLE_FIELDS.items() if k != "srf_id"}
        names = {f for f, _, _ in self.domain(fields)}
        self.assertEqual(names, {"id", "create_uid", "create_date"})


if __name__ == "__main__":
    unittest.main()
