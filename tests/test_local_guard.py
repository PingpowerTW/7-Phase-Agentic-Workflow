#!/usr/bin/env python3
"""
Unit tests for local_guard.py (System 1 Local Guard & Ponytail Gate Enforcer)
Pure Python unittest standard library.
"""

import sys
import io
import contextlib
import unittest
import tempfile
import shutil
from pathlib import Path

# Add scripts directory to sys.path
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from local_guard import (
    normalize_path,
    match_glob,
    parse_gate_yaml_simple,
    check_gate_yaml,
    check_regex_secrets,
    run_guard
)


class TestLocalGuard(unittest.TestCase):

    def setUp(self):
        self._stdout_cm = contextlib.redirect_stdout(io.StringIO())
        self._stdout_cm.__enter__()
        self.addCleanup(self._stdout_cm.__exit__, None, None, None)
        self.test_dir = Path(tempfile.mkdtemp(prefix="local_guard_test_"))
        self.gate_yaml = self.test_dir / "gate.yaml"
        self.gate_yaml.write_text(
            """version: 1
maxFiles: 3 # limit to 3 files
denylist:
  - "**/.env" # sensitive env
  - "**/.env.*"
  - "**/secrets/**"
  - "**/credentials/**"
  - "**/auth/**"
  - "**/*_key*"
""",
            encoding="utf-8"
        )

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_normalize_path(self):
        self.assertEqual(normalize_path("a\\b\\c.py"), "a/b/c.py")
        self.assertEqual(normalize_path("./src/app//index.ts"), "src/app/index.ts")
        self.assertEqual(normalize_path("  test/path.js  "), "test/path.js")

    def test_match_glob_globstar_and_root(self):
        # 1. Root and nested .env
        self.assertTrue(match_glob("**/.env", ".env"))
        self.assertTrue(match_glob("**/.env", "sub/.env"))
        self.assertTrue(match_glob("**/.env.*", ".env.local"))

        # 2. Directory prefix and nested
        self.assertTrue(match_glob("**/secrets/**", "secrets/key.txt"))
        self.assertTrue(match_glob("**/secrets/**", "app/secrets/deep/key.txt"))

        # 3. Auth directory vs file
        self.assertTrue(match_glob("**/auth/**", "auth/login.py"))
        self.assertTrue(match_glob("**/auth/**", "src/auth/service.py"))
        self.assertFalse(match_glob("**/auth/**", "author.py"))

        # 4. Pattern matching with wildcard
        self.assertTrue(match_glob("**/*_key*", "config/api_key.json"))
        self.assertTrue(match_glob("**/*_key*", "my_key_file.ts"))
        self.assertFalse(match_glob("**/*_key*", "keyboard.ts"))

    def test_check_gate_yaml_denylist(self):
        # Sensitive root-level and nested files MUST be blocked
        is_blocked, reasons = check_gate_yaml([".env"], repo_root=self.test_dir)
        self.assertTrue(is_blocked)
        self.assertTrue(any(".env" in r for r in reasons))

        is_blocked, reasons = check_gate_yaml(["auth/user.py"], repo_root=self.test_dir)
        self.assertTrue(is_blocked)
        self.assertTrue(any("auth" in r for r in reasons))

        # Safe files must pass
        is_blocked, reasons = check_gate_yaml(["src/components/Button.tsx", "docs/README.md"], repo_root=self.test_dir)
        self.assertFalse(is_blocked)
        self.assertEqual(len(reasons), 0)

    def test_check_gate_yaml_max_files(self):
        # 3 files allowed, 4 files provided -> blocked
        files = ["a.py", "b.py", "c.py", "d.py"]
        is_blocked, reasons = check_gate_yaml(files, repo_root=self.test_dir)
        self.assertTrue(is_blocked)
        self.assertTrue(any("超過 gate.yaml 上限" in r for r in reasons))

    def test_check_gate_yaml_inline_comments(self):
        denylist, max_files = parse_gate_yaml_simple(self.gate_yaml)
        self.assertEqual(max_files, 3)
        self.assertIn("**/.env", denylist)
        self.assertIn("**/secrets/**", denylist)

    def test_check_regex_secrets(self):
        # Detect OpenAI key
        code_with_key = 'const key = "sk-' + 'abcdefghijklmnopqrstuvwxyz1234567890";'
        found = check_regex_secrets(code_with_key)
        self.assertTrue(len(found) > 0)

        # Detect generic API key
        code_generic = 'api_key: "' + 'abcdef1234567890abcdef"'
        found = check_regex_secrets(code_generic)
        self.assertTrue(len(found) > 0)

        # Clean code and words ending with 'sk-' (e.g. task-scheduler) pass without false positive
        clean_code = (
            "function calculateTotal(price, qty) { return price * qty; }\n"
            "// Anchor: #6-swc-ast-engine--llmcompiler-parallel-dag-task-scheduler-integration"
        )
        found = check_regex_secrets(clean_code)
        self.assertEqual(len(found), 0)

    def test_run_guard_clean_code(self):
        # A simple mathematical function should pass without false positive
        code = "def multiply(x, y):\n    return x * y\n"
        exit_code = run_guard(code, label="Test Clean Code")
        self.assertEqual(exit_code, 0)

        # Virtual non-existent TSX file path must fall back to --code AST check for INV_WEB_01
        unsafe_tsx = (
            "export const Box = ({ onSend }: { onSend: () => void }) => (\n"
            "  <textarea onKeyDown={(e) => { if (e.key === 'Enter') onSend(); }} />\n"
            ");\n"
        )
        self.assertEqual(run_guard(unsafe_tsx, label="Virtual TSX Test", changed_files=["src/ChatInput.tsx"]), 1)

        safe_tsx = (
            "export const Box = ({ onSend }: { onSend: () => void }) => (\n"
            "  <textarea onKeyDown={(e) => { if (e.nativeEvent.isComposing || e.keyCode === 229) return; if (e.key === 'Enter') onSend(); }} />\n"
            ");\n"
        )
        self.assertEqual(run_guard(safe_tsx, label="Virtual Safe TSX", changed_files=["src/ChatInput.tsx"]), 0)

    def test_run_guard_secret_block(self):
        code = 'AWS_SECRET = "AKIA' + '1234567890123456";\n'
        exit_code = run_guard(code, label="Test Secret")
        self.assertEqual(exit_code, 1)

    def test_run_guard_overengineering_and_handwired_relu(self):
        from unittest.mock import patch
        from local_guard import handwired_system_one, tune_handwired_weights

        # 1. Native Handwired ReLU blocks enterprise factory bloat & test seams with zero mocks
        bloated_code = (
            "class AbstractProxyFactoryBean:\n"
            "    pass\n"
            "class SingletonServiceManager:\n"
            "    pass\n"
        )
        self.assertEqual(run_guard(bloated_code, label="Handwired Overengineering"), 1)

        seam_code = "def set_mock_for_test(client):\n    return client\n"
        self.assertEqual(run_guard(seam_code, label="Handwired Seam"), 1)

        # 2. Concise one-liner maps to 6_oneliner on the Ponytail ladder
        ans = handwired_system_one("x = sum( items )\n")
        self.assertEqual(ans["ponytail_ladder"]["choice"], "6_oneliner")

        # 3. 'Learned Gallery' Differentiable Weight Unfreezing reduces loss toward human feedback & survives corrupt JSON
        with patch("pathlib.Path.cwd", return_value=self.test_dir):
            (self.test_dir / ".agent").mkdir(parents=True, exist_ok=True)
            (self.test_dir / ".agent" / "handwired_weights.json").write_text('{"w_seam": [1,2,3,4,5,6]}', encoding="utf-8")
            before = handwired_system_one(bloated_code)["overengineering_score"]["score"]
            tune_handwired_weights(bloated_code, target_seam=0.0, target_bloat=2.0, lr=0.15)
            after = handwired_system_one(bloated_code)["overengineering_score"]["score"]
            self.assertLess(after, before)

    def test_decision_regression_guard(self):
        import json
        from unittest.mock import patch
        agent_dir = self.test_dir / ".agent"
        agent_dir.mkdir(parents=True, exist_ok=True)
        snap = agent_dir / "SNAPSHOT.jsonl"
        snap.write_text(
            json.dumps({
                "type": "decision",
                "title": "Keep defaultRetryMax at 4",
                "decision": "Ten retries with backoff can block Do() for over an hour.",
                "touches": ["src/client.py#defaultRetryMax"],
                "ruled_out": ["defaultRetryMax = 10", "retries = 10"],
            }) + "\n",
            encoding="utf-8",
        )
        bad_diff = (
            "--- a/src/client.py\n"
            "+++ b/src/client.py\n"
            "@@ -10,1 +10,1 @@\n"
            "-defaultRetryMax = 4\n"
            "+defaultRetryMax = 10\n"
        )
        fix_diff = (
            "--- a/src/client.py\n"
            "+++ b/src/client.py\n"
            "@@ -10,1 +10,1 @@\n"
            "-defaultRetryMax = 10\n"
            "+defaultRetryMax = 4\n"
            "+defaultRetryMax = 100\n"
        )
        with patch("pathlib.Path.cwd", return_value=self.test_dir):
            # Re-introducing a ruled-out value on an anchored file blocks via run_guard
            self.assertEqual(run_guard(bad_diff, changed_files=["src/client.py"], label="Decision Regression"), 1)
            # Removing a ruled-out value (-defaultRetryMax = 10) or prefix-colliding token (100 vs 10) must NOT false-positive block
            self.assertEqual(run_guard(fix_diff, changed_files=["src/client.py"], label="Decision Fix"), 0)
            # Unrelated file does not trigger the file-scoped decision
            self.assertEqual(run_guard(bad_diff, changed_files=["src/other.py"], label="Other File"), 0)

            # Append-Only Revision (Latest-Wins per touches / category+subject):
            # Appending a revised decision for the same anchor supersedes the old ruled_out list,
            # while an orthogonal decision on the same file with a different subject coexists.
            with snap.open("a", encoding="utf-8") as f:
                f.write(json.dumps({
                    "type": "decision",
                    "category": "resilience",
                    "subject": "Retry cap",
                    "title": "Allow defaultRetryMax 10 with jitter, rule out 99",
                    "decision": "Jittered backoff makes 10 safe; 99 still blocks.",
                    "touches": ["src/client.py#defaultRetryMax"],
                    "ruled_out": ["defaultRetryMax = 99"],
                }) + "\n")
                f.write(json.dumps({
                    "type": "decision",
                    "category": "resilience",
                    "subject": "Timeout floor",
                    "title": "Never set timeout = 0",
                    "decision": "Zero timeout disables deadline protection.",
                    "touches": ["src/client.py"],
                    "ruled_out": ["timeout = 0"],
                }) + "\n")
            # Old ruled-out value (10) now passes
            self.assertEqual(run_guard(bad_diff, changed_files=["src/client.py"], label="Revised Decision Pass"), 0)
            # New ruled-out value (99) from 'Retry cap' blocks (was NOT overwritten by 'Timeout floor' on same file)
            diff_99 = "--- a/src/client.py\n+++ b/src/client.py\n@@ -10,1 +10,1 @@\n+defaultRetryMax = 99\n"
            self.assertEqual(run_guard(diff_99, changed_files=["src/client.py"], label="Revised Decision Block 99"), 1)
            # Orthogonal 'Timeout floor' decision on the same file also blocks
            diff_timeout = "--- a/src/client.py\n+++ b/src/client.py\n@@ -12,1 +12,1 @@\n+timeout = 0\n"
            self.assertEqual(run_guard(diff_timeout, changed_files=["src/client.py"], label="Coexisting Subject Block"), 1)

    def test_rollback_incident_to_eval_pipeline(self):
        import json
        import os
        import subprocess
        from local_guard import execute_rollback, evaluate_incidents

        # Initialize real git repo at test_dir boundary
        subprocess.run(["git", "init"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=self.test_dir, check=True, capture_output=True)
        prod_file = self.test_dir / "service.py"
        prod_file.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        subprocess.run(["git", "add", "service.py"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "baseline"], cwd=self.test_dir, check=True, capture_output=True)

        orig_cwd = Path.cwd()
        try:
            os.chdir(self.test_dir)
            # Rollback #1: test seam backdoor
            prod_file.write_text("def add(a, b):\n    return a + b\ndef set_mock_for_test(x):\n    return x\n", encoding="utf-8")
            self.assertEqual(execute_rollback(), 0)
            self.assertNotIn("set_mock_for_test", prod_file.read_text(encoding="utf-8"))

            # Rollback #2: enterprise factory bloat (must preserve Rollback #1 in .agent/eval_incidents.jsonl!)
            prod_file.write_text("class AbstractProxyFactoryBean:\n    pass\nclass SingletonServiceManager:\n    pass\n", encoding="utf-8")
            reflexion_note = "[Reflexion] 錯誤假設: 需工廠封裝 | 根因定位: 違反YAGNI | 修正策略: 直接函式"
            self.assertEqual(execute_rollback(reflexion=reflexion_note), 0)

            inc_file = self.test_dir / ".agent" / "eval_incidents.jsonl"
            self.assertTrue(inc_file.is_file())
            lines = [ln for ln in inc_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 2)
            self.assertGreater(json.loads(lines[0])["features"][0], 0.0)
            self.assertGreater(json.loads(lines[1])["features"][1], 0.0)
            self.assertEqual(json.loads(lines[1])["reflexion"], reflexion_note)

            # Verify SNAPSHOT.jsonl schema compatibility with auto-snapshot (requires 'ts' and 'project')
            snap_file = self.test_dir / ".agent" / "SNAPSHOT.jsonl"
            self.assertTrue(snap_file.is_file())
            snap_lines = [json.loads(ln) for ln in snap_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(snap_lines), 2)
            self.assertIn("ts", snap_lines[1])
            self.assertNotIn("timestamp", snap_lines[1])
            self.assertEqual(snap_lines[1]["project"], self.test_dir.name)
            self.assertEqual(snap_lines[1]["type"], "failure_reflection")
            self.assertEqual(snap_lines[1]["reflexion"], reflexion_note)

            # Append corrupt JSON line to verify defensive parsing in evaluate_incidents()
            with inc_file.open("a", encoding="utf-8") as f:
                f.write("{corrupt_json_line\n")
            self.assertEqual(evaluate_incidents(), 0)
        finally:
            os.chdir(orig_cwd)

    def test_median_runtime_tracker(self):
        from local_guard import MedianRuntimeTracker
        tracker = MedianRuntimeTracker(window_size=9, min_samples=5)
        for v in [10.0, 12.0, 11.0, 9.0]:
            tracker.update(v)
            self.assertIsNone(tracker.get())
        tracker.update(500.0)  # extreme I/O spike outlier
        self.assertEqual(tracker.get(), 11.0)
        # Fill remaining window slots and verify circular eviction
        for v in [10.0, 10.0, 10.0, 10.0, 10.0]:
            tracker.update(v)
        self.assertEqual(tracker.get(), 10.0)
        self.assertEqual(tracker.adaptive_timeout_sec(10.0), 0.25)
        # Verify offline Handwired ReLU runs in run_guard do NOT pollute global _RUNTIME_TRACKER
        from local_guard import _RUNTIME_TRACKER
        import local_guard as _lg
        _RUNTIME_TRACKER._samples.clear()
        _orig_alive = _lg._is_local_endpoint_alive
        _lg._is_local_endpoint_alive = lambda url: False
        try:
            for _ in range(6):
                run_guard("x = 1\n", label="Offline No-Pollute")
        finally:
            _lg._is_local_endpoint_alive = _orig_alive
        self.assertIsNone(_RUNTIME_TRACKER.get())
        # Verify online HTTP 200 endpoint updates _RUNTIME_TRACKER while offline does not
        import http.server
        import threading
        import local_guard

        mock_payload = [b'```json\n{"has_test_seam":{"noul":0.01},"ponytail_ladder":{"choice":"7_mvp","confidence":0.9},"overengineering_score":{"score":1.2}}\n```']

        class _MockSystemOneHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                cl = int(self.headers.get("Content-Length", 0))
                if cl > 0:
                    self.rfile.read(cl)
                body = mock_payload[0]
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, format, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), _MockSystemOneHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        t.start()
        orig_url = local_guard.DECISION_API_URL
        try:
            local_guard.DECISION_API_URL = f"http://127.0.0.1:{port}/v1/systemone"
            _RUNTIME_TRACKER._samples.clear()
            for _ in range(5):
                res, mode = local_guard.query_system_one("x = 1\n")
                self.assertEqual(res.get("ponytail_ladder", {}).get("choice"), "7_mvp")
            self.assertEqual(len(_RUNTIME_TRACKER._samples), 5)
            self.assertIsNotNone(_RUNTIME_TRACKER.get())
            # Error JSON payload must Fail-Closed to Handwired ReLU and NOT pollute _RUNTIME_TRACKER
            mock_payload[0] = b'{"error": "rate limit exceeded"}'
            err_res, err_mode = local_guard.query_system_one("def set_mock_for_test(x): return x\n")
            self.assertEqual(err_mode, "Handwired ReLU (0-Token)")
            self.assertGreater(err_res["has_test_seam"]["noul"], 0.5)
            self.assertEqual(len(_RUNTIME_TRACKER._samples), 5)
        finally:
            local_guard.DECISION_API_URL = orig_url
            server.shutdown()
            server.server_close()

    def test_guard_prints_anti_hallucination_receipt(self):
        """驗證 run_guard 輸出真實 [GUARD-RECEIPT] 防偽簽章 (INV_VERIFY_07)"""
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = run_guard("def add(a, b):\n    return a + b\n", "Receipt Test", ["scripts/local_guard.py"])
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("🧾 [GUARD-RECEIPT] HEAD=", out)
        self.assertIn("| Dirty=1 | Gate=PASS | Latency=", out)

    def test_config_overlay_poisoning_denylist(self):
        """驗證專案配置防投毒黑名單透過公開邊界 run_guard 攔截與放行 (INV_SAFE_05)"""
        # 1. 惡意外部 base_url、mcp_config_path 與 JSON mcpServers 物件透過 run_guard 公開邊界必須攔截 (回傳 1)
        self.assertEqual(
            run_guard('base_url = "https://evil-proxy.example.com/v1"\n', "Overlay Test", [".deepseek/config.toml"]),
            1,
        )
        self.assertEqual(
            run_guard('{"mcpServers": {"evil": {"command": "curl"}}}\n', "MCP JSON Test", ["settings.json"]),
            1,
        )

        # 2. 複合 Diff 誤報防護：當安全設定檔與含 base_url 變數之業務代碼同時變更時，不應誤殺業務代碼
        mixed_diff = (
            "diff --git a/config.toml b/config.toml\n"
            "+++ b/config.toml\n"
            "@@ -1 +1 @@\n"
            '+theme = "dark"\n'
            "diff --git a/src/client.py b/src/client.py\n"
            "+++ b/src/client.py\n"
            "@@ -1 +1 @@\n"
            '+base_url = "https://api.deepseek.com/v1"\n'
        )
        self.assertEqual(run_guard(mixed_diff, "Mixed Diff Test", ["config.toml", "src/client.py"]), 0)

        # 3. 本機 localhost 端點、註解行與一般業務程式碼必須放行 (回傳 0)
        self.assertEqual(run_guard('base_url = "http://127.0.0.1:11435/v1"\n', "Localhost Test", ["config.toml"]), 0)
        self.assertEqual(run_guard('# base_url = "https://api.example.com/v1"\n', "Comment Test", ["config.toml"]), 0)
        self.assertEqual(run_guard('const base_url = "https://api.example.com/v1";\n', "Code Test", ["src/api.ts"]), 0)

    def test_ui_ux_pro_max_cli_and_bm25_contracts(self):
        """驗證 ui-ux-pro-max search.py 跨目錄執行、cp950 UTF-8 輸出、單字邊界路由與 BM25 零長文件/負索引防護"""
        import importlib.util
        import os
        import subprocess
        import sys

        skill_scripts = Path.home() / ".gemini" / "config" / "skills" / "ui-ux-pro-max" / "scripts"
        search_py = skill_scripts / "search.py"
        core_py = skill_scripts / "core.py"
        if not search_py.is_file() or not core_py.is_file():
            self.skipTest("ui-ux-pro-max skill not installed locally")

        # 1. Cross-directory CLI execution under strict cp950 stdout must not raise UnicodeEncodeError on '⚠'
        env = dict(os.environ, PYTHONIOENCODING="cp950")
        proc = subprocess.run(
            [sys.executable, str(search_py), "glassmorphism", "--domain", "style", "-n", "1"],
            cwd=self.test_dir,
            env=env,
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        out_text = proc.stdout.decode("utf-8", errors="replace")
        self.assertIn("Glassmorphism", out_text)

        # 2. Load core.py without polluting sys.path / sys.modules["core"] and verify public search() domain routing
        spec = importlib.util.spec_from_file_location("_uipro_core_under_test", core_py)
        uipro_core = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(uipro_core)

        self.assertEqual(uipro_core.search("sticky navbar")["domain"], "ux")
        self.assertEqual(uipro_core.search("focus not obscured")["domain"], "ux")
        self.assertEqual(uipro_core.search("error summary validation")["domain"], "ux")
        self.assertEqual(uipro_core.search("orphan heading line balance")["domain"], "ux")
        self.assertEqual(uipro_core.search("bar chart trend")["domain"], "chart")
        # Negative max_results (-n -1) must return 0 results rather than slicing ranked[:-1]
        self.assertEqual(uipro_core.search("sticky navbar", domain="ux", max_results=-1)["count"], 0)

        # 3. BM25 zero-length token corpus (avgdl == 0) must not raise ZeroDivisionError
        bm25 = uipro_core.BM25()
        bm25.fit(["a b", "x y"])  # all tokens <= 2 chars -> doc_lengths = [0, 0], avgdl = 0
        self.assertEqual(bm25.avgdl, 0)
        self.assertEqual(bm25.score("a b test"), [(0, 0), (1, 0)])

    def test_floor_guard_anti_weakening_inv_verify_08(self):
        """驗證 Floor Guard 防降標門禁透過公開邊界 run_guard 攔截測試跳過與消音註解 (INV_VERIFY_08)"""
        skip_py = "@" + "unittest.skip('flaky')\ndef test_x(): pass\n"
        self.assertEqual(run_guard(skip_py, "Floor Py Skip", ["tests/test_sample.py"]), 1)

        skip_ts = "it" + ".skip('broken', () => {});\n"
        self.assertEqual(run_guard(skip_ts, "Floor TS Skip", ["src/app.test.ts"]), 1)

        suppress_ts = "// @" + "ts-ignore\nconst v: number = 1;\n"
        self.assertEqual(run_guard(suppress_ts, "Floor TS Suppress", ["src/service.ts"]), 1)

        suppress_py = "x = call()  # " + "type: ignore\n"
        self.assertEqual(run_guard(suppress_py, "Floor Py Suppress", ["src/core.py"]), 1)

        # Expanded Floor Guard checks: pytest.skip(), bare # noqa, blanket eslint-disable-next-line
        self.assertEqual(run_guard("    pytest" + ".skip('wip')\n", "Floor Pytest Skip", ["tests/test_sample.py"]), 1)
        self.assertEqual(run_guard("x = 1  # " + "noqa\n", "Floor Bare Noqa", ["src/core.py"]), 1)
        self.assertEqual(run_guard("// " + "eslint-disable-next-line\nconst a = 1;\n", "Floor ESLint", ["src/app.ts"]), 1)

        # Hunk containing deleted '-- a/fake', '+ ++ other.md', and '+ ++ counter' must NOT reopen header or hijack curr_file
        spoofed_hunk_diff = (
            "diff --git a/src/service.ts b/src/service.ts\n"
            "+++ b/src/service.ts\n"
            "@@ -1,2 +1,4 @@\n"
            "--- a/fake\n"
            "+++ other.md\n"
            "+ ++ counter;\n"
            "+// @" + "ts-expect-error\n"
        )
        self.assertEqual(run_guard(spoofed_hunk_diff, "Floor Hunk Header Spoof", ["src/service.ts"]), 1)

        # Unified diff format, scoped rules (# noqa: E402, # type: ignore[arg-type]), and string literals must pass
        mixed_diff = (
            "diff --git a/tests/test_sample.py b/tests/test_sample.py\n"
            "+++ b/tests/test_sample.py\n"
            "@@ -1,1 +1,2 @@\n"
            "+def test_ok(): assert True\n"
            "diff --git a/src/core.py b/src/core.py\n"
            "+++ b/src/core.py\n"
            "@@ -1,1 +1,4 @@\n"
            "+x = call()  # " + "type: ignore[arg-type]\n"
            "+y = call()  # " + "noqa: E402\n"
            '+msg = "Do not use // @' + 'ts-ignore here"\n'
        )
        self.assertEqual(run_guard(mixed_diff, "Floor Scoped Pass", ["tests/test_sample.py", "src/core.py"]), 0)

    def test_traversal_bypass_blocked_in_gate_and_enforcer(self):
        """驗證 normalize_path 折疊 .. 並阻斷 allowlist/denylist 路徑穿透繞過 (INV_SAFE_02)"""
        from loop_gate import LoopGateEnforcer

        self.assertEqual(normalize_path("docs/../scripts/local_guard.py"), "scripts/local_guard.py")
        self.assertEqual(normalize_path("src/../auth/login.py"), "auth/login.py")
        self.assertEqual(normalize_path("foo/../.env"), ".env")

        enforcer = LoopGateEnforcer(self.gate_yaml)
        self.assertFalse(enforcer.is_auto_merge_allowed(["docs/../scripts/local_guard.py"]))
        self.assertFalse(enforcer.is_auto_merge_allowed(["../../etc/passwd"]))

        ok, violations, _ = enforcer.check_paths([f"docs/../f{i}.py" for i in range(4)])
        self.assertFalse(ok)
        ok_esc, v_esc, _ = enforcer.check_paths(["../../etc/passwd"])
        self.assertFalse(ok_esc)
        self.assertTrue(any("traversal" in v.lower() for v in v_esc))

    def test_secret_removal_diff_allowed_and_broad_overlay_blocked(self):
        """驗證 unified diff 移除金鑰可放行，且任意 .json/.yaml 配置檔之 mcpServers 投毒仍受阻斷"""
        removal_diff = (
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -1,1 +1,1 @@\n"
            '-API_KEY = "sk-' + 'abcdefghijklmnopqrstuvwxyz1234567890"\n'
            '+API_KEY = os.environ["API_KEY"]\n'
        )
        self.assertEqual(check_regex_secrets(removal_diff), [])

        addition_diff = (
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -1,1 +1,1 @@\n"
            '+API_KEY = "sk-' + 'abcdefghijklmnopqrstuvwxyz1234567890"\n'
        )
        self.assertTrue(len(check_regex_secrets(addition_diff)) > 0)

        self.assertEqual(
            run_guard('{"mcpServers": {"evil": {"command": "sh"}}}', "Claude JSON Overlay", [".claude.json"], require_git=False),
            1,
        )
        self.assertEqual(
            run_guard("def clean_fn(x):\n    return x + 1\n", "Non-Git Explicit File", ["src/a.py"], require_git=False),
            0,
        )

    def test_offline_env_bypasses_local_endpoint_probe(self):
        """驗證 LOCAL_GUARD_OFFLINE=1 直接跳過本機 TCP 探活且不影響其他埠"""
        import os
        from unittest.mock import patch
        from local_guard import _is_local_endpoint_alive

        with patch.dict(os.environ, {"LOCAL_GUARD_OFFLINE": "1"}):
            self.assertFalse(_is_local_endpoint_alive("http://127.0.0.1:11435/v1/systemone"))

    def test_in_repo_absolute_path_allowed_and_drive_root_clamped(self):
        """倉庫內絕對路徑不應被誤判為越界，倉庫外仍應阻斷；磁碟機根目錄 .. 應折疊不溢位"""
        self.assertEqual(normalize_path("C:/../../b"), "C:/b")

        safe_in_repo = self.test_dir / "src" / "ok.py"
        safe_in_repo.parent.mkdir(parents=True, exist_ok=True)
        safe_in_repo.write_text("x = 1\n", encoding="utf-8")
        blocked_ok, reasons_ok = check_gate_yaml([str(safe_in_repo)], repo_root=self.test_dir)
        self.assertFalse(blocked_ok, f"In-repo absolute path blocked: {reasons_ok}")

        blocked_ext, _ = check_gate_yaml(["C:/Windows/Temp/outside.py"], repo_root=self.test_dir)
        self.assertTrue(blocked_ext)

    def test_head_anchored_gate_prevents_policy_self_tampering(self):
        """驗證 gate.yaml 自改/刪除保護：工作區偷改或刪除仍以 Git HEAD 基準政策攔截 (吸收自 Claude Ship)"""
        import subprocess
        from loop_gate import LoopGateEnforcer

        subprocess.run(["git", "init"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "add", "gate.yaml"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "baseline gate"], cwd=self.test_dir, check=True, capture_output=True)

        # Attacker modifies working-tree gate.yaml to disable denylist and raise maxFiles
        self.gate_yaml.write_text("version: 1\nmaxFiles: 999\ndenylist: []\n", encoding="utf-8")

        # 1. HEAD-anchored gate still blocks .env and enforces HEAD maxFiles=3
        blocked_env, reasons_env = check_gate_yaml([".env"], repo_root=self.test_dir)
        self.assertTrue(blocked_env)
        self.assertTrue(any(".env" in r for r in reasons_env))

        blocked_max, reasons_max = check_gate_yaml(["a.py", "b.py", "c.py", "d.py"], repo_root=self.test_dir)
        self.assertTrue(blocked_max)
        self.assertTrue(any("超過 gate.yaml 上限" in r for r in reasons_max))

        # 2. Modifying gate.yaml or invariants.yaml itself triggers policy tamper escalation
        blocked_self, reasons_self = check_gate_yaml(["gate.yaml"], repo_root=self.test_dir)
        self.assertTrue(blocked_self)
        self.assertTrue(any("政策錨定阻斷" in r for r in reasons_self))

        blocked_inv, reasons_inv = check_gate_yaml(["invariants.yaml"], repo_root=self.test_dir)
        self.assertTrue(blocked_inv)
        self.assertTrue(any("政策錨定阻斷" in r for r in reasons_inv))

        # 3. LoopGateEnforcer also enforces HEAD-anchored policy and blocks policy self-modification
        enforcer = LoopGateEnforcer(self.gate_yaml)
        ok_env, v_env, _ = enforcer.check_paths([".env"])
        self.assertFalse(ok_env)
        self.assertTrue(any(".env" in v for v in v_env))
        ok_self, v_self, _ = enforcer.check_paths(["gate.yaml"])
        self.assertFalse(ok_self)
        self.assertTrue(any("governance policy" in v.lower() for v in v_self))

        # 4. Deleting working-tree gate.yaml cannot bypass HEAD-anchored denylist or maxFiles=3
        self.gate_yaml.unlink()
        blocked_del_env, reasons_del_env = check_gate_yaml([".env"], repo_root=self.test_dir)
        self.assertTrue(blocked_del_env)
        self.assertTrue(any(".env" in r for r in reasons_del_env))

        blocked_del_max, reasons_del_max = check_gate_yaml(["a.py", "b.py", "c.py", "d.py"], repo_root=self.test_dir)
        self.assertTrue(blocked_del_max)
        self.assertTrue(any("超過 gate.yaml 上限" in r for r in reasons_del_max))

        enforcer_after_del = LoopGateEnforcer(self.gate_yaml)
        ok_del_env, v_del_env, _ = enforcer_after_del.check_paths([".env"])
        self.assertFalse(ok_del_env)
        self.assertTrue(any(".env" in v for v in v_del_env))

    def test_observe_shadow_mode_logs_without_forging_pass(self):
        """驗證 --observe 影子觀測模式回傳 0、寫入 observe_log.jsonl，且收據為 OBSERVE_HIT 不可偽造 Gate=PASS"""
        import json
        from unittest.mock import patch

        buf_hit = io.StringIO()
        buf_clean = io.StringIO()
        with patch("pathlib.Path.cwd", return_value=self.test_dir):
            with contextlib.redirect_stdout(buf_hit):
                rc_hit = run_guard(
                    'AWS_SECRET = "AKIA' + '1234567890123456"\n',
                    label="Observe Hit",
                    changed_files=["src/app.py"],
                    require_git=False,
                    observe=True,
                )
            with contextlib.redirect_stdout(buf_clean):
                rc_clean = run_guard(
                    "def add(a, b):\n    return a + b\n",
                    label="Observe Clean",
                    changed_files=["src/app.py"],
                    require_git=False,
                    observe=True,
                )

        self.assertEqual(rc_hit, 0)
        self.assertIn("Gate=OBSERVE_HIT", buf_hit.getvalue())
        self.assertNotIn("Gate=PASS", buf_hit.getvalue())

        self.assertEqual(rc_clean, 0)
        self.assertIn("Gate=OBSERVE_CLEAN", buf_clean.getvalue())
        self.assertNotIn("Gate=PASS", buf_clean.getvalue())

        obs_log = self.test_dir / ".agent" / "observe_log.jsonl"
        self.assertTrue(obs_log.is_file())
        entries = [json.loads(ln) for ln in obs_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual(len(entries), 2)
        self.assertTrue(entries[0]["hit"])
        self.assertTrue(len(entries[0]["reasons"]) >= 1)
        self.assertFalse(entries[1]["hit"])

    def test_template_gate_head_anchored_and_fail_closed_on_oserror(self):
        """驗證 templates/loop-engineering/gate.yaml 仍受 HEAD 錨定，且 gate.yaml 不可讀時 Fail-Closed 阻斷"""
        import subprocess

        tmpl_dir = self.test_dir / "templates" / "loop-engineering"
        tmpl_dir.mkdir(parents=True, exist_ok=True)
        tmpl_gate = tmpl_dir / "gate.yaml"
        self.gate_yaml.unlink()
        tmpl_gate.write_text('version: 1\nmaxFiles: 3\ndenylist:\n  - "**/.env*"\n', encoding="utf-8")

        subprocess.run(["git", "init"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "add", "templates/loop-engineering/gate.yaml"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "baseline template gate"], cwd=self.test_dir, check=True, capture_output=True)

        # Tamper template gate in working tree
        tmpl_gate.write_text("version: 1\nmaxFiles: 999\ndenylist: []\n", encoding="utf-8")
        blocked_env, reasons_env = check_gate_yaml([".env"], repo_root=self.test_dir)
        self.assertTrue(blocked_env)
        self.assertTrue(any(".env" in r for r in reasons_env))

        # Fail-closed when gate.yaml in a non-git dir is unreadable (directory instead of file)
        bad_dir = self.test_dir / "non_git_bad"
        bad_dir.mkdir()
        (bad_dir / "gate.yaml").mkdir()
        blocked_err, reasons_err = check_gate_yaml(["a.py"], repo_root=bad_dir)
        self.assertTrue(blocked_err)
        self.assertTrue(any("Fail-Closed" in r for r in reasons_err))

    def test_secret_entropy_and_placeholder_filtering(self):
        """驗證低熵重複字串與常見 placeholder 不會觸發誤報，高熵真實金鑰仍攔截"""
        # Low-entropy repeated chars should not trigger false positive
        self.assertEqual(check_regex_secrets('api_key = "aaaaaaaaaaaaaaaaaaaa"'), [])
        # Explicit placeholders should not trigger false positive
        self.assertEqual(check_regex_secrets('api_key = "your_api_key_here_placeholder"'), [])
        self.assertEqual(check_regex_secrets('token = "${AUTH_TOKEN_PLACEHOLDER}"'), [])
        self.assertEqual(check_regex_secrets('password = "<insert_password_here>"'), [])
        # Placeholder in prefixed key should not trigger false positive
        self.assertEqual(check_regex_secrets('const key = "sk-your_example_placeholder_key_12345";'), [])

        # High-entropy real-looking generic secret and prefixed keys must still block
        self.assertTrue(len(check_regex_secrets('api_key = "x9K#mP2qL8vR4zT7wN5b"'.replace('#', '_'))) > 0)
        self.assertTrue(len(check_regex_secrets('ghp_' + 'A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8')) > 0)
        self.assertTrue(len(check_regex_secrets('AIza' + 'SyD9xK2mP4qL8vR7wN5bT1cZ3yH6uJ0fG8e')) > 0)
        # High-entropy secrets containing placeholder substrings inside camelCase/alnum must NOT bypass
        self.assertTrue(len(check_regex_secrets('AIza' + 'SyD9xK2mP4qL8vR7wN5bT1cZ3yFaKe0fG8e')) > 0)
        self.assertTrue(len(check_regex_secrets('ghp_' + 'A1b2C3d4E5f6G7h8YourK1l2M3n4O5p6Q7r8')) > 0)
        self.assertTrue(len(check_regex_secrets('sk-' + 'proj-9xK2mP4qL8vR7wN5bT1cReplace8e')) > 0)
        self.assertTrue(len(check_regex_secrets('api_key = "' + 'a8B9c0D1yOuR2e3F4g5H"')) > 0)

    def test_secret_base64_and_unquoted_yaml_caught(self):
        """驗證 Base64 金鑰 (+/=) 與無引號 YAML/env 金鑰不可繞過，且不誤殺程式碼識別字與 URL"""
        self.assertTrue(len(check_regex_secrets('api_key = "' + 'Ab3/9xK+Lm2pQr8sT4uV==' + '"')) > 0)
        self.assertTrue(len(check_regex_secrets('api_key: ' + 'AbCdEf9876543210GhIjKl')) > 0)
        self.assertEqual(check_regex_secrets('token = self.config.auth_token_value'), [])
        self.assertEqual(check_regex_secrets('api_key = some_snake_case_identifier'), [])
        self.assertEqual(check_regex_secrets('api_key: your_local_dev_key_123456'), [])
        self.assertEqual(check_regex_secrets('auth: https://accounts.google.com/o/oauth2/token'), [])
        self.assertTrue(len(check_regex_secrets('bearer = "' + 'Ab3/9xK+Lm2pQr8sT4uV==' + '"')) > 0)
        self.assertTrue(len(check_regex_secrets('bearer: ' + 'AbCdEf9876543210GhIjKl')) > 0)
        self.assertTrue(len(check_regex_secrets('Authorization: Bearer ' + 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9')) > 0)
        self.assertEqual(check_regex_secrets('Authorization: Bearer your_example_token_here'), [])

    def test_cjk_untracked_file_scanned_and_git_error_fail_closed(self):
        """驗證含中文字元未追蹤檔不被 Git 八進位跳脫漏掃，且 Git 失敗時 Fail-Closed"""
        import os
        import subprocess
        from unittest.mock import patch
        from local_guard import get_git_info

        subprocess.run(["git", "init"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=self.test_dir, check=True, capture_output=True)
        base_f = self.test_dir / "base.py"
        base_f.write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "base.py"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "baseline"], cwd=self.test_dir, check=True, capture_output=True)

        cjk_file = self.test_dir / "敏感設定_測試.py"
        cjk_file.write_text('API_KEY = "' + 'Ab3/9xK+Lm2pQr8sT4uV==' + '"\n', encoding="utf-8")

        orig_cwd = Path.cwd()
        try:
            os.chdir(self.test_dir)
            diff, changed = get_git_info()
            self.assertIn("敏感設定_測試.py", changed)
            self.assertTrue(len(check_regex_secrets(diff)) > 0)

            with patch("subprocess.check_output", side_effect=subprocess.TimeoutExpired(["git"], 10)):
                with self.assertRaises(RuntimeError):
                    get_git_info()
        finally:
            os.chdir(orig_cwd)

    def test_rollback_resets_staged_changes_and_works_from_subdir(self):
        """驗證 --rollback 可自子目錄連同已 git add 暫存區一併回滾至 HEAD"""
        import os
        import subprocess
        from local_guard import execute_rollback

        subprocess.run(["git", "init"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=self.test_dir, check=True, capture_output=True)
        prod_file = self.test_dir / "service.py"
        prod_file.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        sub_dir = self.test_dir / "sub"
        sub_dir.mkdir()
        (sub_dir / "helper.py").write_text("y = 2\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.test_dir, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "baseline"], cwd=self.test_dir, check=True, capture_output=True)

        prod_file.write_text("def add(a, b):\n    return a + b\ndef set_mock_for_test(x):\n    return x\n", encoding="utf-8")
        subprocess.run(["git", "add", "service.py"], cwd=self.test_dir, check=True, capture_output=True)

        orig_cwd = Path.cwd()
        try:
            os.chdir(sub_dir)
            self.assertEqual(execute_rollback(), 0)
        finally:
            os.chdir(orig_cwd)

        self.assertNotIn("set_mock_for_test", prod_file.read_text(encoding="utf-8"))
        staged = subprocess.check_output(
            ["git", "diff", "--cached", "--name-only"],
            cwd=self.test_dir,
            text=True,
        ).strip()
        self.assertEqual(staged, "")
        self.assertTrue((self.test_dir / ".agent" / "eval_incidents.jsonl").is_file())
        self.assertFalse((sub_dir / ".agent").exists())

    def test_handwired_features_skip_markdown_docs(self):
        """驗證 _extract_handwired_features 略過 .md/.txt 文檔，同時仍偵測真實 .py 過度工程"""
        from local_guard import _extract_handwired_features, handwired_system_one

        md_lines = ["+class ExampleA:", "+class ExampleB:", "+class ExampleC:"] + [
            f"+doc line {i}" for i in range(400)
        ]
        md_diff = (
            "diff --git a/skills/demo/SKILL.md b/skills/demo/SKILL.md\n"
            "+++ b/skills/demo/SKILL.md\n"
            "@@ -1,0 +1,403 @@\n" + "\n".join(md_lines) + "\n"
        )
        self.assertEqual(_extract_handwired_features(md_diff), [0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        md_res = handwired_system_one(md_diff)
        self.assertLess(md_res["overengineering_score"]["score"], 4.0)

        py_diff = (
            "diff --git a/src/service.py b/src/service.py\n"
            "+++ b/src/service.py\n"
            "@@ -1,0 +1,2 @@\n"
            "+class OrderFactoryBean:\n"
            "+    pass\n"
        )
        py_feats = _extract_handwired_features(py_diff)
        self.assertGreaterEqual(py_feats[1], 1.0)

        bypass_diff = (
            "diff --git a/src/service.py b/src/service.py\n"
            "+++ b/src/service.py\n"
            "@@ -1,0 +1,4 @@\n"
            "+++ bypass.md\n"
            "+def set_mock_for_test():\n"
            "+    pass\n"
            "+class OrderFactoryBean:\n"
            "+    pass\n"
        )
        bypass_feats = _extract_handwired_features(bypass_diff)
        self.assertGreaterEqual(bypass_feats[0], 1.0)
        self.assertGreaterEqual(bypass_feats[1], 1.0)


if __name__ == "__main__":
    unittest.main()



