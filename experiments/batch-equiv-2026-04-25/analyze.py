"""Audit the committed batch experiment roster. No equivalence decision is fitted here."""

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from hermes_rubric.agreement import _pairwise_kappa  # noqa: E402

BACKENDS = {"google-gemini": "gemini", "dashscope-qwen": "qwen", "claude-cli": "claude"}
FIELDS = (
    "target_id",
    "mode",
    "sub_exp",
    "rep",
    "aggregate",
    "fallback_used",
    "n_backend_calls",
    "tool_version",
    "backend_label",
    "started_at",
)


def unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


def wrong_evidence_ids(rubric, evidence):
    if not isinstance(evidence, list) or not all(
        isinstance(e, dict) and isinstance(e.get("dim_id"), str) for e in evidence
    ):
        return True
    expected = [d["id"] for d in rubric["dimensions"]]
    return not expected or len(set(expected)) != len(expected) or (
        Counter(expected) != Counter(e["dim_id"] for e in evidence)
    )


def fixtures(experiment):
    mismatches = []
    for family in sorted(BACKENDS.values()):
        for target in ("T1", "T2", "T3", "T4", "T5"):
            folder = experiment / "frozen" / family / target
            if wrong_evidence_ids(
                read(folder / "rubric.json"), read(folder / "evidence.json")
            ):
                mismatches.append(f"{family}/{target}")
    return {"equivalence": "not established", "evidence_roster_mismatches": mismatches}


def problems(run, fixture):
    rubric = read(fixture / "rubric.json")
    if digest(rubric) != run["rubric_hash"]:
        yield "rubric_mismatch"
    if run["sub_exp"] == "main_a":
        evidence = read(fixture / "evidence.json")
        if digest(evidence) != run["evidence_hash"]:
            yield "evidence_mismatch"
    else:
        # main_b collected evidence independently in each arm.
        evidence = run.get("evidence")
    if wrong_evidence_ids(rubric, evidence):
        yield "wrong_evidence_roster"
    if not run["model_id"] or not run["prompt_template_hashes"]:
        yield "missing_identity"
    if run.get("parse_failures") or run["fallback_used"]:
        yield "fallback_or_parse_failure"
    dims = {d["id"]: d for d in rubric["dimensions"]}
    scores = {s["dim_id"]: s for s in run["scores"]}
    summaries = {s["dim_id"]: s for s in run["dim_summaries"]}
    if len(scores) != len(run["scores"]):
        yield "duplicate_score_ids"
    if not summaries:
        yield "empty_aggregate"
    if len(run["dim_summaries"]) < len(dims):
        yield "short_aggregate"
    if not dims or len(dims) != len(rubric["dimensions"]):
        yield "invalid_rubric"
        return
    if scores.keys() != dims.keys() or len(scores) != len(run["scores"]):
        yield "wrong_score_roster"
        return
    if summaries.keys() != dims.keys() or len(summaries) != len(run["dim_summaries"]):
        yield "wrong_summary_roster"
        return
    total = weight = 0
    for key, d in dims.items():
        s = scores[key]
        if (
            s["dim_name"] != d["name"]
            or type(s["score"]) is not int
            or not 0 <= s["score"] <= 10
            or type(s["hedge_applied"]) is not bool
        ):
            yield "invalid_score"
            return
        if summaries[key] != dict(
            dim_id=key,
            name=d["name"],
            weight=d["weight"],
            score=s["score"],
            hedge=s["hedge_applied"],
        ):
            yield "summary_mismatch"
            return
        total += s["score"] * d["weight"]
        weight += d["weight"]
    if round(total / weight, 1) != run["aggregate"]:
        yield "aggregate_mismatch"


def audit(experiment, archive, phase=None):
    groups = defaultdict(lambda: defaultdict(list))
    errors = Counter()
    seen = set()
    counts = Counter()
    with (experiment / "RUNS-MANIFEST.csv").open() as stream:
        for row in csv.DictReader(stream):
            part = row["sub_exp"]
            if part == "pilot" or (phase and part != phase):
                continue
            path = (archive / row["path"]).resolve()
            if (
                part not in ("main_a", "main_b")
                or path.parent != archive.resolve() / "runs" / part
                or path in seen
            ):
                raise ValueError("invalid or repeated manifest path")
            seen.add(path)
            r = read(path)
            if any(str(r[k]) != row[k] for k in FIELDS):
                raise ValueError(f"manifest mismatch at {row['path']}")
            mode = r["mode"]
            if (
                mode not in ("batched", "per_dim")
                or not re.fullmatch("T[1-5]", r["target_id"])
                or r["backend_label"].endswith("+batch") != (mode == "batched")
                or type(r["fallback_used"]) is not bool
            ):
                raise ValueError("invalid run metadata")
            tag = BACKENDS[r["backend"]]
            issues = list(problems(r, experiment / "frozen" / tag / r["target_id"]))
            errors.update(issues)
            counts["runs"] += 1
            counts["flagged_runs"] += bool(issues)
            if mode == "batched":
                counts["batched_runs"] += 1
                counts["batched_fallbacks"] += r["fallback_used"]
            # Count repeats before any exclusions. Never select a convenient retry.
            groups[(tag, part, r["target_id"], r["rep"])][mode].append((r, issues))
    if not seen:
        raise ValueError("empty roster")
    pairs = []
    for key, modes in sorted(groups.items()):
        if any(len(rows) != 1 for rows in modes.values()):
            counts["ambiguous_groups"] += 1
            continue
        if len(modes) != 2:
            counts["unpaired_groups"] += 1
            continue
        (x, ex), (y, ey) = modes["per_dim"][0], modes["batched"][0]
        if ex or ey:
            counts["flagged_groups"] += 1
            continue
        if x["backend_label"] + "+batch" != y["backend_label"] or any(
            x[k] != y[k]
            for k in (
                "model_id",
                "tool_version",
                "prompt_template_hashes",
                "rubric_hash",
            )
        ):
            counts["mismatched_groups"] += 1
            continue
        a, b = [sorted(r["scores"], key=lambda s: s["dim_id"]) for r in (x, y)]
        pair = dict(
            group=key,
            dimensions=len(a),
            aggregate_delta=round(y["aggregate"] - x["aggregate"], 1),
        )
        for field in ("score", "hedge_applied"):
            left, right = ([s[field] for s in scores] for scores in (a, b))
            pair[field + "_matches"] = sum(u == v for u, v in zip(left, right))
            pair[field + "_kappa"] = _pairwise_kappa(left, right)
        pairs.append(pair)
    return dict(
        equivalence="not established",
        scope="Descriptive pairs only. No mixed-effects interval or gate decision.",
        counts=dict(counts, descriptive_pairs=len(pairs)),
        run_issues=errors,
        pairs=pairs,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive", type=Path, default=HERE, help="Directory containing private runs/"
    )
    parser.add_argument("--phase", choices=["main_a", "main_b"])
    parser.add_argument(
        "--fixtures-only",
        action="store_true",
        help="Check committed inputs without private runs",
    )
    args = parser.parse_args()
    try:
        report = (
            fixtures(HERE)
            if args.fixtures_only
            else audit(HERE, args.archive, args.phase)
        )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        ArithmeticError,
    ) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))
    return 2  # No acceptance decision can be based on this diagnostic.


if __name__ == "__main__":
    sys.exit(main())
