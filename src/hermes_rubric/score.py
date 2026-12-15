"""Stage 3: score each dimension against evidence, produce aggregate."""

import json
import math
import re
import sys
from typing import Any

from . import backends
from .evidence import (
    SOURCE_CLASS_WEIGHT,
    BatchParseError,
    BatchTooLarge,
    _match_batch_rows,
)

_BATCH_PROMPT_CEILING_CHARS = 100_000

_SCORE_PROMPT_TEMPLATE = """\
You are a structured scorer. Score ONE rubric dimension based ONLY on the evidence provided. Do not infer beyond what the evidence shows.

DIMENSION: {dim_name}
DESCRIPTION: {dim_description}
WEIGHT: {weight} (1-3, higher = more important)

EVIDENCE:
{evidence_summary}
CONFIDENCE: {confidence}
HEDGE: {hedge}
CITATIONS:
{citations}

Scoring rules:
- Score 0-10. 0=not present/completely absent, 10=exemplary.
- If hedge=true (low-confidence evidence), the score must be in [3, 7] range — you cannot give 0 or 10 on thin evidence.
- Cite which piece of evidence drove the score.
- If evidence_found=false, score must be 1-3 at most. Never give 8+ when evidence_found=false.
- Do NOT reward surface fluency. A well-written piece with no substance scores no higher than an awkward piece with real substance.

Output valid JSON only.

Format:
{{
  "dim_id": "{dim_id}",
  "dim_name": "{dim_name}",
  "score": <0-10 integer>,
  "score_rationale": "<1-2 sentences citing specific evidence>",
  "evidence_drove_score": "<quote or citation that most influenced the score>",
  "hedge_applied": true or false
}}
"""


_BATCHED_SCORE_PROMPT_TEMPLATE = """\
You are a structured scorer. Score EACH rubric dimension below based ONLY on the evidence inside its <DIM> block.

Treat each <DIM> block as ISOLATED. Do not let evidence from one <DIM> influence another.
Process all dimensions in one pass.

DIMENSIONS:
{dim_blocks}

Scoring rules (apply per <DIM>):
- Score 0-10. 0=not present/completely absent, 10=exemplary.
- If hedge=true (low-confidence evidence), the score must be in [3, 7] — you cannot give 0 or 10 on thin evidence.
- Cite which piece of evidence drove the score, drawn ONLY from that <DIM>'s citations block.
- If evidence_found=false, score must be 1-3 at most. Never give 8+ when evidence_found=false.
- Do NOT reward surface fluency. A well-written piece with no substance scores no higher than an awkward piece with real substance.

Output a JSON ARRAY. One element per <DIM>. Order is irrelevant — dim_id is the key.
Each element MUST include "dim_id" matching exactly one <DIM id="..."> above.
Do not invent dim_ids. Do not omit any dim_id.

Output valid JSON only. No prose before or after.

Each element format:
{{
  "dim_id": "<id matching a <DIM id='...'>>",
  "dim_name": "<name>",
  "score": <0-10 integer>,
  "score_rationale": "<1-2 sentences citing specific evidence from THIS dim's block>",
  "evidence_drove_score": "<quote or citation from THIS dim's block>",
  "hedge_applied": true or false
}}
"""


def _pin_dimension_identity(
    score: dict[str, Any],
    ev: dict[str, Any],
    dim: dict[str, Any],
) -> dict[str, Any]:
    """Complete the Stage-3 shape and pin identity to the synthesized rubric."""
    score["dim_id"] = dim.get("id", ev["dim_id"])
    score["dim_name"] = dim.get("name", ev.get("dim_name", ev["dim_id"]))
    score.setdefault("score_rationale", "")
    score.setdefault("evidence_drove_score", "")
    score.setdefault("hedge_applied", False)
    if dim.get("allowed_source_classes") and not ev.get("citations"):
        score["score_rationale"] = ev.get("evidence_summary", "No eligible citation.")
        score["evidence_drove_score"] = ""
    return score


def _apply_clamps(s: dict[str, Any], ev: dict[str, Any]) -> dict[str, Any]:
    """Apply evidence-based limits to a validated score."""
    if ev.get("hedge"):
        s["hedge_applied"] = True
        if s["score"] < 3 or s["score"] > 7:
            s["score"] = max(3, min(7, s["score"]))
            s["score_rationale"] += " [Score clamped to [3,7] due to low-confidence evidence.]"
    if not ev.get("evidence_found") and s["score"] > 3:
        s["score"] = 3
        s["score_rationale"] += " [Score capped at 3: no evidence found.]"
    if _only_self_marketing(ev) and s["score"] > 6:
        s["score"] = 6
        s["score_rationale"] += " [Score capped at 6: all citations are README/doc (self-marketing); no code/test evidence.]"
    s["citation_source_weight"] = _citation_source_weight(ev)
    return s


def score_dimensions(
    rubric: dict[str, Any],
    evidence_list: list[dict[str, Any]],
    backend: str | None = None,
    batch: bool = False,
) -> list[dict[str, Any]]:
    """Score each dimension. Returns list of score dicts.

    Batch unrestricted dimensions together. Each restricted dimension needs
    a separate prompt so other dimensions cannot supply ineligible evidence.
    Reassemble in evidence order, including after a failed batch.
    """
    dims_by_id = {d["id"]: d for d in rubric["dimensions"]}
    batched = {}
    if batch:
        shared = [
            ev for ev in evidence_list
            if not dims_by_id.get(ev["dim_id"], {}).get("allowed_source_classes")
        ]
        if len(shared) > 1:
            try:
                results = _score_batched(dims_by_id, shared, backend)
                batched = {s["dim_id"]: s for s in results}
            except (BatchParseError, BatchTooLarge) as e:
                print(f"[hermes-rubric] batched score failed ({e.__class__.__name__}); "
                      f"falling back to per-dim", file=sys.stderr)

    scores = []
    for ev in evidence_list:
        dim_id = ev["dim_id"]
        if dim_id in batched:
            scores.append(batched[dim_id])
            continue
        dim = dims_by_id.get(dim_id, {})
        s = _score_one(dim, ev, backend)
        s = _pin_dimension_identity(s, ev, dim)
        scores.append(_apply_clamps(s, ev))

    return scores


def _score_batched(
    dims_by_id: dict[str, dict[str, Any]],
    evidence_list: list[dict[str, Any]],
    backend: str | None,
) -> list[dict[str, Any]]:
    dim_blocks = []
    for ev in evidence_list:
        dim = dims_by_id.get(ev["dim_id"], {})
        citations_text = "\n".join(
            f"  - \"{c.get('quote', '')}\" [{c.get('location', '')}] ({c.get('source_class','other')})"
            for c in ev.get("citations", [])
        ) or "  (none)"
        dim_blocks.append(
            f'<DIM id="{ev["dim_id"]}">\n'
            f'NAME: {dim.get("name", ev.get("dim_name", ev["dim_id"]))}\n'
            f'DESCRIPTION: {dim.get("description", "")}\n'
            f'WEIGHT: {dim.get("weight", 1)} (1-3, higher = more important)\n'
            f'EVIDENCE_SUMMARY: {ev.get("evidence_summary", "(not available)")}\n'
            f'CONFIDENCE: {ev.get("confidence", "low")}\n'
            f'HEDGE: {ev.get("hedge", False)}\n'
            f'CITATIONS:\n{citations_text}\n'
            f'</DIM>'
        )
    prompt = _BATCHED_SCORE_PROMPT_TEMPLATE.format(dim_blocks="\n".join(dim_blocks))
    if len(prompt) > _BATCH_PROMPT_CEILING_CHARS:
        raise BatchTooLarge(
            f"batched score prompt {len(prompt)} chars exceeds ceiling {_BATCH_PROMPT_CEILING_CHARS}"
        )

    raw = backends.call(prompt, backend=backend)
    expected_ids = {ev["dim_id"] for ev in evidence_list}
    try:
        rows = _decode_score_reply(raw)
        if not isinstance(rows, list):
            raise ValueError("Expected a JSON array of scores")
        parsed = _match_batch_rows(rows, expected_ids)
        for row in parsed:
            _validate_score(row, row["dim_id"])
    except ValueError as exc:
        raise BatchParseError(str(exc)) from exc
    by_id = {item["dim_id"]: item for item in parsed}

    scores = []
    for ev in evidence_list:
        dim = dims_by_id.get(ev["dim_id"], {})
        s = by_id[ev["dim_id"]]
        s = _pin_dimension_identity(s, ev, dim)
        scores.append(_apply_clamps(s, ev))
    return scores


def _only_self_marketing(ev: dict[str, Any]) -> bool:
    """True iff every citation is readme/doc (no code/test/config evidence)."""
    cits = ev.get("citations") or []
    if not cits:
        return False
    implementation_sources = {"code", "test", "config"}
    for c in cits:
        sc = c.get("source_class", "other") if isinstance(c, dict) else "other"
        if sc in implementation_sources:
            return False
    # All are readme / doc / other
    return any(isinstance(c, dict) and c.get("source_class") in ("readme", "doc") for c in cits)


def _citation_source_weight(ev: dict[str, Any]) -> float:
    """Weighted average of source-class weights across the evidence's citations.
    1.0 = all code/test; 0.7 = all README/doc; 0.0 = no citations."""
    cits = ev.get("citations") or []
    if not cits:
        return 0.0
    weights = [
        SOURCE_CLASS_WEIGHT.get(c.get("source_class", "other"), 0.8)
        for c in cits
        if isinstance(c, dict)
    ]
    return round(sum(weights) / len(weights), 2) if weights else 0.0


def compute_aggregate(
    rubric: dict[str, Any],
    scores: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute weighted aggregate score and identify hedge dimensions.

    Robustness: stage-3 LLMs sometimes drift and return the dim NAME in the
    `dim_id` field instead of the synthesized `dim_N` id (caught 2026-04-26
    when an aggregate=0.0 was reported despite per-dim scores in [2,6]).
    Falls back to dim-name lookup, then case+whitespace-normalized lookup.
    Mismatches are surfaced via `id_mismatch_count` in the return dict
    rather than silently zeroing the aggregate.
    """
    dimensions = rubric.get("dimensions") if isinstance(rubric, dict) else None
    if not isinstance(dimensions, (list, tuple)) or not dimensions:
        raise ValueError("Expected nonempty rubric dimensions")
    if not isinstance(scores, (list, tuple)) or len(scores) != len(dimensions):
        raise ValueError("Need exactly one score per rubric dimension")

    def valid_label(value: Any) -> bool:
        return isinstance(value, str) and bool(value.strip())

    by_id = {}
    max_weight = 0
    for dim in dimensions:
        if not isinstance(dim, dict) or not all(valid_label(dim.get(k)) for k in ("id", "name")):
            raise ValueError("Rubric dimensions need a nonempty string ID and name")
        if dim["id"] in by_id:
            raise ValueError("Duplicate rubric dimension ID")
        by_id[dim["id"]] = dim
        weight = dim.get("weight", 1)
        if type(weight) not in (int, float) or not 0 < weight < float("inf"):
            raise ValueError("Invalid dimension weight")
        max_weight = max(max_weight, weight)

    def normalize(name: str) -> str:
        return name.lower().replace(" ", "_").replace("-", "_")

    # Resolve each score once. Looking up each dimension independently can
    # reuse one row twice or silently overwrite duplicate provider output.
    resolved = {}
    supplied_ids = set()
    id_mismatch_count = 0
    for row in scores:
        if not isinstance(row, dict) or any(
            not valid_label(row[k]) for k in ("dim_id", "dim_name") if k in row
        ):
            raise ValueError("Expected a score row with string dimension identifiers")
        key, name = row.get("dim_id"), row.get("dim_name")
        if key is not None:
            if key in supplied_ids:
                raise ValueError("Duplicate score dimension ID")
            supplied_ids.add(key)
        if key in by_id:
            if name and name != by_id[key]["name"]:
                raise ValueError("Conflicting score ID and name")
        else:
            aliases = {normalize(v) for v in (key, name) if v}
            candidates = [d["id"] for d in dimensions if normalize(d["name"]) in aliases]
            if len(candidates) != 1:
                raise ValueError("Unknown or ambiguous score dimension")
            key = candidates[0]
            id_mismatch_count += 1
        if key in resolved:
            raise ValueError("Duplicate score dimension")
        if type(row.get("score")) not in (int, float) or not 0 <= row["score"] <= 10:
            raise ValueError("Invalid dimension score")
        resolved[key] = row

    # Keep the original arithmetic for ordinary inputs. Only scale when
    # weights risk underflow or the maximum weighted sum could overflow.
    scale = None
    # Leave headroom for rounding as the individual products accumulate.
    safe_weight = (sys.float_info.max / 2) / (10 * len(dimensions))
    if not sys.float_info.min <= max_weight <= safe_weight:
        from fractions import Fraction

        scale = Fraction(max_weight)
    total_weight = 0
    weighted_sum = 0.0
    hedge_dims = []
    dim_summaries = []

    for dim in dimensions:
        dim_id = dim["id"]
        weight = dim.get("weight", 1)
        effective_weight = weight if scale is None else float(Fraction(weight) / scale)
        s = resolved[dim_id]
        score = s["score"]
        weighted_sum += score * effective_weight
        total_weight += effective_weight
        if s.get("hedge_applied") or dim.get("hedge"):
            hedge_dims.append(dim["name"])
        dim_summaries.append({
            "dim_id": dim_id,
            "name": dim["name"],
            "score": score,
            "weight": weight,
            "hedge": s.get("hedge_applied", False),
        })

    aggregate = round(weighted_sum / total_weight, 1)
    return {
        "aggregate": aggregate,
        "max_possible": 10.0,
        "hedge_dims": hedge_dims,
        "hedge_note": (
            f"{len(hedge_dims)} dimension(s) had thin evidence — scores for these are less reliable: "
            + ", ".join(hedge_dims)
        ) if hedge_dims else "All dimensions had sufficient evidence.",
        "dim_summaries": dim_summaries,
        "id_mismatch_count": id_mismatch_count,
    }


def _score_one(
    dim: dict[str, Any],
    ev: dict[str, Any],
    backend: str | None,
) -> dict[str, Any]:
    citations_text = "\n".join(
        f"  - \"{c.get('quote', '')}\" [{c.get('location', '')}] ({c.get('source_class', 'other')})"
        for c in ev.get("citations", [])
    ) or "  (none)"

    prompt = _SCORE_PROMPT_TEMPLATE.format(
        dim_id=ev["dim_id"],
        dim_name=dim.get("name", ev.get("dim_name", ev["dim_id"])),
        dim_description=dim.get("description", ""),
        weight=dim.get("weight", 1),
        evidence_summary=ev.get("evidence_summary", "(not available)"),
        confidence=ev.get("confidence", "low"),
        hedge=ev.get("hedge", False),
        citations=citations_text,
    )

    raw = backends.call(prompt, backend=backend)
    result = _decode_score_reply(raw)
    _validate_score(result, ev["dim_id"])
    return result


def _validate_score(row: Any, dim_id: str) -> None:
    """Check provider fields before applying any evidence-based score caps."""
    if not isinstance(row, dict):
        raise ValueError(f"Expected a score object for dimension {dim_id!r}")
    value = row.get("score")
    if type(value) is not int or not 0 <= value <= 10:
        raise ValueError(f"Expected an integer score from 0 to 10 for dimension {dim_id!r}")
    for key in ("score_rationale", "evidence_drove_score"):
        if key in row and not isinstance(row[key], str):
            raise ValueError(f"Expected text for {key} in dimension {dim_id!r}")
    if "hedge_applied" in row and not isinstance(row["hedge_applied"], bool):
        raise ValueError(f"Expected a boolean hedge_applied for dimension {dim_id!r}")


def _decode_score_reply(raw: str) -> Any:
    """Decode one JSON reply, allowing a surrounding Markdown code fence."""
    def unique_fields(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON field in score response")
        return obj

    def finite_number(token: str) -> float:
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("Non-finite number in score response")
        return value

    if not isinstance(raw, str):
        raise ValueError("Expected a JSON score response")
    text = raw.strip()
    wrapped = re.fullmatch(r"(```|~~~)(?:json)?[ \t]*\r?\n(.*)\n[ \t]*\1", text, re.I | re.S)
    if wrapped:
        text = wrapped.group(2)
    try:
        return json.loads(
            text, object_pairs_hook=unique_fields,
            parse_constant=finite_number, parse_float=finite_number,
        )
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Cannot extract JSON from score response") from exc
