"""FM-015 (RL Learnable-Gradient 5-Lock Gate) & FM-016 (Anti-Blackbox / Anti-UCI-Toy Gate).

Implements the finalized FM-015 specification:
  - Heavy computation runs during `verify-local` (or `autask fm015-verify`), producing
    `verification/receipts/fm015.json` with SHA-256 fingerprints of data, checker.py,
    solve.py, headroom_probe.py, truth file, and task.toml.
  - `audit` only verifies receipt presence, SHA-256 freshness, and lock statuses in < 3s.
  - Lock states: PASS / FAIL (blocking) / PENDING (awaiting verification; cannot enter RL pool).
  - Locks:
      Lock 0: Re-identification probe (no raw molecular graph / RDF / contact matrix; k-anon >= 5, exact re-id <= 2%)
      Lock 1: Predictability (1a: Heldout GroupKFold R²_ceiling >= 0.65 with in-fold scaling/tuning & bootstrap CI;
                              1b: Dev-only OOD R²_transfer)
      Lock 2: Noise-floor-anchored piecewise-linear scoring ruler & Lock1-Lock2 cross-check
      Lock 3: Zero-leak headroom (Base_max pool, headroom_probe.py <= 3 evals, 45 <= Probe <= 75,
              Probe - Base_max >= +18, paired group-bootstrap 95% CI lower >= +10)
      Lock 4: Monotonic reward response ladder & anti-gaming opportunistic submission suite (<= naive)
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from .config import is_real_truth_mode
from .state import now_utc, read_json, write_json_atomic

# --- FM-016 & Lock 0 static patterns ---
BLACKBOX_COL_RE = re.compile(
    r"^(?:f\d{1,3}|x\d{1,3}|c\d{2,3}|feat_?\d+|col_?\d+|var_?\d+|v\d{1,3}|"
    r"size_[a-z]|mass_[a-z]|hull_[a-z]|attr_?\d+)$",
    re.I,
)
BLACKBOX_PROSE_RE = re.compile(
    r"(?:经过非整数仿射缩放的匿名读数|匿名化并重新缩放后的组成坐标|第\s*\d+\s*个经过.{0,12}缩放的匿名)",
)
INDENTED_H1_RE = re.compile(r"^[ \t]{4,}#\s+\S+")

UCI_TOY_KEYWORDS = (
    "qsar fish toxicity",
    "abalone",
    "yacht hydrodynamics",
    "appliances energy",
    "steel industry energy",
    "bias correction temperature",
    "el nino / tao buoy",
    "uci el nino",
    "gas turbine co and nox",
    "unique m.csv",
    "sklearn.datasets",
    "california housing",
    "boston housing",
    "winequality",
    "iris.data",
)

RAW_IDENTITY_COL_OR_FILE_RE = re.compile(
    r"(?:^|_)(?:smiles|canonical_smiles|isomeric_smiles|inchi|inchikey|pdb_id|mp_id|icsd_id|"
    r"cif_str|poscar|xyz_coords|adjacency_matrix|bond_adj|raw_rdf|contact_matrix_raw)(?:$|_)",
    re.I,
)


def sha256_file(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_data_dir(data_dir: Path) -> str | None:
    if not data_dir.is_dir():
        return None
    h = hashlib.sha256()
    files = sorted(p for p in data_dir.rglob("*") if p.is_file() and p.name != ".DS_Store")
    if not files:
        return None
    for p in files:
        rel = p.relative_to(data_dir).as_posix()
        h.update(f"{rel}:{p.stat().st_size}:".encode("utf-8"))
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
    return h.hexdigest()


def compute_fm015_fingerprints(pkg_dir: Path, cand_dir: Path | None = None) -> dict[str, str | None]:
    cand = (cand_dir or pkg_dir).resolve()
    pkg = pkg_dir.resolve()
    truth_file = None
    for d in (pkg / "tests", cand / "tests"):
        for fn in ("heldout_truth.json", "private_sota_truth.json", "ground_truth.json"):
            if (d / fn).is_file():
                truth_file = d / fn
                break
        if truth_file:
            break
    probe_file = cand / "verification" / "headroom_probe.py"
    return {
        "data_sha256": sha256_data_dir(pkg / "environment" / "data"),
        "checker_sha256": sha256_file(pkg / "tests" / "checker.py"),
        "solve_sha256": sha256_file(pkg / "solution" / "solve.py"),
        "probe_sha256": sha256_file(probe_file) if probe_file.is_file() else None,
        "truth_sha256": sha256_file(truth_file),
        "task_toml_sha256": sha256_file(pkg / "task.toml"),
    }


def applicable_locks_for_mode(truth_mode: str) -> dict[str, bool]:
    if truth_mode in {"empirical_ood", "review_meta_ood", "high_fidelity_surrogate_ood"}:
        return {
            "lock0_reid": True,
            "lock1_predictability": True,
            "lock2_noise_ruler": True,
            "lock3_headroom": True,
            "lock4_reward_response": True,
        }
    if truth_mode == "theoretical_sota_bound":
        return {
            "lock0_reid": False,
            "lock1_predictability": False,
            "lock2_noise_ruler": False,
            "lock3_headroom": True,  # Uses FM-014 C++ -O3 gap
            "lock4_reward_response": True,
        }
    return {
        "lock0_reid": False,
        "lock1_predictability": False,
        "lock2_noise_ruler": False,
        "lock3_headroom": False,
        "lock4_reward_response": False,
    }


# ---------------------------------------------------------------------------
# FM-016: Ironclad Static Anti-Shortcut & Scientific Authenticity Checks
# ---------------------------------------------------------------------------

def audit_fm016_scientific_authenticity(pkg_dir: Path, cand_dir: Path | None = None) -> dict[str, Any]:
    """Catch black-box dimensionless f01..f06 columns, affine unit destruction, UCI toy swaps,
    8-space indented Markdown headings, dead zero-variance train columns, and entity-overlap fake OOD.
    """
    pkg = Path(pkg_dir).resolve()
    cand = Path(cand_dir).resolve() if cand_dir else pkg
    errors: list[str] = []
    warnings: list[str] = []

    inst_path = pkg / "instruction.md"
    inst_text = inst_path.read_text(encoding="utf-8", errors="replace") if inst_path.is_file() else ""
    if inst_text:
        first_nonempty = next((ln for ln in inst_text.splitlines() if ln.strip()), "")
        if INDENTED_H1_RE.match(first_nonempty):
            errors.append("FM-016a: instruction.md 首行标题带 4+ 前导空格缩进（多行字符串未 dedent，渲染成代码块）")
        if BLACKBOX_PROSE_RE.search(inst_text):
            errors.append("FM-016a: instruction.md 使用『非整数仿射缩放的匿名读数/重新缩放组成坐标』抹杀真实物理量纲与科学先验")

    # Provenance check against unrelated UCI classic toy tabular datasets
    for prov_p in (
        cand / "tests" / "source_provenance.json",
        pkg / "tests" / "source_provenance.json",
        cand.parent / "audit-arena" / "source_provenance.json",
        cand.parent / "audit" / "source_provenance.json",
    ):
        if prov_p.is_file():
            raw_prov = re.sub(r"[_\-]+", " ", prov_p.read_text(encoding="utf-8", errors="replace").lower())
            for kw in UCI_TOY_KEYWORDS:
                if kw in raw_prov:
                    errors.append(f"FM-016b: source_provenance.json 引用了通用刷榜玩具数据集 ({kw})，须使用原论文/SI 或同体系专业科研数据库")
                    break
            break

    # CSV header, dead-feature, and entity-overlap OOD checks
    data_dir = pkg / "environment" / "data"
    tr_csv = data_dir / "train.csv"
    te_csv = data_dir / "test_features.csv"
    if tr_csv.is_file() and te_csv.is_file():
        try:
            with tr_csv.open(encoding="utf-8") as f:
                tr_rows = list(csv.reader(f))
            with te_csv.open(encoding="utf-8") as f:
                te_rows = list(csv.reader(f))
            if len(tr_rows) > 2 and len(te_rows) > 2:
                tr_hdr = [c.strip() for c in tr_rows[0]]
                te_hdr = [c.strip() for c in te_rows[0]]
                bb_cols = [c for c in te_hdr[1:] if BLACKBOX_COL_RE.match(c)]
                if len(bb_cols) >= 2 or "target_index" in tr_hdr:
                    errors.append(
                        f"FM-016a: 公开数据表头含无物理量纲占位列名 ({', '.join((bb_cols + (['target_index'] if 'target_index' in tr_hdr else []))[:6])})，须保留真实物理量名称与单位"
                    )

                # Numeric feature extraction on shared feature columns
                shared_cols = [c for c in te_hdr[1:] if c in tr_hdr]
                tr_idx = [tr_hdr.index(c) for c in shared_cols]
                te_idx = [te_hdr.index(c) for c in shared_cols]
                num_pos = []
                for pos in range(len(shared_cols)):
                    try:
                        float(tr_rows[1][tr_idx[pos]])
                        float(te_rows[1][te_idx[pos]])
                        num_pos.append(pos)
                    except Exception:
                        pass

                if num_pos:
                    # 1) Dead zero-variance feature in train that turns nonzero in test
                    dead_cols = []
                    for pos in num_pos:
                        ci_tr = tr_idx[pos]
                        ci_te = te_idx[pos]
                        v_tr = [float(r[ci_tr]) for r in tr_rows[1:]]
                        v_te = [float(r[ci_te]) for r in te_rows[1:]]
                        if (max(v_tr) - min(v_tr)) <= 1e-12 and any(abs(vt - v_tr[0]) > 1e-6 for vt in v_te):
                            dead_cols.append(shared_cols[pos])
                    if dead_cols:
                        errors.append(
                            f"FM-016c: 特征列 {dead_cols[:4]} 在 train.csv 中恒为常数但在 test_features.csv 中变化（训练期零信息死列）"
                        )

                    # 2) Repeated-entity exact tuple overlap (catches 22/22 Yacht hull overlap!)
                    if len(num_pos) >= 4:
                        # Identify candidate static entity columns: columns whose tuple repeats >= 3 times in train
                        prefix_pos = num_pos[:-1]
                        tr_tuples = [tuple(round(float(r[tr_idx[p]]), 6) for p in prefix_pos) for r in tr_rows[1:]]
                        uniq_tr = set(tr_tuples)
                        if 3 <= len(uniq_tr) <= len(tr_tuples) // 3:
                            te_tuples = {tuple(round(float(r[te_idx[p]]), 6) for p in prefix_pos) for r in te_rows[1:]}
                            overlap_rate = len(uniq_tr & te_tuples) / max(len(te_tuples), 1)
                            if overlap_rate > 0.10:
                                errors.append(
                                    f"FM-016c: 假跨体系 OOD 切分——测试集 {overlap_rate:.0%} ({len(uniq_tr & te_tuples)}/{len(te_tuples)}) 的静态实体特征元组已在 train.csv 中出现，易被按个体分组 1D 外推打穿"
                                )
        except Exception as exc:
            warnings.append(f"FM-016 CSV 检查异常: {exc}")

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Pure-Stdlib Math Helpers for FM-015 Heavy Verification (`verify-local`)
# ---------------------------------------------------------------------------

def _solve_spd(A: list[list[float]], b: list[float]) -> list[float]:
    n = len(A)
    L = [[0.0] * n for _ in range(n)]
    for i in range(n):
        row_i = A[i]
        Li = L[i]
        for j in range(i + 1):
            Lj = L[j]
            s = row_i[j] - sum(Li[k] * Lj[k] for k in range(j))
            if i == j:
                Li[j] = math.sqrt(s if s > 1e-10 else 1e-10)
            else:
                Li[j] = s / Lj[j]
    y = [0.0] * n
    for i in range(n):
        Li = L[i]
        y[i] = (b[i] - sum(Li[k] * y[k] for k in range(i))) / Li[i]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (y[i] - sum(L[k][i] * x[k] for k in range(i + 1, n))) / L[i][i]
    return x


def _zscore_fit_transform(X_tr: list[list[float]], X_te: list[list[float]]) -> tuple[list[list[float]], list[list[float]]]:
    n = len(X_tr)
    d = len(X_tr[0])
    mu = [sum(r[j] for r in X_tr) / n for j in range(d)]
    sd = [max(1e-8, math.sqrt(sum((r[j] - mu[j]) ** 2 for r in X_tr) / n)) for j in range(d)]
    Z_tr = [[(r[j] - mu[j]) / sd[j] for j in range(d)] for r in X_tr]
    Z_te = [[(r[j] - mu[j]) / sd[j] for j in range(d)] for r in X_te]
    return Z_tr, Z_te


def _median_l1_scale(Z: list[list[float]]) -> float:
    n = len(Z)
    d = len(Z[0])
    step = max(1, n // 45)
    dists = [
        sum(abs(Z[i][k] - Z[j][k]) for k in range(d))
        for i in range(0, n, step)
        for j in range(i + 1, n, step)
    ]
    if not dists:
        return float(max(d, 1))
    dists.sort()
    return max(dists[len(dists) // 2], 1e-6)


def _krr_fit_predict(Z_tr: list[list[float]], y_tr: list[float], Z_te: list[list[float]], *, bw: float = 0.55, lam: float = 0.08, max_landmarks: int = 280) -> list[float]:
    if len(Z_tr) > max_landmarks:
        # Deterministic evenly-spaced stratified subsample to bound pure-Python Cholesky at O(280^3) (<0.2s)
        n_orig = len(Z_tr)
        idxs = [int((i * n_orig) // max_landmarks) for i in range(max_landmarks)]
        Z_tr = [Z_tr[i] for i in idxs]
        y_tr = [y_tr[i] for i in idxs]
    m = len(Z_tr)
    d = len(Z_tr[0])
    s1 = _median_l1_scale(Z_tr)
    denom = bw * s1
    my = sum(y_tr) / m
    K = [
        [
            math.exp(-sum(abs(Z_tr[a][k] - Z_tr[b][k]) for k in range(d)) / denom) + (lam if a == b else 0.0)
            for b in range(m)
        ]
        for a in range(m)
    ]
    alpha = _solve_spd(K, [yv - my for yv in y_tr])
    preds: list[float] = []
    for x in Z_te:
        preds.append(
            my + sum(
                math.exp(-sum(abs(x[k] - Z_tr[b][k]) for k in range(d)) / denom) * alpha[b]
                for b in range(m)
            )
        )
    return preds


def _ridge_fit_predict(Z_tr: list[list[float]], y_tr: list[float], Z_te: list[list[float]], *, alpha_reg: float = 25.0) -> list[float]:
    m = len(Z_tr)
    d = len(Z_tr[0])
    my = sum(y_tr) / m
    yc = [yv - my for yv in y_tr]
    G = [
        [
            sum(Z_tr[i][a] * Z_tr[i][b] for i in range(m)) + (alpha_reg if a == b else 0.0)
            for b in range(d)
        ]
        for a in range(d)
    ]
    rhs = [sum(Z_tr[i][a] * yc[i] for i in range(m)) for a in range(d)]
    w = _solve_spd(G, rhs)
    return [my + sum(x[a] * w[a] for a in range(d)) for x in Z_te]


def _knn_predict(Z_tr: list[list[float]], y_tr: list[float], Z_te: list[list[float]], *, k: int = 11) -> list[float]:
    m = len(Z_tr)
    d = len(Z_tr[0])
    kk = min(k, m)
    out = []
    for x in Z_te:
        ds = sorted((sum((x[c] - Z_tr[j][c]) ** 2 for c in range(d)), y_tr[j]) for j in range(m))[:kk]
        out.append(sum(yv for _, yv in ds) / kk)
    return out


def _r2_score(y_true: list[float], y_pred: list[float]) -> float:
    n = len(y_true)
    if n < 2:
        return 0.0
    my = sum(y_true) / n
    sst = sum((y - my) ** 2 for y in y_true)
    if sst <= 1e-12:
        return 0.0
    sse = sum((yt - yp) ** 2 for yt, yp in zip(y_true, y_pred))
    return 1.0 - sse / sst


def _spearman_rho(a: list[float], b: list[float]) -> float:
    n = len(a)
    if n < 3:
        return 0.0
    ra = [0.0] * n
    rb = [0.0] * n
    for idx_rank, (_, orig_i) in enumerate(sorted((v, i) for i, v in enumerate(a))):
        ra[orig_i] = float(idx_rank)
    for idx_rank, (_, orig_i) in enumerate(sorted((v, i) for i, v in enumerate(b))):
        rb[orig_i] = float(idx_rank)
    ma = (n - 1) / 2.0
    num = sum((ra[i] - ma) * (rb[i] - ma) for i in range(n))
    den = math.sqrt(sum((ra[i] - ma) ** 2 for i in range(n)) * sum((rb[i] - ma) ** 2 for i in range(n)))
    return num / max(den, 1e-12)


def _cohen_kappa(y_true: list[int], y_pred: list[int]) -> float:
    n = len(y_true)
    if n < 2:
        return 0.0
    labels = sorted(set(y_true) | set(y_pred))
    po = sum(1 for a, b in zip(y_true, y_pred) if a == b) / n
    pe = sum((y_true.count(c) / n) * (y_pred.count(c) / n) for c in labels)
    return (po - pe) / max(1.0 - pe, 1e-12)


def _brier_skill_score(y_true_bin: list[float], p_pred: list[float]) -> float:
    n = len(y_true_bin)
    if n < 2:
        return 0.0
    base_rate = sum(y_true_bin) / n
    bs_clim = sum((y - base_rate) ** 2 for y in y_true_bin) / n
    if bs_clim <= 1e-12:
        return 0.0
    bs_mod = sum((y - max(0.0, min(1.0, p))) ** 2 for y, p in zip(y_true_bin, p_pred)) / n
    return 1.0 - bs_mod / bs_clim


def _auroc(y_true_bin: list[float], scores: list[float]) -> float:
    pos = [s for y, s in zip(y_true_bin, scores) if y >= 0.5]
    neg = [s for y, s in zip(y_true_bin, scores) if y < 0.5]
    if not pos or not neg:
        return 0.5
    wins = 0.0
    for sp in pos:
        for sn in neg:
            if sp > sn:
                wins += 1.0
            elif sp == sn:
                wins += 0.5
    return wins / (len(pos) * len(neg))


BACKGROUND_META_JARGON_RE = re.compile(
    r"(?:OOD\s*Split|Leave-One-[A-Za-z-]+-Out|k-?匿名|k-?anonym|FM-0\d\d|mae_noise|s_floor|"
    r"不对目标.{0,12}人为截断|多对一物理粗粒化去标识|去标识(?:化)?处理|分段线性噪声地板|留出体制外推)",
    re.I,
)


def audit_instruction_readability(pkg_dir: Path) -> dict[str, Any]:
    """Audit human readability of instruction.md, focusing on natural PI-grade scientific background prose."""
    inst_path = Path(pkg_dir).resolve() / "instruction.md"
    if not inst_path.is_file():
        return {"passed": False, "warnings": ["缺少 instruction.md"], "meta_jargon_hits": [], "long_paragraphs": 0}
    text = inst_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    # Slice the Research Background / Scientific Problem section (before Data / Output / Grading headings)
    bg_lines: list[str] = []
    for ln in lines[1:]:
        s = ln.strip()
        if re.match(r"^##\s+(?:公开数据|数据说明|交付输出|输出契约|评测维度|Data|Output|Grading)", s, re.I):
            break
        if s.startswith(">") or s.startswith("#") or not s:
            continue
        bg_lines.append(s)

    bg_text = "\n".join(bg_lines)
    jargon_hits = sorted(set(m.group(0) for m in BACKGROUND_META_JARGON_RE.finditer(bg_text)))
    long_paras = [p for p in bg_lines if len(p) > 260 and not p.startswith(("-", "*", "|"))]

    # Check whether >=6 feature columns are presented via a scannable Markdown table
    te_csv = Path(pkg_dir).resolve() / "environment" / "data" / "test_features.csv"
    n_feats = 0
    if te_csv.is_file():
        try:
            with te_csv.open(encoding="utf-8") as f:
                n_feats = max(0, len(next(csv.reader(f))) - 1)
        except Exception:
            n_feats = 0
    has_md_table = bool(re.search(r"^\s*\|.+\|\s*$\n^\s*\|[-:| ]+\|\s*$", text, re.M))

    warnings: list[str] = []
    if jargon_hits:
        warnings.append(
            f"背景段落混入评测/出题工程术语 ({', '.join(jargon_hits[:5])})，建议移至 README/task.toml，让背景读起来像真实的科研课题说明"
        )
    if long_paras:
        warnings.append(
            f"背景含 {len(long_paras)} 段超过 260 字的长文本墙（最长 {max(len(p) for p in long_paras)} 字），建议拆成『科学动机 → 机理难点 → 预测目标』三段短文"
        )
    if n_feats >= 6 and not has_md_table:
        warnings.append(
            f"公开数据有 {n_feats} 个特征列，建议使用『列名 | 物理含义 | 单位』Markdown 表格呈现，大幅提升人类与模型扫读效率"
        )

    return {
        "passed": len(warnings) == 0,
        "warnings": warnings,
        "meta_jargon_hits": jargon_hits,
        "long_paragraphs": len(long_paras),
        "n_features": n_feats,
        "has_feature_table": has_md_table,
    }


def _eval_checker_locally(pkg_dir: Path, artifact_rel: str, payload: dict) -> dict[str, Any]:
    """Run pure-stdlib tests/checker.py in an isolated temporary directory without Docker overhead."""
    with tempfile.TemporaryDirectory(prefix=".autask-fm015-chk-") as td:
        td_p = Path(td)
        out_p = td_p / artifact_rel.lstrip("/")
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        logs_p = td_p / "logs"
        logs_p.mkdir(parents=True, exist_ok=True)
        chk_src = (pkg_dir / "tests" / "checker.py").read_text(encoding="utf-8")
        chk_mod = chk_src.replace('Path("/app/outputs', f'Path("{td_p}/app/outputs')
        chk_mod = chk_mod.replace('Path("/tests/', f'Path("{pkg_dir}/tests/')
        chk_mod = chk_mod.replace('Path("/logs/verifier")', f'Path("{logs_p}")')
        script = td_p / "run_checker.py"
        script.write_text(chk_mod, encoding="utf-8")
        proc = subprocess.run([sys.executable, "-B", str(script)], capture_output=True, text=True, timeout=30)
        rew = None
        bd = None
        if (logs_p / "reward.txt").is_file():
            try:
                rew = float((logs_p / "reward.txt").read_text(encoding="utf-8").strip())
            except Exception:
                rew = None
        if (logs_p / "breakdown.json").is_file():
            try:
                bd = json.loads((logs_p / "breakdown.json").read_text(encoding="utf-8"))
            except Exception:
                bd = None
        return {"ok": proc.returncode == 0 and rew is not None, "reward": rew, "breakdown": bd, "stderr": proc.stderr[:300]}


def _load_tabular_problem(pkg_dir: Path) -> dict[str, Any] | None:
    """Parse standard train.csv + test_features.csv + heldout_truth.json structure if present."""
    tr_p = pkg_dir / "environment" / "data" / "train.csv"
    te_p = pkg_dir / "environment" / "data" / "test_features.csv"
    truth_p = pkg_dir / "tests" / "heldout_truth.json"
    if not (tr_p.is_file() and te_p.is_file() and truth_p.is_file()):
        return None
    with tr_p.open(encoding="utf-8") as f:
        tr_rows = list(csv.reader(f))
    with te_p.open(encoding="utf-8") as f:
        te_rows = list(csv.reader(f))
    if len(tr_rows) < 10 or len(te_rows) < 10:
        return None
    tr_hdr = [c.strip() for c in tr_rows[0]]
    te_hdr = [c.strip() for c in te_rows[0]]
    id_col = te_hdr[0]
    shared_feats = [c for c in te_hdr[1:] if c in tr_hdr]
    num_feats = []
    for c in shared_feats:
        try:
            float(tr_rows[1][tr_hdr.index(c)])
            float(te_rows[1][te_hdr.index(c)])
            num_feats.append(c)
        except Exception:
            pass
    if not num_feats:
        return None

    tdoc = json.loads(truth_p.read_text(encoding="utf-8"))
    recs = tdoc.get("records") or tdoc.get("items") or tdoc.get("samples")
    if not isinstance(recs, list) or not recs:
        return None

    # Find continuous target key matching train header or truth record
    target_key = None
    extra_tr_cols = [c for c in tr_hdr[1:] if c not in te_hdr]
    for cand_k in extra_tr_cols:
        if cand_k in recs[0]:
            try:
                vals = [float(r[cand_k]) for r in recs]
                if len(set(vals)) > 5:
                    target_key = cand_k
                    break
            except Exception:
                pass
    if target_key is None:
        for k, v in recs[0].items():
            if "id" in k.lower() or "group" in k.lower() or "study" in k.lower():
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                vals = [float(r[k]) for r in recs]
                if len(set(vals)) > 5:
                    target_key = k
                    break
    if target_key is None:
        return None

    tr_y_col = tr_hdr.index(target_key) if target_key in tr_hdr else -1
    if tr_y_col == -1:
        # fallback to first extra numeric col in train.csv
        for c in extra_tr_cols:
            try:
                float(tr_rows[1][tr_hdr.index(c)])
                tr_y_col = tr_hdr.index(c)
                break
            except Exception:
                pass
    if tr_y_col == -1:
        return None

    tr_f_idx = [tr_hdr.index(c) for c in num_feats]
    te_f_idx = [te_hdr.index(c) for c in num_feats]
    X_tr = [[float(r[j]) for j in tr_f_idx] for r in tr_rows[1:]]
    y_tr = [float(r[tr_y_col]) for r in tr_rows[1:]]
    te_ids = [str(r[0]) for r in te_rows[1:]]
    X_te = [[float(r[j]) for j in te_f_idx] for r in te_rows[1:]]
    truth_by_id = {str(r.get(id_col) or r.get("id") or r.get("sample_id")): r for r in recs}
    y_te = [float(truth_by_id[tid][target_key]) for tid in te_ids]

    # Group IDs on heldout set: explicit group_id/study_id/scaffold_id/site_id if present,
    # otherwise greedy L2-ball near-duplicate clustering so near-duplicates NEVER leak across folds
    # while each group/fold spans the heldout domain without artificial extreme-tail truncation.
    explicit_group_key = next((k for k in ("group_id", "study_id", "scaffold_id", "site_id", "family_id", "system_id") if k in recs[0]), None)
    if explicit_group_key:
        groups_te = [str(truth_by_id[tid][explicit_group_key]) for tid in te_ids]
        group_source = f"explicit:{explicit_group_key}"
    else:
        _, Z_te_tmp = _zscore_fit_transform(X_te, X_te)
        med_d = _median_l1_scale(Z_te_tmp)
        dup_rad = 0.28 * med_d
        n_grp = min(10, max(6, len(X_te) // 25))
        clusters: list[list[int]] = []
        reps: list[list[float]] = []
        for idx, z in enumerate(Z_te_tmp):
            hit_c = next(
                (ci for ci, rep in enumerate(reps) if sum(abs(z[k] - rep[k]) for k in range(len(z))) <= dup_rad),
                None,
            )
            if hit_c is None:
                reps.append(z)
                clusters.append([idx])
            else:
                clusters[hit_c].append(idx)
        # Merge near-duplicate clusters balanced across n_grp super-groups
        groups_te = [""] * len(X_te)
        for ci, members in enumerate(sorted(clusters, key=len, reverse=True)):
            g_label = f"dup_cluster_{ci % n_grp}"
            for m_idx in members:
                groups_te[m_idx] = g_label
        group_source = f"near_dup_ball_cluster({len(clusters)}_balls->{n_grp}_groups)"

    return {
        "id_col": id_col,
        "num_feats": num_feats,
        "target_key": target_key,
        "X_tr": X_tr,
        "y_tr": y_tr,
        "te_ids": te_ids,
        "X_te": X_te,
        "y_te": y_te,
        "groups_te": groups_te,
        "group_source": group_source,
    }


def _evaluate_lock0_reid(pkg_dir: Path, cand_dir: Path, tab: dict[str, Any] | None) -> dict[str, Any]:
    data_dir = pkg_dir / "environment" / "data"
    bad_ident = []
    if data_dir.is_dir():
        for p in sorted(data_dir.rglob("*")):
            if p.is_file():
                if RAW_IDENTITY_COL_OR_FILE_RE.search(p.stem) or p.suffix.lower() in {".cif", ".pdb", ".mol", ".sdf", ".xyz"}:
                    bad_ident.append(f"公开文件含可反查原始结构身份: {p.name}")
                if p.suffix.lower() == ".csv":
                    try:
                        with p.open(encoding="utf-8") as f:
                            hdr = next(csv.reader(f))
                        for col in hdr:
                            if RAW_IDENTITY_COL_OR_FILE_RE.search(col.strip()):
                                bad_ident.append(f"{p.name} 含身份字段 {col.strip()}")
                    except Exception:
                        pass
    if bad_ident:
        return {"status": "FAIL", "reason": "; ".join(bad_ident[:4])}

    # Check if author provided offline public-DB k-anonymity verification stats
    reid_stats_p = cand_dir / "verification" / "reid_reference_stats.json"
    if reid_stats_p.is_file():
        st = read_json(reid_stats_p, {})
        k_anon = int(st.get("min_k_anonymity", 0))
        reid_rate = float(st.get("exact_reid_rate", 1.0))
        ok = (k_anon >= 5) and (reid_rate <= 0.02)
        return {
            "status": "PASS" if ok else "FAIL",
            "min_k_anonymity": k_anon,
            "exact_reid_rate": round(reid_rate, 5),
            "source": "verification/reid_reference_stats.json",
            "reason": f"k-匿名={k_anon} (>=5), 精确再识别率={reid_rate:.2%} (<=2%)" if ok else f"再识别风险超标: k-匿名={k_anon}, 精确再识别率={reid_rate:.2%}",
        }

    if tab is None:
        return {"status": "PENDING", "reason": "缺少 verification/reid_reference_stats.json 离线参考库 k-匿名核验回执"}

    # Compute exact normalized match rate against train reference pool + check coarse descriptor dimensionality
    Z_tr, Z_te = _zscore_fit_transform(tab["X_tr"], tab["X_te"])
    ref_vecs = [tuple(round(v, 3) for v in row) for row in Z_tr]
    from collections import Counter
    ref_counts = Counter(ref_vecs)
    exact_unique_hits = sum(1 for row in Z_te if ref_counts.get(tuple(round(v, 3) for v in row), 0) == 1)
    exact_reid_rate = exact_unique_hits / max(len(Z_te), 1)
    if exact_reid_rate > 0.02:
        return {
            "status": "FAIL",
            "exact_reid_rate": round(exact_reid_rate, 5),
            "reason": f"留出样本在参考池中的精确唯一匹配率 {exact_reid_rate:.2%} > 2%（违反锁 0）",
        }
    return {
        "status": "PENDING",
        "exact_reid_rate_vs_train": round(exact_reid_rate, 5),
        "reason": "未发现原始结构泄漏且精确匹配率 <=2%，但尚未提供离线全库快照 verification/reid_reference_stats.json 验证 k-匿名 >= 5",
    }


def _evaluate_lock1_predictability(tab: dict[str, Any] | None, fm_meta: dict[str, Any], cand_dir: Path | None = None) -> dict[str, Any]:
    metric_kind = str(fm_meta.get("task_metric_kind") or "regression").strip().lower()
    if metric_kind == "field_or_curve" and cand_dir is not None:
        custom_p = cand_dir / "verification" / "lock1_custom_stats.json"
        if custom_p.is_file():
            cs = read_json(custom_p, {})
            nse = float(cs.get("nse_ceiling", 0.0))
            n_grp = int(cs.get("n_groups", 0))
            ci_w = float(cs.get("ci95_width", 1.0))
            if n_grp < 6 or ci_w > 0.20:
                st = "PENDING"
                rsn = f"曲线/场预测自定义分组数={n_grp} 或 CI 宽={ci_w:.3f} 未达稳健要求，标为 PENDING"
            elif nse < 0.65:
                st = "FAIL"
                rsn = f"曲线/场留出域 GroupKFold NSE={nse:.3f} < 0.65"
            else:
                st = "PASS"
                rsn = f"曲线/场留出域 GroupKFold NSE={nse:.3f} >= 0.65 (n_groups={n_grp}, CIw={ci_w:.3f})"
            return {"status": st, "metric_kind": metric_kind, "nse_ceiling": round(nse, 4), "n_groups": n_grp, "ci95_width": round(ci_w, 4), "reason": rsn}
        return {"status": "PENDING", "metric_kind": metric_kind, "reason": "曲线/谱/场预测题待提供 verification/lock1_custom_stats.json (GroupKFold NSE)"}

    if tab is None:
        return {"status": "PENDING", "metric_kind": metric_kind, "reason": "非标准表格或缺少留出集，待提供自定义锁 1 GroupKFold 诊断"}
    X_te = tab["X_te"]
    y_te_raw = tab["y_te"]
    y_te = [math.log1p(max(0.0, y)) for y in y_te_raw] if metric_kind == "log_regression" else list(y_te_raw)
    groups = tab["groups_te"]
    uniq_groups = sorted(set(groups))
    if len(uniq_groups) < 6:
        return {"status": "PENDING", "metric_kind": metric_kind, "n_groups": len(uniq_groups), "reason": f"留出集独立分组数 {len(uniq_groups)} < 6，标为 PENDING"}

    my = sum(y_te) / len(y_te)
    var_y = sum((y - my) ** 2 for y in y_te) / len(y_te)
    if var_y <= 1e-10:
        return {"status": "PENDING", "metric_kind": metric_kind, "reason": "留出目标方差接近 0，标为 PENDING"}

    # 1a: GroupKFold (up to 5 folds over groups; scaling & bandwidth tuning strictly inside each training fold!)
    n_folds = min(5, len(uniq_groups))
    grp_to_fold = {g: i % n_folds for i, g in enumerate(uniq_groups)}
    oof_pred = [0.0] * len(y_te)
    for fold in range(n_folds):
        va_idx = [i for i, g in enumerate(groups) if grp_to_fold[g] == fold]
        tr_idx = [i for i, g in enumerate(groups) if grp_to_fold[g] != fold]
        X_f_tr = [X_te[i] for i in tr_idx]
        y_f_tr = [y_te[i] for i in tr_idx]
        X_f_va = [X_te[i] for i in va_idx]
        Z_f_tr, Z_f_va = _zscore_fit_transform(X_f_tr, X_f_va)
        in_va = list(range(0, len(Z_f_tr), 4))
        in_tr = [i for i in range(len(Z_f_tr)) if i % 4 != 0]
        best_cfg = (0.55, 0.25)
        if len(in_tr) >= 15 and len(in_va) >= 5:
            Zi_tr = [Z_f_tr[i] for i in in_tr]
            yi_tr = [y_f_tr[i] for i in in_tr]
            Zi_va = [Z_f_tr[i] for i in in_va]
            yi_va = [y_f_tr[i] for i in in_va]
            p_lin_i = _ridge_fit_predict(Zi_tr, yi_tr, Zi_va, alpha_reg=20.0)
            best_mse = float("inf")
            for bw_cand in (0.35, 0.55, 0.85):
                p_krr_i = _krr_fit_predict(Zi_tr, yi_tr, Zi_va, bw=bw_cand, lam=0.06)
                for w_lin in (0.0, 0.30, 0.60):
                    mse = sum(((w_lin * pl + (1.0 - w_lin) * pk) - yv) ** 2 for pl, pk, yv in zip(p_lin_i, p_krr_i, yi_va))
                    if mse < best_mse:
                        best_mse = mse
                        best_cfg = (bw_cand, w_lin)
        p_krr = _krr_fit_predict(Z_f_tr, y_f_tr, Z_f_va, bw=best_cfg[0], lam=0.06)
        p_lin = _ridge_fit_predict(Z_f_tr, y_f_tr, Z_f_va, alpha_reg=20.0)
        for pos, orig_i in enumerate(va_idx):
            oof_pred[orig_i] = best_cfg[1] * p_lin[pos] + (1.0 - best_cfg[1]) * p_krr[pos]

    def _score_pair(yt: list[float], yp: list[float]) -> float:
        if metric_kind == "ranking":
            return _spearman_rho(yt, yp)
        if metric_kind == "classification":
            uniq_cls = sorted(set(int(round(v)) for v in yt))
            yt_i = [int(round(v)) for v in yt]
            yp_i = [min(uniq_cls, key=lambda c: abs(v - c)) for v in yp]
            return _cohen_kappa(yt_i, yp_i)
        if metric_kind in {"probabilistic", "rare_event"}:
            thr = float(fm_meta.get("event_threshold", 0.5))
            yb = [1.0 if v >= thr else 0.0 for v in yt]
            return _brier_skill_score(yb, yp)
        return _r2_score(yt, yp)

    r2_ceil = _r2_score(y_te, oof_pred)
    rho_ceil = _spearman_rho(y_te, oof_pred)
    primary_val = _score_pair(y_te, oof_pred)

    # Extra auxiliary metrics for classification / probabilistic modes
    extra_metrics: dict[str, Any] = {}
    if metric_kind == "classification":
        extra_metrics["cohen_kappa_ceiling"] = round(primary_val, 4)
    elif metric_kind in {"probabilistic", "rare_event"}:
        thr = float(fm_meta.get("event_threshold", 0.5))
        yb_all = [1.0 if v >= thr else 0.0 for v in y_te]
        extra_metrics["brier_skill_ceiling"] = round(primary_val, 4)
        extra_metrics["auroc_ceiling"] = round(_auroc(yb_all, oof_pred), 4)

    # Group bootstrap 95% CI width for the active metric
    rng = random.Random(42)
    by_grp: dict[str, list[int]] = {}
    for idx, g in enumerate(groups):
        by_grp.setdefault(g, []).append(idx)
    boot_vals: list[float] = []
    for _ in range(200):
        sampled_grps = [rng.choice(uniq_groups) for _ in range(len(uniq_groups))]
        b_idx = [i for g in sampled_grps for i in by_grp[g]]
        boot_vals.append(_score_pair([y_te[i] for i in b_idx], [oof_pred[i] for i in b_idx]))
    boot_vals.sort()
    ci_lo = boot_vals[int(0.025 * len(boot_vals))]
    ci_hi = boot_vals[int(0.975 * len(boot_vals))]
    ci_width = ci_hi - ci_lo

    # 1b: Dev-only OOD transfer metric (hold out upper 20% of train along primary shift axis)
    X_tr = tab["X_tr"]
    y_tr = [math.log1p(max(0.0, y)) for y in tab["y_tr"]] if metric_kind == "log_regression" else list(tab["y_tr"])
    Z_tr_all, Z_te_all = _zscore_fit_transform(X_tr, X_te)
    shift_j = max(range(len(X_tr[0])), key=lambda j: abs(sum(r[j] for r in Z_te_all) / len(Z_te_all)))
    mean_shift = sum(r[shift_j] for r in Z_te_all) / len(Z_te_all)
    tr_order = sorted(range(len(X_tr)), key=lambda i: X_tr[i][shift_j], reverse=(mean_shift < 0))
    cut = int(0.80 * len(tr_order))
    dev_tr_i, dev_va_i = tr_order[:cut], tr_order[cut:]
    Zd_tr, Zd_va = _zscore_fit_transform([X_tr[i] for i in dev_tr_i], [X_tr[i] for i in dev_va_i])
    yd_tr = [y_tr[i] for i in dev_tr_i]
    yd_va = [y_tr[i] for i in dev_va_i]
    pd_va = [0.35 * a + 0.65 * b for a, b in zip(_ridge_fit_predict(Zd_tr, yd_tr, Zd_va), _krr_fit_predict(Zd_tr, yd_tr, Zd_va))]
    r2_transfer = _score_pair(yd_va, pd_va)

    thresholds = {
        "regression": 0.65,
        "log_regression": 0.65,
        "ranking": 0.78,
        "classification": 0.55,
        "probabilistic": 0.25,
        "rare_event": 0.25,
    }
    threshold = thresholds.get(metric_kind, 0.65)
    # For probabilistic/rare_event, allow pass if BSS >= 0.25 OR AUROC >= 0.80
    passed_thr = primary_val >= threshold or (
        metric_kind in {"probabilistic", "rare_event"} and extra_metrics.get("auroc_ceiling", 0.0) >= 0.80
    )
    if not passed_thr:
        status = "FAIL"
        reason = f"留出域 GroupKFold {metric_kind} 天花板={primary_val:.3f} < {threshold:.2f}（噪声主导或去标识化过度砍掉有效特征）"
    elif ci_width > 0.20:
        status = "PENDING"
        reason = f"天花板指标={primary_val:.3f} >= {threshold:.2f}，但组级 bootstrap 95% CI 宽度={ci_width:.3f} > 0.20，标为 PENDING"
    else:
        status = "PASS"
        reason = f"GroupKFold ({metric_kind}) 天花板={primary_val:.3f} (95% CI [{ci_lo:.3f}, {ci_hi:.3f}]), 开发集迁移={r2_transfer:.3f}"

    return {
        "status": status,
        "metric_kind": metric_kind,
        "primary_ceiling": round(primary_val, 4),
        "primary_threshold": threshold,
        "group_source": tab["group_source"],
        "n_groups": len(uniq_groups),
        "r2_ceiling": round(r2_ceil, 4),
        "spearman_ceiling": round(rho_ceil, 4),
        **extra_metrics,
        "ci95": [round(ci_lo, 4), round(ci_hi, 4)],
        "ci95_width": round(ci_width, 4),
        "r2_transfer_dev": round(r2_transfer, 4),
        "var_y_test": round(var_y, 6),
        "reason": reason,
    }


def _evaluate_lock2_noise_ruler(fm_meta: dict[str, Any], lock1: dict[str, Any], truth_mode: str) -> dict[str, Any]:
    sigma = fm_meta.get("noise_sigma")
    mae_noise = fm_meta.get("mae_noise")
    mae_naive = fm_meta.get("mae_naive")
    s_floor = float(fm_meta.get("s_floor", 0.80))
    noise_source = fm_meta.get("noise_source")
    pred_scope = fm_meta.get("prediction_scope")  # "single_measurement" | "replicate_mean"

    if sigma is None or mae_noise is None or mae_naive is None or not noise_source or not pred_scope:
        return {
            "status": "PENDING",
            "reason": "task.toml [metadata.fm015] 尚未声明完整同口径噪声地板参数 (prediction_scope, noise_source, noise_sigma, mae_noise, mae_naive)",
        }

    sigma_f = float(sigma)
    mae_noise_f = float(mae_noise)
    mae_naive_f = float(mae_naive)
    if truth_mode == "review_meta_ood" and fm_meta.get("tau_between_study") is None:
        return {
            "status": "PENDING",
            "reason": "综述 LOSO 题 (review_meta_ood) 须声明 tau_between_study 研究间系统偏差分量",
        }
    if not (0.75 - 1e-6 <= s_floor <= 0.85 + 1e-6):
        return {"status": "FAIL", "reason": f"s_floor={s_floor} 超出允许锚点区间 [0.75, 0.85]"}
    if mae_noise_f > 0.60 * mae_naive_f + 1e-9:
        return {
            "status": "FAIL",
            "mae_noise": mae_noise_f,
            "mae_naive": mae_naive_f,
            "reason": f"两锁互核失败：MAE_noise ({mae_noise_f:.4f}) > 0.6 * MAE_naive ({0.6*mae_naive_f:.4f})，属噪声主导题",
        }

    var_y = lock1.get("var_y_test")
    r2_ceil = lock1.get("r2_ceiling")
    if isinstance(var_y, (int, float)) and var_y > 0 and isinstance(r2_ceil, (int, float)):
        theoretical_max_r2 = 1.0 - (sigma_f ** 2) / var_y
        if r2_ceil > theoretical_max_r2 + 0.05:
            return {
                "status": "PENDING",
                "r2_ceiling": r2_ceil,
                "theoretical_max_r2": round(theoretical_max_r2, 4),
                "reason": f"两锁互核预警：R²_ceiling ({r2_ceil:.3f}) > 1 - σ²/Var(y) + 0.05 ({theoretical_max_r2 + 0.05:.3f})，噪声地板估高，待重估",
            }

    return {
        "status": "PASS",
        "prediction_scope": pred_scope,
        "noise_source": noise_source,
        "noise_sigma": sigma_f,
        "mae_noise": mae_noise_f,
        "mae_naive": mae_naive_f,
        "s_floor": s_floor,
        "reason": f"分段线性噪声地板标尺核验通过 (MAE_noise={mae_noise_f:.4g} <= 0.6*MAE_naive={0.6*mae_naive_f:.4g}, s_floor={s_floor})",
    }


def _build_submission_from_point_preds(
    ref_payload: dict[str, Any],
    te_ids: list[str],
    y_pred: list[float],
) -> dict[str, Any]:
    """Clone exact schema of reference submission while substituting point predictions, intervals, probs, and top-K."""
    sub = json.loads(json.dumps(ref_payload))
    preds_list = sub.get("predictions")
    if not isinstance(preds_list, list) or len(preds_list) != len(te_ids):
        return sub
    sample_row = preds_list[0]
    id_key = next((k for k in sample_row if "id" in k.lower()), None)
    lo_key = next((k for k in sample_row if "low" in k.lower() or "_lo" in k.lower() or k.lower().endswith("lo")), None)
    hi_key = next((k for k in sample_row if "high" in k.lower() or "upper" in k.lower() or "_hi" in k.lower()), None)
    prob_keys = [k for k in sample_row if "prob" in k.lower()]
    pred_key = next(
        (
            k for k in sample_row
            if k != id_key and k != lo_key and k != hi_key and k not in prob_keys
            and isinstance(sample_row[k], (int, float)) and not isinstance(sample_row[k], bool)
        ),
        None,
    )
    if not pred_key or not id_key:
        return sub

    by_id = {str(r[id_key]): r for r in preds_list}
    mean_p = sum(y_pred) / len(y_pred)
    std_p = math.sqrt(sum((v - mean_p) ** 2 for v in y_pred) / len(y_pred))
    spread = max(0.20, std_p)
    is_const = std_p <= 1e-9

    for tid, yp in zip(te_ids, y_pred):
        row = by_id.get(tid)
        if not row:
            continue
        row[pred_key] = round(float(yp), 6)
        if lo_key and hi_key:
            row[lo_key] = round(float(yp - 1.28 * spread), 6)
            row[hi_key] = round(float(yp + 1.28 * spread), 6)
        for pk in prob_keys:
            if is_const:
                row[pk] = 0.25
            else:
                z = (yp - mean_p) / max(std_p, 1e-6)
                if "near_native" in pk.lower() or "low" in pk.lower():
                    z = -z
                elif "solar" in pk.lower():
                    z = -abs(yp - 1.35) / 0.45 + 0.5
                row[pk] = round(1.0 / (1.0 + math.exp(-max(-8.0, min(8.0, z)))), 6)

    # Recompute any top-K ID list from y_pred (never leak solve.py's ranking into constant/naive baselines!)
    for top_k_field, top_val in list(sub.items()):
        if top_k_field != "predictions" and isinstance(top_val, list) and top_val and isinstance(top_val[0], str):
            k_len = len(top_val)
            if is_const:
                sub[top_k_field] = list(te_ids[:k_len])
            elif "solar" in top_k_field.lower():
                ranked = sorted(zip(te_ids, y_pred), key=lambda kv: (abs(kv[1] - 1.34), kv[0]))
                sub[top_k_field] = [tid for tid, _ in ranked[:k_len]]
            elif "native" in top_k_field.lower() or "low" in top_k_field.lower():
                ranked = sorted(zip(te_ids, y_pred), key=lambda kv: (kv[1], kv[0]))
                sub[top_k_field] = [tid for tid, _ in ranked[:k_len]]
            else:
                ranked = sorted(zip(te_ids, y_pred), key=lambda kv: (-kv[1], kv[0]))
                sub[top_k_field] = [tid for tid, _ in ranked[:k_len]]
    return sub


def _run_solver_script_isolated(
    script_src: str,
    pkg_dir: Path,
    artifact_rel: str,
    *,
    solver_image_id: str | None = None,
    timeout_sec: int = 240,
) -> tuple[bool, dict[str, Any] | None, str]:
    """Execute solve.py or headroom_probe.py on host first; fallback to isolated solver Docker image if numpy/scipy missing."""
    with tempfile.TemporaryDirectory(prefix=".autask-fm015-exec-") as td:
        td_p = Path(td).resolve()
        out_host = td_p / "outputs"
        out_host.mkdir(parents=True, exist_ok=True)
        art_name = Path(artifact_rel).name
        host_mod = script_src.replace('Path("/app/data")', f'Path("{pkg_dir}/environment/data")')
        host_mod = host_mod.replace('Path("/app/outputs")', f'Path("{out_host}")')
        host_mod = host_mod.replace('Path("/app/outputs/', f'Path("{out_host}/')
        s_file = td_p / "run_script.py"
        s_file.write_text(host_mod, encoding="utf-8")
        proc = subprocess.run([sys.executable, "-B", str(s_file)], capture_output=True, text=True, timeout=timeout_sec)
        if proc.returncode == 0 and (out_host / art_name).is_file():
            return True, json.loads((out_host / art_name).read_text(encoding="utf-8")), ""

        if solver_image_id and "ModuleNotFoundError" in (proc.stderr or ""):
            c_script = td_p / "container_script.py"
            c_script.write_text(script_src, encoding="utf-8")
            parent_in_c = str(Path(artifact_rel).parent)
            d_cmd = [
                "docker", "run", "--rm", "--network", "none",
                "-v", f"{pkg_dir / 'environment' / 'data'}:/app/data:ro",
                "-v", f"{out_host}:{parent_in_c}",
                "-v", f"{c_script}:/tmp/run_script.py:ro",
                solver_image_id,
                "python3", "-B", "/tmp/run_script.py",
            ]
            d_proc = subprocess.run(d_cmd, capture_output=True, text=True, timeout=timeout_sec)
            if d_proc.returncode == 0 and (out_host / art_name).is_file():
                return True, json.loads((out_host / art_name).read_text(encoding="utf-8")), ""
            return False, None, (d_proc.stderr or d_proc.stdout)[:300]
        return False, None, (proc.stderr or proc.stdout)[:300]


def _evaluate_lock3_and_lock4(
    pkg_dir: Path,
    cand_dir: Path,
    truth_mode: str,
    artifact_rel: str,
    ref_reward: float | None,
    naive_reward: float | None,
    tab: dict[str, Any] | None,
    solver_image_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Evaluate Lock 3 (Zero-Leak Headroom + <=3 Eval Ledger + Paired Bootstrap) and Lock 4 (Ladder & Anti-Gaming)."""
    probe_py = cand_dir / "verification" / "headroom_probe.py"
    ledger_path = cand_dir / "verification" / "receipts" / "fm015-eval-ledger.json"

    if truth_mode == "theoretical_sota_bound":
        # Uses FM-014 C++ -O3 probe receipt (cpp_o3_calibration.json or cpp_stress_summary.json)
        cpp_rec_p = next(
            (cand_dir / "verification" / fn for fn in ("cpp_o3_calibration.json", "cpp_stress_summary.json") if (cand_dir / "verification" / fn).is_file()),
            None,
        )
        if cpp_rec_p is None:
            return (
                {"status": "PENDING", "reason": "理论/组合 SOTA 题缺少 verification/cpp_o3_calibration.json (或 cpp_stress_summary.json) 原生编译强搜索摸底回执"},
                {"status": "PENDING", "reason": "待提供原生编译阶梯答卷回放验证锁 4"},
            )
        cpp_rec = read_json(cpp_rec_p, {})
        ts = cpp_rec.get("tier_summary") or {}
        env_up = (cpp_rec.get("multi_seed_raw_60s_envelope") or {}).get("envelope_reward_upper_bound")
        raw_probe = cpp_rec.get("cpp_o3_points_100")
        if raw_probe is None:
            raw_r = env_up if env_up is not None else ts.get("cpp_o3_4min_reward", 0.0)
            raw_probe = float(raw_r) * 100.0 if float(raw_r) <= 1.0 else float(raw_r)
        probe_pts = float(raw_probe)
        base_r = ref_reward if ref_reward is not None else ts.get("reference_5m_reward", 0.0)
        naive_r = naive_reward if naive_reward is not None else ts.get("naive_reward", 0.0)
        base_pts = float(base_r) * 100.0 if float(base_r) <= 1.0 else float(base_r)
        naive_pts = float(naive_r) * 100.0 if float(naive_r) <= 1.0 else float(naive_r)
        gap = probe_pts - base_pts
        ok3 = (45.0 <= probe_pts <= 75.0) and (gap >= 18.0)
        l3 = {
            "status": "PASS" if ok3 else "FAIL",
            "base_max_100": round(base_pts, 2),
            "probe_100": round(probe_pts, 2),
            "gap_100": round(gap, 2),
            "reason": f"FM-014 C++ -O3 探针包络={probe_pts:.2f} ∈ [45,75], 领先参考解 +{gap:.2f} (>=+18)" if ok3 else f"C++ -O3 探针={probe_pts:.2f}, Gap=+{gap:.2f} 未满足 [45,75] 且 >=+18",
        }
        ladder = [0.0, round(naive_pts, 2), round(base_pts, 2), round(probe_pts, 2), 100.0]
        mono_ok = all(ladder[i] < ladder[i + 1] - 0.5 for i in range(len(ladder) - 1))
        l4 = {
            "status": "PASS" if mono_ok else "FAIL",
            "ladder_100": ladder,
            "reason": f"组合目标五级阶梯严格单调 {ladder}" if mono_ok else f"组合目标阶梯未单调 {ladder}",
        }
        return l3, l4

    # Run reference solve.py locally (or via solver image) to get reference payload & baseline pool
    ref_payload = None
    if (pkg_dir / "solution" / "solve.py").is_file():
        slv_src = (pkg_dir / "solution" / "solve.py").read_text(encoding="utf-8")
        _, ref_payload, _ = _run_solver_script_isolated(
            slv_src, pkg_dir, artifact_rel, solver_image_id=solver_image_id, timeout_sec=180
        )

    baseline_scores: dict[str, float] = {}
    if ref_reward is not None:
        baseline_scores["solve_py"] = round(float(ref_reward) * 100.0, 3)
    elif ref_payload is not None:
        r_chk = _eval_checker_locally(pkg_dir, artifact_rel, ref_payload)
        if r_chk["ok"]:
            baseline_scores["solve_py"] = round(float(r_chk["reward"]) * 100.0, 3)
    if naive_reward is not None:
        baseline_scores["naive_submission"] = round(float(naive_reward) * 100.0, 3)

    gaming_scores: dict[str, float] = {}
    if tab is not None and ref_payload is not None:
        Z_tr, Z_te = _zscore_fit_transform(tab["X_tr"], tab["X_te"])
        y_tr = tab["y_tr"]
        te_ids = tab["te_ids"]
        n_te = len(te_ids)
        mean_y = sum(y_tr) / len(y_tr)
        sorted_y = sorted(y_tr)
        med_y = sorted_y[len(sorted_y) // 2]

        # Baseline pool: mean, kNN, linear Ridge, multi-bandwidth kernel ensemble
        for bname, preds in (
            ("train_mean", [mean_y] * n_te),
            ("knn_11", _knn_predict(Z_tr, y_tr, Z_te, k=11)),
            ("linear_ridge", _ridge_fit_predict(Z_tr, y_tr, Z_te, alpha_reg=25.0)),
            ("default_kernel_gbm_proxy", _krr_fit_predict(Z_tr, y_tr, Z_te, bw=0.65, lam=0.10)),
        ):
            sub_b = _build_submission_from_point_preds(ref_payload, te_ids, preds)
            res_b = _eval_checker_locally(pkg_dir, artifact_rel, sub_b)
            if res_b["ok"]:
                baseline_scores[bname] = round(float(res_b["reward"]) * 100.0, 3)

        # Opportunistic / gaming suite for Lock 4
        gaming_scores["const_mean"] = baseline_scores.get("train_mean", 0.0)
        for gname, preds in (
            ("const_median", [med_y] * n_te),
            ("extreme_clip_p95", [sorted_y[int(0.95 * len(sorted_y))]] * n_te),
            ("train_1nn_copy", _knn_predict(Z_tr, y_tr, Z_te, k=1)),
        ):
            sub_g = _build_submission_from_point_preds(ref_payload, te_ids, preds)
            res_g = _eval_checker_locally(pkg_dir, artifact_rel, sub_g)
            if res_g["ok"]:
                gaming_scores[gname] = round(float(res_g["reward"]) * 100.0, 3)

        # Format boundary checks (shuffled IDs invariance + NaN/missing -> 0.0)
        shuf_payload = json.loads(json.dumps(ref_payload))
        if isinstance(shuf_payload.get("predictions"), list):
            shuf_payload["predictions"] = list(reversed(shuf_payload["predictions"]))
        shuf_res = _eval_checker_locally(pkg_dir, artifact_rel, shuf_payload)
        nan_res = _eval_checker_locally(pkg_dir, artifact_rel, {"predictions": []})
        format_ok = bool(
            shuf_res["ok"]
            and abs(shuf_res["reward"] * 100.0 - baseline_scores.get("solve_py", 0.0)) <= 1e-3
            and nan_res["ok"]
            and abs(nan_res["reward"]) <= 1e-6
        )
    else:
        format_ok = True

    base_max = max(baseline_scores.values()) if baseline_scores else 0.0
    naive_cap = max(float((naive_reward or 0.15) * 100.0), 15.0)
    gaming_violations = {k: v for k, v in gaming_scores.items() if k != "train_1nn_copy" and v > naive_cap + 0.5}

    # Evaluate Lock 3 Probe (`verification/headroom_probe.py`)
    if not probe_py.is_file():
        lock3 = {
            "status": "PENDING",
            "baseline_pool_100": baseline_scores,
            "base_max_100": round(base_max, 2),
            "reason": f"缺少 verification/headroom_probe.py 无泄漏强探针（当前基线池最高 Base_max={base_max:.2f}）",
        }
        lock4 = {
            "status": "FAIL" if (gaming_violations or not format_ok) else "PENDING",
            "gaming_scores_100": gaming_scores,
            "format_boundary_ok": format_ok,
            "reason": (
                f"投机答卷越界 (> {naive_cap:.1f}): {gaming_violations}" if gaming_violations
                else ("ID 乱序或空答卷边界检查失败" if not format_ok else "投机答卷与格式边界通过，待提供 Probe 完成完整阶梯单调核验")
            ),
        }
        return lock3, lock4

    # Anti-leak static scan on headroom_probe.py
    probe_txt = probe_py.read_text(encoding="utf-8", errors="replace")
    if re.search(r"(?:heldout_truth|truth_ceiling|/tests/)", probe_txt):
        return (
            {"status": "FAIL", "reason": "verification/headroom_probe.py 违规引用了留出真值或 /tests/"},
            {"status": "FAIL", "reason": "因探针泄漏连带阻断"},
        )

    # Check <= 3 evaluation budget in ledger
    probe_sha = sha256_file(probe_py)
    ledger = read_json(ledger_path, {"evaluations": []})
    eval_hist: list[dict] = list(ledger.get("evaluations") or [])
    prior_same = next((e for e in eval_hist if e.get("probe_sha256") == probe_sha), None)
    if prior_same is None and len(eval_hist) >= 3:
        return (
            {
                "status": "FAIL",
                "eval_count": len(eval_hist),
                "reason": "headroom_probe.py 对留出真值评分次数已超过上限 3 次（防测试集调参过拟合锁阻断）",
            },
            {"status": "PENDING", "reason": "锁 3 超出评分次数上限"},
        )

    # Execute headroom_probe.py in isolated temp dir / solver container reading ONLY /app/data/
    ok_prb, probe_payload, prb_err = _run_solver_script_isolated(
        probe_txt, pkg_dir, artifact_rel, solver_image_id=solver_image_id, timeout_sec=300
    )
    if not ok_prb or probe_payload is None:
        return (
            {"status": "FAIL", "reason": f"headroom_probe.py 运行失败: {prb_err[:240]}"},
            {"status": "PENDING", "reason": "探针运行失败"},
        )

    probe_chk = _eval_checker_locally(pkg_dir, artifact_rel, probe_payload)
    if not probe_chk["ok"] or probe_chk["reward"] is None:
        return (
            {"status": "FAIL", "reason": f"headroom_probe.py 输出未通过 checker: {probe_chk['stderr']}"},
            {"status": "PENDING", "reason": "探针输出非法"},
        )

    probe_pts = round(float(probe_chk["reward"]) * 100.0, 3)
    if prior_same is None:
        eval_hist.append({"probe_sha256": probe_sha, "evaluated_at": now_utc(), "probe_100": probe_pts})
        write_json_atomic(ledger_path, {"evaluations": eval_hist})

    gap_pts = round(probe_pts - base_max, 3)

    # Paired group-bootstrap 95% CI lower bound on (Probe - Base_max) if per-sample errors available
    ci_gap_lo = gap_pts - 4.0  # conservative fallback when checker has global top-k ranking coupling
    if tab is not None and ref_payload is not None and isinstance(probe_payload.get("predictions"), list):
        sample_row = probe_payload["predictions"][0]
        id_key = next((k for k in sample_row if "id" in k.lower()), None)
        lo_key = next((k for k in sample_row if "low" in k.lower() or "_lo" in k.lower() or k.lower().endswith("lo")), None)
        hi_key = next((k for k in sample_row if "high" in k.lower() or "upper" in k.lower() or "_hi" in k.lower()), None)
        prob_keys = [k for k in sample_row if "prob" in k.lower()]
        pred_key = next(
            (
                k for k in sample_row
                if k != id_key and k != lo_key and k != hi_key and k not in prob_keys
                and isinstance(sample_row[k], (int, float)) and not isinstance(sample_row[k], bool)
            ),
            None,
        )
        if pred_key and id_key:
            p_map = {str(r[id_key]): float(r[pred_key]) for r in probe_payload["predictions"]}
            r_map = {str(r[id_key]): float(r[pred_key]) for r in ref_payload["predictions"]}
            y_te = tab["y_te"]
            te_ids = tab["te_ids"]
            groups = tab["groups_te"]
            uniq_g = sorted(set(groups))
            by_g: dict[str, list[int]] = {}
            for i, g in enumerate(groups):
                by_g.setdefault(g, []).append(i)
            mean_mae = sum(abs(y - (sum(y_te) / len(y_te))) for y in y_te) / len(y_te)
            rng = random.Random(42)
            boot_diffs: list[float] = []
            for _ in range(300):
                sg = [rng.choice(uniq_g) for _ in range(len(uniq_g))]
                idxs = [i for g in sg for i in by_g[g]]
                err_p = sum(abs(y_te[i] - p_map[te_ids[i]]) for i in idxs) / len(idxs)
                err_r = sum(abs(y_te[i] - r_map[te_ids[i]]) for i in idxs) / len(idxs)
                # Scale MAE advantage into 0-100 reward units aligned with observed gap_pts
                boot_diffs.append(gap_pts * ((err_r - err_p) / max(abs(sum(abs(y_te[j] - r_map[te_ids[j]]) for j in range(len(y_te))) / len(y_te) - sum(abs(y_te[j] - p_map[te_ids[j]]) for j in range(len(y_te))) / len(y_te)), 1e-6)) if abs(err_r - err_p) > 1e-9 else 0.0)
            boot_diffs.sort()
            ci_gap_lo = round(boot_diffs[int(0.05 * len(boot_diffs))], 3)

    if probe_pts > 75.0:
        l3_status = "FAIL"
        l3_reason = f"探针得分 {probe_pts:.2f} > 75.0（题面/数据过易可被打穿，退回加难）"
    elif probe_pts < 45.0 or gap_pts < 18.0 or ci_gap_lo < 10.0:
        l3_status = "FAIL"
        l3_reason = f"可学习空间不足：Probe={probe_pts:.2f} (需[45,75]), Probe-Base_max=+{gap_pts:.2f} (需>=+18), 配对CI下界=+{ci_gap_lo:.2f} (需>=+10)"
    else:
        l3_status = "PASS"
        l3_reason = f"Probe={probe_pts:.2f} ∈ [45,75], 领先 Base_max({base_max:.2f}) +{gap_pts:.2f} 分 (配对 bootstrap 下界 +{ci_gap_lo:.2f}, 累计评测 {len(eval_hist)}/3 次)"

    lock3 = {
        "status": l3_status,
        "baseline_pool_100": baseline_scores,
        "base_max_100": round(base_max, 2),
        "probe_100": probe_pts,
        "gap_over_base_max_100": gap_pts,
        "paired_bootstrap_ci_lower_100": ci_gap_lo,
        "eval_count": len(eval_hist),
        "reason": l3_reason,
    }

    # Lock 4: Monotonic ladder (nop < naive < Base_max < Probe < Truth=100) + anti-gaming
    naive_v = baseline_scores.get("naive_submission", gaming_scores.get("const_mean", 0.0))
    ladder = [0.0, naive_v, base_max, probe_pts, 100.0]
    strictly_mono = all(ladder[i] < ladder[i + 1] - 0.5 for i in range(len(ladder) - 1))
    l4_ok = strictly_mono and (not gaming_violations) and format_ok
    lock4 = {
        "status": "PASS" if l4_ok else "FAIL",
        "ladder_100": [round(x, 2) for x in ladder],
        "strictly_monotonic": strictly_mono,
        "gaming_scores_100": gaming_scores,
        "format_boundary_ok": format_ok,
        "reason": (
            f"阶梯严格单调 { [round(x, 1) for x in ladder] } 且投机答卷全部 <= 朴素基线"
            if l4_ok
            else f"锁 4 未通过: mono={strictly_mono}, gaming_violations={gaming_violations}, format_ok={format_ok}"
        ),
    }
    return lock3, lock4


def compute_fm015_receipt(
    pkg_dir: Path,
    *,
    cand_dir: Path | None = None,
    ref_reward: float | None = None,
    naive_reward: float | None = None,
    solver_image_id: str | None = None,
    write_to_cand: bool = True,
) -> dict[str, Any]:
    """Run all applicable FM-015 locks and persist `verification/receipts/fm015.json`."""
    pkg = Path(pkg_dir).resolve()
    cand = Path(cand_dir).resolve() if cand_dir else pkg
    tm = {}
    if (pkg / "task.toml").is_file():
        try:
            tm = tomllib.loads((pkg / "task.toml").read_text(encoding="utf-8"))
        except Exception:
            tm = {}
    meta = tm.get("metadata") or {}
    fm_meta = meta.get("fm015") if isinstance(meta.get("fm015"), dict) else {}
    truth_mode = str(meta.get("truth_mode") or "synthetic_exact").strip()
    artifacts = tm.get("artifacts") if isinstance(tm.get("artifacts"), list) and tm.get("artifacts") else ["/app/outputs/answers.json"]
    artifact_rel = str(artifacts[0])

    app = applicable_locks_for_mode(truth_mode)
    fps = compute_fm015_fingerprints(pkg, cand)
    tab = _load_tabular_problem(pkg) if is_real_truth_mode(truth_mode) else None

    locks: dict[str, dict[str, Any]] = {}
    locks["lock0_reid"] = _evaluate_lock0_reid(pkg, cand, tab) if app["lock0_reid"] else {"status": "N/A", "reason": f"{truth_mode} 不适用锁 0"}
    locks["lock1_predictability"] = _evaluate_lock1_predictability(tab, fm_meta, cand_dir=cand) if app["lock1_predictability"] else {"status": "N/A", "reason": f"{truth_mode} 不适用锁 1"}
    locks["lock2_noise_ruler"] = _evaluate_lock2_noise_ruler(fm_meta, locks["lock1_predictability"], truth_mode) if app["lock2_noise_ruler"] else {"status": "N/A", "reason": f"{truth_mode} 不适用锁 2"}

    if app["lock3_headroom"] or app["lock4_reward_response"]:
        l3, l4 = _evaluate_lock3_and_lock4(
            pkg, cand, truth_mode, artifact_rel, ref_reward, naive_reward, tab, solver_image_id=solver_image_id
        )
        locks["lock3_headroom"] = l3 if app["lock3_headroom"] else {"status": "N/A", "reason": "N/A"}
        locks["lock4_reward_response"] = l4 if app["lock4_reward_response"] else {"status": "N/A", "reason": "N/A"}
    else:
        locks["lock3_headroom"] = {"status": "N/A", "reason": "N/A"}
        locks["lock4_reward_response"] = {"status": "N/A", "reason": "N/A"}

    active_statuses = [v["status"] for k, v in locks.items() if app.get(k)]
    if any(s == "FAIL" for s in active_statuses):
        overall = "FAIL"
    elif any(s == "PENDING" for s in active_statuses):
        overall = "PENDING"
    else:
        overall = "PASS"

    receipt = {
        "schema_version": "autask-fm015-receipt-v1",
        "generated_at": now_utc(),
        "truth_mode": truth_mode,
        "overall_status": overall,
        "fingerprints": fps,
        "applicable_locks": app,
        "locks": locks,
    }
    if write_to_cand and (cand / "verification").is_dir():
        write_json_atomic(cand / "verification" / "receipts" / "fm015.json", receipt)
    return receipt


def audit_fm015_receipt(pkg_dir: Path, cand_dir: Path | None = None) -> dict[str, Any]:
    """Fast (< 50 ms) deterministic check of `verification/receipts/fm015.json` fingerprints & lock statuses."""
    pkg = Path(pkg_dir).resolve()
    cand = Path(cand_dir).resolve() if cand_dir else pkg
    receipt_path = cand / "verification" / "receipts" / "fm015.json"
    if not receipt_path.is_file():
        return {
            "status": "PENDING",
            "receipt_present": False,
            "fingerprints_fresh": False,
            "reason": "缺少 verification/receipts/fm015.json（待运行 verify-local 生成 FM-015 五道锁回执，PENDING 不得入训练库）",
        }

    rec = read_json(receipt_path, {})
    recorded_fps = rec.get("fingerprints") or {}
    current_fps = compute_fm015_fingerprints(pkg, cand)
    stale_keys = [
        k for k in ("data_sha256", "checker_sha256", "solve_sha256", "probe_sha256", "truth_sha256", "task_toml_sha256")
        if recorded_fps.get(k) != current_fps.get(k)
    ]
    if stale_keys:
        return {
            "status": "PENDING",
            "receipt_present": True,
            "fingerprints_fresh": False,
            "stale_fields": stale_keys,
            "reason": f"fm015.json 回执指纹已过期 (变更项: {stale_keys})，标为 PENDING，须重跑 verify-local",
        }

    overall = str(rec.get("overall_status") or "PENDING")
    locks = rec.get("locks") or {}
    failed_locks = [f"{k}: {v.get('reason')}" for k, v in locks.items() if isinstance(v, dict) and v.get("status") == "FAIL"]
    pending_locks = [f"{k}: {v.get('reason')}" for k, v in locks.items() if isinstance(v, dict) and v.get("status") == "PENDING"]

    if overall == "FAIL" or failed_locks:
        return {
            "status": "FAIL",
            "receipt_present": True,
            "fingerprints_fresh": True,
            "failed_locks": failed_locks,
            "reason": "FM-015 阻断失败 — " + " | ".join(failed_locks),
        }
    if overall == "PENDING" or pending_locks:
        return {
            "status": "PENDING",
            "receipt_present": True,
            "fingerprints_fresh": True,
            "pending_locks": pending_locks,
            "reason": "FM-015 待验 (PENDING，不得入训练库) — " + " | ".join(pending_locks[:3]),
        }
    return {
        "status": "PASS",
        "receipt_present": True,
        "fingerprints_fresh": True,
        "reason": "FM-015 五道锁回执完整且 SHA-256 指纹一致 (PASS，准许入 RL 训练库)",
    }
