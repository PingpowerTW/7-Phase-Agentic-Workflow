#!/usr/bin/env python3
"""
test_swc_llmcompiler.py — End-to-End Architectural Test Suite
100% Real Assertions. Zero Fake Tests. Zero assert True.
Validates:
1. SWC Extractor End-to-End AST Parsing (classes, arrow functions, calls, batch stdin).
2. AST Guard Deterministic Verification (blocking seams with Exit 1, passing clean code with Exit 0).
3. DAG Runner Topological Parallelism, $k token injection, cycle detection, process tree cleanup, and fail-fast circuit breaker.
"""

import os
import sys
import json
import time
import shutil
import tempfile
import asyncio
import unittest
import graphlib
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from dag_runner import Task, DAGRunner, TaskResult, DAGExecutionError


def is_swc_available() -> bool:
    try:
        res = subprocess.run(["node", "-e", "require('@swc/core')"], capture_output=True, timeout=5)
        return res.returncode == 0
    except Exception:
        return False


HAS_SWC = is_swc_available()


@unittest.skipUnless(HAS_SWC, "@swc/core is not installed in current environment")
class TestSwcExtractor(unittest.TestCase):
    """驗證 swc_extractor.js 是否能精確解析 TypeScript / JavaScript 語法樹"""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="swc_test_")
        self.extractor_js = SCRIPTS_DIR / "swc_extractor.js"

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_single_file_ast_extraction(self):
        """真實執行 node swc_extractor.js，驗證函式、類別方法、Imports 與 Call 呼叫邊之真實抽取"""
        ts_code = """
import { helper } from './utils';
import * as config from 'config';
const dynamicLib = require('legacy-mod');

export class AccountService {
    private balance: number = 0;
    constructor() {
        this.init();
    }
    init() {
        helper();
    }
}

export const computeDiscount = (price: number) => {
    return helper() * price;
};
"""
        ts_file = Path(self.test_dir) / "account.ts"
        ts_file.write_text(ts_code, encoding="utf-8")

        cmd = ["node", str(self.extractor_js), str(ts_file)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, f"swc_extractor.js 執行失敗: {proc.stderr}")

        data = json.loads(proc.stdout)
        self.assertIsNone(data.get("error"))

        # 驗證 definitions
        defs_map = {d["name"]: d["type"] for d in data.get("definitions", [])}
        self.assertEqual(defs_map.get("AccountService"), "class")
        self.assertEqual(defs_map.get("AccountService.init"), "method")
        self.assertEqual(defs_map.get("computeDiscount"), "function")

        # 驗證 imports
        sources = [imp["source"] for imp in data.get("imports", [])]
        self.assertIn("./utils", sources)
        self.assertIn("config", sources)
        self.assertIn("legacy-mod", sources)

        # 驗證 calls
        calls = [c["callee"] for c in data.get("calls", [])]
        self.assertIn("helper", calls)

    def test_batch_mode_stdin(self):
        """真實執行 --batch 模式，驗證多檔案批次解析與 JSON 結構合約"""
        f1 = Path(self.test_dir) / "module1.js"
        f1.write_text("export function doWork() { return 42; }", encoding="utf-8")

        f2 = Path(self.test_dir) / "module2.js"
        f2.write_text("export const runPipeline = () => true;", encoding="utf-8")

        cmd = ["node", str(self.extractor_js), "--batch"]
        proc = subprocess.run(
            cmd,
            input=json.dumps([str(f1), str(f2)]),
            capture_output=True,
            text=True,
            encoding="utf-8"
        )
        self.assertEqual(proc.returncode, 0, f"Batch extractor 執行失敗: {proc.stderr}")

        results = json.loads(proc.stdout)
        self.assertEqual(len(results), 2)
        names = [d["name"] for r in results for d in r.get("definitions", [])]
        self.assertIn("doWork", names)
        self.assertIn("runPipeline", names)


@unittest.skipUnless(HAS_SWC, "@swc/core is not installed in current environment")
class TestAstGuard(unittest.TestCase):
    """驗證 ast_guard.js 門禁：真實阻斷生產接縫 (Exit 1) 與放行合規代碼 (Exit 0)"""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="guard_test_")
        self.guard_js = SCRIPTS_DIR / "ast_guard.js"

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_block_exported_mock_function(self):
        """真實執行 ast_guard.js：生產檔案 export mock 函式必須回傳 Exit 1 (BLOCK)"""
        bad_code = """
export function processOrder(orderId) {
    return { id: orderId, status: 'processed' };
}

// 違規：在生產代碼 export mock 後門
export function mockSetOrderStatus(status) {
    globalStatus = status;
}
"""
        bad_file = Path(self.test_dir) / "order_service.js"
        bad_file.write_text(bad_code, encoding="utf-8")

        proc = subprocess.run(["node", str(self.guard_js), str(bad_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("INV_VERIFY_03", proc.stderr + proc.stdout)

    def test_block_parameter_mock_seam(self):
        """真實執行 ast_guard.js：生產函式帶有 mock 參數必須回傳 Exit 1 (BLOCK)"""
        bad_param_code = """
export function fetchUser(userId, mock = false) {
    if (mock) return { id: userId, name: 'Fake' };
    return realDb.find(userId);
}
"""
        bad_file = Path(self.test_dir) / "user_repo.js"
        bad_file.write_text(bad_param_code, encoding="utf-8")

        proc = subprocess.run(["node", str(self.guard_js), str(bad_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("No Production Seams", proc.stderr + proc.stdout)

    def test_pass_clean_production_code(self):
        """真實執行 ast_guard.js：合規生產代碼必須通過門禁 (Exit 0)"""
        clean_code = """
export class Ledger {
    record(entry) {
        return { recorded: true, id: entry.id };
    }
}
export function formatAmount(val) {
    return val.toFixed(2);
}
"""
        clean_file = Path(self.test_dir) / "ledger.js"
        clean_file.write_text(clean_code, encoding="utf-8")

        proc = subprocess.run(["node", str(self.guard_js), str(clean_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, f"合規代碼被誤判攔截: {proc.stderr}")

    def test_block_empty_test_body(self):
        """真實執行 ast_guard.js：測試檔案含有空 test block 必須回傳 Exit 1 (BLOCK)"""
        junk_test = """
describe('Math Suite', () => {
    test('should add numbers', () => {
    });
});
"""
        test_file = Path(self.test_dir) / "math.test.js"
        test_file.write_text(junk_test, encoding="utf-8")

        proc = subprocess.run(["node", str(self.guard_js), str(test_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("INV_VERIFY_02", proc.stderr + proc.stdout)

    def test_block_test_todo(self):
        """真實執行 ast_guard.js：測試檔案含有 it.todo 佔位符必須回傳 Exit 1 (BLOCK)"""
        todo_test = """
describe('API Suite', () => {
    it.todo('should handle timeout');
});
"""
        test_file = Path(self.test_dir) / "api.spec.js"
        test_file.write_text(todo_test, encoding="utf-8")

        proc = subprocess.run(["node", str(self.guard_js), str(test_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("INV_VERIFY_02", proc.stderr + proc.stdout)

    def test_ime_safe_enter_submit_guard(self):
        """真實執行 ast_guard.js：攔截未防範 CJK IME 選字誤送出的 Enter handler (INV_WEB_01)"""
        unsafe_tsx = """
export function ChatInput({ onSend }: { onSend: () => void }) {
    return (
        <textarea
            onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    onSend();
                }
            }}
        />
    );
}
"""
        unsafe_file = Path(self.test_dir) / "chat_unsafe.tsx"
        unsafe_file.write_text(unsafe_tsx, encoding="utf-8")
        proc_bad = subprocess.run(["node", str(self.guard_js), str(unsafe_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_bad.returncode, 1)
        self.assertIn("INV_WEB_01", proc_bad.stderr + proc_bad.stdout)

        safe_tsx = """
export function ChatInput({ onSend }: { onSend: () => void }) {
    return (
        <textarea
            onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    onSend();
                }
            }}
        />
    );
}
"""
        safe_file = Path(self.test_dir) / "chat_safe.tsx"
        safe_file.write_text(safe_tsx, encoding="utf-8")
        proc_safe = subprocess.run(["node", str(self.guard_js), str(safe_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_safe.returncode, 0, proc_safe.stderr + proc_safe.stdout)

        modifier_tsx = """
export function ChatInput({ onSend }: { onSend: () => void }) {
    return (
        <textarea
            onKeyDown={(e) => {
                if (e.key === 'Enter' && e.ctrlKey) {
                    e.preventDefault();
                    onSend();
                }
            }}
        />
    );
}
"""
        mod_file = Path(self.test_dir) / "chat_modifier.tsx"
        mod_file.write_text(modifier_tsx, encoding="utf-8")
        proc_mod = subprocess.run(["node", str(self.guard_js), str(mod_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_mod.returncode, 0, proc_mod.stderr + proc_mod.stdout)

        # Adversarial Case A: Decoy width={229} and distant ArrowDown (>15 lines away) must NOT bypass INV_WEB_01
        decoy_tsx = """
export function ComboPanel({ onSend }: { onSend: () => void }) {
    const icon = <svg width={229} height={24} />;
    const handleMenu = (e: KeyboardEvent) => {
        if (e.key === 'ArrowDown') return;
    };
    // spacer lines to separate distant widget navigation from textarea
    const a = 1;
    const b = 2;
    const c = 3;
    const d = 4;
    const e = 5;
    const f = 6;
    const g = 7;
    const h = 8;
    const i = 9;
    const j = 10;
    const k = 11;
    const l = 12;
    const m = 13;
    return (
        <div>
            {icon}
            <textarea
                onKeyDown={(ev) => {
                    if (ev.key === 'Enter') onSend();
                }}
            />
        </div>
    );
}
"""
        decoy_file = Path(self.test_dir) / "chat_decoy.tsx"
        decoy_file.write_text(decoy_tsx, encoding="utf-8")
        proc_decoy = subprocess.run(["node", str(self.guard_js), str(decoy_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_decoy.returncode, 1)
        self.assertIn("INV_WEB_01", proc_decoy.stderr + proc_decoy.stdout)

        # Adversarial Case B: Comment-only mention must pass
        comment_tsx = """
// Do not write: onKeyDown={(e) => { if (e.key === 'Enter') onSend(); }}
export const note = 'ok';
"""
        comment_file = Path(self.test_dir) / "chat_comment.tsx"
        comment_file.write_text(comment_tsx, encoding="utf-8")
        proc_comment = subprocess.run(["node", str(self.guard_js), str(comment_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_comment.returncode, 0, proc_comment.stderr + proc_comment.stdout)

    def test_no_false_positives_on_strings_or_block_comments_and_catches_real_any(self):
        """ast_guard.js 不應誤報字串與區塊註解中的 any/TODO，但必攔截真實 TsKeywordType any 與註解 TODO"""
        safe_ts = (
            'export const msg = "treat as any value";\n'
            'export const label = "TODO: fill in later";\n'
            '/* x: any */\n'
            'export const count: number = 1;\n'
        )
        safe_file = Path(self.test_dir) / "safe_literals.ts"
        safe_file.write_text(safe_ts, encoding="utf-8")
        proc_ok = subprocess.run(["node", str(self.guard_js), str(safe_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr + proc_ok.stdout)

        bad_ts = 'export const x: any = 1;\n// TODO: implement later\n'
        bad_file = Path(self.test_dir) / "bad_types.ts"
        bad_file.write_text(bad_ts, encoding="utf-8")
        proc_bad = subprocess.run(["node", str(self.guard_js), str(bad_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_bad.returncode, 1)
        out = proc_bad.stderr + proc_bad.stdout
        self.assertIn("INV_TS_01", out)
        self.assertIn("INV_VERIFY_02", out)

        regex_quote_ts = "const re = /'/g;\n// TODO: caught\nexport const x = 'ok';\n"
        regex_file = Path(self.test_dir) / "regex_quote.ts"
        regex_file.write_text(regex_quote_ts, encoding="utf-8")
        proc_rq = subprocess.run(["node", str(self.guard_js), str(regex_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_rq.returncode, 1)
        self.assertIn("INV_VERIFY_02", proc_rq.stderr + proc_rq.stdout)

    def test_block_no_assertion_probe_and_tautology_and_allow_valid_describe(self):
        """真實執行 ast_guard.js：阻斷無斷言探針與恆真字面值斷言，放行合法 describe+it，並附 FIX: 指引"""
        probe_file = Path(self.test_dir) / "probe.test.js"
        probe_file.write_text("test('probe', () => { const x = 1 + 1; });\n", encoding="utf-8")
        proc_probe = subprocess.run(["node", str(self.guard_js), str(probe_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_probe.returncode, 1)
        out_probe = proc_probe.stderr + proc_probe.stdout
        self.assertIn("INV_VERIFY_02", out_probe)
        self.assertIn("FIX:", out_probe)

        taut_expect = Path(self.test_dir) / "taut_expect.test.js"
        taut_expect.write_text("test('taut', () => { expect(true).toBe(true); });\n", encoding="utf-8")
        proc_te = subprocess.run(["node", str(self.guard_js), str(taut_expect)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_te.returncode, 1)
        out_te = proc_te.stderr + proc_te.stdout
        self.assertIn("INV_VERIFY_02", out_te)
        self.assertIn("FIX:", out_te)

        taut_assert = Path(self.test_dir) / "taut_assert.test.js"
        taut_assert.write_text("test('taut2', () => { assert.strictEqual(1, 1); });\n", encoding="utf-8")
        proc_ta = subprocess.run(["node", str(self.guard_js), str(taut_assert)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_ta.returncode, 1)
        out_ta = proc_ta.stderr + proc_ta.stdout
        self.assertIn("INV_VERIFY_02", out_ta)
        self.assertIn("FIX:", out_ta)

        valid_file = Path(self.test_dir) / "valid.spec.js"
        valid_file.write_text(
            "describe('suite', () => { it('real', () => { expect(compute()).toBe(42); }); });\n",
            encoding="utf-8",
        )
        proc_ok = subprocess.run(["node", str(self.guard_js), str(valid_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr + proc_ok.stdout)

        seam_file = Path(self.test_dir) / "seam.ts"
        seam_file.write_text("export function mockHelper() { return 1; }\n", encoding="utf-8")
        proc_seam = subprocess.run(["node", str(self.guard_js), str(seam_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_seam.returncode, 1)
        out_seam = proc_seam.stderr + proc_seam.stdout
        self.assertIn("INV_VERIFY_03", out_seam)
        self.assertIn("FIX:", out_seam)

        neg_file = Path(self.test_dir) / "taut_neg.test.js"
        neg_file.write_text("test('neg', () => { expect(-1).toBe(-1); });\n", encoding="utf-8")
        proc_neg = subprocess.run(["node", str(self.guard_js), str(neg_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_neg.returncode, 1)
        self.assertIn("INV_VERIFY_02", proc_neg.stderr + proc_neg.stdout)

        self_file = Path(self.test_dir) / "taut_self.test.js"
        self_file.write_text("test('self', () => { const x = compute(); expect(x).toBe(x); });\n", encoding="utf-8")
        proc_self = subprocess.run(["node", str(self.guard_js), str(self_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_self.returncode, 1)
        self.assertIn("INV_VERIFY_02", proc_self.stderr + proc_self.stdout)

        nan_file = Path(self.test_dir) / "nan_ok.test.js"
        nan_file.write_text("test('nan', () => { expect(NaN).toBe(NaN); });\n", encoding="utf-8")
        proc_nan = subprocess.run(["node", str(self.guard_js), str(nan_file)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc_nan.returncode, 0, proc_nan.stderr + proc_nan.stdout)


class TestDagRunner(unittest.TestCase):
    """驗證 dag_runner.py 純標準庫無 Shell 並行拓撲執行器"""

    def test_topological_execution_and_token_replacement(self):
        """測試 1: 參數化 exec 拓撲排程與 $k Token 代換"""
        tasks = [
            Task(id="step_a", cmd=[sys.executable, "-c", "import sys; sys.stdout.write('Hello')"]),
            Task(id="step_b", cmd=[sys.executable, "-c", "import sys; sys.stdout.write('World')"]),
            Task(id="step_merge", cmd=[sys.executable, "-c", "import sys; sys.stdout.write(f'{sys.argv[1]} {sys.argv[2]}!')", "$step_a", "$step_b"], deps=["step_a", "step_b"])
        ]

        runner = DAGRunner(tasks)
        results = asyncio.run(runner.run())

        self.assertEqual(len(results), 3)
        self.assertEqual(results["step_a"].output, "Hello")
        self.assertEqual(results["step_b"].output, "World")
        self.assertEqual(results["step_merge"].output, "Hello World!")

    def test_concurrency_speedup(self):
        """測試 2: 驗證無依賴任務確實並行調度 (所有任務在最早結束前皆已啟動重疊執行)"""
        start_times = []
        end_times = []

        async def sleep_coro(delay):
            start_times.append(time.perf_counter())
            await asyncio.sleep(delay)
            end_times.append(time.perf_counter())
            return "ok"

        tasks = [
            Task(id="t1", action=lambda r: sleep_coro(0.1)),
            Task(id="t2", action=lambda r: sleep_coro(0.1)),
            Task(id="t3", action=lambda r: sleep_coro(0.1)),
        ]

        t0 = time.perf_counter()
        results = asyncio.run(DAGRunner(tasks).run())
        elapsed = time.perf_counter() - t0

        self.assertEqual(len(results), 3)
        self.assertEqual(len(start_times), 3)
        self.assertEqual(len(end_times), 3)
        # 嚴密重疊驗證：最晚啟動的任務必須早於最早結束的任務，證明非循序阻塞
        self.assertLess(max(start_times), min(end_times), "任務並非並行調度 (存在循序阻塞)")
        self.assertLess(elapsed, 0.8, f"並行調度異常超時: {elapsed:.2f}s")

    def test_cycle_error_detection(self):
        """測試 3: 驗證環狀依賴會被明確捕捉為 graphlib.CycleError"""
        cyclic_tasks = [
            Task(id="node_1", cmd=[sys.executable, "-c", "print(1)"], deps=["node_2"]),
            Task(id="node_2", cmd=[sys.executable, "-c", "print(2)"], deps=["node_1"])
        ]
        with self.assertRaises(graphlib.CycleError):
            asyncio.run(DAGRunner(cyclic_tasks).run())

    def test_empty_dag_and_dangling_dependency(self):
        """測試 4: 驗證空 DAG 與懸空依賴邊界防護"""
        empty_res = asyncio.run(DAGRunner([]).run()
        )
        self.assertEqual(empty_res, {})

        dangling_tasks = [
            Task(id="t1", cmd=[sys.executable, "-c", "print(1)"], deps=["ghost_task"])
        ]
        with self.assertRaises(ValueError):
            asyncio.run(DAGRunner(dangling_tasks).run())

    def test_fail_fast_circuit_breaker(self):
        """測試 5: 驗證任務失敗時觸發硬熔斷，下游任務不被執行"""
        tasks = [
            Task(id="step_fail", cmd=[sys.executable, "-c", "import sys; sys.exit(1)"]),
            Task(id="step_unreachable", cmd=[sys.executable, "-c", "print('unreachable')"], deps=["step_fail"])
        ]

        runner = DAGRunner(tasks)
        with self.assertRaises(DAGExecutionError):
            asyncio.run(runner.run())

        self.assertIn("step_fail", runner.results)
        self.assertEqual(runner.results["step_fail"].status, "FAILED")
        self.assertNotIn("step_unreachable", runner.results)

    def test_zombie_process_cleanup_on_timeout(self):
        """測試 6: 驗證單任務逾時觸發程序樹安全回收，無殘留程序"""
        long_sleep_script = "import time; time.sleep(30)"
        task = Task(id="sleepy", cmd=[sys.executable, "-c", long_sleep_script], timeout=0.2)

        runner = DAGRunner([task])
        t0 = time.perf_counter()
        with self.assertRaises(DAGExecutionError):
            asyncio.run(runner.run())
        elapsed = time.perf_counter() - t0

        self.assertLess(elapsed, 5.0, "程序逾時回收耗時過長，可能存在死鎖")
        self.assertEqual(runner.results["sleepy"].status, "TIMEOUT")

    def test_global_timeout_enforced_mid_task_and_quoted_string_cmd(self):
        """驗證 global_timeout 在長任務執行途中即刻熔斷，且字串命令能正確解開外層引號"""
        async def slow_action(_):
            await asyncio.sleep(5.0)
            return "late"

        runner = DAGRunner([Task(id="slow", action=slow_action, timeout=10.0)], global_timeout=0.25)
        t0 = time.perf_counter()
        with self.assertRaises(TimeoutError):
            asyncio.run(runner.run())
        self.assertLess(time.perf_counter() - t0, 2.0)

        cmd_task = Task(id="echo", cmd=f'"{sys.executable}" -c "import sys; sys.stdout.write(\'ok\')"')
        res = asyncio.run(DAGRunner([cmd_task]).run())
        self.assertEqual(res["echo"].status, "SUCCESS")
        self.assertEqual(res["echo"].output, "ok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
