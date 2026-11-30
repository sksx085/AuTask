---
name: autask-harden
description: AuTask v0.3 专项加难与防最强编程 Agent 满分技能（P0）：彻底破除同代模型能力对称陷阱（FM-013），将 out 887 题全集（含实证、综述、仿真与纯数学论文）全面升级为「外部真实科研真值预测 + 三档验包」主范式。
---

# AuTask v0.3 真实真值预测与防满分加难指南（P0 核心规范）

## 血的实证教训（`FM-011` / `FM-012` / `FM-013`）

1. **`FM-011`（残差神谕天花板）**：完全去白盒的生物学 `v5`（零公式、带混杂+批漂移+EIV+过离散），`kimi-k3.1-pro` 42 步凭 `AIC/NLL` 爬梯拿 **`90.62`** 分（Run `ca9d392c`）。
2. **`FM-012`（30 秒参考脚本天花板）**：完全无残差神谕的 312 维非凸 MINLP 材料学 `v4`，`kimi-k3.1-pro` 61 步（60 分钟）手写向量化 NumPy 导数 + 2-opt，反超 34 秒参考解 `+16.5%` 拿 **`100.00`** 分（Run `b3537808`）。
3. **`FM-013`（同代模型能力对称陷阱）**：出题模型与 `kimi-k3.1-pro` 处于同一能力世代。只要一道题是「由出题 AI 编造封闭方程并写出 `1.00` 满分 `solve.py`」，被测同代最强编程 Agent 凭 60 分钟 Python/SciPy 同样大概率暴力推导打穿。

**根本破局**：不再让 AI 自己编题去考同代 AI，而是**让它预测自然界与真实文献的外部真实真值**！

---

## P0 面向 `out` 887 题全集的四轨路由规范（一题不丢）

每次接手 `out` 原题或执行 `HARDEN_DE_WHITEBOX`，先判定原论文类型，再严格按对应轨道构建：

### 轨道一 · 实证 / 实验 / 观测论文（`truth_mode = "empirical_ood"`，P0 主力）
- **数据来源**：来源论文正文/表格、补充材料（SI）或关联公开实测数据库（Materials Project / NIST / PubChem / GEO / NOAA / Dryad / Zenodo 等）。
- **真 OOD 留出切分（禁止随机切分！）**：
  - 材料/化学：按**化学家族 / 阳离子族 / 配体骨架 / 空间群 / 合成温度区间**整组留出；
  - 生物/医学：按**独立细胞系 / 独立患者队列 / 独立实验批次 / 基因家族**整组留出；
  - 环境/地学：按**独立监测站点 / 独立年份或极端气候事件 / 独立流域**整组留出；
  - 留出集规模建议 **25–200 个真实测量点**（或多条完整实验曲线），确保模型参数记忆无法背诵。
- **去标识化防查表**：
  - `instruction.md` 与 `/app/data/` 中**严禁出现原论文标题、作者、原始 DOI、样品俗称、地名/机构编号**；
  - 全部替换为匿名编号（如 `sample_001`、`family_A`、`site_04`）+ **精确完整的物理/化学/生物/几何数值描述符与实验条件**。

### 轨道二 · 综述 / 概念型论文（`truth_mode = "review_meta_ood"`，综述题专属破局）
- **严禁抛弃综述题，也严禁退回 AI 自编合成方程！**
- **方法 2A（首选）· 综述引文一手实验汇编（Cross-Paper Meta-Dataset）**：
  - 提取该综述**直接引用的 5–20 篇一手实验论文**关于同一核心物理/化学/生物量的实测数据（例如附着结晶综述引用的赤铁矿、TiO₂、ZnO、CaCO₃、Au 纳米晶在原位 TEM/AFM/SAXS 下的真实定向附着动力学、错配角、临界能垒或生长速率）；
  - 按 **Leave-One-Study-Out / Leave-One-System-Out** 留出整篇独立实验室研究或整个材料体系作为真值；
  - 在 `tests/source_provenance.json` 中显式写入 `cited_studies` 数组（每篇含 DOI、发表时间、摘录表/图位置）。
- **方法 2B（补充）· 综述核心物理量权威实测库**：
  - 若综述偏定性、引文实测表分散，则取该综述核心物理量在权威公开实测库（NIST / ICSD / Materials Project / NASA TMR / NOAA 等，且记录早于 `paper_cutoff_utc`）的真实测量数据做跨工况 OOD 留出，并在 `tests/source_provenance.json` 记录 `data_sources`。

### 轨道三 · 计算流体 / DFT / 相场 / 地球数值模式论文（`truth_mode = "high_fidelity_surrogate_ood"`）
- 严禁放一个 100 行可向量化的 `simulator.py` 到 `environment/`（`FM-012`）；
- 以**真实风洞/水槽实验基准，或离线昂贵 3D DNS / 全套 DFT / 超细网格 FEM 算例的真实输出**作为留出真值（给低雷诺数/部分几何/部分组分观测，预测高雷诺数/新几何/长时非线性演化的真实物理量），使 60 分钟常规代码既无法暴力重算昂贵真值、也无 `χ²/dof → 1` 残差神谕。

### 轨道四 · 纯数学 / 组合 / 理论优化论文（`truth_mode = "theoretical_sota_bound"`）
- 仅用于天然无实验实测数据的纯数学/算法/控制题；
- 满分线 `1.0` **严禁**由 30 秒参考脚本定标（`FM-012`），必须锚定**真实发表 SOTA、严格数学对偶/松弛上界（SDP/MILP/解析界）或易验难构的精确极值证书（标准库 $O(N)$ 可验、构造 NP-hard）**；
- **`FM-014` 原生编译算力防穿顶铁律**：经 `9cc7ace1`（数学 QAPLIB `v2`，2 分钟 Python RTS 得 `60.71`，但 `kimi-k3.1-pro` 40 分钟凭原生编译/加速得 `82.75`）实证，凡目标函数可低成本封闭求值的纯优化/组合 SOTA 题，本地摸底**必须使用 `gcc/clang++ -O3` 原生编译强搜索（如多起点增量 Robust Tabu Search / BLS）压测 30–60s/题**，确保 C++ `-O3` 强基线落在 `35–60` 分带内，同时在 `task.toml` 声明 `reference_max_reward = 0.38` 走同等三档验包门控（`Truth-Ceiling = 1.0`、`Naive <= 0.15`、`5m-Ref ∈ [0.22, 0.38]`、`Gap >= +0.10`）。

---

## 必备工程契约与三档本地验包规范

每道真实真值预测题（轨道一/二/三）必须具备以下标准件：
1. **`task.toml` `[metadata]`**：
   - `truth_mode = "empirical_ood"`（或 `"review_meta_ood"` / `"high_fidelity_surrogate_ood"`）
   - `paper_type = "empirical" | "review" | "simulation"`
   - `ood_split_axis = "cross-cation-family"`（清晰注明真实 OOD 切分轴）
   - `reference_min_reward = 0.22`、`reference_max_reward = 0.38`（上限继续严卡 `<= 0.40`，下限抬至 `0.22` 防过难贴底）、`naive_max_reward = 0.15`、`reference_min_gap_over_naive = 0.10`
   - `paper_cutoff_utc` + `cutoff_granularity = "exact"`（`FM-008`）
2. **数据隔离、温和评分映射与三档验证文件**：
   - `environment/data/`：仅放去标识化的公开训练集（含真实标签）+ 测试集（仅含输入描述符，零真值泄漏）；
   - `tests/`：放隐藏的留出真实测量值与纯 Python 3.12 标准库 `checker.py`（连续评分 `[0.0, 1.0]`，同时评估外推精度与合理的不确定度/排序保真度，锚定朴素基线 `0.0–0.15` 与真实真值 `1.0`；**评分映射优先采用线性或轻幂 `<= 1.15`**，严禁滥用 `1.5–1.75` 高次幂将真实物理外推进步压扁，**确保 5 分钟参考解领先朴素基线至少 `+0.10`（`+10` 分）**）；
   - `verification/truth_ceiling.json`：由留出真实真值构成的合法答案文件（隔离在 `environment/` 之外，`autask verify-local` 自动将其送入隔离判分容器证明 **`reward == 1.0`**）；
   - `verification/naive_submission.json`（推荐）：简单均值/线性/默认树基线的预测输出（证明 **`reward <= 0.15`**）；
   - `solution/solve.py`：**真正无泄漏的 5 分钟参考基线**（只读取 `/app/data/` 公开训练集，严禁硬编码或偷看留出真值，严禁混入 `ablation` 开关 `B.07`），实测严格控制在 **`[0.22, 0.38]`**（上限严卡 `<= 0.40` 防打穿 `70` 分，下限 `>= 0.22` 且领先朴素基线 `>= +0.10` 防止过难贴底；双实证规律表明前沿模型实测约落在参考解 `±5` 至 `+15` 分区间）。
3. **可选双独立解**：`verification/independent.py` 始终为**可选项**；核心以「真值上限 `1.0` + `Nop = 0.0` + 朴素 `<= 0.15` + 5 分钟参考解 `[0.22, 0.38]` 且领先朴素 `>= +0.10` + 精确来源溯源」五重硬核闭环保障质量。
4. **`FM-015`（RL 可学习梯度五道锁）与 `FM-016`（铁腕反黑盒/反玩具集）**：
   - 严禁出现 `f01..f09` / `c001..c087` / `target_index` 无量纲列名、无关 UCI 玩具表顶包、同实体重叠假 OOD 或首行缩进污染（`FM-016`）；
   - 严禁直接暴露完整分子图/SMILES/原始配位谱/原始接触矩阵，只给多对一真实物理单位描述符（锁 0：`k-匿名 >= 5`，`精确再识别率 <= 2%`）；
   - 留出域 `GroupKFold` 折内调参 `R²_ceiling >= 0.65`（锁 1）+ `task.toml [metadata.fm015]` 同口径噪声地板分段线性标尺与两锁互核（锁 2）+ `verification/headroom_probe.py` 最多评 3 次满足 `45 <= Probe <= 75`、`Probe - Base_max >= +18`、配对 bootstrap CI 下界 `>= +10`（锁 3）+ 奖励阶梯单调且投机答卷 `<= naive`（锁 4）。
