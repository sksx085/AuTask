#!/usr/bin/env python3
"""Idempotent Cursor plugin installer, auditor, uninstaller, and portable exporter for AuTask v0.3+."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile

AUTASK_ROOT = Path(__file__).resolve().parents[1]
CURSOR_HOME = Path.home() / ".cursor"

SKILL_NAMES = ("autask", "autask-harden", "autask-calibrate")
RULE_FILES = ("autask-core.mdc", "autask-harbor-package.mdc", "autask-math-cpp-gate.mdc")
COMMAND_FILES = (
    "autask-author.md",
    "autask-verify.md",
    "autask-eval.md",
    "autask-calibrate.md",
    "autask-batch.md",
)

EXPORT_INCLUDE_DIRS = (
    ".cursor-plugin",
    ".codex-plugin",
    "assets",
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
EXPORT_INCLUDE_FILES = (
    "plugin.json",
    "mcp.json",
    "README.md",
    "CURSOR.md",
    "DESIGN_AND_METHODOLOGY.md",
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


def _copy_file(src: Path, dst: Path, mode: int = 0o644) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    data = src.read_bytes()
    if dst.is_file() and not dst.is_symlink() and dst.read_bytes() == data:
        os.chmod(dst, mode)
        return "unchanged"
    if dst.is_symlink():
        dst.unlink()
    dst.write_bytes(data)
    os.chmod(dst, mode)
    return "written"


def _mcp_server_entry(root: Path) -> dict:
    return {
        "type": "stdio",
        "command": "python3",
        "args": ["-B", str((root / "mcp" / "autask_mcp_server.py").resolve())],
        "env": {
            "PYTHONUNBUFFERED": "1",
            "AUTASK_HOME": str(root.resolve()),
        },
    }


def _merge_mcp_json(mcp_path: Path, root: Path) -> str:
    mcp_path.parent.mkdir(parents=True, exist_ok=True)
    doc: dict = {}
    if mcp_path.is_file():
        try:
            doc = json.loads(mcp_path.read_text(encoding="utf-8"))
        except Exception:
            doc = {}
    if not isinstance(doc, dict):
        doc = {}
    servers = doc.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}
        doc["mcpServers"] = servers
    desired = _mcp_server_entry(root)
    if servers.get("autask") == desired:
        return "unchanged"
    servers["autask"] = desired
    tmp = mcp_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, mcp_path)
    return "merged"


def _remove_mcp_entry(mcp_path: Path) -> str:
    if not mcp_path.is_file():
        return "absent"
    try:
        doc = json.loads(mcp_path.read_text(encoding="utf-8"))
    except Exception:
        return "invalid_json"
    servers = doc.get("mcpServers") if isinstance(doc, dict) else None
    if isinstance(servers, dict) and "autask" in servers:
        del servers["autask"]
        tmp = mcp_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, mcp_path)
        return "removed"
    return "absent"


def _sync_local_paths_in_plugin(root: Path) -> None:
    """Ensure mcp.json and hooks/hooks.json point to this installation's resolved root."""
    mcp_file = root / "mcp.json"
    mcp_doc = {"mcpServers": {"autask": _mcp_server_entry(root)}}
    mcp_file.write_text(json.dumps(mcp_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    guard_path = (root / "hooks" / "autask_guard.py").resolve()
    hooks_file = root / "hooks" / "hooks.json"
    hooks_doc = {
        "version": 1,
        "hooks": {
            "beforeShellExecution": [
                {"command": f"python3 -B {guard_path} beforeShellExecution", "timeout": 5}
            ],
            "preToolUse": [
                {"command": f"python3 -B {guard_path} preToolUse", "timeout": 5}
            ],
        },
    }
    hooks_file.write_text(json.dumps(hooks_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(root / "mcp" / "autask_mcp_server.py", 0o755)
    os.chmod(guard_path, 0o755)


def install_global(root: Path, cursor_home: Path = CURSOR_HOME) -> dict:
    _sync_local_paths_in_plugin(root)
    actions: dict[str, object] = {}
    actions["local_plugin"] = _ensure_symlink(root, cursor_home / "plugins" / "local" / "autask")
    actions["skills"] = {
        name: _ensure_symlink(root / "skills" / name, cursor_home / "skills" / name)
        for name in SKILL_NAMES
        if (root / "skills" / name).is_dir()
    }
    actions["commands"] = {
        fn: _copy_file(root / "commands" / fn, cursor_home / "commands" / fn)
        for fn in COMMAND_FILES
        if (root / "commands" / fn).is_file()
    }
    actions["mcp_json"] = _merge_mcp_json(cursor_home / "mcp.json", root)
    return {"scope": "global", "cursor_home": str(cursor_home), "actions": actions}


def install_project(root: Path, project_dir: Path) -> dict:
    _sync_local_paths_in_plugin(root)
    cdir = project_dir.resolve() / ".cursor"
    actions: dict[str, object] = {}
    actions["rules"] = {
        fn: _copy_file(root / "rules" / fn, cdir / "rules" / fn)
        for fn in RULE_FILES
        if (root / "rules" / fn).is_file()
    }
    actions["commands"] = {
        fn: _copy_file(root / "commands" / fn, cdir / "commands" / fn)
        for fn in COMMAND_FILES
        if (root / "commands" / fn).is_file()
    }
    actions["skills"] = {
        name: _ensure_symlink(root / "skills" / name, cdir / "skills" / name)
        for name in SKILL_NAMES
        if (root / "skills" / name).is_dir()
    }
    actions["mcp_json"] = _merge_mcp_json(cdir / "mcp.json", root)
    return {"scope": "project", "project_cursor_dir": str(cdir), "actions": actions}


def uninstall_cursor(project_dir: Path | None = None, cursor_home: Path = CURSOR_HOME) -> dict:
    removed: dict[str, object] = {}
    lp = cursor_home / "plugins" / "local" / "autask"
    if lp.is_symlink() or lp.exists():
        lp.unlink() if lp.is_symlink() or lp.is_file() else shutil.rmtree(lp)
        removed["global_local_plugin"] = "removed"
    removed["global_skills"] = {}
    for name in SKILL_NAMES:
        p = cursor_home / "skills" / name
        if p.is_symlink():
            p.unlink()
            removed["global_skills"][name] = "removed"
    removed["global_commands"] = {}
    for fn in COMMAND_FILES:
        p = cursor_home / "commands" / fn
        if p.is_file():
            p.unlink()
            removed["global_commands"][fn] = "removed"
    removed["global_mcp"] = _remove_mcp_entry(cursor_home / "mcp.json")

    if project_dir is not None:
        cdir = project_dir.resolve() / ".cursor"
        for sub, files in (("rules", RULE_FILES), ("commands", COMMAND_FILES)):
            for fn in files:
                p = cdir / sub / fn
                if p.is_file():
                    p.unlink()
        for name in SKILL_NAMES:
            p = cdir / "skills" / name
            if p.is_symlink():
                p.unlink()
        removed["project_mcp"] = _remove_mcp_entry(cdir / "mcp.json")
    return removed


def check_status(root: Path, project_dir: Path | None = None, cursor_home: Path = CURSOR_HOME) -> dict:
    def _has_mcp(path: Path) -> bool:
        if not path.is_file():
            return False
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return "autask" in (d.get("mcpServers") or {})
        except Exception:
            return False

    st: dict[str, object] = {
        "autask_root": str(root.resolve()),
        "plugin_manifest_ok": (root / ".cursor-plugin" / "plugin.json").is_file(),
        "mcp_server_ok": (root / "mcp" / "autask_mcp_server.py").is_file(),
        "hooks_ok": (root / "hooks" / "hooks.json").is_file() and (root / "hooks" / "autask_guard.py").is_file(),
        "global": {
            "local_plugin_linked": (cursor_home / "plugins" / "local" / "autask").exists(),
            "skills_linked": {n: (cursor_home / "skills" / n / "SKILL.md").is_file() for n in SKILL_NAMES},
            "commands_installed": {f: (cursor_home / "commands" / f).is_file() for f in COMMAND_FILES},
            "mcp_registered": _has_mcp(cursor_home / "mcp.json"),
        },
    }
    if project_dir is not None:
        cdir = project_dir.resolve() / ".cursor"
        st["project"] = {
            "project_dir": str(project_dir.resolve()),
            "rules_installed": {f: (cdir / "rules" / f).is_file() for f in RULE_FILES},
            "commands_installed": {f: (cdir / "commands" / f).is_file() for f in COMMAND_FILES},
            "skills_linked": {n: (cdir / "skills" / n / "SKILL.md").is_file() for n in SKILL_NAMES},
            "mcp_registered": _has_mcp(cdir / "mcp.json"),
        }
    return st


def export_portable_zip(root: Path, out_zip: Path) -> dict:
    out_zip = out_zip.expanduser().resolve()
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    prefix = "autask-cursor-plugin"
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_dir in EXPORT_INCLUDE_DIRS:
            src_dir = root / rel_dir
            if not src_dir.is_dir():
                continue
            for p in sorted(src_dir.rglob("*")):
                if p.is_dir() or "__pycache__" in p.parts or p.suffix == ".pyc" or p.name == ".DS_Store":
                    continue
                arc = f"{prefix}/{p.relative_to(root).as_posix()}"
                zf.write(p, arc)
                count += 1
        for rel_file in EXPORT_INCLUDE_FILES:
            p = root / rel_file
            if p.is_file():
                arc = f"{prefix}/{rel_file}"
                zf.write(p, arc)
                count += 1
    return {"ok": True, "zip_path": str(out_zip), "files": count, "size_bytes": out_zip.stat().st_size}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Install, audit, uninstall, or export AuTask Cursor Plugin.")
    ap.add_argument("--scope", choices=("global", "project", "both"), default="both")
    ap.add_argument("--project-dir", type=Path, default=Path.cwd())
    ap.add_argument("--status", action="store_true", help="Only print current installation status")
    ap.add_argument("--uninstall", action="store_true", help="Remove AuTask Cursor plugin bindings")
    ap.add_argument("--export-zip", type=Path, default=None, help="Export portable Cursor plugin zip bundle")
    args = ap.parse_args(argv)

    if args.export_zip is not None:
        print(json.dumps(export_portable_zip(AUTASK_ROOT, args.export_zip), ensure_ascii=False, indent=2))
        return 0
    if args.status:
        print(json.dumps(check_status(AUTASK_ROOT, args.project_dir), ensure_ascii=False, indent=2))
        return 0
    if args.uninstall:
        print(json.dumps(uninstall_cursor(args.project_dir), ensure_ascii=False, indent=2))
        return 0

    out: dict[str, object] = {"ok": True, "installed": []}
    if args.scope in ("global", "both"):
        out["installed"].append(install_global(AUTASK_ROOT))
    if args.scope in ("project", "both"):
        out["installed"].append(install_project(AUTASK_ROOT, args.project_dir))
    out["status"] = check_status(AUTASK_ROOT, args.project_dir if args.scope in ("project", "both") else None)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
