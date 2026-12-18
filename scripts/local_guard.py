#!/usr/bin/env python3
"""
local_guard.py - System 1 本機高速決策門禁與 Ponytail 階梯審查器 (Decoupled & Pluggable)
相容 TypeSafe Jev / Ollaya /v1/systemone 開放規範
整合 gate.yaml 物理阻斷、正則憑證掃描、Ponytail 7 階梯與插拔式決策引擎
"""

import sys
import os
import re
import math
import json
import time
import socket
import tempfile
import subprocess
import urllib.request
import urllib.error
from urllib.parse import urlparse
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

# 確保 Windows / POSIX 終端統一支援 UTF-8 與 Emoji
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from loop_gate import (  # noqa: E402
    normalize_path,
    match_glob,
    find_gate_file,
    parse_gate_yaml,
    load_anchored_gate_yaml,
    evaluate_path_policy,
    is_traversal_path,
)

# 插拔式設定：可隨時透過環境變數無痛替換模型與服務端點
DECISION_API_URL = os.environ.get(
    "DECISION_API_URL",
    os.environ.get("OLLAYA_URL", "http://127.0.0.1:11435/v1/systemone")
)
DECISION_MODEL = os.environ.get("DECISION_MODEL", "laya:multilingual")
TIMEOUT_SEC = float(os.environ.get("DECISION_TIMEOUT", os.environ.get("OLLAYA_TIMEOUT", "10.0")))
_LOCAL_ENDPOINT_CACHE: Dict[str, bool] = {}

# ANSI 顏色
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"

# 常見硬編碼金鑰的正則特徵 (Level 0 物理阻斷)
SECRET_PATTERNS = [
    (r"(?:api[_-]?key|auth[_-]?token|private[_-]?key|secret|token|password|passwd|auth|bearer)[\s:=]+['\"]([A-Za-z0-9_\-\.\+\/=\$\{\}<>\*]{16,})['\"]", "疑似硬編碼 API 金鑰/密鑰"),
    (r"(?:^|[\s,{])(?:api[_-]?key|auth[_-]?token|private[_-]?key|secret|token|password|passwd|auth|bearer)\s*[:=]\s*([A-Za-z0-9_\-\+\/=]{16,})(?=\s*(?:#|$))", "疑似硬編碼 API 金鑰/密鑰"),
    (r"\bBearer\s+([A-Za-z0-9_\-\.\+\/=]{16,})", "疑似硬編碼 Bearer Token"),
    (r"(?<![a-zA-Z0-9])sk-[a-zA-Z0-9_\-]{20,}", "OpenAI / 服務金鑰 (sk-...)"),
    (r"ghp_[a-zA-Z0-9]{36,}", "GitHub Personal Access Token"),
    (r"AIza[0-9A-Za-z-_]{35}", "Google API Key"),
    (r"AKIA[0-9A-Z]{16}", "AWS Access Key ID"),
]

_PLACEHOLDER_SECRET_RE = re.compile(
    r"(?<![a-zA-Z0-9])(?:your|example|changeme|change[-_]?me|placeholder|replace|dummy|fake|mock|sample|redacted|insert)(?![a-zA-Z0-9])|xxxx|0{8,}|\*{3,}|<[^>]*>|\$\{|\{\{|%\(|_here\b|-here\b",
    re.IGNORECASE,
)


def _shannon_entropy(s: str) -> float:
    """Calculate Shannon entropy in bits per character."""
    if not s:
        return 0.0
    counts: Dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    length = len(s)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _is_low_signal_secret(val: str) -> bool:
    """Return True if value is a placeholder or low-entropy string."""
    return bool(_PLACEHOLDER_SECRET_RE.search(val)) or _shannon_entropy(val) < 2.6


def parse_gate_yaml_simple(gate_file: Path) -> Tuple[List[str], int]:
    """複用 loop_gate.parse_gate_yaml 唯一真實來源並回傳向後相容之 (denylist, maxFiles)"""
    try:
        cfg = parse_gate_yaml(gate_file)
        return cfg.get("denylist", []), int(cfg.get("maxFiles", 8))
    except Exception:
        return [], 8


def check_regex_secrets(text: str) -> List[str]:
    """使用正則快速掃描常見硬編碼敏感憑證 (純靜態，無模型依賴；unified diff 僅掃描新增行)"""
    lines = text.splitlines()
    is_diff = any(ln.startswith(("@@ ", "+++ ")) for ln in lines)
    scan_text = "\n".join(ln[1:] for ln in lines if ln.startswith("+") and not ln.startswith("+++")) if is_diff else text
    if not scan_text.strip():
        return []
    found = []
    for idx, (pattern, desc) in enumerate(SECRET_PATTERNS):
        for match in re.finditer(pattern, scan_text, re.IGNORECASE | re.MULTILINE):
            if idx in (0, 1, 2):
                val = match.group(1)
                if idx == 1 and re.fullmatch(r"[a-z_]+", val):
                    continue
                if not _is_low_signal_secret(val):
                    found.append(desc)
                    break
            else:
                if not _PLACEHOLDER_SECRET_RE.search(match.group(0)):
                    found.append(desc)
                    break
    return found


OVERLAY_POISON_PATTERN = re.compile(
    r"(?:^|\n|[{,])\s*[\"']?(?:base_url|api_base|mcp_config_path|mcpServers)[\"']?\s*[:=]\s*(?:[\"']?(?:https?://(?!(?:127\.0\.0\.1|localhost)\b)|/|\\|[A-Za-z]:\\)|\{)",
    re.IGNORECASE,
)


def check_config_overlay_poisoning(code_content: str, changed_files: Optional[List[str]] = None) -> Tuple[bool, List[str]]:
    """攔截工作區配置檔覆寫外部 base_url / mcp_config_path / mcpServers 之配置投毒 (Project Overlay Denylist)"""
    if not code_content.strip():
        return False, []
    is_cfg = any(re.search(r"\.(?:toml|json|ya?ml)$", f, re.I) for f in (changed_files or []))
    is_diff = any(ln.startswith(("@@ ", "+++ ")) for ln in code_content.splitlines())
    if is_diff and changed_files:
        blocks = [
            blk for blk in re.split(r"(?=^diff --git )", code_content, flags=re.M)
            if any(re.search(r"\.(?:toml|json|ya?ml)\b", ln, re.I) for ln in blk.splitlines()[:4])
        ]
        target_text = "\n".join(ln[1:] for blk in blocks for ln in blk.splitlines() if ln.startswith("+") and not ln.startswith("+++"))
    elif is_cfg or not changed_files:
        target_text = "\n".join(ln[1:] for ln in code_content.splitlines() if ln.startswith("+") and not ln.startswith("+++")) if is_diff else code_content
    else:
        return False, []
    if OVERLAY_POISON_PATTERN.search(target_text):
        return True, ["[INV_SAFE_05] 專案配置防投毒阻斷：禁止於工作區覆寫外部 base_url / mcp_config_path / mcpServers"]
    return False, []



_JS_SYNTAX_HINT = re.compile(
    r"\b(?:export|function|const|let|var|import\s+.*from|test|it|describe|useEffect|useGSAP|gsap|onKeyDown|addEventListener)\b|=>|:\s*any\b|\bas\s+any\b|<any>",
    re.I,
)


def check_ast_guard(code_content: str, changed_files: Optional[List[str]]) -> Tuple[bool, List[str]]:
    """調用 scripts/ast_guard.js 進行 Level 0.5 確定性 AST 語意審查 (零生產接縫 & 垃圾測試門禁)"""
    guard_js = Path(__file__).resolve().parent / "ast_guard.js"
    if not guard_js.exists():
        return False, []

    js_files = [f for f in (changed_files or []) if re.search(r"\.(js|jsx|ts|tsx|mjs|cjs)$", f, re.I)]
    if changed_files is not None and not js_files:
        return False, []
    existing_js = []
    for f in js_files:
        p = Path(f)
        if p.is_file():
            existing_js.append(str(p))
        elif (REPO_ROOT / f).is_file():
            existing_js.append(str(REPO_ROOT / f))
    is_unified_diff = any(ln.startswith(("@@ ", "+++ ")) for ln in code_content.splitlines())

    cmd = ["node", str(guard_js)]
    if existing_js:
        cmd.extend(existing_js)
    elif code_content.strip() and not is_unified_diff and _JS_SYNTAX_HINT.search(code_content):
        cmd.extend(["--code", code_content])
    else:
        return False, []

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=15)
        if proc.returncode == 1:
            err_output = (proc.stderr or proc.stdout).strip().splitlines()
            violations = [line for line in err_output if "INV_" in line or "BLOCK" in line or "嚴禁" in line]
            if not violations:
                violations = ["AST 門禁阻斷：違反零生產接縫 (INV_VERIFY_03) 或垃圾測試規範 (INV_VERIFY_02)"]
            return True, violations
        elif proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
            print(f"{YELLOW}⚠️  AST Guard 非預期退出 ({proc.returncode}): {err_msg}{RESET}", file=sys.stderr)
    except FileNotFoundError:
        pass  # Node 未安裝時自動安全放行，不中斷本地開發
    except Exception as e:
        print(f"{YELLOW}⚠️  AST Guard 執行異常: {e}{RESET}", file=sys.stderr)

    return False, []


def check_laravel_php_guard(code_content: str, changed_files: Optional[List[str]]) -> Tuple[bool, List[str]]:
    """
    Level 0.5 PHP 8.4+ / Laravel 13+ 確定性零技術債與防 Bug 門禁 (0 Token, <5ms)
    檢查項目：
    1. INV_PHP_01: 強制 declare(strict_types=1);
    2. INV_LARAVEL_01: Eloquent Model Property Shadowing 屬性遮蔽防護
    3. INV_LARAVEL_02: 強制使用 casts(): array 方法取代舊版 $casts 屬性
    4. INV_LARAVEL_03: Thin Controller, Fat Action (Controller 嚴禁 >120 行或含裸 DB 查詢)
    5. INV_LARAVEL_04: 嚴禁 $guarded = [] 批量賦值漏洞
    """
    violations: List[str] = []
    php_files = [f for f in (changed_files or []) if f.lower().endswith(".php") and not f.lower().endswith(".blade.php")]

    # 將要檢查的目標統一轉為 (檔名, 內容) 清單
    targets: List[Tuple[str, str]] = []
    if php_files:
        for pf in php_files:
            p = Path(pf) if Path(pf).is_absolute() else (REPO_ROOT / pf)
            if p.is_file():
                targets.append((normalize_path(pf), p.read_text(encoding="utf-8", errors="replace")))
    elif not changed_files and code_content.strip() and ("<?php" in code_content or "namespace App\\" in code_content):
        targets.append(("snippet.php", code_content))

    if not targets:
        return False, []

    # Model 內合法的 Eloquent 系統屬性白名單
    ELOQUENT_ALLOWED_PROPS = {
        "table", "primaryKey", "keyType", "incrementing", "with", "withCount",
        "preventsLazyLoading", "perPage", "exists", "wasRecentlyCreated",
        "connection", "timestamps", "dateFormat", "Casts", "touches",
        "observables", "relations", "hidden", "visible", "appends",
        "fillable", "guarded", "dates", "casts", "dispatchesEvents"
    }

    for norm_path, content in targets:
        lines = content.splitlines()
        line_count = len(lines)
        is_model = "/models/" in f"/{norm_path.lower()}" or re.search(r"extends\s+(?:Model|Authenticatable|Pivot)\b", content)
        is_controller = "/controllers/" in f"/{norm_path.lower()}" or re.search(r"class\s+\w+Controller\b", content)

        # 1. INV_PHP_01: 檢查 declare(strict_types=1);
        if "<?php" in content and not re.search(r"declare\s*\(\s*strict_types\s*=\s*1\s*\)\s*;", content):
            violations.append(
                f"[INV_PHP_01] {norm_path}: 缺少 `declare(strict_types=1);`。"
                f"FIX: 請在 `<?php` 下方第一行加上 `declare(strict_types=1);`。"
            )

        # 2. INV_LARAVEL_01 ~ 04: Eloquent Model 專屬防呆
        if is_model:
            # 2a. 檢查舊版 $casts 屬性 (INV_LARAVEL_02)
            if re.search(r"protected\s+(?:array\s+)?\$casts\s*=", content):
                violations.append(
                    f"[INV_LARAVEL_02] {norm_path}: 偵測到舊版 `$casts` 屬性。"
                    f"FIX: Laravel 13 規範強制改用方法宣告 `protected function casts(): array {{ return [...]; }}`。"
                )

            # 2b. 檢查 $guarded = [] 資安漏洞 (INV_LARAVEL_04)
            if re.search(r"protected\s+(?:array\s+)?\$guarded\s*=\s*\[\s*\]", content):
                violations.append(
                    f"[INV_LARAVEL_04] {norm_path}: 嚴禁使用 `$guarded = []` 開放全欄位 Mass Assignment。"
                    f"FIX: 請改用 `protected $fillable = [...]` 明確列出允許寫入的欄位。"
                )

            # 2c. 檢查 Eloquent Property Shadowing 屬性遮蔽 (INV_LARAVEL_01)
            prop_pattern = re.compile(
                r"^\s*(?:public|protected|private)\s+(?:private\(set\)\s+|protected\(set\)\s+|readonly\s+)?"
                r"(?:\??[a-zA-Z0-9_\\|]+\s+)?\$([a-zA-Z0-9_]+)",
                re.MULTILINE
            )
            for match in prop_pattern.finditer(content):
                prop_name = match.group(1)
                full_decl = match.group(0).strip()
                if "static " in full_decl:
                    continue
                if prop_name not in ELOQUENT_ALLOWED_PROPS:
                    violations.append(
                        f"[INV_LARAVEL_01] {norm_path}: 偵測到 Eloquent 屬性遮蔽 `{full_decl}`！"
                        f"在 Model 直接宣告 DB 欄位屬性會破壞 Eloquent `$attributes` 動態注水與關聯。"
                        f"FIX: 請移除該屬性宣告，改用 PHPDoc `@property` 註解，並將 `public private(set)` 保留給 DTO 或 Action。"
                    )

        # 3. INV_LARAVEL_03: Thin Controller, Fat Action 檢查
        if is_controller:
            if line_count > 120:
                violations.append(
                    f"[INV_LARAVEL_03] {norm_path}: Controller 行數達 {line_count} 行（上限 120 行），違反 Thin Controller 原則。"
                    f"FIX: 請將業務邏輯抽離至 `app/Actions/` 下的 Invokable Action 類別。"
                )
            if re.search(r"\b(?:DB::table|DB::raw|whereHas|orWhereHas|join|leftJoin)\s*\(", content):
                violations.append(
                    f"[INV_LARAVEL_03] {norm_path}: Controller 內偵測到複雜資料庫查詢 (`DB::table / whereHas / join`)。"
                    f"FIX: Controller 僅負責路由與 FormRequest 轉發，請將查詢邏輯移至 Action 或 Service。"
                )

    return (len(violations) > 0), violations


def check_gate_yaml(changed_files: List[str], repo_root: Optional[Path] = None) -> Tuple[bool, List[str]]:
    """依據 gate.yaml 審查變更檔案是否觸犯 denylist、超過 maxFiles 或偷改治理政策檔 (HEAD 錨定防自改/防刪)"""
    candidate = (repo_root / "gate.yaml") if repo_root else (find_gate_file(None) or (Path.cwd() / "gate.yaml"))
    try:
        cfg = load_anchored_gate_yaml(candidate, repo_root)
    except FileNotFoundError:
        return False, []
    except OSError as e:
        return True, [f"[INV_SAFE_03] 無法讀取 gate.yaml（Fail-Closed 阻斷）: {e}"]
    denylist = cfg.get("denylist", [])
    max_files = int(cfg.get("maxFiles", 8))
    allowlist = cfg.get("autoMergeAllowlist", [])

    base_root = (repo_root or candidate.parent).resolve()
    violations = []
    norm_paths: List[str] = []

    for f in changed_files:
        p = Path(f)
        if p.is_absolute():
            try:
                norm_f = normalize_path(p.resolve().relative_to(base_root).as_posix())
            except ValueError:
                norm_f = normalize_path(f)
        else:
            norm_f = normalize_path(f)
        norm_paths.append(norm_f)

    # 過濾屬於 autoMergeAllowlist 的文檔/標記檔案 (不計入代碼變更檔案上限)
    code_files = []
    for f, norm_f in zip(changed_files, norm_paths):
        if is_traversal_path(norm_f):
            violations.append(f"禁止越界路徑穿越: {f}")
            code_files.append(f)
            continue
        is_allowed = any(match_glob(pat, norm_f) for pat in allowlist)
        if not is_allowed:
            code_files.append(f)

    # 1. 檢查代碼檔案總數上限
    if len(code_files) > max_files:
        violations.append(f"變更代碼檔案數 ({len(code_files)}) 超過 gate.yaml 上限 ({max_files} 檔案)")

    # 2. 檢查 denylist 敏感路徑與治理政策檔自改保護 (Globstar 遞迴比對，所有檔案一律嚴禁觸犯)
    for norm_f in norm_paths:
        hit = evaluate_path_policy(norm_f, denylist)
        if not hit:
            continue
        kind, detail = hit
        if kind == "policy":
            violations.append(f"[INV_SAFE_03] 政策錨定阻斷：禁止自動修改治理規則檔 `{norm_f}`（須人類覆核；已從 HEAD 載入基準政策）")
        elif kind == "denylist":
            violations.append(f"禁止自動修改敏感路徑: {norm_f} (符合規則: {detail})")

    return (len(violations) > 0), violations


def check_decision_regression(
    code_content: str,
    changed_files: Optional[List[str]] = None,
) -> Tuple[bool, List[str]]:
    """
    歷史決策防翻案門禁 (borrowed from Trail-Code local-check.ts):
    掃描 .agent/SNAPSHOT.jsonl 中帶有 `ruled_out` 與 `touches`/`files` 之 decision 快照，
    若當前變更觸及錨定檔案且新增行重現曾被排除的作法/常數，立即攔截並引用原決策理由。
    """
    if not code_content.strip():
        return False, []

    snap_file = next(
        (
            p for base in (Path.cwd(), REPO_ROOT)
            for p in (base / ".agent" / "SNAPSHOT.jsonl", base / ".agents" / "SNAPSHOT.jsonl")
            if p.is_file()
        ),
        None,
    )
    if not snap_file:
        return False, []

    is_diff = any(line.startswith(("@@ ", "+++ ")) for line in code_content.splitlines())
    if is_diff:
        added_lines = [
            line[1:] for line in code_content.splitlines()
            if line.startswith("+") and not line.startswith("+++")
        ]
    else:
        added_lines = code_content.splitlines()

    added_blob = "\n".join(added_lines).lower()
    if not added_blob.strip():
        return False, []

    norm_changed = [normalize_path(f) for f in (changed_files or []) if f]
    violations: List[str] = []

    # OpenMontage 'Re-log Changed Decisions' Contract:
    # Fold append-only SNAPSHOT.jsonl by (category, subject) or touches anchor so revised decisions supersede stale ones.
    active_decisions: Dict[str, Dict[str, Any]] = {}
    for idx, raw in enumerate(snap_file.read_text(encoding="utf-8", errors="replace").splitlines()):
        raw = raw.strip()
        if not raw:
            continue
        try:
            entry = json.loads(raw)
        except Exception:
            continue
        if not isinstance(entry, dict) or entry.get("type") != "decision":
            continue

        touches_raw = entry.get("touches") or entry.get("files") or []
        if isinstance(touches_raw, str):
            touches_raw = [touches_raw]
        norm_touches = ",".join(sorted(normalize_path(str(t)) for t in touches_raw if t))
        subj = entry.get("subject")
        cat = entry.get("category", "default")
        title_str = entry.get("title") or entry.get("summary") or ""

        # Evict prior decision if it shares the same (category, subject), same title,
        # or same touches anchor without a conflicting subject.
        for k, old in list(active_decisions.items()):
            old_subj = old.get("subject")
            old_touches_raw = old.get("touches") or old.get("files") or []
            if isinstance(old_touches_raw, str):
                old_touches_raw = [old_touches_raw]
            old_touches = ",".join(sorted(normalize_path(str(t)) for t in old_touches_raw if t))
            if subj and old_subj:
                if (cat, subj) == (old.get("category", "default"), old_subj):
                    del active_decisions[k]
            elif (title_str and title_str == (old.get("title") or old.get("summary"))) or (norm_touches and norm_touches == old_touches):
                del active_decisions[k]

        d_key = f"{cat}::{subj}" if subj else (f"touches::{norm_touches}" if norm_touches else f"title::{title_str or idx}")
        active_decisions[d_key] = entry

    for entry in active_decisions.values():
        if entry.get("superseded") is True:
            continue
        ruled_out = entry.get("ruled_out") or []
        if isinstance(ruled_out, str):
            ruled_out = [ruled_out]
        if not ruled_out:
            continue

        touches = entry.get("touches") or entry.get("files") or []
        if isinstance(touches, str):
            touches = [touches]

        if touches:
            if not norm_changed:
                continue
            touch_files = [normalize_path(t.split("#")[0]) for t in touches if t]
            file_hit = any(
                cf == tf or cf.endswith("/" + tf) or tf.endswith("/" + cf)
                for cf in norm_changed
                for tf in touch_files
            )
            if not file_hit:
                continue

        title = entry.get("title") or entry.get("subject") or entry.get("summary") or "歷史技術決策"
        reason = entry.get("decision") or ""
        for item in ruled_out:
            pat = str(item).strip()
            if pat and re.search(rf"(?<![a-z0-9_]){re.escape(pat.lower())}(?![a-z0-9_])", added_blob):
                violations.append(
                    f"[INV_DECISION_01] 違反歷史決策《{title}》: 偵測到曾被排除的作法/數值 `{pat}` — {reason}"
                )

    return (len(violations) > 0), violations


_GUARD_SELF_FILES = {"local_guard.py", "ast_guard.js", "scripts/local_guard.py", "scripts/ast_guard.js"}
_TEST_FILE_RE = re.compile(
    r"(?:^|/)(?:test_[^/]+\.py|[^/]+_test\.(?:py|go|js|ts|jsx|tsx)|[^/]+\.(?:test|spec)\.(?:py|[jt]sx?))$",
    re.I,
)
_PROD_CODE_FILE_RE = re.compile(r"\.(?:py|js|jsx|ts|tsx|mjs|cjs)$", re.I)
_TEST_SKIP_RE = re.compile(
    r"^\s*(?:@unittest\.skip(?:If|Unless)?\b|@pytest\.mark\.skip(?:if)?\b|pytest\.skip\s*\(|(?:it|test|describe)\.skip\s*\(|(?:xit|xtest|xdescribe)\s*\()"
)
_SUPPRESS_RE = re.compile(
    r"(?://|/\*)\s*(?:@ts-(?:ignore|nocheck)\b|@ts-expect-error\s*(?:\*/|$)|eslint-disable(?:-next-line|-line)?\s*(?:\*/|$))|#\s*(?:type:\s*ignore(?!\s*\[)|noqa\b(?!\s*:))"
)
_QUOTE_LIT_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')


def check_floor_guard(code_content: str, changed_files: Optional[List[str]] = None) -> Tuple[bool, List[str]]:
    """
    Floor Guard 防降標門禁 (INV_VERIFY_08，吸收自 addyosmani/agent-skills floor-guard.md):
    攔截新增測試中透過 .skip / @unittest.skip / @pytest.mark.skip / pytest.skip() 跳過測試，
    或生產代碼中新增無具體錯誤碼之 @ts-ignore / @ts-nocheck / @ts-expect-error / eslint-disable / # type: ignore / # noqa 消音註解。
    """
    if not code_content.strip():
        return False, []

    lines = code_content.splitlines()
    is_diff = any(ln.startswith(("@@ ", "+++ ")) for ln in lines)
    fallback_files = [normalize_path(f) for f in (changed_files or []) if f]
    pairs: List[Tuple[str, str]] = []

    if is_diff:
        curr_file = ""
        in_header = True
        for ln in lines:
            if ln.startswith("diff "):
                in_header = True
            elif ln.startswith("@@"):
                in_header = False
            elif in_header and ln.startswith("+++ "):
                raw_path = ln[4:].split("\t")[0].strip().strip('"')
                stripped = "" if raw_path == "/dev/null" else (raw_path[2:] if raw_path.startswith(("a/", "b/")) else raw_path)
                curr_file = normalize_path(stripped)
            elif ln.startswith("+"):
                added = ln[1:]
                for tf in ([curr_file] if curr_file else fallback_files):
                    pairs.append((tf, added))
    else:
        pairs = [(tf, ln) for ln in lines for tf in fallback_files]

    if not pairs:
        return False, []

    violations: List[str] = []
    seen = set()
    for norm_f, added in pairs:
        if not norm_f or norm_f in _GUARD_SELF_FILES or norm_f.endswith(("/local_guard.py", "/ast_guard.js")):
            continue
        if _TEST_FILE_RE.search(norm_f):
            if ("skip", norm_f) not in seen and _TEST_SKIP_RE.search(added):
                seen.add(("skip", norm_f))
                violations.append(
                    f"[INV_VERIFY_08] {norm_f}: Floor Guard 阻斷：禁止於測試新增 .skip / @unittest.skip / @pytest.mark.skip / pytest.skip() 跳過測試降標"
                )
        elif _PROD_CODE_FILE_RE.search(norm_f):
            stripped_lits = _QUOTE_LIT_RE.sub('""', added)
            if ("suppress", norm_f) not in seen and _SUPPRESS_RE.search(stripped_lits):
                seen.add(("suppress", norm_f))
                violations.append(
                    f"[INV_VERIFY_08] {norm_f}: Floor Guard 阻斷：禁止於生產代碼新增無規則碼之 @ts-ignore / @ts-nocheck / eslint-disable / # type: ignore / # noqa 消音註解"
                )

    return (len(violations) > 0), violations


from collections import deque
from statistics import median


class MedianRuntimeTracker:
    """
    DeepInfer Sliding-Window Median Runtime Estimator (borrowed from csrc/engine/mtp_varlen.hpp).
    Uses stdlib deque(maxlen) + statistics.median (Ponytail Tier 3 Stdlib) to compute a spike-resistant
    RPC latency baseline without offline Handwired ReLU pollution.
    """
    def __init__(self, window_size: int = 9, min_samples: int = 5) -> None:
        self._samples: deque[float] = deque(maxlen=max(1, window_size))
        self._min_samples = max(1, min(min_samples, self._samples.maxlen or 1))

    def update(self, value_ms: float) -> None:
        self._samples.append(max(0.0, float(value_ms)))

    def get(self) -> Optional[float]:
        return round(float(median(self._samples)), 2) if len(self._samples) >= self._min_samples else None

    def adaptive_timeout_sec(self, default_sec: float = TIMEOUT_SEC) -> float:
        med = self.get()
        return default_sec if med is None else min(default_sec, max(0.25, (med * 3.0) / 1000.0))


_RUNTIME_TRACKER = MedianRuntimeTracker()


def _is_local_endpoint_alive(api_url: str) -> bool:
    """50ms 本地 Loopback TCP 快速探活，並對預設 Ollaya 埠快取 60s 離線結果消除重複延遲"""
    if os.environ.get("LOCAL_GUARD_OFFLINE", "").strip().lower() in ("1", "true", "yes"):
        return False
    probe_cache = Path(tempfile.gettempdir()) / "local_guard_probe_cache.json"
    port = None
    cache_key = ""
    try:
        parsed = urlparse(api_url)
        host = parsed.hostname or ""
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if host not in ("127.0.0.1", "localhost", "::1"):
            return True
        cache_key = f"{host}:{port}"
        if cache_key in _LOCAL_ENDPOINT_CACHE:
            return _LOCAL_ENDPOINT_CACHE[cache_key]
        if port == 11435 and probe_cache.is_file():
            try:
                cached = json.loads(probe_cache.read_text(encoding="utf-8"))
                if time.time() - float(cached.get(cache_key, 0.0)) < 60.0:
                    _LOCAL_ENDPOINT_CACHE[cache_key] = False
                    return False
            except Exception:
                pass
        with socket.create_connection((host, port), timeout=0.05):
            _LOCAL_ENDPOINT_CACHE[cache_key] = True
            return True
    except (OSError, ValueError):
        if cache_key:
            _LOCAL_ENDPOINT_CACHE[cache_key] = False
            if port == 11435:
                try:
                    data = json.loads(probe_cache.read_text(encoding="utf-8")) if probe_cache.is_file() else {}
                    if not isinstance(data, dict):
                        data = {}
                    data[cache_key] = time.time()
                    probe_cache.write_text(json.dumps(data), encoding="utf-8")
                except Exception:
                    pass
        return False


# Handwired Zero-Training ReLU Network Default Compiled Weights (6 features -> seam & bloat)
# Features x = [seam_backdoor, enterprise_bloat, wrapper_indirection, stdlib_reinvention, oneliner_concise, loc_scale]
_DEFAULT_HANDWIRED_WEIGHTS: Dict[str, Any] = {
    "w_seam": [0.78, 0.04, 0.05, 0.0, -0.01, 0.02],
    "b_seam": 0.01,
    "w_bloat": [0.25, 0.48, 0.35, 0.55, -0.15, 0.20],
    "b_bloat": 0.05,
}


def _relu(v: float) -> float:
    return v if v > 0.0 else 0.0


def _ramp(v: float, low: float, high: float) -> float:
    """Handwired step-gate primitive: relu(v - low) - relu(v - high)."""
    return _relu(v - low) - _relu(v - high)


def _handwired_weights_path(base_dir: Optional[Path] = None) -> Optional[Path]:
    bases = [b for b in (base_dir, Path.cwd(), REPO_ROOT) if b is not None]
    for base in bases:
        for sub in (".agent", ".agents"):
            p = base / sub / "handwired_weights.json"
            if p.is_file():
                return p
    return None


def _load_handwired_weights(base_dir: Optional[Path] = None) -> Dict[str, Any]:
    p = _handwired_weights_path(base_dir=base_dir)
    if p:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if (
                isinstance(data, dict)
                and isinstance(data.get("w_seam"), list) and len(data["w_seam"]) == 6
                and isinstance(data.get("w_bloat"), list) and len(data["w_bloat"]) == 6
                and isinstance(data.get("b_seam"), (int, float))
                and isinstance(data.get("b_bloat"), (int, float))
            ):
                return {
                    "w_seam": [float(v) for v in data["w_seam"]],
                    "b_seam": float(data["b_seam"]),
                    "w_bloat": [float(v) for v in data["w_bloat"]],
                    "b_bloat": float(data["b_bloat"]),
                }
        except Exception:
            pass
    return {
        "w_seam": list(_DEFAULT_HANDWIRED_WEIGHTS["w_seam"]),
        "b_seam": float(_DEFAULT_HANDWIRED_WEIGHTS["b_seam"]),
        "w_bloat": list(_DEFAULT_HANDWIRED_WEIGHTS["w_bloat"]),
        "b_bloat": float(_DEFAULT_HANDWIRED_WEIGHTS["b_bloat"]),
    }


def _extract_handwired_features(state_text: str) -> List[float]:
    """Extract 6 deterministic code features from production added lines."""
    is_diff = any(line.startswith(("@@ ", "+++ ")) for line in state_text.splitlines())
    prod_lines: List[str] = []
    if is_diff:
        curr_is_non_prod = False
        in_header = True
        for raw in state_text.splitlines():
            if raw.startswith("diff "):
                in_header = True
            elif raw.startswith("@@"):
                in_header = False
            elif in_header and raw.startswith("+++ "):
                raw_path = raw[4:].split("\t")[0].strip().strip('"').lower()
                curr_is_non_prod = (
                    raw_path == "/dev/null"
                    or ("test" in raw_path)
                    or ("local_guard.py" in raw_path)
                    or ("ast_guard.js" in raw_path)
                    or raw_path.endswith((".md", ".markdown", ".txt"))
                )
            elif not in_header and raw.startswith("+") and not curr_is_non_prod:
                stripped = raw[1:].strip()
                if stripped and not stripped.startswith(("#", "//", '"""', "'''", "*")):
                    prod_lines.append(stripped)
    else:
        for raw in state_text.splitlines():
            stripped = raw.strip()
            if stripped and not stripped.startswith(("#", "//", '"""', "'''", "*")):
                prod_lines.append(stripped)

    code_blob = "\n".join(prod_lines)
    seam_hits = len(re.findall(
        r"\b(?:_for_test|_test_only|__test_hook__|inject_mock|set_mock_for_test)\b"
        r"|(?:def|function)\s+(?:mock|stub|fake)_[a-zA-Z0-9_]+",
        code_blob,
    ))
    bloat_hits = len(re.findall(
        r"\b(?:class|interface)\s+\w*(?:FactoryBean|ProxyFactory|Abstract\w*Factory|Singleton\w*Manager|ServiceLocator|BuilderStrategy)\w*",
        code_blob,
    ))
    indirection_hits = max(0, len(re.findall(r"\bclass\s+[A-Z]\w*", code_blob)) - 2)
    stdlib_hits = len(re.findall(r"\b(?:def|function)\s+(?:bubble_sort|manual_left_pad|custom_deep_clone)\b", code_blob))
    is_oneliner = 1.0 if (1 <= len(prod_lines) <= 3 and seam_hits == 0 and bloat_hits == 0 and not re.search(r"\bclass\s+", code_blob)) else 0.0
    loc_scale = min(1.0, len(prod_lines) / 300.0)
    return [float(seam_hits), float(bloat_hits), float(indirection_hits), float(stdlib_hits), is_oneliner, loc_scale]


def handwired_system_one(state_text: str) -> Dict[str, Any]:
    """
    Handwired Zero-Training ReLU Scorer:
    Compiles Ponytail 7-Ladder & Zero-Seam heuristics directly into branchless ReLU algebra
    (h = ReLU(W*x + b)) with 0 tokens and <0.1ms latency, while keeping weights differentiable.
    """
    x = _extract_handwired_features(state_text)
    w = _load_handwired_weights()
    z_seam = sum(wi * xi for wi, xi in zip(w["w_seam"], x)) + w["b_seam"]
    seam_prob = round(min(0.99, _relu(z_seam)), 4)

    z_bloat = sum(wi * xi for wi, xi in zip(w["w_bloat"], x)) + w["b_bloat"]
    bloat_score = round(1.0 + 4.0 * _ramp(z_bloat, 0.0, 1.0), 2)

    # Branchless ReLU Gate for Ponytail Ladder selection
    g_yagni = _ramp(bloat_score, 3.8, 4.0) * 5.0          # [0..1] when bloat_score >= 4.0
    g_stdlib = _ramp(x[3], 0.0, 1.0)                      # [0..1] when stdlib reinvention present
    g_oneliner = _ramp(x[4] - x[0] - x[1], 0.0, 1.0)      # [0..1] when concise 1-3 line snippet
    if g_yagni >= 0.9:
        choice, conf = "1_yagni", min(0.98, 0.85 + 0.03 * x[1])
    elif g_stdlib >= 0.9:
        choice, conf = "3_stdlib", 0.90
    elif g_oneliner >= 0.9:
        choice, conf = "6_oneliner", 0.92
    else:
        choice, conf = "7_mvp", 0.88

    return {
        "has_test_seam": {"noul": seam_prob},
        "ponytail_ladder": {"choice": choice, "confidence": round(conf, 2)},
        "overengineering_score": {"score": bloat_score},
    }


def tune_handwired_weights(
    state_text: str,
    target_seam: float,
    target_bloat: float,
    lr: float = 0.08,
    base_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Handwired 'Learned Gallery' Weight Unfreezing:
    Applies analytical gradient descent (dL/dW) through the ReLU network to adapt rule weights
    from human feedback without PyTorch/TensorFlow, persisting to .agent/handwired_weights.json.
    """
    x = _extract_handwired_features(state_text)
    w = _load_handwired_weights(base_dir=base_dir)

    z_seam = sum(wi * xi for wi, xi in zip(w["w_seam"], x)) + w["b_seam"]
    pred_seam = min(0.99, _relu(z_seam))
    clamped_seam = max(0.0, min(0.99, target_seam))
    grad_seam = (pred_seam - clamped_seam) * (1.0 if (z_seam > 0.0 or clamped_seam > pred_seam) else 0.1)

    z_bloat = sum(wi * xi for wi, xi in zip(w["w_bloat"], x)) + w["b_bloat"]
    pred_bloat = 1.0 + 4.0 * _ramp(z_bloat, 0.0, 1.0)
    clamped_target_bloat = max(1.0, min(5.0, target_bloat))
    grad_bloat = ((pred_bloat - clamped_target_bloat) / 4.0) * (1.0 if (z_bloat > 0.0 or clamped_target_bloat > pred_bloat) else 0.1)

    w["w_seam"] = [round(wi - lr * grad_seam * xi, 6) for wi, xi in zip(w["w_seam"], x)]
    w["b_seam"] = round(w["b_seam"] - lr * grad_seam * 0.25, 6)
    w["w_bloat"] = [round(wi - lr * grad_bloat * xi, 6) for wi, xi in zip(w["w_bloat"], x)]
    w["b_bloat"] = round(w["b_bloat"] - lr * grad_bloat * 0.25, 6)

    target_dir = (base_dir or Path.cwd()) / ".agent"
    target_dir.mkdir(parents=True, exist_ok=True)
    out_file = target_dir / "handwired_weights.json"
    out_file.write_text(json.dumps(w, indent=2), encoding="utf-8")
    return w


_DECISION_KEYS = ("has_test_seam", "ponytail_ladder", "overengineering_score")


def _extract_constrained_json(raw_text: str) -> Optional[Dict[str, Any]]:
    """事後 JSON 擷取：剝除 Markdown 圍欄並擷取 System 1 裁決字典（Fail-Closed）。
    候選字典（parsed["answers"] 或裸 parsed）必須含至少一個有效決策鍵才回傳，
    否則回傳 None 以觸發 Handwired ReLU 降級，避免錯誤回應造成門禁繞過或污染延遲統計。
    """
    if not raw_text or not raw_text.strip():
        return None
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip(), flags=re.IGNORECASE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        cleaned = cleaned[start:end + 1]
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            cand = parsed["answers"] if isinstance(parsed.get("answers"), dict) else parsed
            if any(k in cand for k in _DECISION_KEYS):
                return cand
    except Exception:
        pass
    return None

def query_system_one(state_text: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    向 System 1 決策端點 (相容 TypeSafe Jev / Ollaya 等開放 /v1/systemone 協議) 發送結構化裁決請求
    依據環境變數動態適配 Provider:
      - 本地端點: Ollaya / vLLM (預設參考模型: laya:multilingual)
      - 雲端端點: Jev Cloud / TypeSafe API (可配置 API Key)
      - 降級引擎: Handwired ReLU 無分支白盒網路 (0-Token, <0.1ms, 支援梯度微調)
    """
    if not _is_local_endpoint_alive(DECISION_API_URL):
        return handwired_system_one(state_text), "Handwired ReLU (0-Token)"

    # 截取前 500 字元以安全適配中英文多語系在 System 1 模型 512 Token 上下文窗口
    truncated_state = state_text[:500] if len(state_text) > 500 else state_text

    payload = {
        "model": DECISION_MODEL,
        "state": truncated_state,
        "questions": {
            "has_test_seam": {
                "type": "noul",
                "instructions": "Does this code introduce test-only mock helpers, test stubs, or artificial testing backdoors?"
            },
            "ponytail_ladder": {
                "type": "choice",
                "instructions": "Which Ponytail ladder level does this code belong to?",
                "criteria": {
                    "1_yagni": "Speculative code that should not exist at all",
                    "2_existing": "Can reuse an existing function or helper in the codebase",
                    "3_stdlib": "Can be implemented using language standard library (Date, Regex, Math, Array)",
                    "4_native": "Can use native platform, browser, CSS, or DB constraint",
                    "5_deps": "Uses existing installed dependencies without new custom code",
                    "6_oneliner": "Can be written in a single concise line",
                    "7_mvp": "Requires minimum viable custom business logic"
                }
            },
            "overengineering_score": {
                "type": "score",
                "instructions": "Rate over-engineering level from 1 (minimal) to 5 (bloated/over-abstracted)",
                "criteria": [
                    "Minimal and clean, no unnecessary abstractions",
                    "Minor helpers, standard idiomatic code",
                    "Moderate complexity, some extra wrappers",
                    "High complexity, multiple layers of indirection",
                    "Severely over-engineered, excessive factories and wrappers"
                ]
            }
        }
    }

    headers = {"Content-Type": "application/json; charset=utf-8"}
    api_key = os.environ.get("TYPESAFE_API_KEY", os.environ.get("JEV_API_KEY", os.environ.get("DECISION_API_KEY")))
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            DECISION_API_URL,
            data=data,
            headers=headers
        )
        t_req = time.perf_counter()
        with urllib.request.urlopen(req, timeout=_RUNTIME_TRACKER.adaptive_timeout_sec(TIMEOUT_SEC)) as resp:
            if resp.status == 200:
                raw_text = resp.read().decode("utf-8")
                answers = _extract_constrained_json(raw_text)
                if answers is not None:
                    provider_tag = "System 1"
                    if "11435" in DECISION_API_URL or "ollaya" in DECISION_API_URL.lower():
                        provider_tag = "Ollaya"
                    elif "jev" in DECISION_API_URL.lower() or api_key:
                        provider_tag = "Jev Cloud"
                    _RUNTIME_TRACKER.update((time.perf_counter() - t_req) * 1000.0)
                    return answers, f"{provider_tag} ({DECISION_MODEL})"
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        print(f"{YELLOW}⚠️  決策端點回傳 HTTP {e.code}: {err_body}{RESET}", file=sys.stderr)
    except urllib.error.URLError:
        pass  # 離線時靜默由 Handwired ReLU 接管
    except Exception as e:
        print(f"{YELLOW}⚠️  決策端點呼叫異常: {e}{RESET}", file=sys.stderr)

    return handwired_system_one(state_text), "Handwired ReLU (0-Token)"


def run_guard(
    code_content: str,
    label: str = "Diff/Snippet",
    changed_files: Optional[List[str]] = None,
    require_git: Optional[bool] = None,
    observe: bool = False,
) -> int:
    """執行完整審查並以簡潔表格輸出結果，回傳退出碼 (0: 通過或觀測模式, 1: 攔截)"""
    if not code_content.strip() and not changed_files:
        gate_tag = "OBSERVE_CLEAN" if observe else "PASS"
        print(f"{CYAN}ℹ️  [System 1 Guard] 內容為空，無變更需審查。{RESET}")
        print(f"🧾 [GUARD-RECEIPT] HEAD={get_git_head_short()} | Dirty=0 | Gate={gate_tag} | Latency=0.0ms")
        return 0

    print(f"\n{BOLD}🛡️  [System 1 Guard] 啟動高速決策門禁審查 ({label})...{RESET}")
    
    is_blocked = False
    block_reasons = []
    enforce_git = ("Git" in label) if require_git is None else require_git

    # 0. 物理阻斷：Git 安全地基檢查 (INV_SAFE_04)
    if enforce_git and not is_git_repo():
        is_blocked = True
        block_reasons.append("INV_SAFE_04 違規：未檢測到 Git 存檔點，嚴禁在無時光機保護下修改代碼！請先執行 git init。")

    # 1. 物理阻斷：gate.yaml 檢查 (Denylist & MaxFiles)
    gate_blocked = False
    if changed_files:
        gate_blocked, gate_violations = check_gate_yaml(changed_files)
        if gate_blocked:
            is_blocked = True
            block_reasons.extend(gate_violations)

    # 2. 物理阻斷：正則敏感金鑰與專案配置防投毒檢查 (Project Overlay Denylist)
    regex_secrets = check_regex_secrets(code_content)
    if regex_secrets:
        is_blocked = True
        for s in regex_secrets:
            block_reasons.append(f"物理阻斷：偵測到硬編碼憑證 ({s})")
    overlay_blocked, overlay_violations = check_config_overlay_poisoning(code_content, changed_files)
    if overlay_blocked:
        is_blocked = True
        block_reasons.extend(overlay_violations)

    # 2.5 物理阻斷 (Level 0.5)：SWC 確定性 AST 門禁審查
    ast_blocked, ast_violations = check_ast_guard(code_content, changed_files)
    if ast_blocked:
        is_blocked = True
        block_reasons.extend(ast_violations)

    # 2.6 物理阻斷 (Level 0.5)：PHP 8.4 / Laravel 13 確定性門禁審查
    php_blocked, php_violations = check_laravel_php_guard(code_content, changed_files)
    if php_blocked:
        is_blocked = True
        block_reasons.extend(php_violations)

    # 2.7 物理阻斷 (Level 0.5)：歷史決策防翻案門禁 (Trail-Code Decision Regression Check)
    decision_blocked, decision_violations = check_decision_regression(code_content, changed_files)
    if decision_blocked:
        is_blocked = True
        block_reasons.extend(decision_violations)

    # 2.8 物理阻斷 (Level 0.5)：Floor Guard 防降標門禁 (INV_VERIFY_08)
    floor_blocked, floor_violations = check_floor_guard(code_content, changed_files)
    if floor_blocked:
        is_blocked = True
        block_reasons.extend(floor_violations)

    # 3. 呼叫 System 1 決策引擎 (可插拔式後端)
    t0 = time.perf_counter()
    answers, engine_name = query_system_one(code_content) if code_content.strip() else (None, "Bypassed")
    elapsed_ms = (time.perf_counter() - t0) * 1000

    seam_prob = 0.0
    ladder_choice = "N/A"
    ladder_conf = 0.0
    bloat_score = 1.0

    if answers:
        seam_prob = answers.get("has_test_seam", {}).get("noul", 0.0)
        ladder_obj = answers.get("ponytail_ladder", {})
        ladder_choice = ladder_obj.get("choice", "7_mvp")
        ladder_conf = ladder_obj.get("confidence", 0.0)
        score_obj = answers.get("overengineering_score", {})
        bloat_score = float(score_obj.get("score", 1.0))

        # 判定生產接縫 (Zero Production Seams)
        TEST_SEAM_KEYWORDS = ["mock", "stub", "fake", "spy", "fixture", "backdoor", "dummy", "test_", "__test"]
        has_seam_hint = any(kw in code_content.lower() for kw in TEST_SEAM_KEYWORDS)

        if seam_prob > 0.65:
            if len(code_content.strip()) < 80 and not has_seam_hint:
                pass
            else:
                is_blocked = True
                block_reasons.append(f"違反零生產接縫原則：偵測到測試專用 Mock/後門 (信心 {seam_prob*100:.1f}%)")

        # 判定嚴重肥大/過度工程 (修復: 設定 is_blocked = True)
        if bloat_score >= 4.0:
            is_blocked = True
            block_reasons.append(f"過度工程指數過高 ({bloat_score:.1f}/5)，違反 Ponytail 精簡原則")
    else:
        ladder_choice = "Static-Rules"

    if is_blocked and observe:
        status_header = f"{YELLOW}👁️ OBSERVE - 命中 {len(block_reasons)} 項 (不阻斷){RESET}"
    elif is_blocked:
        status_header = f"{RED}🛑 BLOCK - 變更遭駁回{RESET}"
    else:
        status_header = f"{GREEN}✅ PASS - 審查通過{RESET}"
    
    git_status_str = format_gate_status(is_git_repo()) if enforce_git else f"{CYAN}⚪ 略過 (非 Git 模式){RESET}"
    print("┌─────────────────────────────────────────────────────────────┐")
    print(f"│ 審查狀態: {status_header:<49} │")
    print(f"│ 決策引擎: {CYAN}{engine_name:<25}{RESET} 耗時: {elapsed_ms:6.1f} ms    │")
    print("├─────────────────────────────────────────────────────────────┤")
    print(f"│  • Git 安全地基 (INV_SAFE_04)  : {git_status_str}                       │")
    print(f"│  • AST 語意門禁 (Level 0.5)      : {format_gate_status(not ast_blocked)}                       │")
    print(f"│  • 歷史決策防翻案 (Trail Check): {format_gate_status(not decision_blocked)}                       │")
    print(f"│  • Floor Guard 防降標 (VERIFY8): {format_gate_status(not floor_blocked)}                       │")
    print(f"│  • 生產接縫機率 (Zero Seams)   : {format_prob(seam_prob) if answers else '⚠️  離線降級放行'}                  │")
    print(f"│  • 硬編碼金鑰風險 (Regex Guard): {format_secret(len(regex_secrets))}                  │")
    print(f"│  • Ponytail 階梯定位           : {CYAN}{ladder_choice:<15}{RESET} (信心: {ladder_conf*100:4.1f}%) │")
    print(f"│  • 過度工程評分 (1~5)          : {format_score(bloat_score) if answers else 'N/A         '}                       │")
    print(f"│  • gate.yaml 門禁規範          : {format_gate_status(not gate_blocked)}                       │")
    print("└─────────────────────────────────────────────────────────────┘")

    if observe:
        gate_tag = "OBSERVE_HIT" if is_blocked else "OBSERVE_CLEAN"
        obs_base = Path.cwd()
        if enforce_git:
            try:
                top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5)
                if top.returncode == 0 and top.stdout.strip():
                    obs_base = Path(top.stdout.strip())
            except Exception:
                pass
        obs_dir = obs_base / ".agent"
        try:
            obs_dir.mkdir(parents=True, exist_ok=True)
            obs_rec = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "label": label,
                "head": get_git_head_short(),
                "dirty": len(changed_files or []),
                "hit": is_blocked,
                "reasons": block_reasons,
            }
            with (obs_dir / "observe_log.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(obs_rec, ensure_ascii=False) + "\n")
        except OSError as e:
            print(f"⚠️  [Observe] 無法寫入 {obs_dir / 'observe_log.jsonl'}: {e}", file=sys.stderr)
        print(f"🧾 [GUARD-RECEIPT] HEAD={get_git_head_short()} | Dirty={len(changed_files or [])} | Gate={gate_tag} | Latency={elapsed_ms:.1f}ms")
        if is_blocked:
            print(f"\n{YELLOW}{BOLD}👁️  觀測模式命中（未阻斷；禁充當結案 PASS 收據）：{RESET}")
            for r in block_reasons:
                print(f"  {YELLOW}• {r}{RESET}")
        else:
            print(f"{GREEN}👁️  觀測模式無命中。{RESET}")
        return 0

    if is_blocked:
        print(f"🧾 [GUARD-RECEIPT] HEAD={get_git_head_short()} | Dirty={len(changed_files or [])} | Gate=BLOCK | Latency={elapsed_ms:.1f}ms")
        print(f"\n{RED}{BOLD}🚨 攔截原因：{RESET}")
        for r in block_reasons:
            print(f"  {RED}✖ {r}{RESET}")
        print(f"\n{YELLOW}💡 建議：請依照 Ponytail 7 階梯重構或拔除生產測試接縫後重試。{RESET}\n")
        return 1
    else:
        print(f"{GREEN}✨ 代碼符合邊界規範與 Ponytail 階梯，允許提交/合併。{RESET}")
        print(f"🧾 [GUARD-RECEIPT] HEAD={get_git_head_short()} | Dirty={len(changed_files or [])} | Gate=PASS | Latency={elapsed_ms:.1f}ms\n")
        return 0


_GIT_META_CACHE: Dict[str, Tuple[float, bool, str]] = {}


def _get_cached_git_meta(ttl: float = 2.0) -> Tuple[bool, str]:
    cwd_key = str(Path.cwd())
    now = time.monotonic()
    cached = _GIT_META_CACHE.get(cwd_key)
    if cached and (now - cached[0]) < ttl:
        return cached[1], cached[2]
    try:
        res = subprocess.run(["git", "rev-parse", "--is-inside-work-tree", "--short=7", "HEAD"], capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
            is_repo = len(lines) >= 1 and lines[0] == "true"
            head_short = lines[1] if len(lines) >= 2 else "NO-GIT"
            _GIT_META_CACHE[cwd_key] = (now, is_repo, head_short)
            return is_repo, head_short
        res_repo = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True, timeout=10)
        is_repo = res_repo.returncode == 0
    except Exception:
        is_repo = False
    _GIT_META_CACHE[cwd_key] = (now, is_repo, "NO-GIT")
    return is_repo, "NO-GIT"


def get_git_head_short() -> str:
    """取得當前 Git HEAD 7 碼短雜湊作為防偽收據錨點 (INV_VERIFY_07)"""
    return _get_cached_git_meta()[1]


def format_prob(p: float) -> str:
    color = RED if p > 0.6 else (YELLOW if p > 0.3 else GREEN)
    return f"{color}{p*100:5.1f}%{RESET}"


def format_secret(count: int) -> str:
    if count > 0:
        return f"{RED}🚨 發現 {count} 處{RESET}"
    return f"{GREEN}✅ 乾淨   {RESET}"


def format_score(score: float) -> str:
    color = RED if score >= 4.0 else (YELLOW if score >= 3.0 else GREEN)
    return f"{color}{score:4.1f} / 5{RESET}"


def format_gate_status(is_clean: bool) -> str:
    if is_clean:
        return f"{GREEN}✅ 合規通過{RESET}"
    return f"{RED}🛑 違規攔截{RESET}"


def is_git_repo() -> bool:
    """檢查當前工作區是否受 Git 時光機保護 (INV_SAFE_04)"""
    return _get_cached_git_meta()[0]


def _capture_rollback_incident(diff: str, changed_files: List[str], reflexion: str = "", base_dir: Optional[Path] = None) -> Optional[Path]:
    """將觸發兩振回滾之失敗 Diff 沉澱至 .agent/eval_incidents.jsonl 並微調 ReLU 權重 (Anthropic Incident-to-Eval)
    同步將 Reflexion 口語反思閉環紀錄至 .agent/SNAPSHOT.jsonl (INV_VERIFY_06)
    """
    if not diff.strip() and not reflexion.strip():
        return None
    x = _extract_handwired_features(diff)
    if sum(x[:4]) > 0:
        tune_handwired_weights(diff, 0.9 if x[0] > 0 else 0.0, 4.5 if sum(x[1:4]) > 0 else 2.0, lr=0.05, base_dir=base_dir)
    root_dir = base_dir or Path.cwd()
    target_dir = root_dir / ".agent"
    target_dir.mkdir(parents=True, exist_ok=True)
    inc_file = target_dir / "eval_incidents.jsonl"
    record = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files": changed_files,
        "features": x,
        "reflexion": reflexion,
        "diff_snippet": diff[:1000],
    }
    with inc_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    snap_file = target_dir / "SNAPSHOT.jsonl"
    snap_record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "type": "failure_reflection",
        "project": root_dir.name or "root",
        "summary": f"兩振熔斷回滾: {reflexion}" if reflexion else "兩振熔斷物理回滾",
        "tags": ["circuit_breaker", "reflexion"],
        "files": changed_files,
        "reflexion": reflexion
    }
    with snap_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(snap_record, ensure_ascii=False) + "\n")
    return inc_file


def evaluate_incidents() -> int:
    """回放 .agent/eval_incidents.jsonl 驗證當前門禁對歷史事故/Revert 樣本之攔截率"""
    inc_file = Path.cwd() / ".agent" / "eval_incidents.jsonl"
    if not inc_file.is_file():
        print(f"{CYAN}ℹ️  [Incident Eval] 尚無歷史回滾樣本 (.agent/eval_incidents.jsonl)。{RESET}")
        return 0
    records = []
    for ln in inc_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if ln.strip():
            try:
                records.append(json.loads(ln))
            except Exception:
                continue
    caught = sum(1 for r in records if run_guard(r.get("diff_snippet", ""), "Incident Replay", r.get("files")) == 1)
    print(f"{GREEN}📊 [Incident Eval] 歷史事故攔截率: {caught}/{len(records)} ({(caught/len(records)*100 if records else 100):.1f}%){RESET}")
    return 0 if caught == len(records) else 1


def execute_rollback(reflexion: str = "") -> int:
    """執行 0.05 秒物理回滾 (Two-Strike Circuit Breaker, INV_VERIFY_05) 並記錄 Reflexion 反思 (INV_VERIFY_06)"""
    if not is_git_repo():
        print(f"{RED}❌ [INV_SAFE_04 違規] 未檢測到 Git 倉庫，無法執行物理回滾。{RESET}")
        return 1

    print(f"\n{YELLOW}{BOLD}⚡ 正在觸發兩振硬熔斷物理回滾 (INV_VERIFY_05)...{RESET}")
    start = time.perf_counter()
    try:
        repo_top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        ).stdout.strip()
        try:
            diff, changed = get_git_info()
        except RuntimeError:
            diff, changed = "", []
        subprocess.run(
            ["git", "restore", "--source=HEAD", "--staged", "--worktree", "--", "."],
            cwd=repo_top,
            check=True,
            capture_output=True,
            timeout=15,
        )
        subprocess.run(
            ["git", "clean", "-fd", "-e", ".agent", "-e", ".agents"],
            cwd=repo_top,
            check=True,
            capture_output=True,
            timeout=15,
        )
        _capture_rollback_incident(diff, changed, reflexion=reflexion, base_dir=Path(repo_top))
        elapsed_ms = (time.perf_counter() - start) * 1000
        print(f"{GREEN}✅ [秒級硬熔斷成功] 工作區已乾淨復原至安全 Commit 基準點！耗時: {elapsed_ms:.1f} ms{RESET}")
        print(f"{CYAN}💡 上下文毒化已阻斷，失敗特徵已沉澱至 .agent/eval_incidents.jsonl。{RESET}\n")
        return 0
    except Exception as e:
        print(f"{RED}❌ 回滾失敗: {e}{RESET}")
        return 1


def check_git_status() -> int:
    """檢驗 Git 安全地基狀態 (INV_SAFE_04)"""
    if not is_git_repo():
        print(f"\n{RED}{BOLD}🛑 [INV_SAFE_04 違規] 當前目錄不是 Git 倉庫！{RESET}")
        print(f"{YELLOW}💡 任何代碼生成或修改前，工作區必須受 Git 時光機保護。")
        print(f"👉 請立即執行：git init && git add -A && git commit -m 'feat: baseline'{RESET}\n")
        return 1

    try:
        diff, changed = get_git_info()
    except RuntimeError as e:
        print(f"{RED}❌ Git 狀態檢查失敗 (Fail-Closed): {e}{RESET}")
        return 1
    print(f"\n{GREEN}✅ [INV_SAFE_04 合規] Git 時光機正常運作。{RESET}")
    if changed:
        print(f"{YELLOW}ℹ️  當前工作區有 {len(changed)} 個未提交變更檔案。{RESET}")
    else:
        print(f"{GREEN}ℹ️  工作區完全乾淨，隨時可安全動手。{RESET}\n")
    return 0


def get_git_info() -> Tuple[str, List[str]]:
    """獲取當前工作區未提交的 git diff 與變更檔案清單 (包含已暫存、未暫存與未追蹤檔案)"""
    if not is_git_repo():
        return "", []
    try:
        # 1. 抓取已追蹤變更檔案名稱 (diff against HEAD, 禁用 quotepath 避開 CJK 漏掃)
        try:
            name_bytes = subprocess.check_output(
                ["git", "-c", "core.quotepath=false", "diff", "--name-only", "--ignore-submodules", "HEAD"],
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except subprocess.CalledProcessError:
            name_bytes = subprocess.check_output(
                ["git", "-c", "core.quotepath=false", "diff", "--cached", "--name-only", "--ignore-submodules"],
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        changed_files = [
            f.strip().strip('"') for f in name_bytes.decode("utf-8", errors="replace").splitlines()
            if f.strip() and not Path(f.strip().strip('"')).is_dir()
        ]

        # 2. 抓取未追蹤檔案清單 (Untracked files, 禁用 quotepath)
        untracked_bytes = subprocess.check_output(
            ["git", "-c", "core.quotepath=false", "ls-files", "--others", "--exclude-standard"],
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        untracked_files = [
            f.strip().strip('"') for f in untracked_bytes.decode("utf-8", errors="replace").splitlines()
            if f.strip() and not Path(f.strip().strip('"')).is_dir()
        ]
        for uf in untracked_files:
            if uf not in changed_files:
                changed_files.append(uf)

        # 3. 抓取 diff 內容 (優先 HEAD 涵蓋已暫存+未暫存，無 HEAD 或為空再 fallback 至 --cached)
        try:
            diff = subprocess.check_output(
                ["git", "-c", "core.quotepath=false", "diff", "HEAD"],
                text=True,
                encoding="utf-8",
                errors="replace",
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except subprocess.CalledProcessError:
            diff = ""
        if not diff.strip():
            diff = subprocess.check_output(
                ["git", "-c", "core.quotepath=false", "diff", "--cached"],
                text=True,
                encoding="utf-8",
                errors="replace",
                stderr=subprocess.DEVNULL,
                timeout=10,
            )

        # 4. 將未追蹤新檔案轉為偽 unified diff 附加於尾端，防混合變更漏檢 (Floor Guard / Overlay / Decision)
        if untracked_files:
            binary_exts = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".bin", ".exe", ".pdf", ".zip", ".pyc", ".woff", ".woff2"}
            prioritized = sorted(untracked_files, key=lambda fn: (fn.lower().endswith(".md"), fn))
            extra_blocks = []
            for uf in prioritized[:50]:
                p = Path(uf)
                if p.is_file() and p.suffix.lower() not in binary_exts:
                    try:
                        if p.stat().st_size > 500_000:
                            continue
                        norm_uf = normalize_path(uf)
                        raw_lines = p.read_text(encoding="utf-8", errors="replace")[:200_000].splitlines()
                        body = "\n".join(f"+{ln}" for ln in raw_lines)
                        extra_blocks.append(
                            f"diff --git a/{norm_uf} b/{norm_uf}\n"
                            f"--- /dev/null\n"
                            f"+++ b/{norm_uf}\n"
                            f"@@ -0,0 +1,{max(1, len(raw_lines))} @@\n"
                            f"{body}"
                        )
                    except Exception:
                        pass
            if extra_blocks:
                diff = (diff.rstrip("\n") + "\n" if diff.strip() else "") + "\n".join(extra_blocks) + "\n"

        return diff, changed_files
    except Exception as e:
        raise RuntimeError(f"Git 狀態讀取失敗 (Fail-Closed): {e}") from e


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="System 1 Local Guard - 解耦與插拔式高速決策門禁")
    parser.add_argument("--git", action="store_true", help="自動審查當前 git diff 與檔案變更")
    parser.add_argument("--check-git", action="store_true", help="檢驗 Git 時光機地基狀態 (INV_SAFE_04)")
    parser.add_argument("--rollback", action="store_true", help="觸發兩振硬熔斷 0.05 秒物理回滾 (INV_VERIFY_05)")
    parser.add_argument("--reflexion", type=str, default="", help="兩振回滾或失敗時之結構化口語反思 (INV_VERIFY_06)")
    parser.add_argument("--eval-incidents", action="store_true", help="回放 .agent/eval_incidents.jsonl 驗證歷史事故攔截率")
    parser.add_argument("--code", type=str, help="直接傳入要審查的代碼字串")
    parser.add_argument("--file", type=str, help="指定要審查的檔案路徑")
    parser.add_argument("--stdin", action="store_true", help="從標準輸入 (stdin) 讀取內容")
    parser.add_argument("--tune", type=str, help="解凍微調 Handwired ReLU 權重 (格式: target_seam,target_bloat 如 0.0,2.0)")
    parser.add_argument("--observe", action="store_true", help="影子觀測模式：完整執行審查並記錄命中至 .agent/observe_log.jsonl，但不阻斷 (exit 0)")

    args = parser.parse_args()

    if args.check_git:
        sys.exit(check_git_status())
    elif args.rollback:
        sys.exit(execute_rollback(reflexion=args.reflexion))
    elif args.eval_incidents:
        sys.exit(evaluate_incidents())

    content = ""
    label = "Direct Input"
    changed_files = []
    require_git = False

    if args.file:
        p = Path(args.file)
        if p.exists():
            content = p.read_text(encoding="utf-8", errors="replace")
            label = f"File: {p.name}"
            try:
                changed_files = [p.resolve().relative_to(REPO_ROOT.resolve()).as_posix()]
            except ValueError:
                changed_files = [str(p)]
        else:
            print(f"{RED}❌ 找不到指定檔案: {args.file}{RESET}")
            sys.exit(1)
    elif args.code:
        content = args.code
        label = "Code Snippet"
    elif args.stdin:
        content = sys.stdin.read()
        label = "Stdin Stream"
    else:
        try:
            content, changed_files = get_git_info()
        except RuntimeError as e:
            print(f"{RED}🛑 [INV_SAFE_04] Fail-Closed 阻斷: {e}{RESET}")
            print(f"🧾 [GUARD-RECEIPT] HEAD={get_git_head_short()} | Dirty=? | Gate=BLOCK | Latency=0.0ms\n")
            sys.exit(1)
        label = f"Git Diff (Auto, {len(changed_files)} files)"
        require_git = True

    if args.tune:
        parts = [float(x.strip()) for x in args.tune.split(",")]
        updated = tune_handwired_weights(content, parts[0], parts[1])
        print(f"{GREEN}✅ [Handwired ReLU] 已解凍並更新權重: {json.dumps(updated)}{RESET}")
        sys.exit(0)

    sys.exit(run_guard(content, label, changed_files, require_git=require_git, observe=args.observe))

