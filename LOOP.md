# LOOP.md — AI 優化 Workspace Loop Specification

This file documents the autonomous and assisted loop operations for the AI optimization workspace.

## Active Loops

### Daily Triage (L1 — Report Only)
- Cadence: 1d
- Tool: `python scripts/loop_drift.py`
- State: `STATE.md`
- Mode: Report-only. Audits architecture drift, code-test co-evolution, gate.yaml compliance, and secret leaks.

### Feature / Refactor Babysitter (L2 — Assisted)
- Cadence: On-demand (e.g. `/agy-studio` or task trigger)
- Strategy: Isolated Git Worktree per task
- Maker/Checker: Implementer creates diff; Verifier enforces Falsification Discipline.
- Hard Gates: `gate.yaml` (physical denylist) & `invariants.yaml` (system invariant matrix).

## Safety & Invariants Gates
- Mechanical enforcement via `gate.yaml` & `invariants.yaml`
- Path denylist: `.env*`, `credentials/**`, `secrets/**`, `auth/**`, `billing/**`, `migrations/**`
- Invariants protocol: Safety (no secrets, path sanitization), State (monotonic timestamp, C1/N1 closed-loop), Scope (max 8 files, code-test parity)
- Checker Falsification Discipline: Verifier must probe at least 1 adversarial boundary counter-example; reject on any invariant breach.
- Default auto-merge: Disabled (requires human review)

## Stall Detection & Circuit Breaker (兩振硬熔斷與口語反思閉環)
- **Two-Strike Condition (`INV_VERIFY_05` & `INV_VERIFY_06`)**:
  - **Strike 1 (初次未收斂)**：禁止盲目重試，必須先產出三段式口語反思 (`[Reflexion] 錯誤假設 | 根因定位 | 修正策略`) 始可進入第 2 次嘗試。
  - **Strike 2 (兩振出局，`max_attempts: 2`)**：若連續 2 次修復未收斂，嚴禁第 3 次向前修補。
- **Circuit Breaker Action**:
  1. 立即於 0.05 秒內執行物理回滾 (`python scripts/local_guard.py --rollback --reflexion "<反思>"`)，抹除失敗代碼與毒化上下文，並沉澱至 `.agent/eval_incidents.jsonl` 與 `.agent/SNAPSHOT.jsonl`。
  2. 激活 `loop-budget.md` 之緊急停止標記 (`loop-pause-all: true`)。
  3. 強制落實 N1 阻斷：禁止封裝長期里程碑快照或執行記憶蒸餾，防止錯誤經驗污染長期知識庫。
  4. 手動更新 `STATE.md` Watch List 並向人類操作員請求協助（Escalate to Human）。

## Governance & Architecture
- **Architecture Knowledge Graph (`scripts/loop_graph.py`)**:
  - 全庫確定性 AST 與政策拓撲掃描：`python scripts/loop_graph.py --scan` (產出 `graph.json`, `graph.html`, `GRAPH_REPORT.md`)
  - 改動衝擊半徑分析：`python scripts/loop_graph.py --impact <file_path>` (計算下游被波及的模組與測試)
  - 核心神節點監控：`python scripts/loop_graph.py --god-nodes`
- **Fleet Registry & Tool Scoping**: 依據 `fleet-registry.md` 實施最小權限代理人分工。
- **Memory Tiers**: 依據 `memory-tiers.md` 維護 L1 (Working), L2 (Episodic), L3 (Semantic) 記憶架構。
- **Budget policy**: `loop-budget.md`
- **Run history log**: `loop-run-log.md`
- **Kill switch**: `loop-pause-all` flag in `loop-budget.md`

## Procedural Caching (三次重複即編譯 / CPU-ARC Protocol)
- **觸發門檻 (Rule of Three)**：僅限同構推理任務（equirational）重複執行 `≥ 3` 次且具明確可參數化輸入／輸出；一次性功能開發、開放式架構設計、探索性除錯**禁止套用**（避免 13x–84x 建構成本倒虧）。
- **四步靜態編譯流水線（零向量庫終態）**：
  1. **Compile（強模型）**：抽離可變參數定義 Schema，將推理邏輯編譯為純 Python 標準庫腳本（直接落地 CPU-ARC §2.2.3 靜態編譯終態，禁架設常駐 Embedding / Vector DB）。
  2. **Perturb（擾動驗證，借鏡 §3.2）**：對已通過範例執行至少 2 組語句改寫 + 邊界參數替換測試，防止規則過擬合單一範例。
  3. **Gate & Approve（安全門禁與分層存放）**：執行 `python scripts/local_guard.py --git` 通過 `gate.yaml` 檢查，並經人類確認後始可納入工具庫（業務編譯產物依歸屬放於對應 L3 專案目錄，嚴禁混入 L1 根目錄 `scripts/`）；嚴禁無人審核自動執行生成程式碼。
  4. **Invoke（低成本調用與入口驗證）**：後續由小模型（Flash Lite / 本機 Laya）負責參數抽取，CPU 決定性執行腳本；腳本入口端須以純程式碼對小模型抽出的 JSON 參數做確定性 Schema／型別／範圍與路徑正規化驗證（禁 `shell=True`、禁 `..`），驗證失敗或遇到結構不符／低信心輸入時即拒跑並 Fallback 回強模型。
- **失效條件 (Invalidation)**：當上游規格／依賴變更或連續 2 次驗證／執行失敗時強制失效，須重新編譯或移除舊腳本。
