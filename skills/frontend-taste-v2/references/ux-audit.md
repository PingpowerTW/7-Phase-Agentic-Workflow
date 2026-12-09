---
name: ux-audit
description: 使用者體驗審查，評估人性化操作、介面流暢度、可用性問題
---

# 使用者體驗審查

## When to Use

- 需要使用 ux-audit 時

評估和改善應用程式的使用者體驗。

## 適用場景

- 介面可用性評估
- 使用者流程優化
- 操作效率分析
- 無障礙功能檢查
- 互動設計審查

## 審查維度 (含 PencilPlaybook 設計心理學與量化指標)

### 1. 設計心理學原則 (Design Psychology)

| 心理學法則 | 核心原理 | 審查重點 |
|---|---|---|
| **格式塔鄰近性 (Proximity)** | 空間靠近的元素被視為同一群組 | 相關標籤與 Input 間距 (`gap-1.5`) 必須小於不同表單區塊間距 (`gap-6`)。 |
| **格式塔相似性 (Similarity)** | 外觀相似的元素被視為具備相同功能 | 同級 CTA/Button 樣式一致；禁止混用 primary 樣式於非主行為。 |
| **費茨定律 (Fitts's Law)** | 目標越大、距離越近，操作越快 | 手機主操作置於拇指熱區；最小點擊熱區必須 ≥ `44px × 44px`。 |
| **席克定律 (Hick's Law)** | 選項越多，決策時間呈對數增加 | 每屏主決策路徑唯一，次級動作隱藏或降級為 Ghost/Outline 按鈕。 |
| **米勒定律 (Miller's Law)** | 短期記憶容量為 7±2 項 | 頂部導航 ≤ 7 個、表單超過 5 欄位需進行分步驟或卡片分組。 |

---

### 2. PencilPlaybook 精確量化工程參數 (Quantitative Guardrails)

| 檢查維度 | 嚴格標準 (PencilPlaybook Standard) | 常見錯誤 (Anti-patterns) |
|---|---|---|
| **Disabled 狀態** | 嚴格使用 `opacity: 0.40` (`opacity-40`) + `cursor-not-allowed` | 誤用 `opacity: 0.50` 或直接調淡文字顏色導致對比失真 |
| **最小觸控熱區** | `min-w-[44px] min-h-[44px]` (包含 padding 補償) | 圖示按鈕僅 `24x24px` 導致手機端難以觸控 |
| **內文行距** | `leading-relaxed` (`1.5 ~ 1.6x`)，每行 45-75 字元 | `leading-normal` 造成長文閱讀壓迫感 |
| **大標題字距** | `48px+` 大標題必須加負字距 `tracking-tight` (`-0.02em ~ -0.05em`) | 大字體未調字距顯得鬆散、缺乏視覺衝擊 |
| **小標全大寫字距** | `10-12px` 全大寫 Eyebrow 必須加正字距 `tracking-widest` (`+0.06em ~ +0.1em`) | 小全大寫文字擠在一起難以辨識 |
| **焦點環 (Focus Ring)** | `ring-2 ring-offset-2 transition-all 150ms` | 移除 `outline: none` 且未提供任何焦點態 |
| **空間基數 (Grid)** | 嚴格依循 4px/8px 比例 (`4, 8, 12, 16, 24, 32, 48, 64px`) | 出現 `17px`, `23px` 等隨意數值 |
| **色彩角色上限** | 每屏 Accent 色出現次數 ≤ 2 次 | 到處都是品牌主色，視覺失去層次 |

---

### 3. 操作效率與流程

| 檢查項目 | 說明 |
| -------- | ------------------------ |
| 點擊次數 | 核心轉換任務是否在 3 次點擊內完成？ |
| 認知負荷 | 詳見第 6 節認知負荷三維度檢核（排除冗餘欄位、心智映射與重複確認） |
| 錯誤復原 | 破壞性操作（刪除、重設）是否有防呆與 Undo 機制？ |
| 快捷操作 | 桌面版是否支援鍵盤導航 (Tab/Enter/Esc)？ |

---

### 4. 回饋與狀態 (State Feedback)

| 場景 | 應有回饋 (PencilPlaybook 規範) |
| ---------- | ------------------- |
| **載入中** | 骨架屏 (Skeleton) > Spinner，保持頁面佈局穩定無 CLS |
| **操作成功** | 輕量 Toast (3秒自動消失) 或 Micro-interaction 打勾動效 |
| **操作失敗** | 行內明確錯誤訊息 + 具體排錯指引（非抽象 Error code） |
| **空狀態** | 友善插圖/SVG + 一鍵建立按鈕（引導下一步動作） |
| **長時間等待** | 確定性進度條 (Progress bar) + 預估時間 |

---

### 5. 表單、彈性排版與無障礙 (WCAG 2.2 AA & Resilient Text Standards)

```markdown
檢查清單：
- [ ] 所有 input 均有關聯的 `<label>`（或 `aria-label`），多欄位報錯時頂部提供可聚焦的 Error Summary 錨點
- [ ] 必填標示清晰，錯誤提示於失焦 (Blur) 後即時顯示
- [ ] 無障礙認證 (Accessible Auth)：支援瀏覽器原生自動完成 (`autocomplete="email"` 等)，密碼與驗證碼欄位嚴禁阻擋 `paste` 貼上
- [ ] 焦點防遮擋 (Focus Not Obscured)：Sticky 導覽列/底欄必須配置 `scroll-padding-top/bottom`，確保鍵盤 `Tab` 焦點不被固定列遮擋
- [ ] 拖曳與圖示語義：拖曳排序/滑桿提供鍵盤或點擊替代方案；裝飾圖示加 `aria-hidden="true"`，語義圖示按鈕具 `aria-label` 且圖示對比度 ≥ 3:1
- [ ] 彈性文字防破版 (Resilient Text)：標題設 `text-wrap: balance`，Flex/Grid 子項設 `min-w-0` + `overflow-wrap: anywhere`，Chip/Badge 在 320px 下可換行或省略號截斷
- [ ] 色彩對比度符合 WCAG 2.2 AA (一般文字 ≥ 4.5:1, 大文字/語義圖示 ≥ 3:1)
- [ ] 支援 `prefers-reduced-motion` 降級，且 Tab 鍵焦點順序與視覺閱讀順序一致
```

---

### 6. 認知負荷三維度 (Cognitive Load)

| 負荷類型 | 定義 | 審查與優化原則 |
|---|---|---|
| **Intrinsic (內在負荷)** | 任務本身的固有複雜度 | 拆解為離散步驟、提供合理預設值與範本、採漸進式揭露 (Progressive Disclosure)。 |
| **Extraneous (外在負荷)** | 不良設計造成的純浪費心智成本 | **徹底消除**：曖昧標籤、需心智映射的導覽、互相搶焦點的視覺雜訊、非必要操作步驟。 |
| **Germane (增生負荷)** | 建立使用者心智模型與熟練度的學習投入 | **主動支持**：維持一致的互動模式、透過實際操作引導 (Onboarding)、提供即時確認回饋。 |

---

### 7. 佈局偏移 (CLS) 與極端資料壓力測試 (Fix-Layout-Shift & Break-UI)

*(精煉自 `emilkowalski/skill`：`fix-layout-shift` & `break-ui`)*

#### 7.1 Load + Post-Interaction CLS 排查
- **測試條件**：Slow 4G 節流 + 停用快取，同時檢查手機寬度 (`390px`) 與桌面寬度 (`1440px`)。
- **修根因、禁遮掩**：靠預留空間 (`aspect-ratio` / 骨架高度)、明確尺寸與匹配字體度量的 `@font-face` (`size-adjust` / ascent-override) 消除跳動；嚴禁靠隱藏頁面直到載入完成或淡入動畫遮掩位移。
- **互動後 CLS 必檢清單**：
  - 表單驗證錯誤訊息出現時是否把送出按鈕往下推？
  - 動態按鈕文字切換（如 `Save → Saving…`、`Copy → Copied!`）是否造成按鈕寬度跳動？
  - 即時更新的數字／價格／倒數是否遺漏 `font-variant-numeric: tabular-nums`？
  - Hover 連結或 Tab 時是否因變粗 (`font-weight`) 或新增邊框而推擠鄰近元素？
  - 開啟 Dialog/Menu 隱藏背景卷軸時頁面是否橫向跳動（應設 `scrollbar-gutter: stable`）？
  - Toast、新版本橫幅或 Cookie 公告延遲出現時是否推擠主內容？

#### 7.2 極端真實資料壓力測試 (Break-UI)
- **真實且具結構依據的測試資料**：嚴禁使用 `"aaaaa..."` 無意義字串；從 schema / API 邊界取材，於真實容器寬度、`320px`、`200%` 瀏覽器縮放（及支援時的 Dark Mode / RTL）同時測以下邊界：
  - **Empty (0 筆)**、**Single (1 筆，檢查單複數)**、**長／不可斷行字串（姓名、Email、URL）**、**選填欄位缺值（禁殘留孤立的 `—` 或空白佔位）**、**高字形／變音符號語系（如越南文、泰文避免被 `line-height` + `overflow: hidden` 裁切）**、**大量清單（1,000+ 筆須虛擬化或分頁）**。
- **常見破版根因與修正**：
  - 頭像／圖示／Badge／尾端 `•••` 按鈕被壓扁或擠出畫面 → 固定側設 `flex-shrink: 0`，文字欄設 `min-width: 0`（Grid 用 `minmax(0, 1fr)`）。
  - 可換行多行清單列頭像飄移 → 列容器改頂部對齊 `align-items: flex-start`。
  - 英文姓名縮寫誤切 Unicode / Emoji → 使用 `Intl.Segmenter` 取首尾字素叢集；複數用 `Intl.PluralRules`；數字用 `Intl.NumberFormat` + `tabular-nums`；頭像 `<img onError>` 退回縮寫佔位。
- **Truncate / Wrap / Clamp 決策矩陣**：
  - **Wrap（換行）**：使用者需完整辨識的主欄位（姓名、詳情頁標題）。
  - **End-truncate（尾端省略 `...` + `title`/Tooltip）**：次要中繼資料（職稱、摘要預覽）。
  - **Middle-truncate（中間省略）**：關鍵差異在尾端的字串（檔名 `Q3-report…v12-final.pdf`、同網域長 Email、路徑、Hash）。
  - **Clamp（`line-clamp-2`）**：卡片多行摘要保持卡片高度齊平。
  - **Never truncate（嚴禁截斷）**：金額、數量、日期與供比對的數值欄位。

---

## 審查報告格式

```markdown
# UX 深度審查報告 - [頁面/功能名稱]

## 1. 評分摘要

| 維度 | 分數 | PencilPlaybook 判定 | 改善重點 |
|---|---|---|---|
| **設計心理學** (格式塔 / Fitts / Hick) | 8/10 | 通過 / 需調整 | [簡述] |
| **量化參數** (熱區 / 40% Disabled / 字距) | 7/10 | 違規 2 項 | [簡述] |
| **操作效率** (3 擊路徑 / 認知負荷) | 8/10 | 優良 | [簡述] |
| **狀態回饋 & A11y** (Skeleton / WCAG AA) | 9/10 | 符合標準 | [簡述] |

## 2. 發現之問題清單 (🔴 P0 / 🟡 P1 / 🟢 P2)

### 🔴 高優先級 (P0 - 破壞性體驗或規範違背)
- **問題**：[例如：Disabled 按鈕使用 50% opacity 且觸控熱區僅 28px]
  - **心理學/參數依據**：費茨定律違反、PencilPlaybook 44px 規範
  - **具體修正代碼**：`className="min-h-[44px] opacity-40 cursor-not-allowed"`

### 🟡 中優先級 (P1 - 效率或審美瑕疵)
- **問題**：[描述] → **改善建議**：[代碼或配置]

## 3. 5 秒測試與結論
- **5 秒理解度**：[使用者能否在 5 秒內理解產品核心價值與下一步？]
- **綜合評價**：[總結行動指引]
```
