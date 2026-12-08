---
name: trust-governor
description: "BTC 熱力學信度校準 (T<0.65 棄權) 與 SHARS 逐段防幻覺治理。觸發：/trust, trust-governor, 防幻覺, 信度校準, btc, shars, rejection-sampling, 困惑即停."
---

# 🧠 Trust Governor — 熱力學行為信任與 SHARS 逐段防雪崩治理層

> **核心理念**：從主觀猜測升級為**「宏觀熱力學信度 ＋ 微觀逐段防雪崩拒絕採樣」**。
> 結合 **Behavioral Trust Clustering (BTC)** 與 Oxford/OATML **SHARS (ICML 2026)** 原理，在推論期主動篩除發散解，並對半真半假之片段執行**「原子事實動態重寫」**，徹底杜絕幻覺滾雪球（Hallucination Snowballing）。

---

## 🎯 When to Use

- 實作高難度或邊界複雜的核心演算法（加解密、金融計算、複雜資料庫交易、複雜正則）
- 長文本與多步驟架構規劃（防止前期微小錯誤在後續步驟滾雪球）
- 落地 Karpathy 護欄 #4「困惑即停 (Stop When Confused)」的數學量化依據
- 在 `/review`、`Auditor` 或 `Critic` 審查階段對關鍵程式碼進行行為等價探針測試

---

## 🔬 雙軌防禦體系 (Dual-Granularity Defense)

```mermaid
graph TD
    subgraph Macro["1. 宏觀層: BTC 熱力學信任門禁 (模組/函式級別)"]
        M1["採樣 K 個候選解 (K=3~5)"] --> M2["非對稱效用誘導 (PPV)"]
        M1 --> M3["行為探針聚類 (香農熵 σ)"]
        M2 & M3 --> M4["T = PPV × exp(-σ × T_comp)"]
        M4 --> M5{"T ≥ 0.65 ?"}
        M5 -- "Yes" --> M6["✅ ADMIT (採納模態解)"]
        M5 -- "No" --> M7["🛑 ABSTAIN (主動棄權/向用戶提問)"]
    end

    subgraph Micro["2. 微觀層: SHARS 逐段防雪崩採樣 (步驟/語句級別)"]
        S1["逐段 (Segment-wise) 即時生成"] --> S2["拆解為原子事實 (Atomic Claims)"]
        S2 --> S3{"語意熵檢驗 (Uncertainty ≤ 0.35)"}
        S3 -- "全數屬實" --> S4["✅ ACCEPT (放行該段)"]
        S3 -- "全數幻覺" --> S5["🛑 REJECT (Following 避坑重新採樣)"]
        S3 -- "部分屬實" --> S6["✍️ REWRITE (僅保留驗證事實動態重寫)"]
    end
```

---

## 🛠️ SHARS × Astute RAG 來源感知動態重寫協議 (Source-Aware Dynamic Rewriting)

當 Critic 或 Auditor 發現代碼、規劃或檢索記憶中存在「部分真實、部分幻覺」或**「內建先驗 vs 外部檢索衝突 (Knowledge Conflict)」**時，拆解原子事實必須綁定來源標籤（`[Internal]` 模型先驗 vs `[External: #ID/File]` 外部檢索），並產出重寫約束：

```text
Original statement had factual inaccuracies or knowledge conflicts.
VERIFIED TRUTHS (Must Keep - Consensus or Probe-Verified):
- [Internal + External Consensus] 驗證屬實的 API 呼叫 / 型別定義 A
- [External: AST/Test Verified] 專案實證屬實的商業邏輯 B

REJECTED / CONFLICTING CLAIMS (Must Omit or Arbitrate):
- [Internal Hallucination] 幻覺出的不存在函式庫 C
- [External Stale #ID] 檢索自過時記憶或無關檔案之廢棄參數 D (Evicted)

Task: Rewrite the segment incorporating ONLY verified truths.
```

> **物理仲裁鐵律 (Ground-Truth Arbitration)**：當 `[Internal]` 與 `[External]` 發生衝突（約佔 19.2% 案例）時，嚴禁主觀盲信任一方；必須以 **AST 呼叫圖 (`loop_graph.py`)、型別檢查或單變數探針測試 (`diagnosing-bugs` Phase 4)** 作為唯一物理裁判。若外部檢索屬語意無關雜訊，觸發空包彈熔斷回歸內建先驗與標準庫，但仍須遵守下方 Honest Disclosure 原則，不得將先驗記憶包裝為外部檢索結果。

---

## 🔍 外部檢索失敗驗證與降級協議 (Silent-Failure Guard)

1. **Exit 0 ≠ Success**：HTTP 401/403/404、空陣列、HTML 錯誤頁或無效 JSON，即使工具本身未拋出例外，一律判定為 `FAILED` 檢索。
2. **TLS Hard Stop**：憑證或 TLS 驗證失敗屬於終止錯誤，嚴禁使用 `-k`、`--insecure`、`-SkipCertificateCheck` 或關閉憑證回呼重試。
3. **Single-Hop Fallback Chain**：遇 HTTP 429 / 配額耗盡時，僅可切換至精準關鍵字檢索（2–5 個聚焦詞彙）重試 1 次；若 MCP 斷線或未暴露工具，僅可降級至 CLI/REST 1 次；降級仍失敗即停止。
4. **Honest Disclosure**：嚴禁將憑記憶回想的檔名、URL、Skill 名稱或文件內容偽裝為檢索結果；失敗時必須在回覆中向使用者明確告知檢索失敗。

---

## ⚡ 彈性驗證深度 (Elastic Depth) 與過循環熔斷 (Anti-Overthinking)

- **Skip Gate（Tier 0/1 不過度驗證）**：單純小修、確定性查詢或已有明確單元測試覆蓋的常規改動，預設跳過 BTC 多路採樣與 SHARS，避免無效算力消耗。
- **Elastic Depth（Tier 2/3 動態深度）**：多步驟推理或長規劃優先呼叫 `schedule_dspark_verification` 依累積信度動態截斷尾部低信心步驟。
- **Anti-Overthinking（過循環早停）**：重寫／重試循環連續 2 輪未產生新物理事證（AST/測試結果無變化）或 $\Delta \text{Trust} \le 0$ 時，立即停止循環並轉為 `ABSTAIN` 向人類釐清，防止陷入重複思考。

---

## 💻 內建 Python 腳本調用 (`skills/trust-governor/scripts/governor.py`)

本模組提供零外部依賴的純 Python 標準庫實作，可直接在 Agent 內部調用：

### 1. 宏觀 BTC 候選解評估
```python
from governor import evaluate_candidates, Decision

candidates = ["def f(n): return n * 2", "def f(n): return n + n", "def f(n): return 2 * n"]
confidences = [0.95, 0.90, 0.92]
probe_runner = lambda code: (20, 40)

res = evaluate_candidates(candidates, confidences, probe_runner, threshold=0.65)
if res.action == Decision.ADMIT:
    print(f"✅ 通過熱力學門禁: Trust={res.trust}, 採用: {res.modal_answer}")
```

### 2. 微觀 SHARS 逐段驗證與重寫
```python
from governor import evaluate_segment, SegmentAction

segment = "Lin is an AI researcher who won the 1990 Nobel Prize in Chemistry."
claims = ["Lin is an AI researcher", "Lin won 1990 Nobel Prize in Chemistry"]

def verifier(claim):
    if "Nobel" in claim:
        return False, 0.95  # 幻覺
    return True, 0.05       # 屬實

res = evaluate_segment(segment, claims, verifier, uncertainty_threshold=0.35)
if res.action == SegmentAction.REWRITE:
    print("✍️ 觸發動態重寫！提示詞：\n", res.rewrite_prompt)
```

### 3. DSpark 累積信心排程與動態變長驗證 (`schedule_dspark_verification`)
汲取自 DeepInfer `mtp_varlen.hpp`，針對多步規劃或連續草稿步驟 $k \in \{1..K\}$，計算路徑累積信度 $C_k = \prod_{j=1}^k p_j$ 並以邊際吞吐效率 $\frac{1 + \sum_{j=1}^k C_j}{\text{baseline\_cost} + \text{slope} \cdot k}$ 動態決定最佳驗證深度 $k^*$（砍掉 ~30% 低信心尾部算力）：
```python
from governor import schedule_dspark_verification

# 當第 3 步信心驟降時，自動截斷於 best_k=2，不浪費後續 3 步的驗證與生成 Token
sched = schedule_dspark_verification([0.92, 0.88, 0.35, 0.20, 0.10])
print(f"⚡ DSpark 最佳驗證深度: {sched.selected_depth}/5 (Truncated={sched.truncated})")
```
