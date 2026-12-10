# Auto-Snapshot Memory Hygiene & Isolation

> 設計參考：`rohitg00/agentmemory` (Apache-2.0) 純吸收蒸餾（零常駐程序、零外掛依賴）。

---

## 1. Git Worktree 與分枝感知隔離 (`branch-aware`)

並行開發（如 `/swarm` `workspace: "share"` 或獨立 Git Worktree）時，若不同分枝共寫未標記的快照，會導致 WIP 狀態互串。

### 偵測方式

執行下列指令取得當前 Git 拓撲：

```bash
git rev-parse --git-dir
git rev-parse --git-common-dir
git rev-parse --abbrev-ref HEAD
git rev-parse --show-toplevel
```

- 將 `--git-dir` 與 `--git-common-dir` 解析為絕對路徑後比對：若兩者不同，代表處於獨立 **Worktree**（`isWorktree = true`），主倉庫根目錄為 `commonDir` 的上層目錄。

### 寫入與恢復規範

| 操作 | 隔離規則 | 範例 |
| :--- | :--- | :--- |
| **寫入 (`capture`)** | 領域標籤必須置於首位（`core.ts` 依 `tags[0]` 做語意分桶），再附加 `branch:<name>`；若為 Worktree 再附 `worktree:<basename>` | `--tags "feat,branch:feat-auth,worktree:wt-auth"` |
| **恢復 (`recover`)** | `--query` 僅填任務／主題關鍵字（**嚴禁**填入 `branch:`，否則 `isContextSufficientLocally()` 會因泛用詞 `branch` 誤判為本地覆蓋）；依回傳快照 `tags` 的 `branch:<name>` 人工／腳本過濾，或於獨立 Worktree 各自維護 `.agent/SNAPSHOT.jsonl` 至合併 | `--query "auth OAuth"` |
| **合入 (`main`)** | 僅在分枝通過驗證並合併後，才補發一筆領域標籤置首且不帶暫存 `worktree:` 的 `milestone` 快照至主線 | `auto-snapshot capture milestone "完成 auth 合併" --tags "feat,branch:main"` |

---

## 2. 寫入前多層隱私脫敏清單 (`privacy`)

任何文字寫入 `.agent/SNAPSHOT.jsonl`、`STATE.md` 或執行 `auto-snapshot capture` 前，必須依序完成以下 4 層脫敏（禁止依賴外部服務）：

1. **巢狀 `<private>` 區塊遮罩**：
   - 成對 `<private>...</private>`（含巢狀層）一律從最外層整段替換為 `[REDACTED]`。
   - 若出現未閉合的 `<private>` 開頭標籤，自該標籤起至字串結尾一律遮罩為 `[REDACTED]`。
2. **URL 內嵌帳密移除**：
   - 凡 `<scheme>://<user>:<password>@<host>`（例如 `https://`、`postgres://`、`redis://` 等），將 `user:password` 替換為 `[REDACTED]`（保留協定與主機名以便除錯）。
3. **PEM 私鑰區塊清除**：
   - 凡 `-----BEGIN <TYPE> PRIVATE KEY-----` 至對應 `-----END <TYPE> PRIVATE KEY-----`（含未閉合區塊），整段替換為 `[REDACTED_PRIVATE_KEY]`。
4. **Auth 標頭、API Token 與 `.env` 機密值清除**：
   - `Bearer <token>`、`api_key=<val>`、`auth_token=<val>`、`password=<val>` 與各類雲端／LLM 金鑰前綴（如 `sk-*`、`ghp_*`、`AIza*`、`AKIA*`、JWT），一律改寫為 `<key>=[REDACTED]` 或 `[REDACTED]`，嚴禁明文落盤。

---

## 3. 決策時效與否決替代方案格式 (`temporal-graph`)

傳統快照只記錄「選了什麼」，導致後續新對話重新提案已被否決的舊方案。`decision` 快照統一採用結構化欄位：

```text
Context: <問題背景>; Decision: <定案方案>; Valid: <YYYY-MM-DD>~current; Rejected: <被否決方案> (<否決原因>); Trade-offs: <取捨後果>
```

### 取代規則 (`Supersedes`)

- 當架構決策隨時間推翻或調整時，**不改寫舊快照**（維持 Merkle 鏈只增不減），改為新增一筆 `decision` 快照：
  - 在 `--decision` 開頭標註 `Supersedes: <舊決策標題>`。
  - 更新新決策的 `Valid: <YYYY-MM-DD>~current`，並在 `Rejected` 說明舊方案退場原因（例如套件升級、效能瓶頸或安全限制）。
