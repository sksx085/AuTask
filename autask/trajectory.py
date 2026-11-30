"""Fast O(1) byte-offset trajectory lookup & out-887 triage helper for AuTask v0.3+."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time
from typing import Any

DEFAULT_TRAJECTORY_INDEX_DIR = Path(
    os.environ.get("AUTASK_TRAJECTORY_INDEX_DIR")
    or (Path.home() / "Desktop" / "out" / "out-887-trajectory-index")
)

SIGNAL_ADVICE = {
    "network_fetch_attempt": "旧轨迹尝试了联网抓取！新题必须严格去标识化（P0.01：删原论文 DOI/标题/库名/俗称/SMILES/原始坐标）并做跨家族/跨工况真 OOD 留出或秘密同构加密。",
    "native_compiled_acceleration": "旧轨迹使用了原生编译加速（gcc/g++/clang/numba）！若为轨道四数学/组合题，必须按 FM-014 用本机 clang++ -O3 60s/题压测定标并收紧误差带。",
    "scipy_blackbox_optimize": "旧轨迹依赖 scipy 黑盒优化/曲线拟合！禁止闭合合成参数反演（FM-011/012），改用外部真实科研真值预测。",
    "ml_tabular_fit": "旧轨迹直接做了表格机器学习拟合！必须确保留出集为真 OOD（如跨化学家族/跨站点/跨季节/大尺度蛋白），且朴素线性 Ridge <= 0.15、强集成摸底 <= 0.58。",
    "symbolic_or_ode_solver": "旧轨迹通过符号求解或标准 ODE 积分器打穿！升级为高保真外部实测外推或去白盒隐耦合机制。",
}


def _normalize_paper_id(raw: str) -> str:
    s = str(raw or "").strip()
    m = re.search(r"paper-(\d+)", s)
    if m:
        return m.group(1)
    m2 = re.search(r"(\d{10,})", s)
    return m2.group(1) if m2 else s


def _resolve_index_dir(index_dir: Path | str | None = None) -> Path:
    if index_dir:
        return Path(index_dir).expanduser().resolve()
    return DEFAULT_TRAJECTORY_INDEX_DIR.expanduser().resolve()


def _extract_raw_summary(raw_file: Path, offset: int, length: int, max_steps: int) -> dict[str, Any]:
    with raw_file.open("rb") as f:
        f.seek(offset)
        line = f.read(length).strip().rstrip(b",")
    rec = json.loads(line.decode("utf-8", "ignore"))
    traj = rec.get("trajectory") or {}
    res = rec.get("result") or {}
    steps = traj.get("steps") or []
    agent_steps = [s for s in steps if s.get("source") == "agent"]
    highlights = []
    cmds = []
    for st in agent_steps[:max_steps]:
        rc = (st.get("reasoning_content") or st.get("message") or "").strip()
        if rc:
            highlights.append({"step_id": st.get("step_id"), "reasoning_excerpt": rc[:450]})
        for tc in st.get("tool_calls") or []:
            args = tc.get("arguments") or {}
            txt = str(args.get("keystrokes") or args.get("command") or args) if isinstance(args, dict) else str(args)
            if txt.strip():
                cmds.append({"step_id": st.get("step_id"), "command_excerpt": txt.strip()[:500]})
    return {
        "question_id": rec.get("question_id"),
        "model_name": (traj.get("agent") or {}).get("model_name"),
        "reward": ((res.get("verifier_result") or {}).get("rewards") or {}).get("reward"),
        "total_steps": len(steps),
        "reasoning_highlights": highlights,
        "executed_commands_sample": cmds[:15],
    }


def lookup_trajectory(
    paper_id: str,
    *,
    index_dir: Path | str | None = None,
    include_code: bool = True,
    max_steps: int = 10,
) -> dict[str, Any]:
    """O(1) lookup of prior solving trajectory summary, score, reasoning, and anti-shortcut advice."""
    t0 = time.monotonic()
    pid = _normalize_paper_id(paper_id)
    idir = _resolve_index_dir(index_dir)
    idx_path = idir / "trajectory-index.json"
    if not idx_path.is_file():
        return {
            "ok": False,
            "found": False,
            "paper_id": pid,
            "error": f"trajectory-index.json not found at {idx_path} (set AUTASK_TRAJECTORY_INDEX_DIR or run build_index.py)",
        }

    idx_doc = json.loads(idx_path.read_text(encoding="utf-8"))
    out887 = idx_doc.get("out887") or {}

    if pid in out887:
        meta = out887[pid]
        card_rel = meta.get("card")
        card_path = (idir / card_rel) if card_rel else None
        if card_path and card_path.is_file():
            dossier = json.loads(card_path.read_text(encoding="utf-8"))
            signals = dossier.get("detected_solver_signals") or []
            advice = [SIGNAL_ADVICE[s] for s in signals if s in SIGNAL_ADVICE]
            rew = (dossier.get("old_run") or {}).get("reward")
            if isinstance(rew, (int, float)) and rew >= 0.70:
                advice.insert(0, f"高危穿顶 P0：旧弱模型已拿 {round(rew * 100, 1)} 分，必须彻底转向 AuTask v0.3 外部真实真值预测四轨范式。")
            elif isinstance(rew, (int, float)) and rew <= 0.01:
                advice.insert(0, "旧轨迹 0 分：先核查是否因缺依赖、超时或隐式格式坑（T.01–T.04）导致假 0 分，避免盲目加难。")

            out = {
                "ok": True,
                "found": True,
                "source_scope": "out887",
                "lookup_ms": round((time.monotonic() - t0) * 1000.0, 2),
                "paper_id": pid,
                "slug": f"paper-{pid}",
                "subject_zh": dossier.get("subject_zh"),
                "triage_tier": dossier.get("triage_tier"),
                "already_hardened_v03": dossier.get("already_hardened_v03"),
                "old_run": dossier.get("old_run"),
                "detected_solver_signals": signals,
                "targeted_hardening_advice": advice,
                "reasoning_highlights": (dossier.get("reasoning_highlights") or [])[:max_steps],
                "dossier_card": str(card_path),
            }
            if include_code:
                out["executed_commands_sample"] = (dossier.get("executed_commands_sample") or [])[:max_steps]
            return out

        # Fallback: direct O(1) seek in out-887-trajectories.jsonl
        jsonl_file = idir / meta["file"]
        if jsonl_file.is_file():
            raw_sum = _extract_raw_summary(jsonl_file, int(meta["offset"]), int(meta["len"]), max_steps)
            return {
                "ok": True,
                "found": True,
                "source_scope": "out887_jsonl_seek",
                "lookup_ms": round((time.monotonic() - t0) * 1000.0, 2),
                "paper_id": pid,
                **raw_sum,
            }

    # Optional fallback to full 6,708-paper index if present
    all_raw_name = idx_doc.get("all_raw_index_file")
    all_raw_path = (idir / all_raw_name) if all_raw_name else None
    if all_raw_path and all_raw_path.is_file():
        all_doc = json.loads(all_raw_path.read_text(encoding="utf-8"))
        hit = (all_doc.get("all_raw") or {}).get(pid)
        if hit:
            raw_dir = Path(all_doc.get("raw_trajectories_dir") or "")
            raw_file = raw_dir / hit["file"]
            raw_sum = _extract_raw_summary(raw_file, int(hit["offset"]), int(hit["len"]), max_steps) if raw_file.is_file() else {}
            return {
                "ok": True,
                "found": True,
                "source_scope": "all_raw_seek",
                "lookup_ms": round((time.monotonic() - t0) * 1000.0, 2),
                "paper_id": pid,
                "index_meta": hit,
                **raw_sum,
            }

    return {
        "ok": True,
        "found": False,
        "lookup_ms": round((time.monotonic() - t0) * 1000.0, 2),
        "paper_id": pid,
        "message": f"未在历史轨迹索引中命中 paper-{pid}（属 P2_NO_OLD_TRAJ，可直接按 AuTask v0.3 四轨外部真值构建）。",
    }


def load_triage_queue(
    *,
    index_dir: Path | str | None = None,
    tier: str | None = "P0_CRITICAL_EASY",
    subject: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Return prioritized out-887 hardening queue filtered by tier and subject."""
    idir = _resolve_index_dir(index_dir)
    triage_path = idir / "out-887-triage-priority.json"
    if not triage_path.is_file():
        return {"ok": False, "error": f"out-887-triage-priority.json not found at {triage_path}"}
    doc = json.loads(triage_path.read_text(encoding="utf-8"))
    rows = doc.get("queue") or []
    if tier and tier.lower() != "all":
        rows = [r for r in rows if r.get("triage_tier") == tier]
    if subject:
        rows = [r for r in rows if r.get("subject_zh") == subject or r.get("subject_en") == subject]
    return {
        "ok": True,
        "total_matching": len(rows),
        "tier_counts": doc.get("tier_counts"),
        "items": rows[:limit],
    }
