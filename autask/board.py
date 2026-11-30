"""Markdown & standalone HTML delivery board for AuTask v0.3 cohorts."""
from __future__ import annotations

from html import escape
from pathlib import Path

from .config import AutonomyPolicy
from .state import now_utc


def render_overview_md(manifest: dict) -> str:
    tasks = manifest.get("tasks", [])
    policy = AutonomyPolicy.from_dict(manifest.get("policy"))
    model_str = f"{policy.agent} + {policy.fast_screen_model}"
    by_subj: dict[str, list[dict]] = {}
    for t in tasks:
        by_subj.setdefault(t["subject"], []).append(t)

    lines = [
        "# AuTask v0.3 全自动真实真值预测与迭代加难看板",
        "",
        f"- 更新时间：`{manifest.get('updated_at', now_utc())}`",
        f"- 队列总量：**{len(tasks)}** 题（5 学科均衡）",
        "- P0 首选主范式：**外部真实科研真值预测**（`empirical_ood` / `review_meta_ood` / `high_fidelity_surrogate_ood` / `theoretical_sota_bound`），破除同代模型能力对称陷阱（`FM-013`）。",
        f"- 难度校准策略：`{model_str}`（`{policy.max_turns}` 轮 / `{policy.trial_timeout_sec}s`，后端 `{policy.eval_backend}`），目标带 **`{policy.target_score_min:.0f}–{policy.target_score_max:.0f}`**（硬上限 `<= {policy.hard_ceiling:.0f}`），单题最多自动迭代 **`{policy.max_auto_rounds}`** 轮。",
        "- 科学验收机制：**本地确定性 TB-Science 106 项准则审计（`autask audit` + `P0.01`）+ 本地 Harbor 1.4 三档独立判分门控**。",
        "",
        "## 分学科汇总",
        "",
        "| 学科 | 总题数 | 真值预测范式 | 本地验包通过 | 本地准则 0 阻断 | 已冻结/放行 | 待加难/校准 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    real_modes = {"empirical_ood", "review_meta_ood", "high_fidelity_surrogate_ood", "theoretical_sota_bound"}
    for subj, rows in by_subj.items():
        real_n = sum(1 for r in rows if r.get("truth_mode") in real_modes)
        lv = sum(1 for r in rows if r.get("local_verified"))
        std_ok = sum(1 for r in rows if r.get("standards_audit_passed"))
        acc = sum(1 for r in rows if r.get("decision") == "ACCEPT")
        work = sum(1 for r in rows if r.get("decision") in {"HARDEN_DE_WHITEBOX", "SOFTEN_OR_CLARIFY", "REPAIR_CONTRACT"})
        lines.append(f"| {subj} | {len(rows)} | {real_n} | {lv} | {std_ok} | {acc} | {work} |")

    lines.extend([
        "",
        "## 明细表",
        "",
        f"| # | 学科 | Slug | 轮次 | 真值范式 | 本地验包 | 本地准则审计 | 快筛分 ({policy.fast_screen_model}) | 复核分 | 诊断决策 | 下轮默认动作 |",
        "|---:|---|---|---:|---|---|---|---:|---:|---|---|",
    ])
    for t in tasks:
        lv = "PASS" if t.get("local_verified") else "pending"
        if t.get("standards_audit_passed") is True:
            std_s = "PASS (0阻断)"
        elif t.get("standards_audit_blocking"):
            std_s = f"FAIL ({t['standards_audit_blocking']}阻断)"
        else:
            std_s = "pending"
        s1 = "-" if t.get("eval_score_100") is None else f"{t['eval_score_100']:.1f}"
        s2 = "-" if t.get("eval_confirm_score_100") is None else f"{t['eval_confirm_score_100']:.1f}"
        tm = str(t.get("truth_mode") or "synthetic_exact")
        dec = str(t.get("decision") or "PENDING")
        nxt = str(t.get("next_default_action") or "-")
        lines.append(f"| {t['index']:02d} | {t['subject']} | `{t['slug']}` | v{t.get('round', 1)} | `{tm}` | {lv} | {std_s} | {s1} | {s2} | `{dec}` | `{nxt}` |")
    return "\n".join(lines) + "\n"


def render_board_html(manifest: dict) -> str:
    tasks = manifest.get("tasks", [])
    policy = AutonomyPolicy.from_dict(manifest.get("policy"))
    model_str = f"{policy.agent} + {policy.fast_screen_model}"
    rows_html = []
    for t in tasks:
        dec = str(t.get("decision") or "PENDING")
        cls = {
            "ACCEPT": "ok",
            "NEED_CONFIRM": "info",
            "HARDEN_DE_WHITEBOX": "warn",
            "REPAIR_CONTRACT": "err",
            "SOFTEN_OR_CLARIFY": "warn",
            "ESCALATE": "err",
        }.get(dec, "muted")
        if t.get("standards_audit_passed") is True:
            std_s = "PASS"
        elif t.get("standards_audit_blocking"):
            std_s = f"FAIL ({t['standards_audit_blocking']})"
        else:
            std_s = "pending"
        s1 = "-" if t.get("eval_score_100") is None else f"{t['eval_score_100']:.1f}"
        s2 = "-" if t.get("eval_confirm_score_100") is None else f"{t['eval_confirm_score_100']:.1f}"
        tm = str(t.get("truth_mode") or "synthetic_exact")
        nxt = str(t.get("next_default_action") or "-")
        rows_html.append(
            f"<tr><td>{t['index']:02d}</td><td>{escape(t['subject'])}</td><td><code>{escape(t['slug'])}</code></td>"
            f"<td>v{t.get('round', 1)}</td><td><code>{escape(tm)}</code></td><td>{'PASS' if t.get('local_verified') else 'pending'}</td>"
            f"<td>{escape(std_s)}</td>"
            f"<td>{s1}</td><td>{s2}</td><td><span class='badge {cls}'>{escape(dec)}</span></td>"
            f"<td><code>{escape(nxt)}</code></td></tr>"
        )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>AuTask v0.3 真实真值预测与迭代加难看板</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; margin: 24px; background: #0f172a; color: #e2e8f0; }}
  h1 {{ margin: 0 0 8px 0; font-size: 22px; }}
  .meta {{ color: #94a3b8; font-size: 13px; margin-bottom: 18px; }}
  table {{ width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 8px; overflow: hidden; font-size: 13px; }}
  th, td {{ padding: 9px 12px; border-bottom: 1px solid #334155; text-align: left; }}
  th {{ background: #0b1220; color: #cbd5e1; position: sticky; top: 0; }}
  code {{ color: #93c5fd; }}
  .badge {{ padding: 2px 8px; border-radius: 999px; font-weight: 600; font-size: 11px; }}
  .ok {{ background: #065f46; color: #a7f3d0; }}
  .info {{ background: #1e3a8a; color: #bfdbfe; }}
  .warn {{ background: #78350f; color: #fde68a; }}
  .err {{ background: #7f1d1d; color: #fecaca; }}
  .muted {{ background: #334155; color: #cbd5e1; }}
</style>
</head>
<body>
  <h1>AuTask v0.3 · 真实真值预测与多轮自动加难看板</h1>
  <div class="meta">更新时间：{escape(str(manifest.get('updated_at', now_utc())))} · 总题数：{len(tasks)} · 目标难度带：{policy.target_score_min:.0f}–{policy.target_score_max:.0f}（硬上限 &le; {policy.hard_ceiling:.0f}，{escape(model_str)}）· 本地 TB-Science 106 项准则 + 三档验包</div>
  <table>
    <thead><tr><th>#</th><th>学科</th><th>Slug</th><th>轮次</th><th>真值范式</th><th>本地验包</th><th>本地准则审计</th><th>快筛分</th><th>复核分</th><th>诊断决策</th><th>下轮默认动作</th></tr></thead>
    <tbody>{''.join(rows_html)}</tbody>
  </table>
</body>
</html>
"""


def write_boards(manifest: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "OVERVIEW.md"
    html_path = out_dir / "board.html"
    md_path.write_text(render_overview_md(manifest), encoding="utf-8")
    html_path.write_text(render_board_html(manifest), encoding="utf-8")
    return md_path, html_path
