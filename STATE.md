# Loop State — 7-Phase Agentic Workflow

Last run: 2026-12-24T00:32:00+08:00 (INV_ARCH_01 確定性分層檢查、ast_guard 探針/自我比對攔截與 4 大 IDE 鏡像同步)

## Level 0: Macro Concept Anchor (Current Active Goal)

- **Active Goal**: 維持低 Token 常駐成本與 7-Phase v3.3.10 零漂移運行（Root ↔ Submodule SSOT 單一來源同步、IDE 鏡像 17+1 自動修剪對齊、`ast_guard.js` SWC Regex Fallback 與純吸收優化）。
- **Invariants Guard**: `INV_SAFE_01~05`, `INV_SCOPE_01~03`, `INV_VERIFY_01~08`, `INV_WEB_01`, `INV_TS_01`, `INV_ARCH_01`.

---

## High Priority (Current / Latest)

- [x] **確定性工程與驗證強化 (`INV_ARCH_01` + `ast_guard` + Skill, 2026-12-24)**: `loop_graph.py --check-layers` 與 `loop_drift.py` 啟用 `layers.json` 確定性跨層/分層循環檢查（修正未分層目錄誤漏與父目錄配置繼承）；`ast_guard.js` 補齊無斷言探針、負數/變數自我比對恆真斷言（放行 `NaN`）與全規則 `FIX:` 診斷；`test-audit` 與 `code-review` 內化 Spec by Example、Property-based/Metamorphic 與 Proof-First/Rule-Promotion，完成 4 大 IDE 鏡像對齊。

- [x] **`QwinkleTee/fastsh` (`v2.0.3`, MIT) 純吸收與 `/review` 加固 (2026-12-24)**: 經 Phase 0 審查拒裝 MCP/Hook，僅純吸收 `Smart Digest` 結構大綱兩段式蒸餾（`context-pruner`）與 Windows 防管線/stdin 假死護欄（`diagnosing-bugs`、`AGENTS.md`，並修正 PowerShell 5.1 `$null |` 寫法），同步 4 大 IDE 鏡像。

- [x] **上游技能純吸收升級與 `/review` 安全邊界加固 (2026-12-22)**:
  - **6 項核心技能＋3 份參考模組**：同步 `ponytail`（`v5.4.0` 邊界鄰值與 PR 閉環）、`code-review`＋`security-owasp.md`（`addyosmani 0.6.20` `#851/#865/#866`、`mattpocock` `#1608/#1603`、`#1634`；`/review` 將 `realpath` 路徑 containment 範例加固為 `path.relative()`）、`frontend-taste-v2`＋`anti-slop-guide.md`/`modern-web-platform.md`（`taste-skill v2.6`、`unslop` Proof/生圖確認、`emil/ui-research`、`modern-web-guidance v1.0.2–1.0.5`）、`karpathy-guidelines`（`#1620/#1621/#1603`）、`context-pruner`（`agy-fast v0.4.0` `#199/#241`）、`auto-snapshot`（`agentmemory v0.9.37–38` 截斷與斷線通報），全數 `≤15 KB` 並完成 4 大 IDE 鏡像（36 檔）對齊。
- [x] **v3.3.10 Always-On Token Diet & Zero-Drift Convergence (2026-12-18)**:
  - **常駐規則瘦身與 SSOT 擴充**：同步瘦身後之 `AGENTS.md`（`-29%`）、`GEMINI.md` 與 `.agents/AGENTS.md`（`-70%`），並將 `.agents/AGENTS.md` 納入 `scripts/loop_drift.py --sync-ssot`（20 筆核心 SSOT 檔案清單）。
  - **IDE 鏡像收斂 (`scripts/sync_promptscript.py --sync`)**：實作缺失目錄建立、`references/*.md` 同步與過期鏡像目錄自動修剪（保留 `promptscript`），`.agents`/`.claude`/`.factory`/`.github` 統一收斂為精準 17+1 技能；補齊 `tests/test_v3_upgrades.py` 單測。
  - **歷史治理歸檔與文件同步**：將 7 份舊根目錄治理檔歸檔至 `docs/archive/governance/`（對齊 `LOOP.md`），並更新 `README.md`（v3.3.10、Orchestrator 路由與 `/swarm`）與 `STATE.md` 相對路徑。
- [x] **`ast_guard.js` Regex Fallback & `test_local_guard.py` 隔離修復 (2026-12-16)**:
  - `@swc/core` 不可用時改走 regex fallback 持續阻斷 `INV_WEB_01`/`INV_TS_01`；離線 median tracker 測試隔離本機線上端點。

---

## Level 1: Meso Milestone Index (Completed Milestones)

| Version / Tag | Core Intent & Scope | Key Invariants Preserved | Detail Pointer |
| :--- | :--- | :--- | :--- |
| **v3.3.10 Token Diet & Sync** | Rule Slimming (-38%), Mirror Pruning (17+1), Legacy Archive & `ast_guard` Fallback | `INV_SAFE_04~05`, `INV_VERIFY_07`, `INV_WEB_01` | [High Priority](#high-priority-current--latest) |
| **v3.3.6 ~ v3.3.9 Governance** | Karpathy Risk Clarification, `agentmemory` Hygiene, `frontend-taste-v2`, Swarm Safety | `INV_SAFE_04~05`, `INV_VERIFY_05~08`, `goto=END` | [Milestones Archive](docs/history/MILESTONES_ARCHIVE.md) |
| **LSA + Archify + Autoloop** | Ward Semantic Bucket Recall (`arXiv:2610.42147v2`), Archify v3.2 ERD/Delta, Pure Diff | `INV_SAFE_04~05`, `INV_VERIFY_02~07` | [Milestones Archive](docs/history/MILESTONES_ARCHIVE.md#41-rtk-oss-v110-graphify-v09x-agent-autoloop-v110-archify-v32--lsa-absorption-2026-10-3111-05) |
| **DeepInfer + Astute + Harness²**| YOCO+SWA Replay (`W=5,K=2`), DSpark Schedule, Astute RAG & Experience Library | `SWA_BOUNDED_REPLAY`, `SHARS` | [Milestones Archive](docs/history/MILESTONES_ARCHIVE.md#35-harness-self-evolving-experience-library--dynamic-composer-reflexionpy) |
| **v1.0 ~ v3.3 Foundation** | Direct Write, 3-in-1 Audit, Handwired ReLU, SWC+LLMCompiler, Ponytail 7-Ladder | `INV_SAFE_04`, `INV_VERIFY_03`, `INV_ARCH_01` | [Milestones Archive](docs/history/MILESTONES_ARCHIVE.md) |

---

## Watch List

- [ ] **God Nodes & Drift**: 監控高耦合中樞並定期跑 `scripts/loop_drift.py` 與 `loop-audit` 維持 L3 (100/100)。
- [ ] **Memory & Ledger Sync**: 維持 `STATE.md < 6 KB`、`SNAPSHOT.jsonl` 200 行壓縮與 `/ponytail-debt` 追蹤。
- [ ] **IDE Mirror Convergence**: 修改 `./skills/` 後執行 `python scripts/sync_promptscript.py --sync --repo-only` 保持 4 鏡像零漂移。
- [ ] **Open-Source Pre-Flight Gate**: 未經 Phase 0 四維度審查與人類核准，嚴禁新裝外部 Repo 或全域 Skill。

---

## Recent Noise (ignored this run)

- 忽略 `.venv` 及暫存檔案的變動。
