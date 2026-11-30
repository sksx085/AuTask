# /autask-author — 按 AuTask v0.3 + FM-014 四轨范式构建单道科学评测题

请按以下标准流水线为指定 `out` 原题构建全新候选版本（不要覆盖旧版本目录）：

1. **旧轨迹秒查与判轨（知己知彼）**：
   - 先调用 MCP 工具 `autask_trajectory_lookup(paper_id=...)` 10ms 秒查该原题当年弱模型（`DeepSeek-V4.1-Flash`）的得分、步数、解题脚本与捷径信号（若属 `P0_CRITICAL_EASY` 满分题，针对其原捷径精准封堵；若属 `P3` 0 分题先排除假 0 分）；
   - 核对原题精确首发公开时间（`paper_cutoff_utc`，严格遵守 `FM-008`，禁 Crossref `created`）与学科归属；
   - 按论文类型路由至四轨之一：`empirical_ood` / `review_meta_ood` / `high_fidelity_surrogate_ood` / `theoretical_sota_bound`；
   - 参考 `$AUTASK_HOME/templates/GOLDEN_CALIBRATION_BENCHMARKS.md` 中同学科黄金样板。
2. **外部真实真值源与去标识化真 OOD 构建**：
   - 选取公开、HTTP 200、严格早于 `paper_cutoff_utc` 的真实实验/观测/高保真计算或已发表人类 SOTA 数据源；
   - 严格去标识化（零 DOI、零数据库/作者/俗称/SMILES/原始坐标泄露），构造真 OOD 留出切分（或秘密同构加密）；
   - 将构建脚本与真值上限/朴素基线隔离保存在 `verification/`（`build_dataset.py`、`truth_ceiling.json`、`naive_submission.json`）。
3. **温和标尺与防穿顶摸底**：
   - `tests/checker.py` 仅用 Python 3.12 标准库、采用线性或轻幂 `<= 1.15`，写出 `reward.txt` / `reward.json` / `breakdown.json`；
   - 核验 `Truth-Ceiling = 1.0000`、`Nop = 0.0000`、`Naive <= 0.15`、无泄漏 5 分钟 `solution/solve.py ∈ [0.24, 0.36]` 且领先朴素 `>= +0.12`；
   - 流体/高保真题另做强集成摸底（`<= 0.58`）；数学轨道四题必须按 `FM-014` 跑原生 `clang++ -O3` 60s/题压测（`0.42–0.58`）。
4. **四步确定性自验 + 可选 `qwen4-max` 题面去痕审校**：
   - 依次调用 MCP 工具 `autask_memory_check` → `autask_package` → `autask_verify_local` → `autask_audit`（或对应 `autask.py` CLI），确认全部 `passed: true` 且 `blocking_failure_count: 0`；
   - 推荐在交卷前调用 `autask_qwen_rewrite`（先以 `apply: false` 出外部草稿审校 Diff，确认无 LaTeX 丢失、无术语泄露回弹与无语义诡异后，再传 `apply: true` 回填并复跑 `autask_package` + `autask_audit`）。
5. 输出简洁验收表，等确认或接 `/autask-eval` 异步提交 TaskArena。
