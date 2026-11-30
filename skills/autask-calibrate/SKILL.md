---
name: autask-calibrate
description: AuTask v0.3 轨迹归因与多轮自动迭代调难技能：联合解读 TaskArena kimi-code + kimi-k3.1-pro 实测轨迹、breakdown 细项、本地三档验包回执与 TB-Science 106 项准则，输出并持久化下轮默认调难决策，通过 autask iterate 驱动多轮自动升级加难。
---

# AuTask v0.3 轨迹归因与多轮自动调难规范

严禁「只看一个总分就盲目改题」，也严禁「只给静态建议不驱动下一轮」。每次 `autask eval` 与 `autask audit` 完成后，必须依次执行 **`autask diagnose` → `autask iterate`**，让诊断结论直接作为下一轮的默认执行选择。

## 诊断决策 → 下轮默认动作映射表

| 诊断决策 (`decision`) | 自动写入的下轮默认动作 (`default_next_action`) | 触发条件 | `autask iterate` 自动执行方式 |
|---|---|---|---|
| **`REPAIR_CONTRACT`** | `auto_rerun_eval_higher_timeout` / `auto_rerun_eval_more_turns`（`FM-010`）或 `auto_repair_contract` | 三档本地验包未通过（`truth_ceiling_ok` / `oracle_ok` / `naive_ok` / `nop_ok` / `lint`）、本地 TB-Science 准则阻断（含 `P0.01`）、超时异常或 `max_turns` 截断假 0 分 | 超时或轮次截断自动提高配置重跑；代码/契约/去标识化缺陷输出工单回 S1 修复 |
| **`NEED_EVAL`** | `auto_eval` | 尚无有效 `kimi-code + kimi-k3.1-pro` 实测分 | 自动经 TaskArena 零本机 token 执行 `autask eval --backend taskarena` |
| **`HARDEN_DE_WHITEBOX`** | `auto_harden_next_version`（目标目录自动递增 `v(N+1)`） | 0 阻断且实测得分 `> 70.0`（或 `(65, 70]` 且轮数 `<= 10`） | 自动生成含 **P0 真实真值预测 Tier 1/2/3 升级指令** 与被攻破项清单的 `next-round-brief.md` |
| **`SOFTEN_OR_CLARIFY`** | `auto_soften_or_clarify`（目标目录自动递增 `v(N+1)`） | 0 框架异常且非 `FM-010` 截断，但得分 `< 15.0` | 对照 TB-Science `T.01–T.04` 核查隐藏约定、量纲/字段歧义、过窄归一化标尺或过度探索诱因，自动生成校准工单 |
| **`NEED_CONFIRM`** | `auto_confirm` | 快筛落入 `[15, 65]`（或 `<= 70` 且轮数 `> 10`），尚未复核 | **自动执行独立复核（`--confirm`）**并重新诊断 |
| **`ACCEPT`** | `auto_freeze_accept` | 快筛与复核均达标且本地三档验包 + TB-Science 0 阻断 | **自动冻结 `.zip`、三档验包回执、准则审计与诊断报告**至 `workspaces/<slug>/frozen/` |
| **`ESCALATE`** | `escalate_to_human` | 达 `max_auto_rounds = 3` 仍未收敛 | 自动写入一页 `escalation-report.md` 供人工裁决，不阻塞队列其余题目 |

## v0.3 三级递进自动加难梯度（彻底转向外部真实真值）

1. **Tier 1（转向真实论文真值预测，破除 `FM-013`）**：放弃任何 AI 自编封闭方程，按论文类型切入四轨路由（`empirical_ood` / `review_meta_ood` / `high_fidelity_surrogate_ood` / `theoretical_sota_bound`），完成去标识化与三档本地验包，删除题面分步配方与中间路标分（`A.06` / `FM-009`）。
2. **Tier 2（深化真 OOD 外推轴）**：淘汰随机切分与任何合成代理模拟器；将切分轴升级为真正的**跨化学家族 / 跨材料体系 / 跨实验室（Leave-One-Study-Out）/ 跨温压与雷诺数区间**外推，确认通用黑盒基线（Ridge / XGBoost / MLP）`<= 35–45` 分，唯有领域机理与物理约束才能拉高得分。
3. **Tier 3（跨研究联合多性质预测 + 校准不确定度）**：升级为多文献 Leave-One-Study-Out 联合多性质外推与预测区间覆盖率联合评分（或纯数学易验难构极值证书 / 严格文献 SOTA 对偶界），确保朴素基线 `<= 15`、5 分钟无泄漏参考解 `22–38`（领先朴素 `>= +10` 分、评分映射线性/轻幂 `<= 1.15`）、前沿模型 60 分钟实测稳定落入 `25–55`。
