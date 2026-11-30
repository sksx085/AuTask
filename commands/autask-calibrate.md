# /autask-calibrate — 拉取 TaskArena 成绩、归因并输出下轮调难决策

请对指定的一个或多个 TaskArena `run_id` 执行闭环复盘与调难归因：

1. **拉取并归档实测回执**：调用 MCP 工具 `autask_taskarena_status`（`archive: true`），自动落盘至 `workspaces/<slug>/trace-<rid>/record.json`。
2. **先排假 0 分与误伤（`FM-010` / `T.01–T.04`）**：
   - 检查 `status`、`trace_status`、`error` 与耗时；若为 `AgentTimeoutError` 或 `max_turns` 截断导致未写输出，归类为重跑/提轮次，严禁误判为过难。
3. **按 AuTask v0.3 + FM-014 难带判定**：
   - **`[15, 65]` 且未误伤**：**ACCEPT（黄金闭环）**；只要满足 `Truth-Ceiling=1.0`、`Ref - Naive >= +10` 且无格式/口径坑，即使 `20–35` 分也不为刷分而放水；
   - **`> 70` 穿顶**：按 `FM-013` / `FM-014` 归因（若为纯优化/数学题立刻检查原生 C++ `-O3` 压测并收紧 `gap_floor` 或升维；若为数据预测题检查特征泄露或升级 OOD 留出跨度）；
   - **`< 15` 贴底**：排除隐式格式坑与高次幂过度压缩（确保 `checker.py` 轻幂 `<= 1.15`）后补充可迁移物理描述符。
4. 给出清晰的归因表与下轮动作建议（必要时运行 `autask diagnose` / `autask iterate`）。
