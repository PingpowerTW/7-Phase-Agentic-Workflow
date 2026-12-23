#!/usr/bin/env python3
"""
Unit tests for loop_drift.py (Loop Sentinel Drift & Invariants Inspector)
Pure Python unittest standard library.
"""

import contextlib
import io
import os
import sys
import unittest
import tempfile
import shutil
from pathlib import Path
from datetime import datetime, timezone

# Add scripts directory to sys.path
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from loop_drift import DriftInspector, sync_ssot_to_submodule


class TestLoopDrift(unittest.TestCase):

    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="drift_test_"))
        # Create minimal gate.yaml
        gate_yaml = self.test_dir / "gate.yaml"
        gate_yaml.write_text(
            """version: 1
maxFiles: 3
denylist:
  - "**/.env*"
  - "**/secrets/**"
  - "**/credentials/**"
autoMergeAllowlist:
  - "docs/**"
  - "**/*.md"
  - "**/*.test.py"
""",
            encoding="utf-8"
        )

        # Create minimal STATE.md
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        state_md = self.test_dir / "STATE.md"
        state_md.write_text(
            f"""# Loop State
Last run: {now_iso}
## High Priority
- [x] Initialized
""",
            encoding="utf-8"
        )

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_denylist_violation(self):
        inspector = DriftInspector(root_dir=self.test_dir)
        res = inspector.audit(target_files=["src/app.py", "backend/secrets/jwt.key"])
        self.assertEqual(res["status"], "CRITICAL")
        self.assertEqual(res["exit_code"], 2)
        rules = [f["rule_id"] for f in res["findings"]]
        self.assertIn("INV_SAFE_03", rules)

    def test_max_files_exceeded(self):
        inspector = DriftInspector(root_dir=self.test_dir)
        # 4 significant files when maxFiles is 3
        res = inspector.audit(target_files=["f1.py", "f2.py", "f3.py", "f4.py"])
        self.assertEqual(res["status"], "CRITICAL")
        rules = [f["rule_id"] for f in res["findings"]]
        self.assertIn("INV_SCOPE_01", rules)

    def test_secret_detection(self):
        secret_file = self.test_dir / "config.py"
        # Split string literal so scanner doesn't flag this test file itself
        secret_file.write_text('API_KEY = "' + 'sk-live-' + '1234567890abcdef' + '1234567890' + '"', encoding="utf-8")

        inspector = DriftInspector(root_dir=self.test_dir)
        res = inspector.audit(target_files=["config.py"])
        self.assertEqual(res["status"], "CRITICAL")
        rules = [f["rule_id"] for f in res["findings"]]
        self.assertIn("INV_SAFE_01", rules)

    def test_secret_detection_ignores_mock(self):
        mock_file = self.test_dir / "mock_config.py"
        mock_file.write_text('API_KEY = "mock-live-1234567890abcdef1234567890"', encoding="utf-8")

        inspector = DriftInspector(root_dir=self.test_dir)
        res = inspector.audit(target_files=["mock_config.py"])
        # Should not flag mock as critical secret
        secret_findings = [f for f in res["findings"] if f["rule_id"] == "INV_SAFE_01"]
        self.assertEqual(len(secret_findings), 0)

    def test_code_without_tests_warning(self):
        code_file = self.test_dir / "service.py"
        code_file.write_text("def serve(): pass", encoding="utf-8")

        inspector = DriftInspector(root_dir=self.test_dir)
        res = inspector.audit(target_files=["service.py"])
        # Status should be WARNING due to lack of companion tests
        self.assertEqual(res["status"], "WARNING")
        rules = [f["rule_id"] for f in res["findings"]]
        self.assertIn("INV_SCOPE_02", rules)

    def test_code_with_tests_passes(self):
        code_file = self.test_dir / "service.py"
        code_file.write_text("def serve(): pass", encoding="utf-8")
        test_file = self.test_dir / "tests" / "service.test.py"
        test_file.parent.mkdir(parents=True, exist_ok=True)
        test_file.write_text("def test_serve(): pass", encoding="utf-8")

        inspector = DriftInspector(root_dir=self.test_dir)
        res = inspector.audit(target_files=["service.py", "tests/service.test.py"])
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["exit_code"], 0)

    def test_unquoted_yaml_secret_detection(self):
        yaml_file = self.test_dir / "config.yaml"
        # Unquoted secret in YAML
        yaml_file.write_text("auth_token: " + "ghp_1234567890abcdef1234567890\n", encoding="utf-8")

        inspector = DriftInspector(root_dir=self.test_dir)
        res = inspector.audit(target_files=["config.yaml"])
        self.assertEqual(res["status"], "CRITICAL")
        rules = [f["rule_id"] for f in res["findings"]]
        self.assertIn("INV_SAFE_01", rules)

    def test_malformed_timestamp_warning(self):
        state_file = self.test_dir / "STATE.md"
        state_file.write_text("# Loop State\nLast run: INVALID_DATE_FORMAT_HERE\n", encoding="utf-8")

        inspector = DriftInspector(root_dir=self.test_dir)
        res = inspector.audit(target_files=[])
        # Should flag missing or malformed ISO timestamp
        rules = [f["rule_id"] for f in res["findings"]]
        self.assertIn("INV_STATE_01", rules)

    def test_traversal_path_and_comment_example_bypass_blocked(self):
        """traversal paths cannot hide behind allowlist, and '# example' comment cannot bypass secret scan."""
        secret_file = self.test_dir / "real_with_comment.py"
        secret_file.write_text('API_KEY = "sk-' + 'live1234567890abcdef123456"  # example\n', encoding="utf-8")

        inspector = DriftInspector(root_dir=self.test_dir)
        res = inspector.audit(target_files=["docs/../real_with_comment.py", "docs/../a.py", "docs/../b.py", "docs/../c.py"])
        rules = [f["rule_id"] for f in res["findings"]]
        self.assertIn("INV_SCOPE_01", rules)

        res2 = inspector.audit(target_files=["real_with_comment.py"])
        rules2 = [f["rule_id"] for f in res2["findings"]]
        self.assertIn("INV_SAFE_01", rules2)

    def test_governance_policy_self_modification_blocked(self):
        """驗證 DriftInspector 阻斷同 Diff 自改 gate.yaml 與 invariants.yaml"""
        inspector = DriftInspector(root_dir=self.test_dir)
        for policy_file in ("gate.yaml", "invariants.yaml"):
            res = inspector.audit(target_files=[policy_file])
            self.assertEqual(res["status"], "CRITICAL")
            rules = [f["rule_id"] for f in res["findings"]]
            self.assertIn("INV_SAFE_03", rules)

    def test_sync_ssot_includes_gemini_md(self):
        """sync_ssot_to_submodule 必須同步共有治理與腳本檔且具 SHA-256 冪等性與更新覆寫"""
        sub_dir = self.test_dir / "7-Phase-Agentic-Workflow"
        sub_dir.mkdir(parents=True, exist_ok=True)
        (self.test_dir / "scripts").mkdir(parents=True, exist_ok=True)
        (self.test_dir / ".agents").mkdir(parents=True, exist_ok=True)
        for fname, content in (
            ("AGENTS.md", "# AGENTS\n"),
            (".agents/AGENTS.md", "# Auto-Snapshot Rules\n"),
            ("GEMINI.md", "# GEMINI v2\n"),
            ("LOOP.md", "# LOOP\n"),
            ("layers.json", "{}\n"),
            ("scripts/swc_extractor.js", "// swc\n"),
            ("scripts/guard.ps1", "# ps1\n"),
        ):
            (self.test_dir / fname).write_text(content, encoding="utf-8")

        with contextlib.redirect_stdout(io.StringIO()):
            copied = sync_ssot_to_submodule(self.test_dir)
            self.assertEqual(copied, 8)
            for rel in (".agents/AGENTS.md", "GEMINI.md", "gate.yaml", "layers.json", "scripts/swc_extractor.js", "scripts/guard.ps1"):
                self.assertEqual(
                    (sub_dir / rel).read_text(encoding="utf-8"),
                    (self.test_dir / rel).read_text(encoding="utf-8"),
                )
            # 第二次無變動應冪等略過
            self.assertEqual(sync_ssot_to_submodule(self.test_dir), 0)
            # 更新 GEMINI.md 後應重新同步覆寫
            (self.test_dir / "GEMINI.md").write_text("# GEMINI v3\n", encoding="utf-8")
            self.assertEqual(sync_ssot_to_submodule(self.test_dir), 1)
            self.assertEqual(
                (sub_dir / "GEMINI.md").read_text(encoding="utf-8"),
                "# GEMINI v3\n",
            )

    def test_secret_scan_matches_local_guard_entropy_and_placeholders(self):
        """驗證 loop_drift 金鑰掃描與 local_guard 單一來源一致：放行 placeholder/低熵，攔截 Base64 真金鑰"""
        dev_file = self.test_dir / "config_dev.py"
        dev_file.write_text(
            'api_key = "your_local_dev_key_123456"\npassword = "aaaaaaaaaaaaaaaaaaaa"\n',
            encoding="utf-8",
        )
        inspector = DriftInspector(root_dir=self.test_dir)
        res_dev = inspector.audit(target_files=["config_dev.py"])
        self.assertNotIn("INV_SAFE_01", [f["rule_id"] for f in res_dev["findings"]])

        real_file = self.test_dir / "real_b64.py"
        real_file.write_text('api_key = "' + 'Ab3/9xK+Lm2pQr8sT4uV==' + '"\n', encoding="utf-8")
        res_real = inspector.audit(target_files=["real_b64.py"])
        self.assertIn("INV_SAFE_01", [f["rule_id"] for f in res_real["findings"]])

    def test_layer_boundary_violation_and_pass(self):
        """DriftInspector 必須在存在 layers.json 時對逆向跨層 import 報 CRITICAL (INV_ARCH_01)"""
        import json

        layers_cfg = {
            "version": "1.0.0",
            "layers": {
                "l1_core": {"level": 1, "patterns": ["core/**"], "allowedDependencies": []},
                "l2_app": {"level": 2, "patterns": ["app/**"], "allowedDependencies": ["l1_core"]},
            },
            "constraints": {
                "maxStronglyConnectedComponentSize": 1,
                "enforceUpwardDependencyBlock": True,
                "allowSameLayerImports": True,
            },
        }
        (self.test_dir / "layers.json").write_text(json.dumps(layers_cfg), encoding="utf-8")
        (self.test_dir / "core").mkdir(exist_ok=True)
        (self.test_dir / "app").mkdir(exist_ok=True)
        (self.test_dir / "core" / "mod_a.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.test_dir / "app" / "mod_b.py").write_text("from core.mod_a import VALUE\n", encoding="utf-8")

        inspector = DriftInspector(root_dir=self.test_dir)
        res_ok = inspector.audit(target_files=["app/mod_b.py"])
        self.assertNotIn("INV_ARCH_01", [f["rule_id"] for f in res_ok["findings"]])

        (self.test_dir / "core" / "mod_a.py").write_text("from app.mod_b import VALUE\n", encoding="utf-8")
        res_bad = inspector.audit(target_files=["core/mod_a.py"])
        self.assertEqual(res_bad["status"], "CRITICAL")
        arch_findings = [f for f in res_bad["findings"] if f["rule_id"] == "INV_ARCH_01"]
        self.assertTrue(len(arch_findings) >= 1)
        self.assertTrue(any("FIX:" in f["message"] for f in arch_findings))

        # Child dir without its own layers.json must NOT inherit parent layers.json
        child_dir = self.test_dir / "subproj"
        (child_dir / "core").mkdir(parents=True, exist_ok=True)
        (child_dir / "app").mkdir(parents=True, exist_ok=True)
        (child_dir / "core" / "mod_a.py").write_text("from app.mod_b import VALUE\n", encoding="utf-8")
        (child_dir / "app" / "mod_b.py").write_text("VALUE = 1\n", encoding="utf-8")
        child_inspector = DriftInspector(root_dir=child_dir)
        res_child = child_inspector.audit(target_files=["core/mod_a.py"])
        self.assertNotIn("INV_ARCH_01", [f["rule_id"] for f in res_child["findings"]])


if __name__ == "__main__":
    unittest.main()
