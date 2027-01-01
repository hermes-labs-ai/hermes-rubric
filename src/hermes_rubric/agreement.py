"""Descriptive agreement on binned dimension scores.

The two runs can share the same mistake. Agreement establishes neither
independence nor correctness. Validate available identities before comparing.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def _bin_score(score: float | int) -> int:
    """Bin a 0-10 score to integer category. Clamp out-of-range values."""
    try:
        v = int(round(float(score)))
    except (TypeError, ValueError):
        raise ValueError(f"Non-numeric score: {score!r}")
    if v < 0:
        return 0
    if v > 10:
        return 10
    return v


def _scores_by_name(run: dict[str, Any], label: str) -> dict[str, int]:
    """Extract {dim_name: binned_score} from a hermes-rubric run dict."""
    out: dict[str, int] = {}
    supplied_ids = set()
    for entry in run.get("per_dim_scores", []):
        if not isinstance(entry, dict):
            continue
        name = entry.get("dim_name") or entry.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        if "score" not in entry:
            continue
        if name in out:
            raise ValueError(f"Duplicate scored dimension name {name!r} in {label}.")
        if "dim_id" in entry:
            key = entry["dim_id"]
            if not isinstance(key, str) or not key.strip():
                raise ValueError(f"Invalid scored dimension ID in {label}.")
            if key in supplied_ids:
                raise ValueError(f"Duplicate scored dimension ID in {label}.")
            supplied_ids.add(key)
        value = entry["score"]
        if type(value) not in (float, int) or not 0 <= value <= 10:
            raise ValueError(f"Invalid score in {label} for {name!r}")
        out[name] = _bin_score(value)
    return out


def _pairwise_kappa(a: list[int], b: list[int], categories: int = 11) -> float | None:
    """Return None when the marginals force agreement (zero denominator)."""
    if len(a) != len(b):
        raise ValueError(f"Length mismatch: {len(a)} vs {len(b)}")
    n = len(a)
    if n == 0:
        raise ValueError("Cannot compute kappa over zero items")

    # Observed agreement
    agree = sum(1 for x, y in zip(a, b) if x == y)

    # Expected agreement by chance: sum over categories of P(rater1=k)*P(rater2=k)
    counts_a = [0] * categories
    counts_b = [0] * categories
    for x in a:
        counts_a[x] += 1
    for y in b:
        counts_b[y] += 1
    expected = sum(x * y for x, y in zip(counts_a, counts_b))
    denominator = n * n - expected
    return (agree * n - expected) / denominator if denominator else None


def _identity(run: dict[str, Any]) -> dict[str, str | None]:
    receipt = run.get("receipt", {})
    inputs = receipt.get("inputs", {})
    pipeline = receipt.get("pipeline", {})
    digest = pipeline.get("stage_1_rubric_hash_sha256")
    for field in ("stage_1_rubric_dimensions", "stage_2_evidence_items", "stage_3_scores"):
        if field in pipeline and pipeline[field] != len(run["per_dim_scores"]):
            raise ValueError("Dimension count differs from its receipt")
    if "rubric" in run:
        from .receipt import rubric_hash

        rubric = run["rubric"]
        actual = rubric_hash(rubric)
        if digest is not None and actual != digest:
            raise ValueError("Rubric differs from its receipt")
        digest = actual
        planned = [(d["id"], d["name"]) for d in rubric["dimensions"]]
        observed = [(s["dim_id"], s["dim_name"]) for s in run["per_dim_scores"]]
        if len(set(k for k, _ in planned)) != len(planned) or sorted(planned) != sorted(observed):
            raise ValueError("Scored dimensions differ from the rubric")
        if "evidence_citations" in run:
            ids = [e["dim_id"] for e in run["evidence_citations"]]
            if sorted(ids) != sorted(key for key, _ in planned):
                raise ValueError("Evidence dimensions differ from the rubric")
    identity = {
        "target": inputs.get("target_hash_sha256"),
        "rubric": digest,
        "context": inputs.get("context_hash_sha256"),
        "source_layout": inputs.get("source_layout_sha256"),
    }
    for value in identity.values():
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError("Malformed input identity")
    return identity


def cohens_kappa(
    run1: dict[str, Any],
    run2: dict[str, Any],
    *,
    warn_stream=sys.stderr,
) -> dict[str, Any]:
    """Compute Cohen's kappa between two hermes-rubric runs.

    Raises ``ValueError`` if either run repeats a scored dimension name.

    Returns a dict with:
      - ``per_dimension``: list of {dim_name, score_run1, score_run2} for
        each matched dimension (kappa is a corpus-level metric, but we
        surface the matched pairs so callers can inspect disagreement).
      - ``mean_kappa``: null for incomplete overlap or a zero denominator.
      - ``matched_kappa``: descriptive estimate on just the overlap, if defined.
      - ``matched_dims``: count of dimensions present in both runs.
      - ``unmatched_run1`` / ``unmatched_run2``: dim_names present in one
        run but not the other. A non-empty list emits a stderr warning.
      - ``categories``: 11 (0..10 integer bins).
    """
    s1 = _scores_by_name(run1, "run1")
    s2 = _scores_by_name(run2, "run2")

    identities = {}
    first, second = _identity(run1), _identity(run2)
    # _identity checked each full payload against its own receipt. Reusing
    # the same rubric through assess() changes only its provenance label.
    if "rubric" in run1 and "rubric" in run2:
        from .receipt import rubric_hash

        for run, identity in ((run1, first), (run2, second)):
            measuring = dict(run["rubric"])
            measuring.pop("rubric_source", None)
            identity["rubric"] = rubric_hash(measuring)
    for field, left in first.items():
        right = second[field]
        if left and right and left != right:
            raise ValueError(f"Different {field} hashes")
        identities[field] = "matching" if left and right else "unknown"

    matched = sorted(set(s1.keys()) & set(s2.keys()))
    only1 = sorted(set(s1.keys()) - set(s2.keys()))
    only2 = sorted(set(s2.keys()) - set(s1.keys()))

    if (only1 or only2) and warn_stream is not None:
        warn_stream.write(
            "[hermes-rubric] WARNING: rubric dimensions differ between runs — "
            f"{len(matched)} matched, {len(only1)} only in run1, "
            f"{len(only2)} only in run2. Kappa computed over matched dims only.\n"
        )

    if not matched:
        raise ValueError(
            "No matching dimensions between runs. Cohen's kappa requires "
            "at least one shared dim_name."
        )

    a = [s1[name] for name in matched]
    b = [s2[name] for name in matched]
    kappa = _pairwise_kappa(a, b)
    estimate = None if kappa is None else round(kappa, 4)
    limitations = []
    if kappa is None:
        limitations.append("undefined_constant_marginals")
    if bool(first["source_layout"]) != bool(second["source_layout"]):
        limitations.append("missing_source_layout")
    if only1 or only2:
        limitations.append("partial_overlap")
    if len(s1) != len(run1["per_dim_scores"]) or len(s2) != len(run2["per_dim_scores"]):
        limitations.append("unscored_rows")

    for run in (run1, run2):
        recorded = run.get("receipt", {}).get("pipeline", {}).get("coverage")
        coverage = run.get("coverage", recorded)
        if recorded is not None and recorded != coverage:
            raise ValueError("Coverage differs from its receipt")
        if coverage is not None and coverage.get("status") != "complete":
            if "incomplete_target_coverage" not in limitations:
                limitations.append("incomplete_target_coverage")

    per_dim = [
        {"dim_name": name, "score_run1": s1[name], "score_run2": s2[name]}
        for name in matched
    ]

    return {
        "mean_kappa": None if limitations else estimate,
        "matched_kappa": estimate,
        "observed_agreement": sum(x == y for x, y in zip(a, b)) / len(a),
        "limitations": limitations,
        "identity": identities,
        "scope": "Binned score agreement only. Correctness and independence are untested.",
        "matched_dims": len(matched),
        "unmatched_run1": only1,
        "unmatched_run2": only2,
        "per_dimension": per_dim,
        "categories": 11,
    }


def kappa_from_paths(run1_path: str, run2_path: str) -> dict[str, Any]:
    """Load two hermes-rubric JSON outputs and compute their kappa.

    Both files are read as UTF-8: they are JSON written by this project, whose dimension
    names may be any script, so the host's locale encoding must not decide what they hold.
    """
    def unique(pairs):
        if len(pairs) != len(dict(pairs)):
            raise ValueError("Duplicate JSON key in assessment")
        return dict(pairs)

    r1 = json.loads(Path(run1_path).expanduser().read_text(encoding="utf-8"), object_pairs_hook=unique)
    r2 = json.loads(Path(run2_path).expanduser().read_text(encoding="utf-8"), object_pairs_hook=unique)
    return cohens_kappa(r1, r2)


def main(argv: list[str] | None = None) -> int:
    """`hermes-rubric kappa` subcommand entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="hermes-rubric kappa",
        description="Cohen's kappa between two hermes-rubric runs.",
    )
    parser.add_argument("--run1", required=True, help="First run's JSON output")
    parser.add_argument("--run2", required=True, help="Second run's JSON output")
    parser.add_argument("--out", default=None, help="Write kappa report JSON here (default: stdout)")
    args = parser.parse_args(argv)

    try:
        report = kappa_from_paths(args.run1, args.run2)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    payload = json.dumps(report, indent=2)
    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload)
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
