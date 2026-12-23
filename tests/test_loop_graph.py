#!/usr/bin/env python3
"""
Unit tests for loop_graph.py (Architecture Knowledge Graph & Blast Radius Engine)
Pure Python standard library unittest.
"""

import os
import re
import sys
import math
import base64
import hashlib
import subprocess
import unittest
import tempfile
import shutil
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from loop_graph import (
    ArchitectureGraph,
    CodeAstScanner,
    GraphVisualizer,
    canonical_edge_key,
    classify_repo_file,
    compute_file_fingerprints,
    diff_fingerprints,
    generate_markdown_report,
    normalize_path
)


class TestLoopGraph(unittest.TestCase):

    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="graph_test_"))
        self.graph = ArchitectureGraph()

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_graph_node_and_edge_addition(self):
        self.graph.add_node("mod:a.py", "a.py", "module", "a.py")
        self.graph.add_node("mod:b.py", "b.py", "module", "b.py")
        self.graph.add_edge("mod:a.py", "mod:b.py", "imports")

        self.assertIn("mod:a.py", self.graph.nodes)
        self.assertIn("mod:b.py", self.graph.nodes)
        self.assertEqual(len(self.graph.edges), 1)
        self.assertEqual(len(self.graph.adj_out["mod:a.py"]), 1)
        self.assertEqual(len(self.graph.adj_in["mod:b.py"]), 1)

    def test_god_nodes_ranking(self):
        # Create a hub node with multiple dependents
        self.graph.add_node("hub", "Hub", "module", "hub.py")
        for i in range(5):
            nid = f"client_{i}"
            self.graph.add_node(nid, nid, "module", f"{nid}.py")
            self.graph.add_edge(nid, "hub", "calls")

        gods = self.graph.get_god_nodes(top_n=1)
        self.assertEqual(len(gods), 1)
        hub_id, hub_node, deg = gods[0]
        self.assertEqual(hub_id, "hub")
        self.assertEqual(deg, 5)

    def test_blast_radius_calculation(self):
        # A -> B -> C (A depends on B, B depends on C)
        self.graph.add_node("c", "ServiceC", "module", "c.py")
        self.graph.add_node("b", "ServiceB", "module", "b.py")
        self.graph.add_node("a", "AppA", "module", "a.py")
        self.graph.add_node("t", "TestA", "test", "tests/test_a.py")

        self.graph.add_edge("b", "c", "imports")  # b depends on c
        self.graph.add_edge("a", "b", "imports")  # a depends on b
        self.graph.add_edge("t", "a", "imports")  # t depends on a

        # Changing C should ripple up to B, A, and TestA
        res = self.graph.compute_blast_radius("c.py")
        self.assertEqual(res["direct_count"], 1)  # b
        self.assertEqual(res["transitive_count"], 2)  # a, t
        self.assertEqual(res["total_blast_radius"], 3)
        self.assertIn("tests/test_a.py", res["impacted_tests"])

    def test_python_ast_scanner(self):
        py_file = self.test_dir / "sample.py"
        py_file.write_text("""
import os
from math import sqrt

class Calculator:
    def compute(self, x):
        return sqrt(x)

def run():
    c = Calculator()
    c.compute(4)
""", encoding="utf-8")

        scanner = CodeAstScanner(self.test_dir, self.graph)
        scanner.parse_python_file(py_file, "sample.py")

        # Verify module, class, functions
        self.assertIn("mod:sample.py", self.graph.nodes)
        self.assertIn("cls:sample.py::Calculator", self.graph.nodes)
        self.assertIn("fn:sample.py::run", self.graph.nodes)

    def test_js_lexical_scanner(self):
        js_file = self.test_dir / "service.js"
        js_file.write_text("""
import { db } from './db.js';
const logger = require('./logger.js');

function fetchUsers() {
    return db.query();
}

class UserService {}
""", encoding="utf-8")

        scanner = CodeAstScanner(self.test_dir, self.graph)
        scanner.parse_js_file(js_file, "service.js")

        self.assertIn("mod:service.js", self.graph.nodes)
        self.assertIn("fn:service.js::fetchUsers", self.graph.nodes)
        self.assertIn("cls:service.js::UserService", self.graph.nodes)

    def test_report_and_html_generation(self):
        self.graph.add_node("mod:core.py", "core.py", "module", "src/core.py")
        self.graph.add_node("policy:INV_01", "INV_01 (Safety)", "policy", "invariants.yaml")
        self.graph.add_edge("policy:INV_01", "mod:core.py", "governs")

        # Test report
        md = generate_markdown_report(self.graph)
        self.assertIn("Loop Graph", md)
        self.assertIn("core.py", md)

        # Test HTML rendering
        html = GraphVisualizer.render_html(self.graph)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("canvas id=\"graphCanvas\"", html)
        self.assertIn("INV_01", html)

    def _build_pagerank_sample_graph(self):
        g = ArchitectureGraph()
        g.add_node("fn:a", "funcA", "function", "src/a.py")
        g.add_node("fn:b", "funcB", "function", "src/b.py")
        g.add_node("fn:c", "funcC", "function", "src/c.py")
        g.add_node("fn:d", "funcD", "function", "src/d.py")
        g.add_edge("fn:a", "fn:b", "calls")
        g.add_edge("fn:c", "fn:b", "calls")
        g.add_edge("fn:b", "fn:d", "calls")
        return g

    def test_pagerank_sums_to_one_and_ranks_hub(self):
        g = self._build_pagerank_sample_graph()
        ranks = g.compute_pagerank()
        self.assertAlmostEqual(sum(ranks.values()), 1.0, places=4)
        self.assertGreater(ranks["fn:b"], ranks["fn:a"])

    def test_pagerank_focus_personalization(self):
        g = self._build_pagerank_sample_graph()
        ranks_no_focus = g.compute_pagerank()
        ranks_focused = g.compute_pagerank(focus=["src/a.py"])
        self.assertGreater(ranks_focused["fn:a"], ranks_no_focus["fn:a"])

    def test_repo_map_respects_budget(self):
        g = self._build_pagerank_sample_graph()
        ranks = g.compute_pagerank()
        out_small = g.render_repo_map(ranks, budget=10)
        self.assertLessEqual(math.ceil(len(out_small) / 4) if out_small else 0, 10)

        out_large = g.render_repo_map(ranks, budget=10000)
        self.assertIn("funcA", out_large)
        self.assertIn("funcB", out_large)
        self.assertIn("funcC", out_large)
        self.assertIn("funcD", out_large)

    def test_pagerank_conserves_mass_with_external_targets(self):
        # Real scans contain edges to nodes outside the graph (e.g. stdlib imports).
        g = self._build_pagerank_sample_graph()
        g.add_edge("fn:a", "mod:os", "imports")
        g.add_node("fn:x", "funcX", "function", "src/data_runner.py")
        ranks = g.compute_pagerank(focus=["runner.py"])
        self.assertAlmostEqual(sum(ranks.values()), 1.0, places=4)
        # "runner.py" must not match "data_runner.py" (path-boundary), so no focus boost on funcX
        self.assertAlmostEqual(ranks["fn:x"], g.compute_pagerank()["fn:x"], places=6)
        # Nodes unreachable from focus still get non-zero rank
        focused = g.compute_pagerank(focus=["src/a.py"])
        self.assertTrue(all(v > 0 for v in focused.values()))

    def test_pagerank_empty_graph(self):
        g = ArchitectureGraph()
        ranks = g.compute_pagerank()
        self.assertEqual(ranks, {})
        self.assertEqual(g.render_repo_map({}, 100), "")

    def test_innermost_symbol_diff_blast_and_test_signal(self):
        py_file = self.test_dir / "service.py"
        py_file.write_text(
            "class OrderEngine:\n"
            "    def calc_tax(self, amount):\n"
            "        return amount * 0.05\n"
            "\n"
            "    def cancel_order(self, oid):\n"
            "        return True\n",
            encoding="utf-8",
        )
        test_file = self.test_dir / "test_order.py"
        test_file.write_text(
            "import service\n"
            "def test_tax():\n"
            "    e = service.OrderEngine()\n"
            "    return e.calc_tax(100)\n",
            encoding="utf-8",
        )
        test_cancel = self.test_dir / "test_cancel.py"
        test_cancel.write_text(
            "import service\n"
            "def test_cancel():\n"
            "    e = service.OrderEngine()\n"
            "    return e.cancel_order(1)\n",
            encoding="utf-8",
        )
        scanner = CodeAstScanner(self.test_dir, self.graph)
        scanner.parse_python_file(py_file, "service.py")
        scanner.parse_python_file(test_file, "test_order.py")
        scanner.parse_python_file(test_cancel, "test_cancel.py")

        diff_stale = (
            "--- a/service.py\n"
            "+++ b/service.py\n"
            "@@ -2,2 +2,2 @@\n"
            "     def calc_tax(self, amount):\n"
            "-        return amount * 0.05\n"
            "+        return amount * 0.08\n"
        )
        res = self.graph.compute_diff_blast_radius(diff_stale)
        self.assertEqual(res["seeds"], ["fn:service.py::calc_tax"])
        self.assertEqual(res["test_signal"], "stale")
        self.assertEqual(res["impacted_tests"], ["test_order.py"])

        diff_changed = diff_stale + (
            "--- a/test_order.py\n"
            "+++ b/test_order.py\n"
            "@@ -4,1 +4,1 @@\n"
            "-    return e.calc_tax(100)\n"
            "+    return e.calc_tax(200)\n"
        )
        res2 = self.graph.compute_diff_blast_radius(diff_changed)
        self.assertEqual(res2["test_signal"], "changed")

    def test_cross_layer_http_env_and_dead_code(self):
        api_py = self.test_dir / "api.py"
        api_py.write_text(
            "import os\n"
            "def init_env():\n"
            "    os.environ['PAYMENT_KEY'] = 'live'\n"
            "\n"
            "def callback_sorter(x):\n"
            "    return x\n"
            "\n"
            "def charge_card():\n"
            "    sorted([1, 2], key=callback_sorter)\n"
            "    return os.getenv('PAYMENT_KEY')\n"
            "\n"
            "@app.get('/api/orders/<int:order_id>')\n"
            "def get_order(order_id):\n"
            "    return charge_card()\n"
            "\n"
            "def orphan_helper():\n"
            "    return 42\n"
            "\n"
            "def main():\n"
            "    pass\n",
            encoding="utf-8",
        )
        ui_js = self.test_dir / "client.js"
        ui_js.write_text(
            "function loadOrder() {\n"
            "  return fetch('/api/orders/42');\n"
            "}\n"
            "function unrelatedUiFn() {\n"
            "  return 1;\n"
            "}\n",
            encoding="utf-8",
        )
        scanner = CodeAstScanner(self.test_dir, self.graph)
        scanner.parse_python_file(api_py, "api.py")
        scanner.parse_js_file(ui_js, "client.js")

        # 1. Cross-layer HTTP route blast radius: backend get_order -> route:/api/orders/{} -> frontend loadOrder (not unrelatedUiFn)
        blast_http = self.graph.compute_blast_radius("fn:api.py::get_order")
        dep_labels = {d["label"] for d in blast_http["dependents"]}
        self.assertIn("/api/orders/{}", dep_labels)
        self.assertIn("loadOrder", dep_labels)
        self.assertNotIn("unrelatedUiFn", dep_labels)

        # 2. Cross-layer CONFIGURES blast radius: env:PAYMENT_KEY -> charge_card -> get_order -> loadOrder
        blast_env = self.graph.compute_blast_radius("env:PAYMENT_KEY")
        env_deps = {d["label"] for d in blast_env["dependents"]}
        self.assertIn("charge_card", env_deps)
        self.assertIn("get_order", env_deps)

        # 3. Dead code candidates: orphan_helper is flagged, while route handler, direct callee, callback reference, and main are excluded
        dead_labels = {c["label"] for c in self.graph.find_dead_code_candidates()}
        self.assertIn("orphan_helper", dead_labels)
        self.assertNotIn("get_order", dead_labels)        # Protected by route:/api/orders/{}
        self.assertNotIn("charge_card", dead_labels)      # Called by get_order
        self.assertNotIn("callback_sorter", dead_labels)  # Passed as CALL_REFERENCE (key=callback_sorter)
        self.assertNotIn("main", dead_labels)             # Entry point

    def test_jsx_tsx_resolution_and_component_edges(self):
        comp_dir = self.test_dir / "src" / "components"
        comp_dir.mkdir(parents=True)
        btn_jsx = comp_dir / "Button.jsx"
        btn_jsx.write_text(
            "export const ActionButton = ({ label }) => {\n"
            "  return <button>{label}</button>;\n"
            "};\n",
            encoding="utf-8",
        )
        app_tsx = self.test_dir / "src" / "pages" / "App.tsx"
        app_tsx.parent.mkdir(parents=True, exist_ok=True)
        app_tsx.write_text(
            "import { ActionButton } from '@/components/Button';\n"
            "import { MissingUtil } from '../utils/helper';\n"
            "export function AppView() {\n"
            "  return <div><ActionButton label='Save' /></div>;\n"
            "}\n",
            encoding="utf-8",
        )
        scanner = CodeAstScanner(self.test_dir, self.graph)
        scanner.scan_repository()

        self.assertIn("mod:src/components/Button.jsx", self.graph.nodes)
        self.assertIn("mod:src/pages/App.tsx", self.graph.nodes)
        self.assertIn("fn:src/components/Button.jsx::ActionButton", self.graph.nodes)
        self.assertIn("fn:src/pages/App.tsx::AppView", self.graph.nodes)

        # '@/components/Button' resolves to 'mod:src/components/Button.jsx' and '../utils/helper' collapses '..'
        self.assertIn("mod:src/components/Button.jsx", self.graph.adj_out["mod:src/pages/App.tsx"])
        self.assertIn("mod:src/utils/helper", self.graph.adj_out["mod:src/pages/App.tsx"])

        # JSX <ActionButton /> creates call edge from AppView to ActionButton
        blast = self.graph.compute_blast_radius("fn:src/components/Button.jsx::ActionButton")
        dep_ids = {d["id"] for d in blast["dependents"]}
        self.assertIn("fn:src/pages/App.tsx::AppView", dep_ids)

    def test_scoped_call_disambiguation_prevents_false_positives(self):
        pkg = self.test_dir / "pkg"
        pkg.mkdir(parents=True, exist_ok=True)
        a_py = pkg / "a.py"
        a_py.write_text("def save():\n    return 'a'\n", encoding="utf-8")
        b_py = pkg / "b.py"
        b_py.write_text("def save():\n    return 'b'\n", encoding="utf-8")
        caller_a = pkg / "caller_a.py"
        caller_a.write_text(
            "from .a import save\n"
            "def run_a():\n"
            "    return save()\n",
            encoding="utf-8",
        )
        scanner = CodeAstScanner(self.test_dir, self.graph)
        scanner.scan_repository()

        # Modifying pkg/b.py::save must NOT falsely flag pkg/caller_a.py::run_a
        blast_b = self.graph.compute_blast_radius("fn:pkg/b.py::save")
        b_deps = {d["id"] for d in blast_b["dependents"]}
        self.assertNotIn("fn:pkg/caller_a.py::run_a", b_deps)

        # Modifying pkg/a.py::save MUST flag pkg/caller_a.py::run_a
        blast_a = self.graph.compute_blast_radius("fn:pkg/a.py::save")
        a_deps = {d["id"] for d in blast_a["dependents"]}
        self.assertIn("fn:pkg/caller_a.py::run_a", a_deps)

    def test_shortest_path_between_nodes(self):
        self.graph.add_node("fn:a.py::funcA", "funcA", "function", "a.py")
        self.graph.add_node("fn:b.py::Order.calc_tax", "Order.calc_tax", "function", "b.py")
        self.graph.add_node("fn:c.py::funcC", "funcC", "function", "c.py")
        # Unqualified method call edge fn:calc_tax bridged to Order.calc_tax
        self.graph.add_edge("fn:a.py::funcA", "fn:calc_tax", "calls")
        self.graph.add_edge("fn:b.py::Order.calc_tax", "fn:c.py::funcC", "calls")

        fwd_path = self.graph.find_shortest_path("funcA", "funcC")
        self.assertIsNotNone(fwd_path)
        self.assertEqual([step["node"]["id"] for step in fwd_path], ["fn:a.py::funcA", "fn:b.py::Order.calc_tax", "fn:c.py::funcC"])
        self.assertEqual(fwd_path[1]["direction"], "->")

        rev_path = self.graph.find_shortest_path("funcC", "funcA")
        self.assertIsNotNone(rev_path)
        self.assertEqual([step["node"]["id"] for step in rev_path], ["fn:c.py::funcC", "fn:b.py::Order.calc_tax", "fn:a.py::funcA"])
        self.assertEqual(rev_path[2]["direction"], "<-")

    def test_incremental_cache_load_and_invalidation(self):
        p = self.test_dir / "mod1.py"
        p.write_text("def hello():\n    return 1\n", encoding="utf-8")
        cache_file = self.test_dir / "graph-out" / "graph.json"

        g1 = ArchitectureGraph()
        s1 = CodeAstScanner(self.test_dir, g1)
        s1.scan_or_load_cached(cache_file)
        self.assertTrue(cache_file.exists())
        self.assertIn("fn:mod1.py::hello", g1.nodes)

        # Second load with unchanged mtime hits cache
        g2 = ArchitectureGraph()
        s2 = CodeAstScanner(self.test_dir, g2)
        loaded_from_cache = s2.scan_or_load_cached(cache_file)
        self.assertTrue(loaded_from_cache)
        self.assertIn("fn:mod1.py::hello", g2.nodes)

        # Adding a new file invalidates cache and triggers rescan
        p2 = self.test_dir / "mod2.py"
        p2.write_text("def world():\n    return 2\n", encoding="utf-8")
        g3 = ArchitectureGraph()
        s3 = CodeAstScanner(self.test_dir, g3)
        loaded_after_change = s3.scan_or_load_cached(cache_file)
        self.assertFalse(loaded_after_change)
        self.assertIn("fn:mod2.py::world", g3.nodes)

    def test_find_cycles_detects_circular_imports_and_cli_exit_code(self):
        (self.test_dir / "a.py").write_text("import b\n", encoding="utf-8")
        (self.test_dir / "b.py").write_text("import a\n", encoding="utf-8")
        (self.test_dir / "c.py").write_text("import d\n", encoding="utf-8")
        (self.test_dir / "d.py").write_text("x = 1\n", encoding="utf-8")

        scanner = CodeAstScanner(self.test_dir, self.graph)
        scanner.scan_repository()
        self.assertEqual(self.graph.find_cycles(), [["a.py", "b.py", "a.py"]])

        loop_script = SCRIPTS_DIR / "loop_graph.py"
        res_fail = subprocess.run(
            [sys.executable, str(loop_script), "--root", str(self.test_dir), "--cycles"],
            capture_output=True, text=True, encoding="utf-8"
        )
        self.assertEqual(res_fail.returncode, 1)
        self.assertIn("a.py", res_fail.stdout)

        (self.test_dir / "b.py").write_text("x = 2\n", encoding="utf-8")
        res_ok = subprocess.run(
            [sys.executable, str(loop_script), "--root", str(self.test_dir), "--cycles"],
            capture_output=True, text=True, encoding="utf-8"
        )
        self.assertEqual(res_ok.returncode, 0)

    def test_inspect_symbol_returns_definition_and_caller_lines(self):
        (self.test_dir / "lib.py").write_text(
            "def calc_fee(x):\n    return x * 2\n",
            encoding="utf-8",
        )
        (self.test_dir / "app.py").write_text(
            "from lib import calc_fee\n\ndef run():\n    return calc_fee(100)\n",
            encoding="utf-8",
        )

        scanner = CodeAstScanner(self.test_dir, self.graph)
        scanner.scan_repository()
        res = self.graph.inspect_symbol("calc_fee", self.test_dir)
        self.assertEqual(len(res), 1)
        item = res[0]
        self.assertEqual(item["file"], "lib.py")
        self.assertTrue(any("def calc_fee(x):" in sl["text"] for sl in item["source_lines"]))
        self.assertEqual(len(item["usages"]), 1)
        self.assertEqual(item["usages"][0]["file"], "app.py")
        self.assertEqual(item["usages"][0]["line"], 4)
        self.assertEqual(item["usages"][0]["caller_label"], "run")
        self.assertIn("calc_fee(100)", item["usages"][0]["text"])

    def test_diff_impact_quiet_tests_cli(self):
        (self.test_dir / "m.py").write_text("def hello():\n    return 1\n", encoding="utf-8")
        loop_script = SCRIPTS_DIR / "loop_graph.py"
        res = subprocess.run(
            [sys.executable, str(loop_script), "--root", str(self.test_dir), "--diff-impact", "--quiet-tests"],
            capture_output=True, text=True, encoding="utf-8"
        )
        self.assertEqual(res.returncode, 0)
        self.assertNotIn("===", res.stdout)
        self.assertNotIn("DIFF BLAST RADIUS", res.stdout)

    def test_dual_layer_fingerprints_and_diff_classification(self):
        """驗證 exact + signature 雙層指紋可區分函式體內修改、介面變更與搬移"""
        (self.test_dir / "svc.py").write_text("def greet(name):\n    return f'hi {name}'\n", encoding="utf-8")
        (self.test_dir / "legacy.py").write_text("def keep():\n    return 42\n", encoding="utf-8")

        g1 = ArchitectureGraph()
        s1 = CodeAstScanner(self.test_dir, g1)
        s1.scan_repository()
        fp1 = compute_file_fingerprints(self.test_dir, g1, ["svc.py", "legacy.py"])
        self.assertIn("exact", fp1["svc.py"])
        self.assertIn("signature", fp1["svc.py"])

        # Body-only edit in svc.py; rename legacy.py -> moved.py
        (self.test_dir / "svc.py").write_text("def greet(name):\n    return f'hello {name}!'\n", encoding="utf-8")
        (self.test_dir / "legacy.py").rename(self.test_dir / "moved.py")

        g2 = ArchitectureGraph()
        s2 = CodeAstScanner(self.test_dir, g2)
        s2.scan_repository()
        fp2 = compute_file_fingerprints(self.test_dir, g2, ["svc.py", "moved.py"])

        diff_body = diff_fingerprints(fp1, fp2)
        self.assertEqual(diff_body["body_only_changed"], ["svc.py"])
        self.assertEqual(diff_body["signature_changed"], [])
        self.assertEqual(diff_body["moved"], ["legacy.py -> moved.py"])
        self.assertEqual(diff_body["added"], [])
        self.assertEqual(diff_body["removed"], [])

        # Signature change (new function added)
        (self.test_dir / "svc.py").write_text(
            "def greet(name):\n    return f'hello {name}!'\n\ndef farewell():\n    return 'bye'\n",
            encoding="utf-8",
        )
        g3 = ArchitectureGraph()
        s3 = CodeAstScanner(self.test_dir, g3)
        s3.scan_repository()
        fp3 = compute_file_fingerprints(self.test_dir, g3, ["svc.py", "moved.py"])
        diff_sig = diff_fingerprints(fp2, fp3)
        self.assertEqual(diff_sig["signature_changed"], ["svc.py"])
        self.assertEqual(diff_sig["body_only_changed"], [])

    def test_render_html_csp_sha256_and_xss_hardening(self):
        """驗證離線圖表 HTML 具備 SHA-256 CSP、connect-src 'none'、無 inline onclick 且跳脫惡意節點"""
        g = ArchitectureGraph()
        evil_label = "</script><img src=x onerror=alert(1)>"
        g.add_node("mod:evil.py", evil_label, "module", "src/<evil>.py")
        g.add_node("mod:ok.py", "ok.py", "module", "src/ok.py")
        g.add_edge("mod:evil.py", "mod:ok.py", "imports")

        html = GraphVisualizer.render_html(g)
        self.assertIn('<meta http-equiv="Content-Security-Policy"', html)
        self.assertIn("connect-src 'none'", html)
        self.assertIn("script-src 'sha256-", html)
        self.assertNotIn("onclick=", html)
        self.assertNotIn("</script><img", html)
        self.assertIn("function escapeHtml(", html)

        csp_match = re.search(r"script-src 'sha256-([^']+)'", html)
        self.assertIsNotNone(csp_match)
        expected_hash = csp_match.group(1)

        script_match = re.search(r"<script>([\s\S]*?)</script>\s*</body>", html)
        self.assertIsNotNone(script_match)
        actual_hash = base64.b64encode(hashlib.sha256(script_match.group(1).encode("utf-8")).digest()).decode("ascii")
        self.assertEqual(actual_hash, expected_hash)

    def test_legacy_cache_without_fingerprints_upgrades_automatically(self):
        """驗證不含 file_fingerprints 的舊版 v2.0 快取會自動重建並寫入指紋"""
        import json

        (self.test_dir / "mod.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")
        g1 = ArchitectureGraph()
        s1 = CodeAstScanner(self.test_dir, g1)
        cache_file = self.test_dir / "graph-out" / "graph.json"
        self.assertFalse(s1.scan_or_load_cached(cache_file))

        # Strip file_fingerprints to simulate legacy v2.0 cache
        legacy_payload = json.loads(cache_file.read_text(encoding="utf-8"))
        legacy_payload.pop("file_fingerprints", None)
        cache_file.write_text(json.dumps(legacy_payload, indent=2), encoding="utf-8")

        g2 = ArchitectureGraph()
        s2 = CodeAstScanner(self.test_dir, g2)
        self.assertFalse(s2.scan_or_load_cached(cache_file))
        upgraded = json.loads(cache_file.read_text(encoding="utf-8"))
        self.assertIn("file_fingerprints", upgraded)
        self.assertIn("mod.py", upgraded["file_fingerprints"])

        # Subsequent call hits cache and populates last_fingerprints
        g3 = ArchitectureGraph()
        s3 = CodeAstScanner(self.test_dir, g3)
        self.assertTrue(s3.scan_or_load_cached(cache_file))
        self.assertIn("mod.py", s3.last_fingerprints)

    def test_compute_file_fingerprints_uses_deferred_annotations(self):
        """Python 3.10–3.12 相容性：前向參考 ArchitectureGraph 必須啟用延遲字串註記"""
        src = (SCRIPTS_DIR / "loop_graph.py").read_text(encoding="utf-8")
        self.assertIn("from __future__ import annotations", src)
        self.assertIsInstance(compute_file_fingerprints.__annotations__.get("graph"), str)

    def test_census_classifies_and_excludes_fixtures_and_generated(self):
        self.assertEqual(classify_repo_file("src/app.py"), "code")
        self.assertEqual(classify_repo_file("src/latest.py"), "code")
        self.assertEqual(classify_repo_file("src/contest.py"), "code")
        self.assertEqual(classify_repo_file("tests/test_app.py"), "test")
        self.assertEqual(classify_repo_file("README.md"), "doc")
        self.assertEqual(classify_repo_file("gate.yaml"), "policy")
        self.assertEqual(classify_repo_file("__fixtures__/fake.py"), "fixture")
        self.assertEqual(classify_repo_file("assets/dist_bundle.min.js"), "generated")

        (self.test_dir / "real.py").write_text("def handle():\n    return 1\n", encoding="utf-8")
        fx_dir = self.test_dir / "__fixtures__"
        fx_dir.mkdir(parents=True, exist_ok=True)
        (fx_dir / "fake.py").write_text("def handle():\n    return 999\n", encoding="utf-8")
        (self.test_dir / "dist_bundle.min.js").write_text("function handle(){return 0;}\n", encoding="utf-8")

        scanner = CodeAstScanner(self.test_dir, self.graph)
        c = scanner.census()
        self.assertEqual(c["total"], 3)
        self.assertEqual(c["indexable"], 1)
        self.assertEqual(c["excluded_count"], 2)
        self.assertEqual(c["excluded_files"], ["__fixtures__/fake.py", "dist_bundle.min.js"])

        scanner.scan_repository()
        self.assertIn("fn:real.py::handle", self.graph.nodes)
        self.assertNotIn("fn:__fixtures__/fake.py::handle", self.graph.nodes)
        self.assertNotIn("mod:dist_bundle.min.js", self.graph.nodes)
        syms = self.graph.inspect_symbol("handle", self.test_dir)
        self.assertEqual([s["file"] for s in syms], ["real.py"])

    def test_canonical_edge_and_node_ordering(self):
        g1 = ArchitectureGraph()
        g1.add_node("mod:b.py", "b.py", "module", "b.py")
        g1.add_node("mod:a.py", "a.py", "module", "a.py")
        g1.add_edge("mod:a.py", "fn:ten", "calls", line=10)
        g1.add_edge("mod:a.py", "fn:two", "calls", line=2)
        g1.add_edge("mod:b.py", "mod:a.py", "imports", line=1)
        g1.canonicalize()

        g2 = ArchitectureGraph()
        g2.add_node("mod:a.py", "a.py", "module", "a.py")
        g2.add_node("mod:b.py", "b.py", "module", "b.py")
        g2.add_edge("mod:b.py", "mod:a.py", "imports", line=1)
        g2.add_edge("mod:a.py", "fn:two", "calls", line=2)
        g2.add_edge("mod:a.py", "fn:ten", "calls", line=10)
        g2.canonicalize()

        self.assertEqual(g1.edges, g2.edges)
        self.assertEqual(list(g1.nodes.keys()), list(g2.nodes.keys()))
        ordered_targets = [e["target"] for e in g1.edges if e["source"] == "mod:a.py"]
        ordered_lines = [canonical_edge_key(e)[3] for e in g1.edges if e["source"] == "mod:a.py"]
        self.assertEqual(ordered_targets, ["fn:ten", "fn:two"])
        self.assertEqual(ordered_lines, [10, 2])
        self.assertLess(
            canonical_edge_key({"source": "a", "relation": "calls", "target": "z", "line": 2}),
            canonical_edge_key({"source": "a", "relation": "calls", "target": "z", "line": 10}),
        )

    def test_detect_stale_files_and_cached_only_explore_banner(self):
        lib_py = self.test_dir / "lib.py"
        app_py = self.test_dir / "app.py"
        lib_py.write_text("def calc_fee(x):\n    return x * 2\n", encoding="utf-8")
        app_py.write_text("from lib import calc_fee\n\ndef run():\n    return calc_fee(5)\n", encoding="utf-8")

        cache_file = self.test_dir / "graph-out" / "graph.json"
        s1 = CodeAstScanner(self.test_dir, self.graph)
        self.assertFalse(s1.scan_or_load_cached(cache_file))

        lib_py.write_text("def calc_fee(x):\n    return x * 3\n", encoding="utf-8")
        st = lib_py.stat()
        os.utime(lib_py, (st.st_atime + 2, st.st_mtime + 2))

        stale = s1.detect_stale_files(cache_file, target_files={"lib.py", "app.py"})
        self.assertEqual(stale["modified"], ["lib.py"])
        self.assertEqual(stale["deleted"], [])
        self.assertEqual(stale["added"], [])

        loop_script = SCRIPTS_DIR / "loop_graph.py"
        res = subprocess.run(
            [sys.executable, str(loop_script), "--root", str(self.test_dir), "--explore", "calc_fee", "--cached-only"],
            capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn("STALE", res.stdout)
        self.assertIn("lib.py", res.stdout)

    def test_explore_unified_single_and_multi_query_flow_and_blast(self):
        (self.test_dir / "lib.py").write_text("def calc_fee(x):\n    return x * 2\n", encoding="utf-8")
        (self.test_dir / "svc.py").write_text(
            "from lib import calc_fee\n\ndef charge(x):\n    return calc_fee(x) + 1\n", encoding="utf-8"
        )
        (self.test_dir / "app.py").write_text(
            "from svc import charge\n\ndef checkout(x):\n    return charge(x)\n", encoding="utf-8"
        )
        (self.test_dir / "test_app.py").write_text(
            "from app import checkout\n\ndef test_checkout():\n    return checkout(10)\n", encoding="utf-8"
        )

        scanner = CodeAstScanner(self.test_dir, self.graph)
        scanner.scan_repository()

        exp = self.graph.explore(["checkout", "calc_fee"], self.test_dir)
        self.assertEqual([it["label"] for it in exp["items"]], ["checkout", "calc_fee"])
        self.assertTrue(any("def calc_fee(x):" in sl["text"] for sl in exp["items"][1]["source_lines"]))
        self.assertTrue(any(u["caller_label"] == "charge" for u in exp["items"][1]["usages"]))
        self.assertIsNotNone(exp["flow_path"])
        path_labels = [s["node"]["label"] for s in exp["flow_path"]]
        self.assertEqual(path_labels, ["checkout", "charge", "calc_fee"])
        self.assertIn("test_app.py", exp["blast_radius"]["impacted_tests"])

        loop_script = SCRIPTS_DIR / "loop_graph.py"
        res = subprocess.run(
            [sys.executable, str(loop_script), "--root", str(self.test_dir), "--explore", "checkout", "calc_fee"],
            capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn("FLOW PATH", res.stdout)
        self.assertIn("BLAST RADIUS", res.stdout)

    def test_adversarial_path_traversal_corrupt_cache_and_empty_cached_explore(self):
        import json

        # 1. Path containment: explore() and detect_stale_files() must not read/flag files outside root_dir
        outside_dir = Path(tempfile.mkdtemp(prefix="graph_outside_"))
        try:
            outside_file = outside_dir / "secret_note.py"
            outside_file.write_text("SECRET = 'DO_NOT_LEAK'\n", encoding="utf-8")
            rel_escape = os.path.relpath(outside_file, self.test_dir)
            g_esc = ArchitectureGraph()
            g_esc.add_node("fn:esc", "esc_fn", "function", rel_escape, start_line=1, end_line=1)
            exp = g_esc.explore(["esc_fn"], self.test_dir)
            self.assertEqual(len(exp["items"]), 1)
            self.assertEqual(exp["items"][0]["source_lines"], [])

            lib_py = self.test_dir / "lib.py"
            lib_py.write_text("def base():\n    return 1\n", encoding="utf-8")
            cache_file = self.test_dir / "graph-out" / "graph.json"
            scanner = CodeAstScanner(self.test_dir, self.graph)
            self.assertFalse(scanner.scan_or_load_cached(cache_file))

            stale_esc = scanner.detect_stale_files(cache_file, target_files={rel_escape, "virtual.bin"})
            self.assertEqual(stale_esc, {"modified": [], "deleted": [], "added": []})

            # 2. Corrupted cache: malformed edge must NOT leave partial nodes in graph
            bad_cache = self.test_dir / "graph-out" / "bad.json"
            bad_cache.write_text(
                json.dumps({
                    "schema_version": "2.0",
                    "nodes": [{"id": "mod:ghost.py", "label": "ghost.py", "type": "module", "file": "ghost.py"}],
                    "edges": [{"source": "mod:ghost.py", "relation": "imports"}],
                }),
                encoding="utf-8",
            )
            g_bad = ArchitectureGraph()
            s_bad = CodeAstScanner(self.test_dir, g_bad)
            self.assertFalse(s_bad.load_cached_only(bad_cache))
            self.assertEqual(g_bad.nodes, {})
            self.assertEqual(g_bad.edges, [])

            # 3. Empty --cached-only --explore result must still emit STALE banner on modified cache
            lib_py.write_text("def base():\n    return 1\n\ndef brand_new_fn():\n    return 7\n", encoding="utf-8")
            st = lib_py.stat()
            os.utime(lib_py, (st.st_atime + 2, st.st_mtime + 2))
            loop_script = SCRIPTS_DIR / "loop_graph.py"
            res = subprocess.run(
                [sys.executable, str(loop_script), "--root", str(self.test_dir), "--explore", "brand_new_fn", "--cached-only"],
                capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
            )
            self.assertEqual(res.returncode, 0)
            self.assertIn("STALE", res.stdout)
            self.assertIn("lib.py", res.stdout)
        finally:
            shutil.rmtree(outside_dir, ignore_errors=True)

    def test_check_layers_enforcement_and_cli(self):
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

        # Legal downward import: app -> core
        (self.test_dir / "core" / "util.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
        (self.test_dir / "app" / "main.py").write_text("from core.util import helper\n", encoding="utf-8")
        g_ok = ArchitectureGraph()
        CodeAstScanner(self.test_dir, g_ok).scan_repository()
        res_ok = g_ok.check_layers(layers_cfg)
        self.assertTrue(res_ok["ok"])
        self.assertEqual(res_ok["violations"], [])
        self.assertEqual(res_ok["cycles"], [])

        loop_script = SCRIPTS_DIR / "loop_graph.py"
        cli_ok = subprocess.run(
            [sys.executable, str(loop_script), "--root", str(self.test_dir), "--check-layers"],
            capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
        )
        self.assertEqual(cli_ok.returncode, 0, cli_ok.stdout + cli_ok.stderr)

        # Illegal upward import + cycle: core -> app -> core
        (self.test_dir / "core" / "util.py").write_text("from app.main import run\ndef helper():\n    return run()\n", encoding="utf-8")
        (self.test_dir / "app" / "main.py").write_text("from core.util import helper\ndef run():\n    return 1\n", encoding="utf-8")
        g_bad = ArchitectureGraph()
        CodeAstScanner(self.test_dir, g_bad).scan_repository()
        res_bad = g_bad.check_layers(layers_cfg)
        self.assertFalse(res_bad["ok"])
        self.assertEqual(len(res_bad["violations"]), 1)
        self.assertEqual(res_bad["violations"][0]["rule"], "INV_ARCH_01")
        self.assertIn("FIX:", res_bad["violations"][0]["message"])
        self.assertTrue(len(res_bad["cycles"]) >= 1)

        # target_files scoping: checking only app/main.py should not report core/util.py upward edge
        res_scoped = g_bad.check_layers(layers_cfg, target_files={"app/main.py"})
        self.assertEqual(res_scoped["violations"], [])
        self.assertTrue(len(res_scoped["cycles"]) >= 1)

        cli_bad = subprocess.run(
            [sys.executable, str(loop_script), "--root", str(self.test_dir), "--check-layers"],
            capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
        )
        self.assertEqual(cli_bad.returncode, 1)
        self.assertIn("INV_ARCH_01", cli_bad.stdout)
        self.assertIn("FIX:", cli_bad.stdout)

        # Unlayered cycle must NOT fail check_layers() (while --cycles still detects it)
        (self.test_dir / "core" / "util.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
        (self.test_dir / "app" / "main.py").write_text("from core.util import helper\n", encoding="utf-8")
        (self.test_dir / "scratch").mkdir(exist_ok=True)
        (self.test_dir / "scratch" / "x.py").write_text("from scratch.y import Y\nX = 1\n", encoding="utf-8")
        (self.test_dir / "scratch" / "y.py").write_text("from scratch.x import X\nY = 1\n", encoding="utf-8")
        g_unlayered = ArchitectureGraph()
        CodeAstScanner(self.test_dir, g_unlayered).scan_repository()
        res_unlayered = g_unlayered.check_layers(layers_cfg)
        self.assertTrue(res_unlayered["ok"], f"Unlayered cycle leaked into check_layers: {res_unlayered}")
        self.assertTrue(len(g_unlayered.find_cycles()) >= 1)


if __name__ == "__main__":
    unittest.main()


