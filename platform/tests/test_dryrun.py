"""端到端：以 --offline 运行各脚本（不联网、不写 GitHub），检查退出码与关键计划输出。"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _path

BOOT = _path.BOOTSTRAP


def run(*args):
    p = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, cwd=_path.ROOT)
    return p.returncode, p.stdout + p.stderr


class OfflineDryRunTest(unittest.TestCase):
    def test_setup_org(self):
        code, out = run(BOOT / "setup_org.py", "--org", "acme", "--members-file", _path.ROOT / "env/members.example.json",
                        "--offline")
        self.assertEqual(code, 0, out)
        for s in ("创建 Issue Type `Intent`", "创建 Team `aidlc-release`", "创建 org Project「AI-DLC 项目模板」",
                  "覆盖 Status 选项", "创建字段 `Bolt`（ITERATION）", "创建视图「④ Bolt 看板」",
                  "删除已启用的内置 workflow「Item closed」", "将 Project 标记为 org 模板", "需要在 GitHub UI 手工完成"):
            self.assertIn(s, out)
        self.assertNotIn("[错误]", out)

    def test_new_project(self):
        code, out = run(BOOT / "new_project.py", "--org", "acme", "--repo", "loyalty-points", "--title", "会员积分系统",
                        "--app-id", "42", "--offline")
        self.assertEqual(code, 0, out)
        for s in ("gh repo create acme/loyalty-points --template acme/aidlc-project-template --public --clone=false",
                  "创建 org Project「会员积分系统」", "关联 Project 与仓库 acme/loyalty-points",
                  "AIDLC_PROJECT_OWNER=acme", "AIDLC_AI_AGENT=Kiro", "创建标签 aidlc:intent",
                  "授予 `aidlc-business` 对 acme/loyalty-points 的 push 权限", "environments/production",
                  '"actor_id": 42', "CODEOWNERS", "新项目就绪"):
            self.assertIn(s, out)

    def test_new_project_rejects_unknown_agent(self):
        code, out = run(BOOT / "new_project.py", "--org", "acme", "--repo", "r", "--title", "t",
                        "--ai-agent", "Gemini", "--offline")
        self.assertNotEqual(code, 0)
        self.assertIn("--ai-agent", out)

    def test_setup_app_secrets(self):
        with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
            # 假的 PEM 结构（不是真实私钥）；运行时拼接，避免被密钥扫描器误报
            kind = "RSA " + "PRIVATE KEY"
            f.write(f"-----BEGIN {kind}-----\nAAAA\n-----END {kind}-----\n")
        code, out = run(BOOT / "setup_app_secrets.py", "--org", "acme", "--app-id", "42", "--key-file", f.name,
                        "--offline")
        Path(f.name).unlink()
        self.assertEqual(code, 0, out)
        self.assertIn("variable set AIDLC_APP_ID --org acme --visibility all --body 42", out)
        self.assertIn("secret set AIDLC_APP_PRIVATE_KEY --org acme --visibility all", out)
        self.assertNotIn("AAAA", out)  # 私钥内容不应出现在输出

    def test_setup_app_secrets_rejects_non_pem(self):
        with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
            f.write("hello")
        code, out = run(BOOT / "setup_app_secrets.py", "--org", "acme", "--app-id", "1", "--key-file", f.name,
                        "--offline")
        Path(f.name).unlink()
        self.assertNotEqual(code, 0)

    def test_sync_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = run(BOOT / "sync_config.py", "--target", d, "--check")
            self.assertEqual(code, 1, out)
            code, out = run(BOOT / "sync_config.py", "--target", d)
            self.assertEqual(code, 0, out)
            dest = Path(d) / ".github/aidlc/aidlc.config.json"
            self.assertEqual(dest.read_bytes(), (_path.ROOT / "config/aidlc.config.json").read_bytes())
            code, out = run(BOOT / "sync_config.py", "--target", d, "--check")
            self.assertEqual(code, 0, out)
            code, out = run(BOOT / "sync_config.py", "--target", d)
            self.assertIn("[跳过]", out)

    def test_sync_config_default_target_is_sibling_project_template(self):
        """sample monorepo 布局：platform/ 与 project-template/ 同级，默认 --check 应通过。"""
        if not (_path.ROOT.parent / "project-template").is_dir():
            self.skipTest("不在 sample monorepo 布局中")
        code, out = run(BOOT / "sync_config.py", "--check")
        self.assertEqual(code, 0, out)
        self.assertIn("project-template", out)

    def test_export_from_file(self):
        import json
        from test_payloads import FIXTURE
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(FIXTURE, f, ensure_ascii=False)
        code, out = run(BOOT / "export_project.py", "--org", "x", "--number", "7", "--from-file", f.name, "--compare")
        Path(f.name).unlink()
        self.assertEqual(code, 0, out)
        self.assertIn("与 config 的差异", out)


if __name__ == "__main__":
    unittest.main()
