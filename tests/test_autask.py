"""Comprehensive unit tests for AuTask v0.2 (local TB-Science standards & iterative auto-hardening)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import tomllib
import unittest

AUTASK_ROOT = Path(__file__).resolve().parents[1]
if str(AUTASK_ROOT) not in sys.path:
    sys.path.insert(0, str(AUTASK_ROOT))

from autask.antihack import audit_provenance_file, audit_public_environment
from autask.arena_eval import parse_taskarena_run_record
from autask.board import render_board_html, render_overview_md
from autask.calibrator import compute_next_version_dir, decide_next_action, render_next_round_brief
from autask.config import AutonomyPolicy, is_real_truth_mode
from autask.local_harbor import _read_truth_gate_config
from autask.memory import check_candidate, ensure_memory, record_failure, render_brief
from autask.packager import build_tar_gz, build_zip, stage_harbor_package
from autask.standards import audit_task_standards, load_tb_science_standards
from autask.state import TaskStateStore


def _make_sample_candidate(root: Path, *, data_pad_chars: int = 0) -> Path:
    cand = root / "paper-demo" / "v1"
    (cand / "environment" / "data").mkdir(parents=True)
    (cand / "solution").mkdir(parents=True)
    (cand / "tests").mkdir(parents=True)
    (cand / "verification").mkdir(parents=True)

    (cand / "instruction.md").write_text(
        "# 留出干预预测测试题\n\n"
        "本题允许联网。可查阅教材与 2025-02-10T12:00:00Z 之前的公开资料；"
        "禁止查阅本题来源论文的任何版本。请列出作答时实际使用的外部来源。\n\n"
        "请读取 `/app/data/obs.json` 并将结果写入 `/app/outputs/answers.json`。\n",
        encoding="utf-8",
    )
    (cand / "task.toml").write_text(
        'schema_version = "1.4"\n'
        '[task]\nname = "demo/test-1"\ndescription = "demo"\n'
        '[metadata]\npaper_cutoff_utc = "2025-02-10T12:00:00Z"\ncutoff_granularity = "exact"\n',
        encoding="utf-8",
    )
    payload = {"values": [1.23456, 2.34567]}
    if data_pad_chars > 0:
        payload["pad"] = "x" * data_pad_chars
    (cand / "environment" / "data" / "obs.json").write_text(json.dumps(payload), encoding="utf-8")
    (cand / "solution" / "solve.sh").write_text("#!/usr/bin/env bash\nmkdir -p /app/outputs\necho '{\"x\": 1.23456}' > /app/outputs/answers.json\n", encoding="utf-8")
    (cand / "solution" / "solve.py").write_text("import json; data = json.load(open('/app/data/obs.json')); print(data)\n", encoding="utf-8")
    (cand / "tests" / "test.sh").write_text("#!/usr/bin/env bash\npython3 /tests/checker.py\n", encoding="utf-8")
    (cand / "tests" / "checker.py").write_text(
        "import json, pathlib\n"
        "# writes /logs/verifier/reward.txt, /logs/verifier/reward.json, /logs/verifier/breakdown.json\n"
        "print('ok')\n",
        encoding="utf-8",
    )
    (cand / "tests" / "grading_spec.json").write_text(
        json.dumps({"answers_file": "answers.json", "checks": [{"field": "prediction.x", "gold": 1.23456, "mode": "rel", "tol": 0.02, "weight": 100}]}),
        encoding="utf-8",
    )
    (cand / "verification" / "independent.py").write_text("import math\nprint(math.pi)\n", encoding="utf-8")
    (cand / "tests" / "source_provenance.json").write_text(
        json.dumps({"versions": [{"url": "https://arxiv.org/abs/2502.01234", "first_public_at": "2025-02-10T12:00:00Z", "status": "verified_public_event"}]}),
        encoding="utf-8",
    )
    return cand


class TestPolicyAndState(unittest.TestCase):
    def test_approved_policy_defaults(self):
        p = AutonomyPolicy()
        self.assertEqual(p.target_score_min, 15.0)
        self.assertEqual(p.target_score_max, 65.0)
        self.assertEqual(p.hard_ceiling, 70.0)
        self.assertEqual(p.reference_min_reward, 0.22)
        self.assertEqual(p.reference_max_reward, 0.38)
        self.assertEqual(p.naive_max_reward, 0.15)
        self.assertEqual(p.reference_min_gap_over_naive, 0.10)
        self.assertEqual(p.max_auto_rounds, 3)
        self.assertEqual(p.fast_screen_model, "kimi-k3.1-pro")
        self.assertEqual(p.confirm_models, ("kimi-k3.1-pro",))
        self.assertEqual(p.agent, "kimi-code")
        self.assertEqual(p.max_turns, 50)
        self.assertEqual(p.trial_timeout_sec, 2700)
        self.assertEqual(p.eval_backend, "taskarena")

    def test_parse_taskarena_run_record(self):
        rec = parse_taskarena_run_record(
            {"id": "run-1", "status": "completed", "result": {"reward": 0.425, "turns": 19}},
            slug="paper-1", subject="数学",
        )
        self.assertEqual(rec["backend"], "taskarena")
        self.assertEqual(rec["points_100"], 42.5)
        self.assertIsNone(rec["exception"])
        rec_fail = parse_taskarena_run_record(
            {"id": "run-2", "status": "failed", "error": {"code": "sandbox_timeout"}},
            slug="paper-2", subject="数学",
        )
        self.assertEqual(rec_fail["exception"], "sandbox_timeout")

    def test_state_store_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            store = TaskStateStore(Path(td) / "ws")
            st = store.init_task(slug="demo-1", subject="数学", question_type="inverse-problem", goal="test")
            self.assertEqual(st["current_round"], 1)
            st2 = store.append_round_event(1, {"stage": "S4_FAST_EVAL", "decision": "HARDEN_DE_WHITEBOX"})
            self.assertEqual(st2["current_round"], 2)


class TestLocalTbScienceStandards(unittest.TestCase):
    def test_internalized_106_rules_present(self):
        std = load_tb_science_standards()
        self.assertEqual(len(std["rules"]), 106)
        self.assertIn("tb-science", std["policy_version"])

    def test_local_standards_audit_passes_clean_package_and_catches_defects(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cand = _make_sample_candidate(root)
            pkg = root / "pkg" / "demo-1"
            aud = root / "audit"
            stage_harbor_package(cand, out_pkg_dir=pkg, audit_dir=aud, slug="demo-1", subject="材料学")

            ok_res = audit_task_standards(pkg, cand_dir=cand, subject="材料学", local_receipt={"passed": True})
            self.assertTrue(ok_res["passed"], f"Unexpected failures: {ok_res['blocking_failures']}")
            self.assertEqual(ok_res["blocking_failure_count"], 0)
            self.assertEqual(ok_res["total_reference_rules"], 106)

            # Verify independent.py is OPTIONAL (deleting it keeps D.02 green as long as verification/ has baseline/gen scripts)
            (cand / "verification" / "independent.py").unlink()
            (cand / "verification" / "naive_baseline.py").write_text("print('baseline')\n", encoding="utf-8")
            ok_no_indep = audit_task_standards(pkg, cand_dir=cand, subject="材料学", local_receipt={"passed": True})
            self.assertTrue(ok_no_indep["passed"], f"independent.py should be optional: {ok_no_indep['blocking_failures']}")

            # Inject B.07 ablation leak in solution/ and C.02 numpy import in checker.py
            (pkg / "solution" / "solve.py").write_text("def h1_ablation(): pass\n", encoding="utf-8")
            (pkg / "tests" / "checker.py").write_text("import numpy as np\n", encoding="utf-8")
            bad_res = audit_task_standards(pkg, cand_dir=cand, subject="材料学")
            self.assertFalse(bad_res["passed"])
            failed_ids = {f["rule_id"] for f in bad_res["blocking_failures"]}
            self.assertIn("B.07", failed_ids)
            self.assertIn("C.02", failed_ids)


class TestFailureMemoryAndAntiHack(unittest.TestCase):
    def test_memory_detects_fm001_fm006_fm008_fm009(self):
        with tempfile.TemporaryDirectory() as td:
            cand = _make_sample_candidate(Path(td))
            self.assertTrue(check_candidate(cand, subject="生物学")["passed"])
            (cand / "instruction.md").write_text(
                "每个 solid_step_s 按该速率更新。第一步，用 OLS 估计偏置；第二步，用负 Hessian 逆矩阵定义渐近协方差。",
                encoding="utf-8",
            )
            (cand / "verification" / "independent.py").write_text("from solution import solve\n", encoding="utf-8")
            (cand / "task.toml").write_text('schema_version = "1.4"\n[metadata]\ndifficulty = "hard"\n', encoding="utf-8")
            res_bad = check_candidate(cand, subject="生物学")
            self.assertFalse(res_bad["passed"])
            self.assertTrue({"FM-001", "FM-006", "FM-008"}.issubset({v["pattern_id"] for v in res_bad["violations"]}))
            self.assertIn("FM-009", {w["pattern_id"] for w in res_bad["warnings"]})

    def test_memory_record_and_brief(self):
        with tempfile.TemporaryDirectory() as td:
            reg = Path(td) / "mem.json"
            md = Path(td) / "mem.md"
            ensure_memory(reg, md)
            pat = record_failure(
                pattern_id="FM-099", slug="demo-task", observed="unit test", evidence="unit test",
                title="测试模式", subjects=["数学"], constraint="测试约束",
                registry_path=reg, markdown_path=md,
            )
            self.assertEqual(pat["pattern_id"], "FM-099")
            self.assertIn("FM-099", render_brief(["数学"], registry_path=reg))

    def test_provenance_rejects_crossref_created(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prov.json"
            p.write_text(json.dumps({
                "versions": [{"url": "https://api.crossref.org/works/10.1234/abc", "first_public_at": "2024-05-01T00:00:00Z", "public_event": "Crossref created", "status": "guessed"}]
            }), encoding="utf-8")
            res = audit_provenance_file(p)
            self.assertFalse(res["ok"])


class TestPackagerAndCalibratorIteration(unittest.TestCase):
    def setUp(self):
        self.policy = AutonomyPolicy()
        self.clean_static = {"static_passed": True}
        self.clean_local = {"passed": True}
        self.clean_std = {"passed": True, "blocking_failure_count": 0, "blocking_failures": []}

    def test_next_version_dir_and_escalating_hardening_defaults(self):
        self.assertEqual(compute_next_version_dir("/tmp/paper-1/v2"), "/tmp/paper-1/v3")
        d1 = decide_next_action(
            policy=self.policy, round_num=1, candidate_dir="/tmp/paper-1/v1",
            static_report=self.clean_static, local_receipt=self.clean_local, standards_audit=self.clean_std,
            fast_eval={"points_100": 92.0, "turns": 8, "breakdown": {"items": {"item_a": {"score": 1.0}}}},
        )
        self.assertEqual(d1["decision"], "HARDEN_DE_WHITEBOX")
        self.assertEqual(d1["default_next_action"], "auto_harden_next_version")
        self.assertEqual(d1["next_candidate_dir"], "/tmp/paper-1/v2")
        self.assertEqual(d1["escalation_tier"], 1)

        d2 = decide_next_action(
            policy=self.policy, round_num=2, candidate_dir="/tmp/paper-1/v2",
            static_report=self.clean_static, local_receipt=self.clean_local, standards_audit=self.clean_std,
            fast_eval={"points_100": 78.0, "turns": 19, "breakdown": {"items": {"item_b": {"points": 18.0, "weight": 20.0}}}},
            history_scores=[92.0],
        )
        self.assertEqual(d2["decision"], "HARDEN_DE_WHITEBOX")
        self.assertEqual(d2["escalation_tier"], 2)
        self.assertEqual(d2["next_candidate_dir"], "/tmp/paper-1/v3")
        self.assertTrue(any("Tier 2" in x for x in d2["directives"]))
        brief = render_next_round_brief(slug="paper-1", subject="数学", decision=d2)
        self.assertIn("auto_harden_next_version", brief)
        self.assertIn("item_b", brief)

    def test_timeout_and_max_turns_cutoff_defaults(self):
        d = decide_next_action(
            policy=self.policy, round_num=2, candidate_dir="/tmp/paper-1/v2",
            static_report=self.clean_static, local_receipt=self.clean_local, standards_audit=self.clean_std,
            fast_eval={"points_100": 0.0, "turns": 15, "exception": "AgentTimeoutError"},
        )
        self.assertEqual(d["decision"], "REPAIR_CONTRACT")
        self.assertEqual(d["default_next_action"], "auto_rerun_eval_higher_timeout")

        d_mt = decide_next_action(
            policy=self.policy, round_num=2, candidate_dir="/tmp/paper-1/v3",
            static_report=self.clean_static, local_receipt=self.clean_local, standards_audit=self.clean_std,
            fast_eval={"points_100": 0.0, "turns": 50, "pipeline_status": "no_answers_file", "exception": None},
        )
        self.assertEqual(d_mt["decision"], "REPAIR_CONTRACT")
        self.assertEqual(d_mt["default_next_action"], "auto_rerun_eval_more_turns")

    def test_need_confirm_and_accept_and_escalate(self):
        d_need = decide_next_action(
            policy=self.policy, round_num=2, candidate_dir="/tmp/p/v2",
            static_report=self.clean_static, local_receipt=self.clean_local, standards_audit=self.clean_std,
            fast_eval={"points_100": 42.0, "turns": 19},
        )
        self.assertEqual(d_need["decision"], "NEED_CONFIRM")
        self.assertEqual(d_need["default_next_action"], "auto_confirm")

        d_acc = decide_next_action(
            policy=self.policy, round_num=2, candidate_dir="/tmp/p/v2",
            static_report=self.clean_static, local_receipt=self.clean_local, standards_audit=self.clean_std,
            fast_eval={"points_100": 42.0, "turns": 19},
            confirm_eval={"points_100": 46.5, "turns": 21},
        )
        self.assertEqual(d_acc["decision"], "ACCEPT")
        self.assertEqual(d_acc["default_next_action"], "auto_freeze_accept")

        d_esc = decide_next_action(
            policy=self.policy, round_num=3, candidate_dir="/tmp/p/v3",
            static_report=self.clean_static, local_receipt=self.clean_local, standards_audit=self.clean_std,
            fast_eval={"points_100": 81.0, "turns": 18},
        )
        self.assertEqual(d_esc["decision"], "ESCALATE")
        self.assertEqual(d_esc["default_next_action"], "escalate_to_human")

    def test_packager_builds_harbor_1_4_archives(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cand = _make_sample_candidate(root, data_pad_chars=102000)
            pkg = root / "pkg" / "demo-1"
            rep = stage_harbor_package(cand, out_pkg_dir=pkg, audit_dir=root / "audit", slug="demo-1", subject="材料学")
            self.assertTrue(rep["static_passed"])
            tm = tomllib.loads((pkg / "task.toml").read_text(encoding="utf-8"))
            self.assertEqual(tm["agent"]["timeout_sec"], 18000)
            self.assertEqual(tm["metadata"]["expert_time_estimate_hours"], 6)
            self.assertEqual(len(build_tar_gz(pkg, root / "demo.tar.gz", "demo-1")), 64)
            self.assertEqual(len(build_zip(pkg, root / "demo.zip", "demo-1")), 64)
            self.assertTrue(audit_public_environment(pkg)["ok"])


class TestAuTaskV03RealTruthPrediction(unittest.TestCase):
    def test_v03_real_truth_packaging_p0_audit_and_anonymization(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cand = _make_sample_candidate(root)
            (cand / "task.toml").write_text(
                'schema_version = "1.4"\n'
                '[task]\nname = "demo/real-truth"\ndescription = "Real OOD prediction"\n'
                '[metadata]\n'
                'paper_cutoff_utc = "2025-02-10T12:00:00Z"\n'
                'cutoff_granularity = "exact"\n'
                'question_type = "review-meta-prediction"\n'
                'truth_mode = "review_meta_ood"\n'
                'paper_type = "review"\n'
                'ood_split_axis = "leave-one-study-out"\n'
                'reference_min_reward = 0.22\n'
                'reference_max_reward = 0.38\n'
                'naive_max_reward = 0.15\n',
                encoding="utf-8",
            )
            (cand / "verification" / "truth_ceiling.json").write_text('{"x": 1.23456}\n', encoding="utf-8")
            (cand / "tests" / "source_provenance.json").write_text(
                json.dumps({
                    "versions": [{"url": "https://arxiv.org/abs/2502.01234", "first_public_at": "2025-02-10T12:00:00Z", "status": "verified_public_event"}],
                    "cited_studies": [{"doi": "10.1021/jacs.demo", "published_at": "2018-06-01", "table": "Table S1"}],
                }),
                encoding="utf-8",
            )
            pkg = root / "pkg" / "demo-real"
            aud = root / "audit"
            rep = stage_harbor_package(cand, out_pkg_dir=pkg, audit_dir=aud, slug="demo-real", subject="材料学")
            self.assertEqual(rep["truth_mode"], "review_meta_ood")
            self.assertEqual(rep["question_type"], "review-meta-prediction")
            self.assertTrue(is_real_truth_mode(rep["truth_mode"]))
            readme_txt = (pkg / "README.md").read_text(encoding="utf-8")
            self.assertIn("review_meta_ood", readme_txt)
            self.assertIn("三档本地验包门控", readme_txt)

            # Gate config parses three-tier bounds from packaged task.toml
            gate = _read_truth_gate_config(pkg, expected_oracle=1.0)
            self.assertTrue(gate["real_truth"])
            self.assertAlmostEqual(gate["ref_min"], 0.22)
            self.assertAlmostEqual(gate["ref_max"], 0.38)
            self.assertAlmostEqual(gate["naive_max"], 0.15)
            self.assertAlmostEqual(gate["min_gap"], 0.10)

            # Audit passes with 0 blocking failures
            res_ok = audit_task_standards(
                pkg, cand_dir=cand, subject="材料学",
                local_receipt={"passed": True, "real_truth_gate": True},
            )
            self.assertTrue(res_ok["passed"], f"Unexpected P0 failures: {res_ok['blocking_failures']}")

            # Inject raw DOI leak into instruction.md -> P0.01 must block!
            (pkg / "instruction.md").write_text(
                (pkg / "instruction.md").read_text(encoding="utf-8") + "\n参考 10.3390/cryst10060463。\n",
                encoding="utf-8",
            )
            res_doi = audit_task_standards(pkg, cand_dir=cand, subject="材料学")
            self.assertFalse(res_doi["passed"])
            self.assertIn("P0.01", {f["rule_id"] for f in res_doi["blocking_failures"]})

            # Remove truth_ceiling.json -> P0.01 must block!
            (cand / "verification" / "truth_ceiling.json").unlink()
            res_no_ceil = audit_task_standards(pkg, cand_dir=cand, subject="材料学")
            self.assertIn("P0.01", {f["rule_id"] for f in res_no_ceil["blocking_failures"]})

    def test_v03_memory_fm012_fm013_and_calibrator_three_tier(self):
        with tempfile.TemporaryDirectory() as td:
            cand = _make_sample_candidate(Path(td))
            (cand / "environment" / "simulator.py").write_text("def step(x): return x\n", encoding="utf-8")
            mem = check_candidate(cand, subject="材料学")
            warn_ids = {w["pattern_id"] for w in mem["warnings"]}
            self.assertIn("FM-012", warn_ids)
            self.assertIn("FM-013", warn_ids)

        policy = AutonomyPolicy()
        d_gate = decide_next_action(
            policy=policy, round_num=1, candidate_dir="/tmp/p/v1",
            static_report={"static_passed": True},
            local_receipt={
                "passed": False, "real_truth_gate": True, "lint_passed": True,
                "truth_ceiling_ok": False, "oracle_ok": False, "naive_ok": False, "nop_ok": True, "ssh_ok": True,
                "reference_reward_band": [0.40, 0.95],
            },
            standards_audit={"passed": True, "blocking_failure_count": 0, "blocking_failures": []},
        )
        self.assertEqual(d_gate["decision"], "REPAIR_CONTRACT")
        joined = "\n".join(d_gate["directives"])
        self.assertIn("truth_ceiling.json", joined)
        self.assertIn("naive_submission.json", joined)

        d_harden = decide_next_action(
            policy=policy, round_num=1, candidate_dir="/tmp/p/v1",
            static_report={"static_passed": True},
            local_receipt={"passed": True},
            standards_audit={"passed": True, "blocking_failure_count": 0, "blocking_failures": []},
            fast_eval={"points_100": 91.0, "turns": 35},
        )
        self.assertEqual(d_harden["decision"], "HARDEN_DE_WHITEBOX")
        self.assertTrue(any("FM-013" in x and "kimi-k3.1-pro" in x for x in d_harden["directives"]))

        manifest = {
            "updated_at": "2026-11-27T17:45:00Z",
            "policy": policy.to_dict(),
            "tasks": [{"index": 1, "subject": "材料学", "slug": "paper-demo", "round": 1, "truth_mode": "review_meta_ood"}],
        }
        self.assertIn("review_meta_ood", render_overview_md(manifest))
        self.assertIn("kimi-k3.1-pro", render_board_html(manifest))


class TestCursorPluginEcosystem(unittest.TestCase):
    def test_cursor_manifest_rules_commands_and_mcp_stdio(self):
        import subprocess, sys
        root = Path(__file__).resolve().parents[1]
        c_manifest = json.loads((root / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(c_manifest["name"], "autask")
        self.assertEqual(c_manifest["mcpServers"], "./mcp.json")
        self.assertTrue((root / "mcp.json").is_file())
        self.assertTrue((root / "hooks" / "hooks.json").is_file())
        for fn in ("autask-core.mdc", "autask-harbor-package.mdc", "autask-math-cpp-gate.mdc"):
            txt = (root / "rules" / fn).read_text(encoding="utf-8")
            self.assertTrue(txt.startswith("---\n"), f"{fn} missing YAML frontmatter")
        for fn in ("autask-author.md", "autask-verify.md", "autask-eval.md", "autask-calibrate.md", "autask-batch.md"):
            self.assertTrue((root / "commands" / fn).is_file())

        # Live JSON-RPC stdio roundtrip against MCP server
        reqs = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "autask_doctor", "arguments": {}}}),
        ]) + "\n"
        proc = subprocess.run(
            [sys.executable, "-B", str(root / "mcp" / "autask_mcp_server.py")],
            input=reqs,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "autask")
        tool_names = {t["name"] for t in lines[1]["result"]["tools"]}
        self.assertIn("autask_verify_local", tool_names)
        self.assertIn("autask_taskarena_submit", tool_names)
        self.assertIn("autask_qwen_rewrite", tool_names)
        self.assertIn("autask_trajectory_lookup", tool_names)
        doc_payload = json.loads(lines[2]["result"]["content"][0]["text"])
        self.assertGreaterEqual(doc_payload["fm_pattern_count"], 14)
        self.assertIn("FM-014", doc_payload["fm_pattern_ids"])

    def test_trajectory_lookup_and_triage_queue(self):
        from autask.trajectory import load_triage_queue, lookup_trajectory
        with tempfile.TemporaryDirectory() as td:
            idir = Path(td)
            card_dir = idir / "by-paper" / "mathematics"
            card_dir.mkdir(parents=True)
            card = {
                "paper_id": "1095942584557109257",
                "subject_zh": "数学",
                "triage_tier": "DONE_V03",
                "old_run": {"model_name": "DeepSeek-V4.1-Flash", "reward": 1.0, "total_steps": 12},
                "detected_solver_signals": ["native_compiled_acceleration"],
                "reasoning_highlights": [{"step_id": 1, "reasoning_excerpt": "try fast C++"}],
                "executed_commands_sample": [{"step_id": 2, "command_excerpt": "g++ -O3 solve.cpp"}],
            }
            (card_dir / "paper-1095942584557109257.json").write_text(json.dumps(card), encoding="utf-8")
            (idir / "trajectory-index.json").write_text(json.dumps({
                "out887": {
                    "1095942584557109257": {
                        "card": "by-paper/mathematics/paper-1095942584557109257.json",
                        "reward": 1.0, "steps": 12,
                    }
                }
            }), encoding="utf-8")
            (idir / "out-887-triage-priority.json").write_text(json.dumps({
                "tier_counts": {"P0_CRITICAL_EASY": 1},
                "queue": [{"paper_id": "111", "triage_tier": "P0_CRITICAL_EASY", "subject_zh": "数学", "old_score_100": 100.0}],
            }), encoding="utf-8")

            hit = lookup_trajectory("paper-1095942584557109257", index_dir=idir)
            self.assertTrue(hit["found"])
            self.assertEqual(hit["old_run"]["reward"], 1.0)
            self.assertTrue(any("FM-014" in a for a in hit["targeted_hardening_advice"]))

            miss = lookup_trajectory("999999999999", index_dir=idir)
            self.assertTrue(miss["ok"] and not miss["found"])

            q = load_triage_queue(index_dir=idir, tier="P0_CRITICAL_EASY", subject="数学")
            self.assertEqual(q["total_matching"], 1)

    def test_cursor_guard_hook_and_isolated_installer(self):
        import subprocess, sys
        root = Path(__file__).resolve().parents[1]
        guard = root / "hooks" / "autask_guard.py"

        # Secret leak blocked
        p_block = subprocess.run(
            [sys.executable, "-B", str(guard), "beforeShellExecution"],
            input=json.dumps({"command": "cat ~/.config/taskarena/credentials.json"}),
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(p_block.returncode, 2)
        self.assertFalse(json.loads(p_block.stdout)["continue"])

        # Normal command allowed
        p_ok = subprocess.run(
            [sys.executable, "-B", str(guard), "beforeShellExecution"],
            input=json.dumps({"command": "python3 scripts/autask.py doctor"}),
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(p_ok.returncode, 0)
        self.assertTrue(json.loads(p_ok.stdout)["continue"])

        # Isolated installer preserves existing mcp.json entries + exports portable zip
        import importlib.util
        spec = importlib.util.spec_from_file_location("install_cursor", str(root / "scripts" / "install_cursor.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td) / "cursor_home"
            fake_proj = Path(td) / "proj"
            fake_home.mkdir()
            fake_proj.mkdir()
            (fake_home / "mcp.json").write_text(json.dumps({"mcpServers": {"overleaf": {"command": "npx"}}}), encoding="utf-8")
            mod.install_global(root, cursor_home=fake_home)
            mod.install_project(root, fake_proj)
            merged = json.loads((fake_home / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("overleaf", merged["mcpServers"])
            self.assertIn("autask", merged["mcpServers"])
            self.assertTrue((fake_proj / ".cursor" / "rules" / "autask-core.mdc").is_file())
            self.assertTrue((fake_proj / ".cursor" / "commands" / "autask-batch.md").is_file())
            z_out = Path(td) / "bundle.zip"
            z_res = mod.export_portable_zip(root, z_out)
            self.assertTrue(z_res["ok"])
            self.assertGreater(z_res["files"], 25)

    def test_fm015_five_locks_and_fm016_anti_blackbox_gate(self):
        import math, random
        from autask.fm015 import audit_fm015_receipt, audit_fm016_scientific_authenticity, compute_fm015_receipt

        # 1. FM-016 catches Cursor's lazy f01..f06 + indented H1 + UCI toy + entity overlap
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad_task"
            (bad / "environment" / "data").mkdir(parents=True)
            (bad / "tests").mkdir(parents=True)
            (bad / "instruction.md").write_text(
                "        # 生物学匿名观测在f01高值段上的域外预测\n经过非整数仿射缩放的匿名读数\n",
                encoding="utf-8",
            )
            (bad / "tests" / "source_provenance.json").write_text(
                json.dumps({"data_sources": [{"name": "QSAR fish toxicity (UCI)"}]}),
                encoding="utf-8",
            )
            tr_lines = ["sample_id,f01,f02,f03,f04,speed_ratio,target_index"]
            te_lines = ["sample_id,f01,f02,f03,f04,speed_ratio"]
            for h in range(6):
                for s in range(5):
                    tr_lines.append(f"tr_{h}_{s},{h*0.1},{h*0.2},{h*0.3},0.0,{s*0.1},1.0")
                te_lines.append(f"te_{h},{h*0.1},{h*0.2},{h*0.3},1.5,0.9")
            (bad / "environment" / "data" / "train.csv").write_text("\n".join(tr_lines), encoding="utf-8")
            (bad / "environment" / "data" / "test_features.csv").write_text("\n".join(te_lines), encoding="utf-8")
            fm16 = audit_fm016_scientific_authenticity(bad)
            self.assertFalse(fm16["passed"])
            joined = " | ".join(fm16["errors"])
            self.assertIn("FM-016a", joined)
            self.assertIn("FM-016b", joined)
            self.assertIn("FM-016c", joined)

        # 2. FM-015 5-lock end-to-end PASS + SHA-256 tamper -> PENDING + >3 eval lockout -> FAIL
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "good_rl_task"
            (good / "environment" / "data").mkdir(parents=True)
            (good / "solution").mkdir(parents=True)
            (good / "tests").mkdir(parents=True)
            (good / "verification").mkdir(parents=True)

            (good / "task.toml").write_text(
                'schema_version = "1.4"\nartifacts = ["/app/outputs/answers.json"]\n'
                '[verifier]\nenvironment_mode = "separate"\n'
                '[metadata]\ntruth_mode = "empirical_ood"\n'
                '[metadata.fm015]\nprediction_scope = "replicate_mean"\nnoise_source = "triplicate_assay_sd"\n'
                'noise_sigma = 0.12\nmae_noise = 0.096\nmae_naive = 1.45\ns_floor = 0.80\n',
                encoding="utf-8",
            )
            (good / "instruction.md").write_text("# 跨家族催化活化能预测\n输出 `/app/outputs/answers.json`。\n", encoding="utf-8")
            (good / "verification" / "reid_reference_stats.json").write_text(
                json.dumps({"min_k_anonymity": 8, "exact_reid_rate": 0.0}),
                encoding="utf-8",
            )

            rng = random.Random(7)
            tr_rows = ["sample_id,temp_inv_k,coord_num_mean,d_band_center_ev,electroneg_diff,activation_ev"]
            for i in range(120):
                x1 = rng.uniform(0.8, 1.6)
                x2 = rng.uniform(4.0, 9.0)
                x3 = rng.uniform(-3.5, -1.2)
                x4 = rng.uniform(0.2, 1.4)
                # Nonlinear Arrhenius + d-band coupling: y = 0.8*x1 - 0.35*x3 + 0.28*(x1*x4)**2
                y = 0.8 * x1 - 0.35 * x3 + 0.28 * ((x1 * x4) ** 2) + rng.gauss(0.0, 0.08)
                tr_rows.append(f"tr_{i:03d},{x1:.5f},{x2:.5f},{x3:.5f},{x4:.5f},{y:.5f}")
            te_rows = ["sample_id,temp_inv_k,coord_num_mean,d_band_center_ev,electroneg_diff"]
            truth_recs = []
            for i in range(80):
                grp = f"family_{i // 10}"
                x1 = rng.uniform(1.5, 2.3)  # OOD higher temp_inv_k
                x2 = rng.uniform(4.0, 9.0)
                x3 = rng.uniform(-3.5, -1.2)
                x4 = rng.uniform(1.1, 2.0)  # OOD higher electroneg_diff -> quadratic term dominates!
                y = 0.8 * x1 - 0.35 * x3 + 0.28 * ((x1 * x4) ** 2) + rng.gauss(0.0, 0.08)
                tid = f"te_{i:03d}"
                te_rows.append(f"{tid},{x1:.5f},{x2:.5f},{x3:.5f},{x4:.5f}")
                truth_recs.append({"sample_id": tid, "group_id": grp, "activation_ev": round(y, 5)})
            (good / "environment" / "data" / "train.csv").write_text("\n".join(tr_rows), encoding="utf-8")
            (good / "environment" / "data" / "test_features.csv").write_text("\n".join(te_rows), encoding="utf-8")
            (good / "tests" / "heldout_truth.json").write_text(json.dumps({"records": truth_recs}), encoding="utf-8")

            # Piecewise-linear noise-floor-anchored checker + spread/order check so constant p95 gaming <= naive
            (good / "tests" / "checker.py").write_text(
                'import json\nfrom pathlib import Path\n'
                'OUT = Path("/app/outputs/answers.json")\nTRUTH = Path("/tests/heldout_truth.json")\nLOGS = Path("/logs/verifier")\n'
                'def piecewise(mae):\n'
                '    if mae <= 0.096: return 1.0 - 0.20 * (mae / 0.096)\n'
                '    if mae <= 1.45: return 0.80 - 0.70 * ((mae - 0.096) / (1.45 - 0.096))\n'
                '    if mae <= 2.90: return 0.10 * (1.0 - (mae - 1.45) / 1.45)\n'
                '    return 0.0\n'
                'LOGS.mkdir(parents=True, exist_ok=True)\n'
                'recs = json.loads(TRUTH.read_text())["records"]\n'
                'td = {r["sample_id"]: r["activation_ev"] for r in recs}\n'
                'if not OUT.is_file():\n'
                '    (LOGS/"reward.txt").write_text("0.0\\n"); (LOGS/"breakdown.json").write_text(json.dumps({"reward":0.0})); raise SystemExit(0)\n'
                'sub = json.loads(OUT.read_text())\npreds = sub.get("predictions") or []\n'
                'pm = {r["sample_id"]: float(r["pred_ev"]) for r in preds if "sample_id" in r and "pred_ev" in r}\n'
                'if set(pm) != set(td):\n'
                '    (LOGS/"reward.txt").write_text("0.0\\n"); (LOGS/"breakdown.json").write_text(json.dumps({"reward":0.0})); raise SystemExit(0)\n'
                'mae = sum(abs(td[k]-pm[k]) for k in td)/len(td)\n'
                'top20_t = {r["sample_id"] for r in sorted(recs, key=lambda x: -x["activation_ev"])[:20]}\n'
                'top20_p = [k for k, _ in sorted(pm.items(), key=lambda kv: (-kv[1], kv[0]))[:20]]\n'
                'prec = max(0.0, (sum(1 for k in top20_p if k in top20_t)/20.0 - 0.25) / 0.75)\n'
                's = max(0.0, min(1.0, 0.70 * piecewise(mae) + 0.30 * prec))\n'
                '(LOGS/"reward.txt").write_text(f"{s:.6f}\\n")\n(LOGS/"breakdown.json").write_text(json.dumps({"reward":round(s,6),"mae":round(mae,5)}))\n',
                encoding="utf-8",
            )
            # 5m reference solve.py: simple additive linear fit (misses quadratic coupling -> ~32 pts)
            (good / "solution" / "solve.py").write_text(
                'import csv, json\nfrom pathlib import Path\n'
                'D = Path("/app/data"); O = Path("/app/outputs/answers.json"); O.parent.mkdir(parents=True, exist_ok=True)\n'
                'te = list(csv.reader((D/"test_features.csv").open()))[1:]\n'
                'preds = [{"sample_id": r[0], "pred_ev": 1.15*float(r[1]) - 0.35*float(r[3]) + 0.85*float(r[4]) - 0.55} for r in te]\n'
                'O.write_text(json.dumps({"predictions": preds}))\n',
                encoding="utf-8",
            )
            # Mechanistic headroom_probe.py: captures quadratic Arrhenius*electronegativity coupling (no leak! -> ~66 pts)
            (good / "verification" / "headroom_probe.py").write_text(
                'import csv, json\nfrom pathlib import Path\n'
                'D = Path("/app/data"); O = Path("/app/outputs/answers.json"); O.parent.mkdir(parents=True, exist_ok=True)\n'
                'te = list(csv.reader((D/"test_features.csv").open()))[1:]\n'
                'preds = [{"sample_id": r[0], "pred_ev": 0.80*float(r[1]) - 0.35*float(r[3]) + 0.19*((float(r[1])*float(r[4]))**2) + 0.28} for r in te]\n'
                'O.write_text(json.dumps({"predictions": preds}))\n',
                encoding="utf-8",
            )

            # Before compute_fm015_receipt -> audit reports PENDING
            a_missing = audit_fm015_receipt(good)
            self.assertEqual(a_missing["status"], "PENDING")

            rec = compute_fm015_receipt(good)
            self.assertEqual(rec["overall_status"], "PASS", json.dumps(rec["locks"], ensure_ascii=False))
            a_pass = audit_fm015_receipt(good)
            self.assertEqual(a_pass["status"], "PASS")

            # Tamper checker.py -> SHA-256 mismatch -> immediately turns PENDING!
            (good / "tests" / "checker.py").write_text((good / "tests" / "checker.py").read_text() + "\n# edit\n", encoding="utf-8")
            a_stale = audit_fm015_receipt(good)
            self.assertEqual(a_stale["status"], "PENDING")
            self.assertIn("checker_sha256", a_stale["stale_fields"])

    def test_v032_adaptive_lock1_metrics_and_background_readability(self):
        import math, random
        from autask.fm015 import _evaluate_lock1_predictability, audit_instruction_readability

        rng = random.Random(7)
        n = 120
        X = [[rng.uniform(-2, 2), rng.uniform(-2, 2), rng.uniform(-1, 1)] for _ in range(n)]
        groups = [f"g_{i % 10}" for i in range(n)]
        # 1) Classification (Cohen kappa >= 0.55)
        y_cls = [1.0 if (1.4 * r[0] - 1.1 * r[1] + rng.gauss(0, 0.25)) > 0 else 0.0 for r in X]
        tab_cls = {"X_tr": X, "y_tr": y_cls, "X_te": X, "y_te": y_cls, "groups_te": groups, "group_source": "explicit:group_id"}
        res_cls = _evaluate_lock1_predictability(tab_cls, {"task_metric_kind": "classification"})
        self.assertEqual(res_cls["status"], "PASS", res_cls)
        self.assertGreaterEqual(res_cls["cohen_kappa_ceiling"], 0.55)

        # 2) Probabilistic / rare_event (BSS >= 0.25 or AUROC >= 0.80)
        res_prob = _evaluate_lock1_predictability(tab_cls, {"task_metric_kind": "probabilistic", "event_threshold": 0.5})
        self.assertEqual(res_prob["status"], "PASS", res_prob)
        self.assertGreaterEqual(res_prob["auroc_ceiling"], 0.80)

        # 3) Log-regression for heavy-tailed multi-order-of-magnitude positive quantities
        y_exp = [math.exp(2.0 + 1.2 * r[0] - 0.8 * r[1] + rng.gauss(0, 0.12)) for r in X]
        tab_exp = {"X_tr": X, "y_tr": y_exp, "X_te": X, "y_te": y_exp, "groups_te": groups, "group_source": "explicit:group_id"}
        res_log = _evaluate_lock1_predictability(tab_exp, {"task_metric_kind": "log_regression"})
        self.assertEqual(res_log["status"], "PASS", res_log)

        # 4) Background human readability audit catches meta-jargon & passes clean PI prose + Markdown table
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "environment" / "data").mkdir(parents=True)
            (p / "environment" / "data" / "test_features.csv").write_text(
                "id,a,b,c,d,e,f\n1,1,2,3,4,5,6\n", encoding="utf-8"
            )
            (p / "instruction.md").write_text(
                "# 样例题\n\n## 研究背景\n\n本题执行 Leave-One-Family-Out OOD Split，满足 k-匿名 >= 5，mae_noise = 0.2。\n\n## 公开数据\n\n含六个特征。\n",
                encoding="utf-8",
            )
            r_bad = audit_instruction_readability(p)
            self.assertFalse(r_bad["passed"])
            self.assertTrue(r_bad["meta_jargon_hits"])

            (p / "instruction.md").write_text(
                "# 无机晶体介电响应预测\n\n## 研究背景与科学问题\n\n"
                "高频电子折射率决定光波导限制能力与红外器件效率。\n\n"
                "重主族晶体具有更弥散的价电子云，仅靠轻元素经验关系外推往往偏差显著。\n\n"
                "## 公开数据说明\n\n| 列名 | 物理含义 | 单位 |\n|---|---|---|\n| `a` | 原子体积 | Å³ |\n",
                encoding="utf-8",
            )
            r_good = audit_instruction_readability(p)
            self.assertTrue(r_good["passed"], r_good)


if __name__ == "__main__":
    unittest.main()
