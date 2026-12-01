"""Harbor 1.4 Packager with dual cached Docker layers and TaskArena 100KB audit budget check."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import tarfile
import tomllib
from uuid import uuid4
import zipfile

from .antihack import FORBIDDEN_ENV_NAME_RE, audit_provenance_file, audit_public_environment
from .config import PINNED_PYTHON_IMAGE, is_real_truth_mode, load_subject_routes
from .memory import check_candidate
from .state import sha256_file, tree_digest, write_json_atomic


def _q(val: str) -> str:
    return json.dumps(val, ensure_ascii=False)


def detect_artifacts(cand_dir: Path, raw_toml: dict, inst_text: str) -> list[str]:
    raw_art = raw_toml.get("artifacts")
    if isinstance(raw_art, list) and raw_art and all(isinstance(x, str) and x.startswith("/") for x in raw_art):
        return list(dict.fromkeys(raw_art))
    spec_path = cand_dir / "tests" / "grading_spec.json"
    if spec_path.is_file():
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        return [f"/app/outputs/{spec.get('answers_file', 'answers.json')}"]
    test_sh = (cand_dir / "tests" / "test.sh").read_text(encoding="utf-8", errors="replace")
    found = re.findall(r"(/app/outputs?/[A-Za-z0-9_.-]+)", test_sh + "\n" + inst_text)
    return list(dict.fromkeys(found)) or ["/app/outputs/answers.json"]


def check_arena_audit_budget(pkg_dir: Path, *, budget_chars: int = 95000) -> dict:
    """Measure character footprint against TaskArena's ~100KB TB-Science rule-reviewer budget."""
    sizes: list[tuple[str, int]] = []
    total_chars = 0
    for p in sorted(pkg_dir.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts or p.suffix == ".pyc" or p.name == ".DS_Store":
            continue
        rel = p.relative_to(pkg_dir).as_posix()
        try:
            n = len(p.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            n = p.stat().st_size
        sizes.append((rel, n))
        total_chars += n

    # TaskArena ingests package files in sorted lexical order; check whether tests/ falls past budget
    cumulative = 0
    truncated_files: list[str] = []
    for rel, n in sizes:
        if cumulative >= budget_chars:
            truncated_files.append(rel)
        cumulative += n

    tests_truncated = any(f.startswith("tests/") for f in truncated_files)
    largest = sorted(sizes, key=lambda x: x[1], reverse=True)[:5]
    return {
        "total_chars": total_chars,
        "budget_chars": budget_chars,
        "within_budget": total_chars <= budget_chars,
        "tests_at_risk": tests_truncated,
        "truncated_files_preview": truncated_files,
        "largest_files": [{"path": r, "chars": n} for r, n in largest],
    }


def build_task_toml(
    *,
    slug: str,
    subject: str,
    description: str,
    artifacts: list[str],
    paper_cutoff_utc: str,
    cutoff_basis: str,
    question_type: str,
    truth_mode: str = "synthetic_exact",
    paper_type: str | None = None,
    ood_split_axis: str | None = None,
    reference_min_reward: float | None = None,
    reference_max_reward: float | None = None,
    naive_max_reward: float | None = None,
    reference_min_gap_over_naive: float | None = None,
    fm015_meta: dict | None = None,
    solver_image: str | None = None,
    verifier_image: str | None = None,
    verifier_network_mode: str = "no-network",
    verifier_workdir: str = "/tests",
) -> str:
    routes = load_subject_routes()
    route = routes.get(subject) or {
        "category": "科学",
        "discipline": subject,
        "keywords": ["science"],
        "skill_name": "autask",
    }
    keywords = list(dict.fromkeys([*route["keywords"], question_type, truth_mode, "cutoff-calibrated", slug]))

    meta_extra: list[str] = [f"truth_mode = {_q(truth_mode)}"]
    if paper_type:
        meta_extra.append(f"paper_type = {_q(paper_type)}")
    if ood_split_axis:
        meta_extra.append(f"ood_split_axis = {_q(ood_split_axis)}")
    if reference_min_reward is not None:
        meta_extra.append(f"reference_min_reward = {float(reference_min_reward):.4f}")
    if reference_max_reward is not None:
        meta_extra.append(f"reference_max_reward = {float(reference_max_reward):.4f}")
    if naive_max_reward is not None:
        meta_extra.append(f"naive_max_reward = {float(naive_max_reward):.4f}")
    if reference_min_gap_over_naive is not None:
        meta_extra.append(f"reference_min_gap_over_naive = {float(reference_min_gap_over_naive):.4f}")

    fm015_block: list[str] = []
    if isinstance(fm015_meta, dict) and fm015_meta:
        fm015_block.extend(["", "[metadata.fm015]"])
        for fk, fv in fm015_meta.items():
            if fv is None:
                continue
            if isinstance(fv, bool):
                fm015_block.append(f"{fk} = {'true' if fv else 'false'}")
            elif isinstance(fv, int):
                fm015_block.append(f"{fk} = {fv}")
            elif isinstance(fv, float):
                fm015_block.append(f"{fk} = {fv:.8g}")
            elif isinstance(fv, str):
                fm015_block.append(f"{fk} = {_q(fv)}")
            elif isinstance(fv, list):
                fm015_block.append(f"{fk} = {json.dumps(fv, ensure_ascii=False)}")

    lines = [
        'schema_version = "1.4"',
        f"artifacts = {json.dumps(artifacts, ensure_ascii=False)}",
        "",
        "[task]",
        f'name = {_q(f"autask/{slug}")}',
        'version = "1.0.0"',
        f"description = {_q(description)}",
        f"keywords = {json.dumps(keywords, ensure_ascii=False)}",
        "",
        "[metadata]",
        f"category = {_q(route['category'])}",
        f"discipline = {_q(route['discipline'])}",
        f"tags = {json.dumps(keywords, ensure_ascii=False)}",
        'difficulty = "hard"',
        "expert_time_estimate_hours = 6",
        f"question_type = {_q(question_type)}",
        *meta_extra,
        f"authoring_skill = {_q(route['skill_name'])}",
        f"paper_cutoff_utc = {_q(paper_cutoff_utc)}",
        f"cutoff_basis = {_q(cutoff_basis)}",
        'cutoff_granularity = "exact"',
        'anti_hack_policy = "internet-cutoff-v1"',
        *fm015_block,
        "",
        "[agent]",
        "timeout_sec = 18000",
        "",
        "[environment]",
        'workdir = "/app"',
        "cpus = 2",
        "memory_mb = 4096",
        "storage_mb = 4096",
        'network_mode = "public"',
    ]
    if solver_image:
        lines.append(f"docker_image = {_q(solver_image)}")
    lines.extend([
        "",
        "[verifier]",
        "timeout_sec = 600",
        'environment_mode = "separate"',
        "",
        "[verifier.environment]",
        f"workdir = {_q(verifier_workdir)}",
        "cpus = 1",
        "memory_mb = 1024",
        "storage_mb = 1024",
        f"network_mode = {_q(verifier_network_mode)}",
    ])
    if verifier_image:
        lines.append(f"docker_image = {_q(verifier_image)}")
    return "\n".join(lines) + "\n"


def build_readme(
    *,
    slug: str,
    subject: str,
    description: str,
    artifacts: list[str],
    paper_cutoff_utc: str,
    question_type: str,
    truth_mode: str = "synthetic_exact",
    ood_split_axis: str | None = None,
) -> str:
    routes = load_subject_routes()
    route = routes.get(subject) or {"category": "科学", "discipline": subject, "skill_name": "autask"}
    art_str = "、".join(f"`{a}`" for a in artifacts)
    if is_real_truth_mode(truth_mode):
        split_note = f"（留出外推轴：`{ood_split_axis}`）" if ood_split_axis else ""
        prov_block = (
            f"- **真值来源与可复现性（`truth_mode = {truth_mode}`）**：本题评测金标准来自真实论文/综述引文一手实验或高保真科研数据集的真实留出测量值{split_note}，非 AI 编造的封闭合成公式；完整数据出处与文献 DOI 溯源记录于 `tests/source_provenance.json`。\n"
            "- **查表与捷径风险评估**：公开数据与题面已完成去标识化（去除论文标题、DOI、俗称与样本编号），仅保留精确物理/化学/几何描述符；留出集为跨体系/跨工况/跨研究的多点定量真实测量数组，通用黑盒基线（均值/线性/默认树）得分受限，唯有结合领域机理与物理约束才能在 OOD 留出集获得高分。"
        )
        verif_note = (
            "- **三档本地验包门控**：(1) 留出真值上限校验（`verification/truth_ceiling.json`）预期 `reward = 1.0`；"
            "(2) 空跑 `nop` 预期 `reward = 0.0`、朴素基线 `<= 0.15`；"
            "(3) 无泄漏 5 分钟参考基线 `solution/solve.sh` 仅读取 `/app/data/` 公开训练集预测 OOD 留出集（无消融开关混入），严格控制在 **`0.22–0.38`**（上限 `<= 0.40`，且领先朴素基线至少 `+0.10`）；评分映射采用线性/轻幂（`<= 1.15`）；诊断细项输出至 `/logs/verifier/breakdown.json` 与 `/logs/verifier/reward.json`。"
        )
    else:
        prov_block = (
            f"- **真值来源与可复现性（`truth_mode = {truth_mode}`）**：本题评测金标准来自严格可复现的前向物理/数学对偶上界或科学模型校验（附前向守恒/极限自洽与基线梯度检验），完整溯源记录于 `tests/source_provenance.json`。\n"
            "- **查表与捷径风险评估**：所有公开输入、约束与留出工况均为任务独立构造；直接查阅公开论文常数、拟合简化教材基线或忽略隐机制的朴素方法均无法通过评测门限。"
        )
        verif_note = (
            "- 作者参考解 `solution/solve.sh` 仅读取 `/app/data/` 公开输入完成独立建模与求解（无消融或自测开关混入），预期 `reward = 1.0`；空跑 `nop` 预期 `reward = 0.0`；诊断细项输出至 `/logs/verifier/breakdown.json` 与 `/logs/verifier/reward.json`。"
        )
    return f"""# {description} (`{slug}`)

## 1. Difficulty, Target Users & Task Design

本题由 **AuTask v0.3** 全自动真实真值预测与迭代加难引擎构建，归类为 **{route['category']} / {route['discipline']}**（题型：`{question_type}`，真值范式：`{truth_mode}`，学科技能：`{route['skill_name']}`），面向具备领域建模、跨工况外推与科学推断能力的科研人员与前沿科学智能体。任务要求模型仅凭 `/app/data/` 中的公开观测数据与通用科学知识完成自主建模并预测留出真实目标，将最终结果写入 {art_str}；题面刻意不提供逐步求解配方，以保留真实科研判断空间。

## 2. Ground-Truth Provenance & Anti-Lookup Assessment

{prov_block}

## 3. Environment & Network Policy

- **Harbor 1.4 独立判分**：`[verifier] environment_mode = "separate"`，求解镜像预装 `openssh-client`、`tmux`、`asciinema`、`numpy==2.1.3`、`scipy==1.14.1`；独立判分镜像仅含 `openssh-client` 与 `/tests/` 判分逻辑，与 `/app` 完全隔离。
- **联网策略（`network_mode = "public"`）**：允许访问教材、通用文档（如 `arxiv.org`、`docs.scipy.org`、`pypi.org`、`en.wikipedia.org`）及早于来源论文公开时刻（`{paper_cutoff_utc}`）的公开版本；严禁访问本题来源论文及其补充材料或复现仓库。

## 4. Reference Solution & Verification

```bash
harbor lint ./{slug}
harbor run -p ./{slug} -a oracle
harbor run -p ./{slug} -a nop
```

{verif_note}
"""


def build_tar_gz(pkg_dir: Path, out_tar: Path, slug: str) -> str:
    out_tar.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_tar.with_name(f".{out_tar.name}.{uuid4().hex}.tmp")
    with tarfile.open(tmp, "w:gz", format=tarfile.PAX_FORMAT) as tf:
        for path in sorted(pkg_dir.rglob("*")):
            if "__pycache__" in path.parts or path.suffix == ".pyc" or path.name == ".DS_Store":
                continue
            if path.is_symlink():
                raise ValueError(f"Symlink forbidden: {path}")
            arcname = f"{slug}/{path.relative_to(pkg_dir).as_posix()}"
            tf.add(path, arcname=arcname, recursive=False)
    tmp.replace(out_tar)
    return sha256_file(out_tar)


def build_zip(pkg_dir: Path, out_zip: Path, slug: str, *, extra_evidence_dir: Path | None = None) -> str:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_zip.with_name(f".{out_zip.name}.{uuid4().hex}.tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(pkg_dir.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc" or path.name == ".DS_Store":
                continue
            zf.write(path, f"{slug}/{path.relative_to(pkg_dir).as_posix()}")
        if extra_evidence_dir and extra_evidence_dir.is_dir():
            for path in sorted(extra_evidence_dir.rglob("*")):
                if path.is_file() and path.name != ".DS_Store":
                    zf.write(path, f"evidence/{slug}/{path.relative_to(extra_evidence_dir).as_posix()}")
    tmp.replace(out_zip)
    return sha256_file(out_zip)


def stage_harbor_package(
    cand_dir: Path,
    *,
    out_pkg_dir: Path,
    audit_dir: Path,
    slug: str,
    subject: str,
    question_type: str = "inverse-problem",
    solver_image: str | None = None,
    verifier_image: str | None = None,
    verifier_network_mode: str = "no-network",
    verifier_workdir: str = "/tests",
    budget_chars: int = 95000,
) -> dict:
    cand_dir = Path(cand_dir).resolve()
    mem_res = check_candidate(cand_dir, subject=subject)
    prov_res = audit_provenance_file(cand_dir / "tests" / "source_provenance.json")

    raw_toml = tomllib.loads((cand_dir / "task.toml").read_text(encoding="utf-8"))
    meta = raw_toml.get("metadata") or {}
    task_sec = raw_toml.get("task") or {}
    paper_cutoff_utc = str(meta.get("paper_cutoff_utc") or "").strip()
    cutoff_basis = str(meta.get("cutoff_basis") or "earliest_public_version").strip()
    if not paper_cutoff_utc:
        raise RuntimeError(f"{slug} missing metadata.paper_cutoff_utc in {cand_dir / 'task.toml'}")

    truth_mode = str(meta.get("truth_mode") or "synthetic_exact").strip()
    paper_type = str(meta.get("paper_type") or "").strip() or None
    ood_split_axis = str(meta.get("ood_split_axis") or "").strip() or None
    ref_min = meta.get("reference_min_reward")
    ref_max = meta.get("reference_max_reward")
    naive_max = meta.get("naive_max_reward")
    ref_gap_min = meta.get("reference_min_gap_over_naive")
    fm015_meta = meta.get("fm015") if isinstance(meta.get("fm015"), dict) else None
    if meta.get("question_type"):
        question_type = str(meta["question_type"]).strip()

    inst_text = (cand_dir / "instruction.md").read_text(encoding="utf-8")
    first_heading = next((ln.lstrip("# ").strip() for ln in inst_text.splitlines() if ln.startswith("# ")), "")
    description = first_heading or str(task_sec.get("description") or slug).strip()
    artifacts = detect_artifacts(cand_dir, raw_toml, inst_text)

    if out_pkg_dir.exists():
        shutil.rmtree(out_pkg_dir)
    out_pkg_dir.mkdir(parents=True, exist_ok=True)
    audit_dir.mkdir(parents=True, exist_ok=True)

    (out_pkg_dir / "instruction.md").write_text(inst_text, encoding="utf-8")

    # environment/
    env_dst = out_pkg_dir / "environment"
    env_dst.mkdir(parents=True, exist_ok=True)
    env_src = cand_dir / "environment"
    copy_directives: list[str] = []
    if env_src.is_dir():
        for item in sorted(env_src.iterdir()):
            if item.name in ("Dockerfile", ".DS_Store", "__pycache__"):
                continue
            if FORBIDDEN_ENV_NAME_RE.search(item.name):
                raise RuntimeError(f"Forbidden file in environment/: {item}")
            dst_item = env_dst / item.name
            if item.is_dir():
                shutil.copytree(item, dst_item, symlinks=False)
                copy_directives.append(f"COPY {item.name}/ /app/{item.name}/")
            elif item.is_file():
                shutil.copy2(item, dst_item)
                copy_directives.append(f"COPY {item.name} /app/{item.name}")

    verifier_base_layer = (
        f"FROM {PINNED_PYTHON_IMAGE}\n"
        'RUN sed -i "s|http://deb.debian.org|http://mirrors.aliyun.com|g" /etc/apt/sources.list.d/debian.sources '
        "&& apt-get update && apt-get install -y --no-install-recommends openssh-client "
        "&& rm -rf /var/lib/apt/lists/* "
        "&& install -d -m 0777 /app /app/outputs /tests\n"
    )
    solver_base_layer = (
        verifier_base_layer
        + 'RUN sed -i "s|http://deb.debian.org|http://mirrors.aliyun.com|g" /etc/apt/sources.list.d/debian.sources '
        "&& apt-get update && apt-get install -y --no-install-recommends tmux asciinema "
        "&& rm -rf /var/lib/apt/lists/* "
        "&& pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple numpy==2.1.3 scipy==1.14.1\n"
    )
    env_df = solver_base_layer + ("\n".join(copy_directives) + "\n" if copy_directives else "") + "WORKDIR /app\n"
    (env_dst / "Dockerfile").write_text(env_df, encoding="utf-8")

    # solution/
    sol_dst = out_pkg_dir / "solution"
    sol_dst.mkdir(parents=True, exist_ok=True)
    for item in sorted((cand_dir / "solution").iterdir()):
        if item.name in ("__pycache__", ".DS_Store") or item.suffix == ".pyc":
            continue
        dst_item = sol_dst / item.name
        if item.is_dir():
            shutil.copytree(item, dst_item, symlinks=False, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        elif item.is_file():
            shutil.copy2(item, dst_item)
    (sol_dst / "solve.sh").chmod(0o755)

    # tests/
    tests_dst = out_pkg_dir / "tests"
    tests_dst.mkdir(parents=True, exist_ok=True)
    verifier_files: list[str] = []
    for item in sorted((cand_dir / "tests").iterdir()):
        if item.name in ("Dockerfile", "__pycache__", ".DS_Store") or item.suffix == ".pyc":
            continue
        if item.name in ("decoys", "source_provenance.json", "truth_ceiling.json", "ground_truth_submission.json", "naive_submission.json"):
            audit_target = audit_dir / item.name
            if audit_target.exists():
                shutil.rmtree(audit_target) if audit_target.is_dir() else audit_target.unlink()
            shutil.copytree(item, audit_target, symlinks=False) if item.is_dir() else shutil.copy2(item, audit_target)
            continue
        dst_item = tests_dst / item.name
        if item.is_dir():
            shutil.copytree(item, dst_item, symlinks=False, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            verifier_files.append(f"COPY {item.name}/ /tests/{item.name}/")
        elif item.is_file():
            shutil.copy2(item, dst_item)
            verifier_files.append(f"COPY {item.name} /tests/{item.name}")
    (tests_dst / "test.sh").chmod(0o755)

    tests_df = (
        verifier_base_layer
        + ("\n".join(verifier_files) + "\n" if verifier_files else "")
        + "RUN chmod +x /tests/test.sh\n"
        + "WORKDIR /tests\n"
    )
    (tests_dst / "Dockerfile").write_text(tests_df, encoding="utf-8")

    (out_pkg_dir / "task.toml").write_text(
        build_task_toml(
            slug=slug,
            subject=subject,
            description=description,
            artifacts=artifacts,
            paper_cutoff_utc=paper_cutoff_utc,
            cutoff_basis=cutoff_basis,
            question_type=question_type,
            truth_mode=truth_mode,
            paper_type=paper_type,
            ood_split_axis=ood_split_axis,
            reference_min_reward=float(ref_min) if ref_min is not None else None,
            reference_max_reward=float(ref_max) if ref_max is not None else None,
            naive_max_reward=float(naive_max) if naive_max is not None else None,
            reference_min_gap_over_naive=float(ref_gap_min) if ref_gap_min is not None else None,
            fm015_meta=fm015_meta,
            solver_image=solver_image,
            verifier_image=verifier_image,
            verifier_network_mode=verifier_network_mode,
            verifier_workdir=verifier_workdir,
        ),
        encoding="utf-8",
    )
    (out_pkg_dir / "README.md").write_text(
        build_readme(
            slug=slug,
            subject=subject,
            description=description,
            artifacts=artifacts,
            paper_cutoff_utc=paper_cutoff_utc,
            question_type=question_type,
            truth_mode=truth_mode,
            ood_split_axis=ood_split_axis,
        ),
        encoding="utf-8",
    )

    env_audit = audit_public_environment(out_pkg_dir)
    budget = check_arena_audit_budget(out_pkg_dir, budget_chars=budget_chars)
    pkg_sha = tree_digest(out_pkg_dir)

    report = {
        "slug": slug,
        "subject": subject,
        "truth_mode": truth_mode,
        "question_type": question_type,
        "package_dir": str(out_pkg_dir),
        "package_digest": pkg_sha,
        "artifacts": artifacts,
        "memory_check": mem_res,
        "provenance_check": prov_res,
        "environment_audit": env_audit,
        "arena_audit_budget": budget,
        "static_passed": bool(mem_res["passed"] and prov_res["ok"] and env_audit["ok"]),
    }
    write_json_atomic(audit_dir / "package-report.json", report)
    return report
