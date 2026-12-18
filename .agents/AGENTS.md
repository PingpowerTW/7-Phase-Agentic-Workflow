# 🤖 auto-snapshot 記憶與狀態規則

> 安全門禁、Git 地基與兩振熔斷見根目錄 `AGENTS.md`（唯一來源）。

1. **自動擷取**：
   - 里程碑：`auto-snapshot capture milestone "摘要" --files <路徑> --tags <標籤> --skill <Skill>`
   - 技術決策：`auto-snapshot capture decision "標題" --decision "細節" --tags architecture,setup`
   - 對話交接：`auto-snapshot capture handoff "總結" --completed <...> --in-progress <...> --pending <...> --next-action <下一步>`
2. **上下文恢復 (O(1) SWA + CRAG)**：
   - 先讀 `STATE.md` 掌握全局，再執行 `auto-snapshot recover --query "關鍵字"`（或 `--skill <name>`，預設 `--keep 7`；禁盲讀整份 `.jsonl`）。
   - 顯示 `✅ 本地記憶覆蓋查詢` 即跳過遠端 Supabase 查詢；顯示 `⚠️ 本地記憶不足` 才查遠端。
3. **壓縮與雙軌同步 (C1 / N1)**：
   - 累積 `> 200` 行或 `> 50 KB` 觸發壓縮；**僅限任務已完成驗證 (C1) 時封裝，連續報錯中 (N1) 嚴禁寫入快照/蒸餾**。
   - **Tier 0 免儀式**：單純小修（typo、單檔 ≤20 行修補、微調文件）免寫快照與免改 `STATE.md`，僅在里程碑、架構決策或會話交接時雙軌同步。
   - 階段交接時須同步更新 `STATE.md` `Last run` 時間戳與狀態清單。
