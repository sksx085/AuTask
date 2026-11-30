"""Atomic JSON state persistence, POSIX file locking, and immutable task versioning."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from .config import AutonomyPolicy


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_digest(root: Path) -> str:
    files: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if "__pycache__" in p.parts or p.suffix == ".pyc" or p.name == ".DS_Store":
            continue
        if p.is_symlink():
            raise ValueError(f"Symlinks are forbidden inside task tree: {p}")
        if p.is_file():
            files[p.relative_to(root).as_posix()] = sha256_file(p)
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode("utf-8")).hexdigest()


@contextmanager
def file_lock(path: Path):
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


class TaskStateStore:
    """Manages immutable per-task version rounds (v1 -> v2 -> ...) in an AuTask workspace."""

    def __init__(self, workspace_dir: Path):
        self.workspace_dir = Path(workspace_dir).expanduser().resolve()
        self.state_file = self.workspace_dir / "autask-state.json"

    def init_task(
        self,
        *,
        slug: str,
        subject: str,
        question_type: str,
        goal: str,
        source_ref: str | None = None,
        policy: AutonomyPolicy | None = None,
    ) -> dict:
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        with file_lock(self.state_file):
            if self.state_file.is_file():
                return read_json(self.state_file)
            state = {
                "schema_version": "autask-state-v1",
                "slug": slug,
                "subject": subject,
                "question_type": question_type,
                "goal": goal,
                "source_ref": source_ref,
                "policy": (policy or AutonomyPolicy()).to_dict(),
                "created_at": now_utc(),
                "updated_at": now_utc(),
                "stage": "S0_INTAKE",
                "current_round": 1,
                "status": "active",
                "rounds": [],
            }
            write_json_atomic(self.state_file, state)
            return state

    def load(self) -> dict:
        if not self.state_file.is_file():
            raise FileNotFoundError(f"AuTask state file missing: {self.state_file}")
        return read_json(self.state_file)

    def append_round_event(self, round_num: int, event: dict) -> dict:
        with file_lock(self.state_file):
            state = self.load()
            rounds: list[dict] = state.setdefault("rounds", [])
            rec = next((r for r in rounds if r.get("round") == round_num), None)
            if rec is None:
                rec = {"round": round_num, "started_at": now_utc(), "events": []}
                rounds.append(rec)
            rec["events"].append({**event, "at": now_utc()})
            if "stage" in event:
                state["stage"] = event["stage"]
            if "decision" in event:
                rec["decision"] = event["decision"]
                if event["decision"] == "ACCEPT":
                    state["status"] = "accepted"
                elif event["decision"] == "ESCALATE":
                    state["status"] = "escalated"
                elif event["decision"] in {"HARDEN_DE_WHITEBOX", "SOFTEN_OR_CLARIFY"}:
                    state["current_round"] = max(int(state.get("current_round", 1)), round_num + 1)
            state["updated_at"] = now_utc()
            write_json_atomic(self.state_file, state)
            return state
