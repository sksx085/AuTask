"""Local Harbor 1.4 verification gate (v0.3): supports both exact-oracle and three-tier real-truth-prediction gating."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import tomllib
from uuid import uuid4

from .config import HARBOR_BIN, is_real_truth_mode
from .fm015 import compute_fm015_receipt
from .state import now_utc, tree_digest, write_json_atomic


def _read_truth_gate_config(pkg_dir: Path, expected_oracle: float) -> dict:
    """Extract truth_mode and reference reward bounds from packaged task.toml."""
    toml_path = pkg_dir / "task.toml"
    meta: dict = {}
    artifacts: list[str] = ["/app/outputs/answers.json"]
    if toml_path.is_file():
        try:
            tm = tomllib.loads(toml_path.read_text(encoding="utf-8"))
            meta = tm.get("metadata") or {}
            if isinstance(tm.get("artifacts"), list) and tm["artifacts"]:
                artifacts = [str(a) for a in tm["artifacts"]]
        except Exception:
            pass
    truth_mode = str(meta.get("truth_mode") or "synthetic_exact").strip()
    real_truth = is_real_truth_mode(truth_mode) or (
        truth_mode == "theoretical_sota_bound"
        and meta.get("reference_max_reward") is not None
        and float(meta.get("reference_max_reward")) < 1.0 - 1e-6
    )
    ref_min = float(meta.get("reference_min_reward", 0.22 if real_truth else expected_oracle))
    ref_max = float(meta.get("reference_max_reward", 0.38 if real_truth else expected_oracle))
    naive_max = float(meta.get("naive_max_reward", 0.15))
    min_gap = float(meta.get("reference_min_gap_over_naive", 0.10 if real_truth else 0.0))
    return {
        "truth_mode": truth_mode,
        "real_truth": real_truth,
        "ref_min": ref_min,
        "ref_max": ref_max,
        "naive_max": naive_max,
        "min_gap": min_gap,
        "primary_artifact": artifacts[0],
    }


def evaluate_submission_in_verifier(
    pkg_dir: Path,
    submission_file: Path,
    *,
    artifact_container_path: str = "/app/outputs/answers.json",
    verifier_image_id: str | None = None,
    work_parent: Path | None = None,
) -> dict:
    """Score a candidate submission file directly inside the isolated verifier Docker image (network=none)."""
    pkg_dir = Path(pkg_dir).resolve()
    submission_file = Path(submission_file).resolve()
    if not submission_file.is_file():
        return {"ok": False, "reward": None, "error": f"submission file missing: {submission_file}"}

    img_id = verifier_image_id
    if not img_id:
        p_build = subprocess.run(
            ["docker", "build", "-q", str(pkg_dir / "tests")],
            capture_output=True, text=True,
        )
        if p_build.returncode != 0:
            return {"ok": False, "reward": None, "error": (p_build.stderr or p_build.stdout)[:400]}
        img_id = p_build.stdout.strip()

    tmp_base = Path(work_parent).resolve() if work_parent else pkg_dir.parent
    tmp_base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".autask-verif-", dir=str(tmp_base)) as td:
        td_path = Path(td).resolve()
        out_dir = td_path / "outputs"
        logs_dir = td_path / "logs"
        out_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)
        art_name = Path(artifact_container_path).name
        shutil.copy2(submission_file, out_dir / art_name)

        parent_in_container = str(Path(artifact_container_path).parent)
        cmd = [
            "docker", "run", "--rm", "--network", "none",
            "-v", f"{out_dir}:{parent_in_container}:ro",
            "-v", f"{logs_dir}:/logs/verifier",
            img_id,
            "bash", "/tests/test.sh",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        reward = None
        breakdown = None
        r_txt = logs_dir / "reward.txt"
        r_json = logs_dir / "reward.json"
        b_json = logs_dir / "breakdown.json"
        if r_txt.is_file():
            try:
                reward = float(r_txt.read_text(encoding="utf-8").strip())
            except Exception:
                reward = None
        elif r_json.is_file():
            try:
                reward = float(json.loads(r_json.read_text(encoding="utf-8")).get("reward"))
            except Exception:
                reward = None
        if b_json.is_file():
            try:
                breakdown = json.loads(b_json.read_text(encoding="utf-8"))
            except Exception:
                breakdown = None
        return {
            "ok": proc.returncode == 0 and reward is not None,
            "exit_code": proc.returncode,
            "reward": reward,
            "breakdown": breakdown,
            "stderr": (proc.stderr or "")[:400],
        }


def _find_aux_submission(names: tuple[str, ...], *, pkg_dir: Path, cand_dir: Path | None) -> Path | None:
    search_dirs = [pkg_dir / "tests"]
    if cand_dir is not None:
        search_dirs.extend([cand_dir / "verification", cand_dir / "tests"])
    for d in search_dirs:
        if not d.is_dir():
            continue
        for name in names:
            p = d / name
            if p.is_file():
                return p
    return None


def verify_local_package(
    pkg_dir: Path,
    *,
    evidence_dir: Path,
    cand_dir: Path | None = None,
    expected_oracle: float = 1.0,
) -> dict:
    """Run local Harbor 1.4 gate.

    - Legacy exact modes (`synthetic_exact`, `theoretical_sota_bound`):
        lint == 0, Oracle == expected_oracle (1.0), Nop == 0.0, SSH == OK.
    - Real-truth prediction modes (`empirical_ood`, `review_meta_ood`, `high_fidelity_surrogate_ood`):
        Three-tier gate:
          1) Truth-Ceiling check (`truth_ceiling.json` -> verifier == 1.0, proving checker ceiling is bug-free);
          2) Anti-gaming floor (`Nop == 0.0`, plus optional `naive_submission.json <= naive_max_reward`);
          3) Leak-free Reference Baseline (`solution/solve.sh` trained ONLY on public train split -> reward in `[ref_min, ref_max]`).
    """
    pkg_dir = Path(pkg_dir).resolve()
    cand_resolved = Path(cand_dir).resolve() if cand_dir else None
    evidence_dir = Path(evidence_dir).resolve()
    evidence_dir.mkdir(parents=True, exist_ok=True)
    before_digest = tree_digest(pkg_dir)
    gate_cfg = _read_truth_gate_config(pkg_dir, expected_oracle)

    # 1. Native harbor lint --json
    lint_proc = subprocess.run([str(HARBOR_BIN), "lint", "--json", str(pkg_dir)], capture_output=True, text=True)
    lint_findings = []
    try:
        lint_findings = json.loads(lint_proc.stdout)
    except Exception:
        lint_findings = [{"rule": "lint_parse_error", "message": (lint_proc.stderr or lint_proc.stdout)[:300]}]
    lint_passed = lint_proc.returncode == 0 and len(lint_findings) == 0

    # 2. Oracle (reference baseline) and Nop runs in isolated separate verifier containers
    runs: dict[str, dict] = {}
    jobs_dir = evidence_dir / "jobs"
    for agent in ("oracle", "nop"):
        job_name = f"{agent}-{uuid4().hex[:10]}"
        t0 = time.monotonic()
        cmd = [str(HARBOR_BIN), "run", "-p", str(pkg_dir), "-a", agent, "--jobs-dir", str(jobs_dir), "--job-name", job_name]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        (evidence_dir / f"{agent}.log").write_text(proc.stdout + "\n" + proc.stderr, encoding="utf-8")
        reward = None
        exc_info = None
        for rf in sorted((jobs_dir / job_name).glob("*/result.json")):
            d = json.loads(rf.read_text(encoding="utf-8"))
            if "verifier_result" in d or "trial_name" in d:
                reward = ((d.get("verifier_result") or {}).get("rewards") or {}).get("reward")
                exc_info = d.get("exception_info")
                break
        runs[agent] = {
            "job_name": job_name,
            "exit_code": proc.returncode,
            "duration_sec": round(time.monotonic() - t0, 2),
            "reward": reward,
            "exception": exc_info,
        }

    # 3. Three-tier truth-ceiling & optional naive baseline checks (for real-truth prediction modes, or if files exist)
    truth_ceiling_file = _find_aux_submission(
        ("truth_ceiling.json", "ground_truth_submission.json"),
        pkg_dir=pkg_dir,
        cand_dir=cand_resolved,
    )
    naive_sub_file = _find_aux_submission(
        ("naive_submission.json", "naive_baseline_submission.json"),
        pkg_dir=pkg_dir,
        cand_dir=cand_resolved,
    )
    verifier_img_id = None
    truth_ceiling_run: dict | None = None
    naive_run: dict | None = None
    if truth_ceiling_file or naive_sub_file:
        p_vb = subprocess.run(["docker", "build", "-q", str(pkg_dir / "tests")], capture_output=True, text=True)
        if p_vb.returncode == 0:
            verifier_img_id = p_vb.stdout.strip()
        if truth_ceiling_file:
            truth_ceiling_run = evaluate_submission_in_verifier(
                pkg_dir, truth_ceiling_file,
                artifact_container_path=gate_cfg["primary_artifact"],
                verifier_image_id=verifier_img_id,
                work_parent=evidence_dir,
            )
            truth_ceiling_run["source_file"] = str(truth_ceiling_file)
            runs["truth_ceiling"] = truth_ceiling_run
        if naive_sub_file:
            naive_run = evaluate_submission_in_verifier(
                pkg_dir, naive_sub_file,
                artifact_container_path=gate_cfg["primary_artifact"],
                verifier_image_id=verifier_img_id,
                work_parent=evidence_dir,
            )
            naive_run["source_file"] = str(naive_sub_file)
            runs["naive_baseline"] = naive_run

    # 4. Verify openssh-client in built solver image
    ssh_ok = False
    ssh_output = ""
    solver_img_id = None
    try:
        solver_img_id = subprocess.run(["docker", "build", "-q", str(pkg_dir / "environment")], capture_output=True, text=True, check=True).stdout.strip()
        p_ssh = subprocess.run(["docker", "run", "--rm", solver_img_id, "sh", "-c", "command -v ssh && ssh -V"], capture_output=True, text=True, check=True)
        ssh_output = (p_ssh.stdout + p_ssh.stderr).strip()
        ssh_ok = True
    except Exception as exc:
        ssh_output = str(exc)

    after_digest = tree_digest(pkg_dir)

    o_rew = runs["oracle"]["reward"]
    naive_rew = naive_run.get("reward") if isinstance(naive_run, dict) else None

    # 5. Compute FM-015 RL Learnable-Gradient 5-Lock receipt (persisted to verification/receipts/fm015.json & evidence/fm015.json)
    fm015_receipt = compute_fm015_receipt(
        pkg_dir,
        cand_dir=cand_resolved,
        ref_reward=float(o_rew) if o_rew is not None else None,
        naive_reward=float(naive_rew) if naive_rew is not None else None,
        solver_image_id=solver_img_id,
        write_to_cand=True,
    )
    write_json_atomic(evidence_dir / "fm015.json", fm015_receipt)
    o_base = runs["oracle"]["exit_code"] == 0 and runs["oracle"]["exception"] is None and o_rew is not None
    if gate_cfg["real_truth"]:
        # Leak-free reference baseline on real held-out OOD truth must land in [ref_min, ref_max]
        oracle_ok = bool(o_base and (gate_cfg["ref_min"] - 1e-6 <= float(o_rew) <= gate_cfg["ref_max"] + 1e-6))
        truth_ceiling_ok = bool(
            truth_ceiling_run is not None
            and truth_ceiling_run.get("ok")
            and truth_ceiling_run.get("reward") is not None
            and abs(float(truth_ceiling_run["reward"]) - 1.0) <= 1e-6
        )
    else:
        oracle_ok = bool(o_base and abs(float(o_rew) - float(expected_oracle)) <= 1e-6)
        truth_ceiling_ok = True if truth_ceiling_run is None else bool(
            truth_ceiling_run.get("ok") and abs(float(truth_ceiling_run.get("reward") or 0.0) - 1.0) <= 1e-6
        )

    naive_ok = True if naive_run is None else bool(
        naive_run.get("ok")
        and naive_run.get("reward") is not None
        and float(naive_run["reward"]) <= gate_cfg["naive_max"] + 1e-6
    )
    if gate_cfg["real_truth"] and naive_run is not None and naive_run.get("reward") is not None and o_rew is not None:
        ref_gap_ok = (float(o_rew) - float(naive_run["reward"])) >= gate_cfg["min_gap"] - 1e-6
    else:
        ref_gap_ok = True
    nop_ok = bool(
        runs["nop"]["exit_code"] == 0
        and runs["nop"]["exception"] is None
        and runs["nop"]["reward"] is not None
        and abs(float(runs["nop"]["reward"])) <= 1e-6
    )

    passed = bool(lint_passed and oracle_ok and truth_ceiling_ok and naive_ok and ref_gap_ok and nop_ok and ssh_ok and before_digest == after_digest)

    receipt = {
        "schema_version": "autask-local-receipt-v2",
        "verified_at": now_utc(),
        "package_dir": str(pkg_dir),
        "package_digest": after_digest,
        "truth_mode": gate_cfg["truth_mode"],
        "real_truth_gate": gate_cfg["real_truth"],
        "reference_reward_band": [gate_cfg["ref_min"], gate_cfg["ref_max"]],
        "reference_min_gap_over_naive": gate_cfg["min_gap"],
        "passed": passed,
        "lint_passed": lint_passed,
        "lint_findings": lint_findings,
        "oracle_ok": oracle_ok,
        "truth_ceiling_ok": truth_ceiling_ok,
        "naive_ok": naive_ok,
        "ref_gap_ok": ref_gap_ok,
        "nop_ok": nop_ok,
        "ssh_ok": ssh_ok,
        "ssh_output": ssh_output,
        "fm015_status": fm015_receipt.get("overall_status"),
        "fm015": fm015_receipt,
        "runs": runs,
    }
    write_json_atomic(evidence_dir / "local-receipt.json", receipt)
    return receipt
