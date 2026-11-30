"""Interactive Agent Difficulty Evaluator (Harbor terminus-2 + Bohrium gateway)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

from .config import AutonomyPolicy, DEFAULT_BOHRIUM_CREDS, HARBOR_BIN
from .state import write_json_atomic


def run_local_terminus_eval(
    pkg_dirs: list[tuple[str, str, Path]],
    *,
    jobs_root: Path,
    policy: AutonomyPolicy,
    models: list[str] | None = None,
    credentials_path: Path = DEFAULT_BOHRIUM_CREDS,
    concurrency: int = 5,
) -> dict:
    """Run isolated local Harbor terminus-2 evaluation (single-model fast screen or confirmation)."""
    if not credentials_path.is_file():
        raise FileNotFoundError(f"Bohrium API credentials missing: {credentials_path}")
    creds = json.loads(credentials_path.read_text(encoding="utf-8"))
    base_url = str(creds["base_url"]).strip()

    env = dict(os.environ)
    env["OPENAI_API_KEY"] = str(creds["api_key"]).strip()
    env["OPENAI_BASE_URL"] = base_url
    env["OPENAI_API_BASE"] = base_url
    existing_np = env.get("NO_PROXY") or env.get("no_proxy") or ""
    np_hosts = [x.strip() for x in existing_np.split(",") if x.strip()]
    for h in ("open.bohrium.com", "127.0.0.1", "localhost"):
        if h not in np_hosts:
            np_hosts.append(h)
    env["NO_PROXY"] = ",".join(np_hosts)
    env["no_proxy"] = env["NO_PROXY"]

    # Warm shared solver Docker layer once to avoid concurrent BuildKit contention
    if pkg_dirs:
        first_env = pkg_dirs[0][2] / "environment"
        if first_env.is_dir():
            subprocess.run(["docker", "build", "-q", str(first_env)], capture_output=True, text=True, check=True)

    run_models = models or [policy.fast_screen_model]
    jobs_root.mkdir(parents=True, exist_ok=True)
    batch_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:6]
    job_name = f"autask-eval-{batch_id}"

    job_cfg = {
        "schema_version": 1,
        "job_name": job_name,
        "jobs_dir": str(jobs_root),
        "n_attempts": 1,
        "n_concurrent_trials": min(concurrency, max(1, len(pkg_dirs) * len(run_models))),
        "quiet": True,
        "environment": {"type": "docker", "force_build": False, "delete": True},
        "verifier": {"override_timeout_sec": 300},
        "agents": [
            {
                "name": policy.agent,
                "model_name": f"openai/{m}",
                "override_timeout_sec": policy.trial_timeout_sec,
                "kwargs": {
                    "api_base": base_url,
                    "model_info": {"max_input_tokens": 131072, "max_output_tokens": 32768},
                    "max_turns": policy.max_turns,
                    "store_all_messages": True,
                },
            }
            for m in run_models
        ],
        "tasks": [{"path": str(p.resolve())} for _, _, p in pkg_dirs],
    }
    cfg_path = jobs_root / f"config-{job_name}.json"
    write_json_atomic(cfg_path, job_cfg)

    log_path = jobs_root / f"{job_name}.log"
    with log_path.open("w", encoding="utf-8") as stream:
        proc = subprocess.run([str(HARBOR_BIN), "run", "-c", str(cfg_path), "-y"], env=env, stdout=stream, stderr=subprocess.STDOUT)

    by_slug = {slug: subj for slug, subj, _ in pkg_dirs}
    runs: list[dict] = []
    for rf in sorted((jobs_root / job_name).glob("*/result.json")):
        d = json.loads(rf.read_text(encoding="utf-8"))
        tname = str(d.get("task_name", ""))
        slug = tname.split("/")[-1] if "/" in tname else tname
        reward = ((d.get("verifier_result") or {}).get("rewards") or {}).get("reward")
        points = round(float(reward) * 100.0, 4) if isinstance(reward, (int, float)) else None
        bpath = rf.parent / "verifier" / "breakdown.json"
        breakdown = json.loads(bpath.read_text(encoding="utf-8")) if bpath.is_file() else None
        traj_path = rf.parent / "agent" / "trajectory.json"
        turns = None
        if traj_path.is_file():
            try:
                tr = json.loads(traj_path.read_text(encoding="utf-8"))
                turns = len(tr.get("steps", tr)) if isinstance(tr, dict) else len(tr)
            except Exception:
                pass
        exc = d.get("exception_info")
        ag_info = d.get("agent_info") or {}
        runs.append({
            "slug": slug,
            "subject": by_slug.get(slug, ""),
            "model": (ag_info.get("model_info") or {}).get("name") if isinstance(ag_info.get("model_info"), dict) else run_models[0],
            "trial_dir": str(rf.parent),
            "turns": turns,
            "reward": reward,
            "points_100": points,
            "pipeline_status": breakdown.get("pipeline_status") if isinstance(breakdown, dict) else None,
            "breakdown": breakdown,
            "exception": exc.get("exception_type") if isinstance(exc, dict) else exc,
        })

    summary = {
        "ok": proc.returncode == 0,
        "job_name": job_name,
        "exit_code": proc.returncode,
        "log_path": str(log_path),
        "runs": runs,
    }
    write_json_atomic(jobs_root / f"summary-{job_name}.json", summary)
    return summary
