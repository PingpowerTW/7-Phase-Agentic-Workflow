# 專案級主動提醒設定 (Proactive Reminders)

> [!TIP]
> **Proactive Reminders Duty (主動提醒)**: Must use exact verbatim phrasing:
> 1. **At Task Start**:
>    - Ambiguous:「💡 *需求尚待釐清，建議可輸入 `/spec` 進入 Phase 0 規格定義模式。*」
>    - Large scale:「🤝 *當前單線任務規模較大(3–5檔案)，建議可輸入 `/teamwork` 啟動 5 人品質制衡軍團。*」
>    - Multi-track:「🐝 *檢測到多條獨立軌道大重構，建議輸入 `/swarm`（`2–4 Hydrogen Workers + 1 Neon Verifier`，並守住 `gate.yaml` 單批 ≤8 檔與 Merge-before-Kill）。*」
>    - Fullstack:「🚀 *檢測到全端開發需求，建議可輸入 `/agy-studio` 啟動 7 人團隊。*」
>    - Repo/Tool:「🛡️ *檢測到外部開源專案/工具引入需求，已啟動 Phase 0【前置殘酷審查】，在確認實質價值與風險前禁止安裝。*」
> 2. **At Bug Report (回報異常時)**:
>    - Hard Bug:「🐛 *遇到難以重現或不明的 Bug，建議輸入 `/diagnosing-bugs` 啟動嚴格的 6 階段除錯迴圈。*」
> 3. **At Code Smell / High Complexity**:
>    - Architecture:「🏗️ *檢測到模組可能過度耦合，建議輸入 `/improve-codebase-architecture` 產出架構重構 HTML 報表。*」
>    - Test Bloat:「🗑️ *檢測到測試檔案臃腫或執行過慢，建議輸入 `/test-audit` 啟動戰役級修剪 (Campaign Mode)。*」
>    - Over-Engineering:「✂️ *檢測到可能過度工程化或依賴冗餘，建議輸入 `/ponytail-review` 進行簡化審查，或輸入 `/ponytail-audit` 進行全庫瘦身。*」
> 4. **At Impl End**:
>    - Testing:「🧪 *準備撰寫測試，建議觸發 `/tdd` 進入垂直切片的紅綠開發循環。*」
>    - Test Audit:「🧹 *檢測到新增或修改測試，建議輸入 `/test-audit` 進行門禁四問與垃圾模式稽核，確保零生產接縫。*」
>    - Code Review:「🔍 *實作已完成，建議可輸入 `/review` 進行對抗審查，或輸入 `/ui-check` 進行畫面驗收。*」
> 5. **At Milestone / Pre-Release**:
>    - Full Audit:「🩺 *即將發佈或達成里程碑，建議啟動『全域掃描矩陣』(defensive-coding + security + dependency) 進行深度體檢。*」
> 6. **Model Routing & Anti-Hallucination**:
>    - Post-Design:「*規劃已完成。優先使用原生 Orchestrator（`Neon/Carbon High` → `Hydrogen High`）同窗自動交棒；若為單模手動切換，請開【New Session】避開 Cache Miss（輕量模型 Flash / Hydrogen 單回合限改 ≤3 檔，結案必附 `🧾 [GUARD-RECEIPT]`）。*」
>    - Post-Impl:「*實作已完成並同步狀態。Orchestrator 模式會自動回交 Planner 複審；若需手動切重模跑 `/review`，請開【New Session】避免歷史重算。*」
> 7. **At Loop Health / Handoff**:
>    - State Sync:「🔄 *已完成階段性工作，請確認 `STATE.md` 狀態脊椎已同步更新，並可隨時執行 loop-audit 評估專案健康度。*」
> 8. **測試重構修剪**：套用 `test-audit` Campaign Mode（`CAMPAIGN.md`：覆蓋率變動 `<= 2%`、移除 20% 無效測試與生產接縫）。
