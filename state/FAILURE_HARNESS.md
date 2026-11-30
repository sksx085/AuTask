# AuTask 跨题失败记忆与防重犯硬约束库（Failure Memory Harness）

- 更新时间：`2026-11-30T08:35:55Z`
- 当前已沉淀模式数：**4**

| ID | 适用学科 | 阶段 | 标题 | 全队列硬约束 |
|---|---|---|---|---|
| `FM-001` | all | `bohrium_above_70` | 禁止离散时间步/统计估计量口诀式直喂（Prose-Pseudocode Spoonfeeding） | 只给物理/统计定义、边界条件与目标输出，绝不口授离散更新步或估计量拼装口诀。 |
| `FM-009` | all | `bohrium_above_70` | 白盒闭式规格说明书在多轮交互式 Agent 下被逐项编码击穿 | 只给研究场景、带噪/混杂观测数据与最终留出目标；删除中间路标分，引入机制辨析或非凸耦合。 |
| `FM-013` | all | `frontier_above_70` | 同代模型能力对称陷阱：AI 自编封闭题考同代最强 AI（Same-Tier Author-vs-Testee Symmetry Trap） | [P0 首选主范式] 面向 out 887 题全集，优先彻底转向『外部真实科研真值预测』：实证论文取原论文/SI/公开库真实测量值做真 OOD 留出切分（empirical_ood）；综述论文汇编综述引用一手实验做 Leave-One-Study/System-Out 预测（review_meta_ood）；仿真论文取真实实验基准或离线昂贵 DNS/DFT/3D-FEM 输出外推（high_fidelity_surrogate_ood）；纯数学锚定文献 SOTA/数学对偶上界（theoretical_sota_bound）。真值来自自然界/真实文献，而非出题模型的 solve.py。 |
| `FM-099` | 数学 | `bohrium_above_70` | 测试模式 | 测试约束 |

## FM-001 · 禁止离散时间步/统计估计量口诀式直喂（Prose-Pseudocode Spoonfeeding）
- **根因**：公开 instruction.md 将离散推进步骤或估计量拼装式逐句口授，模型直接翻译代码即得高分。
- **硬约束**：只给物理/统计定义、边界条件与目标输出，绝不口授离散更新步或估计量拼装口诀。
- **交卷自检**：运行 autask memory check 确认 0 条口授式命中。
- **已登记案例数**：0

## FM-009 · 白盒闭式规格说明书在多轮交互式 Agent 下被逐项编码击穿
- **根因**：题面给出完整分步估计路线与中间路标计分项，多轮交互式 Python/SciPy Agent 可自检调试至 86-100 分。
- **硬约束**：只给研究场景、带噪/混杂观测数据与最终留出目标；删除中间路标分，引入机制辨析或非凸耦合。
- **交卷自检**：必须通过 TaskArena kimi-code + kimi-k3.1-pro 实测快筛，得分落在 15-65（严格 <= 70）。
- **已登记案例数**：0

## FM-013 · 同代模型能力对称陷阱：AI 自编封闭题考同代最强 AI（Same-Tier Author-vs-Testee Symmetry Trap）
- **根因**：出题模型与被测前沿模型（如 kimi-k3.1-pro）处于同一能力世代，凡出题模型能写出 1.00 满分参考解的封闭合成方程/变分/优化题，被测模型给足 60 分钟 Python/SciPy 同样大概率暴力推导打穿 85-100 分。
- **硬约束**：[P0 首选主范式] 面向 out 887 题全集，优先彻底转向『外部真实科研真值预测』：实证论文取原论文/SI/公开库真实测量值做真 OOD 留出切分（empirical_ood）；综述论文汇编综述引用一手实验做 Leave-One-Study/System-Out 预测（review_meta_ood）；仿真论文取真实实验基准或离线昂贵 DNS/DFT/3D-FEM 输出外推（high_fidelity_surrogate_ood）；纯数学锚定文献 SOTA/数学对偶上界（theoretical_sota_bound）。真值来自自然界/真实文献，而非出题模型的 solve.py。
- **交卷自检**：task.toml 明确声明 truth_mode；真实真值预测题通过三档本地验包（Truth-Ceiling=1.0、Nop=0.0/朴素<=0.15、5 分钟无泄漏参考基线严格控制在 0.22-0.38 且领先朴素 >= +0.10，评分映射优先线性/轻幂 <= 1.15）。
- **已登记案例数**：0

## FM-099 · 测试模式
- **根因**：unit test
- **硬约束**：测试约束
- **交卷自检**：交卷前通过 autask verify-local 与 autask eval。
- **已登记案例数**：1
