#!/usr/bin/env python3
"""Lightweight Cursor safety hook for AuTask v0.3 + FM-014.

Guards against:
1. Printing or leaking TaskArena/Bohrium credential secrets in shell commands.
2. Calling deprecated flaky remote TB-Science validators instead of local `autask audit`.
3. Writing ablation/self-test switches into `solution/`.
"""
from __future__ import annotations

import json
import re
import sys

SECRET_READ_RE = re.compile(
    r"(?:cat|head|tail|sed|awk|echo|print)\s+.*(?:taskarena/credentials\.json|coding-plan-api\.json)",
    re.I,
)
DEPRECATED_REMOTE_VALIDATOR_RE = re.compile(r"\btaskarena\s+rule(?:s)?\s+(?:validate|run)\b", re.I)
ABLATION_IN_SOLUTION_RE = re.compile(r"\b(?:h\d+_ablation|run_ablation|decoy_|make_decoys)\b", re.I)


def main() -> int:
    event = sys.argv[1] if len(sys.argv) > 1 else "unknown"
    raw = sys.stdin.read().strip()
    payload: dict = {}
    if raw:
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {}

    if event == "beforeShellExecution":
        cmd = str(payload.get("command") or "")
        if SECRET_READ_RE.search(cmd):
            print(json.dumps({
                "continue": False,
                "permission": "deny",
                "userMessage": "AuTask Guard: 禁止打印 TaskArena 或 Bohrium 凭据明文，请通过 autask CLI / MCP 工具调用。",
                "agentMessage": "Blocked by AuTask Guard: never print credentials.json or coding-plan-api.json.",
            }, ensure_ascii=False))
            return 2
        if DEPRECATED_REMOTE_VALIDATOR_RE.search(cmd):
            print(json.dumps({
                "continue": False,
                "permission": "deny",
                "userMessage": "AuTask Guard: v0.3 已移除不稳定的远端 TB 规则核验器，请改用本地 `autask audit` 或 MCP `autask_audit`。",
                "agentMessage": "Blocked by AuTask Guard: use local deterministic `autask audit` instead of remote validator.",
            }, ensure_ascii=False))
            return 2
        print(json.dumps({"continue": True}))
        return 0

    if event == "preToolUse":
        tool_input = payload.get("tool_input") or payload.get("input") or {}
        if isinstance(tool_input, dict):
            path = str(tool_input.get("path") or tool_input.get("file_path") or "")
            content = str(tool_input.get("content") or tool_input.get("new_string") or tool_input.get("contents") or "")
            if "/solution/" in path and ABLATION_IN_SOLUTION_RE.search(content):
                print(json.dumps({
                    "continue": False,
                    "permission": "deny",
                    "userMessage": "AuTask Guard (B.07): 禁止在 solution/ 中混入 ablation 或 decoy 自测开关，请将其隔离在 verification/。",
                    "agentMessage": "Blocked by AuTask Guard (B.07): keep solution/ clean; put calibration scripts in verification/.",
                }, ensure_ascii=False))
                return 2
        print(json.dumps({}))
        return 0

    print(json.dumps({}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
