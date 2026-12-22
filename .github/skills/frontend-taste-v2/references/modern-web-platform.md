# Modern Web Platform Standards (2024–2026 Distilled Reference)

> **Source Distillation**: 提煉自 `GoogleChrome/modern-web-guidance`（Chrome / Edge / Firefox / MDN 實證高提升指南），專治 LLM 訓練權重滯後、重寫過時 JS Workaround 與遺漏原生漸進增強 Fallback 之痛點。
> **Browser Support Default**: 預設僅直接依賴 **Baseline Widely Available** 特性；凡屬 Newly Available / Limited Availability 特性，**必須**依下方規範附上輕量 Fallback 或功能檢測 (`feature detection`)。

---

## 1. 宣告式彈窗與 Top-Layer 動畫 (Declarative Overlays & Top-Layer Motion)

### 1.1 Invoker Commands (`commandfor` + `command`) 與 `<dialog closedby="any">`
優先採用原生宣告式 HTML 控制 `<dialog>` 與 `[popover]`，零 JS 事件監聽與焦點陷阱：
- **Modal Dialog**：使用 `command="show-modal"` / `command="close"`，並於 `<dialog>` 加上 `closedby="any"`（原生提供 Esc 與點擊 Backdrop Light-Dismiss）。
- **Popover**：使用 `command="toggle-popover"`（或分離式 `show-popover` / `hide-popover`）配合 `[popover]` 屬性。
  - **Gotcha**：**嚴禁**在同一個 `<button>` 上同時混用 `popovertarget` 與 `commandfor`，會觸發兩次切換導致狀態錯亂。
  - **Focus 提示**：若關閉按鈕位於 `[popover]` 內部，隱藏後焦點會遺失，需補腳本將焦點還原至觸發元素。

```html
<!-- Native Modal Dialog -->
<button commandfor="confirm-dialog" command="show-modal">Open Confirmation</button>
<dialog id="confirm-dialog" closedby="any" aria-labelledby="dlg-title">
  <h2 id="dlg-title">確認操作</h2>
  <p>此操作不可復原。</p>
  <button commandfor="confirm-dialog" command="close">Cancel</button>
</dialog>

<!-- Native Popover -->
<button commandfor="menu-pop" command="toggle-popover">Toggle Menu</button>
<div id="menu-pop" popover>
  <p>Popover content</p>
</div>
```

- **React / TypeScript 適配**：勿因型別報錯而退回手寫 JS 彈窗；展開原生屬性傳入即可：
  `{...({ commandfor: id, command: 'show-modal', closedby: 'any' } as Record<string, string>)}`
- **條件式 Polyfill 防護（嚴禁無條件載入）**：
  - **Invoker Commands**（Baseline 2025-12）：檢查 `HTMLButtonElement.prototype`：
    ```js
    if (!('commandForElement' in HTMLButtonElement.prototype)) {
      import('invokers-polyfill');
    }
    ```
    （註：`invokers-polyfill` 不會自動同步 `aria-expanded` / `aria-pressed`，自訂指令需手動維護 ARIA 狀態，且 `command` 事件不冒泡須直接監聽目標元素。）
  - **Popover API**（Baseline 2025-01）：檢查 `HTMLElement.prototype` 並合併選擇器以防舊瀏覽器整條規則失效：
    ```js
    if (!Object.hasOwn(HTMLElement.prototype, 'popover')) {
      import('@oddbird/popover-polyfill');
    }
    ```
    ```css
    [popover]:is(:popover-open, .\:popover-open) { display: block; }
    ```

### 1.2 Top-Layer 進退場純 CSS 動畫 (`@starting-style` + `allow-discrete` + `overlay`)
不依賴 `.is-opening` / `setTimeout` 計時器，直接對 `display: none` 切換 Top-Layer 與 `::backdrop` 執行動畫：

```css
dialog,
[popover] {
  opacity: 0;
  transition-property: opacity, transform, display, overlay;
  transition-duration: 0.25s;
  transition-timing-function: cubic-bezier(0.16, 1, 0.3, 1);
  /* 必須獨立寫在 transition 簡寫之後，避免舊瀏覽器整行捨棄或簡寫覆蓋 */
  transition-behavior: allow-discrete;

  @media (prefers-reduced-motion: no-preference) {
    transform: scale(0.95);
  }
}

dialog[open],
[popover]:popover-open {
  opacity: 1;
  @starting-style { opacity: 0; }

  @media (prefers-reduced-motion: no-preference) {
    transform: scale(1);
    @starting-style { transform: scale(0.95); }
  }
}

dialog::backdrop,
[popover]::backdrop {
  background-color: rgb(0 0 0 / 0);
  transition-property: background-color, display, overlay;
  transition-duration: 0.25s;
  transition-behavior: allow-discrete;
}

dialog[open]::backdrop,
[popover]:popover-open::backdrop {
  background-color: rgb(0 0 0 / 0.5);
  @starting-style { background-color: rgb(0 0 0 / 0); }
}

@media (prefers-reduced-motion: reduce) {
  dialog, [popover] { transition-duration: 0.1s; }
}
```
- **退場 Fallback 備註**：`overlay` 屬性目前僅 Chromium 支援；若跨瀏覽器退場動畫屬必要體驗，透過 `CSS.supports('overlay', 'auto')` 與 `data-closing` + `element.getAnimations({ subtree: true })` 等待結束後再呼叫 `.close()`。

---

## 2. 現代 CSS 架構、自然尺寸過渡與主題 (Modern CSS Architecture, Intrinsic Sizing & Theming)

### 2.1 自然尺寸過渡 (`interpolate-size` / `calc-size()`)
- **禁止**使用 `max-height: 0` → `max-height: 999px` 模擬展開收合（會造成動畫延遲與內容截斷風險）。
- 於 `:root` 啟用 `:root { interpolate-size: allow-keywords; }`（或單點使用 `height: calc-size(auto, size)`），直接對 `height: 0` / `block-size: 0` 與 `auto` 做平滑過渡（可將 `max-height` 留於舊瀏覽器降級）。

### 2.2 Cascade Layers、`@scope` 與 `:has()`
- **階層宣告**：優先用 `@layer reset, base, theme, components, utilities;` 與 `:where()` 歸零權重，取代 BEM 命名地獄。**禁止**在 `*` 寫全域 Reset（會破壞 Shadow DOM / Web Components 與低優先級 Layer）。
- **近接優先權 (`@scope`)**：主題嵌套切換（例如 `.dark` 內的 `.invert`）用 `@scope (.dark) { ... }` 與 `@scope (.light) { ... }` 取代後代選擇器，讓 DOM 距離決定勝負。亦可用環狀作用域 `@scope (.card) to (.card-slot)` 排除深層子樹。
- **狀態父選取 (`:has()`)**：以 `label:has(:checked)`、`form:has(:user-invalid) button[type="submit"]` 取代 JS 同步 `.has-checked` / `.is-invalid` Class；**不可**在 `:has()` 內巢狀呼叫 `:has()` 或偽元素。
- **邏輯屬性**：優先使用 `margin-inline-start`、`block-size` 等邏輯屬性適配多語系，但不該隨 RTL 翻轉的物理定位則維持物理屬性。

### 2.3 原生深淺色主題 (`color-scheme` & `light-dark()`) 與捲軸
- **防閃白 (FOUC)**：`<head>` 必須宣告 `<meta name="color-scheme" content="light dark">`，且 `:root` / `html` 設 `color-scheme: light dark;`（只設在 `body` 無法控制視窗捲軸與初始畫布底色）。
- **原生自適應 Token**：使用 `light-dark(var(--token-light), var(--token-dark))`（推薦搭配 `oklch()`）取代雙份 Media Query。若區塊強制鎖定 `color-scheme: dark`，其繼承型色彩屬性（如 `accent-color`）須於該區塊重新賦值。
- **捲軸現代化**：優先使用標準 `scrollbar-color` 與 `scrollbar-width: thin`；若須相容舊版 WebKit，**必須**將 `::-webkit-scrollbar` 包進 `@supports not (scrollbar-color: auto)` 中避免衝突。

---

## 3. 現代原生表單與 CJK 輸入法防呆 (Modern Native Forms & CJK IME Safety)

### 3.1 CJK 輸入法 `Enter` 誤送出防呆 (`ime-safe-enter-submit` / `INV_WEB_01`, MANDATORY)
在任何 `<input>` 或 `<textarea>` 上監聽 `keydown` / `onKeyDown` 攔截 `Enter` 執行送出、搜尋或發送訊息時，**必須**先排除輸入法選字組合狀態（`isComposing` / `keyCode === 229`），否則繁中/簡中/日韓用戶按 `Enter` 確認選字會直接誤送出表單：

```tsx
onKeyDown={(e) => {
  if (e.nativeEvent.isComposing || e.keyCode === 229) return; // INV_WEB_01
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    handleSubmit();
  }
}}
```
（註：原生 `<form>` submit 事件、組合鍵 `Ctrl+Enter` / `Cmd+Enter` 與 `keyup` 不受此限，純粹鍵盤導航元件如 Arrow 選單除外。）

### 3.2 自適應輸入框 (`field-sizing: content`) 與互動後驗證 (`:user-invalid`)
- **自動長高輸入框**：以 CSS `field-sizing: content; min-block-size: 3lh; max-block-size: 15lh;` 取代監聽 `input`/`keyup` 讀取 `scrollHeight` 的 JS Resize 邏輯。
- **互動後驗證 (`:user-invalid`)**：一律使用 `:user-invalid` / `:user-valid` 取代未輸入即亮紅框的 `:invalid`（或手寫 `touched`/`dirty` state + `:not(:focus):invalid` Hack）。

### 3.3 語義表單與選項元件決策矩陣
- 搜尋與篩選表單外層包覆 `<search><form method="GET">...</form></search>`。
- 姓名欄使用單一 `autocomplete="name"`（勿為全球與中文用戶硬拆 First/Last Name）；地址優先用 `<textarea autocomplete="street-address">`。
- **選項元件矩陣**：
  - `1` 個布林開關 → `<input type="checkbox">`（或 Switch）
  - `2–5` 個互斥選項 → 展開顯示 `<input type="radio">`（零點擊掃描）
  - `6–9` 個互斥選項 → `<select>`
  - `10+` 或動態大量清單 → `<input list="...">` 搭配 `<datalist>`

### 3.4 語義評分、原地骨架屏與右鍵選單 (`modern-web-guidance` v1.0.2–v1.0.5)
- **Star Rating (`v1.0.5`)**：唯讀評分用 `<meter class="rating">`，可互動評分用 `<input type="range" class="rating">`（支援半星，原生自帶鍵盤/觸控/輔助科技語義；**嚴禁**用 radio 按鈕、可點 `<span>` 或手刻 ARIA `slider` 取代）。視覺採 CSS `mask` + 硬邊 `linear-gradient` 繪製星形，並於 `forced-colors` 模式下覆寫為系統色（`CanvasText`/`Highlight`）確保對比度。
- **In-Place Skeleton (`v1.0.4`)**：直接對真實語義 DOM 原地著色，勿重複維護兩份佔位 `<div>` 樹：於載入容器加上 `aria-busy="true"`、`inert` 與 `aria-hidden="true"`（所有骨架樣式皆作用域化於 `[aria-busy="true"]`，移除屬性即還原內容），並另設獨立的 `role="status"` 空元素播報一次載入狀態。
- **Accessible Context Menu (`v1.0.2`)**：以 `[popover]` 為基底實作 `menu`，推薦同時支援**右鍵點擊**（錨定於指標）與**可見選單按鈕**（錨定於項目），確保觸控、鍵盤與可發現性；**嚴禁**只做右鍵選單，除非該操作同時存在於常駐工具列且項目可先被選取。

---

## 4. CWV 效能、原生 HTML 消毒與 WebMCP (Performance, Sanitizer API & WebMCP)

### 4.1 Core Web Vitals 優先序與長任務切分
- **LCP 圖片**：首屏 LCP `<img>` 必須設定 `fetchpriority="high"`（若有 `<link rel="preload" as="image">` 亦同），且**嚴禁**加上 `loading="lazy"`；非首屏或輪播隱藏圖片設 `loading="lazy"` 或 `fetchpriority="low"`。
- **字型 Preload**：關鍵 WOFF2 字型使用 `<link rel="preload" as="font" type="font/woff2" crossorigin>`，**即使同源也必須加 `crossorigin`**，且不須加 `fetchpriority="high"`。
- **主執行緒讓渡 (INP < 200ms)**：切分超過 50ms 的長任務時優先讓渡瀏覽器繪製：
  ```js
  if ('scheduler' in globalThis && 'yield' in scheduler) {
    await scheduler.yield();
  } else {
    await new Promise((r) => setTimeout(r, 0));
  }
  ```

### 4.2 原生 HTML 消毒 (`Element.prototype.setHTML()`)
- 取代 `element.innerHTML = DOMPurify.sanitize(html)`：優先採瀏覽器原生 Sanitizer API 並配合功能檢測降級：
  ```js
  if ('setHTML' in Element.prototype) {
    container.setHTML(untrustedHtml);
  } else {
    container.innerHTML = DOMPurify.sanitize(untrustedHtml);
  }
  ```
  （註：React 的 `dangerouslySetInnerHTML` 仍屬 VDOM 路徑，不直接套用 `setHTML`。）

### 4.3 WebMCP (Client-Side Agentic Tools)
讓網頁頁籤直接向瀏覽器端 AI Agent 暴露結構化前端工具（**純瀏覽器客戶端 API**，非後端 HTTP/SSE/stdio，不支援 Resources 或 Prompts，且需 HTTPS 安全上下文）：
- **宣告式表單工具**：為 `<form>` 加上 `toolname="verb-noun"` 與 `tooldescription="..."`（勿重複描述 Schema 已含的參數型別與 Enum）。
- **命令式工具**：依框架規範使用 `useWebMCP`（React `use-webmcp-tool` / Vue `@vueuse/core`）或 `navigator.modelContext.registerTool({...}, { signal })`，唯讀工具務必加上 `annotations: { readOnlyHint: true }`，並透過 `AbortSignal` 於卸載/切頁時清理（不用 `unregisterTool`）。高風險不可逆動作仍須保留人工 UI 確認。
