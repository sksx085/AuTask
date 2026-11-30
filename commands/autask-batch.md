# /autask-batch — 面向 out 887 题的五学科批量扩产流水线

请按以下批量生产协议推进一批（默认每学科 1–3 题，共 5–15 题）的 AuTask v0.3 + FM-014 规模化扩题：

1. **选批与去重**：
   - 检查 `state/cohort/manifest.json`、`state/stress-test-*.json` 与 `templates/GOLDEN_CALIBRATION_BENCHMARKS.md`，跳过已闭环原题；
   - 从 `$AUTASK_SOURCE_ARCHIVE_DIR/*.zip` 与 `release-inventory.json` 中按学科均衡抽选具备精确非 Crossref UTC 溯源（优先 MDPI `/notes`、arXiv OAI `datestamp`）的新原题；
   - 为每道题匹配**彼此不重复**、HTTP 200 且严格早于 `paper_cutoff_utc` 的外部真实实验/高保真/人类 SOTA 数据源。
2. **并行构建与四步自验**：
   - 按学科/题目并行构建新候选目录（不改动旧版本）；
   - 每道题必须全绿通过 `autask_memory_check`、`autask_package`、`autask_verify_local`（含 `Ref - Naive >= +0.10`，数学题另过 `FM-014` 原生 C++ `-O3` 摸底 `<= 0.60`）与 `autask_audit`（`blocking == 0`）。
3. **统一并发挂起 TaskArena & 刷新看板**：
   - 调用 `autask_taskarena_submit`（`wait: false`）一次性并发提交本批全部过审题目，核验全员 `execution_warning: null`；
   - 将批次提交回执保存到 `state/batch-<date>.json`，并调用 `autask_cohort_board` 刷新 `OVERVIEW.md` 与 `board.html`。
   - 交付完整批次总表与 Run ID 后直接结束，不做阻塞等待。
