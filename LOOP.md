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
- Task Lock (Multi-Session): For tasks >3 sub-steps or spanning sessions, use an immutable JSON checklist (`scratch/tasks.json` or `.agent/tasks.json`, never repo root; `"passes": false` → `true` only after `verify` passes; see `promptcraft` §6).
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

## Elastic Compute Routing (彈性推理算力分級與阻尼收斂)
- **分級算力路由表**：依任務風險與變更半徑動態配置推論與驗證深度，禁止簡單任務套用重型審查或高風險任務裸奔直出：

| Tier | 適用情境 | 等效深度 | 路由與門禁策略 |
| :--- | :--- | :---: | :--- |
| **Tier 0** | 純問答、typo、單檔 `≤ 20` 行非核心微調 | $K=0$ | Flash/預設直出、免快照/免改 `STATE.md`、免跑 BTC/SHARS，僅過 `local_guard.py --git` |
| **Tier 1** | 1–3 檔常規功能開發或局部修補 | $K=1$ | 單輪 Maker→Checker（`Fail-Before-Pass`）+ `local_guard.py --git` |
| **Tier 2** | 跨模組（4–8 檔）或核心邏輯改動 | $K=2$ | 規劃與實作分離（New Session 切 Flash 實作）+ 邊界對抗測試 + `loop_graph.py --impact` + `local_guard.py --git` |
| **Tier 3** | 安全/架構/金融/高不確定性或敏感路徑 | $K \ge 3$ | `/spec` 釐清 + `trust-governor`（BTC/SHARS/DSpark 動態截斷）+ `/review` 或 `/teamwork` 對抗審查 |

- **阻尼收斂原則 (Damped Sub-steps)**：受 `arXiv:2605.23872` ODE 阻尼子步長啟發，Strike 1 進入第 2 輪修補時，diff 變更半徑必須嚴格遞減（僅修根因最小切片、禁順手重構無關行）；若第 2 輪 diff 反而膨脹或連續兩輪無新物理事證（AST/測試結果無變化），視同發散並直接觸發兩振熔斷。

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

## Native Swarm Protocol (多軌並行安全網)
- **顯式觸發與異質配比**：僅於使用者顯式輸入 `/swarm` 時啟動（嚴禁自動啟動）；預設配比為 **`2–4 Hydrogen Workers : 1 Neon Verifier`**（`waiting` 休眠 0 Token，僅 `@name` 喚醒計費）。Coordinator 派工前先跑 `python scripts/loop_graph.py --map` 劃清軌道與依賴邊界。
- **NCM 共享契約 Brief**：每個 Worker 的公開 `brief` 必須包含 `Result`（交付目標）、`Shared Interfaces`（Concept Tree 契約）、`[CLAIM: <owned paths>]`（獨佔檔案範圍）與 `Proof`（驗收命令）。Worker 回報採 Agensh `[CLAIM]` / `[DEAD_END]` / `[VERIFIED_FACT]`（≤15 行摘要，嚴禁在留言板貼整檔代碼）。
- **`workspace: "share"` 隔離與 Merge-before-Kill**：可獨立建置或有交叉風險之軌道強制使用 `workspace: "share"`（獨立 Git working copy）。因 `kill` 會永久刪除獨立工作區，**嚴禁先 kill 後合併**——必須嚴格依序執行：`分軌驗證 → 合入主工作區 → 跑整合測試 → kill`。
- **0-Token Sieve 先篩與 `gate.yaml` 分批合入**：Worker 完成後須於各自 `share` 工作區內跑 `python scripts/local_guard.py --git` 並貼上 `🧾 [GUARD-RECEIPT]`（或由 Coordinator 切入該 `share` 路徑執行）；合入主工作區後 Coordinator 再重跑一次把關。遇**品質違規 BLOCK**（金鑰／TODO／接縫）退回 `@<worker>` 修正；遇**敏感路徑 Denylist BLOCK**（`migrations/**`、`auth/**`、`billing/**`）**禁止退回重試**，直接向人類 Escalation 事前授權。多軌總變更若超過 `gate.yaml` `maxFiles: 8`，須按軌道**分批合入並提交（每批 ≤8 非文檔檔）**或事前向人類 Escalation。
- **兩振熔斷 (`INV_VERIFY_05`)**：單一軌道經 `Neon Verifier` 打回連續 2 輪未收斂，立即停止該軌修補、記錄 `[Reflexion]` 並向人類 Escalation，防止多代理並行重試雪崩消耗額度。
