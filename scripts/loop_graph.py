#!/usr/bin/env python3
"""
Loop Graph — Deterministic Architecture Knowledge Graph & Blast Radius Engine
Pure Python Standard Library (Zero External Dependencies, Zero Token Cost).

Inspired by Graphify:
1. Deterministic AST & Lexical Extraction for Python, JS, and TS.
2. Invariants & Gate Integration: Links policy constraints (invariants.yaml, gate.yaml) to code.
3. Graph Topology Metrics: Identifies "God Nodes" (central hubs) and orphaned modules.
4. Blast Radius Calculator: Computes transitive downstream impact for any modified file or function.
5. Multi-format Exporters:
   - graph-out/graph.json: Machine-readable graph for AI agents (L3 Semantic Memory).
   - graph-out/GRAPH_REPORT.md: Architectural summary and God Nodes analysis.
   - graph-out/graph.html: Standalone, 100% offline interactive Canvas force-directed graph.
"""

from __future__ import annotations

import sys
import os
import re
import ast
import json
import math
import hashlib
import base64
import posixpath
import collections
import subprocess
from pathlib import Path
from typing import List, Dict, Any, Set, Tuple, Optional

# Ensure UTF-8 output on Windows consoles
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

REPO_ROOT = Path(__file__).resolve().parent.parent
GRAPH_SCHEMA_VERSION = "2.0"

# Directories to ignore during scanning
IGNORED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".agent",
    ".agents", "dist", "build", ".gemini", "skills_backup", ".studio",
    "7-Phase-Agentic-Workflow", "ECC", "selfcompact_repo", "loop-engineering",
    "pingpower_workflow", "mattpocock-skills", ".claude", ".cursor",
    ".factory", ".github", ".windsurf", "graph-out", ".pytest_cache",
    "stock", "stock-autoresearch"
}

FIXTURE_DIR_PARTS = {
    "__fixtures__", "fixtures", "fixture", "testdata",
    "__snapshots__", "__mocks__", "mocks"
}
GENERATED_FILE_SUFFIXES = (
    ".min.js", ".min.mjs", ".bundle.js",
    "_pb2.py", "_pb2_grpc.py",
    ".generated.py", ".generated.ts", ".generated.js", ".d.ts"
)


DOC_NAMES = ("AGENTS.md", "STATE.md", "LOOP.md", "GEMINI.md", "README.md")
POLICY_NAMES = ("invariants.yaml", "gate.yaml")


def classify_repo_file(rel_path: str) -> str:
    """Classify a repository file for census/noise filtering."""
    norm = normalize_path(rel_path)
    parts = [p for p in norm.split("/") if p]
    if not parts:
        return "code"
    dir_parts = [p.lower() for p in parts[:-1]]
    fname = parts[-1]
    fname_lower = fname.lower()
    if any(p in FIXTURE_DIR_PARTS for p in dir_parts):
        return "fixture"
    if fname_lower.endswith(GENERATED_FILE_SUFFIXES):
        return "generated"
    if fname in DOC_NAMES:
        return "doc"
    if fname in POLICY_NAMES:
        return "policy"
    if (
        fname_lower.startswith(("test_", "test."))
        or any(tok in fname_lower for tok in ("_test.", ".test.", ".spec."))
        or any(p in ("tests", "__tests__") for p in dir_parts)
    ):
        return "test"
    return "code"


def canonical_edge_key(edge: Dict[str, Any]) -> Tuple[str, str, str, int]:
    """Data-derived canonical sort key for deterministic graph output."""
    line = edge.get("line")
    line_num = int(line) if line is not None else -1
    return (
        edge.get("source", ""),
        edge.get("relation", ""),
        edge.get("target", ""),
        line_num,
    )


def _safe_repo_path(root_dir: Path, rel_path: str) -> Optional[Path]:
    """Resolve rel_path strictly inside root_dir (dual-side realpath containment)."""
    if not rel_path or Path(rel_path).is_absolute() or rel_path.startswith(("/", "\\")):
        return None
    norm = normalize_path(rel_path)
    if not norm or norm.startswith("/") or ".." in norm.split("/"):
        return None
    try:
        root_resolved = root_dir.resolve()
        cand = (root_resolved / norm).resolve()
    except OSError:
        return None
    if cand == root_resolved or root_resolved in cand.parents:
        return cand
    return None


def _format_path_chain(path_steps: List[Dict[str, Any]]) -> str:
    """Format a find_shortest_path result into a compact arrow chain string."""
    chain = []
    for s in path_steps:
        nd = s["node"]
        tag = f"{nd['label']} ({nd['file']})"
        if s["relation"]:
            arrow = "➔" if s["direction"] == "->" else "⬅"
            chain.append(f"{arrow} [{s['relation']}] {arrow} {tag}")
        else:
            chain.append(tag)
    return " ".join(chain)

try:
    from loop_gate import normalize_path, match_glob
except ImportError:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from loop_gate import normalize_path, match_glob


def compute_file_fingerprints(
    root: Path,
    graph: ArchitectureGraph,
    tracked_files: List[str],
) -> Dict[str, Dict[str, str]]:
    """Compute dual-layer (exact bytes + AST/edge signature) fingerprints per file."""
    syms_by_file: Dict[str, List[Tuple[str, str, str]]] = collections.defaultdict(list)
    file_by_nid: Dict[str, str] = {}
    for nid, ndata in graph.nodes.items():
        fpath = normalize_path(ndata.get("file", ""))
        if not fpath:
            continue
        file_by_nid[nid] = fpath
        if ndata.get("type") != "module":
            syms_by_file[fpath].append((ndata.get("type", ""), ndata.get("label", ""), nid))

    deps_by_file: Dict[str, List[Tuple[str, str, str]]] = collections.defaultdict(list)
    for edge in graph.edges:
        rel = edge.get("relation", "")
        if rel not in ("imports", "calls", "governs", "configures"):
            continue
        src = edge.get("source", "")
        fpath = file_by_nid.get(src)
        if fpath:
            deps_by_file[fpath].append((src, edge.get("target", ""), rel))

    fps: Dict[str, Dict[str, str]] = {}
    for rel_path in sorted(set(normalize_path(f) for f in tracked_files if f)):
        try:
            raw_bytes = (root / rel_path).read_bytes()
        except OSError:
            continue
        exact = hashlib.sha256(raw_bytes).hexdigest()[:16]
        sig_obj = {
            "symbols": sorted(syms_by_file.get(rel_path, [])),
            "deps": sorted(deps_by_file.get(rel_path, [])),
        }
        sig_json = json.dumps(sig_obj, ensure_ascii=False, separators=(",", ":"))
        signature = hashlib.sha256(sig_json.encode("utf-8")).hexdigest()[:16]
        fps[rel_path] = {"exact": exact, "signature": signature}
    return fps


def diff_fingerprints(
    prev_fps: Dict[str, Dict[str, str]],
    curr_fps: Dict[str, Dict[str, str]],
) -> Dict[str, List[str]]:
    """Classify file changes into added, removed, moved, signature_changed, body_only_changed."""
    added_raw = sorted(k for k in curr_fps if k not in prev_fps)
    removed_raw = sorted(k for k in prev_fps if k not in curr_fps)

    removed_by_exact: Dict[str, List[str]] = collections.defaultdict(list)
    for old_path in removed_raw:
        ex = (prev_fps.get(old_path) or {}).get("exact", "")
        if ex:
            removed_by_exact[ex].append(old_path)

    moved: List[str] = []
    matched_added: Set[str] = set()
    matched_removed: Set[str] = set()
    for new_path in added_raw:
        ex = (curr_fps.get(new_path) or {}).get("exact", "")
        candidates = removed_by_exact.get(ex)
        if ex and candidates:
            old_path = candidates.pop(0)
            moved.append(f"{old_path} -> {new_path}")
            matched_added.add(new_path)
            matched_removed.add(old_path)

    added = [p for p in added_raw if p not in matched_added]
    removed = [p for p in removed_raw if p not in matched_removed]

    signature_changed: List[str] = []
    body_only_changed: List[str] = []
    for path_key in sorted(k for k in curr_fps if k in prev_fps):
        p_fp = prev_fps.get(path_key) or {}
        c_fp = curr_fps.get(path_key) or {}
        if p_fp.get("exact") != c_fp.get("exact"):
            if p_fp.get("signature") != c_fp.get("signature"):
                signature_changed.append(path_key)
            else:
                body_only_changed.append(path_key)

    return {
        "added": added,
        "removed": removed,
        "moved": moved,
        "signature_changed": signature_changed,
        "body_only_changed": body_only_changed,
    }


def _safe_json_for_script(data: Any) -> str:
    """Serialize JSON safely for inline <script> embedding."""
    raw = json.dumps(data, ensure_ascii=False)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


class ArchitectureGraph:
    """Graph data structure holding nodes and directed edges."""

    def __init__(self):
        # node_id -> {id, label, type, file, details}
        self.nodes: Dict[str, Dict[str, Any]] = {}
        # list of {source, target, relation, confidence[, line]}
        self.edges: List[Dict[str, Any]] = []
        self._edge_index: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
        # Adjacency structures for fast graph traversal
        self.adj_out: Dict[str, Set[str]] = collections.defaultdict(set)
        self.adj_in: Dict[str, Set[str]] = collections.defaultdict(set)

    def add_node(self, node_id: str, label: str, node_type: str, file_path: str, **kwargs):
        if node_id not in self.nodes:
            self.nodes[node_id] = {
                "id": node_id,
                "label": label,
                "type": node_type,  # 'module', 'class', 'function', 'policy', 'test'
                "file": normalize_path(file_path),
                **kwargs
            }

    def add_edge(
        self,
        source: str,
        target: str,
        relation: str,
        confidence: str = "EXTRACTED",
        line: Optional[int] = None,
    ):
        # O(1) dedup; retain earliest observed line number if provided.
        key = (source, target, relation)
        existing = self._edge_index.get(key)
        if existing is not None:
            if line is not None and (existing.get("line") is None or line < existing["line"]):
                existing["line"] = line
            return

        edge_data: Dict[str, Any] = {
            "source": source,
            "target": target,
            "relation": relation,  # 'imports', 'calls', 'defines', 'governs', 'protects'
            "confidence": confidence
        }
        if line is not None:
            edge_data["line"] = line

        self.edges.append(edge_data)
        self._edge_index[key] = edge_data
        self.adj_out[source].add(target)
        self.adj_in[target].add(source)

    def canonicalize(self) -> None:
        """Sort edges and nodes deterministically (canonical order)."""
        self.edges.sort(key=canonical_edge_key)
        self.nodes = dict(sorted(self.nodes.items(), key=lambda kv: kv[0]))

    def compute_degree_metrics(self) -> Dict[str, Dict[str, int]]:
        """Calculate in-degree, out-degree, and total degree for each node."""
        metrics = {}
        for nid in self.nodes:
            in_deg = len(self.adj_in[nid])
            out_deg = len(self.adj_out[nid])
            metrics[nid] = {
                "in_degree": in_deg,
                "out_degree": out_deg,
                "total_degree": in_deg + out_deg
            }
        return metrics

    def get_god_nodes(self, top_n: int = 5) -> List[Tuple[str, Dict[str, Any], int]]:
        """Identify high-centrality God Nodes (system hubs)."""
        metrics = self.compute_degree_metrics()
        sorted_nodes = sorted(
            metrics.items(),
            key=lambda item: item[1]["total_degree"],
            reverse=True
        )
        god_nodes = []
        for nid, m in sorted_nodes[:top_n]:
            if m["total_degree"] > 0 and nid in self.nodes:
                god_nodes.append((nid, self.nodes[nid], m["total_degree"]))
        return god_nodes

    def compute_pagerank(
        self,
        focus: Optional[List[str]] = None,
        damping: float = 0.85,
        max_iter: int = 50,
        tol: float = 1e-6
    ) -> Dict[str, float]:
        """
        Compute Personalized PageRank over the architecture graph.
        Ranks flow along edges (A -> B means B is depended upon / called).
        """
        if not self.nodes:
            return {}

        n_nodes = len(self.nodes)
        node_keys = list(self.nodes.keys())
        uniform = 1.0 / n_nodes

        # Only edges between known nodes carry rank; external targets (e.g. stdlib imports) would leak mass.
        outs = {nid: [t for t in self.adj_out[nid] if t in self.nodes] for nid in node_keys}

        # Personalization: blend focus with uniform so nodes unreachable from focus still get a meaningful rank.
        # ponytail: fixed 0.7/0.3 blend, expose as CLI flag only if tuning is actually needed
        norm_focus = [normalize_path(f) for f in (focus or []) if f]
        hits = {
            nid for nid, ndata in self.nodes.items()
            if any(ndata.get("file", "") == f or ndata.get("file", "").endswith("/" + f) for f in norm_focus)
        }
        if hits:
            p = {nid: 0.7 * (1.0 / len(hits) if nid in hits else 0.0) + 0.3 * uniform for nid in node_keys}
        else:
            p = {nid: uniform for nid in node_keys}

        r = dict(p)
        for _ in range(max_iter):
            dangling_sum = sum(r[nid] for nid in node_keys if not outs[nid])
            r_new = {nid: (1.0 - damping + damping * dangling_sum) * p[nid] for nid in node_keys}
            for src in node_keys:
                if outs[src]:
                    share = damping * r[src] / len(outs[src])
                    for t in outs[src]:
                        r_new[t] += share

            diff = sum(abs(r_new[nid] - r[nid]) for nid in node_keys)
            r = r_new
            if diff < tol:
                break

        return r

    def render_repo_map(self, ranks: Dict[str, float], budget: int = 1024) -> str:
        """
        Render a token-budgeted repo map using PageRank scores.
        Only symbols with type in ('class', 'function') are candidate symbol lines.
        """
        if not ranks:
            return ""

        candidates = [
            nid for nid, ndata in self.nodes.items()
            if ndata.get("type") in ("class", "function") and nid in ranks
        ]
        if not candidates:
            return ""

        sorted_symbols = sorted(candidates, key=lambda nid: ranks.get(nid, 0.0), reverse=True)

        def format_for_k(k: int) -> str:
            if k <= 0:
                return ""
            chosen = sorted_symbols[:k]
            file_groups: Dict[str, List[Tuple[str, str, float]]] = collections.defaultdict(list)
            for nid in chosen:
                ndata = self.nodes[nid]
                fpath = ndata.get("file", "unknown")
                stype = ndata.get("type", "function")
                slabel = ndata.get("label", nid)
                srank = ranks.get(nid, 0.0)
                file_groups[fpath].append((stype, slabel, srank))

            # Sort files descending by the sum of ranks of chosen symbols in that file
            sorted_files = sorted(
                file_groups.items(),
                key=lambda item: sum(s[2] for s in item[1]),
                reverse=True
            )

            lines = []
            for fpath, syms in sorted_files:
                lines.append(fpath)
                syms_sorted = sorted(syms, key=lambda s: s[2], reverse=True)
                for stype, slabel, _ in syms_sorted:
                    lines.append(f"  - {stype} {slabel}")
            return "\n".join(lines)

        # Binary search for maximum K such that token estimate <= budget
        # ponytail: chars/4 heuristic, 換成真 tokenizer 時再改
        low = 0
        high = len(sorted_symbols)
        best_text = ""

        while low <= high:
            mid = (low + high) // 2
            rendered = format_for_k(mid)
            est_tokens = math.ceil(len(rendered) / 4) if rendered else 0
            if est_tokens <= budget:
                best_text = rendered
                low = mid + 1
            else:
                high = mid - 1

        return best_text

    def _bfs_dependents(self, seed_ids: List[str]) -> Dict[str, Any]:
        """BFS backwards along incoming edges (including unqualified fn:<label> call edges)."""
        visited = set(seed_ids)
        queue = collections.deque(seed_ids)
        direct_dependents: Set[str] = set()
        transitive_dependents: Set[str] = set()
        depth_map = {nid: 0 for nid in seed_ids}

        while queue:
            curr = queue.popleft()
            curr_depth = depth_map[curr]
            incoming = set(self.adj_in[curr])
            if curr in self.nodes and self.nodes[curr].get("type") in ("function", "class", "test"):
                lbl = self.nodes[curr].get("label", "")
                if lbl:
                    incoming |= self.adj_in.get(f"fn:{lbl}", set())
                    if "." in lbl:
                        incoming |= self.adj_in.get(f"fn:{lbl.split('.')[-1]}", set())

            for parent in incoming:
                # Do not walk backwards along `mod -> fn/cls/sec` ('defines' containment edges),
                # otherwise editing one method/section leaks into its module node and flags every importer.
                if curr.startswith(("fn:", "cls:", "sec:")) and parent.startswith("mod:"):
                    for pol in self.adj_in.get(parent, set()):
                        if pol.startswith("policy:") and pol not in visited:
                            visited.add(pol)
                            depth_map[pol] = curr_depth + 1
                            direct_dependents.add(pol)
                    continue
                if parent not in visited:
                    visited.add(parent)
                    depth_map[parent] = curr_depth + 1
                    queue.append(parent)
                    if curr_depth == 0:
                        direct_dependents.add(parent)
                    else:
                        transitive_dependents.add(parent)

        all_affected_nodes = [
            {
                "id": nid,
                "label": self.nodes[nid]["label"],
                "type": self.nodes[nid]["type"],
                "file": self.nodes[nid]["file"],
                "depth": depth_map.get(nid, 1)
            }
            for nid in (direct_dependents | transitive_dependents)
            if nid in self.nodes
        ]
        impacted_tests = list({
            n["file"] for n in all_affected_nodes
            if n["type"] == "test" or "test" in n["file"].lower()
        })
        governing_policies = list({
            n["label"] for n in all_affected_nodes
            if n["type"] == "policy"
        })
        return {
            "direct_count": len(direct_dependents),
            "transitive_count": len(transitive_dependents),
            "total_blast_radius": len(all_affected_nodes),
            "impacted_tests": impacted_tests,
            "governing_policies": governing_policies,
            "dependents": all_affected_nodes,
        }

    def compute_blast_radius(self, target_query: str) -> Dict[str, Any]:
        """
        Perform BFS traversal backwards along incoming edges (who depends on target?)
        to determine blast radius of changes.
        """
        norm_query = normalize_path(target_query).lower()
        matched_query_ids = [
            nid for nid, data in self.nodes.items()
            if norm_query in nid.lower() or norm_query in data.get("file", "").lower() or norm_query == data["label"].lower()
        ]
        if not matched_query_ids:
            return {"target": target_query, "matched_nodes": [], "blast_radius_count": 0, "dependents": []}

        bfs = self._bfs_dependents(matched_query_ids)
        return {
            "target": target_query,
            "matched_nodes": matched_query_ids,
            **bfs,
        }

    def seeds_for_file(self, file_path: str, ranges: List[Tuple[int, int]]) -> List[str]:
        """
        Innermost-symbol seeding (inspired by Trail-Code blast.ts):
        Given modified line ranges in `file_path`, return only the innermost symbols
        whose spans overlap the edit (dropping outer classes when a method is edited).
        Falls back to module node if edit is outside all symbols.
        """
        norm_file = normalize_path(file_path)
        symbols = [
            data for data in self.nodes.values()
            if data.get("file") == norm_file
            and data.get("type") in ("function", "class", "test", "section")
            and isinstance(data.get("start_line"), int)
            and isinstance(data.get("end_line"), int)
        ]
        overlapping = [
            s for s in symbols
            if any(s["start_line"] <= r_end and s["end_line"] >= r_start for r_start, r_end in ranges)
        ]
        hit_ids = [
            s["id"] for s in overlapping
            if not any(
                o["id"] != s["id"]
                and o["start_line"] >= s["start_line"]
                and o["end_line"] <= s["end_line"]
                and (o["start_line"] > s["start_line"] or o["end_line"] < s["end_line"])
                for o in overlapping
            )
        ]
        if not hit_ids and f"mod:{norm_file}" in self.nodes:
            hit_ids.append(f"mod:{norm_file}")
        return hit_ids

    def compute_diff_blast_radius(self, diff_text: str) -> Dict[str, Any]:
        """
        Compute symbol-precise blast radius and TestSignal ('changed' | 'stale' | 'none' | 'na')
        directly from a unified git diff.
        """
        changed_map = parse_diff_ranges(diff_text)
        changed_files = list(changed_map.keys())
        seeds: List[str] = []
        for fpath, line_ranges in changed_map.items():
            for sid in self.seeds_for_file(fpath, line_ranges):
                if sid not in seeds:
                    seeds.append(sid)

        bfs = self._bfs_dependents(seeds) if seeds else {
            "direct_count": 0, "transitive_count": 0, "total_blast_radius": 0,
            "impacted_tests": [], "governing_policies": [], "dependents": []
        }

        changed_test_files = [
            f for f in changed_files
            if "test" in f.lower() or self.nodes.get(f"mod:{f}", {}).get("type") == "test"
        ]
        behavioral_seeds = [
            sid for sid in seeds
            if self.nodes.get(sid, {}).get("type") in ("function", "class")
        ]

        if changed_test_files:
            test_signal = "changed"
        elif bfs["impacted_tests"]:
            test_signal = "stale"
        elif behavioral_seeds:
            test_signal = "none"
        else:
            test_signal = "na"

        return {
            "changed_files": changed_files,
            "seeds": seeds,
            "seed_labels": [self.nodes[s]["label"] for s in seeds if s in self.nodes],
            "test_signal": test_signal,
            "changed_test_files": changed_test_files,
            **bfs,
        }

    def find_dead_code_candidates(self) -> List[Dict[str, Any]]:
        """
        Identify functions with zero incoming callers (excluding entry points, tests, dunders, and route handlers).
        Inspired by codebase-memory-mcp Dead Code Candidates.
        """
        entry_names = {"main", "setup", "teardown", "setUp", "tearDown", "run_self_tests"}
        candidates: List[Dict[str, Any]] = []
        for nid, data in self.nodes.items():
            if data.get("type") != "function":
                continue
            lbl = data.get("label", "")
            short_name = lbl.split(".")[-1]
            if (
                lbl in entry_names
                or short_name in entry_names
                or short_name.startswith("test_")
                or (short_name.startswith("__") and short_name.endswith("__"))
            ):
                continue
            callers = {p for p in self.adj_in.get(nid, set()) if not p.startswith("mod:")} - {nid}
            callers |= self.adj_in.get(f"fn:{lbl}", set()) - {nid}
            if "." in lbl:
                callers |= self.adj_in.get(f"fn:{short_name}", set()) - {nid}
            if not callers:
                candidates.append({
                    "id": nid,
                    "label": lbl,
                    "file": data.get("file", ""),
                    "start_line": data.get("start_line", 1),
                })
        return sorted(candidates, key=lambda c: (c["file"], c["start_line"], c["label"]))

    def _match_query_nodes(self, query: str) -> List[str]:
        norm_q = normalize_path(query).lower()
        exact = [
            nid for nid, data in self.nodes.items()
            if nid.lower() == norm_q or data["label"].lower() == norm_q or data.get("file", "").lower() == norm_q
        ]
        if exact:
            return exact
        return [
            nid for nid, data in self.nodes.items()
            if norm_q in nid.lower() or norm_q in data.get("file", "").lower() or norm_q in data["label"].lower()
        ]

    def find_shortest_path(self, source_query: str, target_query: str) -> Optional[List[Dict[str, Any]]]:
        """
        Compute shortest topological path between two nodes/queries (Graphify shortest_path equivalent).
        Prefers directed path (source -> ... -> target), falling back to undirected traversal if needed.
        """
        src_ids = self._match_query_nodes(source_query)
        dst_ids = set(self._match_query_nodes(target_query))
        if not src_ids or not dst_ids:
            return None

        # Map unqualified fn:<label> virtual targets to real nodes sharing that label
        label_to_nids: Dict[str, List[str]] = collections.defaultdict(list)
        for nid, data in self.nodes.items():
            lbl = data.get("label", "")
            if lbl:
                label_to_nids[f"fn:{lbl}"].append(nid)
                if "." in lbl:
                    label_to_nids[f"fn:{lbl.split('.')[-1]}"].append(nid)

        edge_lookup: Dict[Tuple[str, str], str] = {}
        for e in self.edges:
            s, t, rel = e["source"], e["target"], e["relation"]
            edge_lookup[(s, t)] = rel
            if t not in self.nodes and t in label_to_nids:
                for real_t in label_to_nids[t]:
                    edge_lookup[(s, real_t)] = rel

        def run_bfs(allow_reverse: bool) -> Optional[List[Dict[str, Any]]]:
            queue = collections.deque([sid for sid in src_ids if sid in self.nodes])
            visited = set(queue)
            parent_map: Dict[str, Tuple[str, str, str]] = {}  # child -> (prev, relation, direction)

            while queue:
                curr = queue.popleft()
                if curr in dst_ids:
                    path: List[Dict[str, Any]] = []
                    step = curr
                    while step in parent_map:
                        prev, rel, direction = parent_map[step]
                        path.append({"node": self.nodes[step], "relation": rel, "direction": direction})
                        step = prev
                    path.append({"node": self.nodes[step], "relation": None, "direction": "start"})
                    path.reverse()
                    return path

                # Forward neighbors
                out_targets = set(self.adj_out.get(curr, set()))
                expanded_out: Set[str] = set()
                for t in out_targets:
                    if t in self.nodes:
                        expanded_out.add(t)
                    elif t in label_to_nids:
                        expanded_out.update(label_to_nids[t])

                for nxt in sorted(expanded_out):
                    if nxt not in visited:
                        visited.add(nxt)
                        parent_map[nxt] = (curr, edge_lookup.get((curr, nxt), "calls"), "->")
                        queue.append(nxt)

                if allow_reverse:
                    in_sources = set(self.adj_in.get(curr, set()))
                    lbl = self.nodes[curr].get("label", "")
                    if lbl:
                        in_sources |= self.adj_in.get(f"fn:{lbl}", set())
                        if "." in lbl:
                            in_sources |= self.adj_in.get(f"fn:{lbl.split('.')[-1]}", set())
                    for prv in sorted(in_sources):
                        if prv in self.nodes and prv not in visited:
                            visited.add(prv)
                            parent_map[prv] = (curr, edge_lookup.get((prv, curr), "calls"), "<-")
                            queue.append(prv)
            return None

        return run_bfs(allow_reverse=False) or run_bfs(allow_reverse=True)

    def find_cycles(self, max_cycles: int = 50) -> List[List[str]]:
        """Detect circular module import cycles via 3-color DFS."""
        # shortcut: max 50 cycles, 需全列舉改 Johnson 演算法
        imports_adj: Dict[str, Set[str]] = collections.defaultdict(set)
        for e in self.edges:
            src, dst = e.get("source", ""), e.get("target", "")
            if (
                e.get("relation") == "imports"
                and src.startswith("mod:")
                and dst.startswith("mod:")
                and src in self.nodes
                and dst in self.nodes
            ):
                imports_adj[src].add(dst)

        state: Dict[str, int] = {}  # 0/absent=unvisited, 1=visiting, 2=done
        stack: List[str] = []
        seen_keys: Set[Tuple[str, ...]] = set()
        cycles: List[List[str]] = []

        def dfs(u: str) -> None:
            if len(cycles) >= max_cycles:
                return
            state[u] = 1
            stack.append(u)
            for v in sorted(imports_adj.get(u, ())):
                if len(cycles) >= max_cycles:
                    break
                st = state.get(v, 0)
                if st == 1:
                    idx = stack.index(v)
                    raw_files = [self.nodes[nid].get("file", nid) for nid in stack[idx:]]
                    min_idx = min(range(len(raw_files)), key=lambda i: raw_files[i])
                    canonical = tuple(raw_files[min_idx:] + raw_files[:min_idx])
                    if canonical not in seen_keys:
                        seen_keys.add(canonical)
                        cycles.append(list(canonical) + [canonical[0]])
                elif st == 0:
                    dfs(v)
            stack.pop()
            state[u] = 2

        for mod_id in sorted(nid for nid in self.nodes if nid.startswith("mod:")):
            if len(cycles) >= max_cycles:
                break
            if state.get(mod_id, 0) == 0:
                dfs(mod_id)

        return sorted(cycles)

    def check_layers(
        self,
        layers_config: Dict[str, Any],
        target_files: Optional[Set[str]] = None,
    ) -> Dict[str, Any]:
        """Validate module imports and cycles against layers.json (INV_ARCH_01)."""
        layers_map = layers_config.get("layers", {}) if isinstance(layers_config, dict) else {}
        constraints = layers_config.get("constraints", {}) if isinstance(layers_config, dict) else {}
        allow_same = constraints.get("allowSameLayerImports", True)
        enforce_upward = constraints.get("enforceUpwardDependencyBlock", True)
        target_norm = {normalize_path(f) for f in target_files} if target_files is not None else None

        def _match_layer(rel_path: str) -> Optional[str]:
            norm = normalize_path(rel_path)
            for layer_key, layer_info in layers_map.items():
                if not isinstance(layer_info, dict):
                    continue
                for pat in layer_info.get("patterns", []):
                    if match_glob(pat, norm):
                        return layer_key
            return None

        seen_violations: Set[Tuple[str, str, str, str]] = set()
        violations: List[Dict[str, Any]] = []
        for e in self.edges:
            src, dst = e.get("source", ""), e.get("target", "")
            if (
                e.get("relation") != "imports"
                or not src.startswith("mod:")
                or not dst.startswith("mod:")
                or src not in self.nodes
                or dst not in self.nodes
            ):
                continue
            src_file = normalize_path(self.nodes[src].get("file", ""))
            dst_file = normalize_path(self.nodes[dst].get("file", ""))
            if not src_file or not dst_file:
                continue
            if target_norm is not None and src_file not in target_norm:
                continue
            src_layer = _match_layer(src_file)
            dst_layer = _match_layer(dst_file)
            if not src_layer or not dst_layer:
                continue

            if src_layer == dst_layer:
                if not allow_same:
                    key = (src_file, dst_file, src_layer, dst_layer)
                    if key not in seen_violations:
                        seen_violations.add(key)
                        violations.append({
                            "rule": "INV_ARCH_01",
                            "source": src_file,
                            "target": dst_file,
                            "source_layer": src_layer,
                            "target_layer": dst_layer,
                            "line": e.get("line"),
                            "message": (
                                f"{src_file} ({src_layer}) 禁止同層依賴 {dst_file} ({dst_layer})。"
                                "FIX: 請將共用邏輯下沉至較低層或抽離至獨立模組。"
                            ),
                        })
            elif enforce_upward:
                allowed = set(layers_map[src_layer].get("allowedDependencies", []))
                if dst_layer not in allowed:
                    key = (src_file, dst_file, src_layer, dst_layer)
                    if key not in seen_violations:
                        seen_violations.add(key)
                        allowed_str = sorted(allowed) if allowed else ["無"]
                        violations.append({
                            "rule": "INV_ARCH_01",
                            "source": src_file,
                            "target": dst_file,
                            "source_layer": src_layer,
                            "target_layer": dst_layer,
                            "line": e.get("line"),
                            "message": (
                                f"{src_file} ({src_layer}) 禁止依賴 {dst_file} ({dst_layer})。"
                                f"FIX: 僅允許依賴 {allowed_str}；請反轉依賴或將共用邏輯下沉至較低層。"
                            ),
                        })

        violations.sort(key=lambda v: (v["source"], v["target"], v["source_layer"], v["target_layer"]))
        cycles: List[List[str]] = []
        if constraints.get("maxStronglyConnectedComponentSize") == 1:
            all_cycles = self.find_cycles()
            cycles = (
                [c for c in all_cycles if any(_match_layer(p) is not None for p in c)]
                if layers_map
                else all_cycles
            )
            if target_norm is not None:
                cycles = [c for c in cycles if any(normalize_path(p) in target_norm for p in c)]

        return {
            "violations": violations,
            "cycles": cycles,
            "ok": (not violations and not cycles),
        }

    def inspect_symbol(
        self,
        query: str,
        root_dir: Path,
        max_matches: int = 5,
        max_source_lines: int = 80,
    ) -> List[Dict[str, Any]]:
        """One-symbol fast path: return definition source and all exact caller lines."""
        candidates = [
            nid for nid in self._match_query_nodes(query)
            if self.nodes[nid].get("type") in ("function", "class", "test")
        ]
        if not candidates:
            return []

        q_lower = query.lower()
        exact = [
            nid for nid in candidates
            if self.nodes[nid].get("label", "").lower() == q_lower or nid.lower() == q_lower
        ]
        chosen = exact if exact else candidates
        chosen = sorted(
            chosen,
            key=lambda nid: (
                self.nodes[nid].get("file", ""),
                self.nodes[nid].get("start_line", 1),
                self.nodes[nid].get("label", ""),
            ),
        )[:max_matches]

        file_lines_cache: Dict[str, List[str]] = {}

        def read_lines(rel_file: str) -> List[str]:
            if rel_file not in file_lines_cache:
                fp = _safe_repo_path(root_dir, rel_file)
                if fp is not None and fp.is_file():
                    file_lines_cache[rel_file] = fp.read_text(encoding="utf-8", errors="replace").splitlines()
                else:
                    file_lines_cache[rel_file] = []
            return file_lines_cache[rel_file]

        results: List[Dict[str, Any]] = []
        for nid in chosen:
            node = self.nodes[nid]
            label = node.get("label", "")
            short_name = label.split(".")[-1]
            rel_file = node.get("file", "")
            start_line = int(node.get("start_line", 1) or 1)
            end_line = int(node.get("end_line", start_line) or start_line)

            lines = read_lines(rel_file)
            if lines:
                slice_start = max(1, start_line)
                slice_end = min(len(lines), max(slice_start, end_line))
                raw_slice = lines[slice_start - 1 : slice_end]
                truncated = max(0, len(raw_slice) - max_source_lines)
                source_lines = [
                    {"line": slice_start + i, "text": txt}
                    for i, txt in enumerate(raw_slice[:max_source_lines])
                ]
            else:
                truncated = 0
                source_lines = []

            target_aliases = {nid, f"fn:{label}"}
            if "." in label:
                target_aliases.add(f"fn:{short_name}")

            caller_ids = sorted(
                {
                    e["source"]
                    for e in self.edges
                    if e.get("relation") == "calls"
                    and e.get("target") in target_aliases
                    and e.get("source") in self.nodes
                    and e.get("source") != nid
                },
                key=lambda cid: (
                    self.nodes[cid].get("file", ""),
                    self.nodes[cid].get("start_line", 1),
                    self.nodes[cid].get("label", ""),
                ),
            )

            call_pat = re.compile(rf"\b{re.escape(short_name)}\b") if short_name else None
            usages: List[Dict[str, Any]] = []
            for cid in caller_ids:
                cnode = self.nodes[cid]
                cfile = cnode.get("file", "")
                clabel = cnode.get("label", cid)
                cstart = cnode.get("start_line")
                cend = cnode.get("end_line")
                clines = read_lines(cfile)

                matched_in_caller = False
                if clines and call_pat is not None:
                    scan_start = max(1, int(cstart)) if cstart else 1
                    scan_end = min(len(clines), int(cend)) if cend else len(clines)
                    for lno in range(scan_start, scan_end + 1):
                        txt = clines[lno - 1]
                        if call_pat.search(txt):
                            usages.append({
                                "caller_id": cid,
                                "caller_label": clabel,
                                "file": cfile,
                                "line": lno,
                                "text": txt.strip(),
                            })
                            matched_in_caller = True
                if not matched_in_caller:
                    usages.append({
                        "caller_id": cid,
                        "caller_label": clabel,
                        "file": cfile,
                        "line": int(cstart or 1),
                        "text": "(via alias/indirect call)",
                    })

            results.append({
                "id": nid,
                "label": label,
                "type": node.get("type", "function"),
                "file": rel_file,
                "start_line": start_line,
                "end_line": end_line,
                "source_lines": source_lines,
                "truncated_lines": truncated,
                "usages": usages,
            })

        return results

    def explore(
        self,
        queries: List[str],
        root_dir: Path,
        max_matches: int = 4,
        max_source_lines: int = 60,
        stale_files: Optional[Set[str]] = None,
    ) -> Dict[str, Any]:
        """Single-call explore: verbatim source, usages, flow path, blast radius, and staleness."""
        stale_set = {normalize_path(p) for p in (stale_files or set())}
        items: List[Dict[str, Any]] = []
        seen_ids: Set[str] = set()

        for q in queries:
            matched = self.inspect_symbol(q, root_dir, max_matches=max_matches, max_source_lines=max_source_lines)
            if not matched:
                fallback_ids = sorted(
                    self._match_query_nodes(q),
                    key=lambda nid: (self.nodes[nid].get("file", ""), self.nodes[nid].get("start_line", 1), nid),
                )[:max_matches]
                for nid in fallback_ids:
                    node = self.nodes[nid]
                    rel_file = node.get("file", "")
                    fp = _safe_repo_path(root_dir, rel_file)
                    raw_lines = fp.read_text(encoding="utf-8", errors="replace").splitlines() if (fp is not None and fp.is_file()) else []
                    truncated = max(0, len(raw_lines) - max_source_lines)
                    matched.append({
                        "id": nid,
                        "label": node.get("label", nid),
                        "type": node.get("type", "module"),
                        "file": rel_file,
                        "start_line": 1,
                        "end_line": len(raw_lines),
                        "source_lines": [
                            {"line": i + 1, "text": txt}
                            for i, txt in enumerate(raw_lines[:max_source_lines])
                        ],
                        "truncated_lines": truncated,
                        "usages": [],
                    })

            for item in matched:
                nid = item["id"]
                if nid in seen_ids:
                    continue
                seen_ids.add(nid)
                item["stale"] = normalize_path(item.get("file", "")) in stale_set
                items.append(item)

        seed_ids = [it["id"] for it in items]
        if seed_ids:
            blast = self._bfs_dependents(seed_ids)
            blast["impacted_tests"] = sorted(blast["impacted_tests"])
            blast["governing_policies"] = sorted(blast["governing_policies"])
            blast["dependents"] = sorted(
                blast["dependents"],
                key=lambda d: (d.get("depth", 1), d.get("file", ""), d.get("label", "")),
            )[:15]
        else:
            blast = {
                "direct_count": 0,
                "transitive_count": 0,
                "total_blast_radius": 0,
                "impacted_tests": [],
                "governing_policies": [],
                "dependents": [],
            }

        flow_path = self.find_shortest_path(queries[0], queries[-1]) if len(queries) >= 2 else None
        flagged_stale = sorted({normalize_path(it["file"]) for it in items if it.get("stale")})

        return {
            "queries": list(queries),
            "items": items,
            "flow_path": flow_path,
            "blast_radius": blast,
            "stale_files": flagged_stale,
        }


def _normalize_route(raw_path: str) -> str:
    """Normalize dynamic route placeholders (:id, {id}, <int:id>, ${id}, /123) to '{}' for cross-service matching."""
    path = raw_path.split("?")[0].strip()
    if not path.startswith("/"):
        m = re.search(r"(/api/[^\s'\"`?#]+)", path)
        path = m.group(1) if m else "/" + path
    path = re.sub(r"\$\{[^}]+\}|\{[^{}]+\}|<[^>]+>|:[A-Za-z_][A-Za-z0-9_]*|(?<=/)\d+(?=/|$)", "{}", path)
    return path.rstrip("/") or "/"


def parse_diff_ranges(diff_text: str) -> Dict[str, List[Tuple[int, int]]]:
    """Parse unified diff into {normalized_file_path: [(start_line, end_line), ...]} of actual modified lines."""
    ranges: Dict[str, List[Tuple[int, int]]] = collections.defaultdict(list)
    curr_file: Optional[str] = None
    new_line = 0
    in_hunk = False

    for raw_line in diff_text.splitlines():
        if raw_line.startswith("+++ "):
            target = raw_line[4:].split("\t")[0].strip()
            if target == "/dev/null":
                curr_file = None
            else:
                if target.startswith("b/"):
                    target = target[2:]
                curr_file = normalize_path(target)
            in_hunk = False
        elif raw_line.startswith("@@ ") and curr_file:
            m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", raw_line)
            if m:
                new_line = int(m.group(1))
                new_len = int(m.group(2)) if m.group(2) is not None else 1
                in_hunk = True
                if new_len == 0:
                    ranges[curr_file].append((max(1, new_line), max(1, new_line)))
        elif in_hunk and curr_file:
            if raw_line.startswith("+"):
                ranges[curr_file].append((new_line, new_line))
                new_line += 1
            elif raw_line.startswith("-"):
                ranges[curr_file].append((max(1, new_line - 1), max(1, new_line)))
            elif raw_line.startswith(" "):
                new_line += 1
            elif raw_line.startswith("\\"):
                pass
            else:
                in_hunk = False

    return dict(ranges)


class CodeAstScanner:
    """Deterministic AST & Lexical scanner for Python and JavaScript/TypeScript."""

    JS_EXTS = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
    DOC_NAMES = DOC_NAMES

    def __init__(self, root_dir: Path, graph: ArchitectureGraph):
        self.root = root_dir
        self.graph = graph
        self.last_fingerprints: Dict[str, Dict[str, str]] = {}

    def _iter_repo_files(self, include_noise: bool = False):
        """Yield (full_path, rel_path, fname) deterministically, excluding IGNORED_DIRS (and optionally noise)."""
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith("."))
            for fname in sorted(filenames):
                full_path = Path(dirpath) / fname
                rel_path = normalize_path(str(full_path.relative_to(self.root)))
                if not include_noise and classify_repo_file(rel_path) in ("fixture", "generated"):
                    continue
                yield full_path, rel_path, fname

    def _is_tracked_file(self, fname: str) -> bool:
        return (
            fname.endswith(".py")
            or fname.endswith(self.JS_EXTS)
            or fname in DOC_NAMES
            or fname in POLICY_NAMES
        )

    def census(self) -> Dict[str, Any]:
        """Pre-index corpus classification: count categories/languages and list excluded noise files."""
        categories: Dict[str, int] = collections.Counter()
        languages: Dict[str, int] = collections.Counter()
        excluded_files: List[str] = []
        total = 0

        for _, rel_path, fname in self._iter_repo_files(include_noise=True):
            if not self._is_tracked_file(fname):
                continue
            total += 1
            cat = classify_repo_file(rel_path)
            categories[cat] += 1
            if cat in ("fixture", "generated"):
                excluded_files.append(rel_path)
            if fname.endswith(".py"):
                languages["python"] += 1
            elif fname.endswith(self.JS_EXTS):
                languages["js_ts"] += 1
            elif fname in self.DOC_NAMES:
                languages["markdown"] += 1
            else:
                languages["yaml"] += 1

        excluded_files.sort()
        return {
            "total": total,
            "indexable": total - len(excluded_files),
            "excluded_count": len(excluded_files),
            "categories": dict(sorted(categories.items())),
            "languages": dict(sorted(languages.items())),
            "excluded_files": excluded_files,
        }

    def _collect_repo_mtimes(self) -> Dict[str, int]:
        mtimes: Dict[str, int] = {}
        for full_path, rel_path, fname in self._iter_repo_files():
            if self._is_tracked_file(fname):
                try:
                    mtimes[rel_path] = full_path.stat().st_mtime_ns
                except OSError:
                    pass
        return mtimes

    def _hydrate_graph(self, raw: Dict[str, Any]) -> None:
        nodes = raw.get("nodes", [])
        edges = raw.get("edges", [])
        if not isinstance(nodes, list) or not isinstance(edges, list):
            raise ValueError("Invalid graph cache payload: nodes/edges must be lists")
        for n in nodes:
            if not isinstance(n, dict):
                raise ValueError("Invalid graph cache payload: node entry must be dict")
        for e in edges:
            if (
                not isinstance(e, dict)
                or not isinstance(e.get("source"), str)
                or not isinstance(e.get("target"), str)
                or not isinstance(e.get("relation"), str)
            ):
                raise ValueError("Invalid graph cache payload: edge entry missing string source/target/relation")
        for n in nodes:
            nid = n.get("id")
            if nid:
                self.graph.nodes[nid] = n
        for e in edges:
            self.graph.add_edge(
                e["source"],
                e["target"],
                e["relation"],
                e.get("confidence", "EXTRACTED"),
                line=e.get("line"),
            )
        self.graph.canonicalize()
        if isinstance(raw.get("file_fingerprints"), dict):
            self.last_fingerprints = raw["file_fingerprints"]

    def load_cached_only(self, cache_file: Path) -> bool:
        """Load cached graph without rescanning even when file mtimes have drifted."""
        if not cache_file.exists():
            return False
        try:
            raw = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("schema_version") == GRAPH_SCHEMA_VERSION:
                self._hydrate_graph(raw)
                return True
        except Exception:
            pass
        return False

    def detect_stale_files(
        self,
        cache_file: Path,
        target_files: Optional[Set[str]] = None,
    ) -> Dict[str, List[str]]:
        """Compare disk mtimes against cached file_mtimes to report modified/deleted/added files."""
        empty = {"modified": [], "deleted": [], "added": []}
        if not cache_file.exists():
            return empty
        try:
            raw = json.loads(cache_file.read_text(encoding="utf-8"))
            if not (isinstance(raw, dict) and raw.get("schema_version") == GRAPH_SCHEMA_VERSION):
                return empty
            cached_mtimes = raw.get("file_mtimes")
            if not isinstance(cached_mtimes, dict):
                return empty
        except Exception:
            return empty

        modified: List[str] = []
        deleted: List[str] = []
        added: List[str] = []

        if target_files is not None:
            for rel in sorted({normalize_path(p) for p in target_files if p}):
                full = _safe_repo_path(self.root, rel)
                if full is None:
                    continue
                if not full.is_file():
                    if rel in cached_mtimes:
                        deleted.append(rel)
                elif rel in cached_mtimes:
                    try:
                        if full.stat().st_mtime_ns != cached_mtimes[rel]:
                            modified.append(rel)
                    except OSError:
                        deleted.append(rel)
                elif self._is_tracked_file(Path(rel).name):
                    added.append(rel)
        else:
            current_mtimes = self._collect_repo_mtimes()
            modified = sorted(p for p in current_mtimes if p in cached_mtimes and current_mtimes[p] != cached_mtimes[p])
            deleted = sorted(p for p in cached_mtimes if p not in current_mtimes)
            added = sorted(p for p in current_mtimes if p not in cached_mtimes)

        return {"modified": modified, "deleted": deleted, "added": added}

    def scan_or_load_cached(self, cache_file: Path) -> bool:
        """
        Load graph from cache_file if schema_version and all tracked file mtimes match.
        Otherwise scan repository and persist updated cache_file. Returns True on cache hit.
        """
        current_mtimes = self._collect_repo_mtimes()
        if cache_file.exists():
            try:
                raw = json.loads(cache_file.read_text(encoding="utf-8"))
                if (
                    isinstance(raw, dict)
                    and raw.get("schema_version") == GRAPH_SCHEMA_VERSION
                    and raw.get("file_mtimes") == current_mtimes
                    and isinstance(raw.get("file_fingerprints"), dict)
                ):
                    self._hydrate_graph(raw)
                    return True
            except Exception:
                pass

        self.scan_repository()
        fps = compute_file_fingerprints(self.root, self.graph, list(current_mtimes.keys()))
        self.last_fingerprints = fps
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema_version": GRAPH_SCHEMA_VERSION,
                "file_mtimes": current_mtimes,
                "file_fingerprints": fps,
                "nodes": list(self.graph.nodes.values()),
                "edges": self.graph.edges,
            }
            cache_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return False

    def _resolve_js_import(self, rel_path: str, target: str) -> str:
        """Resolve relative (./, ../) or alias (@/, ~/) JS/TS/JSX/TSX import specifier to repo path."""
        if target.startswith(("@/", "~/")):
            base_rel = Path("src") / target[2:]
        elif target.startswith("."):
            base_rel = Path(rel_path).parent / target
        else:
            return target
        candidates = [base_rel] + [Path(str(base_rel) + ext) for ext in self.JS_EXTS] + [base_rel / f"index{ext}" for ext in self.JS_EXTS]
        root_resolved = self.root.resolve()
        for cand in candidates:
            full_cand = (self.root / cand).resolve()
            try:
                if full_cand.is_file():
                    return normalize_path(str(full_cand.relative_to(root_resolved)))
            except ValueError:
                pass
        return normalize_path(posixpath.normpath(base_rel.as_posix()))

    def scan_repository(self):
        """Walk repo and parse code files, policies, and tests."""
        js_files: List[Tuple[Path, str]] = []
        for full_path, rel_path, fname in self._iter_repo_files():
            if fname.endswith(".py"):
                self.parse_python_file(full_path, rel_path)
            elif fname.endswith(self.JS_EXTS):
                js_files.append((full_path, rel_path))
            elif fname in self.DOC_NAMES:
                self.parse_markdown_file(full_path, rel_path)

        if js_files:
            self.parse_js_files_batch(js_files)

        self.parse_system_policies()
        self.graph.canonicalize()

    def parse_js_files_batch(self, js_files: List[Tuple[Path, str]]):
        """Batch-extract AST from all JS/TS files in a single Node process."""
        swc_script = REPO_ROOT / "scripts" / "swc_extractor.js"
        if swc_script.exists() and js_files:
            try:
                payload = json.dumps([str(fp) for fp, _ in js_files])
                proc = subprocess.run(
                    ["node", str(swc_script), "--batch"],
                    input=payload,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=20
                )
                if proc.returncode == 0:
                    results = json.loads(proc.stdout)
                    if isinstance(results, list):
                        by_path = {
                            normalize_path(str(r.get("file", ""))): r
                            for r in results if isinstance(r, dict)
                        }
                        for full_path, rel_path in js_files:
                            data = by_path.get(normalize_path(str(full_path)))
                            if data and not data.get("error"):
                                self._integrate_swc_results(data, rel_path)
                            else:
                                self._parse_js_lexical_fallback(full_path, rel_path)
                        return
            except Exception:
                pass

        for full_path, rel_path in js_files:
            self._parse_js_lexical_fallback(full_path, rel_path)

    def _extract_cross_layer_edges(self, snippet: str, rel_path: str, owner_id: str):
        """Extract cross-layer CONFIGURES (env:<KEY>) and HTTP_CALLS (route:/...) edges."""
        # 1. CONFIGURES: Env Var writers (env:KEY -> owner) & readers (owner -> env:KEY)
        for m in re.findall(r"""(?:os\.environ\s*\[\s*['"]([A-Z0-9_]+)['"]\s*\]|process\.env\.([A-Z0-9_]+))\s*=(?!=)""", snippet):
            key = m[0] or m[1]
            env_id = f"env:{key}"
            self.graph.add_node(env_id, label=key, node_type="env", file_path=rel_path)
            self.graph.add_edge(env_id, owner_id, relation="configures")
        for m in re.findall(
            r"""(?:os\.getenv\s*\(\s*['"]([A-Z0-9_]+)['"]|os\.environ\.get\s*\(\s*['"]([A-Z0-9_]+)['"]|os\.environ\s*\[\s*['"]([A-Z0-9_]+)['"]\s*\](?!\s*=(?!=))|(?:process\.env|import\.meta\.env)\.([A-Z0-9_]+)(?!\s*=(?!=)))""",
            snippet,
        ):
            key = next((k for k in m if k), "")
            if key:
                env_id = f"env:{key}"
                self.graph.add_node(env_id, label=key, node_type="env", file_path=rel_path)
                self.graph.add_edge(owner_id, env_id, relation="configures")

        # 2. HTTP_CALLS: Server route definitions (route:/... -> owner) & client calls (owner -> route:/...)
        for raw_route in re.findall(
            r"""(?:@(?:app|router|bp|api)\.(?:route|get|post|put|delete|patch)|\b(?:app|router|Route)\s*(?:\.|::)\s*(?:get|post|put|delete|patch))\s*\(\s*['"]([^'"]+)['"]""",
            snippet,
        ):
            norm_r = _normalize_route(raw_route)
            rid = f"route:{norm_r}"
            self.graph.add_node(rid, label=norm_r, node_type="route", file_path=rel_path)
            self.graph.add_edge(rid, owner_id, relation="http_route")

        for raw_url in re.findall(
            r"""\b(?:fetch|(?:axios|requests|http|client)\.(?:get|post|put|delete|patch))\s*\(\s*[`'"]([^`'"]*?/api/[^`'"]*)[`'"]""",
            snippet,
        ):
            norm_r = _normalize_route(raw_url)
            rid = f"route:{norm_r}"
            self.graph.add_node(rid, label=norm_r, node_type="route", file_path=rel_path)
            self.graph.add_edge(owner_id, rid, relation="http_calls")

    def _resolve_call_target(self, sym: str, rel_path: str, import_map: Dict[str, str], local_defs: Set[str]) -> str:
        """Resolve a callee symbol to a file-scoped fn:<file>::<sym> when unambiguously imported or locally defined."""
        if sym in import_map and "::" in import_map[sym]:
            return f"fn:{import_map[sym]}"
        if sym in local_defs:
            return f"fn:{rel_path}::{sym}"
        if "." in sym:
            prefix, attr = sym.split(".", 1)
            if prefix in import_map and "::" not in import_map[prefix]:
                return f"fn:{import_map[prefix]}::{attr}"
        return f"fn:{sym}"

    def parse_python_file(self, full_path: Path, rel_path: str):
        """Use Python's built-in AST parser to extract symbols and dependencies."""
        try:
            source = full_path.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=str(full_path))
        except SyntaxError:
            return

        source_lines = source.splitlines()
        covered_lines: Set[int] = set()
        is_test = "test" in rel_path.lower()
        mod_type = "test" if is_test else "module"
        mod_id = f"mod:{rel_path}"
        self.graph.add_node(mod_id, label=Path(rel_path).name, node_type=mod_type, file_path=rel_path)

        import_map: Dict[str, str] = {}
        local_defs: Set[str] = set()
        all_nodes = list(ast.walk(tree))

        for node in all_nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                local_defs.add(node.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    rel_mod = f"{alias.name.replace('.', '/')}.py"
                    self.graph.add_edge(mod_id, f"mod:{rel_mod}", relation="imports", line=getattr(node, "lineno", None))
                    import_map[alias.asname or alias.name.split(".")[0]] = rel_mod
            elif isinstance(node, ast.ImportFrom):
                base_dir = Path(rel_path).parent
                for _ in range(max(0, (node.level or 0) - 1)):
                    base_dir = base_dir.parent
                mod_part = node.module.replace(".", "/") if node.module else ""
                if (node.level or 0) > 0:
                    prefix = posixpath.normpath((base_dir / mod_part).as_posix()) if mod_part else base_dir.as_posix()
                    rel_mod = f"{prefix.lstrip('./')}.py" if mod_part else ""
                else:
                    rel_mod = f"{mod_part}.py" if mod_part else ""
                if rel_mod:
                    self.graph.add_edge(mod_id, f"mod:{rel_mod}", relation="imports", line=getattr(node, "lineno", None))
                for alias in node.names:
                    if alias.name != "*":
                        local_alias = alias.asname or alias.name
                        if rel_mod:
                            import_map[local_alias] = f"{rel_mod}::{alias.name}"
                        elif (node.level or 0) > 0:
                            sub_mod = normalize_path(posixpath.normpath((base_dir / f"{alias.name}.py").as_posix()))
                            self.graph.add_edge(mod_id, f"mod:{sub_mod}", relation="imports", line=getattr(node, "lineno", None))
                            import_map[local_alias] = sub_mod

        for node in all_nodes:
            # 2. Classes
            if isinstance(node, ast.ClassDef):
                cls_id = f"cls:{rel_path}::{node.name}"
                self.graph.add_node(
                    cls_id,
                    label=node.name,
                    node_type="class",
                    file_path=rel_path,
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                )
                self.graph.add_edge(mod_id, cls_id, relation="defines", line=getattr(node, "lineno", None))

            # 3. Functions
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                func_id = f"fn:{rel_path}::{node.name}"
                fn_type = "test" if node.name.startswith("test_") or is_test else "function"
                end_l = getattr(node, "end_lineno", node.lineno)
                dec_start = min([node.lineno] + [getattr(d, "lineno", node.lineno) for d in getattr(node, "decorator_list", [])])
                self.graph.add_node(
                    func_id,
                    label=node.name,
                    node_type=fn_type,
                    file_path=rel_path,
                    start_line=dec_start,
                    end_line=end_l,
                )
                self.graph.add_edge(mod_id, func_id, relation="defines", line=getattr(node, "lineno", None))
                covered_lines.update(range(dec_start, end_l + 1))
                fn_src = "\n".join(source_lines[max(0, dec_start - 1) : end_l])
                self._extract_cross_layer_edges(fn_src, rel_path, func_id)

                # Function calls & callback references (CALL_REFERENCE) inside function
                for child in ast.walk(node):
                    if isinstance(child, ast.Call):
                        call_line = getattr(child, "lineno", None)
                        if isinstance(child.func, ast.Name):
                            target_fn = self._resolve_call_target(child.func.id, rel_path, import_map, local_defs)
                            self.graph.add_edge(func_id, target_fn, relation="calls", line=call_line)
                        elif isinstance(child.func, ast.Attribute):
                            if isinstance(child.func.value, ast.Name) and child.func.value.id in import_map:
                                target_fn = self._resolve_call_target(f"{child.func.value.id}.{child.func.attr}", rel_path, import_map, local_defs)
                                self.graph.add_edge(func_id, target_fn, relation="calls", line=call_line)
                            else:
                                self.graph.add_edge(func_id, f"fn:{child.func.attr}", relation="calls", line=call_line)
                        for arg in list(child.args) + [kw.value for kw in child.keywords]:
                            if isinstance(arg, ast.Name):
                                target_fn = self._resolve_call_target(arg.id, rel_path, import_map, local_defs)
                                self.graph.add_edge(func_id, target_fn, relation="calls", line=call_line)

        top_src = "\n".join(line for idx, line in enumerate(source_lines, 1) if idx not in covered_lines)
        if top_src:
            self._extract_cross_layer_edges(top_src, rel_path, mod_id)

    def parse_js_file(self, full_path: Path, rel_path: str):
        """
        Deterministic AST Parsing for JavaScript / TypeScript files via @swc/core.
        Fallback gracefully to lexical regex scanning if Node or @swc/core is unavailable.
        Zero test mocks. Zero artificial hooks.
        """
        # 1. 若環境中存在 swc_extractor.js，優先以單檔 AST 抽取
        swc_script = REPO_ROOT / "scripts" / "swc_extractor.js"
        if swc_script.exists():
            try:
                proc = subprocess.run(
                    ["node", str(swc_script), str(full_path)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=10
                )
                if proc.returncode == 0:
                    data = json.loads(proc.stdout)
                    if not data.get("error"):
                        self._integrate_swc_results(data, rel_path)
                        return
            except Exception:
                pass  # Node 或依賴未就緒時，由純標準庫正則引擎自動接管

        # 2. 純標準庫正則引擎平滑降級 (100% 零崩潰保證)
        self._parse_js_lexical_fallback(full_path, rel_path)

    def _integrate_swc_results(self, data: Dict[str, Any], rel_path: str):
        """將 swc_extractor.js 回傳之 AST 拓撲實體整合入架構圖譜"""
        is_test = "test" in rel_path.lower()
        mod_type = "test" if is_test else "module"
        mod_id = f"mod:{rel_path}"
        self.graph.add_node(mod_id, label=Path(rel_path).name, node_type=mod_type, file_path=rel_path)

        full_path = self.root / rel_path
        source_lines = full_path.read_text(encoding="utf-8", errors="replace").splitlines() if full_path.exists() else []
        covered_lines: Set[int] = set()
        import_map: Dict[str, str] = {}
        local_defs: Set[str] = {d.get("name", "") for d in data.get("definitions", []) if d.get("name")}

        for imp in data.get("imports", []):
            target = imp.get("source", "")
            resolved_mod = self._resolve_js_import(rel_path, target)
            target_id = f"mod:{resolved_mod}"
            self.graph.add_edge(mod_id, target_id, relation="imports")
            for spec in imp.get("specifiers", []):
                if isinstance(spec, str) and not spec.startswith("* as "):
                    import_map[spec] = f"{resolved_mod}::{spec}"

        for d in data.get("definitions", []):
            name = d.get("name")
            dtype = d.get("type")
            s_line = d.get("line")
            e_line = d.get("endLine", s_line)
            if dtype == "class":
                cid = f"cls:{rel_path}::{name}"
                self.graph.add_node(cid, label=name, node_type="class", file_path=rel_path, start_line=s_line, end_line=e_line)
                self.graph.add_edge(mod_id, cid, relation="defines")
            else:
                fid = f"fn:{rel_path}::{name}"
                fn_type = "test" if "test" in name.lower() or is_test else "function"
                self.graph.add_node(fid, label=name, node_type=fn_type, file_path=rel_path, start_line=s_line, end_line=e_line)
                self.graph.add_edge(mod_id, fid, relation="defines")
                if isinstance(s_line, int) and isinstance(e_line, int) and source_lines:
                    covered_lines.update(range(s_line, e_line + 1))
                    fn_chunk = "\n".join(source_lines[max(0, s_line - 1) : e_line])
                    self._extract_cross_layer_edges(fn_chunk, rel_path, fid)
                    for jsx_tag in re.findall(r"<([A-Z][A-Za-z0-9_.]*)\b", fn_chunk):
                        callee_id = self._resolve_call_target(jsx_tag, rel_path, import_map, local_defs)
                        self.graph.add_edge(fid, callee_id, relation="calls")

        if source_lines:
            top_src = "\n".join(line for idx, line in enumerate(source_lines, 1) if idx not in covered_lines)
            if top_src:
                self._extract_cross_layer_edges(top_src, rel_path, mod_id)

        for c in data.get("calls", []):
            caller = c.get("caller")
            callee = c.get("callee")
            if caller and callee and caller != "(top-level)":
                caller_id = f"fn:{rel_path}::{caller}"
                callee_id = self._resolve_call_target(callee, rel_path, import_map, local_defs)
                self.graph.add_edge(caller_id, callee_id, relation="calls")

    def _parse_js_lexical_fallback(self, full_path: Path, rel_path: str):
        """保留原有正則表達式掃描機制作為純標準庫穩定 Fallback（支援 JSX/TSX 組件與箭頭函數）"""
        try:
            content = full_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            return

        is_test = "test" in rel_path.lower()
        mod_type = "test" if is_test else "module"
        mod_id = f"mod:{rel_path}"
        self.graph.add_node(mod_id, label=Path(rel_path).name, node_type=mod_type, file_path=rel_path)

        import_map: Dict[str, str] = {}
        for m in re.finditer(r"""import\s+(.*?)\s+from\s+['"]([^'"]+)['"]|require\s*\(\s*['"]([^'"]+)['"]\)""", content):
            clause, src1, src2 = m.group(1), m.group(2), m.group(3)
            target = src1 or src2
            resolved_mod = self._resolve_js_import(rel_path, target)
            self.graph.add_edge(mod_id, f"mod:{resolved_mod}", relation="imports")
            if clause:
                for sym in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", clause):
                    if sym not in ("as", "type", "from"):
                        import_map[sym] = f"{resolved_mod}::{sym}"

        decl_pattern = r"""(?:function\s+([A-Za-z0-9_]+)|class\s+([A-Za-z0-9_]+)|(?:const|let|var)\s+([A-Za-z0-9_]+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z0-9_]+)\s*=>)"""
        decl_matches = list(re.finditer(decl_pattern, content))
        local_defs = {m.group(1) or m.group(2) or m.group(3) for m in decl_matches if (m.group(1) or m.group(2) or m.group(3))}

        if not decl_matches:
            self._extract_cross_layer_edges(content, rel_path, mod_id)
            return
        if decl_matches[0].start() > 0:
            self._extract_cross_layer_edges(content[: decl_matches[0].start()], rel_path, mod_id)
        for idx, m in enumerate(decl_matches):
            fn_name = m.group(1) or m.group(3)
            cls_name = m.group(2)
            end_pos = decl_matches[idx + 1].start() if idx + 1 < len(decl_matches) else len(content)
            chunk = content[m.start() : end_pos]
            if fn_name:
                fid = f"fn:{rel_path}::{fn_name}"
                fn_type = "test" if "test" in fn_name.lower() or is_test else "function"
                self.graph.add_node(fid, label=fn_name, node_type=fn_type, file_path=rel_path)
                self.graph.add_edge(mod_id, fid, relation="defines")
                self._extract_cross_layer_edges(chunk, rel_path, fid)
                for jsx_tag in re.findall(r"<([A-Z][A-Za-z0-9_.]*)\b", chunk):
                    callee_id = self._resolve_call_target(jsx_tag, rel_path, import_map, local_defs)
                    self.graph.add_edge(fid, callee_id, relation="calls")
            elif cls_name:
                cid = f"cls:{rel_path}::{cls_name}"
                self.graph.add_node(cid, label=cls_name, node_type="class", file_path=rel_path)
                self.graph.add_edge(mod_id, cid, relation="defines")
                self._extract_cross_layer_edges(chunk, rel_path, cid)

    def parse_system_policies(self):
        """Parse invariants.yaml, gate.yaml, and link policy nodes to code."""
        # 1. Invariants
        invariants_file = self.root / "invariants.yaml"
        if invariants_file.exists():
            content = invariants_file.read_text(encoding="utf-8", errors="replace")
            # Extract invariant IDs and names
            inv_matches = re.findall(r"""-\s*id:\s*([A-Z0-9_]+)\s*\n\s*name:\s*["']?([^"'\n]+)""", content)
            for inv_id, inv_name in inv_matches:
                policy_id = f"policy:{inv_id}"
                self.graph.add_node(
                    policy_id,
                    label=f"{inv_id} ({inv_name.strip()})",
                    node_type="policy",
                    file_path="invariants.yaml"
                )
                # Link policy to relevant modules heuristic
                if "SAFE" in inv_id or "SECURITY" in inv_id:
                    self.graph.add_edge(policy_id, "mod:scripts/loop_drift.py", relation="governs")
                    self.graph.add_edge(policy_id, "mod:scripts/loop_gate.py", relation="governs")
                elif "STATE" in inv_id:
                    self.graph.add_edge(policy_id, "mod:STATE.md", relation="governs")
                elif "SCOPE" in inv_id:
                    self.graph.add_edge(policy_id, "mod:gate.yaml", relation="governs")

        # 2. Gatekeeper
        gate_file = self.root / "gate.yaml"
        if gate_file.exists():
            self.graph.add_node("policy:GATE_KEEPER", label="gate.yaml (Physical Denylist)", node_type="policy", file_path="gate.yaml")
            self.graph.add_edge("policy:GATE_KEEPER", "mod:scripts/loop_gate.py", relation="protects")
            self.graph.add_edge("policy:GATE_KEEPER", "mod:scripts/loop_drift.py", relation="protects")

    def parse_markdown_file(self, full_path: Path, rel_path: str):
        """Parse Markdown sections with parent-heading qualification for repeated headings (PR #2613)."""
        try:
            text = full_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return

        mod_id = f"mod:{rel_path}"
        self.graph.add_node(mod_id, label=Path(rel_path).name, node_type="module", file_path=rel_path)

        lines = text.splitlines()
        fence_marker: Optional[Tuple[str, int]] = None
        raw_sections: List[Tuple[int, str, List[str], int]] = []  # (level, slug, ancestor_slugs, line_no)
        stack: List[Tuple[int, str]] = []
        slug_counts: Dict[str, int] = collections.Counter()

        for idx, line in enumerate(lines, 1):
            stripped = line.strip()
            if fence_marker is None:
                m_fence = re.match(r"^(`{3,}|~{3,})", stripped)
                if m_fence:
                    fence_marker = (m_fence.group(1)[0], len(m_fence.group(1)))
                    continue
            else:
                if re.match(rf"^{fence_marker[0]}{{{fence_marker[1]},}}\s*$", stripped):
                    fence_marker = None
                continue
            m = re.match(r"^(#{1,6})\s+(.+?)(?:\s+#+\s*)?$", line)
            if not m:
                continue
            level = len(m.group(1))
            slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", m.group(2).strip()).strip("-")
            if not slug:
                continue
            while stack and stack[-1][0] >= level:
                stack.pop()
            ancestors = [s for _, s in stack]
            stack.append((level, slug))
            slug_counts[slug] += 1
            raw_sections.append((level, slug, ancestors, idx))

        for idx, (_level, slug, ancestors, start_line) in enumerate(raw_sections):
            end_line = (raw_sections[idx + 1][3] - 1) if idx + 1 < len(raw_sections) else len(lines)
            qname = ".".join(ancestors + [slug]) if (slug_counts[slug] > 1 and ancestors) else slug
            sec_id = f"sec:{rel_path}::{qname}"
            self.graph.add_node(
                sec_id,
                label=qname,
                node_type="section",
                file_path=rel_path,
                start_line=start_line,
                end_line=max(start_line, end_line),
            )
            self.graph.add_edge(mod_id, sec_id, relation="defines")
            body = "\n".join(lines[start_line - 1 : end_line])
            for inv_id in set(re.findall(r"\b(INV_[A-Z0-9_]+)\b", body)):
                self.graph.add_edge(sec_id, f"policy:{inv_id}", relation="documents")


class GraphVisualizer:
    """Generates a standalone, zero-dependency, 100% offline interactive Canvas HTML graph."""

    @staticmethod
    def render_html(graph: ArchitectureGraph) -> str:
        nodes_data = []
        # Assign colors based on node type
        color_map = {
            "module": "#3b82f6",     # Blue
            "function": "#06b6d4",   # Cyan
            "class": "#8b5cf6",      # Purple
            "policy": "#f59e0b",     # Amber / Gold
            "test": "#10b981"        # Emerald Green
        }

        for nid, data in graph.nodes.items():
            nodes_data.append({
                "id": nid,
                "label": data["label"],
                "type": data["type"],
                "file": data.get("file", ""),
                "color": color_map.get(data["type"], "#6b7280"),
                "radius": 14 if data["type"] in ["module", "policy"] else 8
            })

        edges_data = [
            {"source": e["source"], "target": e["target"], "relation": e["relation"]}
            for e in graph.edges
            if e["source"] in graph.nodes and e["target"] in graph.nodes
        ]

        # Embedded standalone HTML5 Canvas simulation with physics, search, and Macro/Micro mode
        script_template = """
    const rawNodes = __RAW_NODES_JSON__;
    const rawEdges = __RAW_EDGES_JSON__;

    function escapeHtml(s) {
      return String(s == null ? '' : s)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }

    const canvas = document.getElementById('graphCanvas');
    const ctx = canvas.getContext('2d');
    const container = document.getElementById('canvas-container');

    let width, height;
    function resize() {
      width = container.clientWidth;
      height = container.clientHeight;
      canvas.width = width * window.devicePixelRatio;
      canvas.height = height * window.devicePixelRatio;
      ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
    }
    window.addEventListener('resize', resize);
    resize();

    // Node state with random circle distribution
    const allNodes = rawNodes.map((n, i) => {
      const angle = (i / Math.max(1, rawNodes.length)) * 2 * Math.PI;
      const r = 220 + Math.random() * 200;
      return {
        ...n,
        x: width / 2 + r * Math.cos(angle),
        y: height / 2 + r * Math.sin(angle),
        vx: 0,
        vy: 0
      };
    });

    const nodeMap = new Map(allNodes.map(n => [n.id, n]));
    const allEdges = rawEdges.map(e => ({
      ...e,
      sourceNode: nodeMap.get(e.source),
      targetNode: nodeMap.get(e.target)
    })).filter(e => e.sourceNode && e.targetNode);

    // View state
    let viewMode = 'macro'; // 'macro' or 'micro'
    const typeFilters = {
      module: true,
      policy: true,
      test: true,
      class: false,
      function: false
    };

    function isNodeVisible(n) {
      if (viewMode === 'macro') {
        return n.type === 'module' || n.type === 'policy' || n.type === 'test';
      }
      return typeFilters[n.type] === true;
    }

    let scale = 1;
    let offsetX = 0;
    let offsetY = 0;
    let selectedNode = null;
    let draggedNode = null;
    let isPanning = false;
    let startX, startY;

    function switchMode(mode) {
      viewMode = mode;
      document.getElementById('btnMacro').classList.toggle('active', mode === 'macro');
      document.getElementById('btnMicro').classList.toggle('active', mode === 'micro');

      const hint = document.getElementById('modeHint');
      if (mode === 'macro') {
        hint.innerText = "當前處於：鳥瞰架構模式 (聚焦核心模組與政策)";
        ['class', 'function'].forEach(t => {
          typeFilters[t] = false;
          const el = document.getElementById('flt-' + t);
          if (el) el.classList.add('dimmed');
        });
      } else {
        hint.innerText = "當前處於：全息星系模式 (完整節點)";
        ['module', 'policy', 'test', 'class', 'function'].forEach(t => {
          typeFilters[t] = true;
          const el = document.getElementById('flt-' + t);
          if (el) el.classList.remove('dimmed');
        });
      }
      updateNodeCount();
    }

    function toggleType(type) {
      if (viewMode === 'macro') {
        switchMode('micro');
      }
      typeFilters[type] = !typeFilters[type];
      const el = document.getElementById('flt-' + type);
      if (el) el.classList.toggle('dimmed', !typeFilters[type]);
      updateNodeCount();
    }

    function updateNodeCount() {
      const count = allNodes.filter(isNodeVisible).length;
      document.getElementById('visibleCount').innerText = count + " Nodes";
    }

    function resetView() {
      scale = 1;
      offsetX = 0;
      offsetY = 0;
      selectedNode = null;
    }

    function focusNode(node) {
      selectedNode = node;
      scale = 1.6;
      offsetX = (width / 2) - node.x * scale;
      offsetY = (height / 2) - node.y * scale;
      updateInspector(node);
    }

    document.getElementById('btnMacro').addEventListener('click', () => switchMode('macro'));
    document.getElementById('btnMicro').addEventListener('click', () => switchMode('micro'));
    ['module', 'policy', 'test', 'class', 'function'].forEach(t => {
      const el = document.getElementById('flt-' + t);
      if (el) el.addEventListener('click', () => toggleType(t));
    });
    document.getElementById('btnResetView').addEventListener('click', resetView);

    // Search Box
    const searchInput = document.getElementById('searchInput');
    searchInput.addEventListener('keydown', e => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === 'Enter') {
        const q = searchInput.value.trim().toLowerCase();
        if (!q) return;
        const match = allNodes.find(n => n.label.toLowerCase().includes(q) || n.file.toLowerCase().includes(q));
        if (match) {
          if (!isNodeVisible(match)) {
            switchMode('micro');
          }
          focusNode(match);
        } else {
          alert('查無符合節點: ' + q);
        }
      }
    });

    // Force simulation step
    function stepSimulation(visNodes, visEdges) {
      const nLen = visNodes.length;
      const k = Math.min(nLen, 400); // cap computation for ultra large set
      for (let i = 0; i < k; i++) {
        for (let j = i + 1; j < k; j++) {
          const dx = visNodes[j].x - visNodes[i].x;
          const dy = visNodes[j].y - visNodes[i].y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          if (dist < 260) {
            const force = 100 / (dist * dist);
            const fx = (dx / dist) * force;
            const fy = (dy / dist) * force;
            visNodes[i].vx -= fx;
            visNodes[i].vy -= fy;
            visNodes[j].vx += fx;
            visNodes[j].vy += fy;
          }
        }
      }

      visEdges.forEach(e => {
        const dx = e.targetNode.x - e.sourceNode.x;
        const dy = e.targetNode.y - e.sourceNode.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
        const spring = (dist - 90) * 0.005;
        e.sourceNode.vx += (dx / dist) * spring;
        e.sourceNode.vy += (dy / dist) * spring;
        e.targetNode.vx -= (dx / dist) * spring;
        e.targetNode.vy -= (dy / dist) * spring;
      });

      visNodes.forEach(n => {
        if (n === draggedNode) return;
        n.vx += (width / 2 - n.x) * 0.0008;
        n.vy += (height / 2 - n.y) * 0.0008;
        n.vx *= 0.88;
        n.vy *= 0.88;
        n.x += n.vx;
        n.y += n.vy;
      });
    }

    function draw() {
      const visNodes = allNodes.filter(isNodeVisible);
      const visEdges = allEdges.filter(e => isNodeVisible(e.sourceNode) && isNodeVisible(e.targetNode));

      stepSimulation(visNodes, visEdges);
      ctx.clearRect(0, 0, width, height);
      ctx.save();
      ctx.translate(offsetX, offsetY);
      ctx.scale(scale, scale);

      // Draw Edges
      visEdges.forEach(e => {
        const isHighlight = selectedNode && (e.sourceNode === selectedNode || e.targetNode === selectedNode);
        ctx.strokeStyle = isHighlight ? '#38bdf8' : '#334155';
        ctx.lineWidth = isHighlight ? 2 : 1;
        ctx.beginPath();
        ctx.moveTo(e.sourceNode.x, e.sourceNode.y);
        ctx.lineTo(e.targetNode.x, e.targetNode.y);
        ctx.stroke();
      });

      // Draw Nodes
      visNodes.forEach(n => {
        const isSelected = n === selectedNode;
        ctx.fillStyle = n.color;
        ctx.beginPath();
        ctx.arc(n.x, n.y, isSelected ? n.radius + 5 : n.radius, 0, 2 * Math.PI);
        ctx.fill();

        if (isSelected) {
          ctx.strokeStyle = '#ffffff';
          ctx.lineWidth = 2.5;
          ctx.stroke();
        }

        // Label
        ctx.fillStyle = '#f1f5f9';
        ctx.font = isSelected ? 'bold 11px monospace' : '10px monospace';
        ctx.fillText(n.label, n.x + n.radius + 4, n.y + 3);
      });

      ctx.restore();
      requestAnimationFrame(draw);
    }

    draw();
    updateNodeCount();

    // Mouse interactions
    canvas.addEventListener('mousedown', e => {
      const rect = canvas.getBoundingClientRect();
      const mx = (e.clientX - rect.left - offsetX) / scale;
      const my = (e.clientY - rect.top - offsetY) / scale;

      const visNodes = allNodes.filter(isNodeVisible);
      draggedNode = visNodes.find(n => Math.hypot(n.x - mx, n.y - my) <= n.radius + 5);
      if (draggedNode) {
        selectedNode = draggedNode;
        updateInspector(draggedNode);
      } else {
        isPanning = true;
        startX = e.clientX - offsetX;
        startY = e.clientY - offsetY;
      }
    });

    window.addEventListener('mousemove', e => {
      if (draggedNode) {
        const rect = canvas.getBoundingClientRect();
        draggedNode.x = (e.clientX - rect.left - offsetX) / scale;
        draggedNode.y = (e.clientY - rect.top - offsetY) / scale;
      } else if (isPanning) {
        offsetX = e.clientX - startX;
        offsetY = e.clientY - startY;
      }
    });

    window.addEventListener('mouseup', () => {
      draggedNode = null;
      isPanning = false;
    });

    canvas.addEventListener('wheel', e => {
      e.preventDefault();
      const zoom = e.deltaY < 0 ? 1.12 : 0.88;
      scale = Math.min(Math.max(0.25, scale * zoom), 3.5);
    });

    function updateInspector(node) {
      const connectedEdges = allEdges.filter(e => e.sourceNode === node || e.targetNode === node);
      const info = document.getElementById('node-info');
      info.innerHTML = `
        <h3>${escapeHtml(node.label)}</h3>
        <p><strong>類型</strong>: <span class="tag">${escapeHtml(node.type)}</span></p>
        <p><strong>檔案</strong>: <code style="font-size:0.75rem; color:#38bdf8;">${escapeHtml(node.file)}</code></p>
        <p style="margin-top:6px;"><strong>關聯度 (Degree)</strong>: ${connectedEdges.length}</p>
        <div style="margin-top:8px; max-height:140px; overflow-y:auto;">
          ${connectedEdges.map(e => `
            <div style="font-size:0.75rem; color:#94a3b8; border-bottom:1px solid #1e293b; padding:2px 0;">
              ${escapeHtml(e.sourceNode.label)} ➔ <em>${escapeHtml(e.relation)}</em> ➔ ${escapeHtml(e.targetNode.label)}
            </div>
          `).join('')}
        </div>
      `;
    }
  """
        script_body = (
            script_template
            .replace("__RAW_NODES_JSON__", _safe_json_for_script(nodes_data))
            .replace("__RAW_EDGES_JSON__", _safe_json_for_script(edges_data))
        )
        script_hash = base64.b64encode(hashlib.sha256(script_body.encode("utf-8")).digest()).decode("ascii")
        csp_meta = (
            f"default-src 'none'; script-src 'sha256-{script_hash}'; "
            "style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'none';"
        )

        return f"""<!DOCTYPE html>
<html lang="zh-TW">
<head>
  <meta charset="UTF-8">
  <meta http-equiv="Content-Security-Policy" content="{csp_meta}">
  <title>Loop Graph — Architecture Knowledge Graph</title>
  <style>
    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
    body {{ background: #0f172a; color: #f8fafc; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, monospace; overflow: hidden; display: flex; height: 100vh; }}
    #canvas-container {{ flex: 1; position: relative; height: 100%; }}
    canvas {{ width: 100%; height: 100%; display: block; }}
    #sidebar {{ width: 360px; background: #1e293b; border-left: 1px solid #334155; padding: 20px; overflow-y: auto; display: flex; flex-direction: column; gap: 14px; box-shadow: -4px 0 24px rgba(0,0,0,0.4); }}
    h1 {{ font-size: 1.15rem; color: #38bdf8; display: flex; align-items: center; justify-content: space-between; }}
    .stats-badge {{ background: #0ea5e9; color: #fff; font-size: 0.75rem; padding: 2px 8px; border-radius: 12px; }}
    
    /* Search Bar */
    .search-box {{ position: relative; }}
    .search-input {{ width: 100%; background: #0f172a; border: 1px solid #334155; color: #f8fafc; padding: 8px 12px; border-radius: 6px; font-size: 0.85rem; outline: none; transition: border-color 0.2s; }}
    .search-input:focus {{ border-color: #38bdf8; box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.2); }}
    
    /* View Mode Switcher */
    .mode-switcher {{ display: flex; background: #0f172a; border-radius: 8px; padding: 3px; border: 1px solid #334155; gap: 4px; }}
    .mode-btn {{ flex: 1; padding: 6px 10px; font-size: 0.78rem; border: none; border-radius: 6px; background: transparent; color: #94a3b8; cursor: pointer; transition: all 0.2s; font-weight: 500; text-align: center; }}
    .mode-btn.active {{ background: #38bdf8; color: #0f172a; font-weight: 600; shadow: 0 2px 8px rgba(56,189,248,0.3); }}

    /* Legend & Filter */
    .legend {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6px; font-size: 0.78rem; background: #0f172a; padding: 10px; border-radius: 8px; border: 1px solid #334155; }}
    .legend-item {{ display: flex; align-items: center; gap: 6px; cursor: pointer; user-select: none; }}
    .legend-item.dimmed {{ opacity: 0.35; text-decoration: line-through; }}
    .dot {{ width: 10px; height: 10px; border-radius: 50%; }}
    
    .info-card {{ background: #0f172a; padding: 12px; border-radius: 8px; border: 1px solid #334155; font-size: 0.85rem; }}
    .info-card h3 {{ font-size: 0.85rem; color: #94a3b8; margin-bottom: 6px; text-transform: uppercase; letter-spacing: 0.5px; display: flex; justify-content: space-between; }}
    .tag {{ display: inline-block; background: #334155; color: #cbd5e1; font-size: 0.75rem; padding: 2px 6px; border-radius: 4px; margin-right: 4px; }}
    .instructions {{ font-size: 0.75rem; color: #64748b; line-height: 1.4; border-top: 1px solid #334155; padding-top: 10px; margin-top: auto; }}
    .action-btn {{ background: #334155; color: #f1f5f9; border: 1px solid #475569; padding: 4px 10px; border-radius: 4px; font-size: 0.75rem; cursor: pointer; }}
    .action-btn:hover {{ background: #475569; }}
  </style>
</head>
<body>
  <div id="canvas-container">
    <canvas id="graphCanvas"></canvas>
  </div>
  <div id="sidebar">
    <h1>
      <span>🕸️ Loop Graph</span>
      <span class="stats-badge" id="visibleCount">{len(nodes_data)} Nodes</span>
    </h1>

    <!-- Mode Switcher -->
    <div class="mode-switcher">
      <button class="mode-btn active" id="btnMacro">🌐 鳥瞰模式 (Macro)</button>
      <button class="mode-btn" id="btnMicro">🌌 全息星系 (Micro)</button>
    </div>

    <!-- Search Box -->
    <div class="search-box">
      <input type="text" id="searchInput" class="search-input" placeholder="🔍 搜尋模組、函數或政策 (Enter)..." />
    </div>

    <!-- Legend -->
    <div class="legend">
      <div class="legend-item" id="flt-module"><span class="dot" style="background:#3b82f6;"></span> Module</div>
      <div class="legend-item" id="flt-policy"><span class="dot" style="background:#f59e0b;"></span> Policy/Gate</div>
      <div class="legend-item" id="flt-test"><span class="dot" style="background:#10b981;"></span> Test</div>
      <div class="legend-item dimmed" id="flt-class"><span class="dot" style="background:#8b5cf6;"></span> Class</div>
      <div class="legend-item dimmed" id="flt-function"><span class="dot" style="background:#06b6d4;"></span> Function</div>
    </div>
    
    <div class="info-card" id="node-info">
      <h3>節點檢視 (Inspector)</h3>
      <p style="color:#94a3b8; font-size:0.8rem;">點選任一節點以檢視關聯鏈條，或透過搜尋聚焦。</p>
    </div>

    <div class="info-card">
      <h3>圖譜統計 (Stats) <button class="action-btn" id="btnResetView">重設視角</button></h3>
      <p style="font-size:0.8rem;">全庫實體總數：<strong>{len(nodes_data)}</strong></p>
      <p style="font-size:0.8rem;">拓撲關聯邊數：<strong>{len(edges_data)}</strong></p>
      <p style="font-size:0.8rem; color:#38bdf8; margin-top:4px;" id="modeHint">當前處於：鳥瞰架構模式 (聚焦核心模組與政策)</p>
    </div>

    <div class="instructions">
      💡 <strong>操作指南</strong>：<br>
      • 鳥瞰模式：自動隱藏細碎函式，清晰閱覽晶片級架構<br>
      • 全息模式：展開完整呼叫網絡<br>
      • 滾輪縮放 / 拖曳平移 / 點擊節點高亮鄰接鏈條
    </div>
  </div>

  <script>{script_body}</script>
</body>
</html>
"""


def generate_markdown_report(graph: ArchitectureGraph) -> str:
    """Generate GRAPH_REPORT.md containing God Nodes and architecture summary."""
    god_nodes = graph.get_god_nodes(top_n=7)
    metrics = graph.compute_degree_metrics()

    # Subsystem grouping
    subsystems = collections.defaultdict(list)
    for nid, data in graph.nodes.items():
        top_folder = data["file"].split("/")[0] if "/" in data["file"] else "root"
        subsystems[top_folder].append(data)

    lines = []
    lines.append("# 🕸️ Loop Graph — Architecture Topology & Impact Report\n")
    lines.append(f"> **實體節點總數**: {len(graph.nodes)}  |  **拓撲關係邊總數**: {len(graph.edges)}\n")

    lines.append("## 👑 關鍵中樞節點 (God Nodes — High Centrality Hubs)")
    lines.append("以下節點具備全系統最高出入度，牽一髮動全身，修改時應強制落實 Checker 證偽審查：\n")
    lines.append("| 排名 | 節點識別碼 | 類型 | 檔案路徑 | 關聯度 (Degree) |")
    lines.append("| :--- | :--- | :--- | :--- | :---: |")
    for idx, (nid, node, deg) in enumerate(god_nodes, start=1):
        lines.append(f"| #{idx} | `{node['label']}` | `{node['type']}` | `{node['file']}` | **{deg}** |")

    lines.append("\n## 🏛️ 子系統分佈 (Subsystem Clusters)")
    for sub, items in sorted(subsystems.items(), key=lambda x: len(x[1]), reverse=True):
        lines.append(f"- **`{sub}/`** ({len(items)} 節點): 包含 {', '.join(set(x['type'] for x in items))}")

    lines.append("\n## 🛡️ 系統不變量與門禁覆蓋 (Policy & Invariants Coverage)")
    policy_nodes = [n for n in graph.nodes.values() if n["type"] == "policy"]
    for p in policy_nodes:
        governed = [e["target"] for e in graph.edges if e["source"] == p["id"]]
        lines.append(f"- **{p['label']}** ➔ 約束了 {len(governed)} 個目標模組/目錄")

    lines.append("\n---\n*Report generated deterministically by Loop Graph Engine.*")
    return "\n".join(lines)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Loop Graph: Deterministic Architecture Knowledge Graph Engine")
    parser.add_argument("--scan", action="store_true", help="Scan repository and output graph artifacts")
    parser.add_argument("--impact", type=str, help="Calculate blast radius and impacted dependents for a file/function")
    parser.add_argument("--path", nargs=2, metavar=("SOURCE", "TARGET"), help="Find shortest topological call/dependency path between two nodes")
    parser.add_argument("--diff-impact", action="store_true", help="Calculate innermost-symbol blast radius & TestSignal from git diff HEAD")
    parser.add_argument("--quiet-tests", action="store_true", help="With --diff-impact, print only impacted test paths (one per line)")
    parser.add_argument("--dead-code", action="store_true", help="Find unreferenced dead-code function candidates")
    parser.add_argument("--cycles", action="store_true", help="Detect circular module imports (exits 1 if any found)")
    parser.add_argument("--check-layers", action="store_true", help="Validate module imports and cycles against layers.json (INV_ARCH_01)")
    parser.add_argument("--layers-file", type=str, default="layers.json", help="Path to layers.json relative to --root")
    parser.add_argument("--symbol", type=str, help="One-symbol fast path: show definition source and all caller lines")
    parser.add_argument("--explore", nargs="+", metavar="QUERY", help="Single-call explore: source, usages, flow path, blast radius, and staleness")
    parser.add_argument("--census", action="store_true", help="Pre-index corpus census: categories, languages, and excluded noise files")
    parser.add_argument("--cached-only", action="store_true", help="Load cached graph without rescanning and emit staleness banner on drifted files")
    parser.add_argument("--god-nodes", action="store_true", help="Display top God Nodes (central hubs)")
    parser.add_argument("--map", action="store_true", help="Output token-budgeted repo map (personalized PageRank)")
    parser.add_argument("--fingerprints", action="store_true", help="Output dual-layer (exact + signature) file fingerprints and diff summary")
    parser.add_argument("--focus", action="append", default=[], help="Focus file(s) for personalized ranking; repeatable")
    parser.add_argument("--budget", type=int, default=1024, help="Token budget for --map (chars/4 estimate)")
    parser.add_argument("--out-dir", type=str, default="graph-out", help="Output directory for graph artifacts")
    parser.add_argument("--root", type=str, default=None, help="Root repository directory")

    args = parser.parse_args()

    root_dir = Path(args.root).resolve() if args.root else REPO_ROOT
    out_dir = root_dir / args.out_dir
    graph = ArchitectureGraph()
    scanner = CodeAstScanner(root_dir=root_dir, graph=graph)

    if args.census:
        info = scanner.census()
        print(
            f"📊 CENSUS — {info['indexable']}/{info['total']} indexable "
            f"({info['excluded_count']} excluded noise)"
        )
        cats = ", ".join(f"{k}={v}" for k, v in info["categories"].items()) or "none"
        langs = ", ".join(f"{k}={v}" for k, v in info["languages"].items()) or "none"
        print(f"  Categories: {cats}")
        print(f"  Languages : {langs}")
        if info["excluded_files"]:
            print(f"  Excluded ({info['excluded_count']}):")
            for fp in info["excluded_files"][:25]:
                print(f"    - {fp}")
            if info["excluded_count"] > 25:
                print(f"    ... (+{info['excluded_count'] - 25} more)")
        return

    prev_fingerprints: Dict[str, Dict[str, str]] = {}
    cache_path = out_dir / "graph.json"
    if args.fingerprints and cache_path.exists():
        try:
            prev_raw = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(prev_raw, dict) and isinstance(prev_raw.get("file_fingerprints"), dict):
                prev_fingerprints = prev_raw["file_fingerprints"]
        except Exception:
            prev_fingerprints = {}

    is_query_mode = bool(
        args.dead_code or args.diff_impact or args.impact or args.path
        or args.god_nodes or args.map or args.cycles or args.check_layers
        or args.symbol or args.explore or args.fingerprints
    )
    used_cached_only = False
    if is_query_mode:
        if args.cached_only and scanner.load_cached_only(cache_path):
            used_cached_only = True
        else:
            scanner.scan_or_load_cached(cache_path)
    else:
        scanner.scan_repository()

    if args.explore:
        res = graph.explore(args.explore, root_dir)
        if used_cached_only:
            if not res["items"]:
                stale_info = scanner.detect_stale_files(cache_path, target_files=None)
            else:
                ref_files = {it["file"] for it in res["items"] if it.get("file")}
                ref_files |= {u["file"] for it in res["items"] for u in it.get("usages", []) if u.get("file")}
                if res["flow_path"]:
                    ref_files |= {s["node"].get("file", "") for s in res["flow_path"] if s.get("node", {}).get("file")}
                stale_info = scanner.detect_stale_files(cache_path, target_files=ref_files)
            stale_set = set(stale_info["modified"]) | set(stale_info["deleted"]) | set(stale_info["added"])
            for it in res["items"]:
                it["stale"] = normalize_path(it.get("file", "")) in stale_set
            res["stale_files"] = sorted(stale_set)

        if res["stale_files"]:
            print(
                "⚠️ STALE FILES (modified/deleted on disk since last index — re-read these directly): "
                + ", ".join(res["stale_files"])
            )
        if not res["items"]:
            print(f"❌ No matching symbols or files found for: {', '.join(args.explore)}")
            return
        for it in res["items"]:
            stale_tag = " [STALE]" if it.get("stale") else ""
            print(f"🔎 {it['label']} ({it['type']}) — {it['file']}:{it['start_line']}-{it['end_line']}{stale_tag}")
            for sl in it["source_lines"]:
                print(f"  {sl['line']:4d}\t{sl['text']}")
            if it["truncated_lines"]:
                print(f"  ... (+{it['truncated_lines']} lines truncated)")
            print(f"📞 Usages ({len(it['usages'])}):")
            for u in it["usages"]:
                print(f"  - {u['file']}:{u['line']} (in {u['caller_label']}) | {u['text']}")
        if res["flow_path"]:
            print("🔗 FLOW PATH: " + _format_path_chain(res["flow_path"]))
        br = res["blast_radius"]
        print(
            f"💥 BLAST RADIUS: Direct={br['direct_count']} | "
            f"Transitive={br['transitive_count']} | Total={br['total_blast_radius']}"
        )
        if br["impacted_tests"]:
            print("🧪 Impacted Tests: " + ", ".join(br["impacted_tests"]))
        if br["governing_policies"]:
            print("🛡️ Governing Policies: " + ", ".join(br["governing_policies"]))
        for dep in br["dependents"]:
            print(f"  [Depth {dep['depth']}] ({dep['type']}) {dep['label']} in {dep['file']}")
        return

    if args.cycles:
        cycles = graph.find_cycles()
        if not cycles:
            print("✅ No circular imports detected.")
            return
        print(f"❌ Circular imports detected ({len(cycles)}):")
        for c in cycles:
            print("  - " + " ➔ ".join(c))
        sys.exit(1)

    if args.check_layers:
        layers_path = root_dir / args.layers_file
        if not layers_path.is_file():
            print(f"ℹ️  No layers config found at {layers_path}; skipping INV_ARCH_01 check.")
            return
        try:
            layers_cfg = json.loads(layers_path.read_text(encoding="utf-8"))
        except Exception as err:
            print(f"❌ Failed to parse {layers_path}: {err}")
            sys.exit(1)
        res = graph.check_layers(layers_cfg)
        if res["ok"]:
            print("✅ [INV_ARCH_01] Layer boundaries & cycle constraints cleared (0 violations).")
            return
        print(f"❌ [INV_ARCH_01] Architecture violations detected (layers={len(res['violations'])}, cycles={len(res['cycles'])}):")
        for v in res["violations"]:
            print(f"  - [{v['rule']}] {v['message']}")
        for c in res["cycles"]:
            print(f"  - [INV_ARCH_01] 環狀依賴: {' ➔ '.join(c)}。FIX: 請抽離共用介面或打破循環引用。")
        sys.exit(1)

    if args.symbol:
        results = graph.inspect_symbol(args.symbol, root_dir)
        if not results:
            print(f"❌ Symbol not found: {args.symbol}")
            return
        for r in results:
            print(f"🔎 SYMBOL: {r['label']} ({r['type']}) — {r['file']}:{r['start_line']}-{r['end_line']}")
            for sl in r["source_lines"]:
                print(f"  {sl['line']:4d} | {sl['text']}")
            if r["truncated_lines"]:
                print(f"  ... (+{r['truncated_lines']} lines truncated)")
            print(f"📞 Usages ({len(r['usages'])}):")
            for u in r["usages"]:
                print(f"  - {u['file']}:{u['line']} (in {u['caller_label']}) | {u['text']}")
        return

    if args.path:
        src_q, dst_q = args.path
        path_steps = graph.find_shortest_path(src_q, dst_q)
        if not path_steps:
            print(f"❌ No path found between '{src_q}' and '{dst_q}'.")
        else:
            print("🔗 SHORTEST PATH: " + _format_path_chain(path_steps))
        return

    if args.dead_code:
        dead = graph.find_dead_code_candidates()
        print(f"🧹 DEAD CODE CANDIDATES ({len(dead)} unreferenced functions):")
        for c in dead:
            print(f"  - {c['file']}:{c['start_line']} -> {c['label']}()")
        return

    if args.diff_impact:
        try:
            diff_text = subprocess.check_output(
                ["git", "-c", "core.quotepath=false", "diff", "HEAD"],
                cwd=str(root_dir),
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
        except Exception:
            diff_text = ""
        res = graph.compute_diff_blast_radius(diff_text)
        if args.quiet_tests:
            for t in res["impacted_tests"]:
                print(t)
            return
        print("=" * 64)
        print(f"🎯 DIFF BLAST RADIUS (Innermost Symbols) | TestSignal: [{res['test_signal'].upper()}]")
        print(f"Seeds ({len(res['seeds'])}): {', '.join(res['seed_labels']) or 'None'}")
        print(f"Direct Dependents: {res['direct_count']} | Transitive: {res['transitive_count']} | Total Blast: {res['total_blast_radius']}")
        print("=" * 64)
        if res["impacted_tests"]:
            print(f"🧪 Impacted Tests ({res['test_signal']}):")
            for t in res["impacted_tests"]:
                print(f"  - {t}")
        return

    if args.impact:
        res = graph.compute_blast_radius(args.impact)
        print("=" * 64)
        print(f"💥 BLAST RADIUS REPORT — Target: {args.impact}")
        print(f"Direct Dependents: {res['direct_count']} | Transitive: {res['transitive_count']} | Total Blast: {res['total_blast_radius']}")
        print("=" * 64)
        if res["impacted_tests"]:
            print("🧪 Impacted Tests:")
            for t in res["impacted_tests"]:
                print(f"  - {t}")
        if res["governing_policies"]:
            print("🛡️ Governing Invariants/Policies:")
            for p in res["governing_policies"]:
                print(f"  - {p}")
        print("\nAll Dependents:")
        for dep in res["dependents"]:
            print(f"  [Depth {dep['depth']}] ({dep['type']}) {dep['label']} in {dep['file']}")
        print("-" * 64)
        return

    if args.god_nodes:
        gods = graph.get_god_nodes(top_n=5)
        print("👑 TOP GOD NODES (Central Hubs):")
        for idx, (nid, node, deg) in enumerate(gods, start=1):
            print(f"  #{idx} {node['label']} ({node['type']}) - Degree: {deg} | {node['file']}")
        return

    if args.map:
        ranks = graph.compute_pagerank(focus=args.focus)
        repo_map_str = graph.render_repo_map(ranks, budget=args.budget)
        tokens = math.ceil(len(repo_map_str) / 4) if repo_map_str else 0
        if repo_map_str:
            print(repo_map_str)
        print(f"# ~{tokens} tokens / budget {args.budget}")
        return

    if args.fingerprints:
        curr_fps = scanner.last_fingerprints or compute_file_fingerprints(
            root_dir, graph, list(scanner._collect_repo_mtimes().keys())
        )
        diff_summary = diff_fingerprints(prev_fingerprints, curr_fps)
        print(json.dumps({"count": len(curr_fps), "diff": diff_summary, "fingerprints": curr_fps}, indent=2, ensure_ascii=False))
        return

    # Default or --scan: Export full graph artifacts
    out_dir.mkdir(parents=True, exist_ok=True)
    tracked_mtimes = scanner._collect_repo_mtimes()
    # 1. graph.json
    graph_json_data = {
        "schema_version": GRAPH_SCHEMA_VERSION,
        "file_mtimes": tracked_mtimes,
        "file_fingerprints": compute_file_fingerprints(root_dir, graph, list(tracked_mtimes.keys())),
        "nodes": list(graph.nodes.values()),
        "edges": graph.edges
    }
    (out_dir / "graph.json").write_text(json.dumps(graph_json_data, indent=2, ensure_ascii=False), encoding="utf-8")

    # 2. GRAPH_REPORT.md
    report_md = generate_markdown_report(graph)
    (out_dir / "GRAPH_REPORT.md").write_text(report_md, encoding="utf-8")

    # 3. graph.html
    html_content = GraphVisualizer.render_html(graph)
    (out_dir / "graph.html").write_text(html_content, encoding="utf-8")

    print(f"✅ Loop Graph generated successfully in {out_dir}/:")
    print(f"  - graph.json (Machine-readable topological memory)")
    print(f"  - GRAPH_REPORT.md (God nodes & architecture report)")
    print(f"  - graph.html (100% offline interactive Canvas visualization)")


if __name__ == "__main__":
    main()
