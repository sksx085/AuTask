"""Cohort builder & batch manifest management (5 subjects x N tasks, e.g. 60 or 887)."""
from __future__ import annotations

from collections import defaultdict
import json
from pathlib import Path
import re
import tomllib

from .config import (
    LEGACY_PILOT_SUPPORT,
    LEGACY_PIPELINE_ROOT,
    LEGACY_RELEASE_INVENTORY,
    LEGACY_RELEASE_SCREENING,
    SUBJECT_ORDER,
    load_subject_routes,
)
from .memory import check_candidate
from .state import now_utc, read_json, write_json_atomic


def discover_existing_candidates(inv_by_pid: dict[str, dict], archive_pids: set[str]) -> dict[str, dict]:
    best: dict[str, tuple[tuple[int, int, str], Path]] = {}
    runs_dir = LEGACY_PIPELINE_ROOT / "runs"
    if not runs_dir.is_dir():
        return {}
    for toml_path in sorted(runs_dir.rglob("task.toml")):
        cand = toml_path.parent
        rel_str = cand.relative_to(LEGACY_PIPELINE_ROOT).as_posix()
        if "/source/" in f"/{rel_str}/" or "/drafts/" in f"/{rel_str}/" or rel_str.startswith("runs/simple-60/"):
            continue
        if not (
            (cand / "instruction.md").is_file()
            and (cand / "tests" / "test.sh").is_file()
            and (cand / "solution" / "solve.sh").is_file()
        ):
            continue
        pid = None
        vnum = 1
        if cand.parent.name.startswith("paper-") and re.fullmatch(r"v\d+", cand.name):
            pid = cand.parent.name.removeprefix("paper-")
            vnum = int(cand.name.removeprefix("v"))
        elif "@" in cand.name:
            maybe = cand.name.split("@", 1)[0]
            if maybe.isdigit():
                pid = maybe
        if not pid or pid not in inv_by_pid or pid in archive_pids:
            continue
        tier = 2 if any(k in rel_str for k in ("wave-0", "887-pilot", "math-canary")) else 1
        rank = (tier, vnum, rel_str)
        if pid not in best or rank > best[pid][0]:
            best[pid] = (rank, cand)

    audited: dict[str, dict] = {}
    for pid, (_, cand) in sorted(best.items()):
        subj = inv_by_pid[pid]["subject"]
        res = check_candidate(cand, subject=subj)
        try:
            tm = tomllib.loads((cand / "task.toml").read_text(encoding="utf-8"))
        except Exception:
            tm = {}
        meta = tm.get("metadata") or {}
        has_exact_cutoff = bool(str(meta.get("paper_cutoff_utc") or "").strip()) and meta.get("cutoff_granularity") == "exact"
        audited[pid] = {
            "candidate_dir": str(cand),
            "candidate_rel": cand.relative_to(LEGACY_PIPELINE_ROOT).as_posix(),
            "harness_passed": bool(res.get("passed")) and has_exact_cutoff,
            "has_exact_cutoff": has_exact_cutoff,
            "violations": res.get("violations", []),
            "warnings": res.get("warnings", []),
        }
    return audited


def build_cohort_manifest(
    manifest_path: Path,
    *,
    per_subject: int = 12,
    reset: bool = False,
) -> dict:
    inv = json.loads(LEGACY_RELEASE_INVENTORY.read_text(encoding="utf-8"))
    rs = json.loads(LEGACY_RELEASE_SCREENING.read_text(encoding="utf-8"))
    routes = load_subject_routes()

    inv_by_pid: dict[str, dict] = {}
    for t in inv["tasks"]:
        pid = str(t["paper_id"])
        if pid not in inv_by_pid:
            inv_by_pid[pid] = t

    ready_pids: dict[str, dict] = {}
    archive_pids: set[str] = set()
    for r in rs.get("records", []):
        pid = str(r.get("paper_id"))
        st = r.get("dispatch_status")
        if st == "archive_only":
            archive_pids.add(pid)
        elif st == "revision_ready" and pid not in ready_pids:
            ready_pids[pid] = r

    if LEGACY_PILOT_SUPPORT.is_dir():
        for p in sorted(LEGACY_PILOT_SUPPORT.rglob("review-paper-*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            pid = str(d.get("paper_id"))
            st = d.get("dispatch_status") or d.get("decision")
            if st == "revision_ready" and pid not in archive_pids and pid not in ready_pids:
                ready_pids[pid] = d

    candidates = discover_existing_candidates(inv_by_pid, archive_pids)
    prev_by_slug: dict[str, dict] = {}
    if manifest_path.is_file() and not reset:
        old = read_json(manifest_path, {})
        for item in old.get("tasks", []):
            prev_by_slug[item["slug"]] = item

    selected: list[dict] = []
    idx = 1
    for subj in SUBJECT_ORDER:
        subj_items = [
            t for pid, t in sorted(inv_by_pid.items(), key=lambda kv: (kv[1]["cluster"], kv[0]))
            if t["subject"] == subj and pid not in archive_pids
        ]

        def rank_item(item: dict) -> tuple:
            pid = str(item["paper_id"])
            c = candidates.get(pid)
            clean = bool(c and c["harness_passed"])
            is_ready = pid in ready_pids
            if clean and is_ready:
                tier = 0
            elif clean:
                tier = 1
            elif is_ready and c:
                tier = 2
            elif is_ready:
                tier = 3
            elif item.get("has_dockerfile") and item.get("has_verifier_entry"):
                tier = 4
            else:
                tier = 5
            return (tier, item["cluster"], pid)

        ranked = sorted(subj_items, key=rank_item)
        chosen: list[dict] = []
        used_clusters: set[int] = set()
        for it in ranked:
            if len(chosen) >= per_subject:
                break
            if it["cluster"] in used_clusters:
                continue
            chosen.append(it)
            used_clusters.add(it["cluster"])
        chosen_pids = {str(x["paper_id"]) for x in chosen}
        for it in ranked:
            if len(chosen) >= per_subject:
                break
            if str(it["paper_id"]) not in chosen_pids:
                chosen.append(it)
                chosen_pids.add(str(it["paper_id"]))

        route = routes[subj]
        for it in chosen:
            pid = str(it["paper_id"])
            slug = f"paper-{pid}"
            c = candidates.get(pid)
            prev = prev_by_slug.get(slug, {})
            if c and c["harness_passed"]:
                h_status = "hardened_candidate_ready"
            elif c:
                h_status = "candidate_needs_hardening"
            else:
                h_status = "needs_skill_hardening"

            selected.append({
                "index": idx,
                "subject": subj,
                "slug": slug,
                "paper_id": pid,
                "sample_key": it["sample_key"],
                "cluster": it["cluster"],
                "release_archive": it["release_archive"],
                "member": it["member"],
                "source_title": it.get("title", ""),
                "authoring_skill": route["skill_name"],
                "question_type": route["default_question_type"],
                "hardening_status": h_status,
                "candidate_dir": prev.get("candidate_dir") or (c["candidate_dir"] if c else None),
                "candidate_rel": prev.get("candidate_rel") or (c["candidate_rel"] if c else None),
                "round": prev.get("round", 1),
                "package_dir": prev.get("package_dir"),
                "taskarena_tar_gz": prev.get("taskarena_tar_gz"),
                "local_verified": prev.get("local_verified", False),
                "arena_task_id": prev.get("arena_task_id"),
                "arena_version_id": prev.get("arena_version_id"),
                "arena_rules_status": prev.get("arena_rules_status", "pending"),
                "arena_rules_blocking": prev.get("arena_rules_blocking"),
                "eval_score_100": prev.get("eval_score_100"),
                "eval_confirm_score_100": prev.get("eval_confirm_score_100"),
                "decision": prev.get("decision", "PENDING"),
                "history": prev.get("history", []),
            })
            idx += 1

    manifest = {
        "schema_version": "autask-cohort-v1",
        "updated_at": now_utc(),
        "per_subject": per_subject,
        "total_tasks": len(selected),
        "tasks": selected,
    }
    write_json_atomic(manifest_path, manifest)
    return manifest
