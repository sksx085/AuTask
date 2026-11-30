#!/usr/bin/env python3
"""Idempotent Codex CLI/App plugin, skills, and 10-tool MCP installer for AuTask v0.3.1+."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

AUTASK_ROOT = Path(__file__).resolve().parents[1]
CODEX_HOME = Path.home() / ".codex"
DEFAULT_MARKETPLACE_HOME = Path.home() / ".local" / "share" / "autask" / "codex"
SKILL_NAMES = ("autask", "autask-harden", "autask-calibrate")

COPY_DIRS = (
    ".codex-plugin",
    "autask",
    "commands",
    "hooks",
    "mcp",
    "rules",
    "scripts",
    "skills",
    "templates",
    "tests",
)
COPY_FILES = (
    "plugin.json",
    "mcp.json",
    "README.md",
    "CURSOR.md",
    "state/failure-memory-registry.json",
    "state/FAILURE_HARNESS.md",
)


def _ensure_symlink(src: Path, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_symlink():
        if dst.resolve() == src.resolve():
            return "unchanged"
        dst.unlink()
    elif dst.exists():
        if dst.is_dir():
            shutil.rmtree(dst)
        else:
            dst.unlink()
    dst.symlink_to(src)
    return "linked"


def _sync_local_marketplace(root: Path, mkt_root: Path) -> dict:
    mkt_root = mkt_root.expanduser().resolve()
    plugin_dst = mkt_root / "plugins" / "autask"
    if plugin_dst.exists():
        shutil.rmtree(plugin_dst)
    plugin_dst.mkdir(parents=True, exist_ok=True)

    copied = 0
    for d in COPY_DIRS:
        src_d = root / d
        if not src_d.is_dir():
            continue
        for p in sorted(src_d.rglob("*")):
            if p.is_dir() or "__pycache__" in p.parts or p.suffix == ".pyc" or p.name == ".DS_Store":
                continue
            rel = p.relative_to(root)
            out = plugin_dst / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, out)
            copied += 1

    for f in COPY_FILES:
        src_f = root / f
        if not src_f.is_file():
            continue
        out = plugin_dst / f
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_f, out)
        copied += 1

    mkt_manifest_dir = mkt_root / ".agents" / "plugins"
    mkt_manifest_dir.mkdir(parents=True, exist_ok=True)
    marketplace_json = {
        "name": "autask",
        "interface": {
            "displayName": "AuTask",
        },
        "plugins": [
            {
                "name": "autask",
                "source": {
                    "source": "local",
                    "path": "./plugins/autask",
                },
                "policy": {
                    "installation": "AVAILABLE",
                    "authentication": "ON_INSTALL",
                },
                "category": "Productivity",
            }
        ],
    }
    (mkt_manifest_dir / "marketplace.json").write_text(
        json.dumps(marketplace_json, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"marketplace_dir": str(mkt_root), "files_synced": copied}


def _run_cmd(cmd: list[str], *, check: bool = False) -> dict:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if check and proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr.strip()}")
    return {
        "cmd": cmd,
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }


def _register_codex_mcp(root: Path, codex_bin: str) -> dict:
    # Remove old autask MCP definition if present so env/args stay strictly up to date
    _run_cmd([codex_bin, "mcp", "remove", "autask"], check=False)
    cmd = [
        codex_bin,
        "mcp",
        "add",
        "autask",
        "--env",
        "PYTHONUNBUFFERED=1",
        "--env",
        f"AUTASK_HOME={root.resolve()}",
    ]
    traj_dir = Path(os.environ.get("AUTASK_TRAJECTORY_INDEX_DIR") or (Path.home() / "Desktop" / "out" / "out-887-trajectory-index"))
    if traj_dir.is_dir():
        cmd += ["--env", f"AUTASK_TRAJECTORY_INDEX_DIR={traj_dir.resolve()}"]
    cmd += [
        "--",
        "python3",
        "-B",
        str((root / "mcp" / "autask_mcp_server.py").resolve()),
    ]
    res = _run_cmd(cmd, check=True)
    verify = _run_cmd([codex_bin, "mcp", "get", "autask", "--json"], check=False)
    return {"registered": True, "add_stdout": res["stdout"], "get": verify["stdout"] or verify["stderr"]}


def _register_codex_plugin(mkt_root: Path, codex_bin: str) -> dict:
    # Register or refresh local marketplace, then add/update autask@autask
    mkt_add = _run_cmd([codex_bin, "plugin", "marketplace", "add", str(mkt_root.resolve()), "--json"], check=False)
    # Remove cached version first if already installed so upgraded version/skills refresh cleanly
    _run_cmd([codex_bin, "plugin", "remove", "autask@autask", "--json"], check=False)
    plug_add = _run_cmd([codex_bin, "plugin", "add", "autask@autask", "--json"], check=False)
    return {
        "marketplace_add": {"rc": mkt_add["returncode"], "out": mkt_add["stdout"] or mkt_add["stderr"]},
        "plugin_add": {"rc": plug_add["returncode"], "out": plug_add["stdout"] or plug_add["stderr"]},
    }


def install_codex(root: Path, *, codex_home: Path, mkt_root: Path, codex_bin: str) -> dict:
    skills_status = {}
    for s in SKILL_NAMES:
        src = root / "skills" / s
        if src.is_dir():
            skills_status[s] = _ensure_symlink(src, codex_home / "skills" / s)

    mkt_info = _sync_local_marketplace(root, mkt_root)
    codex_path = shutil.which(codex_bin)
    if not codex_path:
        return {
            "ok": True,
            "codex_cli_found": False,
            "skills": skills_status,
            "marketplace": mkt_info,
            "note": f"'{codex_bin}' not in PATH; skills & local marketplace staged.",
        }

    plugin_res = _register_codex_plugin(mkt_root, codex_path)
    mcp_res = _register_codex_mcp(root, codex_path)
    return {
        "ok": True,
        "codex_cli": codex_path,
        "skills": skills_status,
        "marketplace": mkt_info,
        "plugin": plugin_res,
        "mcp": mcp_res,
    }


def status_codex(root: Path, *, codex_home: Path, mkt_root: Path, codex_bin: str) -> dict:
    codex_path = shutil.which(codex_bin)
    skills = {}
    for s in SKILL_NAMES:
        dst = codex_home / "skills" / s
        skills[s] = dst.is_symlink() and dst.resolve() == (root / "skills" / s).resolve()
    mcp_get = _run_cmd([codex_path, "mcp", "get", "autask", "--json"], check=False) if codex_path else {}
    cache_dir = codex_home / "plugins" / "cache" / "autask" / "autask"
    versions = sorted([p.name for p in cache_dir.iterdir() if p.is_dir()]) if cache_dir.is_dir() else []
    return {
        "autask_root": str(root.resolve()),
        "codex_home": str(codex_home),
        "codex_cli": codex_path,
        "skills_linked": skills,
        "marketplace_exists": (mkt_root / ".agents" / "plugins" / "marketplace.json").is_file(),
        "plugin_cached_versions": versions,
        "mcp_registered": bool(mcp_get and mcp_get.get("returncode") == 0),
        "mcp_config": json.loads(mcp_get["stdout"]) if mcp_get and mcp_get.get("returncode") == 0 and mcp_get.get("stdout") else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AuTask v0.3.1+ Codex plugin, skills, and MCP installer")
    parser.add_argument("--codex-home", type=Path, default=CODEX_HOME)
    parser.add_argument("--marketplace-home", type=Path, default=DEFAULT_MARKETPLACE_HOME)
    parser.add_argument("--codex-bin", default="codex")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args(argv)

    root = AUTASK_ROOT
    if args.status:
        print(json.dumps(status_codex(root, codex_home=args.codex_home, mkt_root=args.marketplace_home, codex_bin=args.codex_bin), ensure_ascii=False, indent=2))
        return 0

    res = install_codex(root, codex_home=args.codex_home, mkt_root=args.marketplace_home, codex_bin=args.codex_bin)
    st = status_codex(root, codex_home=args.codex_home, mkt_root=args.marketplace_home, codex_bin=args.codex_bin)
    print(json.dumps({"install": res, "status": st}, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
