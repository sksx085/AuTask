# AuTask v0.3 科学出题、真实真值预测与本地验收准则（内置常驻规则）

本插件遵循 **AuTask（Autonomous + Authoring Task）v0.3** 自治协议：**已移除不稳定的远端 TB 规则核验器调用**，并将其全部 106 项科学验收标准（详见 `templates/TB_SCIENCE_STANDARDS.md`）与跨题失效记忆（`FM-001`–`FM-014`）内化为本地强制准则与确定性审计门控（`autask audit`）。

---

## P0 最高优先级红线：面向 `out` 887 题全集的「外部真实真值预测」主范式（`FM-011` / `FM-012` / `FM-013`）

经 `TaskArena` 生产实测验证（`ca9d392c` `kimi-k3.1-pro` 42 步得 `90.62`；`b3537808` `kimi-k3.1-pro` 61 步耗时 60 分钟将 312 维 MINLP 优化至 `J = 0.7423`，反超 34 秒参考解 `+16.5%` 得 `100.00`）与第一性原理复盘，已确立 **`FM-013`（同代模型能力对称陷阱）**：
> **出题模型与被测前沿模型（`kimi-k3.1-pro`）处于同一能力世代。凡是由出题模型自己编造封闭方程并写出 `1.00` 满分 `solve.py` 的合成反演（`FM-011`）或小模拟器优化题（`FM-012`），被测强编程 Agent 给足 60 分钟 Python/SciPy 同样大概率暴力推导打穿 85–100 分！**

**破局铁律**：面向 `out` 合集 **887 道原题（一题不丢，含综述题）**，必须将**「预测来自自然界 / 真实论文 / 昂贵高保真计算的外部真实真值」**作为 **P0 唯一首选主范式**，按论文类型走四轨统一路由：

1. **轨道一（P0 主力）· `truth_mode = "empirical_ood"`（实证/实验/观测论文）**：
   - 直接采用来源论文的**真实实验测量表、补充材料（SI）或对应公开实测数据库（Materials Project / NIST / PubChem / GEO / NOAA / Zenodo 等）**；
   - 做**去标识化**（删去论文标题、DOI、样本俗称/研究编号，仅保留精确物理/化学/环境描述符防查表），按**跨化学家族 / 跨温压工况 / 跨实验批次 / 跨站点**做真 OOD 留出切分，以隐藏的真实实验数组作为判分真值。
2. **轨道二（P0 综述解法）· `truth_mode = "review_meta_ood"`（综述/概念型论文）**：
   - **绝不抛弃综述题，也绝不退回 AI 自编封闭方程！**
   - 从综述**直接引用的多篇一手实验文献**（或该主题权威公开实测库，严格遵守 `paper_cutoff_utc`）汇编跨文献实测数据集，按 **Leave-One-Study-Out / Leave-One-System-Out（留出整篇独立实验室研究或整个材料体系）** 预测真实测量值，并在 `tests/source_provenance.json` 记录 `cited_studies` / `data_sources`。
3. **轨道三（P0 仿真解法）· `truth_mode = "high_fidelity_surrogate_ood"`（计算流体/DFT/相场/地球模式论文）**：
   - 严禁给 Agent 暴露 100 行内可暴力加速的封闭模拟器（`FM-012`）；
   - 直接采用**真实风洞/水槽实验基准，或离线昂贵 3D DNS / 全套 DFT / 细网格 FEM 算例的真实输出**作为留出真值（例如给低雷诺数/部分几何或部分组分观测，外推高雷诺数/新几何/新体系下的真实物理量），使 60 分钟常规代码无法暴力重算昂贵真值。
4. **轨道四（纯数学/理论优化）· `truth_mode = "theoretical_sota_bound"`**：
   - 仅当原题属纯数学/组合/理论控制且天然无实测数据时启用（若数学论文涉及统计推断、优化求解器实测复杂度或随机过程实测，仍优先走轨道一外部真值 OOD）；
   - 满分前沿 `1.0` **严禁**由 30 秒作者脚本定标（`FM-012`），必须锚定**真实发表 SOTA、严格数学对偶/松弛上界（SDP/MILP/解析界）或易验难构的精确极值证书**；
   - **防原生编译算力穿顶（`FM-014`）**：凡目标函数为低成本封闭求值的组合/数值优化题，本地摸底**严禁**只用 Python 脚本测上限，必须使用 **`gcc/g++ -O3` 原生编译强搜索（多起点 Tabu / BLS / ILS）** 实测摸底并据此收紧 SOTA 相对误差带（并走三档门控：`Truth-Ceiling = 1.0`、`Nop = 0.0`、`Naive <= 0.15`、`5m-Ref ∈ [0.22, 0.38]` 且 `Gap >= +0.10`），确保 40–60 分钟原生 C/C++ 强 Agent 稳定落在 `30–60` 分。

---

## 一、三档本地验包门控与核心科学验收红线（内化自 TB-Science r195 106 项标准）

1. **三档本地验包门控（`autask verify-local` + `P0.01`）**：
   - **真实真值预测题（`empirical_ood` / `review_meta_ood` / `high_fidelity_surrogate_ood`）**：
     - **第一档 · 真值上限校验（Truth Ceiling）**：提供 `verification/truth_ceiling.json`（隔离在 `environment/` 之外），在无网独立判分容器中喂入留出真实真值必须严格得 **`1.00`**；
     - **第二档 · 防躺赢下限校验（Nop / Naive）**：空跑 `nop` 必须严格得 **`0.00`**，朴素对照基线（`verification/naive_submission.json`，均值/线性/默认树）须 **`<= 0.15`**；
     - **第三档 · 无泄漏 5 分钟参考基线校验（`solution/solve.py`）**：严格只读取 `/app/data/` 公开训练集预测 OOD 留出集，**不再强求参考解拿 `1.00`**，且上限严格卡死 `<= 0.40`、舒适带细化为 **`[0.22, 0.38]`** 并须领先朴素基线至少 **`+0.10`（`+10` 分）**（`checker.py` 评分映射优先采用线性/轻幂 `<= 1.15`，避免高次幂把真实物理进步压扁导致过难贴底；特例须在 `task.toml` 显式声明）。
   - **纯数学/理论 SOTA 题（`theoretical_sota_bound`）与旧题兼容**：保持 `Oracle = 1.0`、`Nop = 0.0`、`lint = 0`、`SSH = OK`。
2. **A 组（任务设计与保留研究判断）**：
   - `A.01–A.02`：题面目标、物理/统计口径、输入输出路径与字段契约必须与 `task.toml` 和 `tests/checker.py` 100% 一致，禁止隐藏约定。
   - `A.06`（阻断）：**严禁逐步解题配方**。题面只描述研究场景、去标识化公开数据结构与最终预测目标，保留真实科研判断空间；不得列举分步建模流程或显式离散更新公式（`FM-001`、`FM-009`）。
3. **B 组（目录卫生与运行环境）**：
   - `B.01–B.05`：遵循 `Harbor 1.4` 独立判分（`[verifier] environment_mode = "separate"`），固定基础镜像与依赖版本，正确声明 `artifacts`；不强加竞赛个人作者邮箱字段。
   - `B.07`（阻断）：`solution/` 内仅保留干净的参考求解代码（`solve.sh` + `solve.py`），**严禁混入 `ablation`、消融开关、造数或自测脚本**；真值上限文件、朴素基线与数据构造脚本统一隔离在 `verification/`，绝不进入 Agent 镜像。
   - `FM-007`：所有目录及 `solve.sh`/`test.sh` 为 `0755`，普通文件 `0644`，零软链接、零 `__pycache__`/`.pyc`。
4. **C 组（独立判分与报告规范）**：
   - `C.01–C.04`：`/tests/checker.py` 必须在无网隔离的纯 Python 3.12 标准库判分容器中运行（不在运行期装包）；同时写出 `/logs/verifier/reward.txt`、`/logs/verifier/reward.json`（`{"reward": score}`）与 `/logs/verifier/breakdown.json`；本基准采用连续区间 `[0.0, 1.0]`（0–100 分）支持 `15–65` 分精细难度校准，且空跑/异常必须稳定得 `0.0`，无单一上游错误连坐清零（`FM-004`）。
5. **D 组（真值可信性与去标识化防查表）**：
   - `D.01–D.05`：参考解必须真实读取 `/app/data/` 公开输入计算（禁止硬编码或泄漏留出真值）；真实真值预测题题面与公开数据禁止泄露原论文 DOI/标题/样本俗称（`P0.01`）；`verification/independent.py` 为**可选项**（若提供则严禁导入 `solution/`，`FM-006`）；`README.md` 必须说明真值来源与防查表评估。
   - `FM-008`：必须保留来源论文精确 UTC 公开时刻（`metadata.paper_cutoff_utc`、`cutoff_granularity = "exact"`）与统一联网截止条款，严禁使用 Crossref `created` 或虚构午夜。
6. **F/H/T 组（时限、元数据与轨迹公平性）**：
   - `F.23`：`task.toml` 中 `[agent] timeout_sec <= 18000`；`H.04`：`metadata.expert_time_estimate_hours > 0`；`H.05`：`tests/source_provenance.json` 与 `verification/` 保留复现与标定证据。
   - `T.01–T.04`：低分必须排除隐藏约定、过严容差或合法等价解被误拒；`AgentTimeoutError` 与 `max_turns` 截断假 0 分（`FM-010`）严禁当作低分，须排查或提轮次/超时后重跑。

## 二、全自动评测与迭代调难闭环铁律

1. **零本机 token 评测主干**：默认经 `TaskArena` 平台运行 **`kimi-code(v5) + kimi-k3.1-pro`**（`max_turns = 50`，`timeout_sec = 2700`，`verifier_workdir = "/"`），目标难度带 **`15–65`**（硬上限 `<= 70`）。
2. `autask diagnose` 产出的决策自动持久化为该题下一轮默认执行动作（`manifest.json`、`diagnosis.json`、`next-round-brief.md`）；每当需加难或修复且 `round < max_auto_rounds`（默认 3 轮），自动调用 `autask iterate` 推进下一轮，优先按上述 **P0 外部真实真值预测四轨路由** 升级，不得停在同代合成题打补丁。

---

## 三、面向 RL 训练：`FM-015`（可学习梯度五道锁硬门控）与 `FM-016`（铁腕反偷懒拦截）

**原则**：训练题必须同时证明四件事：**不可查表、可学、有奖励空间、奖励随改进单调上升**。
- 重计算一律由 `verify-local` 完成，写出 `verification/receipts/fm015.json`（记录数据切分、`checker.py`、`solve.py`、`headroom_probe.py`、真值文件与 `task.toml` 的 `sha256`）。
- `audit` 只核对回执是否存在、指纹是否一致、是否过期（毫秒级完成），每道锁状态为 `PASS / FAIL（阻断）/ PENDING（待验，不得入训练库）`。

1. **`FM-016` 铁腕反黑盒与反玩具集红牌（一票否决）**：
   - 严禁使用 `f01..f09`、`c001..c087`、`size_a/mass_a`、`target_index` 等抹杀物理量纲的占位列名或随机仿射缩放破坏真实物理单位；
   - 严禁拿无关 UCI 经典玩具集（`abalone`、`yacht`、`qsar_fish`、`appliances`、`steel_industry` 等）移花接木顶替原论文；
   - 严禁 `train.csv` 与 `test_features.csv` 共享静态实体元组（假跨体系 OOD）或存在训练期全常数死列；题面首行严禁带空格缩进。
2. **锁 0 · 再识别探针（前置，一票否决）**：
   - 完整的分子图（SMILES/InChIKey）、原始配位距离谱、原始残基接触矩阵属于身份信息，**禁止直接给出**；
   - 只给**多对一且保留真实物理单位的描述符**（拓扑指数、计数、分箱配位统计、粗粒化接触特征等），对离线参考库满足 **`k-匿名 >= 5`**、**`精确再识别率 <= 2%`**（记录于 `verification/reid_reference_stats.json`）。
3. **锁 1 · 按题型自适应可预测性（严禁所有题一刀切用 `R²`！）**：
   - **1a 天花板（仅在 `verification/` 内诊断）**：留出域内做 `GroupKFold`（按骨架/批次/论文/站点分组，折内预处理与调参，独立组 `>= 6` 且 CI 宽 `<= 0.20`），按 `task.toml [metadata.fm015] task_metric_kind` 选用对应统计量：
     - `regression`（常规连续回归）：`R²_ceiling >= 0.65`（目标带 `[0.75, 0.92]`）；
     - `log_regression`（跨数量级正物理量）：物理对数尺度 `ln(1+y)` 下 `R²_log >= 0.65`；
     - `ranking`（Top-K 筛选排序）：`Spearman ρ >= 0.78`；
     - `classification`（离散相态/分类）：`Cohen κ >= 0.55`；
     - `probabilistic` / `rare_event`（稀有事件/风险概率）：`Brier Skill Score >= 0.25` 或 `AUROC >= 0.80`；
     - `field_or_curve`（谱图/曲线/PDE 场）：`verification/lock1_custom_stats.json` 中 `GroupKFold NSE >= 0.65`；
     - `theoretical_sota_bound`（纯数学/组合优化）：锁 1 不适用，由锁 3 原生编译搜索梯度证明可学性。
   - **1b 迁移（只用开发集）**：沿 OOD 外推轴切内部验证组，报告开发集迁移指标供锁 3 参考。
4. **题面人类可读性与背景去“出题腔”（`A.07`）**：
   - `instruction.md` 的「研究背景与科学问题」必须读起来像真实课题组发出的研究说明（按「科学动机 → 物理/生物机理难点 → 预测目标」分 2–3 段短文，每段 `<= 220` 字），**严禁把 `OOD Split`、`Leave-One-...-Out`、`k-匿名`、`mae_noise`、`不对目标做人为截断` 等评测工程术语塞进科研背景**；特征列 `>= 6` 时优先用「列名 | 物理含义 | 单位」Markdown 表格呈现。
4. **锁 2 · 扣除噪声地板的分段线性评分标尺**：
   - 先定预测口径（单次测量 vs $k$ 次复测均值；实证 $\sigma^2 = \sigma_{\text{rep}}^2/k$；综述 LOSO $\sigma^2 = \sigma_{\text{rep}}^2/k + \tau_{\text{between-study}}^2$；仿真 $\sigma$ 取数值收敛误差；$\text{MAE}_{\text{noise}} \approx 0.80\sigma$）。
   - 冻结单调分段线性映射并写入 `task.toml [metadata.fm015]`：`MAE = 0 -> 1.00`，`MAE = MAE_noise -> s_floor ∈ [0.75, 0.85]`（默认 `0.80`），`MAE = MAE_naive -> 0.10`，`MAE >= 2*MAE_naive / nop / 非法输出 -> 0.00`。
   - **两锁互核**：要求 `MAE_noise <= 0.6 * MAE_naive`（否则 FAIL）且 `R²_ceiling <= 1 - σ²/Var(y) + 0.05`（超出则标 `PENDING` 重估）。
5. **锁 3 · 无泄漏得分空间**：
   - 基线池（均值、kNN、线性、默认 GBM、单一机理简化模型、5 分钟 `solve.py`）取 `Base_max = max(基线池)`；
   - `verification/headroom_probe.py` 只读 `/app/data/` 开发集调参后冻结，对留出真值评分**最多 3 次**，要求 **`45 <= Probe <= 75`**、**`Probe - Base_max >= +18`** 且按留出组配对 bootstrap 95% CI 下界 **`>= +10`**（`theoretical_sota_bound` 改用 `FM-014` 原生编译搜索分差）。
6. **锁 4 · 奖励响应与防投机**：
   - 阶梯答卷 `nop < naive < Base_max < Probe < 真值` 严格单调，同分率 `<= 10%`、非真值封顶率 `0`；常数、极值截断、中位数、最近邻照抄等投机答卷集全部 `<= naive`。
