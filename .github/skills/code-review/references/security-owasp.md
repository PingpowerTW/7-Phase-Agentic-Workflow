---
name: security-best-practices
description: 程式碼安全審查、OWASP 指南、常見漏洞防護
---

# 安全最佳實踐

## When to Use

- 需要使用 security-best-practices 時

保護應用程式免受常見安全威脅。

## OWASP Top 10 防護

### 1. 注入攻擊 (Injection)

```javascript
// ❌ SQL 注入風險
const query = `SELECT * FROM users WHERE id = ${userId}`;

// ✅ 使用參數化查詢
const query = "SELECT * FROM users WHERE id = ?";
db.query(query, [userId]);

// ✅ ORM
const user = await User.findById(userId);
```

### 2. XSS (跨站腳本攻擊)

```javascript
// ❌ 直接插入 HTML
element.innerHTML = userInput;

// ✅ 使用 textContent
element.textContent = userInput;

// ✅ React 自動轉義
<div>{userInput}</div>;

// ⚠️ dangerouslySetInnerHTML 需要消毒
import DOMPurify from "dompurify";
<div dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(html) }} />;
```

### 3. CSRF (跨站請求偽造)

```javascript
// 使用 CSRF Token
app.use(csrf());

// 在表單中包含 token
<input type="hidden" name="_csrf" value={csrfToken} />;

// 同源政策
res.setHeader("X-Frame-Options", "DENY");
res.setHeader("Content-Security-Policy", "frame-ancestors 'none'");
```

### 4. 敏感資料保護

```javascript
// ❌ 明文儲存密碼
const user = { password: "plaintext123" };

// ✅ 加密儲存
import bcrypt from "bcrypt";
const hashedPassword = await bcrypt.hash(password, 12);

// ❌ 回傳敏感資料
res.json(user);

// ✅ 過濾敏感欄位
const { password, ...safeUser } = user;
res.json(safeUser);
```

## 認證與授權

### JWT 最佳實踐

```javascript
// 使用短期 token
const token = jwt.sign(payload, secret, { expiresIn: "15m" });

// 使用 refresh token
const refreshToken = jwt.sign({ userId }, refreshSecret, { expiresIn: "7d" });

// 在 httpOnly cookie 中儲存
res.cookie("token", token, {
  httpOnly: true,
  secure: true,
  sameSite: "strict",
});
```

### Firebase Security Rules

```javascript
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    // 使用者只能存取自己的資料
    match /users/{userId} {
      allow read, write: if request.auth != null
                         && request.auth.uid == userId;
    }

    // 驗證資料格式
    match /orders/{orderId} {
      allow create: if request.auth != null
                    && request.resource.data.userId == request.auth.uid
                    && request.resource.data.total is number
                    && request.resource.data.total > 0;
    }
  }
}
```

## 環境變數安全

```bash
# ❌ 不要在程式碼中硬編碼
const apiKey = 'sk-1234567890';

# ✅ 使用環境變數
const apiKey = process.env.API_KEY;

# .env 不應該提交到版控
echo ".env" >> .gitignore
```

## 安全檢查清單

- [ ] 所有使用者輸入都已驗證
- [ ] 密碼使用 bcrypt 加密
- [ ] API 使用 HTTPS
- [ ] 敏感資料不在日誌中
- [ ] CORS 設定正確
- [ ] Rate limiting 已實作
- [ ] 依賴套件無已知漏洞 (`npm audit`)

## Security Response Protocol

> 發現安全問題時的 SOP — 不要繼續寫 code，先處理安全。

```
🚨 發現安全問題
      │
      ▼
1. STOP — 停止所有其他工作
      │
      ▼
2. 分類嚴重度
   🔴 CRITICAL（secrets 外洩、SQL injection）→ 立即修復
   🟡 HIGH（XSS、CSRF）→ 當次修復
   🟢 MEDIUM（缺少 rate limit）→ 加入 backlog
      │
      ▼
3. 修復 🔴 CRITICAL
   - 修復漏洞
   - 輪替任何可能外洩的 secrets
   - 確認 .env / .gitignore 設定
      │
      ▼
4. 全域掃描
   - grep 整個 codebase 找類似問題
   - 檢查 git history 是否有 secrets 殘留
   - npm audit / pip audit
      │
      ▼
5. 驗證 & 記錄
   - 跑 /verify 確認修復沒壞其他東西
   - 記錄到 QA_RECORD.md
```

---

## AI / LLM / Agent 與 MCP 專屬資安審查 (吸收自 `cloudflare/security-audit-skill` `AI-AND-LLM.md`)

> 當系統讓語言模型參與受信任決策（RAG、持久記憶、Tool Calling、MCP Server/Client、Prompt 組裝與輸出渲染）時，核心追蹤資料流為：**不可信內容 → 模型/記憶 → 權限、工具呼叫或下游 Sink**。

### 跨邊界五元組證據契約 (Boundary-First Finding Contract)
- **Guardrail Prompt 不是資安邊界**：僅算決定論程式檢查、資源級授權驗證、隔離與最小權限憑證。
- **Confirmed Finding 必要條件**：必須精準點名 **Attacker ➔ Affected Principal / Resource ➔ Crossed Trust Boundary ➔ Deterministic Code Sink ➔ Observable Impact**。僅有誘導話術（Prompt Injection 文字本身）但未跨越信任邊界、或合法使用者直呼自己原本權限者，不得列為確認漏洞。

### 五大 Agentic 攻擊面檢查表

1. **Action-Binding vs. Authorization 分離（Confused Deputy）**
   - 授權檢查通過不代表動作合法：若攻擊者透過 RAG 文件、Issue 內容、網頁或工具回傳誘導代理在受害者合法權限下執行其未明確請求的操作，即屬 **Action-Binding 失敗**。
   - **防線**：強制將動作與正規化參數綁定至使用者明確同意的意圖；以最後組裝且經正規化的物件執行最終寫入。
2. **持久記憶與跨租戶上下文投毒 (Memory Poisoning & Context Bleed)**
   - 確認持久記憶（`SNAPSHOT.jsonl`、向量庫、摘要寫入）的寫入權限、來源標記（Provenance）與租戶/會話隔離鍵（Tenant/ACL Key），防止低信任觀測文字被摘要寫入長期記憶並於後續高權限會話升格為系統指令。
3. **Tool-Argument Sink Injection（結構化輸出不等於安全）**
   - LLM JSON Schema 僅保證欄位「形狀」，不保證安全；Handler 執行 SQL、Shell、路徑讀寫或外部 Fetch 前，仍須執行決定論邊界校驗（防目錄遍歷、SSRF 與命令注入）。
4. **MCP Identity & Metadata Confusion**
   - MCP Peer 回傳的 `tool description`、`schema` 或 `prompt` 僅作模型提示，嚴禁當作授權策略；透過已驗證連線、請求 ID 與唯一工具命名空間綁定呼叫，防止同名工具劫持或 Schema Coercion 繞過。
5. **Unbounded Delegated Loops（非受限代理迴圈）**
   - 禁止單一請求無限派生子代理、外部付費 API 或批次寫入；強制設置單請求迭代上限、子代理併發/深度上限（如 `MAX_CONCURRENT_SUBAGENTS = 3`）與失敗熔斷器。

---

## 全端實戰安全盲區與低誤報掃描 (吸收自 `floorplan/health.mjs`)

1. **密鑰掃描 Precision-over-Recall 原則**：
   - 通用密鑰字面值採 **Shannon 熵值（`>= 2.6` bits/char）+ 多語/樣板佔位符過濾**（如 `your`, `placeholder`, `changeme`, `${...}`, `<...>`, `00000000`），降低教學或 `.example` 檔案誤報；測試/範例檔降級提示，但真實前綴金鑰（`sk-`, `ghp_`, `AIza`, `AKIA`）仍嚴格阻斷。
2. **Supabase Edge Functions `verify_jwt` 盲區**：
   - **不可僅依賴 `verify_jwt: true` 當作認證邊界**：前端公開發佈的 `anon` key 本身即為合法 JWT，可直接通過 `verify_jwt` 閘門！
   - **防線**：Edge Function 內必須主動呼叫 `supabase.auth.getUser(token)` 驗證登入身分，並檢查資源所有權／RLS。
3. **金流 Webhook 強制簽章驗證**：
   - Stripe 等金流 Webhook 端點**嚴禁直接 `JSON.parse(req.body)` 處理業務邏輯**，必須使用 `stripe.webhooks.constructEvent(rawBody, sig, webhookSecret)` 或等價 HMAC 時序安全比對（`timingSafeEqual`）。
4. **未鑑權寫入端點與危險 CORS 組合**：
   - 所有狀態變更端點（`POST`/`PUT`/`PATCH`/`DELETE`，除登入/註冊/公開表單/Webhook 驗簽路由外）須具明確 Auth Middleware。
   - **危險 CORS**：嚴禁同時設定 `Access-Control-Allow-Origin: *`（或反射任意 `req.headers.origin`）搭配 `Access-Control-Allow-Credentials: true`。

### 5. 代理限流、白名單更新與雙端路徑解析 (Hardening Patterns, 吸收自 `addyosmani/agent-skills` 0.6.20)
- **代理後方 Rate Limit 歸因 (`#851`)**：反向代理/負載平衡器後方若未設定 `trust proxy`，`req.ip` 會退化為代理 IP 導致全站共用同一限流計數；須設精確 hop 數（禁設 `true` 防偽造 `X-Forwarded-For`）：
  ```typescript
  app.set('trust proxy', 1); // 精確匹配前置代理層數，嚴禁設 true
  ```
- **PATCH/UPDATE 欄位白名單 (`#865`)**：更新資源前一律經 Zod/Schema 顯式列出可修改欄位，丟棄 `ownerId`/`id`/`role` 等受保護欄位防 Mass Assignment：
  ```typescript
  const UpdateTaskSchema = z.object({
    title: z.string().trim().min(1).max(200),
    description: z.string().max(2000),
    priority: z.enum(['low', 'medium', 'high']),
  }).partial();
  ```
- **雙端 `realpath` 路徑 Containment (`#866`)**：檢查檔案路徑是否位於允許根目錄內前，**目標與 `ALLOWED_ROOTS` 兩側皆須先 `realpath()`**，避免 symlinked 系統根目錄（如 `/var`、`/tmp`）或 junction 導致誤拒或逃逸：
  ```typescript
  const target = await realpath(resolve(candidate));
  const roots = await Promise.all(ALLOWED_ROOTS.map((r) => realpath(r)));
  const inRoot = roots.some((r) => {
    const rel = path.relative(r, target);
    return rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel));
  });
  ```
