import datetime as dt
import unittest

import _path  # noqa: F401
import aidlc_config as C
import payloads as P


class OptionsTest(unittest.TestCase):
    def test_status_options_from_config(self):
        cfg = C.load_config()
        opts = P.status_options(cfg)
        self.assertEqual(len(opts), 13)
        self.assertEqual(opts[0]["name"], cfg["statuses"][0]["name"])
        self.assertTrue(all(set(o) == {"name", "color", "description"} for o in opts))

    def test_field_options_description_from_value(self):
        f = {"options": [{"name": "🤖 AI", "value": "AI", "color": "BLUE"}, {"name": "X", "color": "GRAY"}]}
        self.assertEqual(P.field_options(f)[0]["description"], "value=AI")
        self.assertEqual(P.field_options(f)[1]["description"], "")

    def test_merge_keeps_ids_and_extras(self):
        desired = [{"name": "A", "color": "RED", "description": ""}, {"name": "B", "color": "BLUE", "description": ""}]
        existing = [{"id": "1", "name": "A", "color": "GRAY", "description": ""},
                    {"id": "9", "name": "Old", "color": "GRAY", "description": ""}]
        out, changed, notes = P.merge_single_select_options(desired, existing)
        self.assertTrue(changed)
        self.assertEqual(out[0], {"id": "1", "name": "A", "color": "RED", "description": ""})
        self.assertNotIn("id", out[1])
        self.assertEqual(out[2]["id"], "9")  # 旧选项默认保留
        self.assertTrue(any("Old" in n for n in notes))

    def test_merge_prune(self):
        out, changed, _ = P.merge_single_select_options(
            [{"name": "A", "color": "RED", "description": ""}],
            [{"id": "1", "name": "A", "color": "RED", "description": ""}, {"id": "2", "name": "Z", "color": "RED",
                                                                          "description": ""}], prune=True)
        self.assertEqual([o["name"] for o in out], ["A"])
        self.assertTrue(changed)

    def test_merge_unchanged(self):
        same = [{"id": "1", "name": "A", "color": "RED", "description": "d"}]
        _, changed, notes = P.merge_single_select_options([{"name": "A", "color": "RED", "description": "d"}], same)
        self.assertFalse(changed)
        self.assertEqual(notes, [])


class IterationTest(unittest.TestCase):
    def test_iteration_configuration(self):
        conf = P.iteration_configuration(dt.date(2026, 12, 3), 3, 6, "Bolt ")
        self.assertEqual(conf["startDate"], "2026-12-03")
        self.assertEqual(conf["duration"], 3)
        self.assertEqual([i["title"] for i in conf["iterations"]], [f"Bolt {n}" for n in range(1, 7)])
        self.assertEqual(conf["iterations"][1]["startDate"], "2026-12-06")
        self.assertEqual(conf["iterations"][5]["startDate"], "2026-12-18")

    def test_iteration_configuration_keeps_ids(self):
        conf = P.iteration_configuration(dt.date(2026, 12, 3), 3, 2, "Bolt ",
                                         [{"id": "it1", "title": "Bolt 1"}, {"id": "itX", "title": "Other"}])
        self.assertEqual(conf["iterations"][0]["id"], "it1")
        self.assertNotIn("id", conf["iterations"][1])

    def test_iteration_matches(self):
        cfg_it = {"duration_days": 3, "count": 2, "title_prefix": "Bolt "}
        conf = {"completedIterations": [{"id": "a", "title": "Bolt 1", "startDate": "2026-12-01", "duration": 3}],
                "iterations": [{"id": "b", "title": "Bolt 2", "startDate": "2026-12-04", "duration": 3}]}
        self.assertTrue(P.iteration_matches(cfg_it, conf))
        self.assertTrue(P.iteration_matches(cfg_it, conf, dt.date(2026, 12, 1)))
        self.assertFalse(P.iteration_matches(cfg_it, conf, dt.date(2026, 12, 3)))
        self.assertFalse(P.iteration_matches(dict(cfg_it, count=3), conf))
        self.assertFalse(P.iteration_matches(cfg_it, None))


class ViewTest(unittest.TestCase):
    ids = {"Title": 1, "Status": 2, "Waiting On": 3, "Bolt": 4, "AI-DLC Phase": 5}

    def test_board_body(self):
        body, notes = P.view_rest_body({"name": "B", "layout": "BOARD", "filter": "", "vertical_group_by": "Status",
                                        "group_by": "Bolt", "visible_fields": ["Title", "Waiting On", "Nope"]},
                                       self.ids)
        self.assertEqual(body, {"name": "B", "layout": "board", "visible_fields": [1, 3],
                                "group_by": [4], "vertical_group_by": [2]})
        self.assertTrue(any("Nope" in n for n in notes))

    def test_roadmap_body_skips_visible_fields(self):
        body, notes = P.view_rest_body({"name": "R", "layout": "ROADMAP", "filter": "label:x",
                                        "group_by": "AI-DLC Phase", "visible_fields": ["Title"]}, self.ids)
        self.assertEqual(body, {"name": "R", "layout": "roadmap", "filter": "label:x", "group_by": [5]})
        self.assertTrue(notes)

    def test_table_ignores_vertical_group_by(self):
        body, notes = P.view_rest_body({"name": "T", "layout": "TABLE", "vertical_group_by": "Status"}, self.ids)
        self.assertNotIn("vertical_group_by", body)
        self.assertTrue(notes)

    def test_all_config_views_build(self):
        cfg = C.load_config()
        ids = {n: i for i, n in enumerate(list(C.BUILTIN_FIELDS) + [f["name"] for f in cfg["fields"]])}
        for v in cfg["views"]:
            body, notes = P.view_rest_body(v, ids)
            self.assertIn(body["layout"], ("table", "board", "roadmap"))
            self.assertFalse([n for n in notes if "找不到" in n], v["name"])
            if v.get("vertical_group_by"):
                self.assertEqual(body["vertical_group_by"], [ids[v["vertical_group_by"]]])


class OrgRepoPayloadTest(unittest.TestCase):
    def test_team_body_uses_slug_as_name(self):
        body = P.team_body({"slug": "aidlc-po", "name": "AI-DLC PO", "role_label": "PO"})
        self.assertEqual(body["name"], "aidlc-po")
        self.assertEqual(body["privacy"], "closed")
        self.assertIn("AI-DLC PO", body["description"])

    def test_members_plan(self):
        cfg = C.load_config()
        plan, errors = P.members_plan({"teams": {"po": ["a", "a", "b"], "ghost": ["x"], "release": "bad"}}, cfg)
        self.assertEqual(plan, {"po": ["a", "b"]})
        self.assertEqual(len(errors), 2)

    def test_example_members_file_separation_of_duties(self):
        import json
        cfg = C.load_config()
        mf = json.loads((_path.ROOT / "env" / "members.example.json").read_text(encoding="utf-8"))
        plan, errors = P.members_plan(mf, cfg)
        self.assertEqual(errors, [])
        business_side = set(plan["business"]) | set(plan["po"])
        eng_side = set(plan["architects"]) | set(plan["dev_leads"]) | set(plan["release"])
        self.assertFalse(business_side & eng_side, "同一个人不应同时在业务侧与工程侧 team")

    def test_issue_type_plan(self):
        create, exist, notes = P.issue_type_plan(
            [{"name": "Intent", "color": "blue", "description": "d"}, {"name": "Task", "color": "gray"}],
            [{"name": "task", "color": "yellow", "is_enabled": True}])
        self.assertEqual(create, [{"name": "Intent", "is_enabled": True, "description": "d", "color": "blue"}])
        self.assertEqual(len(exist), 1)
        self.assertTrue(any("颜色" in n for n in notes))

    def test_label_plan(self):
        plan = P.label_plan([{"name": "a", "color": "AABBCC", "description": "x"},
                             {"name": "b", "color": "000000", "description": ""},
                             {"name": "c", "color": "111111"}],
                            [{"name": "a", "color": "aabbcc", "description": "x"},
                             {"name": "B", "color": "000000", "description": ""}])
        self.assertEqual([a for a, _ in plan], ["skip", "update", "create"])

    def test_ruleset_body(self):
        body = P.ruleset_body(123)
        pr = next(r for r in body["rules"] if r["type"] == "pull_request")
        self.assertEqual(pr["parameters"]["required_approving_review_count"], 1)
        self.assertTrue(pr["parameters"]["require_code_owner_review"])
        self.assertIn({"type": "non_fast_forward"}, body["rules"])
        self.assertEqual(body["conditions"]["ref_name"]["include"], ["~DEFAULT_BRANCH"])
        self.assertEqual(body["bypass_actors"], [{"actor_id": 123, "actor_type": "Integration",
                                                  "bypass_mode": "pull_request"}])
        self.assertEqual(P.ruleset_body(None)["bypass_actors"], [])
        # 新推送让批准失效、最后一次推送需他人批准；CI 为必需检查
        self.assertTrue(pr["parameters"]["dismiss_stale_reviews_on_push"])
        self.assertTrue(pr["parameters"]["require_last_push_approval"])
        checks = next(r for r in body["rules"] if r["type"] == "required_status_checks")
        self.assertEqual([c["context"] for c in checks["parameters"]["required_status_checks"]], ["pytest"])
        self.assertFalse(any(r["type"] == "required_status_checks" for r in P.ruleset_body(1, required_checks=())["rules"]))

    def test_ruleset_differs(self):
        want = P.ruleset_body(1)
        have = dict(want, id=99, source_type="Repository")
        self.assertFalse(P.ruleset_differs(have, want))
        self.assertTrue(P.ruleset_differs(P.ruleset_body(None), want))

    def test_environment(self):
        body = P.environment_body([42])
        self.assertEqual(body["reviewers"], [{"type": "Team", "id": 42}])
        self.assertTrue(body["prevent_self_review"])  # 默认禁止部署触发者自批
        existing = {"protection_rules": [{"type": "required_reviewers", "prevent_self_review": False,
                                          "reviewers": [{"type": "Team", "reviewer": {"id": 42}}]}]}
        self.assertTrue(P.environment_matches(existing, [42], False))
        self.assertFalse(P.environment_matches(existing, [42], True))
        self.assertFalse(P.environment_matches(existing, [7], False))
        self.assertFalse(P.environment_matches(None, [42], False))

    def test_rewrite_codeowners(self):
        text = "aidlc-docs/**/ideation/ @your-org/aidlc-business\n* @your-org/aidlc-dev-leads\n"
        out = P.rewrite_codeowners(text, "your-org", "acme")
        self.assertEqual(out.count("@acme/"), 2)
        self.assertNotIn("your-org", out)
        self.assertEqual(P.rewrite_codeowners(text, "your-org", "YOUR-ORG"), text)

    def test_template_codeowners_placeholder_is_fully_replaced(self):
        """project-template/.github/CODEOWNERS 只使用 new_project.py 认识的占位 org。"""
        import re
        import new_project as NP
        path = _path.ROOT.parent / "project-template" / ".github" / "CODEOWNERS"
        if not path.is_file():
            self.skipTest("不在 sample monorepo 布局中")
        text = path.read_text(encoding="utf-8")
        owners = {m.group(1) for m in re.finditer(r"@([A-Za-z0-9-]+)/", text)}
        self.assertEqual(owners, {NP.SOURCE_ORG_IN_TEMPLATE})
        out = P.rewrite_codeowners(text, NP.SOURCE_ORG_IN_TEMPLATE, "acme")
        self.assertNotIn(f"@{NP.SOURCE_ORG_IN_TEMPLATE}/", out)
        self.assertGreaterEqual(out.count("@acme/"), 5)


FIXTURE = {
    "title": "会员积分系统", "number": 7, "url": "https://github.com/orgs/x/projects/7", "template": False,
    "fields": {"nodes": [
        {"name": "Title", "dataType": "TITLE"},
        {"name": "Status", "dataType": "SINGLE_SELECT",
         "options": [{"id": "s1", "name": "💡 意图池", "color": "GRAY", "description": ""}]},
        {"name": "Waiting On", "dataType": "SINGLE_SELECT",
         "options": [{"id": "w", "name": "🤖 AI", "color": "BLUE", "description": "value=AI"}]},
        {"name": "Bolt", "dataType": "ITERATION",
         "configuration": {"duration": 3, "completedIterations": [],
                           "iterations": [{"id": "i1", "title": "Bolt 1", "startDate": "2026-12-03", "duration": 3}]}},
        {"name": "Custom", "dataType": "TEXT"},
    ]},
    "views": {"nodes": [
        {"number": 2, "name": "② AI-DLC 流程板", "layout": "BOARD_LAYOUT", "filter": "",
         "fields": {"nodes": [{"name": "Title"}]}, "groupByFields": {"nodes": []},
         "verticalGroupByFields": {"nodes": [{"name": "Status"}]}, "sortByFields": {"nodes": []}},
    ]},
    "workflows": {"nodes": [{"name": "Item closed", "enabled": False, "number": 1}]},
}


class ExportTest(unittest.TestCase):
    def test_export_shape(self):
        exp = P.export_project(FIXTURE)
        self.assertEqual(exp["statuses"], [{"name": "💡 意图池", "color": "GRAY"}])
        names = [f["name"] for f in exp["fields"]]
        self.assertEqual(names, ["Waiting On", "Bolt", "Custom"])
        self.assertEqual(exp["fields"][1]["iteration"]["count"], 1)
        self.assertEqual(exp["views"][0]["layout"], "BOARD")
        self.assertEqual(exp["views"][0]["vertical_group_by"], "Status")
        self.assertEqual(exp["workflows"], [{"name": "Item closed", "enabled": False}])

    def test_compare(self):
        cfg = C.load_config()
        diffs = P.compare_export_to_config(P.export_project(FIXTURE), cfg)
        text = "\n".join(diffs)
        self.assertIn("Status 选项不一致", text)
        self.assertIn("缺少字段 `AI-DLC Phase`", text)
        self.assertIn("线上多出字段 `Custom`", text)
        self.assertIn("缺少视图 `① 业务全景`", text)


if __name__ == "__main__":
    unittest.main()
