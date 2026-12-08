import copy
import unittest

import _path  # noqa: F401
import aidlc_config as C


class ConfigValidationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = C.load_config(validate_now=False)

    def errs(self, cfg):
        return C.validate(cfg)[0]

    def mutated(self):
        return copy.deepcopy(self.cfg)

    def test_real_config_is_valid(self):
        errors, _ = C.validate(self.cfg)
        self.assertEqual(errors, [])
        self.assertEqual(len(self.cfg["statuses"]), 13)

    def test_load_config_raises_on_invalid(self):
        import json, tempfile, os
        bad = self.mutated()
        bad["statuses"][0]["color"] = "TEAL"
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(bad, f, ensure_ascii=False)
        try:
            with self.assertRaises(C.ConfigError):
                C.load_config(f.name)
        finally:
            os.unlink(f.name)

    def test_bad_status_color(self):
        c = self.mutated()
        c["statuses"][0]["color"] = "TEAL"
        self.assertTrue(any("color=TEAL" in e for e in self.errs(c)))

    def test_gate_refers_unknown_status_and_team(self):
        c = self.mutated()
        c["gates"]["gate_go"]["on_approve"] = "nope"
        c["gates"]["gate_req"]["required_teams"] = ["ghost"]
        e = self.errs(c)
        self.assertTrue(any("on_approve=nope" in x for x in e))
        self.assertTrue(any("ghost" in x for x in e))

    def test_gate_team_needs_approved_label(self):
        c = self.mutated()
        c["gates"]["gate_req"]["required_teams"] = ["po", "dev_leads"]
        self.assertTrue(any("gate:approved:dev_leads" in x for x in self.errs(c)))

    def test_stage_refers_unknown_status(self):
        c = self.mutated()
        c["stages"]["ideation"]["gate_status"] = "gate_xxx"
        self.assertTrue(any("stages.ideation.gate_status" in x for x in self.errs(c)))

    def test_status_phase_and_waiting_on_must_be_options(self):
        c = self.mutated()
        c["statuses"][1]["phase"] = "Discovery"
        c["statuses"][1]["waiting_on"] = "Robot"
        e = self.errs(c)
        self.assertTrue(any("phase=Discovery" in x for x in e))
        self.assertTrue(any("waiting_on=Robot" in x for x in e))

    def test_status_approver_must_be_team(self):
        c = self.mutated()
        c["statuses"][2]["approver"] = "cfo"
        self.assertTrue(any("approver=cfo" in x for x in self.errs(c)))

    def test_option_limit(self):
        c = self.mutated()
        f = C.field_by_key(c, "ai_agent")
        f["options"] = [{"name": f"A{i}", "color": "GRAY"} for i in range(51)]
        self.assertTrue(any("超过 50" in x for x in self.errs(c)))

    def test_status_limit(self):
        c = self.mutated()
        c["statuses"] = c["statuses"] + [dict(c["statuses"][0], key=f"k{i}", name=f"n{i}") for i in range(40)]
        self.assertTrue(any("statuses 数量" in x for x in self.errs(c)))

    def test_field_limit(self):
        c = self.mutated()
        c["fields"] += [{"key": f"x{i}", "name": f"X{i}", "type": "TEXT"} for i in range(40)]
        self.assertTrue(any("字段总数" in x for x in self.errs(c)))

    def test_field_name_clashes_with_builtin(self):
        c = self.mutated()
        c["fields"].append({"key": "lab", "name": "Labels", "type": "TEXT"})
        self.assertTrue(any("内置字段重名" in x for x in self.errs(c)))

    def test_bad_option_color_and_label_color_and_issue_type_color(self):
        c = self.mutated()
        C.field_by_key(c, "phase")["options"][0]["color"] = "black"
        c["labels"][0]["color"] = "#1f6feb"
        c["issue_types"][0]["color"] = "BLUE"
        e = self.errs(c)
        self.assertTrue(any("options[Ideation].color" in x for x in e))
        self.assertTrue(any("6 位十六进制" in x for x in e))
        self.assertTrue(any("issue_types[Intent].color" in x for x in e))

    def test_view_refs(self):
        c = self.mutated()
        c["views"][1]["visible_fields"].append("Nope")
        c["views"][2]["group_by"] = "Title"
        c["views"][3]["vertical_group_by"] = "Unit ID"
        e = self.errs(c)
        self.assertTrue(any("未知字段 `Nope`" in x for x in e))
        self.assertTrue(any("不能用于分组" in x for x in e))
        self.assertTrue(any("必须是单选或迭代" in x for x in e))

    def test_filter_warning_for_unknown_option(self):
        c = self.mutated()
        c["views"][2]["filter"] = 'waiting-on:"Robot"'
        _, w = C.validate(c)
        self.assertTrue(any("Robot" in x for x in w))

    def test_iteration_settings(self):
        c = self.mutated()
        C.field_by_key(c, "bolt")["iteration"]["count"] = 0
        self.assertTrue(any("iteration.count" in x for x in self.errs(c)))

    def test_option_lookup_by_value(self):
        f = C.field_by_key(self.cfg, "waiting_on")
        self.assertEqual(C.option_name_for_value(f, "Human"), "👤 Human")
        self.assertIn("architects+po", C.option_values(C.field_by_key(self.cfg, "approver_role")))

    def test_filter_qualifier(self):
        self.assertEqual(C.filter_qualifier("AI-DLC Phase"), "ai-dlc-phase")
        self.assertEqual(C.filter_qualifier("Waiting On"), "waiting-on")


if __name__ == "__main__":
    unittest.main()
