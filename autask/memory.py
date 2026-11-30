"""Cross-Task Failure Memory & Anti-Whitebox Static Guardrail Engine (FM-001 ~ FM-009+)."""
from __future__ import annotations

import json
from pathlib import Path
import re
import tomllib

from .config import DEFAULT_MEMORY_JSON, DEFAULT_MEMORY_MD, LEGACY_FAILURE_REGISTRY
from .fm015 import audit_fm016_scientific_authenticity
from .state import file_lock, now_utc, read_json, write_json_atomic

SPOONFEED_PATTERNS = (
    (r"每个\s*`?solid_step_s`?", "显式写出离散时间步推进细节（solid_step_s 逐步更新）"),
    (r"按该速率更新", "显式口授逐步显式欧拉状态更新规则"),
    (r"开花权重为\s*1\s*减", "显式口授不完全检测修正权重公式（1 - sensitivity）"),
    (r"乘以当年事件权重除以风险权重[，,]?\s*再按年累加", "显式默写 Aalen-Johansen 逐步递推算式"),
    (r"除数不是自由度数", "显式点破矩估计分母细节，替代统计定义"),
    (r"目标开花下界减去入组开花", "显式默写 Manski 识别界线性拼装公式"),
    (r"局部矩阵\s*`?[A-Z,\s]+`?\s*逐步拼装", "显式投喂有限元/虚单元局部矩阵拼装伪代码"),
)

WHITEBOX_RECIPE_PATTERNS = (
    (r"第一步[，,：:\s].{0,80}(?:OLS|最小二乘|极大似然|经验贝叶斯).{0,160}第二步", "题面显式写出多步统计估计路线（FM-009 白盒规格风险）"),
    (r"负\s*Hessian\s*逆矩阵定义渐近协方差", "题面直接点破负 Hessian 逆方差估计实现细节（FM-009）"),
    (r"消去.{0,12}固定效应.{0,20}(?:OLS|普通最小二乘)", "题面直接指明消去固定效应并做 OLS 的估计步骤（FM-009）"),
)

IMPORT_SOLUTION_RE = re.compile(
    r"(?:^\s*(?:from|import)\s+(?:solution|solve|phys)\b|sys\.path[^\n]*solution)",
    re.M,
)

SCAFFOLDING_FIELD_RE = re.compile(r"^(?:pairing|calibration|preprocessing|cleanup)\.", re.I)


def default_seed_patterns() -> list[dict]:
    if LEGACY_FAILURE_REGISTRY.is_file():
        legacy = read_json(LEGACY_FAILURE_REGISTRY, {})
        if isinstance(legacy, dict) and legacy.get("patterns"):
            return list(legacy["patterns"])
    return [
        {
            "pattern_id": "FM-001",
            "title": "禁止离散时间步/统计估计量口诀式直喂（Prose-Pseudocode Spoonfeeding）",
            "stage": "bohrium_above_70",
            "subjects": ["all"],
            "detector": "prose_pseudocode_spoonfeeding",
            "why_failed": "公开 instruction.md 将离散推进步骤或估计量拼装式逐句口授，模型直接翻译代码即得高分。",
            "generalized_constraint": "只给物理/统计定义、边界条件与目标输出，绝不口授离散更新步或估计量拼装口诀。",
            "pre_submit_check": "运行 autask memory check 确认 0 条口授式命中。",
            "incidents": [],
        },
        {
            "pattern_id": "FM-009",
            "title": "白盒闭式规格说明书在多轮交互式 Agent 下被逐项编码击穿",
            "stage": "bohrium_above_70",
            "subjects": ["all"],
            "detector": "whitebox_recipe_and_scaffolding",
            "why_failed": "题面给出完整分步估计路线与中间路标计分项，多轮交互式 Python/SciPy Agent 可自检调试至 86-100 分。",
            "generalized_constraint": "只给研究场景、带噪/混杂观测数据与最终留出目标；删除中间路标分，引入机制辨析或非凸耦合。",
            "pre_submit_check": "必须通过 TaskArena kimi-code + kimi-k3.1-pro 实测快筛，得分落在 15-65（严格 <= 70）。",
            "incidents": [],
        },
        {
            "pattern_id": "FM-013",
            "title": "同代模型能力对称陷阱：AI 自编封闭题考同代最强 AI（Same-Tier Author-vs-Testee Symmetry Trap）",
            "stage": "frontier_above_70",
            "subjects": ["all"],
            "detector": "same_tier_synthetic_trap",
            "why_failed": "出题模型与被测前沿模型（如 kimi-k3.1-pro）处于同一能力世代，凡出题模型能写出 1.00 满分参考解的封闭合成方程/变分/优化题，被测模型给足 60 分钟 Python/SciPy 同样大概率暴力推导打穿 85-100 分。",
            "generalized_constraint": "[P0 首选主范式] 面向 out 887 题全集，优先彻底转向『外部真实科研真值预测』：实证论文取原论文/SI/公开库真实测量值做真 OOD 留出切分（empirical_ood）；综述论文汇编综述引用一手实验做 Leave-One-Study/System-Out 预测（review_meta_ood）；仿真论文取真实实验基准或离线昂贵 DNS/DFT/3D-FEM 输出外推（high_fidelity_surrogate_ood）；纯数学锚定文献 SOTA/数学对偶上界（theoretical_sota_bound）。真值来自自然界/真实文献，而非出题模型的 solve.py。",
            "pre_submit_check": "task.toml 明确声明 truth_mode；真实真值预测题通过三档本地验包（Truth-Ceiling=1.0、Nop=0.0/朴素<=0.15、5 分钟无泄漏参考基线严格控制在 0.22-0.38 且领先朴素 >= +0.10，评分映射优先线性/轻幂 <= 1.15）。",
            "incidents": [],
        },
    ]


def ensure_memory(registry_path: Path = DEFAULT_MEMORY_JSON, markdown_path: Path = DEFAULT_MEMORY_MD) -> dict:
    with file_lock(registry_path):
        doc = read_json(registry_path)
        if not isinstance(doc, dict) or not doc.get("patterns"):
            doc = {
                "schema_version": "autask-failure-memory-v1",
                "updated_at": now_utc(),
                "patterns": default_seed_patterns(),
            }
            write_json_atomic(registry_path, doc)
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(render_markdown(doc), encoding="utf-8")
        return doc


def render_markdown(doc: dict) -> str:
    lines = [
        "# AuTask 跨题失败记忆与防重犯硬约束库（Failure Memory Harness）",
        "",
        f"- 更新时间：`{doc.get('updated_at', now_utc())}`",
        f"- 当前已沉淀模式数：**{len(doc.get('patterns', []))}**",
        "",
        "| ID | 适用学科 | 阶段 | 标题 | 全队列硬约束 |",
        "|---|---|---|---|---|",
    ]
    for p in doc.get("patterns", []):
        subjs = ", ".join(p.get("subjects") or ["all"])
        constraint = str(p.get("generalized_constraint", "")).replace("|", "/")
        title = str(p.get("title", "")).replace("|", "/")
        lines.append(f"| `{p['pattern_id']}` | {subjs} | `{p.get('stage', '')}` | {title} | {constraint} |")
    lines.append("")
    for p in doc.get("patterns", []):
        lines.extend([
            f"## {p['pattern_id']} · {p['title']}",
            f"- **根因**：{p.get('why_failed', '')}",
            f"- **硬约束**：{p.get('generalized_constraint', '')}",
            f"- **交卷自检**：{p.get('pre_submit_check', '')}",
            f"- **已登记案例数**：{len(p.get('incidents', []))}",
            "",
        ])
    return "\n".join(lines)


def render_brief(subjects: list[str] | None = None, registry_path: Path = DEFAULT_MEMORY_JSON) -> str:
    doc = ensure_memory(registry_path)
    wanted = set(subjects or [])
    matched = []
    for p in doc.get("patterns", []):
        p_subjs = set(p.get("subjects") or ["all"])
        if not wanted or "all" in p_subjs or (wanted & p_subjs):
            matched.append(p)
    lines = ["## AuTask 跨题防重犯硬约束（起稿/加难前必守）", ""]
    for p in matched:
        lines.append(f"- **[{p['pattern_id']}] {p['title']}**：{p.get('generalized_constraint', '')}")
    return "\n".join(lines) + "\n"


def record_failure(
    *,
    pattern_id: str,
    slug: str,
    observed: str,
    evidence: str,
    title: str | None = None,
    stage: str = "bohrium_above_70",
    subjects: list[str] | None = None,
    why_failed: str | None = None,
    constraint: str | None = None,
    pre_check: str | None = None,
    registry_path: Path = DEFAULT_MEMORY_JSON,
    markdown_path: Path = DEFAULT_MEMORY_MD,
) -> dict:
    doc = ensure_memory(registry_path, markdown_path)
    with file_lock(registry_path):
        doc = read_json(registry_path)
        pat = next((p for p in doc["patterns"] if p["pattern_id"] == pattern_id), None)
        incident = {
            "slug": slug,
            "observed": observed,
            "evidence": evidence,
            "recorded_at": now_utc(),
        }
        if pat is None:
            pat = {
                "pattern_id": pattern_id,
                "title": title or pattern_id,
                "stage": stage,
                "subjects": subjects or ["all"],
                "detector": "manual_review_only",
                "why_failed": why_failed or observed,
                "generalized_constraint": constraint or "按该失败案例补充对应静态或实测约束。",
                "pre_submit_check": pre_check or "交卷前通过 autask verify-local 与 autask eval。",
                "incidents": [incident],
            }
            doc["patterns"].append(pat)
        else:
            pat.setdefault("incidents", []).append(incident)
            if why_failed:
                pat["why_failed"] = why_failed
            if constraint:
                pat["generalized_constraint"] = constraint
            if pre_check:
                pat["pre_submit_check"] = pre_check
        doc["updated_at"] = now_utc()
        write_json_atomic(registry_path, doc)
        markdown_path.write_text(render_markdown(doc), encoding="utf-8")
        return pat


def check_candidate(cand_dir: Path, *, subject: str | None = None) -> dict:
    """Run deterministic FM-001 ~ FM-009 static checks on a task/candidate directory."""
    cand_dir = Path(cand_dir).resolve()
    violations: list[dict] = []
    warnings: list[dict] = []

    inst_path = cand_dir / "instruction.md"
    inst_text = inst_path.read_text(encoding="utf-8", errors="replace") if inst_path.is_file() else ""

    # FM-001: prose pseudocode spoonfeeding
    for pat, desc in SPOONFEED_PATTERNS:
        if re.search(pat, inst_text):
            violations.append({"pattern_id": "FM-001", "severity": "blocker", "message": desc})

    # FM-009: white-box step-by-step recipe heuristic
    for pat, desc in WHITEBOX_RECIPE_PATTERNS:
        if re.search(pat, inst_text, re.S):
            warnings.append({"pattern_id": "FM-009", "severity": "warning", "message": desc})

    # FM-006: independent.py must not import solution/solve
    indep_path = cand_dir / "verification" / "independent.py"
    if indep_path.is_file():
        indep_txt = indep_path.read_text(encoding="utf-8", errors="replace")
        if IMPORT_SOLUTION_RE.search(indep_txt):
            violations.append({
                "pattern_id": "FM-006",
                "severity": "blocker",
                "message": "verification/independent.py 不得导入 solution/ 或 solve.py，须完全独立实现",
            })

    # FM-002 / FM-009: inspect grading_spec.json for scaffolding checkpoints and noiseless short decimals
    spec_path = cand_dir / "tests" / "grading_spec.json"
    if spec_path.is_file():
        try:
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            checks = spec.get("checks") or []
            total_w = sum(float(c.get("weight", 0)) for c in checks) or 1.0
            scaff_w = sum(float(c.get("weight", 0)) for c in checks if SCAFFOLDING_FIELD_RE.match(str(c.get("field", ""))))
            if scaff_w / total_w > 0.20:
                warnings.append({
                    "pattern_id": "FM-009",
                    "severity": "warning",
                    "message": f"中间清洗/校准路标字段权重占比 {scaff_w / total_w:.0%}（>20%），建议砍掉中间分只评终态目标",
                })
            clean_decimal_fields = []
            for c in checks:
                g = c.get("gold")
                mode = c.get("mode")
                tol = float(c.get("tol", 1.0))
                if isinstance(g, (int, float)) and not isinstance(g, bool) and mode in ("abs", "rel") and tol <= 1e-4:
                    if abs(round(float(g), 2) - float(g)) < 1e-12 and abs(float(g)) > 0:
                        clean_decimal_fields.append(c.get("field"))
            if len(clean_decimal_fields) >= 2:
                warnings.append({
                    "pattern_id": "FM-002",
                    "severity": "warning",
                    "message": f"检测到多个疑似无噪精确两位小数金标准 {clean_decimal_fields[:5]}，建议注入真实尺度噪声",
                })
        except Exception as exc:
            violations.append({"pattern_id": "FM-004", "severity": "blocker", "message": f"grading_spec.json 解析失败: {exc}"})

    # FM-008: exact UTC cutoff & provenance audit
    toml_path = cand_dir / "task.toml"
    if toml_path.is_file():
        try:
            tm = tomllib.loads(toml_path.read_text(encoding="utf-8"))
            meta = tm.get("metadata") or {}
            cutoff = str(meta.get("paper_cutoff_utc") or "").strip()
            gran = str(meta.get("cutoff_granularity") or "").strip()
            if not cutoff or gran != "exact":
                violations.append({
                    "pattern_id": "FM-008",
                    "severity": "blocker",
                    "message": "task.toml 缺少精确 UTC 论文公开时刻（metadata.paper_cutoff_utc 与 cutoff_granularity='exact'）",
                })
            elif cutoff not in inst_text:
                warnings.append({
                    "pattern_id": "FM-008",
                    "severity": "warning",
                    "message": f"instruction.md 中未出现 task.toml 声明的截止时间 {cutoff}",
                })
            # FM-012 / FM-013: detect synthetic-only or public simulator.py ceiling trap
            truth_mode = str(meta.get("truth_mode") or "").strip()
            env_dir = cand_dir / "environment"
            has_public_sim = env_dir.is_dir() and any(
                p.name.lower() in {"simulator.py", "forward_model.py", "physics_sim.py"}
                for p in env_dir.rglob("*.py")
            )
            if has_public_sim and truth_mode in ("", "synthetic_exact"):
                warnings.append({
                    "pattern_id": "FM-012",
                    "severity": "warning",
                    "message": "environment/ 暴露了公开 Python 模拟器且未声明外部真实真值/文献 SOTA 上界（FM-012 60 分钟暴力反超风险）",
                })
            if not truth_mode or truth_mode == "synthetic_exact":
                warnings.append({
                    "pattern_id": "FM-013",
                    "severity": "warning",
                    "message": "未声明外部真实真值模式（empirical_ood / review_meta_ood / high_fidelity_surrogate_ood / theoretical_sota_bound），存在同代模型能力对称满分风险（FM-013）",
                })
        except Exception as exc:
            violations.append({"pattern_id": "FM-004", "severity": "blocker", "message": f"task.toml 解析失败: {exc}"})

    # FM-016: scientific authenticity & anti-blackbox / anti-UCI-toy / anti-entity-overlap OOD check
    fm016 = audit_fm016_scientific_authenticity(cand_dir, cand_dir=cand_dir)
    for err in fm016.get("errors", []):
        violations.append({"pattern_id": "FM-016", "severity": "blocker", "message": err})

    return {
        "candidate": str(cand_dir),
        "subject": subject,
        "passed": len(violations) == 0,
        "violations": violations,
        "warnings": warnings,
    }
