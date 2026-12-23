---
name: context-pruner
description: "長任務上下文清理、SelfCompact 壓縮與 8 刻面熱蒸餾。觸發：/prune, /compact, /clean-context, /distill, 整理上下文, 壓縮上下文, 記憶蒸餾, 上下文膠囊, context-compressor."
---

# 🧹 Context Pruner & SelfCompact — 上下文熱蒸餾與雙向節流引擎 (2-in-1 Edition)

> **核心理念**：結合 **SelfCompact (arXiv:2606.23525)** 第一性原理壓縮門禁、**DeepInfer YOCO SWA Bounded Replay（有界後綴重播）** 與 **Context Diamond 8 刻面膠囊**，清除試錯噪訊並保護 KV Cache 前綴。
> - **YOCO 雙層截斷鐵律**：將長對話狀態切分為 **Global Block State**（寫入 `STATE.md` 與 8 刻面膠囊之不可變契約）與 **SWA Bounded Ring**（僅保留最近 `W=5` 輪活躍細節 + `K=2` 兩振回退緩衝 = 7 個微觀單元），使壓縮與重建成本恆定為 $O(1)$。

---

## 1. 觸發時機與 SelfCompact 第一性原理門禁 (`C1-C2-C3-N1`)

- **觸發水位與反上下文焦慮 (Anti-Context-Anxiety, arXiv:2611.34147)**：於上下文達 **75%–85% 視窗水位**、密集除錯結案、或 **Phase 切換邊界**時觸發；低佔比（`< 50%`）時保持完整脈絡，避免過早壓縮遺失細節。
- **整批換窗與外層兜底**：商用 API 無 Suffix KV-Cache Reuse，改採高水位一次性膠囊化＋開 New Session（避免頻繁中段剪輯打爆後方快取）；針對極少主動壓縮的模型（如 Opus 系），由狀態列水位或使用者主動 `/compact` 兜底。
- **60s Cache TTL 與切模紅線**：單次回合間隔 `>60s` 會使 Prompt Cache Miss 率從 `1.4%` 飆至 `15.9%–93.8%`；長耗時套件／全量整合測試應延至階段末執行，並避免在長會話中途**手動**切換 Model、Effort 或 Plan Mode 觸發快取重置（原生 Orchestrator 自動交棒除外）。
- **分級多模態衛生（`150k` 閾值）**：`<150k` tokens 允許主會話直接讀取 1–2 張關鍵 UI 截圖或設計稿，精修完成轉入長編碼前建議 `/compact`（含圖片時不受上述 `< 50%` 免壓縮限制）；`>150k` tokens 或批次截圖／QA／OCR 稽核嚴禁直接塞入主會話（易引發 2× zero-cache miss 與 3–7× TTFT 懸崖），一律委派子代理檢視並僅回傳結構化純文字結論。

**執行壓縮前，必須先通過以下四項第一性原理探針（任一不符則禁止壓縮）**：

- **(C1) Closed-Unit（步驟已閉環）**：當前子任務或除錯已得出明確結論，非處於推導半途。
- **(C2) Summarizable（可無損濃縮）**：核心成果能濃縮為具體的檔案路徑、行號與契約事實。
- **(C3) Progress（具實質進展）**：距上次壓縮已有新事實或代碼落盤。
- **(N1) NOT Stuck（未陷入死循環）**：最近連續呼叫**未**處於重複報錯狀態（若卡死應先回滾或換道排錯，嚴禁把失敗過程美化壓縮）。

---

## 2. 輸入側噪訊過濾與廢棄清單 (Input Noise Filter & Pruning)

主動剪除並忽略以下 7 類高耗能無效資訊：
1. ❌ 已放棄的設計方案與草稿
2. ❌ 已解決問題的冗長 Stacktrace 與除錯過程 Log
3. ❌ 重複印出的完整程式碼塊
4. ❌ 已完成且後續無需參考的中間探索步驟
5. ❌ CLI 原始長輸出（搜檔排除 `node_modules/.git/dist/build`；讀取大檔強制指定 `StartLine/EndLine`；批次腳本超 `~8.8 KB` 輸出採 Head-Tail 折疊保留頭段根因與尾段摘要，完整原文落 `scratch/` 並回傳路徑，避免觸發系統 `output.txt` 截斷多耗一回合；**Fail-First 溢位折疊 `#199`**：混合 PASS+FAIL 檢查輸出超過 `~8.8 KB` 時，優先折疊 PASS 區塊並保留完整 FAIL 根因；**子代理靜默協議 `#241`**：子代理略過啟動/更新橫幅與全域樣板，僅回傳結構化結論；**結構大綱兩段式蒸餾 (`Smart Digest`)**：長 HTML／技術文件／大 JSON 超 `~8.8 KB` 時禁盲目 Head-Tail（易漏中段事實），先產出附行號之 Heading／Schema 結構地圖並將完整原文落 `scratch/`，再依目標章節或關鍵字二段切片讀取）
6. ❌ 已被新決策覆蓋的舊參數
7. ❌ 客套話與過渡性鋪陳（搭配 `/caveman`）

---

## 3. 8 大刻面可審計上下文膠囊 (8-Facet Auditable Context Capsule)

```markdown
### 💎 上下文膠囊 (8-Facet Context Capsule)

1. 💓 **當前脈動 (Pulse)**：[任務現況一句話簡報與所處 Phase]
2. 🎯 **目標與驗收 (Goal & Acceptance)**：[核心交付價值與可驗證成功標準]
3. 🛡️ **規則與硬約束 (Rules & Constraints)**：[不可觸碰範圍、依賴限制、安全護欄]
4. ⚖️ **已定案決策 (Decisions Made)**：[已拍板的架構與演算法選型 + Why]
5. 🏛️ **穩定事實 (Stable Facts)**：[已驗證的環境設定、介面簽名與前提]
6. 📈 **目前狀態 (Working State)**：[已修改檔案、剛通過的測試與門禁結果]
7. 🚧 **未決問題與風險 (Open Loops)**：[待確認項目或潛在邊界風險]
8. ⚓ **代碼實體錨點 (Code Anchors)**：[關鍵檔案路徑、Symbol、核心函式與行號]

#### 🔍 遺失審計報告 (Loss Report)
- **已剪除噪訊**：[列出本次丟棄的試錯方案、過期 Log 與無關探索]
- **可逆歸檔標籤 (Archive Tag)**：[填入 `auto-snapshot` 歸檔 tag（如 `prune-<topic>`）；後續缺細節時執行 `auto-snapshot recover --query <tag>` 精準召回原文，不憑印象腦補]
- **完整性確認**：[確認無關鍵約束或未存檔變更被誤刪]
```

> **聯動存檔**：輸出膠囊後，同步執行 `auto-snapshot capture handoff ... --tags prune-<topic>` 並更新 `STATE.md`，即可安全開啟全新對話（New Chat），以 10% 的 Token 成本無縫接續開發。
