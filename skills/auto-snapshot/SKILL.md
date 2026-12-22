---
name: auto-snapshot
description: "本地持久化 AI 記憶引擎（snapshot/handoff/recover/decision）。觸發：/snapshot, /recover, auto-snapshot, 快照, 存檔, 恢復記憶, 交接, 記錄決策, resume."
---

# ⚡ auto-snapshot — 7-Phase 本地持久化記憶、交接與恢復引擎 (5-in-1 Edition)

> **核心理念**：雙軌記憶架構——微觀事件寫入 `.agent/SNAPSHOT.jsonl`（Append-Only SHA-256 Merkle 鏈），宏觀現況同步至 `STATE.md`（活體狀態脊椎）。

---

## 1. 五大快照時機與標準指令 (Capture & ADR Decision Logging)

| 類型 | 觸發時機 | 標準執行指令 |
|:---|:---|:---|
| **`milestone`** | 完成功能、修復 Bug 或通過 Phase 5 | `auto-snapshot capture milestone "變更摘要" --files "a.ts,b.ts" --tags "feat"` |
| **`decision`**<br>*(ADR 決策)* | 做出技術選型、架構取捨或安全規範定案 | `auto-snapshot capture decision "決策標題" --decision "Context: <背景>; Decision: <定案>; Valid: <YYYY-MM-DD>~current; Rejected: <被否決方案> (<原因>); Trade-offs: <取捨>" --tags "arch,adr,branch:<name>"` |
| **`handoff`**<br>*(Session 交接)* | 完成階段準備開新對話、或上下文達 75%–85% 高水位 | `auto-snapshot capture handoff "進度總結" --completed "已完成" --in-progress "進行中" --pending "待辦" --next-action "下一步"` |
| **`phase_switch`** | 跨 Phase 切換（如 Phase 3 規劃 ➔ Phase 4 實作） | `auto-snapshot capture phase_switch "Phase 3 -> 4" --summary "規格已鎖定"` |
| **`periodic`** | 長對話超過 15 輪之自動安全備份 | 自動觸發，防止意外中斷失憶 |

> **雙軌同步鐵律**：每次執行 `milestone` 或 `handoff` 時，必須同步更新根目錄 `STATE.md` 的 `Last run` 時間戳記、`High Priority` 與 `Watch List`，讓下次新對話能以 0 探索成本瞬間掌握全局。處於 Git Worktree 或特性分枝時，領域標籤應置於 `--tags` 首位（`tags[0]` 決定語意分桶）再附帶 `branch:<name>`（Worktree 再加 `worktree:<basename>`），避免未合併 WIP 污染主線恢復。

---

## 2. 新對話恢復與健康檢查 SOP (`context-recovery` + `work-resume-sop`)

當開啟新對話、使用者輸入 `/recover`、或說「繼續 / 繼續處理 / resume」時，依序執行以下 3 步：

1. **瞬間載入本地記憶（YOCO + LSA 三段式語意桶 + SWA Bounded Replay 免盲目探索）**：
   - **Global Block State（全域共享錨點）**：先讀 `STATE.md` 掌握當前進行中任務與觀察清單（如 DeepInfer YOCO Layer 20 全域 KV，跨 Session 持久複用）。
   - **LSA 三段式快照召回（`J_i = Sink ∪ Ward-Bucket-Top-k ∪ SWA-Window`，arXiv:2610.42147v2）**：執行 `python scripts/capsule.py recover --query "<當前任務關鍵字>"`（或 `auto-snapshot recover --query "<當前任務關鍵字>"`）：
     1. **Sink ($n_{\mathrm{sink}}=2$)**：固定保留專案最初的根基架構與核心契約快照；
     2. **Long-Range Ward 語意桶 ($\text{Top-}k=4$)**：將中段歷史快照經 Engram 64 維 L2 歸一化後，以 **Ward 最小變異數法（Ward's Method, $n_b^{\max}=8$）** 聚類成語意桶，僅對桶質心 $c_b$ 評分並展開最相關的遠程踩坑決策（次線性成本，嚴禁全量重讀歷史 JSONL）；
     3. **SWA Window ($n_w=5$)**：固定保留最近活躍滑動視窗快照。
     若顯示 `✅ 本地記憶覆蓋查詢`，直接採用本地記憶，跳過遠端檢索以節省 40%~50% Token。
   - **召回截斷與小視窗精裝 (`agentmemory` v0.9.37–38)**：若召回觸及上限被截斷或外部後端失敗，須明確回報截斷/失敗狀態（嚴禁默認已取得完整記憶）；低 Token 預算下優先保留 `<cue, lesson, file-anchor>` 高證據片段而非長篇敘述。
2. **工作恢復健康快檢 (Work Resume Health Check)**：
   - 在動手寫新代碼前，先確認 `git status --short` 工作區是否乾淨，並對受影響範圍跑一次輕量門禁（如 `python scripts/local_guard.py --git` 或既有單元測試），確認基準線為綠燈後再繼續未完成任務。
3. **報到格式（控制在 8 行內）**：
   - 簡報：`[上次完成項目] ➔ [工作區健康狀態] ➔ [本輪即將執行的 Next Action]`，隨即開工。

---

## 3. 情節壓縮與 SHA-256 Merkle 審計鏈

- **C1 / N1 壓縮防線**：累積超過 200 筆快照觸發壓縮前，必須確保當前任務已閉環 (**C1**) 且非處於連續報錯卡死狀態 (**N1**)，避免將錯誤試錯過程寫入長期記憶（如 `memory-engine` Supabase）。
- **防篡改校驗**：執行 `auto-snapshot verify` 可遍歷校驗 JSONL 的 `prev_hash -> hash -> merkle_root` 雜湊鏈完整性。
- **寫入前隱私脫敏與 Worktree 隔離**：寫入快照前必先遮罩巢狀 `<private>...</private>` 區塊、URL 內嵌帳密（`<scheme>://<user>:<password>@`）、PEM 私鑰區塊與 Token（以 `[REDACTED]` 取代）；恢復時 `--query` 僅填任務關鍵字（禁塞 `branch:` 免誤判本地覆蓋），再依回傳 `tags` 的 `branch:<name>` 隔離並行分枝狀態，取代舊決策時於 `--decision` 註記 `Supersedes: <舊標題>` 與 `Valid / Rejected` 脈絡（完整規範見 [references/memory-hygiene.md](references/memory-hygiene.md)）。

---

## 4. Harness² 雙層遞迴自進化經驗庫 (`EXPERIENCE.md` 領域動態掛載)

為避免直接改寫全域 `AGENTS.md` 或核心 `SKILL.md` 造成基底 ($H_0$) 肥胖污染，系統採用 **「基底不變 ($H_0$)、領域經驗動態合成 (Compose)」** 的自進化架構：

1. **自動閉環進化 (Auto-Evolve on Recovery)**：
   - 透過 `python scripts/reflexion.py run "<cmd>"` 執行測試或任務時，若指令「先失敗、後修復通過 (Exit 0)」，系統自動將剛才的診斷提煉為 `<cue, lesson, evidence>` 三元組，寫入 `.agent/library/<domain>/EXPERIENCE.md` 並更新 `.agent/library/INDEX.md`。
2. **主動提煉工作流進化法則與 Agensh Typed Notes (`evolve`)**：
   - 當發現某領域的新工具技巧、對帳驗收護欄，或平行子代理人探明死胡同 (`DEAD_END`) / 底層事實 (`VERIFIED_FACT`) 時，執行：
     `python scripts/reflexion.py evolve --domain <frontend|testing|backend|...> --type <LESSON|DEAD_END|VERIFIED_FACT|CLAIM> --cue "觸發情境或錯誤特徵" --lesson "下次工作流應自動採取的防呆步驟/死路阻斷指引" --evidence "實證改善結果 (禁止塞入假評分通過字眼)"`
3. **跨任務動態掛載 (`compose`)**：
   - 進入新任務或攔截錯誤時，執行 `python scripts/reflexion.py compose --domain <domain> [--type <DEAD_END|VERIFIED_FACT|CLAIM|LESSON>] [--query "<關鍵字>"]`，按需載入該領域過去進化出的至多 5 條精煉法則（含 `[DEAD_END]` 死路防踩踏筆記），實現 **0 權重更新、0 全域提示詞膨脹** 的持續自我進化。

