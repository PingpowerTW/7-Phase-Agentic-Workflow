#!/usr/bin/env python3
"""
7-Phase Agentic Workflow - PromptScript DSL Validator & Multi-IDE Synchronizer
Zero-dependency Python 3 standard library script.

Validates .promptscript/ DSL definitions, imports, block syntax, agent tools,
skills mapping, shortcuts, and governance consistency for cross-IDE compilation.
Supports optional --compile flag to trigger native compilation via 'prs compile'.
"""

import os
import re
import sys
import json
import shutil
import subprocess
from pathlib import Path
from typing import Optional

# Ensure UTF-8 output on Windows consoles
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass


PRESERVED_MIRROR_SKILLS = {"promptscript"}


class PromptScriptValidator:
    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.prs_dir = repo_root / ".promptscript"
        self.skills_dir = repo_root / "skills"
        self.config_file = repo_root / "promptscript.yaml"
        self.errors = []
        self.warnings = []
        self.parsed_blocks = {}

    def log_error(self, msg: str):
        self.errors.append(f"[ERROR] {msg}")

    def log_warning(self, msg: str):
        self.warnings.append(f"[WARN] {msg}")

    def validate_all(self) -> bool:
        print("[INFO] Starting PromptScript DSL & Multi-IDE Sync Validation...")
        
        # 1. Check promptscript.yaml
        self._validate_yaml_config()

        # 2. Check main entry
        entry_file = self.prs_dir / "7phase.prs"
        if not entry_file.exists():
            self.log_error(f"Main entry file not found: {entry_file}")
            return False

        # 3. Parse all .prs files in directory
        for prs_file in self.prs_dir.glob("*.prs"):
            self._parse_and_validate_prs(prs_file)

        # 4. Check imports consistency
        self._validate_imports(entry_file)

        # 5. Check Agent capability matrix
        self._validate_agents()

        # 6. Check Skills mapping
        self._validate_skills()

        # 7. Check Shortcuts definition
        self._validate_shortcuts()

        # 8. Check Governance guards
        self._validate_governance()

        # 9. Report Results
        print("\n" + "=" * 60)
        if self.warnings:
            for w in self.warnings:
                print(w)
        if self.errors:
            for e in self.errors:
                print(e)
            print(f"\n[FAILED] Validation failed with {len(self.errors)} error(s).")
            return False
        
        print("[SUCCESS] PromptScript DSL validation PASSED! (0 errors, 0 blockers)")
        print(f"[INFO] Parsed Blocks: {list(self.parsed_blocks.keys())}")
        print("[READY] Ready for Universal Multi-IDE Compilation (49+ Targets).")
        print("=" * 60)
        return True

    def _validate_yaml_config(self):
        if not self.config_file.exists():
            self.log_error(f"Missing configuration file: {self.config_file}")
            return

        content = self.config_file.read_text(encoding="utf-8")
        if "syntax: '1.5.0'" not in content and 'syntax: "1.5.0"' not in content:
            self.log_warning("promptscript.yaml should declare syntax version 1.5.0")
        if "entry: .promptscript/7phase.prs" not in content:
            self.log_error("promptscript.yaml entry must point to .promptscript/7phase.prs")

    def _parse_and_validate_prs(self, file_path: Path):
        raw_content = file_path.read_text(encoding="utf-8")
        
        # Strip comments to prevent false positive regex matches inside # comments
        stripped_lines = []
        for line in raw_content.splitlines():
            comment_idx = line.find("#")
            if comment_idx != -1:
                # Check if hash is inside quotes
                before = line[:comment_idx]
                if before.count('"') % 2 == 0 and before.count("'") % 2 == 0:
                    line = before
            stripped_lines.append(line)
        cleaned_content = "\n".join(stripped_lines)

        block_pattern = re.compile(r"@([a-zA-Z0-9_-]+)\s*\{", re.MULTILINE)
        use_pattern = re.compile(r"@use\s+([^\s\n]+)", re.MULTILINE)
        
        blocks = block_pattern.findall(cleaned_content)
        imports = use_pattern.findall(cleaned_content)

        self.parsed_blocks[file_path.name] = {
            "blocks": blocks,
            "imports": imports,
            "raw": cleaned_content
        }

    def _validate_imports(self, entry_file: Path):
        entry_data = self.parsed_blocks.get(entry_file.name, {})
        imports = entry_data.get("imports", [])
        
        for imp in imports:
            target = imp.replace("./", "")
            if not target.endswith(".prs"):
                target += ".prs"
            target_file = self.prs_dir / target
            if not target_file.exists():
                self.log_error(f"Unresolved @use import in {entry_file.name}: {imp} -> {target_file}")

    def _validate_agents(self):
        agents_data = self.parsed_blocks.get("agents.prs", {})
        raw = agents_data.get("raw", "")
        required_agents = ["sentinel", "explorer", "db-architect", "backend-lead", "frontend-master", "reviewer", "critic", "auditor"]
        
        for agent in required_agents:
            if f"{agent}:" not in raw:
                self.log_error(f"Missing required agent persona in agents.prs: {agent}")

    def _validate_skills(self):
        skills_data = self.parsed_blocks.get("skills.prs", {})
        raw = skills_data.get("raw", "")
        if not raw:
            self.log_error("skills.prs is empty or not found in .promptscript/")
            return

        skill_pattern = re.compile(r"path:\s*\"([^\"]+)\"")
        declared_paths = skill_pattern.findall(raw)
        
        for path_str in declared_paths:
            full_path = self.repo_root / path_str
            if not full_path.exists():
                self.log_error(f"Declared skill path not found on filesystem: {path_str} -> {full_path}")
            elif not (full_path / "SKILL.md").exists():
                self.log_warning(f"Skill directory missing SKILL.md: {path_str}")

    def _validate_shortcuts(self):
        shortcuts_data = self.parsed_blocks.get("shortcuts.prs", {})
        raw = shortcuts_data.get("raw", "")
        required_shortcuts = ["/spec", "/teamwork", "/review", "/trust", "/diagnosing-bugs", "/ui-check"]
        
        for sc in required_shortcuts:
            if f'"{sc}":' not in raw:
                self.log_error(f"Missing required shortcut in shortcuts.prs: {sc}")

    def _validate_governance(self):
        gov_data = self.parsed_blocks.get("governance.prs", {})
        raw = gov_data.get("raw", "")
        if "dros-vajraclaw" not in raw:
            self.log_error("Layer 0 DROS VajraClaw guard missing in governance.prs")
        if "btc-trust-governor" not in raw:
            self.log_error("Layer 1 BTC Trust Governor guard missing in governance.prs")
        if "oxford-shars" not in raw:
            self.log_error("Layer 2 Oxford SHARS guard missing in governance.prs")
        if "system-one-gate" not in raw:
            self.log_error("Layer 3 System 1 Decision Gate missing in governance.prs")
        if "invariants-sentinel" not in raw:
            self.log_error("Layer 4 Invariants Sentinel missing in governance.prs")

    def run_native_compile(self) -> bool:
        """Trigger native compilation via 'prs compile --force' or 'npx @promptscript/cli compile --force'."""
        prs_cmd = shutil.which("prs")
        npx_cmd = shutil.which("npx")

        # Prepare Node.js polyfill for environments with Node < 21 (where Object.groupBy is undefined)
        env = os.environ.copy()
        polyfill_path = Path.home() / ".local" / "share" / "prs_polyfill.js"
        if not polyfill_path.exists():
            polyfill_path.parent.mkdir(parents=True, exist_ok=True)
            polyfill_code = (
                "if (!Object.groupBy) {\n"
                "  Object.groupBy = function(items, callback) {\n"
                "    const res = Object.create(null);\n"
                "    let i = 0;\n"
                "    for (const item of items) {\n"
                "      const key = callback(item, i++);\n"
                "      if (!res[key]) res[key] = [];\n"
                "      res[key].push(item);\n"
                "    }\n"
                "    return res;\n"
                "  };\n"
                "}\n"
            )
            try:
                polyfill_path.write_text(polyfill_code, encoding="utf-8")
            except Exception:
                pass

        if polyfill_path.exists():
            current_node_options = env.get("NODE_OPTIONS", "")
            req_flag = f"--require {polyfill_path}"
            if req_flag not in current_node_options:
                env["NODE_OPTIONS"] = f"{current_node_options} {req_flag}".strip()

        if prs_cmd:
            cmd = ["prs", "compile", "--force"]
        elif npx_cmd:
            cmd = ["npx", "-y", "@promptscript/cli", "compile", "--force"]
        else:
            print("\n[INFO] Native 'prs' CLI not found on PATH.")
            print("To generate native files for 49+ IDEs, install via: npm install -g @promptscript/cli")
            print("Then run: prs compile --force")
            return True

        print(f"\n[INFO] Running native compiler: {' '.join(cmd)}...")
        try:
            res = subprocess.run(cmd, cwd=str(self.repo_root), capture_output=True, text=True, env=env)
            if res.returncode == 0:
                print("[SUCCESS] Native compilation finished successfully!")
                if res.stdout.strip():
                    print(res.stdout.strip())
                return True
            else:
                self.log_error(f"Native compiler exited with code {res.returncode}:\n{res.stderr.strip()}")
                return False
        except Exception as ex:
            self.log_error(f"Failed to execute native compiler: {ex}")
            return False

    def hydrate_skills(self) -> int:
        """Populate empty compiled SKILL.md stubs in IDE folders with actual bodies from ./skills/<name>/SKILL.md."""
        target_roots = [
            self.repo_root / ".agents" / "skills",
            self.repo_root / ".claude" / "skills",
            self.repo_root / ".factory" / "skills",
            self.repo_root / ".github" / "skills",
        ]
        hydrated_count = 0
        for skill_src_dir in sorted(self.skills_dir.iterdir()):
            if not skill_src_dir.is_dir():
                continue
            src_md = skill_src_dir / "SKILL.md"
            if not src_md.is_file():
                continue
            src_text = src_md.read_text(encoding="utf-8", errors="replace")
            # Extract markdown body after YAML frontmatter
            parts = src_text.split("---", 2)
            body = parts[2].strip() if len(parts) >= 3 else src_text.strip()
            if not body:
                continue

            for t_root in target_roots:
                dst_md = t_root / skill_src_dir.name / "SKILL.md"
                if not dst_md.is_file():
                    continue
                dst_text = dst_md.read_text(encoding="utf-8", errors="replace")
                dst_parts = dst_text.split("---", 2)
                if len(dst_parts) >= 3:
                    current_body = dst_parts[2].strip()
                    if len(current_body) < 20 or current_body != body:
                        hydrated = f"---{dst_parts[1]}---\n\n{body}\n"
                        dst_md.write_text(hydrated, encoding="utf-8")
                        hydrated_count += 1
        print(f"[INFO] Hydrated {hydrated_count} compiled SKILL.md stub file(s) from canonical ./skills/.")
        return hydrated_count

    def sync_mirrors(self, skill_filter: Optional[str] = None, prune: bool = True, include_external: bool = True) -> int:
        """One-command mirror sync: propagate canonical ./skills/<name> (SKILL.md + references/*.md) across repo IDE mirrors and optionally external dirs."""
        if not self.skills_dir.is_dir():
            print(f"[WARN] Skills directory not found: {self.skills_dir}", file=sys.stderr)
            return 0

        repo_mirror_roots = [
            self.repo_root / ".agents" / "skills",
            self.repo_root / ".claude" / "skills",
            self.repo_root / ".factory" / "skills",
            self.repo_root / ".github" / "skills",
        ]
        external_roots = []
        if include_external:
            external_roots.append(Path.home() / ".gemini" / "config" / "skills")
            parent_ws = self.repo_root.parent
            if parent_ws != self.repo_root and (parent_ws / ".agents" / "skills").exists():
                external_roots.append(parent_ws / ".agents" / "skills")

        canonical_dirs = {
            d.name: d
            for d in sorted(self.skills_dir.iterdir())
            if d.is_dir() and (d / "SKILL.md").is_file()
        }

        synced = 0
        pruned = 0
        for name, skill_src_dir in canonical_dirs.items():
            if skill_filter and name != skill_filter:
                continue
            src_md = skill_src_dir / "SKILL.md"
            src_norm = src_md.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")

            for t_root in repo_mirror_roots:
                if not t_root.exists():
                    continue
                dst_dir = t_root / name
                dst_dir.mkdir(parents=True, exist_ok=True)
                dst_md = dst_dir / "SKILL.md"
                dst_norm = dst_md.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n") if dst_md.is_file() else None
                if dst_norm != src_norm:
                    dst_md.write_text(src_norm, encoding="utf-8", newline="\n")
                    synced += 1

                src_refs = skill_src_dir / "references"
                dst_refs = dst_dir / "references"
                src_ref_files = {p.name: p for p in sorted(src_refs.glob("*.md")) if p.is_file()} if src_refs.is_dir() else {}
                if src_ref_files:
                    dst_refs.mkdir(parents=True, exist_ok=True)
                    for ref_name, ref_src in src_ref_files.items():
                        ref_src_norm = ref_src.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
                        ref_dst = dst_refs / ref_name
                        ref_dst_norm = ref_dst.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n") if ref_dst.is_file() else None
                        if ref_dst_norm != ref_src_norm:
                            ref_dst.write_text(ref_src_norm, encoding="utf-8", newline="\n")
                            synced += 1
                    for existing_ref in sorted(dst_refs.glob("*.md")):
                        if existing_ref.is_file() and existing_ref.name not in src_ref_files:
                            existing_ref.unlink()
                            pruned += 1
                elif dst_refs.is_symlink():
                    dst_refs.unlink()
                    pruned += 1
                elif dst_refs.exists():
                    shutil.rmtree(dst_refs)
                    pruned += 1

            for t_root in external_roots:
                if not t_root.exists():
                    continue
                dst_md = t_root / name / "SKILL.md"
                if dst_md.is_file() and dst_md.resolve() != src_md.resolve():
                    dst_norm = dst_md.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
                    if dst_norm != src_norm:
                        dst_md.write_text(src_norm, encoding="utf-8", newline="\n")
                        synced += 1

        if prune and not skill_filter:
            for t_root in repo_mirror_roots:
                if not t_root.exists():
                    continue
                for d in sorted(t_root.iterdir()):
                    if d.name not in canonical_dirs and d.name not in PRESERVED_MIRROR_SKILLS:
                        if d.is_symlink():
                            d.unlink()
                            pruned += 1
                        elif d.is_dir():
                            shutil.rmtree(d)
                            pruned += 1

        print(f"[INFO] Synced {synced} mirror file(s), pruned {pruned} stale mirror dir(s) from canonical ./skills/.")
        return synced


if __name__ == "__main__":
    current_dir = Path(__file__).resolve().parent.parent
    validator = PromptScriptValidator(current_dir)
    success = validator.validate_all()

    if success and "--compile" in sys.argv:
        success = validator.run_native_compile()

    if success and ("--hydrate" in sys.argv or "--compile" in sys.argv):
        validator.hydrate_skills()

    if success and "--sync" in sys.argv:
        sf = None
        if "--skill" in sys.argv:
            idx = sys.argv.index("--skill")
            if idx + 1 >= len(sys.argv) or sys.argv[idx + 1].startswith("-"):
                print("[ERROR] --skill requires a valid skill name.", file=sys.stderr)
                sys.exit(1)
            sf = sys.argv[idx + 1]
        validator.sync_mirrors(
            skill_filter=sf,
            prune="--no-prune" not in sys.argv,
            include_external="--repo-only" not in sys.argv,
        )

    sys.exit(0 if success else 1)

