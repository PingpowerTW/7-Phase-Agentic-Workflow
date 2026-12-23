---
name: code-review
description: "Phase 5 六維度程式碼審查（正確性/防禦性/OWASP 密鑰/架構/Ponytail/Anti-Slop）。觸發：/review, code-review, 程式碼審查, defensive-coding, 資安審查, secret-scanner, architecture-checklist, 全域掃描矩陣."
---

# 🔍 Code Review — Phase 5 全維度對抗審查 (6-in-1 Unified Edition)

> **核心理念**：單次讀取變更檔案，一次完成「正確性、防禦性邊界、OWASP 資安與密鑰、架構狀態契約、Ponytail 精簡度、前端 Anti-Slop」六維度審查。
> **Confidence Gate**：僅報告 **>80% 確信** 的真實問題；跳過未修改區域的風格偏好；同類問題強制合併報告。
> **Evidence Contract**（吸收自 REA）：每則發現必附 `evidence:`（`檔案#L行` 或指令輸出）；無法證實的推測寫入 `unknowns:`，嚴禁混入結論。
> **Incremental & Anti-Loop Gate**：二輪複審僅針對新提交之 Incremental Diff 驗證（最多 2 輪即強制收斂）；對已標註刻意捷徑（`shortcut:` 或 `ponytail:`）且未超出預期負載上限、或已附理由豁免（Wontfix）之項目，嚴禁重複報警。
> **Session Commit Anchor & Opened-Source Citation**：任務結尾複審以本會話全部提交作為固定基準（免重複詢問起始點）；引用任何檔案、行號或外部 URL 僅限本會話實際讀取/開啟過者，嚴禁編造連結或錨點。
> **Zero-Checkout Bare Diff & Three-Question Blind Audit（吸收自 `agent-autoloop`）**：審查外部或不可信來源 PR 時，嚴禁 checkout 分支或執行 PR 內代碼/hooks/測試，僅從裸 Git 物件 (`git log --remerge-diff --no-ext-diff --no-textconv head --not main`) 抽取純文字快照並錨定 `main` 分支之審查規範。審查核心變更時強制回答盲審三問：**① 被改動的函式還有誰在呼叫？ ② 外部接合處是否有真實執行紀錄？ ③ 同類問題在別處是否還存在？**
> **Cross-Group Numbering & Load Posture（吸收自 Ponytail 5 `#523`, `#1061`）**：報告開頭必須宣告「預期負載假設（單人工具 vs 多人高併發）」，且所有發現跨嚴重度群組採用**全局連續編號 (`1., 2., 3.`)**，方便開發者直接下令「修 2 和 4」。
> **Review Depth Tiers & `Pre-existing` Isolation（吸收自 Claude Ship Code Review）**：依風險自動選深度——`Quick`（文件/設定/≤30 行局部修補：僅查密鑰、契約破壞與 Ponytail）、`Standard`（一般功能/修復：完整六維度）、`Deep`（`auth`/`billing`/`migrations`/核心腳本/跨模組重構：強制盲審三問 + 全呼叫端追蹤 + 提出具體觸發反例才報 🔴）。與本次 Diff 無關的舊債一律標註 `[Pre-existing]` 並隔離至備註區，**嚴禁要求本 PR 搭便車順手修**（守住 `INV_SCOPE_03`）。
> **Proof-First & Rule-Promotion**：UI 或狀態流變更優先審閱執行期證據（截圖、CLI 輸出或 Mermaid State Chart），而非只逐行讀 Diff；同類缺陷重複出現 `≥2` 次時，建議編譯為確定性檢查（`ast_guard.js` / `local_guard.py` / `loop_graph.py`），禁止僅在 `AGENTS.md` 或註解疊加文字警告。

## 📚 深度參考庫 (`./references/` 按需讀取)
- [`references/defensive-coding.md`](references/defensive-coding.md)：JS/TS/Python 空值、非同步與邊界修復範本
- [`references/security-owasp.md`](references/security-owasp.md)：OWASP Top 10、ggshield 密鑰正則與 Cloudflare AI/LLM/MCP 跨邊界威脅建模
- [`references/architecture-checklist.md`](references/architecture-checklist.md)：認證、狀態同步、CRUD 與快取設計清單
- [`references/shipped-artifact-audit.md`](references/shipped-artifact-audit.md)：發佈前產物稽核（bundle 密鑰、source map、SBOM、APK、部署偏移）

---

## 1. 資安與密鑰防護 (Security & Secret Scanner — CRITICAL)

- [ ] **零硬編碼機密 (Secret Scan)**：嚴禁在源碼、測試或 Log 中出現 API Key (`AIza...`, `sk-...`, `ghp_...`)、JWT Secret、DB 連線字串或私鑰；敏感設定一律走環境變數且 `.env*` 已列入 `.gitignore`（採 Shannon 熵值與 placeholder 降誤報，見 `references/security-owasp.md`）。
- [ ] **認證與授權 (AuthN / AuthZ)**：受保護路由具備 Middleware；資料讀寫強制檢驗資源所有權與多租戶隔離（防範 BOLA / IDOR 越權）；**欄位白名單更新 (Allowlist Update)**：PATCH/UPDATE 僅透過 Zod/Schema 顯式允許欄位（如 `.partial()`），防 Mass Assignment 篡改 `ownerId`/`role`；涵蓋 **Stripe/金流 Webhook 簽章驗證**、**Supabase Edge Function 不可盲信 `verify_jwt`**（`anon` key 可繞過）及 **CORS `*` + `credentials: true` 禁令**（詳見 `references/security-owasp.md`）。
- [ ] **注入與跨站防護**：100% 參數化查詢（禁字串拼接 SQL/NoSQL）；使用者輸入長度與型別經 Schema (Zod/Pydantic/FormRequest) 嚴格驗證；輸出具備 XSS 轉義與 CSRF 保護。
- [ ] **命令行與路徑安全**：禁止將未淨化輸入傳入 `shell=True` / `exec`（防 CWE-78）；**雙端 `realpath` 路徑比對**：驗證目錄 containment 前，目標路徑與 `ALLOWED_ROOTS` 兩側皆須先解析 symlink/junction（防 macOS `/var`/`/tmp` 等誤判與穿越）；**代理後 Rate Limit 歸因**：反向代理後方須設精確 hop 數 `trust proxy: <N>`（禁設 `true` 或共用代理 IP 計數）。
- [ ] **AI / Agent / MCP 信任邊界（Cloudflare Boundary-First）**：外部檢索內容（RAG/網頁/Issue）與模型輸出視為不可信輸入；工具呼叫須驗證「使用者意圖綁定 (Action-Binding)」防範 Confused Deputy；持久記憶防投毒；資安通報必附 Attacker ➔ Boundary ➔ Sink ➔ Impact 完整源碼證據鏈（純提示詞話術不構成邊界防護）。

## 2. 防禦性編程與正確性 (Defensive Coding & Correctness — HIGH)

- [ ] **Null / Undefined 防護**：外部 API 回傳、深層物件解構與鏈式存取必須使用 Optional Chaining (`?.`) 與 Nullish Coalescing (`??`)，禁止裸取屬性。
- [ ] **陣列與數值邊界**：存取 `items[0]` 前確認非空陣列；除法防範除以 0；金額/數量防範負數、NaN 與浮點數精度遺失；**邊界鄰值驗證**：每個門檻/上限皆檢查略低於與略高於門檻的輸入，依程式碼自身規則而非僅依工單範例判斷。
- [ ] **非同步與競態條件 (Async & Race Conditions)**：所有 `async/await` 具備明確錯誤捕捉與超時 (`timeout`) 機制；前端狀態更新與後端扣款/庫存寫入防範連點或併發 Race Condition（使用 Transaction / 冪等鍵 / AbortController）。
- [ ] **資源釋放**：檔案 Handle、DB 連線、Timer、Event Listener 與 WebSocket 於結束或組件卸載時確保關閉清理。

## 3. 架構契約與效能 (Architecture & Performance — HIGH)

- [ ] **前後端狀態與資料契約**：API Request/Response 欄位命名、錯誤格式與狀態碼前後端 100% 對齊；樂觀更新失敗具備回滾機制；表單提交期間鎖定按鈕防重複送出。
- [ ] **資料庫與查詢效能**：消除迴圈內查詢 (N+1 Query，強制 Eager Loading / Batch)；高頻查詢欄位具備複合索引；列表查詢強制分頁 (`limit/offset` 或 cursor)。
- [ ] **演算法與結構**：避免熱路徑上不必要的 $O(n^2)$ 巢狀迴圈（改用 `Map` / `Set` $O(1)$ 查找）；快取具備明確 TTL 與失效更新策略。

## 4. Ponytail 5 過度工程獵殺 (Simplicity & Anti-Bloat — MEDIUM)

掃描 Diff 中的非必要複雜度，能用更少代碼解決者直接標記：
- `delete:` 死代碼、未使用的彈性參數、投機性預留配置。
- `reuse:` 專案內已有相同功能的 helper 或元件（須點名既有檔案路徑）。
- `stdlib:` / `native:` 自造輪子但語言標準庫或平台原生（如 HTML/CSS/DB Constraint）已內建（若專案已有 House Component 則優先重用專案元件）。
- `yagni:` 僅有單一實作的 Interface/Factory、僅轉發一行的無意義 Wrapper。
- `merge:` 必須同步修改的近似複製貼上邏輯。
- `split:` 單一函式混雜多件無關職責（**僅按「職責」拆分，嚴禁只因行數長而拆出單次呼叫的碎裂短 helper**）。
- `shrink:` 可用標準內建語法（如 `Object.fromEntries`、列表推導式）單行精簡的冗長手寫迴圈。

## 5. 測試與前端品質 (Testing & UI/UX — MEDIUM)

- [ ] **測試無接縫 (`test-audit`)**：具備真實邊界測試；**零生產接縫**（禁止為測試在生產代碼 export 私有函式或加 mock 參數）；無 15 種垃圾測試模式（無斷言、測 Mock 本身）。
- [ ] **前端 Anti-Slop (`frontend-taste-v2`)**：禁止 `#6366f1` 萬用紫藍漸層、假數據、標題亂塞 Emoji、高度跳動 `h-screen`（改用 `min-h-[100dvh]`）；互動元件具備 `min-h-[44px]` 熱區、Loading Skeleton、Error 態與 `prefers-reduced-motion` 支援。

---

## 輸出格式 (Output Format)

```markdown
## 🔍 Phase 5 全維度程式碼審查報告

### 摘要與負載假設
- **審查檔案**：[檔案列表]
- **審查深度 / 負載假設**：`[Quick / Standard / Deep]` | `[單人本地工具 / 多租戶高併發服務]`
- **發現統計**：🔴 嚴重 (Must Fix) X | 🟡 警告 (Should Fix) X | ✂️ Ponytail 可精簡 -N 行

### 🔴 嚴重問題（資安漏洞 / 崩潰風險 / 契約破壞）
1. `[檔案:行號]` **[類別]**：問題描述與觸發條件 (`evidence`) ➔ **最小修復建議**

### 🟡 警告（防禦性邊界 / 效能 N+1 / 錯誤處理缺失）
2. `[檔案:行號]` **[類別]**：問題描述 (`evidence`) ➔ **最小修復建議**

### ✂️ Ponytail 5 精簡清單（過度工程獵殺，延續全局編號）
3. `[檔案:行號]`: `<delete|reuse|stdlib|native|yagni|merge|split|shrink>` 欲砍除內容 ➔ 替換方案（預計淨減 `-N` 行）

### 📌 Pre-existing（既有問題，本 PR 禁搭便車）
- `[檔案:行號]` `[Pre-existing]` 既有舊債摘要（僅供後續獨立任務追蹤）

### ❓ Unknowns（未證實、需人工確認）
- 推測內容 ➔ 驗證方式
```
