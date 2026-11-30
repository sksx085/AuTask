# /autask-batch — 面向 out 887 题的五学科批量扩产流水线

请按以下批量生产协议推进一批（默认每学科 1–3 题，共 5–15 题）的 AuTask v0.3 + FM-014 规模化扩题：

1. **按 P0 分诊队列选批与去重**：
   - 优先调用 MCP 工具 `autask_trajectory_lookup(tier="P0_CRITICAL_EASY", limit=20)` 拉取 `out-887-triage-priority.json` 中尚未改造、且旧弱模型得分 `>= 70` 的最高危原题，自动跳过 `DONE_V03` 题；
   - 对每道选中题调用 `autask_trajectory_lookup(paper_id=...)` 查看旧解法捷径信号，再核验精确非 Crossref UTC 溯源（优先 MDPI `/notes`、arXiv OAI `datestamp`）；
   - 为每道题匹配**彼此不重复**、HTTP 200 且严格早于 `paper_cutoff_utc` 的外部真实实验/高保真/人类 SOTA 数据源。
2. **并行构建与四步自验**：
   - 按学科/题目并行构建新候选目录（不改动旧版本）；
   - 每道题必须全绿通过 `autask_memory_check`、`autask_package`、`autask_verify_local`（含 `Ref - Naive >= +0.10`，数学题另过 `FM-014` 原生 C++ `-O3` 摸底 `<= 0.60`）与 `autask_audit`（`blocking == 0`）。
3. **统一并发挂起 TaskArena & 刷新看板**：
   - 调用 `autask_taskarena_submit`（`wait: false`）一次性并发提交本批全部过审题目，核验全员 `execution_warning: null`；
   - 将批次提交回执保存到 `state/batch-<date>.json`，并调用 `autask_cohort_board` 刷新 `OVERVIEW.md` 与 `board.html`。
   - 交付完整批次总表与 Run ID 后直接结束，不做阻塞等待。
