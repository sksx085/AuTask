# AuTask v0.3 + FM-014 · Cursor 插件体系使用手册

AuTask 采用**单源三端兼容架构**（同一套 Python 引擎、106 项本地准则与 `FM-001`–`FM-014` 记忆库，同时原生兼容 **Cursor IDE/CLI**、**Antigravity** 与 **Codex**）。

---

## 一、插件组件总览

```text
autask/
├── .cursor-plugin/plugin.json        # Cursor 官方插件清单
├── mcp.json                          # Cursor MCP 服务声明
├── mcp/autask_mcp_server.py          # 零依赖 Python3 stdio MCP Server（10 个确定性工具，含 qwen4-max 改写与历史轨迹秒查）
├── rules/
│   ├── autask-core.mdc               # alwaysApply 常驻核心红线（四轨外推 + 三档门控 + 零本机 token）
│   ├── autask-harbor-package.mdc     # 题包关键文件自动护栏（Harbor 1.4 / checker / 精确 UTC）
│   └── autask-math-cpp-gate.mdc      # 数学轨道四 FM-014 原生 C++ -O3 压测护栏
├── commands/
│   ├── autask-author.md              # /autask-author  单题四轨构建流水线
│   ├── autask-verify.md              # /autask-verify  四步本地三档验包 + 106 项审计
│   ├── autask-eval.md                # /autask-eval    零本机 token 并发提交 TaskArena（--no-wait）
│   ├── autask-calibrate.md           # /autask-calibrate 拉取实测成绩、归因与下轮决策
│   └── autask-batch.md               # /autask-batch   面向 out 887 题五学科批量扩产
├── skills/
│   ├── autask/SKILL.md               # 总控技能
│   ├── autask-harden/SKILL.md        # 四轨外部真值预测 + FM-014 专项加难技能
│   └── autask-calibrate/SKILL.md     # 轨迹归因与迭代调难技能
├── hooks/
│   ├── hooks.json                    # Cursor 生命周期安全钩子配置
│   └── autask_guard.py               # 拦截明文密钥泄露、废弃远端核验器与 solution/ 消融污染
├── templates/
│   └── GOLDEN_CALIBRATION_BENCHMARKS.md  # 10/10 全五学科实证黄金定标总表
└── scripts/
    ├── autask.py                     # 统一确定性 CLI
    └── install_cursor.py             # 一键安装 / 状态自检 / 卸载 / 便携 ZIP 打包器
```

---

## 二、一键安装与团队分发

### 1. 本机安装（全局 `~/.cursor` + 项目 `<repo>/.cursor`）
```bash
python3 $AUTASK_HOME/scripts/install_cursor.py \
  --scope both \
  --project-dir /path/to/your/workspace
```
- **安全无损合并**：安装器只会合并 `mcpServers.autask`，完整保留你已有的 `overleaf` 等 MCP 配置和 `~/.cursor/hooks.json` 中的 Orca 钩子。
- 查看状态：`python3 scripts/install_cursor.py --status`
- 一键卸载：`python3 scripts/install_cursor.py --uninstall`

### 2. 团队跨机器分发（便携 ZIP）
```bash
python3 scripts/install_cursor.py --export-zip ./exports/autask-cursor-plugin-v0.3.1.zip
```
其他同学拿到 ZIP 解压后，只需进入目录执行一次：
```bash
python3 scripts/install_cursor.py --scope both --project-dir /path/to/your/workspace
```
安装器会自动将 `mcp.json` 与 `hooks/hooks.json` 指向解压后的本机绝对路径，重启/刷新 Cursor 即可零配置使用。

---

## 三、在 Cursor 中如何使用

1. **斜杠命令（Agent Chat 直接输入）**：
   - `/autask-author`：把指定 `out` 原题升级为外部真实真值预测 / SOTA 题包
   - `/autask-verify`：一键跑 `memory check` + `package` + `verify-local` + `audit`
   - `/autask-eval`：零本机 token 并发挂起 TaskArena（`--no-wait`）
   - `/autask-calibrate`：拉取 Run ID 回执、归因并决定下轮动作
   - `/autask-batch`：五学科批量扩产推进
2. **原生 MCP 工具（10 个，Cursor Agent 自动调用，也可直接点名）**：
   - `autask_doctor`、`autask_memory_check`、`autask_trajectory_lookup`、`autask_package`、`autask_verify_local`、`autask_audit`、`autask_qwen_rewrite`、`autask_taskarena_submit`、`autask_taskarena_status`、`autask_cohort_board`
3. **自动触发规则（`.mdc`）**：
   - 打开项目后 `autask-core.mdc` 全局常驻；编辑 `task.toml`、`checker.py`、`solve.py`、`instruction.md`、`source_provenance.json` 时自动激活 `autask-harbor-package.mdc`；编辑数学题时自动激活 `autask-math-cpp-gate.mdc`。
