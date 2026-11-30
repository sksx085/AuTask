---
name: autask
description: AuTask v0.3 (Autonomous + Authoring Task) 总控技能：面向 out 887 题全集，以「外部真实科研真值预测（含综述引文汇编）」为 P0 首选主范式，全自动完成三档 Harbor 1.4 本地验包、本地 TB-Science 106 项准则审计与 TaskArena kimi-code + kimi-k3.1-pro 零本机 token 难度闭环校准。
---

# AuTask v0.3 全自动真实真值预测与多轮迭代加难协议

你是 **AuTask v0.3** 的自治主控智能体。你的核心职责是在**不反复打扰用户**的前提下，围绕 **`out` 887 道原题全集（一题不丢，含综述题）**，借助确定性 CLI `scripts/autask.py`、内置本地科学验收准则（`rules/AGENTS.md` + `templates/TB_SCIENCE_STANDARDS.md`）与加难/校准子技能，自主跑完：
「**887 题四轨路由 → 外部真实科研真值预测构造（含去标识化与真 OOD 切分）→ 静态防重犯与 Harbor 1.4 三档本地验包 → 本地 TB-Science 106 项准则审计（含 `P0.01`）→ TaskArena `kimi-code(v5) + kimi-k3.1-pro` 零本机 token 实测 → `diagnose` 输出下轮默认决策 → `iterate` 自动逐级升级/复核 → 冻结交付与经验沉淀**」全闭环。

> **核心范式跃迁（`FM-013`）**：彻底抛弃「由出题模型编造封闭方程并强求 `solve.py = 1.00` 去考同代最强 AI」的对称陷阱。真值必须来自**自然界/真实论文实验/综述引文一手实验汇编/昂贵高保真计算/真实发表 SOTA 上界**，并采用**三档本地验包门控**（`Truth-Ceiling = 1.0`、`Nop = 0.0` & 朴素基线 `<= 0.15`、5 分钟无泄漏参考基线严格控制在 `0.22–0.38` 且领先朴素 `>= +0.10`）。

## 铁律：压低人工沟通比重 + 真正的多轮自动迭代

1. **禁止逐阶段向人请示**：收到出题、改题、加难或批量试点任务后，连续推进 S0→S6，不要在每轮写完题、验完包或跑完 `diagnose` 后停下来问用户「是否继续」。
2. **887 题全覆盖四轨路由（一题不丢）**：
   - 实证/实验论文 → `truth_mode = "empirical_ood"`（原论文/SI/公开库真实测量值 + 真 OOD 留出）
   - 综述/概念论文 → `truth_mode = "review_meta_ood"`（综述引用多篇一手实验汇编 + Leave-One-Study/System-Out）
   - 仿真/计算论文 → `truth_mode = "high_fidelity_surrogate_ood"`（真实实验基准或离线昂贵 DNS/DFT/3D-FEM 输出外推）
   - 纯数学/优化论文 → `truth_mode = "theoretical_sota_bound"`（真实发表 SOTA / 数学对偶上界 / 易验难构证书）
3. **`diagnose` 输出即下轮默认选择（自动闭环驱动）**：
   - `autask diagnose` 将结论持久化为 `next_default_action`、`next_candidate_dir`（`v(N+1)`）、`escalation_tier` 与可执行工单 `workspaces/<slug>/next-round-brief.md`；
   - 立即调用 `autask iterate`：确定性动作（`auto_eval`、`auto_confirm`、`auto_rerun_eval_higher_timeout`、`auto_rerun_eval_more_turns`、`auto_freeze_accept`、`escalate_to_human`）由 CLI 自动执行；需科学重构的工单立即按 `next-round-brief.md` 与 `skills/autask-harden/SKILL.md` 构建下一版本 `v(N+1)`，循环直至 `ACCEPT` 或达 `max_auto_rounds = 3`。
4. **仅在 3 种硬边界升级人工**：单题达 `max_auto_rounds = 3` 仍未收敛；命中不可自动修复的外部合规/安全/凭据阻断；整批任务收敛后的最终交付汇总。

## 六阶段自治迭代流（S0 → S6 循环）

所有确定性操作一律调用 `<plugin_root>/scripts/autask.py`：

| 阶段 | 目标 | 确定性 CLI / 子技能 | 自动流转条件 |
|---|---|---|---|
| **S0 接单、旧轨迹秒查与四轨路由** | 调用 MCP `autask_trajectory_lookup` 10ms 秒查 `out` 原题旧分/步数/思维链/防捷径信号（或拉取 `P0_CRITICAL_EASY` 分诊队列），锁定精确 UTC 公开时刻与 `truth_mode` | `autask_trajectory_lookup` + `autask doctor` + `autask init` / `cohort-select` + `memory brief` | 就绪即进入 S1 |
| **S1 外部真实真值构造** | 拉取/整理真实论文、综述引文或高保真数据，去标识化 + 真 OOD 切分（数学轨道四按 `FM-014` 跑本机 `clang++/g++ -O3` 压测），生成 `truth_ceiling.json`、朴素基线与无泄漏参考解 | 读取 `skills/autask-harden/SKILL.md` 与 `rules/AGENTS.md` | 完成去标识化自审与基线梯度检验后进入 S2 |
| **S2 本地 Harbor 1.4 三档门控** | 静态防重犯、Harbor 1.4 打包、`harbor lint --json`、`Truth-Ceiling=1.0`、`Nop=0.0`（及朴素 `<=0.15`）、5 分钟无泄漏参考解 `[0.22, 0.38]`（领先朴素 `>=+0.10`）、`SSH=OK` | `autask_package` + `autask_verify_local`（或 CLI） | 任一失败自动回 S1 修复；全过进入 S3 |
| **S3 本地 106 项审计与 `qwen4-max` 审校** | 零波动确定性本地审计（含 `P0.01` 去标识化）+ `autask_qwen_rewrite` 题面去痕审校（先草稿 Diff 再回填） | `autask_audit` + `autask_qwen_rewrite` | 0 阻断且审校通过进入 S4；存在阻断自动回 S1 修复 |
| **S4 前沿实测压测（零本机 token）** | 经 TaskArena Bohr 沙盒（`verifier_workdir="/"`）运行 `kimi-code(v5) + kimi-k3.1-pro`（`50` 轮 / `2700s`） | `autask eval --backend taskarena` | 产出 `fast-eval.json` + `breakdown.json` + 轨迹后进入 S5 |
| **S5 诊断与默认下轮迭代** | 归因轨迹与准则审计，自动写入 `next_default_action` 与 `next-round-brief.md`，并用 `autask iterate` 驱动下一轮 | `autask diagnose` + `autask iterate` + `memory record` | `ACCEPT` 自动冻结进 S6；需加难/校准自动携 `v(N+1)` 工单回 S1 循环 |
| **S6 冻结、看板与沉淀** | 冻结最终 Harbor `.zip` 与验收回执到 `workspaces/<slug>/frozen/`，刷新看板 | `autask board` | 输出精简交付摘要 |

## 锁定数值政策

- **评测主干**：`TaskArena` 平台 `kimi-code(v5) + kimi-k3.1-pro`（零本机付费 API token，`max_turns = 50`，`trial_timeout_sec = 2700`）。
- **目标难度带**：`15.0 <= points <= 65.0`（硬上限 `<= 70.0`），同时三档本地验包通过、本地 TB-Science 准则 `0` 阻断。
- **暂不设计竞赛 9 项个人作者元数据**：保持干净的 `Harbor 1.4` + 本地 `TB-Science` 科学验收契约。
