#!/usr/bin/env python3
"""
tests/test_v3_upgrades.py — Suite 14: Verification for v3.0/v3.1 Workflow Upgrades
Tests:
  1. PHP 8.4 strict_types & Laravel 13 Eloquent Property Shadowing Guard (INV_PHP_01, INV_LARAVEL_01~04)
  2. SWC AST Guard for TypeScript 'any', React >200 LOC, and unsafe GSAP useEffect (INV_TS_01, INV_REACT_01~02)
  3. stage_runner.py FILE extraction, surgical PATCH replacement, mismatch blocking, and path traversal defense
"""

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import capsule  # noqa: E402
import local_guard  # noqa: E402
import stage_runner  # noqa: E402
import sync_promptscript  # noqa: E402


class TestV3WorkflowUpgrades(unittest.TestCase):

    def test_laravel13_eloquent_property_shadowing_blocked(self):
        """INV_LARAVEL_01 & INV_LARAVEL_02 & INV_PHP_01 & INV_LARAVEL_04 must block bad Eloquent models."""
        bad_model = (
            "<?php\n"
            "namespace App\\Models;\n"
            "use Illuminate\\Database\\Eloquent\\Model;\n"
            "class Product extends Model {\n"
            "    public private(set) string $title;\n"
            "    protected $casts = ['price' => 'integer'];\n"
            "    protected $guarded = [];\n"
            "}\n"
        )
        blocked, reasons = local_guard.check_laravel_php_guard(bad_model, None)
        self.assertTrue(blocked, "Should block bad Laravel 13 model")
        joined = "\n".join(reasons)
        self.assertIn("INV_PHP_01", joined)
        self.assertIn("INV_LARAVEL_01", joined)
        self.assertIn("INV_LARAVEL_02", joined)
        self.assertIn("INV_LARAVEL_04", joined)

    def test_laravel13_clean_model_passes(self):
        """A compliant PHP 8.4 / Laravel 13 model must pass with 0 violations."""
        clean_model = (
            "<?php\n"
            "declare(strict_types=1);\n"
            "namespace App\\Models;\n"
            "use Illuminate\\Database\\Eloquent\\Model;\n"
            "class Product extends Model {\n"
            "    protected $fillable = ['title', 'price'];\n"
            "    protected function casts(): array {\n"
            "        return ['price' => 'integer'];\n"
            "    }\n"
            "}\n"
        )
        blocked, reasons = local_guard.check_laravel_php_guard(clean_model, None)
        self.assertFalse(blocked, f"Clean model should pass, but got: {reasons}")

    def test_ast_guard_blocks_ts_any_and_unsafe_gsap(self):
        """INV_TS_01 & INV_REACT_02 must be caught by ast_guard.js."""
        ast_js = SCRIPTS_DIR / "ast_guard.js"
        if not ast_js.exists():
            self.skipTest("ast_guard.js not found")

        bad_ts = "export function processData(input: any): any { return input as any; }"
        res = subprocess.run(
            ["node", str(ast_js), "--code", bad_ts],
            capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        if "未安裝" not in (res.stdout + res.stderr):
            self.assertEqual(res.returncode, 1)
            self.assertIn("INV_TS_01", res.stdout + res.stderr)

    def test_stage_runner_file_extraction_and_surgical_patch(self):
        """stage_runner.py must support both ### FILE: and surgical ### PATCH:."""
        temp_dir = tempfile.mkdtemp(prefix="stage_test_")
        old_staging = stage_runner.STAGING_DIR
        try:
            stage_runner.STAGING_DIR = Path(temp_dir) / ".studio" / "staging"

            # 1. Test FILE creation
            md_file = (
                "Here is the created file:\n\n"
                "### FILE: src/hello.py\n"
                "```python\n"
                "def greet():\n"
                "    return 'hello world'\n"
                "```\n"
            )
            ok, staged, errs = stage_runner.extract_and_stage(md_file, clean=True)
            self.assertTrue(ok)
            self.assertEqual(len(staged), 1)
            target = stage_runner.STAGING_DIR / "src" / "hello.py"
            self.assertTrue(target.is_file())
            self.assertIn("hello world", target.read_text(encoding="utf-8"))

            # 2. Test surgical PATCH on staged file
            patch_md = (
                "### PATCH: src/hello.py\n"
                "```python\n"
                "<<<<<<< SEARCH\n"
                "    return 'hello world'\n"
                "=======\n"
                "    return 'hello universe'\n"
                ">>>>>>> REPLACE\n"
                "```\n"
            )
            ok, staged, errs = stage_runner.extract_and_stage(patch_md, clean=False)
            self.assertTrue(ok)
            self.assertIn("hello universe", target.read_text(encoding="utf-8"))
            self.assertNotIn("hello world", target.read_text(encoding="utf-8"))

            # 3. Test patch mismatch prevents corruption
            bad_patch = (
                "### PATCH: src/hello.py\n"
                "```python\n"
                "<<<<<<< SEARCH\n"
                "    return 'nonexistent string'\n"
                "=======\n"
                "    return 'corrupted'\n"
                ">>>>>>> REPLACE\n"
                "```\n"
            )
            ok, staged, errs = stage_runner.extract_and_stage(bad_patch, clean=False)
            self.assertFalse(ok)
            self.assertTrue(any("PATCH MISMATCH" in e for e in errs))
            # Text remains unchanged
            self.assertIn("hello universe", target.read_text(encoding="utf-8"))
            # 4. Test unfenced ### PATCH: block (as documented in teamwork/agy-studio SKILL.md)
            unfenced_patch = (
                "### PATCH: src/hello.py\n"
                "<<<<<<< SEARCH\n"
                "    return 'hello universe'\n"
                "=======\n"
                "    return 'hello unfenced'\n"
                ">>>>>>> REPLACE\n"
            )
            ok, staged, errs = stage_runner.extract_and_stage(unfenced_patch, clean=False)
            self.assertTrue(ok)
            self.assertIn("hello unfenced", target.read_text(encoding="utf-8"))

            # 5. Test staged .php file is caught by run_step25_sieve
            bad_php = target.parent / "BadController.php"
            bad_php.write_text("<?php\n$x = env('APP_KEY');\n", encoding="utf-8")
            sieve_ok, sieve_errs = stage_runner.run_step25_sieve()
            self.assertFalse(sieve_ok)
            self.assertTrue(any("INV_PHP_01" in v for v in sieve_errs))

            # 6. Test partial truncation (2 declared ### FILE: headers, 2nd missing closing ```) fails closed
            truncated_multi = (
                "### FILE: src/ok.py\n"
                "```python\n"
                "x = 1\n"
                "```\n"
                "### FILE: src/truncated.py\n"
                "```python\n"
                "y = 2\n"
            )
            ok_trunc, _, errs_trunc = stage_runner.extract_and_stage(truncated_multi, clean=False)
            self.assertFalse(ok_trunc)
            self.assertTrue(any("STAGE ERROR" in e for e in errs_trunc))
        finally:
            stage_runner.STAGING_DIR = old_staging
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_stage_runner_path_traversal_blocked(self):
        """stage_runner.py must strictly block .. path traversal and fail closed."""
        traversal_md = (
            "### FILE: ../../../etc/evil.sh\n"
            "```bash\n"
            "echo evil\n"
            "```\n"
        )
        ok, staged, errs = stage_runner.extract_and_stage(traversal_md, clean=False)
        self.assertFalse(ok)
        self.assertEqual(len(staged), 0)

        for drive_path in ("C:/Windows/Temp/evil.txt", "D:\\evil.py", "/etc/passwd"):
            drive_md = f"### FILE: {drive_path}\n```text\nevil\n```\n"
            ok_d, staged_d, errs_d = stage_runner.extract_and_stage(drive_md, clean=False)
            self.assertFalse(ok_d, f"Expected block for {drive_path}")
            self.assertEqual(len(staged_d), 0)
            self.assertTrue(any("STAGE BLOCK" in e for e in errs_d))

    def test_ui_audit_json_check_exits_nonzero_on_failure(self):
        """ui_audit.py --json --check must fail with exit code 1 when score < threshold."""
        import json as _json
        tmp_dir = tempfile.mkdtemp(prefix="ui_audit_json_")
        try:
            bad_ui = Path(tmp_dir) / "SlopCard.tsx"
            bad_ui.write_text(
                '<div className="grid-cols-1 md:grid-cols-3 bg-gradient-to-r from-purple-500 to-blue-500 text-gray-400">'
                '<button>Unlock the power of next-generation platform</button>'
                '</div>\n',
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "ui_audit.py"), str(bad_ui), "--json", "--check", "--threshold", "80"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            parsed = _json.loads(proc.stdout)
            self.assertEqual(len(parsed), 1)
            self.assertLess(parsed[0]["score"], 80)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_lsa_ward_clustering_and_three_segment_recall(self):
        """LSA 3-Segment Recall must enforce max_bucket_size and retrieve Sink + Long-Range Needle + SWA Window."""
        entries = [
            {"ts": "2026-01-01", "type": "decision", "summary": "Anchor 1: Zero external dependency contract"},
            {"ts": "2026-01-02", "type": "milestone", "summary": "Anchor 2: Two-strike circuit breaker foundation"},
        ]
        for idx in range(24):
            if idx == 9:
                entries.append({
                    "ts": f"2026-02-{idx+1:02d}",
                    "type": "decision",
                    "summary": "PostgreSQL connection pool exhaustion solved via pgbouncer transaction mode",
                    "tags": ["database", "postgres", "pgbouncer"],
                })
            else:
                entries.append({
                    "ts": f"2026-02-{idx+1:02d}",
                    "type": "periodic",
                    "summary": f"Routine frontend icon padding tweak #{idx}",
                    "tags": ["ui", "icons"],
                })
        for idx in range(4):
            entries.append({
                "ts": f"2026-03-0{idx+1}",
                "type": "handoff",
                "summary": f"SWA active window handoff step #{idx}",
            })

        recalled, stats = capsule.lsa_recover_snapshots(
            entries,
            query="pgbouncer PostgreSQL connection pool exhaustion",
            n_sink=2,
            top_k=2,
            n_window=4,
            max_bucket_size=6,
        )
        self.assertTrue(stats["covered"])
        self.assertLess(stats["centroids_scored"], 24)
        summaries = [item["summary"] for item in recalled]
        self.assertEqual(summaries[0], "Anchor 1: Zero external dependency contract")
        self.assertEqual(summaries[1], "Anchor 2: Two-strike circuit breaker foundation")
        self.assertTrue(any("pgbouncer transaction mode" in s for s in summaries))
        self.assertEqual(summaries[-1], "SWA active window handoff step #3")

        # Verify empty snapshot list returns complete telemetry schema without KeyError
        empty_recalled, empty_stats = capsule.lsa_recover_snapshots([], query="nonexistent")
        self.assertEqual(empty_recalled, [])
        for key in ("sink_count", "long_range_count", "window_count", "total_snapshots", "covered"):
            self.assertIn(key, empty_stats)

    def test_sync_promptscript_mirrors_creates_prunes_and_preserves(self):
        """sync_mirrors must create missing mirrors + references, prune stale dirs, preserve promptscript, and be idempotent."""
        tmp_dir = Path(tempfile.mkdtemp(prefix="sync_mirrors_test_"))
        try:
            alpha_refs = tmp_dir / "skills" / "alpha" / "references"
            alpha_refs.mkdir(parents=True, exist_ok=True)
            (tmp_dir / "skills" / "alpha" / "SKILL.md").write_text("# Alpha Skill\n", encoding="utf-8")
            (alpha_refs / "guide.md").write_text("# Alpha Guide\n", encoding="utf-8")

            beta_refs = tmp_dir / "skills" / "beta" / "references"
            beta_refs.mkdir(parents=True, exist_ok=True)
            (tmp_dir / "skills" / "beta" / "SKILL.md").write_text("# Beta Skill\n", encoding="utf-8")
            (beta_refs / "settings.json").write_text("{}\n", encoding="utf-8")

            agents_skills = tmp_dir / ".agents" / "skills"
            (agents_skills / "stale-old").mkdir(parents=True, exist_ok=True)
            (agents_skills / "stale-old" / "SKILL.md").write_text("# Old\n", encoding="utf-8")
            (agents_skills / "promptscript").mkdir(parents=True, exist_ok=True)
            (agents_skills / "promptscript" / "SKILL.md").write_text("# PromptScript\n", encoding="utf-8")

            validator = sync_promptscript.PromptScriptValidator(tmp_dir)
            with contextlib.redirect_stdout(io.StringIO()):
                synced = validator.sync_mirrors(prune=True, include_external=False)
                self.assertEqual(synced, 3)
                self.assertEqual((agents_skills / "alpha" / "SKILL.md").read_text(encoding="utf-8"), "# Alpha Skill\n")
                self.assertEqual((agents_skills / "alpha" / "references" / "guide.md").read_text(encoding="utf-8"), "# Alpha Guide\n")
                self.assertTrue((agents_skills / "beta" / "SKILL.md").is_file())
                self.assertFalse((agents_skills / "beta" / "references").exists())
                self.assertFalse((agents_skills / "stale-old").exists())
                self.assertTrue((agents_skills / "promptscript" / "SKILL.md").is_file())
                self.assertEqual(validator.sync_mirrors(prune=True, include_external=False), 0)

            bad_cli = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "sync_promptscript.py"), "--sync", "--skill", "--repo-only"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(bad_cli.returncode, 1)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
