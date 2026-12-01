<p align="center">
  <img src="assets/logo.jpg" alt="AuTask Logo" width="380" />
</p>

<h3 align="center">AuTask · 将真实科研论文转化为可学习、防作弊的科学训练与评测题</h3>

<p align="center">
  <a href="https://sksx085.github.io/AuTask/"><b>在线展示主页</b></a> ·
  <a href="DESIGN_AND_METHODOLOGY.md"><b>方法论与样板解析</b></a> ·
  <a href="CURSOR.md"><b>安装与使用手册</b></a> ·
  <a href="https://github.com/sksx085/AuTask/releases/latest"><b>下载便携插件包 (.zip)</b></a>
</p>

---

## 一分钟看懂 AuTask 做什么

用科学题训练或评测编程大模型，最常见的三个痛点是：**模型能直接搜到原论文实验表背答案、去标识化过度导致数据只剩随机噪声谁也学不会、或者随便调个现成库就能拿高分**。

**AuTask** 将真实科研论文（实验观测、文献综述、高保真数值模拟、纯数学优化）全自动转化为高质量科学编程任务，并通过四步自动化质检闭环确保每一道入库题目都具备真实的科研建模价值与清晰能力区分度（同时适配 SFT 轨迹筛选、偏好对比、强化学习与前沿模型评测）：

```mermaid
flowchart LR
    IN["输入：真实科研论文<br/>实验测量 · 综述文献<br/>高保真算例 · 已知最优解"] --> S1["1. 防查表与域外切分<br/>保留真实物理单位<br/>隐去论文名与分子式(近邻≥5)<br/>按未见材料/季节切分测试集"]
    S1 --> S2["2. 可学性与误差校准<br/>按题型分组验证信号强度<br/>筛除高噪声不可学废题<br/>仪器复测误差锚定 80 分线"]
    S2 --> S3["3. 科学建模空间验证<br/>简单调包基线约 22–38 分<br/>物理机理模型须高出 ≥ +18 分<br/>盲测限评 ≤ 3 次防凑参数"]
    S3 --> S4["4. 沙盒真机验证与入库<br/>无网隔离容器零依赖判分<br/>审校背景去出题腔与剧透<br/>前沿大模型实测 ≤ 70 分准入"]
    S3 -. "未达标自动退回重构" .-> S1
    S4 -. "模型直接打穿(>70分)" .-> S1
```

### 一道合格科学训练与评测题必须同时满足的四项标准
1. **搜不到原表，但保留真实物理意义**：隐去论文标题、编号与分子式，只提供聚合后的物理特征（每条测试样本在公开库中至少对应 `≥ 5` 个近似候选，精确反查率 `≤ 2%`），同时完整保留真实物理量名称与单位供模型做科学推理。
2. **按题型自适应验证可学性（不搞 R² 一刀切）**：连续回归验 `R² ≥ 0.65`（跨量级正物理量取对数 `ln(1+y)`），分类验 `Cohen κ ≥ 0.55`，排序验 `Spearman ρ ≥ 0.78`，稀有风险验 `BSS ≥ 0.25 / AUROC ≥ 0.80`，曲线/场验 `NSE ≥ 0.65`，纯数学组合优化由编译级强搜爬坡验证。
3. **跨学科可比的误差锚点标尺**：将“追平实验仪器复测误差”统一锚定在 `80` 分、简单猜均值锚定在 `10` 分，既消除实验噪声死区，也让不同噪声水平的学科在 0–100 分尺上可比。
4. **懂科学建模显著比简单调包更高分**：结合领域物理规律的无泄漏建模（限测 `≤ 3` 次防过拟合）得分落在 **`45–75` 分**，且比均值、最近邻、线性回归与 5 分钟基础脚本高出 **`≥ +18` 分**，各能力档次得分严格单调递增。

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
