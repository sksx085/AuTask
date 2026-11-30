<p align="center">
  <img src="assets/logo.jpg" alt="AuTask Logo" width="380" />
</p>

<h3 align="center">AuTask v0.3.1 + FM-014 · 面向前沿科研编程 Agent 的科学评测题自治生产与多端插件体系</h3>

<p align="center">
  <a href="https://sksx085.github.io/AuTask/"><b>在线展示主页</b></a> ·
  <a href="DESIGN_AND_METHODOLOGY.md"><b>完整设计思路与 15 题复盘</b></a> ·
  <a href="CURSOR.md"><b>Cursor 使用手册</b></a> ·
  <a href="templates/STRATEGIC_HARDENING_FRAMEWORK.md"><b>策略性提难框架</b></a> ·
  <a href="https://github.com/sksx085/AuTask/releases/latest"><b>下载 Cursor 便携包 (.zip)</b></a>
</p>

---

## 核心定位：以确定性工程证明“题目真有科研价值、真有 RL 训练梯度”

**AuTask（Autonomous + Authoring Task）v0.3.1** 面向前沿科研编程 Agent 的训练与评测，以**外部真实科研真值预测四轨路由 + `FM-016` 真实物理量纲鉴真 + `FM-015` 可学习梯度五道锁 + Harbor 1.4 无网独立验包 + `qwen4-max` 去痕审校**为核心，单源封装为 **Cursor / Antigravity / Codex** 三端原生插件体系。

```mermaid
flowchart LR
    S1["STAGE 01 · 历史分诊与溯源<br/>1.8ms 秒查旧分与捷径信号<br/>锁定首发精确 UTC · 四轨判型"] --> S2["STAGE 02 · 真物理数据与防查表<br/>原论文/权威科研库真实测量<br/>保留真实物理单位 (FM-016)<br/>多对一物理特征 (锁0: k≥5)"]
    S2 --> S3["STAGE 03 · 可学习梯度五道锁<br/>锁1 GroupKFold R²_ceil ≥ 0.65<br/>锁2 扣噪声地板分段线性标尺<br/>锁3 无泄漏探针 45≤Probe≤75 (≥+18)<br/>锁4 单调阶梯 & 防投机 · SHA-256回执"]
    S3 --> S4["STAGE 04 · 秒审、去痕与入库<br/>3s 指纹核对 + 106 项本地审计<br/>qwen4-max 独立题面去痕审校<br/>TaskArena 实测 ≤70 准入训练库"]
    S3 -. "FAIL: R²<0.65 / 探针越界 / 黑盒列" .-> S2
    S4 -. "实测 > 70 穿顶" .-> S2
```

### 「题目真有研究价值」四大硬核门控（`FM-015` + `FM-016`）
1. **真科学机理与不可查表（`FM-016` + `锁 0`）**：一票否决 `f01..f09` 无量纲仿射黑盒与无关 UCI 玩具表顶包，强制保留真实物理单位；禁止暴露完整分子图/配位谱/接触矩阵，只给多对一物理统计描述符（**`k-匿名 >= 5`**，**`精确再识别率 <= 2%`**）。
2. **留出域确定可学（`锁 1`）**：按骨架/批次/论文做 `GroupKFold`（折内独立标准化与调参），留出域 **`R²_ceiling >= 0.65`**（目标 `[0.75, 0.92]`），拦截纯噪声废题；开发集报告 `R²_transfer`。
3. **扣除实验噪声地板的分段线性标尺（`锁 2`）**：对齐同口径复测/跨研究误差 $\sigma$，冻结分段线性映射（`MAE = 0 -> 1.00`，`MAE_noise -> 0.80`，`MAE_naive -> 0.10`，`>= 2*MAE_naive -> 0.00`），互核 `MAE_noise <= 0.6 * MAE_naive` 消灭噪声死区。
4. **无泄漏正向 RL 奖励空间与防投机（`锁 3 + 锁 4`）**：`verification/headroom_probe.py` 限评 `<= 3` 次，要求 **`45 <= Probe <= 75`**、领先基线池 `Base_max` **`>= +18` 分**（配对 bootstrap 95% CI 下界 **`>= +10`**）；阶梯严格单调，常数/p95 截断/最近邻等投机答卷集全部 `<= Naive`。
5. **重算与秒审分离**：`verify-local` 写出带 6 项 `SHA-256` 指纹的 `verification/receipts/fm015.json`；`audit` 3 秒核对指纹（`PASS / FAIL / PENDING`），`qwen4-max` 完成题面去痕审校。

---

## 三端一键安装

### 1. Cursor IDE / CLI（推荐）
```bash
git clone https://github.com/sksx085/AuTask.git
cd AuTask
python3 scripts/install_cursor.py --scope both --project-dir /path/to/your/workspace
```
安装器会无损合并 `mcpServers.autask`（完整保留你已有的 MCP 与钩子配置），自动配置：
- `.cursor-plugin/plugin.json` 官方插件清单与 3 条 `.mdc` 自动护栏规则
- 5 条原生斜杠命令：`/autask-author`、`/autask-verify`、`/autask-eval`、`/autask-calibrate`、`/autask-batch`
- **10 工具零依赖 Python 3 MCP Server**（含 `autask_trajectory_lookup` 10ms 历史轨迹秒查与 `autask_qwen_rewrite` 题面去痕审校工具）与安全防呆钩子 `hooks/autask_guard.py`

> 也可直接从 [Releases](https://github.com/sksx085/AuTask/releases/latest) 下载便携包 `autask-cursor-plugin-v0.3.1.zip` 解压即装。

### 2. Antigravity
```bash
git clone https://github.com/sksx085/AuTask.git ~/AuTask
ln -s ~/AuTask ~/.gemini/config/plugins/autask
python3 ~/AuTask/scripts/autask.py doctor
```

### 3. Codex CLI / App
```bash
git clone https://github.com/sksx085/AuTask.git ~/AuTask
cd ~/AuTask && python3 scripts/install_codex.py
```

---

## 10 道全五学科 TaskArena 实测闭环黄金样板（均分 `32.41`，10/10 命中 `[22.45, 53.70]`，10/10 `qwen4-max` 过审）

> 详细逐题设计与改前/改后对比见 [DESIGN_AND_METHODOLOGY.md](DESIGN_AND_METHODOLOGY.md)。

| 学科 | 原题与版本 | 轨道 | 本地 Naive | 本地 5m 参考解 | 本地强摸底 | **`kimi-k3.1-pro` 实测** |
|---|---|---|---:|---:|---:|---:|
| **材料学 #1** | `paper-811088422855770112 v2` | 轨道一 `empirical_ood` | `11.40` | `23.38` | — | **`25.43`** |
| **材料学 #2（综述）** | `paper-812605511458357249 v6` | 轨道二 `review_meta_ood` | `9.53` | `22.72` | — | **`28.06`** |
| **材料学 #3** | `paper-1055814042905477162 v3` | 轨道三 `high_fidelity_surrogate_ood` | `12.07` | `29.90` | — | **`27.18`** |
| **生物学 #1** | `paper-1052434501566726154 v6` | 轨道一 `empirical_ood` | `12.26` | `26.74` | — | **`25.10`** |
| **生物学 #2** | `paper-811961729259929602 v2` | 轨道一 `empirical_ood` | `11.07` | `26.45` | — | **`26.49`** |
| **环境科学 #1** | `paper-812715358761779202 v6` | 轨道一 `empirical_ood` | `7.29` | `32.18` | — | **`40.86`** |
| **环境科学 #2** | `paper-898633096998420874 v1` | 轨道一 `empirical_ood` | `12.09` | `31.08` | `34.60` | **`22.45`** |
| **流体力学 #1** | `paper-812507412727595009 v3` | 轨道三 `high_fidelity_surrogate_ood` | `9.12` | `29.85` | `40.57` | **`23.85`** |
| **流体力学 #2** | `paper-1251123759620816913 v1` | 轨道三 `high_fidelity_surrogate_ood` | `13.08` | `28.12` | `49.52` | **`50.95`** |
| **数学 `v3`** | `paper-1095942584557109257 v3` | 轨道四 `theoretical_sota_bound` (`FM-014`) | `12.70` | `26.16` | **4m C++ `-O3` `43.49`** | **`53.70`** |

---

## 目录结构

```text
AuTask/
├── DESIGN_AND_METHODOLOGY.md         # 完整设计思路、改前/改后对比与黄金样板解析
├── CURSOR.md                         # Cursor 插件安装与使用手册
├── .cursor-plugin/plugin.json        # Cursor 官方插件清单
├── .codex-plugin/plugin.json         # Codex 插件清单
├── plugin.json                       # Antigravity 插件清单
├── mcp.json & mcp/autask_mcp_server.py   # 10 工具零依赖 MCP Server
├── rules/                            # AGENTS.md + 3 条 Cursor .mdc 护栏规则
├── commands/                         # 5 条 Cursor /autask-* 斜杠命令
├── skills/                           # autask / autask-harden / autask-calibrate
├── hooks/                            # Cursor 生命周期安全防呆钩子
├── autask/                           # 核心 Python 引擎（含 fm015.py 五道锁与 trajectory.py 秒查）
├── scripts/                          # autask.py CLI + install_cursor.py + install_codex.py
├── templates/                        # TB-Science 106 项准则、策略性提难框架与十题黄金定标档案
├── state/                            # FM-001 ~ FM-016 跨题失效记忆库
├── tests/                            # 18 项全自动单元测试（含 FM-015/016 与 MCP stdio 联调）
├── assets/logo.jpg                   # AuTask 品牌 LOGO
└── docs/                             # GitHub Pages 官方展示网页
```

---

## License

MIT License. See [LICENSE](LICENSE).
