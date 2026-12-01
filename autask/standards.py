"""Local deterministic TB-Science 106-rule scientific standards auditor (replaces flaky remote validator)."""
from __future__ import annotations

import json
from pathlib import Path
import re
import tomllib

from .antihack import audit_provenance_file, audit_public_environment
from .config import ALL_TRUTH_MODES, TEMPLATES_DIR, is_real_truth_mode
from .fm015 import audit_fm015_receipt, audit_fm016_scientific_authenticity, audit_instruction_readability
from .memory import check_candidate

ABLATION_LEAK_RE = re.compile(r"\b(?:h\d+_ablation|run_ablation|decoy_|make_decoys|self_test_ablation)\b", re.I)
RAW_DOI_LEAK_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
STEP_RECIPE_RE = re.compile(
    r"(?:第[一二三四五1-5]步[：:，,\s].{0,100}(?:最小二乘|OLS|极大似然|MLE|经验贝叶斯|Delta\s*法|龙格|RK4|拉格朗日))"
    r"|(?:按以下步骤(?:求解|计算|建模|估计))",
    re.S,
)
RUNTIME_INSTALL_RE = re.compile(r"\b(?:pip\s+install|apt-get\s+install|conda\s+install|uv\s+pip\s+install)\b", re.I)
STDLIB_ONLY_FORBIDDEN_IMPORTS_RE = re.compile(r"^\s*(?:import|from)\s+(?:numpy|scipy|pandas|sklearn|torch)\b", re.M)


def load_tb_science_standards() -> dict:
    path = TEMPLATES_DIR / "tb-science-standards.json"
    return json.loads(path.read_text(encoding="utf-8"))


def audit_task_standards(
    pkg_dir: Path,
    *,
    cand_dir: Path | None = None,
    subject: str | None = None,
    local_receipt: dict | None = None,
    budget_chars: int = 95000,
    require_fm015: bool = False,
) -> dict:
    """Run deterministic local verification of TB-Science r195 scientific acceptance rules."""
    pkg_dir = Path(pkg_dir).resolve()
    cand = Path(cand_dir).resolve() if cand_dir else pkg_dir
    std = load_tb_science_standards()
    rule_index = {r["id"]: r for r in std.get("rules", [])}

    checks: list[dict] = []

    def record(rule_id: str, passed: bool, reason: str, *, override_blocking: bool | None = None) -> None:
        meta = rule_index.get(rule_id, {})
        blocking = bool(meta.get("blocking", False)) if override_blocking is None else override_blocking
        checks.append({
            "rule_id": rule_id,
            "group": meta.get("group", rule_id.split(".")[0]),
            "title": meta.get("title", rule_id),
            "blocking": blocking,
            "status": "pass" if passed else "fail",
            "reason": reason,
        })

    inst_path = pkg_dir / "instruction.md"
    inst_text = inst_path.read_text(encoding="utf-8", errors="replace") if inst_path.is_file() else ""
    toml_path = pkg_dir / "task.toml"
    readme_path = pkg_dir / "README.md"
    readme_text = readme_path.read_text(encoding="utf-8", errors="replace") if readme_path.is_file() else ""

    tm: dict = {}
    toml_ok = False
    try:
        tm = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        toml_ok = True
    except Exception as exc:
        record("B.05", False, f"task.toml 解析失败: {exc}", override_blocking=True)

    # A.02 Contract & artifacts consistency
    artifacts = tm.get("artifacts") if isinstance(tm.get("artifacts"), list) else []
    art_in_inst = bool(artifacts) and all(str(a) in inst_text for a in artifacts)
    record(
        "A.02",
        bool(inst_text.strip()) and bool(artifacts) and art_in_inst,
        "instruction.md 与 task.toml artifacts 路径一致" if art_in_inst else f"instruction.md 未完整声明 task.toml 中的 artifacts: {artifacts}",
    )

    # A.06 Preserve scientific judgment (no white-box step-by-step recipe)
    mem_res = check_candidate(cand, subject=subject)
    fm_blockers = [v for v in mem_res.get("violations", [])]
    fm009_warns = [w for w in mem_res.get("warnings", []) if w.get("pattern_id") == "FM-009"]
    recipe_hit = bool(STEP_RECIPE_RE.search(inst_text))
    a06_ok = (not recipe_hit) and (not any(v["pattern_id"] == "FM-001" for v in fm_blockers)) and (not fm009_warns)
    record(
        "A.06",
        a06_ok,
        "题面保持结果导向，未发现分步白盒配方或口诀直喂" if a06_ok else (
            "检测到疑似分步解题配方或中间路标送分：" + "; ".join(
                [*(v["message"] for v in fm_blockers if v["pattern_id"] == "FM-001"), *(w["message"] for w in fm009_warns)]
                + (["题面含显式分步求解配方句式"] if recipe_hit else [])
            )
        ),
    )

    # B.03 / B.05 Harbor 1.4 separate verifier & metadata
    if toml_ok:
        ver_mode = ((tm.get("verifier") or {}).get("environment_mode"))
        schema_v = tm.get("schema_version")
        b05_ok = (schema_v == "1.4") and (ver_mode == "separate") and bool(artifacts)
        record(
            "B.05",
            b05_ok,
            "Harbor 1.4 独立判分与 artifacts 声明完整" if b05_ok else f"需 schema_version='1.4'、verifier.environment_mode='separate' 且声明 artifacts（当前 {schema_v}/{ver_mode}）",
        )

    # B.07 Directory hygiene & solution/ cleanliness (no ablation switches, no symlinks, no pycache, proper perms)
    hygiene_errs: list[str] = []
    env_audit = audit_public_environment(pkg_dir)
    hygiene_errs.extend(env_audit.get("errors", []))
    sol_dir = pkg_dir / "solution"
    if sol_dir.is_dir():
        for sp in sorted(sol_dir.rglob("*.py")):
            txt = sp.read_text(encoding="utf-8", errors="replace")
            if ABLATION_LEAK_RE.search(txt):
                hygiene_errs.append(f"solution/{sp.name} 混入消融或自测开关（违反 B.07）")
    for p in pkg_dir.rglob("*"):
        if "__pycache__" in p.parts or p.suffix == ".pyc" or p.name == ".DS_Store":
            hygiene_errs.append(f"存在残留缓存文件: {p.relative_to(pkg_dir)}")
        elif p.is_symlink():
            hygiene_errs.append(f"禁止符号链接: {p.relative_to(pkg_dir)}")
    record(
        "B.07",
        len(hygiene_errs) == 0,
        "目录卫生与 solution/ 分层清洁" if not hygiene_errs else "; ".join(hygiene_errs[:5]),
        override_blocking=True,
    )

    # C.01 / C.02 Verifier isolation, stdlib-only, no runtime package install, structured reward outputs
    test_sh = (pkg_dir / "tests" / "test.sh").read_text(encoding="utf-8", errors="replace") if (pkg_dir / "tests" / "test.sh").is_file() else ""
    checker_py = (pkg_dir / "tests" / "checker.py").read_text(encoding="utf-8", errors="replace") if (pkg_dir / "tests" / "checker.py").is_file() else ""
    c_errs: list[str] = []
    if RUNTIME_INSTALL_RE.search(test_sh + "\n" + checker_py):
        c_errs.append("评分阶段禁止运行期安装依赖")
    if STDLIB_ONLY_FORBIDDEN_IMPORTS_RE.search(checker_py):
        c_errs.append("tests/checker.py 引用了第三方科学计算库，独立判分镜像仅含标准库")
    if "reward.txt" not in (test_sh + checker_py):
        c_errs.append("评分脚本未写出 /logs/verifier/reward.txt")
    if "reward.json" not in (test_sh + checker_py):
        c_errs.append("评分脚本未写出 /logs/verifier/reward.json")
    if "breakdown.json" not in (test_sh + checker_py):
        c_errs.append("评分脚本未写出 /logs/verifier/breakdown.json")
    record(
        "C.02",
        len(c_errs) == 0,
        "独立验证器纯标准库运行且完整写出 reward.txt / reward.json / breakdown.json" if not c_errs else "; ".join(c_errs),
    )

    # D.02 Oracle/reference solution genuinely reads public data (independent.py is OPTIONAL; if present, must not import solution/)
    sol_py_texts = []
    if sol_dir.is_dir():
        for sp in sorted(sol_dir.rglob("*.py")):
            sol_py_texts.append(sp.read_text(encoding="utf-8", errors="replace"))
    sol_reads_data = any(("/app/data" in t or "data/" in t or "open(" in t or "csv" in t or "json.load" in t) for t in sol_py_texts)
    indep_violation = any(v["pattern_id"] == "FM-006" for v in fm_blockers)
    d02_ok = (len(sol_py_texts) > 0 and sol_reads_data) and not indep_violation
    record(
        "D.02",
        d02_ok,
        "参考解真实读取公开数据计算（independent.py 为可选，若提供则已核验不导入 solution/）" if d02_ok else (
            "verification/independent.py 违规导入了 solution/" if indep_violation else "solution/ 缺少真实读取公开数据的求解脚本（禁止硬编码答案）"
        ),
    )

    # D.05 Public ground-truth provenance & anti-lookup assessment in README + exact UTC provenance
    prov_path = cand / "tests" / "source_provenance.json"
    prov_res = audit_provenance_file(prov_path)
    readme_has_prov = ("真值" in readme_text or "provenance" in readme_text.lower()) and ("查表" in readme_text or "lookup" in readme_text.lower() or "基线" in readme_text)
    d05_ok = prov_res["ok"] and (not any(v["pattern_id"] == "FM-008" for v in fm_blockers)) and readme_has_prov
    record(
        "D.05",
        d05_ok,
        "精确 UTC 溯源完整且 README 交代了真值来源与查表不可达评估" if d05_ok else (
            "；".join(
                prov_res.get("errors", [])
                + ([v["message"] for v in fm_blockers if v["pattern_id"] == "FM-008"])
                + ([] if readme_has_prov else ["README.md 缺少真值来源或直接查表风险评估"])
            )
        ),
    )

    # F.23 Official new-task agent timeout upper bound <= 18000s
    ag_to = int(((tm.get("agent") or {}).get("timeout_sec") or 0)) if toml_ok else 0
    f23_ok = 0 < ag_to <= 18000
    record(
        "F.23",
        f23_ok,
        f"agent.timeout_sec={ag_to} 符合 <= 18000s 规范" if f23_ok else f"agent.timeout_sec={ag_to} 须落在 (0, 18000]",
    )

    # H.04 Expert time estimate hours > 0
    exp_h = ((tm.get("metadata") or {}).get("expert_time_estimate_hours")) if toml_ok else None
    h04_ok = isinstance(exp_h, (int, float)) and not isinstance(exp_h, bool) and exp_h > 0
    record(
        "H.04",
        h04_ok,
        f"expert_time_estimate_hours={exp_h} 合法" if h04_ok else "task.toml [metadata] 缺少正数 expert_time_estimate_hours",
    )

    # H.05 Author provenance & calibration evidence kept outside agent image (generator / baseline / sanity check + source_provenance.json)
    verif_dir = cand / "verification"
    has_evidence = prov_path.is_file() and (verif_dir.is_dir() and any(verif_dir.glob("*.py")))
    record(
        "H.05",
        has_evidence,
        "verification/ 保留造数/自洽或对照基线证据及 source_provenance.json，且未进入 Agent 镜像" if has_evidence else "缺少 verification/ 复现或基线脚本或 source_provenance.json",
    )

    # P0.01 External-Truth Prediction Paradigm, Anonymization & Anti-Ceiling Compliance (AuTask v0.3)
    meta_tm = (tm.get("metadata") or {}) if toml_ok else {}
    truth_mode = str(meta_tm.get("truth_mode") or "synthetic_exact").strip()
    real_truth = is_real_truth_mode(truth_mode)
    p0_errs: list[str] = []
    if truth_mode not in ALL_TRUTH_MODES:
        p0_errs.append(f"未知 truth_mode={truth_mode!r}，须为 {list(ALL_TRUTH_MODES)} 之一")
    if real_truth:
        # Must provide truth_ceiling.json (outside environment/) so local verifier proves exact-truth ceiling == 1.0
        has_ceiling = any(
            (d / name).is_file()
            for d in (cand / "verification", cand / "tests", pkg_dir / "tests")
            for name in ("truth_ceiling.json", "ground_truth_submission.json")
        )
        if not has_ceiling:
            p0_errs.append("真实真值预测题缺少 verification/truth_ceiling.json（用于三档验包证明真值上限 = 1.0）")
        # Anonymization anti-lookup check: public instruction.md must not leak raw DOI of source paper
        if RAW_DOI_LEAK_RE.search(inst_text):
            p0_errs.append("instruction.md 疑似暴露原始 DOI，真实真值预测题须去标识化防查表")
        # Provenance should document real data sources or cited studies
        try:
            prov_obj = json.loads(prov_path.read_text(encoding="utf-8")) if prov_path.is_file() else {}
        except Exception:
            prov_obj = {}
        if truth_mode == "review_meta_ood" and not (prov_obj.get("cited_studies") or prov_obj.get("data_sources")):
            p0_errs.append("review_meta_ood 综述引文汇编题须在 tests/source_provenance.json 记录 cited_studies 或 data_sources")
        record(
            "P0.01",
            len(p0_errs) == 0,
            f"已启用真实真值预测主范式（truth_mode={truth_mode}），去标识化与真值上限校验文件完备"
            if not p0_errs
            else "；".join(p0_errs),
            override_blocking=True,
        )
    else:
        record(
            "P0.01",
            truth_mode == "theoretical_sota_bound",
            f"truth_mode={truth_mode}（纯理论/文献 SOTA 上界模式）"
            if truth_mode == "theoretical_sota_bound"
            else (
                "当前为旧版合成精确模式（synthetic_exact）；按 AuTask v0.3 FM-013 规则，"
                "强烈建议升级为真实论文真值预测（empirical_ood / review_meta_ood / high_fidelity_surrogate_ood）"
            ),
            override_blocking=False,
        )

    # Local Harbor empirical checks (if local_receipt supplied)
    if local_receipt is not None:
        emp_ok = bool(local_receipt.get("passed"))
        if local_receipt.get("real_truth_gate"):
            f01_msg = (
                "本地 Harbor 1.4 真实真值三档门控通过（lint=0, Truth-Ceiling=1.0, Nop=0.0, 无泄漏参考基线达标, SSH=OK）"
                if emp_ok
                else "本地 Harbor 1.4 真实真值三档门控未通过（核查 truth_ceiling_ok / oracle_ok / naive_ok / nop_ok）"
            )
        else:
            f01_msg = (
                "本地 Harbor 1.4 实证闭环通过（lint=0, Oracle=1.0, Nop=0.0, SSH=OK）"
                if emp_ok
                else "本地 Harbor 1.4 实证闭环未通过"
            )
        record("F.01", emp_ok, f01_msg)

    # Compactness check (keeps package crisp and readable)
    total_chars = 0
    for p in sorted(pkg_dir.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc" and p.name != ".DS_Store":
            try:
                total_chars += len(p.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                total_chars += p.stat().st_size
    compact_ok = total_chars <= budget_chars
    record(
        "B.06",
        compact_ok,
        f"题包总字符数 {total_chars:,} <= {budget_chars:,}" if compact_ok else f"题包总字符数 {total_chars:,} 超出紧凑上限 {budget_chars:,}",
        override_blocking=False,
    )

    # A.07 Human readability & PI-grade scientific background prose audit (non-blocking quality advisory)
    read_res = audit_instruction_readability(pkg_dir)
    record(
        "A.07",
        read_res["passed"],
        "题面背景表述自然专业、无评测工程『出题腔』且特征展示清晰易读"
        if read_res["passed"]
        else "；".join(read_res["warnings"]),
        override_blocking=False,
    )

    # FM-016: Ironclad scientific authenticity check (blocks f01..f06 blackbox cols, UCI toy swaps, indented H1, entity-overlap fake OOD)
    fm016_res = audit_fm016_scientific_authenticity(pkg_dir, cand_dir=cand)
    record(
        "FM.016",
        fm016_res["passed"],
        "保留真实物理量纲与跨实体真 OOD 切分，无 f01..f06 黑盒占位列或无关 UCI 玩具表顶包"
        if fm016_res["passed"]
        else "；".join(fm016_res["errors"]),
        override_blocking=True,
    )

    # FM-015: 3-second SHA-256 fingerprint & 5-lock receipt check (`PASS` / `FAIL` / `PENDING`)
    fm015_audit = audit_fm015_receipt(pkg_dir, cand_dir=cand) if (real_truth or truth_mode == "theoretical_sota_bound") else {
        "status": "N/A",
        "reason": f"{truth_mode} 模式不适用 FM-015",
    }
    fm015_status = fm015_audit["status"]
    fm015_blocking = (fm015_status == "FAIL") or (require_fm015 and fm015_status == "PENDING")
    record(
        "FM.015",
        fm015_status in {"PASS", "N/A"},
        f"[{fm015_status}] {fm015_audit['reason']}",
        override_blocking=fm015_blocking,
    )

    blocking_failures = [c for c in checks if c["status"] == "fail" and c["blocking"]]
    non_blocking_failures = [c for c in checks if c["status"] == "fail" and not c["blocking"]]
    passed_count = sum(1 for c in checks if c["status"] == "pass")
    ready_for_training_pool = (len(blocking_failures) == 0) and (fm015_status == "PASS")

    return {
        "schema_version": "autask-local-standards-audit-v2",
        "policy_version": std.get("policy_version"),
        "total_reference_rules": len(std.get("rules", [])),
        "automated_checks_run": len(checks),
        "automated_checks_passed": passed_count,
        "package_chars": total_chars,
        "budget_chars": budget_chars,
        "passed": len(blocking_failures) == 0,
        "fm015_status": fm015_status,
        "ready_for_training_pool": ready_for_training_pool,
        "blocking_failure_count": len(blocking_failures),
        "blocking_failures": blocking_failures,
        "non_blocking_failure_count": len(non_blocking_failures),
        "non_blocking_failures": non_blocking_failures,
        "checks": checks,
        "memory_warnings": mem_res.get("warnings", []),
    }
