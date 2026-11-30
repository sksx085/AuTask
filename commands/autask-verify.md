# /autask-verify — 一键执行 AuTask v0.3 本地三档验包与 106 项准则审计

请对当前指定（或用户刚提及）的候选目录与 `slug` 依次执行以下 4 步确定性本地验证（优先调用 AuTask MCP 工具，若未挂载则走 `python3 $AUTASK_HOME/scripts/autask.py`）：

1. **`autask_memory_check`**：核验 `FM-001`–`FM-014` 零违例、零警告；
2. **`autask_package`**：完成权限归一化（`0755`/`0644`）、零软链接/缓存检查并生成 Harbor 1.4 独立判分导出包；
3. **`autask_verify_local`**：在无网隔离 Docker 容器中实跑三档门控，汇总：
   - `Truth-Ceiling == 1.0000`
   - `Nop == 0.0000`
   - `Naive <= 0.15`
   - `5m-Ref ∈ [0.22, 0.38]` 且 `Ref - Naive >= +0.10`
   - `harbor lint == 0`、`SSH == OK`
4. **`autask_audit`**：运行本地确定性 TB-Science 106 项准则审计（含 `P0.01`），确认 `blocking_failure_count == 0`。

若有任一阻断项失败，直接定位根因并给出最小精准修复方案；全部通过后以简洁 Markdown 表格汇报验包回执。
