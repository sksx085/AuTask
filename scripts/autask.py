#!/usr/bin/env python3
"""AuTask (Autonomous + Authoring Task) unified deterministic CLI."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

AUTASK_ROOT = Path(__file__).resolve().parents[1]
if str(AUTASK_ROOT) not in sys.path:
    sys.path.insert(0, str(AUTASK_ROOT))

from autask import __version__
from autask.arena_eval import run_taskarena_eval
from autask.board import write_boards
from autask.calibrator import decide_next_action, render_next_round_brief
from autask.cohort import build_cohort_manifest
from autask.config import (
    AutonomyPolicy,
    DEFAULT_BOHRIUM_CREDS,
    DEFAULT_DATA_DIR,
    DEFAULT_MEMORY_JSON,
    DEFAULT_MEMORY_MD,
    DEFAULT_TASKARENA_CREDS,
    DEFAULT_WORKSPACES_DIR,
    HARBOR_BIN,
    load_subject_routes,
)
from autask.evaluator import run_local_terminus_eval
from autask.local_harbor import verify_local_package
from autask.memory import check_candidate, ensure_memory, record_failure, render_brief
from autask.packager import build_tar_gz, build_zip, stage_harbor_package
from autask.standards import audit_task_standards, load_tb_science_standards
from autask.state import TaskStateStore, now_utc, read_json, write_json_atomic

DEFAULT_COHORT_DIR = DEFAULT_DATA_DIR / "cohort"
DEFAULT_COHORT_MANIFEST = DEFAULT_COHORT_DIR / "manifest.json"


def _cmd_out(cmd: list[str]) -> str | None:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
        return (p.stdout or p.stderr).strip() if p.returncode == 0 else None
    except Exception:
        return None


def cmd_doctor(_args: argparse.Namespace) -> int:
    mem = ensure_memory(DEFAULT_MEMORY_JSON, DEFAULT_MEMORY_MD)
    std = load_tb_science_standards()
    report = {
        "autask_version": __version__,
        "autask_root": str(AUTASK_ROOT),
        "python": sys.version.split()[0],
        "docker_server": _cmd_out(["docker", "version", "--format", "{{.Server.Version}}"]),
        "harbor_cli": _cmd_out([str(HARBOR_BIN), "--version"]),
        "bohrium_gateway_credentials_present": DEFAULT_BOHRIUM_CREDS.is_file(),
        "remote_tb_validator": "removed (internalized as local TB-Science 106-rule standards)",
        "local_tb_science_standards": {
            "policy_version": std.get("policy_version"),
            "rules_count": len(std.get("rules", [])),
        },
        "failure_memory_patterns": len(mem.get("patterns", [])),
        "default_policy": AutonomyPolicy().to_dict(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    ws = Path(args.workspace).expanduser().resolve()
    store = TaskStateStore(ws)
    routes = load_subject_routes()
    qtype = args.question_type or (routes.get(args.subject) or {}).get("default_question_type", "inverse-problem")
    state = store.init_task(
        slug=args.slug,
        subject=args.subject,
        question_type=qtype,
        goal=args.goal,
        source_ref=args.source_ref,
        policy=AutonomyPolicy(max_auto_rounds=args.max_rounds),
    )
    print(json.dumps({"ok": True, "workspace": str(ws), "state": state}, ensure_ascii=False, indent=2))
    return 0


def cmd_cohort_select(args: argparse.Namespace) -> int:
    manifest = build_cohort_manifest(args.manifest, per_subject=args.per_subject, reset=args.reset)
    md_path, html_path = write_boards(manifest, args.manifest.parent)
    print(json.dumps({
        "ok": True,
        "manifest": str(args.manifest),
        "overview_md": str(md_path),
        "board_html": str(html_path),
        "total_tasks": manifest["total_tasks"],
        "hardened_candidate_ready": sum(1 for t in manifest["tasks"] if t["hardening_status"] == "hardened_candidate_ready"),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_memory(args: argparse.Namespace) -> int:
    if args.mem_cmd == "sync":
        doc = ensure_memory(DEFAULT_MEMORY_JSON, DEFAULT_MEMORY_MD)
        print(json.dumps({"ok": True, "patterns": len(doc["patterns"]), "markdown": str(DEFAULT_MEMORY_MD)}, ensure_ascii=False))
        return 0
    if args.mem_cmd == "brief":
        sys.stdout.write(render_brief(subjects=args.subject, registry_path=DEFAULT_MEMORY_JSON))
        return 0
    if args.mem_cmd == "check":
        res = check_candidate(args.candidate_dir, subject=args.subject)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["passed"] else 1
    if args.mem_cmd == "record":
        pat = record_failure(
            pattern_id=args.pattern_id,
            slug=args.slug,
            observed=args.observed,
            evidence=args.evidence,
            title=args.title,
            stage=args.stage,
            subjects=args.subject or None,
            why_failed=args.why_failed,
            constraint=args.constraint,
            pre_check=args.pre_check,
        )
        print(json.dumps({"ok": True, "pattern": pat}, ensure_ascii=False, indent=2))
        return 0
    return 1


def _load_targets(manifest_path: Path, paper_ids: list[str], subjects: list[str], limit: int | None) -> tuple[dict, list[dict]]:
    manifest = read_json(manifest_path)
    if not manifest:
        raise SystemExit(f"Cohort manifest missing: {manifest_path}. Run `cohort-select` first.")
    items = manifest["tasks"]
    if paper_ids:
        wanted = {p.removeprefix("paper-") for p in paper_ids}
        items = [t for t in items if t["paper_id"] in wanted or t["slug"] in wanted]
    if subjects:
        items = [t for t in items if t["subject"] in set(subjects)]
    if limit is not None:
        items = items[:limit]
    return manifest, items


def cmd_package(args: argparse.Namespace) -> int:
    policy = AutonomyPolicy()
    if args.candidate_dir:
        slug = args.slug or args.candidate_dir.parent.name
        out_root = DEFAULT_WORKSPACES_DIR / slug
        rep = stage_harbor_package(
            args.candidate_dir,
            out_pkg_dir=out_root / "package" / slug,
            audit_dir=out_root / "audit",
            slug=slug,
            subject=args.subject or "数学",
            question_type=args.question_type or "inverse-problem",
            solver_image=args.solver_image,
            verifier_image=args.verifier_image,
            verifier_network_mode=args.verifier_network_mode,
            budget_chars=policy.arena_rule_budget_chars,
        )
        std_audit = audit_task_standards(
            Path(rep["package_dir"]),
            cand_dir=args.candidate_dir,
            subject=args.subject or "数学",
            budget_chars=policy.arena_rule_budget_chars,
        )
        write_json_atomic(out_root / "audit" / "standards-audit.json", std_audit)
        rep["standards_audit"] = std_audit
        tar_path = out_root / "exports" / f"{slug}-bundle.tar.gz"
        zip_path = out_root / "exports" / f"{slug}.zip"
        rep["bundle_tar_gz"] = str(tar_path)
        rep["bundle_tar_gz_sha256"] = build_tar_gz(Path(rep["package_dir"]), tar_path, slug)
        rep["harbor_zip"] = str(zip_path)
        rep["harbor_zip_sha256"] = build_zip(Path(rep["package_dir"]), zip_path, slug)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if (rep["static_passed"] and std_audit["passed"]) else 1

    manifest, targets = _load_targets(args.manifest, args.paper_id, args.subject_filter, args.limit)
    out_reports = []
    for entry in targets:
        if not entry.get("candidate_dir"):
            continue
        slug = entry["slug"]
        out_root = DEFAULT_WORKSPACES_DIR / slug
        rep = stage_harbor_package(
            Path(entry["candidate_dir"]),
            out_pkg_dir=out_root / "package" / slug,
            audit_dir=out_root / "audit",
            slug=slug,
            subject=entry["subject"],
            question_type=entry.get("question_type", "inverse-problem"),
            solver_image=args.solver_image,
            verifier_image=args.verifier_image,
            verifier_network_mode=args.verifier_network_mode,
            budget_chars=policy.arena_rule_budget_chars,
        )
        std_audit = audit_task_standards(
            Path(rep["package_dir"]),
            cand_dir=Path(entry["candidate_dir"]),
            subject=entry["subject"],
            budget_chars=policy.arena_rule_budget_chars,
        )
        write_json_atomic(out_root / "audit" / "standards-audit.json", std_audit)
        rep["standards_audit"] = std_audit
        tar_path = out_root / "exports" / f"{slug}-bundle.tar.gz"
        zip_path = out_root / "exports" / f"{slug}.zip"
        build_tar_gz(Path(rep["package_dir"]), tar_path, slug)
        build_zip(Path(rep["package_dir"]), zip_path, slug)
        entry["package_dir"] = rep["package_dir"]
        entry["harbor_zip"] = str(zip_path)
        entry["truth_mode"] = rep.get("truth_mode", "synthetic_exact")
        entry["standards_audit_passed"] = std_audit["passed"]
        entry["standards_audit_blocking"] = std_audit["blocking_failure_count"]
        out_reports.append(rep)
    manifest["updated_at"] = now_utc()
    write_json_atomic(args.manifest, manifest)
    write_boards(manifest, args.manifest.parent)
    print(json.dumps({"ok": True, "packaged": len(out_reports), "reports": out_reports}, ensure_ascii=False, indent=2))
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    policy = AutonomyPolicy()
    if args.package_dir:
        res = audit_task_standards(
            args.package_dir,
            cand_dir=args.candidate_dir or args.package_dir,
            subject=args.subject,
            budget_chars=policy.arena_rule_budget_chars,
            require_fm015=bool(getattr(args, "require_fm015", False)),
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["passed"] else 1

    manifest, targets = _load_targets(args.manifest, args.paper_id, args.subject_filter, args.limit)
    audits = []
    for entry in targets:
        if not entry.get("package_dir"):
            continue
        slug = entry["slug"]
        ws = DEFAULT_WORKSPACES_DIR / slug
        local_rec = read_json(ws / "evidence" / "local-receipt.json")
        res = audit_task_standards(
            Path(entry["package_dir"]),
            cand_dir=Path(entry["candidate_dir"]) if entry.get("candidate_dir") else None,
            subject=entry["subject"],
            local_receipt=local_rec,
            budget_chars=policy.arena_rule_budget_chars,
            require_fm015=bool(getattr(args, "require_fm015", False)),
        )
        write_json_atomic(ws / "audit" / "standards-audit.json", res)
        entry["standards_audit_passed"] = res["passed"]
        entry["standards_audit_blocking"] = res["blocking_failure_count"]
        audits.append({"slug": slug, "subject": entry["subject"], **res})
    manifest["updated_at"] = now_utc()
    write_json_atomic(args.manifest, manifest)
    write_boards(manifest, args.manifest.parent)
    print(json.dumps({"ok": all(a["passed"] for a in audits), "audited": len(audits), "audits": audits}, ensure_ascii=False, indent=2))
    return 0


def cmd_verify_local(args: argparse.Namespace) -> int:
    if args.package_dir:
        ev = args.evidence_dir or (args.package_dir.parent / "evidence")
        rec = verify_local_package(args.package_dir, evidence_dir=ev, cand_dir=args.candidate_dir)
        print(json.dumps(rec, ensure_ascii=False, indent=2))
        return 0 if rec["passed"] else 1

    manifest, targets = _load_targets(args.manifest, args.paper_id, args.subject_filter, args.limit)
    receipts = []
    for entry in targets:
        if not entry.get("package_dir"):
            continue
        slug = entry["slug"]
        ev_dir = DEFAULT_WORKSPACES_DIR / slug / "evidence"
        cand = Path(entry["candidate_dir"]) if entry.get("candidate_dir") else None
        rec = verify_local_package(Path(entry["package_dir"]), evidence_dir=ev_dir, cand_dir=cand)
        entry["local_verified"] = rec["passed"]
        entry["truth_mode"] = rec.get("truth_mode", entry.get("truth_mode", "synthetic_exact"))
        receipts.append(rec)
    manifest["updated_at"] = now_utc()
    write_json_atomic(args.manifest, manifest)
    write_boards(manifest, args.manifest.parent)
    print(json.dumps({"ok": all(r["passed"] for r in receipts), "verified": len(receipts), "receipts": receipts}, ensure_ascii=False, indent=2))
    return 0


def _run_eval_for_entries(
    manifest: dict,
    manifest_path: Path,
    targets: list[dict],
    *,
    backend: str = "taskarena",
    models: list[str] | None,
    confirm: bool,
    bohrium_credentials: Path,
    taskarena_credentials: Path = DEFAULT_TASKARENA_CREDS,
    concurrency: int,
    max_turns: int,
    timeout_sec: int,
    wait: bool = True,
) -> dict:
    policy = AutonomyPolicy(max_turns=max_turns, trial_timeout_sec=timeout_sec, eval_backend=backend)

    if backend == "taskarena":
        summary = run_taskarena_eval(
            targets,
            workspaces_dir=DEFAULT_WORKSPACES_DIR,
            policy=policy,
            credentials_path=taskarena_credentials,
            poll_timeout_sec=max(timeout_sec + 2400, 5400),
            wait=wait,
        )
    else:
        pkg_list = [
            (t["slug"], t["subject"], Path(t["package_dir"]))
            for t in targets
            if t.get("package_dir") and Path(t["package_dir"]).is_dir()
        ]
        if not pkg_list:
            raise SystemExit("No packaged tasks found for evaluation. Run `package` first.")

        run_models = models or ([policy.confirm_models[0]] if confirm else [policy.fast_screen_model])
        summary = run_local_terminus_eval(
            pkg_list,
            jobs_root=DEFAULT_DATA_DIR / "eval-jobs",
            policy=policy,
            models=run_models,
            credentials_path=bohrium_credentials,
            concurrency=concurrency,
        )

    by_slug = {t["slug"]: t for t in manifest["tasks"]}
    for r in summary.get("runs", []):
        t = by_slug.get(r["slug"])
        if not t:
            continue
        ws_eval = DEFAULT_WORKSPACES_DIR / t["slug"] / "eval"
        ws_eval.mkdir(parents=True, exist_ok=True)
        fname = "confirm-eval.json" if confirm else "fast-eval.json"
        write_json_atomic(ws_eval / fname, r)
        if confirm:
            t["eval_confirm_score_100"] = r.get("points_100")
        else:
            t["eval_score_100"] = r.get("points_100")
            if r.get("points_100") is not None and not r.get("exception"):
                t.setdefault("score_history", []).append(float(r["points_100"]))
    manifest["updated_at"] = now_utc()
    write_json_atomic(manifest_path, manifest)
    write_boards(manifest, manifest_path.parent)
    return summary


def cmd_eval(args: argparse.Namespace) -> int:
    manifest, targets = _load_targets(args.manifest, args.paper_id, args.subject_filter, args.limit)
    summary = _run_eval_for_entries(
        manifest,
        args.manifest,
        targets,
        backend=args.backend,
        models=args.model or None,
        confirm=args.confirm,
        bohrium_credentials=args.bohrium_credentials,
        taskarena_credentials=args.taskarena_credentials,
        concurrency=args.concurrency,
        max_turns=args.max_turns,
        timeout_sec=args.timeout_sec,
        wait=not args.no_wait,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _diagnose_entries(manifest: dict, manifest_path: Path, targets: list[dict]) -> list[dict]:
    policy = AutonomyPolicy()
    decisions = []
    for entry in targets:
        slug = entry["slug"]
        ws = DEFAULT_WORKSPACES_DIR / slug
        static_rep = read_json(ws / "audit" / "package-report.json")
        local_rec = read_json(ws / "evidence" / "local-receipt.json")
        std_audit = read_json(ws / "audit" / "standards-audit.json")
        if std_audit is None and entry.get("package_dir") and Path(entry["package_dir"]).is_dir():
            std_audit = audit_task_standards(
                Path(entry["package_dir"]),
                cand_dir=Path(entry["candidate_dir"]) if entry.get("candidate_dir") else None,
                subject=entry["subject"],
                local_receipt=local_rec,
                budget_chars=policy.arena_rule_budget_chars,
            )
            write_json_atomic(ws / "audit" / "standards-audit.json", std_audit)
        if std_audit is not None:
            entry["standards_audit_passed"] = std_audit["passed"]
            entry["standards_audit_blocking"] = std_audit["blocking_failure_count"]

        fast_ev = read_json(ws / "eval" / "fast-eval.json")
        conf_ev = read_json(ws / "eval" / "confirm-eval.json")

        dec = decide_next_action(
            policy=policy,
            round_num=int(entry.get("round", 1)),
            candidate_dir=entry.get("candidate_dir"),
            static_report=static_rep,
            local_receipt=local_rec,
            standards_audit=std_audit,
            fast_eval=fast_ev,
            confirm_eval=conf_ev,
            history_scores=entry.get("score_history") or [],
        )

        # Persist decision directly as the default selection for the next round
        brief_path = ws / "next-round-brief.md"
        brief_path.parent.mkdir(parents=True, exist_ok=True)
        brief_path.write_text(
            render_next_round_brief(
                slug=slug,
                subject=entry["subject"],
                decision=dec,
                fast_eval=fast_ev,
                standards_audit=std_audit,
            ),
            encoding="utf-8",
        )
        dec["next_round_brief"] = str(brief_path)

        entry["decision"] = dec["decision"]
        entry["next_default_action"] = dec["default_next_action"]
        entry["next_candidate_dir"] = dec.get("next_candidate_dir")
        entry["escalation_tier"] = dec.get("escalation_tier")
        entry["next_round_brief"] = str(brief_path)
        entry.setdefault("history", []).append({
            "round": entry.get("round", 1),
            "decision": dec["decision"],
            "default_next_action": dec["default_next_action"],
            "score_100": dec.get("score_100"),
            "at": now_utc(),
        })
        write_json_atomic(ws / "diagnosis.json", dec)
        decisions.append({"slug": slug, "subject": entry["subject"], **dec})

    manifest["updated_at"] = now_utc()
    write_json_atomic(manifest_path, manifest)
    write_boards(manifest, manifest_path.parent)
    return decisions


def cmd_diagnose(args: argparse.Namespace) -> int:
    manifest, targets = _load_targets(args.manifest, args.paper_id, args.subject_filter, args.limit)
    decisions = _diagnose_entries(manifest, args.manifest, targets)
    print(json.dumps({"ok": True, "decisions": decisions}, ensure_ascii=False, indent=2))
    return 0


def cmd_iterate(args: argparse.Namespace) -> int:
    """Execute each task's default next-round action produced by `diagnose`."""
    manifest, targets = _load_targets(args.manifest, args.paper_id, args.subject_filter, args.limit)

    # Always refresh diagnosis first so defaults reflect the latest artifacts
    decisions = _diagnose_entries(manifest, args.manifest, targets)
    dec_by_slug = {d["slug"]: d for d in decisions}

    need_eval: list[dict] = []
    need_confirm: list[dict] = []
    need_rerun_timeout: list[dict] = []
    agent_work_orders: list[dict] = []
    frozen: list[dict] = []
    escalated: list[dict] = []

    for entry in targets:
        slug = entry["slug"]
        dec = dec_by_slug[slug]
        action = dec["default_next_action"]
        ws = DEFAULT_WORKSPACES_DIR / slug

        if action == "auto_eval":
            need_eval.append(entry)
        elif action == "auto_confirm":
            need_confirm.append(entry)
        elif action in {"auto_rerun_eval_higher_timeout", "auto_rerun_eval_more_turns"}:
            need_rerun_timeout.append((entry, action))
        elif action == "auto_freeze_accept":
            frozen_dir = ws / "frozen"
            frozen_dir.mkdir(parents=True, exist_ok=True)
            if not args.dry_run:
                for src in (
                    ws / "exports" / f"{slug}.zip",
                    ws / "evidence" / "local-receipt.json",
                    ws / "audit" / "standards-audit.json",
                    ws / "diagnosis.json",
                ):
                    if src.is_file():
                        shutil.copy2(src, frozen_dir / src.name)
                entry["hardening_status"] = "frozen_accepted"
            frozen.append({"slug": slug, "subject": entry["subject"], "frozen_dir": str(frozen_dir), "score_100": dec.get("score_100"), "confirm_score_100": dec.get("confirm_score_100")})
        elif action == "escalate_to_human":
            esc_path = ws / "escalation-report.md"
            if not args.dry_run:
                esc_path.write_text(
                    f"# AuTask 升级裁决单 · {entry['subject']} · `{slug}`\n\n"
                    f"- 已运行轮次：`{dec.get('round')}`\n"
                    f"- 历史得分：`{entry.get('score_history', [])}`\n"
                    f"- 升级原因：\n" + "\n".join(f"  - {r}" for r in dec.get("reasons", [])) + "\n",
                    encoding="utf-8",
                )
                entry["hardening_status"] = "escalated"
            escalated.append({"slug": slug, "subject": entry["subject"], "report": str(esc_path), "reasons": dec.get("reasons", [])})
        else:
            # auto_harden_next_version | auto_soften_or_clarify | auto_repair_contract
            agent_work_orders.append({
                "slug": slug,
                "subject": entry["subject"],
                "decision": dec["decision"],
                "default_next_action": action,
                "current_round": dec.get("round"),
                "next_round": dec.get("next_round", dec.get("round")),
                "escalation_tier": dec.get("escalation_tier"),
                "source_candidate_dir": dec.get("source_candidate_dir"),
                "target_candidate_dir": dec.get("next_candidate_dir"),
                "brief_path": dec.get("next_round_brief"),
                "directives": dec.get("directives", []),
            })

    executed: dict[str, list[str]] = {"eval": [], "confirm": [], "rerun_timeout": []}
    if not args.dry_run:
        if need_eval:
            _run_eval_for_entries(
                manifest, args.manifest, need_eval,
                backend=args.backend, models=None, confirm=False,
                bohrium_credentials=args.bohrium_credentials,
                taskarena_credentials=args.taskarena_credentials,
                concurrency=args.concurrency, max_turns=args.max_turns, timeout_sec=args.timeout_sec,
            )
            executed["eval"] = [t["slug"] for t in need_eval]
        if need_rerun_timeout:
            rerun_entries = [e for e, _ in need_rerun_timeout]
            any_more_turns = any(a == "auto_rerun_eval_more_turns" for _, a in need_rerun_timeout)
            bumped_to = max(args.timeout_sec, 3600)
            bumped_turns = max(args.max_turns * 2, 50) if any_more_turns else args.max_turns
            _run_eval_for_entries(
                manifest, args.manifest, rerun_entries,
                backend=args.backend, models=None, confirm=False,
                bohrium_credentials=args.bohrium_credentials,
                taskarena_credentials=args.taskarena_credentials,
                concurrency=args.concurrency, max_turns=bumped_turns, timeout_sec=bumped_to,
            )
            executed["rerun_timeout"] = [t["slug"] for t in rerun_entries]
        if need_confirm:
            _run_eval_for_entries(
                manifest, args.manifest, need_confirm,
                backend=args.backend, models=None, confirm=True,
                bohrium_credentials=args.bohrium_credentials,
                taskarena_credentials=args.taskarena_credentials,
                concurrency=args.concurrency, max_turns=args.max_turns, timeout_sec=args.timeout_sec,
            )
            executed["confirm"] = [t["slug"] for t in need_confirm]
        if any(executed.values()):
            _diagnose_entries(manifest, args.manifest, targets)
        else:
            manifest["updated_at"] = now_utc()
            write_json_atomic(args.manifest, manifest)
            write_boards(manifest, args.manifest.parent)

    print(json.dumps({
        "ok": True,
        "dry_run": args.dry_run,
        "planned_deterministic": {
            "eval": [t["slug"] for t in need_eval],
            "confirm": [t["slug"] for t in need_confirm],
            "rerun_timeout_or_turns": [{"slug": e["slug"], "action": a} for e, a in need_rerun_timeout],
        },
        "executed_deterministic": executed,
        "frozen_accepted": frozen,
        "agent_work_orders": agent_work_orders,
        "escalated": escalated,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_board(args: argparse.Namespace) -> int:
    manifest = read_json(args.manifest)
    if not manifest:
        raise SystemExit(f"Manifest missing: {args.manifest}")
    md_path, html_path = write_boards(manifest, args.manifest.parent)
    print(json.dumps({"ok": True, "overview_md": str(md_path), "board_html": str(html_path)}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="检查 Docker / Harbor / Bohrium / 本地 TB-Science 106 项准则与记忆库状态")

    p_init = sub.add_parser("init", help="初始化单题 AuTask 自治工作区")
    p_init.add_argument("--workspace", required=True)
    p_init.add_argument("--slug", required=True)
    p_init.add_argument("--subject", required=True)
    p_init.add_argument("--goal", required=True)
    p_init.add_argument("--question-type")
    p_init.add_argument("--source-ref")
    p_init.add_argument("--max-rounds", type=int, default=3)

    p_cs = sub.add_parser("cohort-select", help="构建 N 题批量队列（默认 5 学科 x 12 = 60 题）")
    p_cs.add_argument("--manifest", type=Path, default=DEFAULT_COHORT_MANIFEST)
    p_cs.add_argument("--per-subject", type=int, default=12)
    p_cs.add_argument("--reset", action="store_true")

    p_mem = sub.add_parser("memory", help="跨题失败记忆与防重犯约束库（FM-001 ~ FM-009+）")
    m_sub = p_mem.add_subparsers(dest="mem_cmd", required=True)
    m_sub.add_parser("sync")
    p_mb = m_sub.add_parser("brief")
    p_mb.add_argument("--subject", action="append", default=[])
    p_mc = m_sub.add_parser("check")
    p_mc.add_argument("candidate_dir", type=Path)
    p_mc.add_argument("--subject")
    p_mr = m_sub.add_parser("record")
    p_mr.add_argument("--pattern-id", required=True)
    p_mr.add_argument("--slug", required=True)
    p_mr.add_argument("--observed", required=True)
    p_mr.add_argument("--evidence", required=True)
    p_mr.add_argument("--title")
    p_mr.add_argument("--stage", default="bohrium_above_70")
    p_mr.add_argument("--subject", action="append", default=[])
    p_mr.add_argument("--why-failed")
    p_mr.add_argument("--constraint")
    p_mr.add_argument("--pre-check")

    def add_target_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--manifest", type=Path, default=DEFAULT_COHORT_MANIFEST)
        p.add_argument("--paper-id", action="append", default=[])
        p.add_argument("--subject", dest="subject_filter", action="append", default=[])
        p.add_argument("--limit", type=int)

    p_pkg = sub.add_parser("package", help="静态防重犯 + Harbor 1.4 打包 + 本地 TB-Science 准则审计")
    add_target_args(p_pkg)
    p_pkg.add_argument("--candidate-dir", type=Path)
    p_pkg.add_argument("--slug")
    p_pkg.add_argument("--single-subject", dest="subject")
    p_pkg.add_argument("--question-type")
    p_pkg.add_argument("--solver-image")
    p_pkg.add_argument("--verifier-image")
    p_pkg.add_argument("--verifier-network-mode", default="no-network", choices=["no-network", "public"])

    p_au = sub.add_parser("audit", help="执行本地确定性 TB-Science 106 项准则 + FM-016 + FM-015 回执指纹审计")
    add_target_args(p_au)
    p_au.add_argument("--package-dir", type=Path)
    p_au.add_argument("--candidate-dir", type=Path)
    p_au.add_argument("--single-subject", dest="subject")
    p_au.add_argument("--require-fm015", action="store_true", help="RL 训练库准入模式：FM-015 为 PENDING 时也判阻断失败")

    p_vl = sub.add_parser("verify-local", help="执行本地 Harbor 1.4 验包（支持真实真值预测三档门控：Truth-Ceiling=1.0 / Nop=0.0 / 无泄漏基线达标）")
    add_target_args(p_vl)
    p_vl.add_argument("--package-dir", type=Path)
    p_vl.add_argument("--candidate-dir", type=Path)
    p_vl.add_argument("--evidence-dir", type=Path)

    p_ev = sub.add_parser("eval", help="运行 kimi-code + kimi-k3.1-pro 交互式难度快筛或独立复核（默认交由 TaskArena 平台代跑，零本机 API token）")
    add_target_args(p_ev)
    p_ev.add_argument("--backend", default="taskarena", choices=["taskarena", "local"], help="默认 taskarena（使用平台配额），可选 local（本机 Docker + Bohrium API）")
    p_ev.add_argument("--taskarena-credentials", type=Path, default=DEFAULT_TASKARENA_CREDS)
    p_ev.add_argument("--bohrium-credentials", type=Path, default=DEFAULT_BOHRIUM_CREDS)
    p_ev.add_argument("--model", action="append", default=[])
    p_ev.add_argument("--confirm", action="store_true", help="作为达标后的独立复核运行记录")
    p_ev.add_argument("--concurrency", type=int, default=5)
    p_ev.add_argument("--max-turns", type=int, default=50)
    p_ev.add_argument("--timeout-sec", type=int, default=2700)
    p_ev.add_argument("--no-wait", action="store_true", help="仅提交 TaskArena 评测，不阻塞轮询")

    p_dg = sub.add_parser("diagnose", help="综合本地三档验包、TB-Science 本地准则与 kimi-k3.1-pro 轨迹产出下轮默认调难决策与工单")
    add_target_args(p_dg)

    p_it = sub.add_parser("iterate", help="直接按 diagnose 产出的默认决策推进下一轮（自动复核/重跑/冻结/输出逐级加难工单）")
    add_target_args(p_it)
    p_it.add_argument("--backend", default="taskarena", choices=["taskarena", "local"])
    p_it.add_argument("--taskarena-credentials", type=Path, default=DEFAULT_TASKARENA_CREDS)
    p_it.add_argument("--bohrium-credentials", type=Path, default=DEFAULT_BOHRIUM_CREDS)
    p_it.add_argument("--concurrency", type=int, default=5)
    p_it.add_argument("--max-turns", type=int, default=50)
    p_it.add_argument("--timeout-sec", type=int, default=2700)
    p_it.add_argument("--dry-run", action="store_true", help="仅预览本轮默认将执行的动作与加难工单")

    p_bd = sub.add_parser("board", help="刷新 OVERVIEW.md 与 board.html 状态看板")
    p_bd.add_argument("--manifest", type=Path, default=DEFAULT_COHORT_MANIFEST)

    return ap


def main() -> int:
    args = build_parser().parse_args()
    handlers = {
        "doctor": cmd_doctor,
        "init": cmd_init,
        "cohort-select": cmd_cohort_select,
        "memory": cmd_memory,
        "package": cmd_package,
        "audit": cmd_audit,
        "verify-local": cmd_verify_local,
        "eval": cmd_eval,
        "diagnose": cmd_diagnose,
        "iterate": cmd_iterate,
        "board": cmd_board,
    }
    return handlers[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
