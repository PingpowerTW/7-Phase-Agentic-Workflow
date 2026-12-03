---
# promptscript-generated: 2026-10-03T12:03:42.557Z | source: .promptscript/7phase.prs | target: claude
name: "promptcraft"
description: "Advanced Meta-Prompting, Plan-and-Execute, Reflexion & LLM-as-a-Judge Eval"
---

# PromptCraft — 高階 LLM 提示詞工程與 Agentic 認知架構

> **核心理念**：提示詞即代碼 (Prompt as Code) ＋ 認知架構即提示 (Cognitive Architecture as Prompt)。
> 專為先進大型語言模型（LLM）設計，透過結構化編排、YAML Frontmatter、XML 標籤隔離、語意 Token 壓縮與 LLM-as-a-Judge 驗證矩陣，產出生產級系統提示詞與自主 Agent 提示藍圖。

---

## 🎯 何時使用 (When to Use)

- 使用者輸入 `/promptcraft` 或提及「優化提示詞」、「寫提示詞」、「系統提示詞」、「Prompt 工程」、「Meta-Prompting」。
- 需要為 Agent 構建具備 Plan-and-Execute、Reflexion 反思迴圈或多角色協作提示詞。
- 需要大幅降低 Prompt 的 Token 消耗（Token Compression 30%~50%），同時確保模型嚴格遵循約束。
- 建立符合 `prompts/shared/prompt-schema.json` 規範的跨技術棧 `.prompt.md` 檔案。

---

## 🔄 5 階段處理流水線 (The 5-Stage Pipeline)

```mermaid
graph TD
    A[原始需求 / 粗糙 Prompt] --> B[Phase 1: 需求解構 Deconstruct]
    B --> C[Phase 2: 特徵提取 Extract]
    C --> D[Phase 3: 結構化生成 Generate]
    D --> E[Phase 4: Token 語意壓縮 Compress]
    E --> F[Phase 5: LLM-as-a-Judge 閉環驗證]
    F --> G[生產級系統提示詞 / .prompt.md]
```

---

## 🧠 核心 Agentic 提示模式 (Agentic Patterns)

### 1. Plan-and-Execute 解耦模式 (Separation of Planning and Action)
- **Planner Prompt**：將目標分解為 3–8 個獨立、可驗證的具體行動步驟（以動詞開頭，定義預期產出）。
- **Executor Prompt**：專注執行單一步驟，並回傳結構化 `STATUS: [COMPLETE | PARTIAL | FAILED]`。

### 2. Reflexion 自我反思修正迴圈 (Self-Critique Loop)
```
┌──────────────────────────────────────────────────────────┐
│                   REFLEXION LOOP                         │
│  1. ACTOR: 產出初步解答/代碼                              │
│  2. EVALUATOR: 依據邊界與測試執行結果評判 (Fail/Pass)        │
│  3. REFLECTOR: 分析失敗根因並總結教訓 (Episodic Memory)    │
│  4. RETRY: 帶入教訓重新生成，直至通過或達到上限 (Max 2)      │
└──────────────────────────────────────────────────────────┘
```

### 3. Meta-Prompting 自動優化技術 (Prompt-Optimizer Agent)
利用 Meta-Prompt 引導模型自我迭代優化提示詞：
```text
你是一位世界級的 Prompt 架構師。
給定【原始提示詞】與【失敗案例】，請：
1. 診斷模型產生幻覺或偏離約束的具體原因。
2. 增加針對性的 Negative Constraints 與少樣本範例 (Few-Shot)。
3. 輸出改進後的高資訊密度提示詞，並保持 Token 體積最小化。
```

### 4. 文字梯度自動微分優化 (Textual Gradient Descent, Inspired by AdalFlow & TextGrad)
仿造 PyTorch autograd 計算圖，將提示詞當作可微參數 `Variable(prompt, requires_grad=True)` 進行反向調優：
- **前向傳播 (Forward)**: $Y = \text{LLM}(X; \text{Prompt})$ 生成初步解答。
- **損失評估 (Loss)**: $\mathcal{L} = \text{Evaluate}(Y, Y^*)$，計算輸出與 Rubric/測試案例之落差與失敗特徵。
- **反向傳播 (Backward Textual Gradient)**: 驅動評估模型生成結構化「文字梯度」$\nabla_{\text{Prompt}} \mathcal{L}$，指出導致失敗的語義語句與權重偏誤。
- **參數更新 (Optimizer Step)**: 依據文字梯度精準改寫 System Prompt，取代人工隨機猜測試錯，實現提示詞的自動工程收斂。

### 5. Agentic 認知錨點、反白熊效應與剪枝 (Leading Words & Anti-Negation，吸收自 `mattpocock` / `addyosmani` / Anthropic Prompt Hygiene)
- **Leading Words（預訓練高槓桿錨點詞）**：將跨多句重複解釋的概念收斂為單一具強預訓練先驗的錨點詞（如 *tight loop*、*red-capable*、*seam*、*fog vs. ticket*），重複使用該詞彙而非重抄整段定義，以極少 Token 穩定喚起一致行為。
- **Anti-Negation（反白熊效應 / Positive Framing）**：用純禁令（「別寫冗長註解」）會將壞模式拉進模型注意力上下文；改寫正向目標（「只寫單行精簡註解」）。僅硬安全護欄保留負向禁止，且**必須成對附上正向替代行為**。
- **No-Op 剪枝、環境即快取與 Eval Reject Ledger**：逐句刪除模型預設已遵守的無效指示（No-Ops）；不重抄可從專案設定檔/目錄結構便宜查得的事實（僅快取未明寫的慣例與踩坑理由）；將評估失敗退件的 Prompt 改動紀錄於唯加帳本，避免重複嘗試無效微調。
- **過時催促與規則衝突稽核 (`Prompt Audit`)**：審查 `AGENTS.md` / `SKILL.md` 時，刪除為舊模型寫的驗證儀式詞（「再檢查一次」/`verify twice`）與徹底催促詞（「要非常徹底」/`be maximally thorough`，實證僅推升成本與無效工具呼叫、零準確率增益），並消解互相打架的規則。
- **Prompt Cache 前綴衛生 (`Cache Prefix Hygiene`)**：靜態規則永遠置前，時間戳、`STATE.md` 等動態狀態永遠置後；禁止在靜態前段插入易變值，避免單字變動使整段快取失效。
- **Train / Holdout 隔離爬山 (`Hillclimb`)**：迭代調優 Prompt/Skill 時，將「用來修改的練習案例」與「驗收用盲測案例」物理隔離，防止規則對特定案例過擬合（背答案）。

### 6. Anthropic 實戰高槓桿模式 (High-Leverage Patterns)
1. **JSON 不可變任務鎖 (`tasks.json` + `"passes": false`)**：單階段細步 >3 項或跨回合長任務，第 1 輪僅於會話暫存區（`scratch/tasks.json` 或 `.agent/tasks.json`，禁落工作區根目錄以免佔用 `gate.yaml` `maxFiles: 8` 配額，結案不提交）初始化 `tasks.json`（含 `id`、`task`、`verify`、`passes: false`）與進度日誌、不動手寫碼；禁以 Markdown 清單取代（防止模型順手合併／刪項）；每輪限執行 1 項，僅於真實跑過 `verify` 後始可將 `passes` 改為 `true`。
2. **資料在前、問題在後與先引原文 (`Data-First & Quote-First`)**：長文件／多檔資料一律置於 Prompt 最前（以 XML `<data>`/`<documents>` 隔離），問題置於最尾（實測品質最高 +30%），並要求「先逐條引用原文關鍵句／數字，再給結論」；資訊不足明確棄權（「資訊不足無法判斷」，禁止推估）。
3. **範例優先於規則堆疊 (`Examples > Rules`)**：固定產出格式或 Skill 約束超過 3 條即停手，改提供 3–5 個高品質 `<example>` 範例（實證準確率 72% → 90%）。
4. **`Be Ambitious` vs Ponytail 場景分流**：修 Bug／重構／基礎治理嚴守 Ponytail 最小路徑；從 0 到 1 建立 UI 儀表板、完整產品原型或提案時，主動下達 `Be ambitious`（超越基本款、補齊互動與邊界；註：此處放寬的是功能交付範疇，與 §5 禁用之思考催促詞 `be thorough` 不同），解除保守預設。
5. **兩段式「先廣後窄」搜尋 (`Broad-to-Narrow Fan-out`)**：研究／選型禁一開頭塞滿過細複合條件；Step 1 先用 3–4 組簡短寬泛關鍵字並行廣搜列出全候選池（8–12 項），Step 2 再套篩選條件漏斗收斂至 Top 3。
6. **Poka-Yoke 物理防呆 (`Hook / Deny > 全大寫喊話`)**：絕對禁區改以 `gate.yaml` / `local_guard.py` 或 Claude Code `permissions.deny` / `PostToolUse` Hook 強制阻斷，取代說明檔中的 `IMPORTANT!!!`；參考範本見 `references/claude-poka-yoke.settings.json`（複製至 `.claude/settings.json` 即可啟用；該檔攔截 `Read`/`Edit`/`Write`/`Grep`，若需防 `Bash` 讀取密鑰須另設 `Bash` 權限控管）。

---

## 📐 標準 `.prompt.md` 模板結構

```markdown
---
mode: 'agent'
description: '<簡明描述用途>'
version: '1.0.0'
tags: [<tags>]
stack: <python | react-typescript | fullstack | universal>
patterns: [role-playing, plan-and-execute, btc-calibrated]
eval_criteria: [faithfulness, zero-placeholder, type-safety]
---

# Role
精確定義角色定位與專家 Persona。

# Task
明確定義任務範疇與交付目標。

# Invariants & Rules
- 硬性規則 (Strict Rules)
- 禁止事項 (Negative Constraints / Forbidden)

# Output Format
定義清晰的標題、檔案路徑與程式碼區塊格式。

# Good Examples (Few-Shot)
放 2–3 個理想輸出範例（優先於冗長格式規則）。

# Data Placement
長參考資料置於 `<data>...</data>` 最前方，提問置尾並要求先引用原文。
```

---

## ⚖️ LLM-as-a-Judge 多維評估量表 (Evaluation Rubric)

在驗收 Prompt 產出或 Agent 代碼時，採用 5 級分制（Likert Scale）進行客觀評判：

| 維度 | 評估標準 | 權重 | 合格門檻 |
|---|---|:---:|:---:|
| **真實度 (Faithfulness)** | 內容完全基於事實/需求，零未授權假設與幻覺 | 30% | $\ge 4.5$ |
| **約束遵循 (Constraint Adherence)** | 嚴格遵守 Negative Constraints，零佔位符 (`TODO`/`...`) | 30% | $\ge 4.8$ |
| **結構完整性 (Groundedness & Types)** | 型別安全、錯誤處理完備、測試覆蓋核心邏輯 | 25% | $\ge 4.0$ |
| **Token 能效比 (Token Efficiency)** | 無冗長贅詞，資訊密度高，簡潔精確 | 15% | $\ge 4.0$ |
