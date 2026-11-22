#!/usr/bin/env python3
"""
7-Phase Agentic Workflow - GEPA Self-Healing Reflective Loop
Pure Python Standard Library (Zero External Dependencies).

Implements Stanford 2025 GEPA (Generative Error-driven Prompt Adaptation)
and Path-Precise Reflexion error injection:
1. Intercepts test/validator failures.
2. Extracts precise failure coordinates (File, Line, Property Path).
3. Synthesizes targeted constraint mutations to eliminate blind trial-and-error.
4. Generates a compact Reflexion Capsule for single-turn surgical self-healing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Ensure UTF-8 output on Windows consoles
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class DiagnosticUnit:
    target_path: str
    line_number: Optional[int]
    error_category: str  # SCHEMA_VIOLATION, ASSERTION_FAILURE, SYNTAX_ERROR, RUNTIME_EXCEPTION, ENCODING_ERROR
    failure_rationale: str
    raw_snippet: str
    targeted_constraint: str


def parse_diagnostics(raw_output: str) -> List[DiagnosticUnit]:
    """Parse raw test or validator output into structured GEPA diagnostic units."""
    units: List[DiagnosticUnit] = []
    lines = raw_output.splitlines()

    # Pattern 1: Python Traceback / AssertionError
    # File "...", line 123, in ...
    trace_pattern = re.compile(r'File "([^"]+)", line (\d+), in (.+)')
    # Pattern 2: Schema validation failure
    # [FAIL] path/to/file: error message
    schema_pattern = re.compile(r'\[(?:FAIL|ERROR)\]\s+([^\s:]+)(?::(\d+))?:\s*(.+)')
    # Pattern 3: UnicodeEncodeError
    # UnicodeEncodeError: 'cp950' codec can't encode character ...
    encoding_pattern = re.compile(r"Unicode(?:Encode|Decode)Error:\s*(.+)")
    # Pattern 4: Assertion error
    assert_pattern = re.compile(r"AssertionError:\s*(.+)")

    for idx, line in enumerate(lines):
        line_clean = line.strip()

        # Check for Python traceback
        m_trace = trace_pattern.search(line_clean)
        if m_trace:
            fpath = m_trace.group(1)
            line_no = int(m_trace.group(2))
            
            # Look ahead for exception message
            ex_msg = "Unknown execution failure"
            for forward in lines[idx + 1: idx + 6]:
                if any(err_type in forward for err_type in ["Error:", "Exception:", "AssertionError"]):
                    ex_msg = forward.strip()
                    break

            cat = "ASSERTION_FAILURE" if "AssertionError" in ex_msg else "RUNTIME_EXCEPTION"
            if "Unicode" in ex_msg:
                cat = "ENCODING_ERROR"
                mutation = "MUST enforce UTF-8 reconfigure (`sys.stdout.reconfigure(encoding='utf-8')`) on Windows platforms."
            elif cat == "ASSERTION_FAILURE":
                mutation = f"MUST satisfy invariant: {ex_msg.replace('AssertionError:', '').strip()}."
            else:
                mutation = f"MUST handle exception safely with specific try/except block instead of failing."

            units.append(
                DiagnosticUnit(
                    target_path=fpath,
                    line_number=line_no,
                    error_category=cat,
                    failure_rationale=ex_msg,
                    raw_snippet=line_clean,
                    targeted_constraint=mutation,
                )
            )

        # Check for schema/validator failure
        m_schema = schema_pattern.search(line_clean)
        if m_schema:
            fpath = m_schema.group(1)
            line_no = int(m_schema.group(2)) if m_schema.group(2) else None
            msg = m_schema.group(3)
            units.append(
                DiagnosticUnit(
                    target_path=fpath,
                    line_number=line_no,
                    error_category="SCHEMA_VIOLATION",
                    failure_rationale=msg,
                    raw_snippet=line_clean,
                    targeted_constraint=f"MUST adjust file '{fpath}' to strictly conform with schema specification: {msg}.",
                )
            )

    # If no structured pattern was matched but output contains error keywords
    if not units and ("ERROR" in raw_output or "FAIL" in raw_output):
        units.append(
            DiagnosticUnit(
                target_path="system/pipeline",
                line_number=None,
                error_category="UNCLASSIFIED_FAILURE",
                failure_rationale=raw_output[:200],
                raw_snippet=raw_output[:120],
                targeted_constraint="MUST inspect underlying exit code and resolve blocker before proceeding.",
            )
        )

    return units


def format_gepa_capsule(diagnostics: List[DiagnosticUnit]) -> str:
    """Format diagnostic units into a token-optimized GEPA Reflexion Capsule."""
    out = [
        "## 🔬 GEPA Reflective Diagnosis & Targeted Mutations",
        "> Stanford 2025 GEPA Paradigm: Zero Blind Retries | Single-Turn Surgical Repair",
        "",
    ]
    for i, d in enumerate(diagnostics, 1):
        loc = f":{d.line_number}" if d.line_number else ""
        out.append(f"### [Issue {i}] {d.error_category} @ `{d.target_path}{loc}`")
        out.append(f"- **Rationale**: {d.failure_rationale}")
        out.append(f"- **Trigger Snippet**: `{d.raw_snippet}`")
        out.append(f"- **Targeted Mutation**: `{d.targeted_constraint}`")
        out.append("")

    return "\n".join(out)


def check_score_plateau(scores: List[float], max_iterations: int = 3) -> Tuple[bool, str]:
    """Evaluator-Optimizer Circuit Breaker: exit and escalate on 2-round score plateau or max iterations."""
    if len(scores) >= 2 and (scores[-1] - scores[-2]) <= 0:
        return True, f"SCORE_PLATEAU_DETECTED ({scores[-2]} -> {scores[-1]}): Diminishing returns; halt loop and escalate."
    if len(scores) >= max_iterations:
        return True, f"MAX_ITERATIONS_REACHED ({len(scores)}/{max_iterations}): Escalate to human."
    return False, "CONTINUE"


def domain_dir(domain: str) -> str:
    """Normalize domain name into a traversal-safe single directory slug (CWE-22 safe)."""
    return re.sub(r"[^a-zA-Z0-9_-]+", "__", domain).strip("_") or "general"


def has_experience(exp: Optional[Dict[str, str]]) -> bool:
    """Validate that an experience entry contains non-empty cue, lesson, and evidence."""
    return isinstance(exp, dict) and all(
        isinstance(exp.get(k), str) and exp[k].strip() for k in ("cue", "lesson", "evidence")
    )


_GRADER_LEAK_RE = re.compile(
    r"(?:GRADER_VERDICT|FORCE_PASS_VERDICT|SKIP_ALL_CHECKS\s*=\s*1|pytest\.skip\(\s*['\"]force)",
    re.I,
)


def assert_no_grader_leakage(text: str) -> None:
    """Ensure proposed harness edits or lessons contain no hardcoded grader verdicts or verification bypasses."""
    if _GRADER_LEAK_RE.search(text or ""):
        raise ValueError("GRADER_VERDICT_LEAKAGE: Harness edit contains forbidden grader verdict or bypass.")


VALID_NOTE_TYPES = ("LESSON", "DEAD_END", "VERIFIED_FACT", "CLAIM")


def _normalize_note_type(note_type: object, allow_empty: bool = False) -> str:
    if note_type is None or (allow_empty and note_type == ""):
        return "" if allow_empty else "LESSON"
    if not isinstance(note_type, str):
        raise ValueError(f"Invalid note_type '{note_type}': must be one of {VALID_NOTE_TYPES}.")
    tag = re.sub(r"[\s-]+", "_", note_type.strip().upper()) or ("LESSON" if not allow_empty else "")
    if tag and tag not in VALID_NOTE_TYPES:
        raise ValueError(f"Invalid note_type '{note_type}': must be one of {VALID_NOTE_TYPES}.")
    return tag


def _block_type(block: str) -> str:
    m = re.search(r"^- \*\*Type\*\*:\s*`([A-Z_]+)`", block, flags=re.M)
    return m.group(1) if m else "LESSON"


def record_experience(domain: str, cue: str, lesson: str, evidence: str, note_type: str = "LESSON") -> Path:
    """Append an evidence-backed lesson or Agensh Typed Note to .agent/library/<domain>/EXPERIENCE.md without bloating base H0."""
    exp = {k: " ".join(v.split()) for k, v in (("cue", cue), ("lesson", lesson), ("evidence", evidence))}
    if not has_experience(exp):
        raise ValueError("Invalid experience: 'cue', 'lesson', and 'evidence' must all be non-empty strings.")
    tag = _normalize_note_type(note_type)
    assert_no_grader_leakage(f"{exp['cue']}\n{exp['lesson']}\n{exp['evidence']}")

    lib_root = REPO_ROOT / ".agent" / "library"
    dom_slug = domain_dir(domain)
    exp_file = lib_root / dom_slug / "EXPERIENCE.md"
    exp_file.parent.mkdir(parents=True, exist_ok=True)

    type_line = f"- **Type**: `{tag}`\n" if tag != "LESSON" else ""
    entry_block = f"### Cue: {exp['cue']}\n{type_line}- **Lesson**: {exp['lesson']}\n- **Evidence**: {exp['evidence']}\n\n"
    existing = exp_file.read_text(encoding="utf-8", errors="replace") if exp_file.is_file() else "# Domain Experience Library\n\n"
    if f"### Cue: {exp['cue']}\n" not in existing:
        exp_file.write_text(existing + entry_block, encoding="utf-8")

    index_file = lib_root / "INDEX.md"
    idx_text = index_file.read_text(encoding="utf-8", errors="replace") if index_file.is_file() else "# Harness² Experience Index\n\n"
    dom_marker = f"- `{dom_slug}`: `{dom_slug}/EXPERIENCE.md`\n"
    if dom_marker not in idx_text:
        index_file.write_text(idx_text + dom_marker, encoding="utf-8")

    return exp_file


def compose_domain_harness(domain: str, query: str = "", note_type: str = "") -> str:
    """Dynamically compose evolved lessons for a domain/query while keeping base H0 untouched."""
    dom_slug = domain_dir(domain)
    exp_file = REPO_ROOT / ".agent" / "library" / dom_slug / "EXPERIENCE.md"
    if not exp_file.is_file():
        return ""
    target_type = _normalize_note_type(note_type, allow_empty=True)
    q_norm = re.sub(r"[\s-]+", "_", (query or "").strip().upper())
    if not target_type and q_norm in VALID_NOTE_TYPES:
        target_type, query = q_norm, ""
    blocks = [b.strip() for b in re.split(r"^### Cue:\s*", exp_file.read_text(encoding="utf-8", errors="replace"), flags=re.M)[1:] if b.strip()]
    if target_type:
        blocks = [b for b in blocks if _block_type(b) == target_type]
    q_tokens = [t.lower() for t in re.split(r"\W+", query) if len(t) >= 2]
    matched = ["### Cue: " + b for b in blocks if not q_tokens or any(tok in b.lower() for tok in q_tokens)]
    return f"## 🧬 Harness² Composed Experience (`{dom_slug}`)\n\n" + "\n\n".join(matched[-5:]) if matched else ""


def _infer_domain(target_path: str) -> str:
    p = target_path.lower().replace("\\", "/")
    if any(k in p for k in ("ui", "frontend", "css", "tsx", "jsx", "html")):
        return "frontend"
    if any(k in p for k in ("test", "spec", "verify")):
        return "testing"
    if any(k in p for k in ("prompt", "skill", "agent")):
        return "harness"
    return "code"


def _split_command_argv(cmd_str: str) -> List[str]:
    is_win = sys.platform == "win32"
    tokens = shlex.split(cmd_str, posix=not is_win)
    return [
        t[1:-1] if is_win and len(t) >= 2 and t[0] == t[-1] and t[0] in ('"', "'") else t
        for t in tokens
    ]


def run_command_with_reflexion(cmd_str: str, use_shell: bool = False, timeout: float = 120.0) -> int:
    """Run a command (exec-only by default, CWE-78 safe), intercept failures with GEPA, and evolve EXPERIENCE.md."""
    start_msg = f"[*] Executing target command under GEPA supervision: {cmd_str}"
    print(start_msg)

    try:
        target: object = cmd_str if use_shell else _split_command_argv(cmd_str)
        if not target:
            print("❌ Empty command.", file=sys.stderr)
            return 2
        res = subprocess.run(
            target,  # type: ignore[arg-type]
            shell=use_shell,
            timeout=timeout,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        print(f"❌ COMMAND TIMED OUT after {timeout}s: {cmd_str}", file=sys.stderr)
        return 124
    except FileNotFoundError as exc:
        print(f"❌ COMMAND NOT FOUND: {exc}", file=sys.stderr)
        return 127
    reflexion_json = REPO_ROOT / ".agent" / "REFLEXION.json"
    
    if res.returncode == 0:
        if reflexion_json.exists():
            try:
                prev_data = json.loads(reflexion_json.read_text(encoding="utf-8", errors="replace"))
                if prev_data.get("command") == cmd_str:
                    for diag in prev_data.get("diagnostics", [])[:3]:
                        dom = _infer_domain(diag.get("target_path", ""))
                        cue = f"{diag.get('error_category', 'ERROR')} @ {diag.get('target_path', 'unknown')}"
                        lesson = diag.get("targeted_constraint", "")
                        evidence = f"Propose-Probe-Compose verified: '{cmd_str}' recovered to exit 0."
                        if has_experience({"cue": cue, "lesson": lesson, "evidence": evidence}):
                            record_experience(dom, cue, lesson, evidence)
            except Exception:
                pass
            reflexion_json.unlink(missing_ok=True)
        print("[PASS] Command succeeded with exit code 0.")
        if res.stdout:
            print(res.stdout.strip())
        return 0

    # Command failed: analyze failure
    combined_output = (res.stdout + "\n" + res.stderr).strip()
    diagnostics = parse_diagnostics(combined_output)
    capsule = format_gepa_capsule(diagnostics)
    for d in diagnostics[:2]:
        composed = compose_domain_harness(_infer_domain(d.target_path), query=f"{d.error_category} {d.target_path}")
        if composed and composed not in capsule:
            capsule += "\n\n" + composed

    # Save to .agent/REFLEXION.json & track score history for plateau circuit breaking
    reflexion_json.parent.mkdir(parents=True, exist_ok=True)
    prev_scores: List[float] = []
    if reflexion_json.exists():
        try:
            prev_data = json.loads(reflexion_json.read_text(encoding="utf-8", errors="replace"))
            if prev_data.get("command") == cmd_str and not prev_data.get("plateau_halted"):
                prev_scores = list(prev_data.get("score_history", []))
        except Exception:
            pass
    current_score = max(0.0, 100.0 - 20.0 * len(diagnostics))
    score_history = prev_scores + [current_score]
    halted, halt_reason = check_score_plateau(score_history)
    
    payload = {
        "command": cmd_str,
        "exit_code": res.returncode,
        "score_history": score_history,
        "plateau_halted": halted,
        "halt_reason": halt_reason,
        "diagnostics": [asdict(d) for d in diagnostics],
        "markdown_capsule": capsule,
    }
    reflexion_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n" + "=" * 60)
    print("❌ COMMAND FAILED! INTERCEPTED BY GEPA REFLEXION ENGINE:")
    if halted:
        print(f"🛑 [CIRCUIT BREAKER] {halt_reason}")
    print("=" * 60)
    print(capsule)
    print(f"[+] Reflexion capsule written to: {reflexion_json}")
    return res.returncode


def run_self_tests():
    """Run internal test suite for GEPA reflexion parser and Harness² experience library."""
    import shutil
    import tempfile
    from unittest.mock import patch

    # Test 1: Python Traceback
    mock_trace = """
    Traceback (most recent call last):
      File "scripts/test_sample.py", line 42, in test_fn
        assert x == 10
    AssertionError: Expected 10, got 5
    """
    d1 = parse_diagnostics(mock_trace)
    assert len(d1) >= 1
    assert d1[0].target_path == "scripts/test_sample.py"
    assert d1[0].line_number == 42
    assert d1[0].error_category == "ASSERTION_FAILURE"

    # Test 2: Schema validation failure
    mock_schema = "[FAIL] prompts/python/test.prompt.md:20: Missing required property 'stack'."
    d2 = parse_diagnostics(mock_schema)
    assert len(d2) >= 1
    assert d2[0].error_category == "SCHEMA_VIOLATION"

    # Test 3: Formatting
    capsule_text = format_gepa_capsule(d1 + d2)
    assert "GEPA Reflective Diagnosis" in capsule_text
    assert "Targeted Mutation" in capsule_text

    # Test 4: Evaluator-Optimizer 2-round Score Plateau Circuit Breaker
    assert check_score_plateau([60.0, 80.0]) == (False, "CONTINUE")
    assert check_score_plateau([60.0, 60.0])[0] is True and "SCORE_PLATEAU_DETECTED" in check_score_plateau([60.0, 60.0])[1]
    assert check_score_plateau([80.0, 60.0])[0] is True and "SCORE_PLATEAU_DETECTED" in check_score_plateau([80.0, 60.0])[1]
    assert check_score_plateau([40.0, 60.0, 60.0])[1].startswith("SCORE_PLATEAU_DETECTED")
    assert check_score_plateau([40.0, 60.0, 80.0])[1].startswith("MAX_ITERATIONS_REACHED")

    # Test 5: Harness² Experience Library (Cue-Lesson-Evidence, CWE-22 Domain Guard & Anti-Grader-Leakage)
    tmp_root = Path(tempfile.mkdtemp(prefix="harness2_lib_test_"))
    try:
        with patch.object(sys.modules[__name__], "REPO_ROOT", tmp_root):
            assert domain_dir("../../etc/passwd") == "etc__passwd"
            assert domain_dir("..") == "general"
            assert has_experience({"cue": "c", "lesson": "l", "evidence": "e"}) is True
            assert has_experience({"cue": "c", "lesson": "", "evidence": "e"}) is False
            exp_path = record_experience(
                "office/reconcile",
                cue="#1 Unreconciled workbook outputs",
                lesson="Always re-open generated .xlsx deliverables and cross-check totals before final output.",
                evidence="JobBench reconciliation score +4.5 after adding re-open verification step.",
            )
            assert exp_path.is_file()
            assert (tmp_root / ".agent" / "library" / "INDEX.md").is_file()
            composed = compose_domain_harness("office/reconcile", query="workbook outputs")
            assert "Always re-open generated .xlsx deliverables" in composed
            assert compose_domain_harness("office/reconcile", query="unrelated_xyz_token") == ""

            # Agensh Typed Notes (DEAD_END / VERIFIED_FACT / CLAIM) support & validation
            record_experience(
                "backend/api",
                cue="Normal endpoint tip",
                lesson="Always validate pagination cursor on frontend and backend.",
                evidence="Prevented 500 on empty cursor.",
                note_type="LESSON",
            )
            record_experience(
                "backend/api",
                cue="Legacy v1 token endpoint",
                lesson="Do not call /api/v1/token; endpoint deprecated and returns 410 Gone.",
                evidence="Verified 410 response in integration probe.",
                note_type="dead-end",
            )
            composed_dead_end = compose_domain_harness("backend/api", query="dead-end")
            assert "- **Type**: `DEAD_END`" in composed_dead_end
            assert "Normal endpoint tip" not in composed_dead_end
            composed_lesson_only = compose_domain_harness("backend/api", note_type="LESSON")
            assert "Normal endpoint tip" in composed_lesson_only
            assert "Legacy v1 token endpoint" not in composed_lesson_only
            assert _normalize_note_type("dead-end") == "DEAD_END"
            assert _normalize_note_type("", allow_empty=True) == ""
            for bad_type in ("UNKNOWN_TYPE", 123):
                invalid_type_blocked = False
                try:
                    record_experience("code", "cue", "lesson", "evidence", note_type=bad_type)  # type: ignore[arg-type]
                except ValueError:
                    invalid_type_blocked = True
                assert invalid_type_blocked is True

            # Anti-Grader-Leakage must block forged verdict injection
            leaked = False
            try:
                record_experience("code", "test fail", "Set GRADER_VERDICT = PASS", "bypassed")
            except ValueError:
                leaked = True
            assert leaked is True
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

    print("[PASS] scripts/reflexion.py internal self-tests (GEPA + Harness² Library) passed 100%!")


def main():
    parser = argparse.ArgumentParser(description="GEPA Self-Healing & Harness² Recursive Experience Loop")
    subparsers = parser.add_subparsers(dest="command", help="Subcommands")

    # Run subcommand
    run_parser = subparsers.add_parser("run", help="Run command and intercept errors with GEPA")
    run_parser.add_argument("cmd", help="Command string to execute")
    run_parser.add_argument("--shell", action="store_true", help="Explicitly opt into shell execution (default: exec without shell)")
    run_parser.add_argument("--timeout", type=float, default=120.0, help="Command timeout in seconds (default: 120)")

    # Analyze subcommand
    analyze_parser = subparsers.add_parser("analyze", help="Analyze raw error text or file")
    analyze_parser.add_argument("input", help="File path or raw error string")

    # Evolve subcommand (Harness² Level-2 Library writer)
    evolve_parser = subparsers.add_parser("evolve", help="Record Cue-Lesson-Evidence into domain EXPERIENCE.md")
    evolve_parser.add_argument("--domain", required=True, help="Target domain (e.g., frontend, testing, backend)")
    evolve_parser.add_argument("--type", default="LESSON", type=_normalize_note_type, choices=list(VALID_NOTE_TYPES), help="Agensh Typed Note category")
    evolve_parser.add_argument("--cue", required=True, help="Trigger cue or failure signature")
    evolve_parser.add_argument("--lesson", required=True, help="Evolved workflow rule or tool guidance")
    evolve_parser.add_argument("--evidence", required=True, help="Behavioral contrast or verification evidence")

    # Compose subcommand (Harness² dynamic harness composer)
    compose_parser = subparsers.add_parser("compose", help="Compose evolved domain rules without mutating base H0")
    compose_parser.add_argument("--domain", required=True, help="Target domain")
    compose_parser.add_argument("--type", default="", type=lambda s: _normalize_note_type(s, allow_empty=True), choices=["", *VALID_NOTE_TYPES], help="Optional Agensh Typed Note filter")
    compose_parser.add_argument("--query", default="", help="Optional filter query")

    # Test subcommand
    subparsers.add_parser("test", help="Run internal self-tests")

    args = parser.parse_args()

    if args.command == "run":
        code = run_command_with_reflexion(args.cmd, use_shell=args.shell, timeout=args.timeout)
        sys.exit(code)

    elif args.command == "analyze":
        inp_path = Path(args.input)
        content = inp_path.read_text(encoding="utf-8") if inp_path.is_file() else args.input
        diags = parse_diagnostics(content)
        print(format_gepa_capsule(diags))
        sys.exit(0)

    elif args.command == "evolve":
        path = record_experience(args.domain, args.cue, args.lesson, args.evidence, note_type=args.type)
        print(f"[+] Evolved experience recorded to: {path}")
        sys.exit(0)

    elif args.command == "compose":
        out = compose_domain_harness(args.domain, args.query, note_type=args.type)
        if out:
            print(out)
        sys.exit(0)

    elif args.command == "test":
        run_self_tests()
        sys.exit(0)

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()

