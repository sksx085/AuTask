"""Autonomous Difficulty Controller, Escalating Hardening Planner & Next-Round Decision Engine."""
from __future__ import annotations

from pathlib import Path
import re

from .config import AutonomyPolicy

VERSION_DIR_RE = re.compile(r"^v(\d+)$")


def compute_next_version_dir(candidate_dir: str | Path | None, *, fallback_round: int = 1) -> str | None:
    """Given .../paper-xxx/v2, return .../paper-xxx/v3."""
    if not candidate_dir:
        return None
    p = Path(candidate_dir)
    m = VERSION_DIR_RE.match(p.name)
    if m:
        return str(p.parent / f"v{int(m.group(1)) + 1}")
    return str(p.parent / f"v{fallback_round + 1}")


def _extract_solved_and_missed_items(breakdown: dict | None) -> tuple[list[str], list[str]]:
    if not isinstance(breakdown, dict):
        return [], []
    items = breakdown.get("items")
    if not isinstance(items, dict):
        return [], []
    solved: list[str] = []
    missed: list[str] = []
    for k, v in items.items():
        if not isinstance(v, dict):
            continue
        if "score" in v and isinstance(v["score"], (int, float)):
            frac = float(v["score"])
        elif "points" in v and "weight" in v and float(v.get("weight") or 0) > 0:
            frac = float(v["points"]) / float(v["weight"])
        else:
            continue
        if frac >= 0.70:
            solved.append(f"{k} ({frac:.0%})")
        elif frac <= 0.30:
            missed.append(f"{k} ({frac:.0%})")
    return solved, missed


def _escalating_harden_directives(
    *,
    tier: int,
    pts: float,
    turns: int | None,
    solved_items: list[str],
    history_scores: list[float],
    model_label: str = "kimi-k3.1-pro",
) -> list[str]:
    """Generate progressively deeper scientific hardening directives (v0.3 real-truth prediction primary)."""
    base: list[str] = []
    if tier <= 1:
        base.extend([
            f"[P0 · Tier 1 转向外部真实真值预测（FM-013）] {model_label} 得分 {pts:.1f}（{turns} 轮）。严禁继续在同代模型自编封闭方程内打补丁！优先按 out 887 题四轨路由重构为『真实论文真值预测』：(1) 实证论文取原论文/SI/公开库真实测量值做真 OOD 留出切分（truth_mode='empirical_ood'）；(2) 综述论文汇编综述引用一手实验做 Leave-One-Study/System-Out 预测（truth_mode='review_meta_ood'）；(3) 仿真论文取真实实验基准或昂贵离线 DNS/DFT/3D-FEM 算例输出外推（truth_mode='high_fidelity_surrogate_ood'）；(4) 纯数学锚定文献严格 SOTA/对偶上界（truth_mode='theoretical_sota_bound'）",
            "[P0 · 去标识化与三档验包] 删除题面与数据中的论文标题/DOI/样本俗称防查表，补充 verification/truth_ceiling.json（真值上限=1.0），无泄漏 5 分钟参考基线 solution/solve.py 严格控制在 0.22–0.38（且领先朴素基线 >= +0.10）、朴素基线 <= 0.15，评分映射优先线性/轻幂 <= 1.15",
            "[Tier 1 · 去白盒与删路标] 剥离 instruction.md 中的分步建模路线（A.06 / FM-009），删除中间清洗/校准路标计分项，100% 权重聚焦留出真值预测精度与校准度",
        ])
    elif tier == 2:
        base.extend([
            f"[P0 · Tier 2 深化真 OOD 外推轴与跨研究切分（FM-011/FM-012/FM-013）] 上轮 {model_label} 仍达 {pts:.1f} 分（历史分 {history_scores}）。彻底淘汰随机切分与任何合成代理模拟器：将切分轴升级为真正的跨化学家族/跨材料体系/跨实验室/跨温压雷诺数区间 OOD 留出，并核验黑盒 XGBoost/Ridge/MLP 基线 <= 35–45 分，唯有融入领域机理、守恒律与物理描述符才能推高得分",
            "[P0 · 严禁 30 秒脚本定标] 若为优化/纯数学题，满分前沿必须锚定真实发表 SOTA 或严格数学对偶/松弛上界，确保 60 分钟通用 NumPy + SLSQP + 2-opt 无法打穿 70 分",
        ])
    else:
        base.extend([
            f"[P0 · Tier 3 终极跨研究/多物理联合真值预测] 多轮后 {model_label} 仍达 {pts:.1f} 分（历史分 {history_scores}），升级为多文献 Leave-One-Study-Out 联合多性质预测 + 校准预测区间（同时评估点预测外推误差与分布校准度），或纯数学易验难构极值证书/严格文献 SOTA 前沿",
            "[P0 · 门限复核] 确认朴素/默认 ML 基线 <= 35 分、无泄漏物理参考基线落在 50–80 分，Truth-Ceiling = 1.0 且零契约歧义",
        ])
    if solved_items:
        base.append(f"优先重构本轮被 {model_label} 攻破的高分项：{', '.join(solved_items[:8])}")
    return base


def decide_next_action(
    *,
    policy: AutonomyPolicy,
    round_num: int,
    candidate_dir: str | Path | None = None,
    static_report: dict | None = None,
    local_receipt: dict | None = None,
    standards_audit: dict | None = None,
    fast_eval: dict | None = None,
    confirm_eval: dict | None = None,
    history_scores: list[float] | None = None,
) -> dict:
    """Deterministically decide next action AND bind it as the default next-round plan.

    Decisions:
      REPAIR_CONTRACT | NEED_EVAL | HARDEN_DE_WHITEBOX | SOFTEN_OR_CLARIFY | NEED_CONFIRM | ACCEPT | ESCALATE
    """
    reasons: list[str] = []
    directives: list[str] = []
    hist = list(history_scores or [])
    next_ver_dir = compute_next_version_dir(candidate_dir, fallback_round=round_num)

    # 1. Static / local Harbor / local TB-Science 106-rule standards gates
    if static_report and not static_report.get("static_passed", True):
        reasons.append("静态防重犯或防泄漏检查未通过")
        for v in (static_report.get("memory_check") or {}).get("violations", []):
            directives.append(f"修复 [{v.get('pattern_id')}] {v.get('message')}")
        for e in (static_report.get("environment_audit") or {}).get("errors", []):
            directives.append(f"修复公开环境：{e}")
        for e in (static_report.get("provenance_check") or {}).get("errors", []):
            directives.append(f"修复截止时间溯源：{e}")

    if local_receipt and not local_receipt.get("passed", False):
        reasons.append("本地 Harbor 1.4 闭环验证未通过")
        if not local_receipt.get("lint_passed"):
            directives.append("修复 harbor lint 报错")
        if local_receipt.get("real_truth_gate"):
            if not local_receipt.get("truth_ceiling_ok", True):
                directives.append("补齐 verification/truth_ceiling.json 并修复 tests/checker.py 使留出真值上限严格得 1.0")
            if not local_receipt.get("oracle_ok"):
                band = local_receipt.get("reference_reward_band") or [0.22, 0.38]
                directives.append(f"校准无泄漏 5 分钟参考基线 solution/solve.py 使 OOD 得分严格落在 {band}（下限 0.22 防过难贴底、上限严卡 <= 0.40 防打穿 70 分）")
            if not local_receipt.get("naive_ok", True):
                directives.append("核查朴素对照基线（verification/naive_submission.json）得分是否过高（须 <= 0.15），若过高请加难 OOD 切分轴或收紧评分零点")
            if not local_receipt.get("ref_gap_ok", True):
                directives.append("5 分钟参考解领先朴素基线不足 +0.10（+10 分），请优先采用线性/轻幂（<= 1.15）评分映射并核实 OOD 信号区分度")
        elif not local_receipt.get("oracle_ok"):
            directives.append("修复 solution/solve.sh 或判分脚本使 Oracle 稳定得 1.0")
        if not local_receipt.get("nop_ok"):
            directives.append("修复 tests/checker.py 使空跑 Nop 稳定写出 0.0")
        if not local_receipt.get("ssh_ok"):
            directives.append("确保求解与判分 Dockerfile 预装 openssh-client")

    if standards_audit:
        b_cnt = int(standards_audit.get("blocking_failure_count") or 0)
        if b_cnt > 0:
            reasons.append(f"本地 TB-Science 科学验收准则存在 {b_cnt} 条阻断缺陷")
            for bf in standards_audit.get("blocking_failures", [])[:8]:
                directives.append(f"修复准则 [{bf.get('rule_id')}] {bf.get('title')}: {bf.get('reason')}")

    if reasons:
        if round_num >= policy.max_auto_rounds:
            return {
                "decision": "ESCALATE",
                "default_next_action": "escalate_to_human",
                "round": round_num,
                "escalation_tier": round_num,
                "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
                "next_candidate_dir": None,
                "reasons": [*reasons, f"已达最大自动迭代轮数 max_auto_rounds={policy.max_auto_rounds}"],
                "directives": directives,
            }
        return {
            "decision": "REPAIR_CONTRACT",
            "default_next_action": "auto_repair_contract",
            "repair_kind": "code_or_contract",
            "round": round_num,
            "escalation_tier": round_num,
            "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "next_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "reasons": reasons,
            "directives": directives,
        }

    model_label = policy.fast_screen_model
    harness_label = f"{policy.agent} + {model_label}"

    # 2. Interactive fast screen evaluation
    if not fast_eval or fast_eval.get("points_100") is None:
        return {
            "decision": "NEED_EVAL",
            "default_next_action": "auto_eval",
            "round": round_num,
            "escalation_tier": round_num,
            "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "next_candidate_dir": None,
            "reasons": [f"尚无有效的 {harness_label} 实测成绩"],
            "directives": [f"执行 autask eval --backend {policy.eval_backend}"],
        }

    if fast_eval.get("exception"):
        exc = str(fast_eval.get("exception"))
        is_timeout = "Timeout" in exc
        return {
            "decision": "REPAIR_CONTRACT",
            "default_next_action": "auto_rerun_eval_higher_timeout" if is_timeout else "auto_repair_contract",
            "repair_kind": "eval_timeout" if is_timeout else "eval_runtime",
            "round": round_num,
            "escalation_tier": round_num,
            "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "next_candidate_dir": None,
            "reasons": [f"评测运行发生框架异常：{exc}（禁止将超时或故障当作低分）"],
            "directives": [
                f"提高单题评测超时（如 --timeout-sec 3600）并重跑 {harness_label}"
                if is_timeout
                else "排查容器环境或运行故障后重跑，不得将运行故障当作低分"
            ],
        }

    pts = float(fast_eval["points_100"])
    turns = fast_eval.get("turns")
    pstat = fast_eval.get("pipeline_status")
    solved_items, missed_items = _extract_solved_and_missed_items(fast_eval.get("breakdown"))

    # 2b. FM-010: Detect artificial max_turns cutoff before answer file written (do NOT misclassify as true 0-score!)
    no_file = pstat == "no_answers_file" or (
        isinstance(fast_eval.get("breakdown"), dict)
        and "No such file or directory" in str(fast_eval["breakdown"].get("parse_error") or "")
    )
    if pts == 0.0 and no_file and turns is not None and int(turns) >= int(policy.max_turns):
        return {
            "decision": "REPAIR_CONTRACT",
            "default_next_action": "auto_rerun_eval_more_turns",
            "repair_kind": "max_turns_exhausted_no_output",
            "round": round_num,
            "escalation_tier": round_num,
            "score_100": pts,
            "turns": turns,
            "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "next_candidate_dir": None,
            "reasons": [
                f"[FM-010] {model_label} 用尽全部 {turns}/{policy.max_turns} 轮仍处于建模/调试中，尚未写出输出文件导致假 0 分（禁止直接当作题目过难而盲目降难）"
            ],
            "directives": [
                f"提高评测轮次上限（如 --max-turns {max(50, int(policy.max_turns) * 2)} --timeout-sec 3600）重跑以测出真实科学得分",
                "同时核查轨迹末轮状态：若模型临门一脚已接近满分，则本题实为偏易而非偏难，应转向真实真值预测/强 OOD 切分加难",
            ],
        }

    # 3. Too easy -> Escalating Auto-Harden (default next action = build v(N+1))
    if pts > policy.hard_ceiling or (pts > policy.target_score_max and (turns is not None and turns <= 10)):
        tier = min(3, round_num)
        harden_dirs = _escalating_harden_directives(
            tier=tier,
            pts=pts,
            turns=turns,
            solved_items=solved_items,
            history_scores=[*hist, pts],
            model_label=model_label,
        )
        if round_num >= policy.max_auto_rounds:
            return {
                "decision": "ESCALATE",
                "default_next_action": "escalate_to_human",
                "round": round_num,
                "escalation_tier": tier,
                "score_100": pts,
                "turns": turns,
                "solved_items": solved_items,
                "missed_items": missed_items,
                "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
                "next_candidate_dir": None,
                "reasons": [f"第 {round_num} 轮 {model_label} 仍得 {pts:.1f} 分（> {policy.hard_ceiling}），已达自动迭代上限"],
                "directives": harden_dirs,
            }
        return {
            "decision": "HARDEN_DE_WHITEBOX",
            "default_next_action": "auto_harden_next_version",
            "round": round_num,
            "next_round": round_num + 1,
            "escalation_tier": tier,
            "score_100": pts,
            "turns": turns,
            "solved_items": solved_items,
            "missed_items": missed_items,
            "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "next_candidate_dir": next_ver_dir,
            "reasons": [f"{harness_label} 实测得 {pts:.1f} 分（目标带 {policy.target_score_min}-{policy.target_score_max}，上限 {policy.hard_ceiling}），自动升级至第 {round_num + 1} 轮（Tier {tier}）加难"],
            "directives": harden_dirs,
        }

    # 4. Too low -> Check fairness / boundary clarity (TB-Science T.01-T.04)
    if pts < policy.target_score_min:
        soften_dirs = [
            f"核查轨迹与 breakdown.json（当前 {pts:.1f} 分，{turns} 轮，pipeline_status={pstat}），对照 TB-Science T.01-T.04 排除隐藏约定、量纲/字段歧义或过窄容差",
            "若模型已摸索出主体科学思路但因容差过严、等价解未接受或可辨识度不足丢分，则在 v(N+1) 补齐公开口径并采用公平连续容差；若模型因未写输出文件导致 0 分，须检查是否存在诱导过度探索的隐含障碍",
        ]
        if missed_items:
            soften_dirs.append(f"重点复核本轮零分/低分项：{', '.join(missed_items[:8])}")
        if round_num >= policy.max_auto_rounds:
            return {
                "decision": "ESCALATE",
                "default_next_action": "escalate_to_human",
                "round": round_num,
                "escalation_tier": round_num,
                "score_100": pts,
                "turns": turns,
                "solved_items": solved_items,
                "missed_items": missed_items,
                "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
                "next_candidate_dir": None,
                "reasons": [f"第 {round_num} 轮 {model_label} 仅得 {pts:.1f} 分（< {policy.target_score_min}），已达自动迭代上限，请人工抽查是否属公平难题或契约缺陷"],
                "directives": soften_dirs,
            }
        return {
            "decision": "SOFTEN_OR_CLARIFY",
            "default_next_action": "auto_soften_or_clarify",
            "round": round_num,
            "next_round": round_num + 1,
            "escalation_tier": round_num,
            "score_100": pts,
            "turns": turns,
            "solved_items": solved_items,
            "missed_items": missed_items,
            "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "next_candidate_dir": next_ver_dir,
            "reasons": [f"{model_label} 仅得 {pts:.1f} 分（低于目标带下限 {policy.target_score_min}），默认下一轮执行公平性排查与校准"],
            "directives": soften_dirs,
        }

    # 5. Fast screen passed [15, 65] (or <= 70 with >10 turns) -> require 1 confirmation run
    if not confirm_eval or confirm_eval.get("points_100") is None:
        return {
            "decision": "NEED_CONFIRM",
            "default_next_action": "auto_confirm",
            "round": round_num,
            "escalation_tier": round_num,
            "score_100": pts,
            "turns": turns,
            "solved_items": solved_items,
            "missed_items": missed_items,
            "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "next_candidate_dir": None,
            "reasons": [f"快筛得分 {pts:.1f} 落入目标区间 [{policy.target_score_min}, {policy.target_score_max}]，默认下一动作为 {policy.confirm_models[0]} 独立复核确认"],
            "directives": [f"运行 autask eval --backend {policy.eval_backend} --confirm 复核稳定性"],
        }

    if confirm_eval.get("exception"):
        exc = str(confirm_eval.get("exception"))
        return {
            "decision": "NEED_CONFIRM",
            "default_next_action": "auto_confirm",
            "round": round_num,
            "escalation_tier": round_num,
            "score_100": pts,
            "turns": turns,
            "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "next_candidate_dir": None,
            "reasons": [f"复核运行发生框架异常：{exc}，需重新执行 {policy.confirm_models[0]} 独立复核"],
            "directives": [f"提高超时并重跑 autask eval --backend {policy.eval_backend} --confirm"],
        }

    c_pts = float(confirm_eval["points_100"])
    if c_pts > policy.hard_ceiling:
        tier = min(3, round_num)
        c_solved, c_missed = _extract_solved_and_missed_items(confirm_eval.get("breakdown"))
        harden_dirs = _escalating_harden_directives(
            tier=tier,
            pts=c_pts,
            turns=confirm_eval.get("turns"),
            solved_items=c_solved or solved_items,
            history_scores=[*hist, pts, c_pts],
            model_label=policy.confirm_models[0],
        )
        if round_num >= policy.max_auto_rounds:
            return {
                "decision": "ESCALATE",
                "default_next_action": "escalate_to_human",
                "round": round_num,
                "escalation_tier": tier,
                "score_100": pts,
                "confirm_score_100": c_pts,
                "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
                "next_candidate_dir": None,
                "reasons": [f"复核得分 {c_pts:.1f} 突破硬上限 {policy.hard_ceiling} 且已达最大自动轮数"],
                "directives": harden_dirs,
            }
        return {
            "decision": "HARDEN_DE_WHITEBOX",
            "default_next_action": "auto_harden_next_version",
            "round": round_num,
            "next_round": round_num + 1,
            "escalation_tier": tier,
            "score_100": pts,
            "confirm_score_100": c_pts,
            "solved_items": c_solved or solved_items,
            "missed_items": c_missed or missed_items,
            "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
            "next_candidate_dir": next_ver_dir,
            "reasons": [f"{policy.confirm_models[0]} 复核得分 {c_pts:.1f} > 硬上限 {policy.hard_ceiling}，说明存在可稳定击穿路径，自动升级至下一轮加难"],
            "directives": harden_dirs,
        }

    return {
        "decision": "ACCEPT",
        "default_next_action": "auto_freeze_accept",
        "round": round_num,
        "escalation_tier": round_num,
        "score_100": pts,
        "confirm_score_100": c_pts,
        "turns": turns,
        "source_candidate_dir": str(candidate_dir) if candidate_dir else None,
        "next_candidate_dir": None,
        "reasons": [f"快筛 ({pts:.1f}) 与 {policy.confirm_models[0]} 复核 ({c_pts:.1f}) 均稳定落于目标难度带，且本地 Harbor 1.4 与 TB-Science 本地准则 0 阻断"],
        "directives": ["自动冻结最终科学版本并导出 Harbor .zip 交付产物"],
    }


def render_next_round_brief(
    *,
    slug: str,
    subject: str,
    decision: dict,
    fast_eval: dict | None = None,
    standards_audit: dict | None = None,
) -> str:
    """Render an executable, self-contained engineering brief for the default next round."""
    lines = [
        f"# AuTask 下一轮自动执行工单 · {subject} · `{slug}`",
        "",
        f"- **诊断结论**：`{decision.get('decision')}`",
        f"- **下轮默认动作**：`{decision.get('default_next_action')}`",
        f"- **当前轮次 / 难度层级**：Round `{decision.get('round')}` / Tier `{decision.get('escalation_tier')}`",
        f"- **源版本目录**：`{decision.get('source_candidate_dir')}`",
        f"- **目标新版本目录**：`{decision.get('next_candidate_dir')}`",
    ]
    if decision.get("score_100") is not None:
        lines.append(f"- **本轮 `qwen4-max` 实测分**：`{decision['score_100']:.2f}`（轮数：`{decision.get('turns')}`）")
    if decision.get("confirm_score_100") is not None:
        lines.append(f"- **复核 `qwen4-max` 实测分**：`{decision['confirm_score_100']:.2f}`")
    if fast_eval and fast_eval.get("trial_dir"):
        lines.append(f"- **轨迹目录**：`{fast_eval['trial_dir']}`")
    lines.extend(["", "## 触发原因", ""])
    for r in decision.get("reasons", []):
        lines.append(f"- {r}")
    lines.extend(["", "## 必做改造与执行指令", ""])
    for i, d in enumerate(decision.get("directives", []), 1):
        lines.append(f"{i}. {d}")

    if decision.get("solved_items"):
        lines.extend(["", "## 本轮被 `qwen4-max` 攻破的高分项（优先重构）", ""])
        for s in decision["solved_items"][:12]:
            lines.append(f"- `{s}`")
    if decision.get("missed_items"):
        lines.extend(["", "## 本轮低分/未解项（核查公平性或保留难度）", ""])
        for m in decision["missed_items"][:12]:
            lines.append(f"- `{m}`")

    if standards_audit and standards_audit.get("blocking_failures"):
        lines.extend(["", "## 本地 TB-Science 阻断项（必须清零）", ""])
        for bf in standards_audit["blocking_failures"]:
            lines.append(f"- `[{bf['rule_id']}] {bf['title']}`：{bf['reason']}")

    lines.extend([
        "",
        "## 验收硬门槛（本轮交付前自动校验）",
        "",
        "- `autask memory check <next_candidate_dir>`：0 违规 0 警告；",
        "- `autask package` + `autask audit`：本地 TB-Science 106 项准则 0 阻断；",
        "- `autask verify-local`：`harbor lint = 0`、`Oracle = 1.0`、`Nop = 0.0`、`OpenSSH` 就绪；",
        "- 参考解真实求解与前向真值/守恒自洽（`independent.py` 为可选），朴素基线 `<= 25` 分，通用 SciPy 基线落在 `20–45` 分；",
        "- `autask eval` 目标落入 `15–65`（硬上限 `<= 70`），达标后再跑一次复核确认。",
        "",
    ])
    return "\n".join(lines)
