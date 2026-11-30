"""Anti-hack, exact UTC provenance verification, leakage scanning, and Qwen rewrite hook."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit

from .config import LEGACY_PIPELINE_ROOT

FORBIDDEN_ENV_NAME_RE = re.compile(
    r"(?:grading_spec|checker\.py|solve\.py|solve\.sh|independent\.py|source_provenance|decoys|qwen4_max_)",
    re.I,
)
ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

CUTOFF_CLAUSE_REQUIRED_MARKERS = (
    "本题允许联网",
    "禁止查阅本题来源论文的任何版本",
    "请列出作答时实际使用的外部来源",
)


def audit_provenance_file(prov_path: Path) -> dict:
    """Verify source_provenance.json strictly obeys exact earliest-public UTC rules."""
    errors: list[str] = []
    warnings: list[str] = []
    if not prov_path.is_file():
        return {"ok": True, "present": False, "errors": [], "warnings": ["未附带 source_provenance.json"]}
    doc = json.loads(prov_path.read_text(encoding="utf-8"))
    for v in doc.get("versions", []):
        status = v.get("status", "")
        fpa = v.get("first_public_at")
        if fpa is None and status == "pending_public_event_time":
            continue
        url = str(v.get("url") or "")
        ev_url = str(v.get("public_event_url") or "")
        ev_txt = f"{v.get('public_event') or ''} {v.get('note') or ''}"
        if "api.crossref.org" in url or "api.crossref.org" in ev_url or re.search(r"crossref\s+(?:created|license)", ev_txt, re.I):
            errors.append(f"误用 Crossref DOI created/license 作为论文公开时刻: {url or ev_url}")
        if isinstance(fpa, str) and not ISO_UTC_RE.fullmatch(fpa):
            warnings.append(f"时间格式非标准 ISO-8601 UTC: {fpa}")
        u_host = urlsplit(url).hostname or ""
        if isinstance(fpa, str) and fpa.endswith("T00:00:00Z") and "arxiv.org" not in u_host and status != "verified_public_event":
            warnings.append(f"非预印本时间恰为午夜 {fpa} ({url})，请核实是否为 date-only 虚构午夜")
    return {"ok": len(errors) == 0, "present": True, "errors": errors, "warnings": warnings}


def audit_public_environment(pkg_dir: Path) -> dict:
    """Check solver environment/ for symlinks, forbidden files, or leaked answers."""
    env_dir = pkg_dir / "environment"
    errors: list[str] = []
    if not env_dir.is_dir():
        return {"ok": False, "errors": ["缺少 environment/ 目录"]}
    for p in sorted(env_dir.rglob("*")):
        if p.is_symlink():
            errors.append(f"求解环境禁止软链接: {p}")
            continue
        if p.name in (".DS_Store", "__pycache__"):
            continue
        if FORBIDDEN_ENV_NAME_RE.search(p.name):
            errors.append(f"求解环境包含疑似答案/参考解/判分文件: {p.relative_to(pkg_dir)}")
    inst_path = pkg_dir / "instruction.md"
    if inst_path.is_file():
        inst = inst_path.read_text(encoding="utf-8", errors="replace")
        for marker in CUTOFF_CLAUSE_REQUIRED_MARKERS:
            if marker not in inst:
                errors.append(f"instruction.md 缺少统一联网截止条款关键句：{marker}")
    return {"ok": len(errors) == 0, "errors": errors}


def run_qwen_rewrite(candidate_dir: Path, credentials_path: Path) -> dict:
    """Invoke existing qwen4_max_rewrite_hide.py on a scientifically hardened candidate."""
    script = LEGACY_PIPELINE_ROOT / "qwen4_max_rewrite_hide.py"
    if not script.is_file():
        return {"ok": False, "error": f"qwen4_max_rewrite_hide.py missing at {script}"}
    proc = subprocess.run(
        [sys.executable, "-B", str(script), str(candidate_dir), "--credentials", str(credentials_path)],
        capture_output=True,
        text=True,
    )
    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "stdout": proc.stdout.strip()[:1200],
        "stderr": proc.stderr.strip()[:1200],
    }
