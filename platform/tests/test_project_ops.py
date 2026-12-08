"""用 offline Api（写操作只记录为计划）验证 project_ops 的幂等逻辑。"""
import contextlib
import datetime as dt
import io
import unittest

import _path  # noqa: F401
import aidlc_config as C
import gh
import payloads as P
import project_ops as PO

START = dt.date(2026, 12, 3)


def configured_project(cfg):
    """一个已经完全按 config 配好的 Project（模拟线上读取结果）。"""
    nodes = [{"id": "F_title", "databaseId": 1, "name": "Title", "dataType": "TITLE"},
             {"id": "F_status", "databaseId": 2, "name": "Status", "dataType": "SINGLE_SELECT",
              "options": [dict(o, id=f"s{i}") for i, o in enumerate(P.status_options(cfg))]}]
    for i, f in enumerate(cfg["fields"]):
        n = {"id": f"F{i}", "databaseId": 100 + i, "name": f["name"], "dataType": f["type"]}
        if f["type"] == "SINGLE_SELECT":
            n["options"] = [dict(o, id=f"o{i}{j}") for j, o in enumerate(P.field_options(f))]
        if f["type"] == "ITERATION":
            it = f["iteration"]
            conf = P.iteration_configuration(START, it["duration_days"], it["count"], it["title_prefix"])
            n["configuration"] = {"duration": it["duration_days"], "completedIterations": [],
                                  "iterations": [dict(x, id=f"it{k}") for k, x in enumerate(conf["iterations"])]}
        nodes.append(n)
    return {"id": "P1", "number": 5, "title": "t", "url": "u", "template": True,
            "fields": {"nodes": nodes},
            "views": {"nodes": [{"id": f"V{i}", "name": v["name"]} for i, v in enumerate(cfg["views"])]},
            "workflows": {"nodes": [{"id": "W1", "name": "Item closed", "enabled": False}]},
            "repositories": {"nodes": [{"id": "R", "nameWithOwner": "org/repo"}]}}


class IdempotencyTest(unittest.TestCase):
    def setUp(self):
        self.cfg = C.load_config()
        self.api = gh.Api("offline")
        gh._PLANS.clear()

    def run_quiet(self, fn, *a, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*a, **kw)

    def test_fully_configured_project_needs_no_writes(self):
        p = configured_project(self.cfg)
        self.run_quiet(PO.ensure_status_field, self.api, p, self.cfg)
        self.run_quiet(PO.ensure_custom_fields, self.api, p, self.cfg, START)
        self.run_quiet(PO.ensure_views, self.api, "org", p, self.cfg)
        self.run_quiet(PO.remove_builtin_workflows, self.api, p)
        self.run_quiet(PO.link_repository, self.api, p, "R", "org/repo")
        self.run_quiet(PO.mark_template, self.api, p)
        self.assertEqual(gh._PLANS, [])

    def test_new_project_plans_everything(self):
        p = PO.simulated_new_project(self.api, "x")
        self.run_quiet(PO.ensure_status_field, self.api, p, self.cfg)
        self.run_quiet(PO.ensure_custom_fields, self.api, p, self.cfg, START)
        self.run_quiet(PO.ensure_views, self.api, "org", p, self.cfg)
        self.run_quiet(PO.remove_builtin_workflows, self.api, p)
        plans = "\n".join(gh._PLANS)
        self.assertIn("覆盖 Status 选项", plans)
        self.assertEqual(plans.count("创建字段"), len(self.cfg["fields"]))
        self.assertEqual(plans.count("创建视图"), len(self.cfg["views"]))
        self.assertIn("删除默认视图「View 1」", plans)
        self.assertIn("Item closed", plans)
        self.assertIn("Pull request merged", plans)

    def test_changed_option_color_triggers_update_with_ids(self):
        p = configured_project(self.cfg)
        f = PO.fields_by_name(p)["AI Agent"]
        f["options"][0]["color"] = "RED"
        recorded = []
        orig = self.api.mutate
        self.api.mutate = lambda desc, q, v, fake=None: recorded.append(v) or orig(desc, q, v, fake=fake)
        self.run_quiet(PO.ensure_custom_fields, self.api, p, self.cfg, START)
        self.assertEqual(len(recorded), 1)
        opts = recorded[0]["input"]["singleSelectOptions"]
        self.assertTrue(all("id" in o for o in opts))

    def test_reset_iterations_when_start_changes(self):
        p = configured_project(self.cfg)
        field = PO.fields_by_name(p)["Bolt"]
        self.run_quiet(PO.reset_iteration_field, self.api, field, C.field_by_key(self.cfg, "bolt")["iteration"], START)
        self.assertEqual(gh._PLANS, [])
        self.run_quiet(PO.reset_iteration_field, self.api, field, C.field_by_key(self.cfg, "bolt")["iteration"],
                       START + dt.timedelta(days=7))
        self.assertEqual(len(gh._PLANS), 1)
        self.assertIn("2026-12-10", gh._PLANS[0])

    def test_wrong_type_field_is_not_touched(self):
        p = configured_project(self.cfg)
        PO.fields_by_name(p)["Unit ID"]["dataType"] = "NUMBER"
        gh.WARNINGS.clear()
        self.run_quiet(PO.ensure_custom_fields, self.api, p, self.cfg, START)
        self.assertEqual(gh._PLANS, [])
        self.assertTrue(any("Unit ID" in w for w in gh.WARNINGS))


if __name__ == "__main__":
    unittest.main()
