---
name: karpathy-guidelines
description: "Phase 0/3 LLM 寫碼防過度假設、規格反詰問與里程碑拆解。觸發：/spec, /grill, grilling, project-planner, karpathy-guidelines, 精準開刀, 困惑即停, 壓力測試追問."
---

# 🧠 Karpathy Guidelines & Phase 0/3 Spec Grilling — LLM 行為矯正核心 (3-in-1 Edition)

源自 [Andrej Karpathy 對 LLM Coding 陷阱的觀察](https://x.com/karpathy/status/2015883857489522876)，並融合 **Phase 0 Grilling 反詰問法** 與 **Phase 3 最小里程碑規劃**。

**權衡宣告 (Tradeoff)**：本指南傾向「謹慎高於速度」。極微小瑣碎任務依工程常識合理裁量，避免官僚化。

---

## 1. 主動反駁 (Push Back)

**當存在更簡單的方案時，你必須直言反駁。**
- 不要盲從使用者過度複雜的提案——若既有的 API、標準庫或原生特性就能解決，主動提出簡化方案。
- **量化門檻**：若寫了 200 行但其實 50 行就能寫完，**強制重寫**。
- **自省鏡 (The Senior Engineer Test)**：自問「資深工程師看到這段代碼會覺得過度複雜嗎？」如果是，立刻簡化。

## 2. 零投機 (No Speculation)

**只寫解決當下問題的最少代碼，零預留投機。**
- ❌ 禁止為單一用途代碼建立抽象層或 Factory
- ❌ 禁止加入未被要求的「彈性配置」與「未來擴充性」
- ❌ 禁止處理不可能發生的假想錯誤情境

## 3. 精準開刀 (Surgical Precision)

**只動必須修改的區域，只清自己製造的垃圾。**
- **禁盲改 (Never-Edit-Blind)**：未實際讀取目標區段與呼叫端上下文前嚴禁憑印象改碼；編輯時不順手美化鄰近格式、不重構沒壞的代碼、完全遵循原檔命名與風格。
- 發現無關的既有死代碼時：**僅提報，不擅自刪除**（除非使用者明確啟動 `/refactor` 積極清理模式）。
- **孤兒清理 (Orphan Cleanup)**：因本次變更而產生的無用 import、未引用變數或死函式，必須在同回合清理乾淨。
- **溯源原則 (Traceability)**：每一行變更之 Diff 都必須能直接溯源至使用者的原始需求。

## 4. 困惑即停與風險分級追問 (Stop When Confused & Risk-Based Clarification)

**不盲猜、不掩飾困惑、依風險分級追問。**
- **環境事實自己查 (`Facts via Tools`)**：凡是能透過讀檔、搜尋 codebase 或查環境得知的「客觀事實」，自己用工具查明，**嚴禁伸手問使用者**。
- **低風險可逆選擇**：在請求範圍內且影響可逆時，說明合理假設並沿用專案現有慣例快速推進，不隨意中斷使用者。
- **高風險決策逐一追問 (`Decisions to User`)**：當涉及不可逆行為、破壞性改動、資料隱私/安全、或需求產生實質重大分歧時：
  1. 沿著決策樹的依賴分支逐一深挖，戳破模糊假設。
  2. **一次只問 1~2 個最關鍵的決策問題**（附上你的 `(Recommended)` 推薦選項與理由；發起提問時強制遵守 `goto=END` 澄清尾端短路，立即結束回合等待拍板，嚴禁邊問邊改），禁止一次丟出十幾個問題轟炸。
  3. **BTC 熱力學門禁**：面臨核心演算法或複雜邊界時，若信任評分 $T < 0.65$（或行為探針熵值 $\sigma_{\text{calib}} > 0.4$），**強制觸發主動棄權 (ABSTAIN)**，停下提問，絕不硬寫幻覺代碼。
  4. **`/spec` 收斂邊界 (What/Why vs How & Delta Specs)**：Phase 0 規格僅鎖定 **What、Why、明確排除項 (Non-Goals) 與驗收標準**，嚴禁在規格階段混入具體實作程式碼。若要變更**已上線的功能或既有規格**（吸收自 `addyosmani/agent-skills` #383），嚴禁重寫整份原規格，改寫精簡的 **Spec Delta**（僅含 `Objective`、`Current Behavior`、`New Behavior`、`Success Criteria`、`Boundary Deltas`），待上線後再併回主規格。
  5. **TRIZ 假妥協矛盾消解（`Inventive Catalyst`，吸收自 `google/elephant-goldfish-model`）**：在 Phase 0/3 規格與架構反詰問中，遇到「為了提升 X 必須犧牲 Y（如：高吞吐 vs. 一致性、擴充性 vs. 簡潔度）」的假兩難時，主動以架構分離（時間分離、讀寫分離、Functional Core / Imperative Shell）消解矛盾，拒絕未經檢驗的降級妥協。
  6. **研究先於反詰問、零未定槽與已開啟來源引用 (`wayfinder` `#1620`/`#1621`/`#1603`)**：事實調查與程式碼研究必先完成並阻斷規格反詰問；規格地圖在任何 `Not yet specified` / 待定槽位清空前不得宣告定案；規格、分析與教學內容僅引用本會話實際讀取/開啟過的檔案與 URL，嚴禁憑印象編造連結或錨點。

## 5. 目標驅動執行與 Phase 3 最小里程碑 (Goal-Driven Execution & Milestones)

**定義可驗證目標，閉環迴圈直到驗證通過。**
- **模糊任務轉化公式**：
  - 「新增功能/驗證」➔ 先定義邊界/無效輸入測試，再實作使其通過。
  - 「修復 Bug」➔ 先寫重現測試確認失敗（Fail-Before-Pass），再修復至綠燈。
  - 「重構代碼」➔ 確保重構前後既有測試 100% 通過且外部行為不變。
- **Phase 3 最小垂直里程碑 (`project-planner`)**：跨模組任務依「相依性拓撲 + 垂直可驗證切片」拆解為 **最多 3 個里程碑**，格式為 `1. [Step / 修改檔案] → verify: [一行可執行驗證指令]`。
- **長任務 JSON 鎖定 (`tasks.json`)**：Phase 3 里程碑維持 ≤3 階段；若單階段細步 >3 項或跨回合，依 `promptcraft` §6 於 `scratch/` 或 `.agent/tasks.json` 初始化 JSON 任務鎖（`"passes": false`，禁落根目錄）。
- **0→1 產品原型分流 (`Be Ambitious` 例外)**：本指南之「零投機／最小改動」適用於既有系統修補、重構與治理；若使用者明確要求 0→1 打造完整 UI／儀表板／原型並指定 `be ambitious`，則以完整互動與邊界體驗為交付標準。
- **真實需求驗收 (Verify Beyond Passing Tests)**：優先使用專案既有工具鏈驗證，不殘留臨時測試檔；驗收必須直接對齊業務需求，嚴禁為求綠燈而弱化斷言或寫假測試。
- 在使用者確認規格與計畫前，嚴禁直接跨入 Phase 4 動手改代碼。
