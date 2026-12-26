"""Stage 2: collect per-dimension evidence with explicit hedge annotation."""

import posixpath
import re
import sys
from pathlib import Path
from typing import Any, NamedTuple

from . import backends
from ._replies import decode_reply


class BatchParseError(ValueError):
    """Raised when a batched LLM response cannot be parsed into a dim_id-keyed array."""


class BatchTooLarge(ValueError):
    """Raised when a batched prompt would exceed the safe context ceiling."""


# Conservative input-side ceiling. Per-backend tuning lives in backends.py future work.
_BATCH_PROMPT_CEILING_CHARS = 100_000

DEFAULT_TARGET_WINDOW_BYTES = 8000

# File roles are provenance hints. A test file alone cannot prove a test ran.
SOURCE_CLASSES = ("code", "test", "config", "readme", "doc", "other")

SOURCE_CLASS_WEIGHT = {
    "code": 1.0,
    "test": 1.0,
    "config": 0.9,
    "doc": 0.7,
    "readme": 0.7,
    "other": 0.8,
}

_README_PAT = re.compile(r"^(readme|changelog|contributing|code_of_conduct)\b", re.I)
_CODE_PAT = re.compile(r"\.(py|js|ts|go|rs|java|c|cpp|h|rb)$", re.I)
_CONFIG_PAT = re.compile(r"(^setup\.cfg|\.ya?ml|\.toml|\.json|^Dockerfile|^\.env)$", re.I)
_MARKDOWN_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.M)
_NUMBERED_SECTION = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+")


class SourceSpan(NamedTuple):
    """File body in the loader's joined text, in character offsets."""
    name: str
    start: int
    end: int


class _Section(NamedTuple):
    location: str
    text: str
    source_class: str


def classify_source(location: str) -> str:
    """Classify a source path (optionally with a line number), never a heading."""
    if not location:
        return "other"
    logical_path = re.sub(r":\d+(?:-\d+)?$", "", location.replace("\\", "/"))
    path = Path(posixpath.normpath(logical_path).lower())
    name = path.name
    if _README_PAT.match(name):
        return "readme"
    if (name in {"agents.md", "intent.md", "llms.txt"} or name.endswith(".rst")
            or {"doc", "docs"}.intersection(path.parts[:-1])):
        return "doc"
    if _CONFIG_PAT.search(name):
        return "config"
    if _CODE_PAT.search(name):
        if ({"test", "tests"}.intersection(path.parts[:-1])
                or name.startswith("test_") or path.stem.endswith("_test")):
            return "test"
        return "code"
    return "other"


_EVIDENCE_PROMPT_TEMPLATE = """\
You are an evidence collector. Your job: find observable evidence in the target content for ONE rubric dimension.

DIMENSION: {dim_name}
DESCRIPTION: {dim_description}
EVIDENCE INSTRUCTIONS: {evidence_instructions}

TARGET CONTENT (excerpt, may be truncated):
---
{target_content}
---

Instructions:
- Cite specific, observable evidence. Quote exact short passages (≤30 words).
- If you cannot find clear evidence for this dimension, say so explicitly — do NOT invent.
- Mark confidence as: "high" (clear direct evidence found), "medium" (indirect or partial evidence), or "low" (little or no observable evidence).
- If confidence is "low", set hedge=true.
- Do NOT score yet. Evidence collection only.

Output valid JSON only. No prose before or after.

Only quote target text inside a section. The runtime assigns the source class.
Each citation MUST include `evidence_id`, copied exactly from the enclosing
`<SECTION id="...">` block. The runtime, not your `location` text, resolves
the canonical location from this ID.

Output valid JSON only. No prose before or after.

Format:
{{
  "dim_id": "{dim_id}",
  "evidence_found": true or false,
  "confidence": "high" | "medium" | "low",
  "hedge": false,
  "citations": [
    {{"quote": "<exact short quote>", "evidence_id": "<SECTION id>", "location": "<optional human note>"}}
  ],
  "evidence_summary": "<1-2 sentence summary of what the evidence shows>"
}}
"""


_BATCHED_EVIDENCE_PROMPT_TEMPLATE = """\
You are an evidence collector. For EACH dimension below, find observable evidence in the target content.

Treat each <DIM> block as ISOLATED. Evidence relevant to one dimension must NOT influence another.
Process all dimensions in one pass.

TARGET CONTENT (excerpt, may be truncated):
---
{target_content}
---

DIMENSIONS:
{dim_blocks}

Instructions:
- For each <DIM>, cite specific, observable evidence. Quote exact short passages (<=30 words).
- If you cannot find clear evidence for a given dimension, say so explicitly for THAT dimension — do NOT invent.
- Mark confidence per dimension: "high" (clear direct evidence), "medium" (indirect/partial), "low" (little/none).
- If confidence is "low", set hedge=true.
- Do NOT score yet. Evidence collection only.

Only quote target text inside a section. The runtime assigns the source class.
Each citation MUST include `evidence_id`, copied exactly from its enclosing
`<SECTION id="...">` block. The runtime resolves canonical locations from IDs.

Output a JSON ARRAY. One element per <DIM>. Order is irrelevant — dim_id is the key.
Each element MUST include "dim_id" matching exactly one <DIM id="..."> above.
Do not invent dim_ids. Do not omit any dim_id.

Output valid JSON only. No prose before or after.

Each element format:
{{
  "dim_id": "<id matching a <DIM id='...'>>",
  "evidence_found": true or false,
  "confidence": "high" | "medium" | "low",
  "hedge": false,
  "citations": [
    {{"quote": "<short quote>", "evidence_id": "<SECTION id>", "location": "<optional human note>"}}
  ],
  "evidence_summary": "<1-2 sentence summary>"
}}
"""


def collect_evidence(
    rubric: dict[str, Any],
    target_content: str,
    target_path: str,
    backend: str | None = None,
    batch: bool = False,
    target_window_bytes: int = DEFAULT_TARGET_WINDOW_BYTES,
    source_spans: tuple[SourceSpan, ...] | None = None,
) -> list[dict[str, Any]]:
    """Collect evidence for each rubric dimension. Returns list of evidence dicts.

    If batch=True, attempt one LLM call for all dimensions; fall back to per-dim
    on parse failure or oversize prompt. Result order matches rubric dim order
    via dim_id-keyed reassembly regardless of mode. ``target_window_bytes`` is
    the single Stage-2 visibility limit in both modes.
    """
    dims = []
    for dim in rubric.get("dimensions", []):
        if allowed := dim.get("allowed_source_classes"):
            instructions = dim["evidence_instructions"]
            dim = dict(dim, evidence_instructions=(
                f"{instructions} Cite only these source classes: {', '.join(allowed)}."
            ))
        dims.append(dim)
    evidence_text, pointer_locations = _prepare_evidence(
        target_content, target_window_bytes, target_path, source_spans
    )

    if batch and len(dims) > 1:
        try:
            return _collect_batched(
                dims,
                evidence_text,
                backend,
                pointer_locations,
            )
        except (BatchParseError, BatchTooLarge) as e:
            print(f"[hermes-rubric] batched evidence failed ({e.__class__.__name__}); "
                  f"falling back to per-dim", file=sys.stderr)

    evidence_list = []
    for dim in dims:
        ev = _collect_one(
            dim,
            evidence_text,
            backend,
            pointer_locations,
        )
        evidence_list.append(ev)
    return evidence_list


def _utf8_prefix(text: str, window_bytes: int) -> tuple[str, bool]:
    """Return the largest UTF-8-safe prefix within ``window_bytes``."""
    encoded = text.encode("utf-8")
    if len(encoded) <= window_bytes:
        return text, False
    return encoded[:window_bytes].decode("utf-8", errors="ignore"), True


def _prepare_evidence(
    target_content: str,
    target_window_bytes: int,
    target_path: str,
    source_spans: tuple[SourceSpan, ...] | None,
) -> tuple[str, dict[str, _Section]]:
    """Window once, then expose pointers only for visible source characters."""
    if (
        isinstance(target_window_bytes, bool)
        or not isinstance(target_window_bytes, int)
        or target_window_bytes < 1
    ):
        raise ValueError("target_window_bytes must be a positive integer")
    excerpt, truncated = _utf8_prefix(target_content, target_window_bytes)
    parts: list[str] = []
    sections: dict[str, _Section] = {}
    directory = source_spans is not None
    if source_spans is None:
        source_spans = (SourceSpan(target_path, 0, len(excerpt)),)
    cursor = 0
    for index, span in enumerate(source_spans, 1):
        parts.append(excerpt[cursor:span.start])
        if span.start >= len(excerpt):
            cursor = len(excerpt)
            break
        body = excerpt[span.start:span.end]
        prefix = f"F{index}:" if len(source_spans) > 1 else ""
        location = f"{span.name} — " if directory else ""
        source = str(Path(target_path) / span.name) if directory else span.name
        source_class = classify_source(source)
        # Identify each body without exposing the source path or adding citable text.
        parts.append(f"SOURCE CLASS: {source_class}\n")
        parts.append(_sectionize_evidence(
            body, prefix, location, source_class, sections
        ))
        cursor = span.end
    parts.append(excerpt[cursor:])
    if truncated:
        parts.append(
            f"\n[... truncated at configured target window "
            f"{target_window_bytes} bytes of {len(target_content.encode('utf-8'))} total ...]"
        )
    return "".join(parts), sections


def _sectionize_evidence(
    text: str, prefix: str, location: str, source_class: str, sections: dict[str, _Section]
) -> str:
    """Scope Markdown pointers to a single source, even across repeated titles."""
    headings = list(_MARKDOWN_HEADING.finditer(text))
    parts: list[str] = []

    def add(key: str, title: str, body: str) -> None:
        pointer = prefix + key
        parts.append(f'<SECTION id="{pointer}" title="{title}">\n{body}\n</SECTION>')
        sections[pointer] = _Section(f"{location}{pointer} — {title}", body, source_class)

    if not headings:
        add("S1:E1", "Whole document", text)
    elif headings[0].start() > 0:
        add("S0:E1", "Preamble", text[:headings[0].start()])

    for ordinal, heading in enumerate(headings, start=1):
        title = heading.group(2).strip()
        match = _NUMBERED_SECTION.match(title)
        key = f"S{match.group(1)}" if match else f"S{ordinal}"
        pointer_id = f"{key}:E1"
        # The preamble already owns S0:E1 when numbering starts at zero.
        suffix = max(2, ordinal)
        while prefix + pointer_id in sections:
            pointer_id = f"{key}:E{suffix}"
            suffix += 1
        end = headings[ordinal].start() if ordinal < len(headings) else len(text)
        add(pointer_id, title, text[heading.start():end])

    return "\n".join(parts)


def _collect_batched(
    dims: list[dict[str, Any]],
    evidence_text: str,
    backend: str | None,
    pointer_sections: dict[str, _Section],
) -> list[dict[str, Any]]:
    dim_blocks = "\n".join(
        f'<DIM id="{d["id"]}">\n'
        f'NAME: {d["name"]}\n'
        f'DESCRIPTION: {d["description"]}\n'
        f'EVIDENCE INSTRUCTIONS: {d["evidence_instructions"]}\n'
        f'</DIM>'
        for d in dims
    )

    prompt = _BATCHED_EVIDENCE_PROMPT_TEMPLATE.format(
        target_content=evidence_text,
        dim_blocks=dim_blocks,
    )
    if len(prompt) > _BATCH_PROMPT_CEILING_CHARS:
        raise BatchTooLarge(
            f"batched evidence prompt {len(prompt)} chars exceeds ceiling {_BATCH_PROMPT_CEILING_CHARS}"
        )

    raw = backends.call(prompt, backend=backend)
    expected_ids = {d["id"] for d in dims}
    parsed = _extract_json_array(raw, expected_ids)
    by_id = {item["dim_id"]: item for item in parsed}
    return [_normalize_evidence(by_id[dim["id"]], dim, pointer_sections) for dim in dims]


def _validate_evidence_reply(ev: Any) -> None:
    """Validate field types before interpreting claims or checking sources."""
    if not isinstance(ev, dict) or not isinstance(ev.get("evidence_found"), bool):
        raise ValueError("Expected an evidence object with a boolean evidence_found")
    if "hedge" in ev and not isinstance(ev["hedge"], bool):
        raise ValueError("Expected a boolean hedge")
    if "confidence" in ev and ev["confidence"] not in ("low", "medium", "high"):
        raise ValueError("Expected low, medium or high confidence")
    if "evidence_summary" in ev and not isinstance(ev["evidence_summary"], str):
        raise ValueError("Expected text for evidence_summary")
    citations = ev.get("citations")
    if citations is None:
        return
    if not isinstance(citations, list):
        raise ValueError("Expected an array of citations")
    for citation in citations:
        if not isinstance(citation, dict):
            raise ValueError("Expected a citation object")
        for key in ("quote", "evidence_id"):
            if key in citation and not isinstance(citation[key], str):
                raise ValueError(f"Expected text for citation {key}")


def _normalize_evidence(
    ev: dict[str, Any], dim: dict[str, Any], pointer_sections: dict[str, _Section]
) -> dict[str, Any]:
    """Bind evidence to the requested dimension and validated source sections."""
    ev["dim_id"] = dim["id"]

    allowed = dim.get("allowed_source_classes")
    citations = ev.get("citations") or []
    accepted_citations = []
    for c in citations:
        pointer = pointer_sections.get(c.get("evidence_id"))
        quote = c.get("quote", "")
        if not pointer or not quote.strip():
            continue
        if _normalize_whitespace(quote) not in _normalize_whitespace(pointer.text):
            continue
        if allowed and pointer.source_class not in allowed:
            continue
        c["location"] = pointer.location
        c["source_class"] = pointer.source_class
        accepted_citations.append(c)

    # A summary and confidence may rely on a discarded source.
    filtered = len(accepted_citations) != len(citations)
    if accepted_citations:
        if allowed or filtered:
            ev["evidence_summary"] = "Evaluate only the accepted citations below."
        if filtered or (ev["evidence_found"] and "confidence" not in ev):
            ev["confidence"] = "low"
    elif allowed or citations or ev["evidence_found"]:
        sources = f" from the allowed sources ({', '.join(allowed)})" if allowed else ""
        ev["evidence_summary"] = f"No accepted citation{sources} in the visible material."
        ev["evidence_found"] = False
        ev["confidence"] = "low"
    if ev.get("confidence") == "low":
        ev["hedge"] = True
    ev["citations"] = accepted_citations
    ev["source_class_mix"] = _source_class_mix(accepted_citations)
    ev["dim_name"] = dim["name"]
    return ev


def _normalize_whitespace(text: str) -> str:
    """Collapse whitespace only; citation content remains otherwise verbatim."""
    return " ".join(text.split())


def _extract_json_array(text: str, expected_dim_ids: set[str]) -> list[dict[str, Any]]:
    """Require one response per requested dimension, dropping unrelated extras."""
    try:
        arr = decode_reply(text, "evidence")
        if not isinstance(arr, list):
            raise ValueError("Expected an array of evidence objects")
        rows = _match_batch_rows(arr, expected_dim_ids)
        for row in rows:
            _validate_evidence_reply(row)
        return rows
    except ValueError as exc:
        raise BatchParseError(str(exc)) from exc


def _match_batch_rows(
    arr: list[Any], expected_dim_ids: set[str]
) -> list[dict[str, Any]]:
    """Select exactly one row per requested dimension, ignoring unrelated extras."""
    matched = [
        item for item in arr
        if isinstance(item, dict) and isinstance(item.get("dim_id"), str)
        and item["dim_id"] in expected_dim_ids
    ]
    ids = {item["dim_id"] for item in matched}
    if len(matched) != len(ids):
        raise BatchParseError("batched response contains duplicate dim_ids")
    if ids != expected_dim_ids:
        raise BatchParseError(f"batched response missing dim_ids {sorted(expected_dim_ids - ids)}")
    return matched


def _collect_one(
    dim: dict[str, Any],
    evidence_text: str,
    backend: str | None,
    pointer_sections: dict[str, _Section],
) -> dict[str, Any]:
    prompt = _EVIDENCE_PROMPT_TEMPLATE.format(
        dim_id=dim["id"],
        dim_name=dim["name"],
        dim_description=dim["description"],
        evidence_instructions=dim["evidence_instructions"],
        target_content=evidence_text,
    )

    raw = backends.call(prompt, backend=backend)
    ev = decode_reply(raw, "evidence")
    _validate_evidence_reply(ev)
    return _normalize_evidence(ev, dim, pointer_sections)


def _source_class_mix(citations: list[dict[str, Any]]) -> dict[str, int]:
    mix = {k: 0 for k in SOURCE_CLASSES}
    for c in citations:
        sc = c.get("source_class", "other") if isinstance(c, dict) else "other"
        if sc in mix:
            mix[sc] += 1
    return mix


def _warn_truncation(path: str, actual_bytes: int, window_bytes: int) -> None:
    """Emit a stderr warning when a target file is silently truncated."""
    import sys
    lost = actual_bytes - window_bytes
    sys.stderr.write(
        f"[hermes-rubric] WARNING: target file exceeds --target-window-bytes "
        f"({actual_bytes} > {window_bytes}); last {lost} bytes will not be visible to the "
        f"rubric. Consider a tighter gate-card style artifact "
        f"(see hermes-handbook/rubric-passthrough-pattern.md). [{path}]\n"
    )


def read_target(target_path: str, window_bytes: int = DEFAULT_TARGET_WINDOW_BYTES) -> tuple[str, str]:
    """Read target file(s). Returns (content, resolved_path).

    Files larger than ``window_bytes`` are silently visible-only up to that
    cap; a stderr warning is emitted so the caller knows evidence beyond the
    window is invisible to the rubric.
    """
    p = Path(target_path).expanduser()

    if p.is_file():
        # Single-file mode: surface full content to the caller, but warn if
        # the file is larger than the configured window. Downstream stages
        # are responsible for honoring the window when they construct prompts.
        text = p.read_text(errors="replace")
        if len(text.encode("utf-8")) > window_bytes:
            _warn_truncation(str(p), len(text.encode("utf-8")), window_bytes)
        return text, str(p)

    if p.is_dir():
        # Concatenate all text files in the directory (up to 50 files,
        # window_bytes UTF-8 bytes each).
        parts = []
        count = 0
        for f in sorted(p.rglob("*")):
            if f.is_file() and f.suffix in (".md", ".py", ".txt", ".json", ".yaml", ".toml", ".rst"):
                try:
                    raw = f.read_text(errors="replace")
                    raw_bytes = len(raw.encode("utf-8"))
                    if raw_bytes > window_bytes:
                        _warn_truncation(str(f), raw_bytes, window_bytes)
                    text, _ = _utf8_prefix(raw, window_bytes)
                    parts.append(f"=== {f.relative_to(p)} ===\n{text}")
                    count += 1
                    if count >= 50:
                        parts.append("[... more files truncated ...]")
                        break
                except OSError:
                    continue
        return "\n\n".join(parts), str(p)

    raise FileNotFoundError(f"Target not found: {target_path}")


def read_context(context_path: str, window_bytes: int = DEFAULT_TARGET_WINDOW_BYTES) -> str:
    """Read context file(s) for rubric synthesis."""
    import glob as glob_mod

    p = Path(context_path).expanduser()
    if p.is_file():
        raw = p.read_text(errors="replace")
        raw_bytes = len(raw.encode("utf-8"))
        if raw_bytes > window_bytes:
            _warn_truncation(str(p), raw_bytes, window_bytes)
        return _utf8_prefix(raw, window_bytes)[0]

    # Try glob
    matches = sorted(glob_mod.glob(str(p)))
    if matches:
        parts = []
        # Per-file budget when concatenating multiple matches: half the window,
        # preserving the historical 8000 -> 4000 ratio.
        per_file = max(1, window_bytes // 2)
        for m in matches[:5]:
            try:
                raw = Path(m).read_text(errors="replace")
                raw_bytes = len(raw.encode("utf-8"))
                if raw_bytes > per_file:
                    _warn_truncation(str(m), raw_bytes, per_file)
                parts.append(_utf8_prefix(raw, per_file)[0])
            except OSError:
                continue
        joined = "\n\n---\n\n".join(parts)
        visible, truncated = _utf8_prefix(joined, window_bytes)
        if truncated:
            print(
                f"[hermes-rubric] WARNING: combined context exceeds --context-window-bytes "
                f"({len(joined.encode('utf-8'))} > {window_bytes})",
                file=sys.stderr,
            )
        return visible

    return f"[context path not found: {context_path}]"
