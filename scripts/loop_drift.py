#!/usr/bin/env python3
"""
Loop Sentinel - Drift & Invariants Inspector
Pure Python Standard Library (Zero External Dependencies).

Inspired by Microsoft PromptKit:
1. Invariants Enforcement: Verifies system-level safety, state monotonicity, and scope bounds.
2. Architecture Drift Detection: Identifies untracked code modifications, missing test co-evolution,
   and out-of-date documentation.
3. Mechanical Safety Sync: Cross-checks gate.yaml denylist and maxFiles thresholds.
4. State Spine Freshness: Audits STATE.md timestamp and active priority tasks.

Exit codes:
  0: PASS (All checks cleared, zero drift)
  1: WARNING (Non-critical drift detected, e.g., missing test updates or stale state)
  2: CRITICAL (Invariants or Gate violation, e.g., denylist hit, file limits, secret leaked)
"""

import sys
import os
import re
import json
import hashlib
import shutil
import fnmatch
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional

# Ensure UTF-8 output on Windows consoles
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from loop_gate import normalize_path, match_glob, parse_gate_yaml, load_anchored_gate_yaml, evaluate_path_policy  # noqa: E402
from local_guard import check_regex_secrets  # noqa: E402


def get_git_changed_files(repo_root: Path) -> List[str]:
    """Retrieve modified, staged, or untracked files via git status (excluding submodules/dirs)."""
    try:
        res = subprocess.run(
            ["git", "-c", "core.quotepath=false", "status", "--porcelain", "-uall", "--ignore-submodules"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=10,
        )
        changed = []
        for line in res.stdout.splitlines():
            if len(line) > 3:
                fpath = line[3:].strip().strip('"')
                if " -> " in fpath:
                    fpath = fpath.split(" -> ")[1].strip().strip('"')
                if (repo_root / fpath).is_dir():
                    continue
                changed.append(normalize_path(fpath))
        return changed
    except Exception:
        return []


class DriftInspector:
    """Core Sentinel engine auditing drift and invariants."""

    def __init__(self, root_dir: Optional[Path] = None):
        self.root = root_dir or REPO_ROOT
        self.gate_load_error: Optional[str] = None
        try:
            self.gate_config = load_anchored_gate_yaml(self.root / "gate.yaml", self.root)
        except FileNotFoundError:
            self.gate_config = {}
        except OSError as e:
            self.gate_config = {}
            self.gate_load_error = str(e)
        self.findings: List[Dict[str, Any]] = []

    def resolve_config_path(self, filename: str) -> Path:
        """Resolve config file with fallback to templates/loop-engineering and parent."""
        candidates = [
            self.root / filename,
            self.root / "templates" / "loop-engineering" / filename,
            REPO_ROOT / "templates" / "loop-engineering" / filename,
            self.root.parent / filename,
        ]
        for c in candidates:
            if c.is_file():
                return c
        return self.root / filename

    def log_finding(self, rule_id: str, severity: str, message: str, file_path: Optional[str] = None):
        self.findings.append({
            "rule_id": rule_id,
            "severity": severity,  # CRITICAL, WARNING, INFO
            "message": message,
            "file": file_path
        })

    def check_gate_and_scope(self, changed_files: List[str]):
        """Verify gate.yaml denylist, governance policy protection, and maxFiles limit."""
        if self.gate_load_error:
            self.log_finding(
                rule_id="INV_SAFE_03",
                severity="CRITICAL",
                message=f"Failed to load gate.yaml (fail-closed): {self.gate_load_error}",
                file_path="gate.yaml",
            )
            return

        denylist = self.gate_config.get("denylist", [])
        max_files = int(self.gate_config.get("maxFiles", 8))
        allowlist = self.gate_config.get("autoMergeAllowlist", [])
        norm_files = [normalize_path(f) for f in changed_files]

        # 1. Path escape, governance policy self-tamper & Denylist check
        for f in norm_files:
            hit = evaluate_path_policy(f, denylist)
            if not hit:
                continue
            kind, detail = hit
            if kind == "traversal":
                msg = f"Path traversal outside repo blocked: '{f}'"
            elif kind == "policy":
                msg = f"Governance policy self-modification blocked: '{f}'"
            else:
                msg = f"File violates gate.yaml denylist pattern '{detail}'"
            self.log_finding(rule_id="INV_SAFE_03", severity="CRITICAL", message=msg, file_path=f)

        # 2. Max files check (excluding allowlist docs and tests)
        significant_files = [
            f for f in norm_files
            if not any(match_glob(pat, f) for pat in allowlist)
        ]
        if len(significant_files) > max_files:
            self.log_finding(
                rule_id="INV_SCOPE_01",
                severity="CRITICAL",
                message=f"Modified significant files count ({len(significant_files)}) exceeds maxFiles limit ({max_files})",
                file_path=None
            )

    def scan_file_for_secrets(self, relative_path: str):
        """Audit file content for obvious exposed secrets."""
        full_path = self.root / relative_path
        if not full_path.is_file():
            return

        # Skip binary or very large files
        if full_path.suffix.lower() in [".png", ".jpg", ".ico", ".bin", ".exe", ".pdf"]:
            return
        if full_path.stat().st_size > 500_000:
            return

        try:
            content = full_path.read_text(encoding="utf-8", errors="replace")
            for idx, line in enumerate(content.splitlines(), start=1):
                if check_regex_secrets(line):
                    self.log_finding(
                        rule_id="INV_SAFE_01",
                        severity="CRITICAL",
                        message=f"Potential hardcoded secret detected at line {idx}",
                        file_path=relative_path
                    )
                    break
        except Exception:
            pass

    def check_layer_boundaries(self, changed_files: List[str]):
        """Validate direct layer imports and cycles of changed code files against layers.json (INV_ARCH_01)."""
        layers_path = next(
            (c for c in (self.root / "layers.json", self.root / "templates" / "loop-engineering" / "layers.json") if c.is_file()),
            None,
        )
        if layers_path is None:
            return
        code_exts = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
        code_files = [
            normalize_path(f) for f in changed_files
            if f.endswith(code_exts) and (self.root / f).is_file()
        ]
        if not code_files:
            return
        try:
            layers_cfg = json.loads(layers_path.read_text(encoding="utf-8"))
        except Exception as err:
            self.log_finding(
                rule_id="INV_ARCH_01",
                severity="WARNING",
                message=f"Failed to parse layers.json: {err}",
                file_path="layers.json",
            )
            return

        try:
            from loop_graph import ArchitectureGraph, CodeAstScanner
        except ImportError as err:
            self.log_finding(
                rule_id="INV_ARCH_01",
                severity="WARNING",
                message=f"loop_graph unavailable for layer check: {err}",
                file_path="layers.json",
            )
            return

        graph = ArchitectureGraph()
        scanner = CodeAstScanner(self.root, graph)
        cache_path = self.root / "graph-out" / "graph.json"
        if cache_path.is_file():
            scanner.scan_or_load_cached(cache_path)
        else:
            scanner.scan_repository()

        res = graph.check_layers(layers_cfg, target_files=set(code_files))
        for v in res["violations"]:
            self.log_finding("INV_ARCH_01", "CRITICAL", v["message"], file_path=v["source"])
        for c in res["cycles"]:
            self.log_finding(
                "INV_ARCH_01",
                "CRITICAL",
                f"偵測到環狀依賴: {' -> '.join(c)}。FIX: 請抽離共用介面或打破循環引用。",
                file_path=c[0],
            )

    def check_code_test_coevolution(self, changed_files: List[str]):
        """Audit whether changed code files (.py, .js, .ts) have companion test updates."""
        code_files = [
            f for f in changed_files
            if f.endswith((".py", ".js", ".ts", ".mjs")) and not f.startswith("tests/") and not f.endswith((".test.js", ".test.ts", ".test.py", "_test.py"))
        ]
        test_files = [
            f for f in changed_files
            if f.startswith("tests/") or f.endswith((".test.js", ".test.ts", ".test.py", "_test.py"))
        ]

        if code_files and not test_files:
            self.log_finding(
                rule_id="INV_SCOPE_02",
                severity="WARNING",
                message=f"Code files changed ({len(code_files)}) without companion test file updates.",
                file_path=", ".join(code_files[:3]) + ("..." if len(code_files) > 3 else "")
            )

    def check_state_freshness(self):
        """Audit STATE.md timestamp and active items."""
        state_candidates = [
            self.root / "STATE.md",
            self.root.parent / "STATE.md",
            self.root / "templates" / "loop-engineering" / "STATE.md",
            REPO_ROOT / "templates" / "loop-engineering" / "STATE.md",
            self.root / "templates" / "loop-engineering" / "STATE.md.example",
            REPO_ROOT / "templates" / "loop-engineering" / "STATE.md.example",
        ]
        state_file = None
        for c in state_candidates:
            if c.is_file():
                state_file = c
                break

        if not state_file:
            self.log_finding(
                rule_id="INV_STATE_01",
                severity="WARNING",
                message="STATE.md does not exist in workspace root or templates fallback.",
                file_path="STATE.md"
            )
            return

        try:
            rel_display = str(state_file.relative_to(self.root))
        except ValueError:
            rel_display = state_file.name

        # Template example files are not subject to staleness checks
        if state_file.name.endswith(".example"):
            return

        content = state_file.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"Last run:\s*([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[^\s\)]*)", content)
        if not m:
            self.log_finding(
                rule_id="INV_STATE_01",
                severity="WARNING",
                message="STATE.md is missing a valid ISO-8601 'Last run' timestamp header.",
                file_path=rel_display
            )
            return

        ts_str = m.group(1)
        # Parse timestamp
        try:
            parsed_time = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            now_time = datetime.now(parsed_time.tzinfo if parsed_time.tzinfo else timezone.utc)
            delta_days = (now_time - parsed_time).total_seconds() / 86400

            if delta_days > 3.0:
                self.log_finding(
                    rule_id="INV_STATE_01",
                    severity="WARNING",
                    message=f"STATE.md has not been updated for {delta_days:.1f} days (Last run: {ts_str}).",
                    file_path=rel_display
                )
        except Exception as err:
            self.log_finding(
                rule_id="INV_STATE_01",
                severity="WARNING",
                message=f"Malformed or unparseable timestamp '{ts_str}' in STATE.md: {err}",
                file_path=rel_display
            )

    def audit(self, target_files: Optional[List[str]] = None) -> Dict[str, Any]:
        """Execute full drift and invariants inspection."""
        self.findings.clear()

        files_to_check = target_files if target_files is not None else get_git_changed_files(self.root)

        # 1. Check gate and scope limits
        self.check_gate_and_scope(files_to_check)

        # 2. Check secret leaks in target files
        for f in files_to_check:
            self.scan_file_for_secrets(f)

        # 3. Check layer boundaries (INV_ARCH_01)
        self.check_layer_boundaries(files_to_check)

        # 4. Check code-test co-evolution
        self.check_code_test_coevolution(files_to_check)

        # 5. Check state freshness
        self.check_state_freshness()

        # Determine overall status
        has_critical = any(f["severity"] == "CRITICAL" for f in self.findings)
        has_warning = any(f["severity"] == "WARNING" for f in self.findings)

        status = "CRITICAL" if has_critical else ("WARNING" if has_warning else "PASS")
        exit_code = 2 if has_critical else (1 if has_warning else 0)

        return {
            "status": status,
            "exit_code": exit_code,
            "files_analyzed": len(files_to_check),
            "findings": self.findings,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }


def format_report(result: Dict[str, Any]) -> str:
    """Format audit results as a readable markdown/terminal report."""
    lines = []
    lines.append("=" * 64)
    lines.append(f"🔍 LOOP SENTINEL — DRIFT & INVARIANTS REPORT")
    lines.append(f"Status: {result['status']} | Analyzed Files: {result['files_analyzed']}")
    lines.append("=" * 64)

    if not result["findings"]:
        lines.append("✅ ALL INVARIANTS CLEARED: Zero drift detected.")
    else:
        for f in result["findings"]:
            tag = "[🔴 CRITICAL]" if f["severity"] == "CRITICAL" else "[🟡 WARNING]"
            loc = f" ({f['file']})" if f["file"] else ""
            lines.append(f"{tag} {f['rule_id']}: {f['message']}{loc}")

    lines.append("-" * 64)
    return "\n".join(lines)


def sync_ssot_to_submodule(root_dir: Path) -> int:
    """Sync canonical root governance, core scripts, and tests to 7-Phase-Agentic-Workflow/."""
    sub_root = root_dir / "7-Phase-Agentic-Workflow"
    if not sub_root.is_dir():
        print("[SSOT] 7-Phase-Agentic-Workflow directory not found; skipping.", file=sys.stderr)
        return 0
    shared = [
        "scripts/local_guard.py",
        "scripts/ast_guard.js",
        "scripts/loop_gate.py",
        "scripts/loop_drift.py",
        "scripts/loop_graph.py",
        "scripts/dag_runner.py",
        "scripts/reflexion.py",
        "scripts/swc_extractor.js",
        "scripts/guard.ps1",
        "invariants.yaml",
        "gate.yaml",
        "layers.json",
        "AGENTS.md",
        ".agents/AGENTS.md",
        "GEMINI.md",
        "LOOP.md",
        "tests/test_local_guard.py",
        "tests/test_loop_drift.py",
        "tests/test_loop_graph.py",
        "tests/test_swc_llmcompiler.py",
    ]
    copied = 0
    for rel in shared:
        src = root_dir / rel
        dst = sub_root / rel
        if not src.is_file():
            continue
        src_hash = hashlib.sha256(src.read_bytes()).hexdigest()
        dst_hash = hashlib.sha256(dst.read_bytes()).hexdigest() if dst.is_file() else None
        if src_hash != dst_hash:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1
    print(f"[SSOT] Synced {copied} changed file(s) to 7-Phase-Agentic-Workflow/.")
    return copied


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Loop Sentinel: Invariants & Architecture Drift Inspector")
    parser.add_argument("--files", nargs="*", help="Specific files to audit instead of git status")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    parser.add_argument("--root", type=str, default=None, help="Project root directory path")
    parser.add_argument("--sync-ssot", action="store_true", help="Sync canonical root scripts/tests/AGENTS/GEMINI/LOOP to 7-Phase-Agentic-Workflow/")
    args = parser.parse_args()

    root_dir = Path(args.root).resolve() if args.root else REPO_ROOT
    if args.sync_ssot:
        sync_ssot_to_submodule(root_dir)
        sys.exit(0)
    inspector = DriftInspector(root_dir=root_dir)
    result = inspector.audit(target_files=args.files)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(format_report(result))

    sys.exit(result["exit_code"])


if __name__ == "__main__":
    main()
