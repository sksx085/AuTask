"""TaskArena platform evaluation backend for qwen4-max (saves local API tokens; NO remote TB validator)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from uuid import uuid4

from .config import (
    AutonomyPolicy,
    BOHR_PUBLIC_IMAGE,
    DEFAULT_TASKARENA_API_URL,
    DEFAULT_TASKARENA_CREDS,
    TASKARENA_BIN,
)
from .packager import build_tar_gz, stage_harbor_package
from .state import write_json_atomic

DEFAULT_KIMI_CODE_HARNESS_VERSION_ID = "31215fd3-4641-4e92-a4ad-a0e13b78e0aa"
DEFAULT_KIMI_K31_PRO_MODEL_PK = "1de0a414-c5ea-40f8-a400-825850428c7b"
DEFAULT_KIMI_K31_PRO_PROFILE_VERSION_ID = "7d121af2-3af0-4314-ba31-0163e15d67b7"


class TaskArenaEvalClient:
    """Minimal secret-safe TaskArena client strictly for task import & qwen4-max agent evaluation."""

    def __init__(self, credentials_path: Path = DEFAULT_TASKARENA_CREDS, api_url: str | None = None):
        self.credentials_path = Path(credentials_path).expanduser().resolve()
        if not self.credentials_path.is_file():
            raise FileNotFoundError(f"TaskArena credentials missing: {self.credentials_path}")
        raw = json.loads(self.credentials_path.read_text(encoding="utf-8"))
        api_key = str(raw.get("api_key") or raw.get("token") or "").strip()
        if not api_key:
            raise ValueError(f"TaskArena credentials missing api_key: {self.credentials_path}")
        self.api_url = (api_url or raw.get("api_url") or DEFAULT_TASKARENA_API_URL).strip()
        self._env = dict(os.environ)
        self._env["TASKARENA_API_KEY"] = api_key
        self._env["NO_PROXY"] = "*"
        self._env["no_proxy"] = "*"
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            self._env.pop(k, None)

    def _run(self, *args: str) -> tuple[int, dict | str]:
        proc = subprocess.run(
            [str(TASKARENA_BIN), "--api-url", self.api_url, *args],
            env=self._env,
            capture_output=True,
            text=True,
        )
        out = (proc.stdout or proc.stderr).strip()
        try:
            return proc.returncode, json.loads(out)
        except Exception:
            return proc.returncode, out

    def import_archive(
        self,
        tar_gz: Path,
        *,
        title: str,
        task_id: str | None = None,
        change_note: str | None = None,
    ) -> tuple[int, dict | str]:
        args = ["resource", "task", "import", "--title", title]
        if task_id:
            args.extend(["--task-id", task_id])
        if change_note:
            args.extend(["--change-note", change_note])
        args.append(str(tar_gz))
        return self._run(*args)

    def ensure_eval_profile(
        self,
        *,
        harness: str = "kimi-code",
        model_id: str = "kimi-k3.1-pro",
        max_calls: int = 50,
        timeout_sec: int = 2700,
    ) -> str:
        """Return pinned TaskArena profile_version_id (default: kimi-code v5 + kimi-k3.1-pro)."""
        if harness == "kimi-code" and model_id == "kimi-k3.1-pro" and max_calls == 50 and timeout_sec == 2700:
            return DEFAULT_KIMI_K31_PRO_PROFILE_VERSION_ID
        target_name = f"AuTask · {harness} · {model_id} ({max_calls}t/{timeout_sec}s)"
        rc, ps = self._run("resource", "profile", "list")
        if rc == 0 and isinstance(ps, dict):
            for p in ps.get("items", []):
                if p.get("name") == target_name and p.get("id"):
                    rc_s, show = self._run("resource", "profile", "show", str(p["id"]))
                    if rc_s == 0 and isinstance(show, dict):
                        pvid = show.get("profile_version_id") or (show.get("current_version") or {}).get("id")
                        if pvid:
                            return str(pvid)
        rc_m, ms = self._run("resource", "model", "list", "--all")
        model_pk = DEFAULT_KIMI_K31_PRO_MODEL_PK
        if rc_m == 0 and isinstance(ms, dict):
            for m in ms.get("items", []):
                if m.get("active") and str(m.get("model_id", "")).lower() == model_id.lower():
                    model_pk = str(m["id"])
                    break
        harness_ver = DEFAULT_KIMI_CODE_HARNESS_VERSION_ID
        rc_h, hs = self._run("resource", "harness", "list")
        if rc_h == 0 and isinstance(hs, dict):
            for h in hs.get("items", []):
                if h.get("id") == harness and h.get("default_version_id"):
                    harness_ver = str(h["default_version_id"])
                    break
        payload = {
            "name": target_name,
            "backend": "harbor",
            "harness": harness,
            "harness_version_id": harness_ver,
            "model_pk": model_pk,
            "evaluation_mode": "formal",
            "max_calls": max_calls,
            "agent_timeout_seconds": timeout_sec,
            "verifier_timeout_seconds": 300,
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(payload, tf, ensure_ascii=False, indent=2)
            tpath = tf.name
        try:
            rc_c, created = self._run("resource", "profile", "create", tpath)
        finally:
            os.unlink(tpath)
        if rc_c != 0 or not isinstance(created, dict) or not created.get("profile_version_id"):
            raise RuntimeError(f"Failed to create TaskArena profile {target_name}: {created}")
        return str(created["profile_version_id"])

    def submit_agent_eval(
        self,
        *,
        task_version_id: str,
        profile_version_id: str,
        name: str,
        idempotency_key: str,
        repeats: int = 1,
    ) -> tuple[int, dict | str]:
        return self._run(
            "service", "evaluate", "agent",
            "--task-version", task_version_id,
            "--profile-version", profile_version_id,
            "--name", name,
            "--repeats", str(repeats),
            "--idempotency-key", idempotency_key,
        )

    def record_show(self, run_id: str) -> tuple[int, dict | str]:
        return self._run("record", "show", run_id)


def parse_taskarena_run_record(record: dict, *, slug: str, subject: str, model: str = "qwen4-max") -> dict:
    """Normalize a TaskArena `record show <run_id>` response into AuTask's unified eval result schema."""
    status = str(record.get("status") or "unknown").lower()
    err = record.get("error")
    fail_diag = record.get("failure_diagnosis")
    res = record.get("result") if isinstance(record.get("result"), dict) else {}
    evals = record.get("evaluations") if isinstance(record.get("evaluations"), list) else []

    reward = None
    for cand in (
        res.get("reward"),
        res.get("score"),
        ((res.get("verifier_result") or {}).get("rewards") or {}).get("reward") if isinstance(res.get("verifier_result"), dict) else None,
        record.get("reward"),
        record.get("score"),
    ):
        if isinstance(cand, (int, float)) and not isinstance(cand, bool):
            reward = float(cand)
            break
    if reward is None and evals:
        for ev in evals:
            if isinstance(ev, dict):
                sc = ev.get("score") if ev.get("score") is not None else ev.get("reward")
                if isinstance(sc, (int, float)) and not isinstance(sc, bool):
                    reward = float(sc)
                    break

    points_100 = None
    if reward is not None:
        points_100 = round(reward * 100.0, 4) if reward <= 1.0 else round(reward, 4)
        if reward > 1.0:
            reward = round(reward / 100.0, 6)

    exc = None
    if status in {"failed", "error", "errored", "cancelled", "timed_out", "timeout"}:
        if isinstance(err, dict):
            exc = str(err.get("code") or err.get("type") or err.get("message") or status)
        elif err:
            exc = str(err)
        elif isinstance(fail_diag, dict) and fail_diag.get("code"):
            exc = str(fail_diag["code"])
        else:
            exc = f"TaskArenaRun_{status}"

    breakdown = res.get("breakdown") if isinstance(res.get("breakdown"), dict) else None
    turns = res.get("turns") or res.get("steps") or res.get("n_turns")

    return {
        "backend": "taskarena",
        "run_id": record.get("id"),
        "task_version_id": record.get("task_version_id"),
        "profile_version_id": record.get("profile_version_id"),
        "status": status,
        "slug": slug,
        "subject": subject,
        "model": model,
        "turns": turns,
        "reward": reward,
        "points_100": points_100,
        "pipeline_status": res.get("pipeline_status") or ("ok" if status in {"completed", "finished", "succeeded"} else status),
        "breakdown": breakdown,
        "exception": exc,
    }


def run_taskarena_eval(
    entries: list[dict],
    *,
    workspaces_dir: Path,
    policy: AutonomyPolicy,
    credentials_path: Path = DEFAULT_TASKARENA_CREDS,
    poll_timeout_sec: int = 3600,
    poll_interval_sec: int = 15,
    wait: bool = True,
) -> dict:
    """Import Bohr-compatible archives to TaskArena & run terminus-2 + qwen4-max on TaskArena's platform."""
    client = TaskArenaEvalClient(credentials_path)
    pvid = client.ensure_eval_profile(
        harness=policy.agent,
        model_id=policy.fast_screen_model,
        max_calls=policy.max_turns,
        timeout_sec=policy.trial_timeout_sec,
    )

    submitted: list[dict] = []
    for entry in entries:
        slug = entry["slug"]
        subj = entry["subject"]
        cand_dir = Path(entry["candidate_dir"])
        ws = workspaces_dir / slug
        arena_stage = ws / "arena-eval-pkg" / slug
        arena_tar = ws / "exports" / f"{slug}-taskarena-bohr.tar.gz"
        arena_dir = ws / "arena"
        arena_dir.mkdir(parents=True, exist_ok=True)

        # Stage Bohr-compatible package copy (public BOHR_PUBLIC_IMAGE + public verifier network + workdir="/")
        # Note: dedalus base image has no pre-existing /tests dir; workdir="/" avoids BohrCliError during separate verifier bootstrap.
        stage_harbor_package(
            cand_dir,
            out_pkg_dir=arena_stage,
            audit_dir=ws / "audit-arena",
            slug=slug,
            subject=subj,
            question_type=entry.get("question_type", "inverse-problem"),
            solver_image=BOHR_PUBLIC_IMAGE,
            verifier_image=BOHR_PUBLIC_IMAGE,
            verifier_network_mode="public",
            verifier_workdir="/",
            budget_chars=policy.arena_rule_budget_chars,
        )
        build_tar_gz(arena_stage, arena_tar, slug)

        rc_imp, imp = client.import_archive(
            arena_tar,
            title=f"AuTask · {subj} · {slug}",
            task_id=entry.get("arena_task_id"),
            change_note=f"AuTask Round {entry.get('round', 1)} eval",
        )
        write_json_atomic(arena_dir / "import-eval.json", {"rc": rc_imp, "response": imp})
        if rc_imp != 0 or not isinstance(imp, dict) or not imp.get("version_id"):
            raise RuntimeError(f"TaskArena import failed for {slug}: {imp}")

        entry["arena_task_id"] = imp.get("task_id")
        entry["arena_version_id"] = imp.get("version_id")
        vid = str(imp["version_id"])

        ikey = f"autask-eval-{slug}-{vid[:10]}-{uuid4().hex[:6]}"
        rc_sub, sub = client.submit_agent_eval(
            task_version_id=vid,
            profile_version_id=pvid,
            name=f"AuTask {policy.fast_screen_model} {slug} r{entry.get('round', 1)}",
            idempotency_key=ikey,
        )
        write_json_atomic(arena_dir / "eval-submit.json", {"rc": rc_sub, "response": sub})
        if rc_sub != 0 or not isinstance(sub, dict):
            raise RuntimeError(f"TaskArena eval submit failed for {slug}: {sub}")
        runs = sub.get("runs") or []
        run_id = str(runs[0]["id"]) if runs and isinstance(runs[0], dict) and runs[0].get("id") else str(sub.get("id", ""))
        submitted.append({
            "slug": slug,
            "subject": subj,
            "task_id": entry["arena_task_id"],
            "task_version_id": vid,
            "profile_version_id": pvid,
            "run_id": run_id,
            "execution_warning": imp.get("execution_warning"),
        })

    if not wait:
        return {"ok": True, "backend": "taskarena", "waiting": False, "submitted": submitted, "runs": []}

    terminal = {"completed", "finished", "succeeded", "failed", "error", "errored", "cancelled", "timed_out", "timeout"}
    deadline = time.monotonic() + poll_timeout_sec
    final_records: dict[str, dict] = {}
    while len(final_records) < len(submitted):
        for item in submitted:
            rid = item["run_id"]
            if rid in final_records:
                continue
            rc_r, rec = client.record_show(rid)
            if rc_r == 0 and isinstance(rec, dict):
                st = str(rec.get("status") or "").lower()
                if st in terminal:
                    final_records[rid] = rec
                    write_json_atomic(workspaces_dir / item["slug"] / "arena" / f"run-{rid[:10]}.json", rec)
        if len(final_records) >= len(submitted) or time.monotonic() >= deadline:
            break
        time.sleep(poll_interval_sec)

    parsed_runs: list[dict] = []
    for item in submitted:
        rec = final_records.get(item["run_id"])
        if rec is None:
            rc_r, raw = client.record_show(item["run_id"])
            rec = raw if (rc_r == 0 and isinstance(raw, dict)) else {"id": item["run_id"], "status": "timeout"}
        parsed_runs.append(
            parse_taskarena_run_record(rec, slug=item["slug"], subject=item["subject"], model=policy.fast_screen_model)
        )

    return {
        "ok": all(r.get("exception") is None for r in parsed_runs),
        "backend": "taskarena",
        "profile_version_id": pvid,
        "submitted": submitted,
        "runs": parsed_runs,
    }
