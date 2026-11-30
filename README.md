<p align="center">
  <img src="assets/logo.jpg" alt="AuTask Logo" width="380" />
</p>

<h3 align="center">AuTask v0.3.1 + FM-014 · 面向前沿科研编程 Agent 的科学评测题自治生产与多端插件体系</h3>

<p align="center">
  <a href="https://sksx085.github.io/AuTask/"><b>在线展示主页</b></a> ·
  <a href="CURSOR.md"><b>Cursor 使用手册</b></a> ·
  <a href="templates/STRATEGIC_HARDENING_FRAMEWORK.md"><b>策略性提难框架</b></a> ·
  <a href="templates/GOLDEN_CALIBRATION_BENCHMARKS.md"><b>10/10 黄金实测总表</b></a> ·
  <a href="https://github.com/sksx085/AuTask/releases/latest"><b>下载 Cursor 便携包 (.zip)</b></a>
</p>

---

## 核心定位

**AuTask（Autonomous + Authoring Task）v0.3** 彻底破除同代模型自编闭式题的「能力对称陷阱（`FM-013`）」，以 **外部真实科研真值预测（四轨统一路由）+ Harbor 1.4 三档本地验包 + 106 项本地确定性准则审计 + 原生 C++ `-O3` 压测护栏（`FM-014`）** 为核心，将同一套源码原生封装为 **Cursor / Antigravity / Codex 单源三端插件体系**。

- **10/10 跨五大学科 × 四大轨道实测全命中 `[22.45, 53.70]`**（均分 **`32.41`**，0 穿顶、0 贴底、0 报错）
- **零第三方依赖纯 Python 3 MCP Server**（9 个确定性工具，支持 Cursor Agent 直接调用）
- **策略性提难，绝非“不可解”**：每道题强制通过 `Truth-Ceiling == 1.00`、`Nop == 0.00`、`Naive <= 0.15`、`5m-Ref ∈ [0.22, 0.38]` 且 `Ref - Naive >= +0.10` 四重可解性硬门控，评分映射统一采用线性/轻幂 `<= 1.15`

---

## 三端一键安装

### 1. Cursor IDE / CLI（推荐）
```bash
git clone https://github.com/sksx085/AuTask.git
cd AuTask
python3 scripts/install_cursor.py --scope both --project-dir /path/to/your/workspace
```
安装器会无损合并 `mcpServers.autask`（保留你已有的 MCP 与钩子配置），自动配置：
- `.cursor-plugin/plugin.json` 官方插件清单与 3 条 `.mdc` 自动护栏规则
- 5 条原生斜杠命令：`/autask-author`、`/autask-verify`、`/autask-eval`、`/autask-calibrate`、`/autask-batch`
- 9 工具零依赖 MCP Server（含 `autask_qwen_rewrite` 题面去痕审校工具）与安全防呆钩子 `hooks/autask_guard.py`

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

## 全五大学科 × 全四大轨道 10/10 黄金实测摘要

| 学科 | 轨道 | 本地 Naive | 本地 5m 参考解 | 本地强摸底 | **`kimi-k3.1-pro` 实测** |
|---|---|---:|---:|---:|---:|
| **材料学 #1** | 轨道一 `empirical_ood` | `11.40` | `23.38` | — | **`25.43`** |
| **材料学 #2（综述）** | 轨道二 `review_meta_ood` | `9.53` | `22.72` | — | **`28.06`** |
| **材料学 #3** | 轨道三 `high_fidelity_surrogate_ood` | `12.07` | `29.90` | — | **`27.18`** |
| **生物学 #1** | 轨道一 `empirical_ood` | `12.26` | `26.74` | — | **`25.10`** |
| **生物学 #2** | 轨道一 `empirical_ood` | `11.07` | `26.45` | — | **`26.49`** |
| **环境科学 #1** | 轨道一 `empirical_ood` | `7.29` | `32.18` | — | **`40.86`** |
| **环境科学 #2** | 轨道一 `empirical_ood` | `12.09` | `31.08` | `34.60` | **`22.45`** |
| **流体力学 #1** | 轨道三 `high_fidelity_surrogate_ood` | `9.12` | `29.85` | `40.57` | **`23.85`** |
| **流体力学 #2** | 轨道三 `high_fidelity_surrogate_ood` | `13.08` | `28.12` | `49.52` | **`50.95`** |
| **数学 `v3`** | 轨道四 `theoretical_sota_bound` (`FM-014`) | `12.70` | `26.16` | **4m C++ `-O3` `43.49`** | **`53.70`** |

---

## 目录结构

```text
AuTask/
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
