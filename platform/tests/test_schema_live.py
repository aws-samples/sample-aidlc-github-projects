"""（可选，需联网）用 GraphQL introspection 校验脚本发出的每个 mutation 的 input 结构，
并把只读查询发给 api.github.com 确认没有 schema 校验错误。不执行任何写操作。

运行：AIDLC_LIVE_SCHEMA=1 python3 -m unittest discover -s tests -p 'test_schema_live.py' -v
"""
import contextlib
import io
import os
import re
import unittest

import _path  # noqa: F401
import gh
import project_ops as PO

LIVE = os.environ.get("AIDLC_LIVE_SCHEMA") == "1"
INTRO = """query($n: String!) { __type(name: $n) { name kind inputFields { name type { ...T } } } }
fragment T on __Type { kind name ofType { kind name ofType { kind name ofType { kind name } } } }"""


def unwrap(t):
    required, is_list = False, False
    if t["kind"] == "NON_NULL":
        required, t = True, t["ofType"]
    if t["kind"] == "LIST":
        is_list, t = True, t["ofType"]
        while t["kind"] in ("NON_NULL", "LIST"):
            t = t["ofType"]
    return required, is_list, t["kind"], t["name"]


@unittest.skipUnless(LIVE, "设置 AIDLC_LIVE_SCHEMA=1 启用")
class LiveSchemaTest(unittest.TestCase):
    cache = {}

    @classmethod
    def input_type(cls, name):
        if name not in cls.cache:
            cls.cache[name] = gh.Api("live").graphql_raw(INTRO, {"n": name})["__type"]
        return cls.cache[name]

    def check(self, type_name, value, path):
        t = self.input_type(type_name)
        self.assertIsNotNone(t, f"{path}: 类型 {type_name} 不存在")
        fields = {f["name"]: unwrap(f["type"]) for f in t["inputFields"]}
        for k in value:
            self.assertIn(k, fields, f"{path}.{k} 不在 {type_name} 中")
        for k, (required, is_list, kind, name) in fields.items():
            if required:
                self.assertIn(k, value, f"{path}: 缺少必填 {type_name}.{k}")
            if k in value and kind == "INPUT_OBJECT" and value[k] is not None:
                items = value[k] if is_list else [value[k]]
                for i, item in enumerate(items):
                    self.check(name, item, f"{path}.{k}[{i}]")

    def recorded_mutations(self):
        import new_project
        import setup_org
        calls = []
        orig = gh.Api.mutate

        def spy(self_, desc, query, variables, fake=None):
            calls.append((query, variables))
            return orig(self_, desc, query, variables, fake=fake)

        gh.Api.mutate = spy
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                setup_org.main(["--org", "acme", "--offline"])
                new_project.main(["--org", "acme", "--repo", "r", "--title", "t", "--offline"])
        finally:
            gh.Api.mutate = orig
        return calls

    def test_mutation_inputs_match_schema(self):
        calls = self.recorded_mutations()
        seen = set()
        for query, variables in calls:
            m = re.search(r"\$input:\s*(\w+)!", query)
            self.assertIsNotNone(m)
            seen.add(m.group(1))
            self.check(m.group(1), variables["input"], m.group(1))
        for must in ("CreateProjectV2Input", "UpdateProjectV2FieldInput", "CreateProjectV2FieldInput",
                     "DeleteProjectV2ViewInput", "DeleteProjectV2WorkflowInput", "MarkProjectV2AsTemplateInput",
                     "LinkProjectV2ToRepositoryInput"):
            self.assertIn(must, seen)
        # 其余 mutation 也检查（copy / views / collaborators），用代表性 input
        samples = {
            "CopyProjectV2Input": {"projectId": "x", "ownerId": "y", "title": "t", "includeDraftIssues": False},
            "CreateProjectV2ViewInput": {"projectId": "x", "name": "n", "layout": "BOARD_LAYOUT",
                                         "configuration": {"visibleFieldIds": ["a"]}},
            "UpdateProjectV2ViewInput": {"viewId": "v", "filter": "f"},
            "UpdateProjectV2CollaboratorsInput": {"projectId": "x", "collaborators": [{"teamId": "t",
                                                                                         "role": "WRITER"}]},
        }
        for name, value in samples.items():
            self.check(name, value, name)

    def test_mutation_documents_reference_existing_mutations(self):
        data = gh.Api("live").graphql_raw("{ __schema { mutationType { fields { name } } } }")
        names = {f["name"] for f in data["__schema"]["mutationType"]["fields"]}
        for attr in dir(PO):
            if attr.startswith("M_"):
                m = re.search(r"\{\s*(\w+)\(input", getattr(PO, attr))
                self.assertIn(m.group(1), names, attr)

    def test_read_queries_validate(self):
        api = gh.Api("live")
        for q, v in ((PO.Q_PROJECT, {"org": "github", "number": 4247}),
                     (PO.Q_FIND_PROJECTS, {"org": "github", "after": None}),
                     (PO.Q_WORKFLOWS, {"org": "github", "number": 4247})):
            try:
                api.graphql_raw(q, v)
            except gh.GhError as e:
                # 只允许权限/不存在类错误；schema 校验错误会是 undefinedField 等
                msg = str(e).lower()
                self.assertTrue("permission" in msg or e.is_not_found or e.is_scope_error, str(e))


if __name__ == "__main__":
    unittest.main()
