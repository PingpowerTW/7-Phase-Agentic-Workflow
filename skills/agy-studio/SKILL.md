---
name: agy-studio
description: "7-Role Fullstack Studio v3.3 (Manual only: /agy, /agy-studio). NCM Concept Tree, Ponytail, Direct Write, 0-Token Sieve & 3-in-1 Audit."
---

# AGY Full-Stack Studio v3.3 — 全端開發團隊（Ponytail 整合 ＋ 零雙倍手抄 ＋ 三審合一省額度版）

## When to Use

- **僅限顯式觸發**：當使用者明確輸入 `/agy`、`/agy-studio` 或明確說「啟動全端團隊」時才啟動。
- **嚴禁自動觸發**：未明確下達 `/agy-studio` 指令時，預設走單兵精準開刀模式，不得自動召喚全端多代理人團隊消耗額度。
- **雙引擎切換**：預設走 `invoke_subagent`（≤5 檔或單線）；當使用者顯式輸入 `/swarm` 執行全端三軌（DB + Backend + Frontend）時，按需讀取 [references/swarm-protocol.md](references/swarm-protocol.md) 改以 `3 Hydrogen Workers (workspace: "share") + 1 Neon Goldfish Auditor` 執行並依 `DB → Backend → Frontend` 順序 Merge-before-Kill。

---

## 角色分工與 W3C DID 權限綁定（7 職能 / 精簡 Context 拓撲）

為消除雙倍手抄 Output Token 稅與審查官重複讀檔浪費，本架構收斂如下：

| # | 職能角色 | 執行實體 (`TypeName`) | W3C DID 識別 | 職責與 Token 節流鐵律 |
|---|---------|----------------------|-------------|----------------------|
| 0 | **Orchestrator** | 主代理人自身 | `did:key:z6MkuOrchestrator...` | 總指揮、先跑 `loop_graph.py`、鎖定全端 NCM 概念樹與共享契約、執行 0-Token 本機門禁與最終測試 |
| 1 | **Explorer** | `research` (唯讀子代理人) | `did:key:z6MkuExplorer...` | 依圖譜只讀關鍵檔案，起草 Level 0 概念樹、全端共享契約 (`entities`, `contracts`, `invariants`) 與 **Ponytail 7 階梯定位**（禁止呼叫 `run_command`） |
| 2 | **DB Architect** | `self`（直接寫檔） | `did:key:z6MkuDBArchitect...` | 訂閱 `entities` 分支，遵循 Ponytail 原生 DB Constraint 優先原則，**直接用寫檔工具寫入 Schema / Migration / Model**，禁止在對話吐出完整代碼 |
| 3 | **Backend Lead** | `self`（直接寫檔） | `did:key:z6MkuBackendLead...` | 訂閱 `contracts` 分支，遵循 Ponytail 標準庫/現有重用原則，**直接用寫檔工具寫入 API / Action / 測試**，禁止在對話吐出完整代碼 |
| 4 | **Frontend Master** | `self`（直接寫檔） | `did:key:z6MkuFrontendMaster...` | 訂閱 `contracts.dto` 分支與 `shadcn/ui`，遵循 Ponytail 原生 HTML/CSS 優先原則，**直接用寫檔工具寫入 UI 組件**，禁止在對話吐出完整代碼 |
| 5~7 | **Unified Adversarial Auditor**<br>*(Reviewer + Critic + Auditor 三審合一)* | `research` (唯讀子代理人) | `did:key:z6MkuUnifiedAuditor...` | **單一 Context 一次讀檔**，同步完成：【Reviewer】跨層契約與 Ponytail 精簡度、【Critic】BOLA/競態/N+1 紅隊壓力測試（附證據）、【Auditor】15 種垃圾測試獵殺 + BTC/SHARS/GEPA 審計（省 67% 審查 Token） |

> **免雙倍 Token 稅與 Agensh 防踩踏鐵律**：領域專家（DB / Backend / Frontend）必須直接用寫檔工具寫入目標檔案（互不重疊），回覆給 Orchestrator **僅限 ≤15 行摘要與四元標籤（`[CLAIM]` 獨佔邊界、`[DEAD_END]` 死路廣播、`[VERIFIED_FACT]` 驗證事實、`[ASK_OR_LATER: <None|ask|later>]` 阻塞時寫明 `about` 即刻退出禁輪詢），嚴禁印出完整代碼**。若總修改 ≤5 檔，Orchestrator 可鎖定契約後直接寫檔。

---

## ⚡ 極速調度流程 (NCM Concept Tree + Ponytail + 0-Token Sieve + 三審合一)

```text
Step 0: Orchestrator（主代理人）接收任務與 0-Token 圖譜預探
  ├─ 內部啟動 `/caveman lite` 高密度交接協議（刪減所有客套話）
  ├─ 若工作區存在 `scripts/loop_graph.py`，由主代理人先執行：
  │  `python scripts/loop_graph.py --map --budget 1000`
  │
Step 1: invoke Explorer (`TypeName: "research"`)
  ├─ 注入 Step 0 圖譜，Explorer 僅用 `read_file` 讀取關聯 Schema 與路由
  └─ 產出：1. 現有結構與風險清單  2. 【Level 0 概念樹與全端共享契約 (Shared Contract)】：DB 表欄位 (`entities`) + API 路徑與 Request/Response DTO (`contracts`) + 硬不變量 (`invariants`) + **Ponytail 7 階梯定位**
  │
Step 1.5: 🧠 [NCM] 概念樹錨定 (Concept Tree Anchor, CTA)
  ├─ Orchestrator 鎖定高維概念樹，確認無過度工程（Ponytail 階梯 1~5：能用原生/既有套件解決，絕不自造輪子）
  │
Step 2: 領域專家並行直接落盤 (Parallel Direct Write — 零雙倍手抄稅)
  ├───┬─ invoke DB Architect (`TypeName: "self"`, entities + invariants) ──→ 直接寫入 SQL / Migration / Model 檔
  │   ├─ invoke Backend Lead (`TypeName: "self"`, contracts + invariants) ─→ 直接寫入 API / Action / 單元測試檔
  │   └─ invoke Frontend Master (`TypeName: "self"`, contracts.dto + UI) ──→ 直接寫入前端 UI 元件與 API 串接檔
  │   *(各專家獨佔路徑直接寫盤，詳見上方鐵律)*
  │
Step 2.5: ⚡ 0-Token 確定性快篩門禁 (Pre-Review Deterministic Sieve — 耗時 <0.5s, 0 Token)
  ├─ 主代理人檢查工作區並執行實際存在的靜態門禁（不存在的腳本自動跳過，嚴禁呼叫不存在的 `stage_runner.py`）：
  │  • 若有 `scripts/local_guard.py`：`python scripts/local_guard.py --git`（已內建呼叫 `ast_guard.js`，無需另跑）
  │  • 若有 `scripts/ui_audit.py` 或 `7-Phase-Agentic-Workflow/scripts/ui_audit.py`：`python <ui_audit.py> <目標路徑> --check --threshold 80`
  └─ ❌ 若任一攔截 (TODO、生產接縫 INV_VERIFY_03、硬編碼金鑰、Laravel Property Shadowing、過度工程)：
     ──→ 短路拦截！不喚醒審查子代理人，直接針對違規檔案局部修正！
  │
Step 3: invoke Unified Adversarial Auditor (`TypeName: "research"`，三審合一)
  ├─ 僅在 Step 2.5 100% 通過後啟動 **1 個** 唯讀審查子代理人，一次讀取全端變更檔案
  └─ 同步完成 Reviewer（跨層契約對齊 + Ponytail 審查）、Critic（BOLA/N+1/競態紅隊）、Auditor（BTC + SHARS + 垃圾測試獵殺）
  │
Step 4: Quality Gate & SHARS Delta Retry
  ├─ PASS → 主代理人執行真實測試驗證通過後結案
  └─ REJECT → 啟動【單點局部修正 (Targeted Delta Retry)】：
              僅針對 `REWRITE_TARGET: [DB | Backend | Frontend]` 失敗的單一檔案進行外科手術修補（最多 1 輪重試；連續 2 次未收斂即刻觸發 `INV_VERIFY_05` 物理回滾並向人類 Escalation）
```

---

## 子代理人 System Prompts (內建 Caveman 緊湊協議 ＋ Ponytail 七階梯)

全域子代理人共通紀律：
- 強制啟用 `caveman lite` 模式——刪除客套話、填充詞與過渡語，直接輸出結構化結論。嚴格遵守 **Ponytail 精簡代碼七階梯**（1. YAGNI ➔ 2. 現有重用 ➔ 3. 標準庫 ➔ 4. 原生平台特性 ➔ 5. 已裝依賴 ➔ 6. 單行簡潔 ➔ 7. 最小可行）。
- **子代理併發與拓撲硬上限 (`SubagentLimitGuard`)**：單回合併發上限 `MAX_CONCURRENT_SUBAGENTS = 3`（Step 2 恰為 DB + Backend + Frontend 3 個並行上限），且嚴禁子代理遞迴派生孫代理（`EnableSubagentTools: false`，拓撲深度恆為 1）。
- **大輸出強制寫檔卸載 (`Filesystem Offloading`)**：當 Explorer 或研究子代理產出超過 40 行之調研資料時，強制卸載寫入 `<appDataDir>/brain/<id>/scratch/`，回傳主代理之訊息嚴格控制在 ≤20 行（僅含 Concept Tree 契約 + 路徑錨點）。
- **證據行號引用與報完即停契約 (`EVIDENCE & Stop Condition`，吸收自 DeepSeek-TUI `subagent_output_format.md`)**：所有子代理回報之發現或修改，必須附帶實際讀取/執行的精確行號錨點（`path/to/file:120-145`），嚴禁憑記憶腦補；輸出結構化報告後**立即停止 (`Stop condition`)**，嚴禁自行開闢新支線（唯一例外：遇致命阻礙填入 `BLOCKERS` 後停機）。
- **無 MCP 子代理之圖譜 CLI 回退 (`Graph CLI Fallback`，吸收自 codebase-memory-mcp `#2839`)**：當子代理未掛載 MCP 圖譜工具時，具備 Shell 權限之子代理可直接執行 `python scripts/loop_graph.py --map --focus <target>` 或 `--diff-impact` 取得跨層衝擊半徑；唯讀 `Explorer` 則直接讀取主代理傳入之 `loop_graph.py` 輸出。

> **完整 5 角色 System Prompt 範本**（Explorer、DB Architect、Backend Lead、Frontend Master、Unified Adversarial Auditor）：執行對應 Step 時按需讀取 [references/role-prompts.md](references/role-prompts.md)，避免常駐重複佔用主上下文。
