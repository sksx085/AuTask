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

## 核心定位与方法论突破

**AuTask（Autonomous + Authoring Task）v0.3 + FM-014** 总结了四次真实生产实测的踩坑规律，彻底放弃“AI 出题人自编闭式方程/小模拟器考同代最强 AI”的旧范式，建立**「外部真实科研真值预测四轨路由 + 五档可解性硬门控 + 原生 C++ `-O3` 算力压测 + `qwen4-max` 题面去痕审校」**完整闭环，并以单源源码封装为 **Cursor / Antigravity / Codex 三端原生插件体系**。

### 从四次真实翻车逼出的核心护栏
1. **`FM-009`（白盒规格书击穿）**：题面写出分步估计流程，交互式 Agent 7–15 轮直接翻译拿 `86–100` 分。
2. **`FM-011`（残差神谕天花板）**：去白盒合成反演（生物学 `v5`）被 `kimi-k3.1-pro` 42 步凭 `AIC/χ²→1` 反推打到 **`90.62`** 分。
3. **`FM-012` + `FM-013`（同代模型能力对称陷阱）**：无残差神谕的 312 维非凸 MINLP（材料学 `v4`）被 60 分钟向量化 2-opt 反超参考解 `+16.5%` 拿 **`100.00`** 分 → 破局唯一路径：**用自然界、真实实验、高保真计算与多十年人类 SOTA 作为外部真值**。
4. **`FM-014`（原生 C/C++ `-O3` 编译加速穿顶）**：数学 QAPLIB `v2` 仅用 Python 摸底（`60.71`）被容器内原生编译加速打到 **`82.75`** → 升级 `v3` 用本机 `clang++ -O3` 60s/题千万级交换压测定标后，实测精准回落至 **`53.70`**。

### 五层质控闭环（难，但绝非“不可解”）
1. **五档可解性单调阶梯**：`Nop == 0.00` → `Naive <= 15` → `5m 无泄漏参考解 ∈ [22, 38]`（且 **`Ref - Naive >= +10` 分**证伪纯噪声/不可解）→ `强集成 / 4m C++ -O3 <= 60` → `Truth-Ceiling == 100.0`；评分映射采用线性/轻幂 `<= 1.15` + 非连坐（`FM-004`）。
2. **精确首发 UTC 溯源（`FM-008`）**：只认 MDPI `/notes`、arXiv OAI `datestamp` 公告时刻，禁 `Crossref created` 与虚构午夜。
3. **Harbor 1.4 独立无网纯标准库判分**：`tests/checker.py` 零第三方依赖，同时输出 `reward.txt`、`reward.json`、`breakdown.json`。
4. **本地确定性 TB-Science 106 项准则审计（`autask audit`）**：含 `P0.01` 去标识化防 DOI 泄露与真值上限检查，移除远端不稳定依赖。
5. **`qwen4-max` 题面去痕改写与独立审校（`autask_qwen_rewrite`）**：锁死公式、路径、数字与截止条款，先出隔离草稿审校 Diff 再回填，10 道黄金题 **10/10 过审**（并自动清除数学 `v3` 中残留的 `Birkhoff` 解法暗示）。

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
- **9 工具零依赖 Python 3 MCP Server**（含 `autask_qwen_rewrite` 题面去痕审校工具）与安全防呆钩子 `hooks/autask_guard.py`

> 也可直接从 [Releases](https://github.com/sksx085/AuTask/releases/latest) 下载便携包 `autask-cursor-plugin-v0.3.1.zip` 解压即装。

### 2. Antigravity
```bash
git clone https://github.com/sksx085/AuTask.git ~/AuTask
ln -s ~/AuTask ~/.gemini/config/plugins/autask
python3 ~/AuTask/scripts/autask.py doctor
```

### 3. Codex / 纯 CLI
```bash
git clone https://github.com/sksx085/AuTask.git ~/AuTask
cd ~/AuTask && python3 -m unittest discover -s tests -v
```

---

## 15 道全五学科提难题验证总览（10 题实测闭环 + 5 题 Cursor 扩产验绿）

> 详细逐题设计与评审分析见 [DESIGN_AND_METHODOLOGY.md](DESIGN_AND_METHODOLOGY.md)。

### 第一梯队：10 道 TaskArena 实测闭环黄金题（均分 `32.41`，10/10 命中 `[22.45, 53.70]`，10/10 `qwen4-max` 审校通过）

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

### 第二梯队：5 道 Cursor 插件批量扩产题（5/5 三档本地验包 & 106 项 0 阻断，待平台恢复挂测）

| 学科 | 原题与版本 | 轨道 | 本地 Naive | 本地 5m 参考解 | 领先差 (`Gap`) | 状态 |
|---|---|---|---:|---:|---:|---|
| **材料学** | `paper-817337302639443968 v2` | 轨道一 `empirical_ood` | `13.16` | `29.82` | `+16.66` | 本地全绿待挂测 |
| **生物学** | `paper-812520333587251202 v1` | 轨道一 `empirical_ood` | `10.38` | `30.61` | `+20.23` | 本地全绿待挂测 |
| **环境科学** | `paper-812645441211465728 v1` | 轨道一 `empirical_ood` | `9.76` | `30.51` | `+20.75` | 本地全绿待挂测 |
| **流体力学** | `paper-812541073866883073 v1` | 轨道三 `high_fidelity_surrogate_ood` | `14.14` | `29.38` | `+15.24` | 本地全绿待挂测 |
| **数学** | `paper-1048080394341056521 v8` | 轨道四 `theoretical_sota_bound` | `10.62` | `28.82` | `+18.20` | 本地全绿待挂测 |

---

## 目录结构

```text
AuTask/
├── DESIGN_AND_METHODOLOGY.md         # 完整设计思路、四次踩坑复盘与 15 题逐题解析
├── CURSOR.md                         # Cursor 插件安装与使用手册
├── .cursor-plugin/plugin.json        # Cursor 官方插件清单
├── .codex-plugin/plugin.json         # Codex 插件清单
├── plugin.json                       # Antigravity 插件清单
├── mcp.json & mcp/autask_mcp_server.py   # 9 工具零依赖 MCP Server
├── rules/                            # AGENTS.md + 3 条 Cursor .mdc 护栏规则
├── commands/                         # 5 条 Cursor /autask-* 斜杠命令
├── skills/                           # autask / autask-harden / autask-calibrate
├── hooks/                            # Cursor 生命周期安全防呆钩子
├── autask/                           # 核心 Python 确定性引擎
├── scripts/                          # autask.py 统一 CLI + install_cursor.py 安装与导出器
├── templates/                        # TB-Science 106 项准则、策略性提难框架与十题黄金定标档案
├── state/                            # FM-001 ~ FM-014 跨题失效记忆库
├── tests/                            # 16 项全自动单元测试（含 MCP stdio 联调）
├── assets/logo.jpg                   # AuTask 品牌 LOGO
└── docs/                             # GitHub Pages 官方展示网页
```

---

## License

MIT License. See [LICENSE](LICENSE).
