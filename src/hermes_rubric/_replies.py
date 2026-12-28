"""Strict JSON decoding shared by evidence and scoring providers."""

import json
import math
import re
from typing import Any


def decode_reply(raw: str, stage: str) -> Any:
    """Decode one JSON reply, allowing a surrounding Markdown code fence."""
    def unique_fields(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError(f"Duplicate JSON field in {stage} response")
        return obj

    def finite_number(token: str) -> float:
        value = float(token)
        if not math.isfinite(value):
            raise ValueError(f"Non-finite number in {stage} response")
        return value

    if not isinstance(raw, str):
        raise ValueError(f"Expected a JSON {stage} response")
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
        raise ValueError(f"Cannot extract JSON from {stage} response") from exc
