# AGY Studio — 全端三軌原生 `/swarm` 協作協定

> **啟用條件**：僅當使用者**顯式輸入 `/swarm`** 且屬全端多軌任務時載入執行；未顯式觸發時維持預設 `invoke_subagent` 模式。

---

## 1. 角色拓撲與異質模型綁定（3 Hydrogen Workers + 1 Neon Verifier）

| 角色 / Roster Name | 模型綁定 | Workspace 模式 | 職責與獨佔邊界 |
| :--- | :--- | :--- | :--- |
| `coordinator`（主代理） | 當前對話模型 | `inherit` | 先跑 `loop_graph.py --map` 並鎖定 Level 0 Concept Tree 共享契約（`entities` + `contracts` + `invariants`），負責 0-Token Sieve、逐軌合入與 Merge-before-Kill |
| `db-worker` | `Hydrogen` | `share` | 訂閱 `entities`；直接撰寫 Schema / Migration / Model（Ponytail 原生約束優先） |
| `backend-worker` | `Hydrogen` | `share` | 訂閱 `contracts`；直接實作 API / Service / 邊界測試（禁 N+1 與 BOLA） |
| `frontend-worker` | `Hydrogen` | `share` | 訂閱 `contracts.dto`；直接實作 UI 元件與真實 API 串接（附外觀 / 行為 / 持久化檢查） |
| `auditor-verifier` | `Neon` | `inherit`（唯讀） | **Goldfish 三審合一**（Reviewer + Critic + Auditor）：於合入後執行跨層契約、紅隊壓力與 `test-audit` 盲審 |

---

## 2. Brief 契約與 Agensh 回報規範

Coordinator 於 `swarm(action: "add")` 發送之公開 `brief` 必包含四項：
1. **Result**：本軌應交付的可運行結果。
2. **Shared Contract**：鎖定後的 Concept Tree 片段（`entities` / `contracts.dto` / `invariants`）。
3. **Ownership (`[CLAIM]`)**：明確列出允許修改之目錄或檔案，嚴禁越界修改他軌檔案。
4. **Proof**：本軌完成前必跑的測試或靜態檢查命令（且不許在留言板貼整檔代碼，僅貼 `≤15` 行 `[CLAIM]` / `[DEAD_END]` / `[VERIFIED_FACT]` 摘要）。

---

## 3. 0-Token Sieve 與順序 Merge-before-Kill（`DB → Backend → Frontend`）

1. **分軌 0-Token 快篩（不喚醒 `Neon`）**：Worker 完成後須於各自 `share` 工作區內執行 `python scripts/local_guard.py --git` 並回報 `🧾 [GUARD-RECEIPT]`（`frontend-worker` 加跑 `ui_audit.py --check --threshold 80`；或由 Coordinator 切入該 `share` 路徑執行）。遇**品質違規 BLOCK**（金鑰／TODO／接縫）直接 `@<worker>` 退回修正（不喚醒 `@auditor-verifier`）；遇**敏感路徑 Denylist BLOCK**（`migrations/**`、`auth/**`、`billing/**`）**禁止退回重試**，直接升級人類事前授權。合入主工作區後 Coordinator 再重跑一次 `local_guard.py --git` 把關。
2. **依序分批合入主工作區**：按依賴順序 **`db-worker` → `backend-worker` → `frontend-worker`** 將已過篩分支合入主工作區並跑整合測試；每批合入嚴守 `gate.yaml` 單批 `≤ 8` 非文檔檔（總變更超標時按軌道分批提交或事前向人類 Escalation）。
3. **Goldfish 跨層盲審與兩振熔斷**：全軌合入主工作區後，剝離推論過程（僅傳 Diff 路徑與 Concept Tree 契約），`@auditor-verifier` 執行一次三審合一與真實測試驗證。若同一軌道連續 2 輪未收斂，立即觸發 `INV_VERIFY_05` 停止該軌並向人類 Escalation。
4. **安全清理（Merge-before-Kill）**：確認所有變更已安全合入主工作區且整合測試通過後，始得執行 `swarm(action: "kill")` 清除 `share` 工作複本；**嚴禁未合入即 `kill`**。
