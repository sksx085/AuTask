# /autask-eval — 零本机 token 并发提交 TaskArena（--no-wait）

请对已通过 `/autask-verify` 的 1 个或多个候选任务执行零本机付费 API token 的 TaskArena 平台实测提交：

1. **前置核验**：确认每个待提交任务对应的 `local-receipt.json` 中 `passed == true`，且 `autask audit` 阻断数为 `0`。
2. **异步并发提交（默认 `wait=false`）**：
   - 调用 MCP 工具 `autask_taskarena_submit`（传入 `entries` 列表与 `wait: false`），使用默认固化配置 `kimi-code(v5) + kimi-k3.1-pro`（`max_turns=50, timeout_sec=2700, BOHR_PUBLIC_IMAGE, verifier_workdir="/"`）；
   - 如任务已有旧 `arena_task_id`，自动复用以保持版本演进连续。
3. **核对提交回执并立即撤出**：
   - 核验所有条目 `ok == true` 且 `execution_warning == null`；
   - 将提交清单汇总为表格（学科 / `slug` / `task_id` / `task_version_id` / `run_id` / 本地三档分）；
   - **禁止轮询或阻塞等待**，交付 Run ID 后立即结束本轮等待用户后续通知。
