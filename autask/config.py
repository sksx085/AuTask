"""Centralized configuration, tool paths, and autonomy policy for AuTask."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

AUTASK_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = AUTASK_ROOT / "templates"
DEFAULT_DATA_DIR = AUTASK_ROOT / "state"
DEFAULT_WORKSPACES_DIR = AUTASK_ROOT / "workspaces"
DEFAULT_MEMORY_JSON = DEFAULT_DATA_DIR / "failure-memory-registry.json"
DEFAULT_MEMORY_MD = DEFAULT_DATA_DIR / "FAILURE_HARNESS.md"

import os
import shutil

# Optional external pipeline & seed assets (override via AUTASK_PIPELINE_ROOT)
LEGACY_PIPELINE_ROOT = Path(os.environ.get("AUTASK_PIPELINE_ROOT") or (AUTASK_ROOT / "pipeline"))
LEGACY_FAILURE_REGISTRY = LEGACY_PIPELINE_ROOT / "failure-memory-registry.json"
LEGACY_RELEASE_INVENTORY = LEGACY_PIPELINE_ROOT / "release-inventory.json"
LEGACY_RELEASE_SCREENING = LEGACY_PIPELINE_ROOT / "release-screening.json"
LEGACY_PILOT_SUPPORT = LEGACY_PIPELINE_ROOT / "runs" / "pilot-60-support"

# External CLIs & credentials (resolved dynamically via PATH / env; never embed secret values)
HARBOR_BIN = Path(os.environ.get("HARBOR_BIN") or shutil.which("harbor") or (Path.home() / ".local" / "bin" / "harbor"))
TASKARENA_BIN = Path(os.environ.get("TASKARENA_BIN") or shutil.which("taskarena") or (Path.home() / ".local" / "bin" / "taskarena"))
BOHR_BIN = Path(os.environ.get("BOHR_BIN") or shutil.which("bohr") or "/usr/local/bin/bohr")
DEFAULT_TASKARENA_CREDS = Path(os.environ.get("TASKARENA_CREDS") or (Path.home() / ".config" / "taskarena" / "credentials.json"))
DEFAULT_TASKARENA_API_URL = os.environ.get("AUTASK_TASKARENA_API_URL", "https://taskarena.example.com/api/v1")
DEFAULT_BOHRIUM_CREDS = Path(os.environ.get("AUTASK_BOHRIUM_CREDS") or (Path.home() / ".config" / "autask" / "model-gateway.json"))

PINNED_PYTHON_IMAGE = (
    "python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c"
)
BOHR_PUBLIC_IMAGE = (
    "registry.dp.tech/davinci/dedalus:20260730032010@sha256:7f2ff11247b0f409e2421139d232025567105ec322c6dd4106c9b058d5ef9880"
)

SUBJECT_ORDER = ("数学", "流体力学", "材料学", "生物学", "环境科学")

# AuTask v0.3 External-Truth Prediction Primary Paradigm (for all 887 `out` tasks)
REAL_TRUTH_MODES = (
    "empirical_ood",               # Track 1: 原论文实测表/SI/公开库真实数据 -> 真 OOD 留出真值预测
    "review_meta_ood",             # Track 2: 综述引文一手实验汇编 -> 跨研究/跨体系 Leave-One-Study-Out 预测
    "high_fidelity_surrogate_ood", # Track 3: 真实风洞/实验基准或昂贵离线 DNS/DFT/3D-FEM 算例真值外推
)
EXACT_TRUTH_MODES = (
    "theoretical_sota_bound",      # Track 4: 纯数学/硬构造/真实文献 SOTA 或数学对偶上界（严禁 30s 脚本定标）
    "synthetic_exact",             # Legacy: 兼容旧版合成精确闭式题（新题/加难严禁优先选用）
)
ALL_TRUTH_MODES = REAL_TRUTH_MODES + EXACT_TRUTH_MODES
PAPER_TYPES = ("empirical", "review", "simulation", "theoretical")


def is_real_truth_mode(truth_mode: str | None) -> bool:
    return str(truth_mode or "").strip() in REAL_TRUTH_MODES


def load_subject_routes() -> dict[str, dict]:
    path = TEMPLATES_DIR / "subject-routes.json"
    return json.loads(path.read_text(encoding="utf-8"))["subjects"]


def load_question_types() -> list[dict]:
    path = TEMPLATES_DIR / "question-types.json"
    return json.loads(path.read_text(encoding="utf-8"))["types"]


@dataclass(frozen=True)
class AutonomyPolicy:
    """User-approved default autonomous calibration policy (v0.3 real-truth prediction primary)."""
    mode: str = "full"
    default_truth_mode: str = "empirical_ood"
    target_score_min: float = 15.0
    target_score_max: float = 65.0
    hard_ceiling: float = 70.0
    reference_min_reward: float = 0.22
    reference_max_reward: float = 0.38
    naive_max_reward: float = 0.15
    reference_min_gap_over_naive: float = 0.10
    truth_ceiling_expected: float = 1.0
    max_auto_rounds: int = 3
    fast_screen_model: str = "kimi-k3.1-pro"
    confirm_models: tuple[str, ...] = ("kimi-k3.1-pro",)
    eval_backend: str = "taskarena"
    agent: str = "kimi-code"
    max_turns: int = 50
    trial_timeout_sec: int = 2700
    arena_rule_budget_chars: int = 95000

    def to_dict(self) -> dict:
        d = asdict(self)
        d["confirm_models"] = list(self.confirm_models)
        return d

    @classmethod
    def from_dict(cls, data: dict | None) -> "AutonomyPolicy":
        if not data:
            return cls()
        merged = cls().to_dict()
        merged.update({k: v for k, v in data.items() if k in merged})
        merged["confirm_models"] = tuple(merged["confirm_models"])
        return cls(**merged)
