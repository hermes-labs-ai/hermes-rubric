"""Prepare, replay, grade and verify offline paired MCP trace experiments."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from typing import Any


class ExperimentError(ValueError):
    """An input cannot establish a complete, well-formed experiment."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ExperimentError(message)


def _object(value: Any, at: str, fields: set[str] | None = None) -> dict:
    _require(isinstance(value, dict), f"{at} must be an object")
    if fields is not None:
        _require(fields <= value.keys(), f"{at} is missing required fields")
    return value


def _string(value: Any, at: str) -> str:
    _require(
        isinstance(value, str) and bool(value.strip()),
        f"{at} must be a nonempty string",
    )
    return value


def _rows(value: Any, at: str) -> list:
    _require(isinstance(value, list), f"{at} must be an array")
    return value


def _index(rows: Any, field: str, at: str) -> dict[str, dict]:
    found = {}
    for i, row in enumerate(_rows(rows, at), 1):
        label = f"{at} row {i}"
        item = _object(row, label, {field})
        key = _string(item[field], f"{label} {field}")
        _require(key not in found, f"duplicate {field} in {at}")
        found[key] = item
    return found


def _dump(value: Any) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False, ensure_ascii=True)


def _distinct_keys(pairs: list[tuple[str, Any]]) -> dict:
    value = dict(pairs)
    _require(len(value) == len(pairs), "duplicate JSON object key")
    return value


def _finite(number: str) -> float:
    parsed = float(number)
    _require(math.isfinite(parsed), "non-finite JSON number")
    return parsed


def _read(path: Path) -> Any:
    try:
        return json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_distinct_keys,
            parse_float=_finite,
            parse_constant=_finite,
        )
    except (ValueError, UnicodeError) as exc:
        raise ExperimentError(f"invalid JSON in {path.name}: {exc}") from exc


def _private_output(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


def _remove_incomplete(path: Path, created: os.stat_result) -> None:
    try:
        if os.path.samestat(path.lstat(), created):
            path.unlink()
    except FileNotFoundError:
        pass


def _write_outputs(*outputs: tuple[Path, Any]) -> None:
    """Reserve all names before writing. Roll back even on flush or close errors."""
    with ExitStack() as rollback:
        with ExitStack() as files:
            writers = []
            for path, value in outputs:
                try:
                    stream = open(path, "x", encoding="utf-8", opener=_private_output)
                except FileExistsError as exc:
                    raise ExperimentError(
                        f"{path} already exists; choose a new output path"
                    ) from exc
                files.enter_context(stream)
                rollback.callback(_remove_incomplete, path, os.fstat(stream.fileno()))
                writers.append((stream, value))
            for stream, value in writers:
                json.dump(value, stream, indent=2, ensure_ascii=True, allow_nan=False)
                stream.write("\n")
        rollback.pop_all()


def _identity(row: dict, at: str) -> tuple[str, str]:
    return (
        _string(row.get("server"), f"{at} server"),
        _string(row.get("version"), f"{at} version"),
    )


def _result(envelope: Any, at: str, tool: dict) -> dict | None:
    row = _object(envelope, at, {"jsonrpc", "id"})
    _require(row["jsonrpc"] == "2.0", f"{at} must be a JSON-RPC 2.0 response")
    _require(
        type(row["id"]) in (str, int),
        f"invalid {at} response ID",
    )
    _require(
        ("result" in row) != ("error" in row), f"{at} must have either result or error"
    )
    if "error" in row:
        error = _object(row["error"], f"{at} error", {"code", "message"})
        _require(type(error["code"]) is int, f"invalid {at} error code")
        _string(error["message"], f"{at} error message")
        return None
    result = _object(row["result"], f"{at} payload")
    _require(type(result.get("isError", False)) is bool, f"invalid {at} isError")
    content = _rows(result.get("content"), f"{at} content")
    for item in content:
        block = _object(item, f"{at} content block", {"type"})
        kind = _string(block["type"], f"{at} content type")
        if kind in ("image", "audio"):
            _string(block.get("data"), f"{at} media data")
            _string(block.get("mimeType"), f"{at} media type")
        elif kind == "resource_link":
            _string(block.get("uri"), f"{at} link URI")
            _string(block.get("name"), f"{at} link name")
        elif kind == "resource":
            resource = _object(block.get("resource"), f"{at} resource", {"uri"})
            _string(resource["uri"], f"{at} resource URI")
            _require(
                any(isinstance(resource.get(k), str) for k in ("text", "blob")),
                f"missing {at} resource payload",
            )
        elif kind != "text":
            raise ExperimentError(f"unknown {at} content type")
        else:
            _require(isinstance(block.get("text"), str), f"invalid {at} text content")
    if "structuredContent" in result:
        _object(result["structuredContent"], f"{at} structured content")
    if result.get("isError"):
        return None
    _require(
        "outputSchema" not in tool or "structuredContent" in result,
        f"missing {at} structured content",
    )
    return {
        field: result[field]
        for field in ("content", "structuredContent")
        if field in result
    }


def _trace_index(traces: Any) -> dict:
    indexed = {}
    for i, row in enumerate(_rows(traces, "traces"), 1):
        at = f"trace {i}"
        trace = _object(row, at, {"tools", "cases"})
        identity = _identity(trace, at)
        _require(identity not in indexed, "duplicate trace server and version")
        tools = _index(trace["tools"], "name", f"{at} tools")
        for tool in tools.values():
            schema = _object(tool.get("inputSchema"), f"{at} tool inputSchema")
            _require(
                schema.get("type") == "object", f"invalid {at} tool inputSchema type"
            )
            _require(
                isinstance(tool.get("description", ""), str),
                f"invalid {at} tool description",
            )
        cases = _index(trace["cases"], "task", f"{at} cases")
        for case in cases.values():
            _object(
                case,
                f"{at} case",
                {"tool", "arguments", "result", "expected", "latency_ms"},
            )
            _string(case["tool"], f"{at} case tool")
            _object(case["arguments"], f"{at} case arguments")
            latency = case["latency_ms"]
            if latency is not None:
                _require(
                    type(latency) in (int, float) and latency >= 0,
                    f"invalid {at} case latency",
                )
                _require(
                    type(latency) is int or math.isfinite(latency),
                    f"invalid {at} case latency",
                )
        indexed[identity] = (tools, cases)
    return indexed


def _mask_pattern(terms: list[str]) -> re.Pattern:
    escaped = (re.escape(term) for term in sorted(set(terms), key=len, reverse=True))
    return re.compile(
        r"(?<![^\W_])(?:" + "|".join(escaped) + r")(?![^\W_])", re.IGNORECASE
    )


def _mask_strings(value: Any, pattern: re.Pattern, *, drop_meta: bool = False) -> Any:
    if isinstance(value, dict):
        masked = {}
        for key, item in value.items():
            if drop_meta and key == "_meta":
                continue
            masked_key = pattern.sub("[redacted]", key)
            _require(
                masked_key not in masked, "redaction collides with a JSON property name"
            )
            masked[masked_key] = _mask_strings(item, pattern, drop_meta=drop_meta)
        return masked
    if isinstance(value, list):
        return [_mask_strings(item, pattern, drop_meta=drop_meta) for item in value]
    if isinstance(value, str):
        return pattern.sub("[redacted]", value)
    return value


def _digest(value):
    return hashlib.sha256(_dump(value).encode()).hexdigest()


def prepare(traces: Any, suite: Any, seed: int) -> tuple[list[dict], list[dict]]:
    """Return model packets and a separate private replay/grading key."""
    indexed = _trace_index(traces)
    tasks = _index(suite, "id", "suite")
    _require(bool(tasks), "suite must contain at least one case")
    rng = random.Random(_digest([traces, suite, seed]))
    issued: set[str] = set()
    selected = set()
    packets = []
    key = []

    def token(prefix: str) -> str:
        while True:
            value = f"{prefix}{rng.getrandbits(96):024x}"
            if value not in issued:
                issued.add(value)
                return value

    for i, (case_id, task) in enumerate(tasks.items(), 1):
        at = f"suite row {i}"
        _object(
            task, at, {"server", "version", "task", "prompt", "answer", "distractors"}
        )
        identity = _identity(task, at)
        _require(identity in indexed, f"{at} trace server and version are missing")
        tools, cases = indexed[identity]
        prompt = _string(task["prompt"], f"{at} prompt")
        distractors = [
            _string(name, f"{at} distractor")
            for name in _rows(task["distractors"], f"{at} distractors")
        ]
        _require(bool(distractors), f"{at} needs at least one distractor")
        _require(
            len(set(distractors)) == len(distractors), f"{at} has duplicate distractors"
        )
        _require(set(distractors) <= tools.keys(), f"{at} has an unlisted distractor")
        redact = [
            _string(term, f"{at} redaction term")
            for term in _rows(task.get("redact", []), f"{at} redact")
        ]
        tool_names_pattern = _mask_pattern([*identity, *redact, *tools])
        _require(
            not tool_names_pattern.search(prompt),
            f"{at} prompt contains a trace identifier",
        )

        trace_task = task["task"]
        case = None
        if trace_task is not None:
            trace_task = _string(trace_task, f"{at} task")
            _require(trace_task in cases, f"{at} names a missing trace case")
            selector = (*identity, trace_task)
            _require(selector not in selected, f"{at} repeats a trace case")
            selected.add(selector)
            case = cases[trace_task]
            _require(case["tool"] in tools, f"{at} case names an unlisted tool")
            _require(
                case["tool"] not in distractors,
                f"{at} includes the target as a distractor",
            )

        names = distractors + ([case["tool"]] if case else [])
        rng.shuffle(names)
        aliases = {name: token("tool_") for name in names}
        advertised = []
        for name in names:
            tool = tools[name]
            schema = tool["inputSchema"]
            _require(
                _mask_strings(schema, tool_names_pattern) == schema,
                f"{at} input schema contains a trace identifier; anonymize the source schema",
            )
            advertised.append(
                {
                    "name": aliases[name],
                    "description": tool_names_pattern.sub(
                        "[redacted]", tool.get("description", "")
                    ),
                    "inputSchema": schema,
                }
            )

        result = (
            _result(case["result"], f"{at} trace result", tools[case["tool"]])
            if case
            else None
        )
        model_result = _mask_strings(result, tool_names_pattern, drop_meta=True)
        with_mcp, without_mcp = token("p_"), token("p_")
        packets.extend(
            [
                {"id": with_mcp, "prompt": prompt, "tools": advertised},
                {"id": without_mcp, "prompt": prompt, "tools": []},
            ]
        )
        key.append(
            {
                "case": case_id,
                "server": identity[0],
                "version": identity[1],
                "task": trace_task,
                "prompt": prompt,
                "with_mcp": with_mcp,
                "without_mcp": without_mcp,
                "tool": aliases[case["tool"]] if case else None,
                "arguments": case["arguments"] if case else None,
                "tool_result": model_result,
                "answer": task["answer"],
            }
        )
    rng.shuffle(packets)
    return packets, key


def _experiment(key: Any, choices: Any) -> tuple[list[dict], dict[str, dict]]:
    required = {
        "with_mcp",
        "without_mcp",
        "server",
        "version",
        "task",
        "tool",
        "arguments",
        "prompt",
        "tool_result",
        "answer",
    }
    cases = list(_index(key, "case", "key").values())
    _require(bool(cases), "experiment key is empty")
    expected_ids = set()
    for case in cases:
        _object(case, "experiment key case", required)
        _identity(case, "experiment key case")
        _string(case["prompt"], "experiment key prompt")
        for arm in ("with_mcp", "without_mcp"):
            packet_id = _string(case[arm], "experiment key packet ID")
            _require(
                packet_id not in expected_ids, "duplicate experiment key packet ID"
            )
            expected_ids.add(packet_id)
        _choice(case, "experiment key call")
        _require(
            (case["task"] is None) == (case["tool"] is None),
            "inconsistent experiment key target",
        )
        if case["task"] is not None:
            _string(case["task"], "experiment key task")
        if case["tool_result"] is not None:
            _require(
                case["tool"] is not None,
                "unexpected experiment key result for abstention",
            )
            _object(case["tool_result"], "experiment key result")
    recorded = _index(choices, "id", "choices")
    _require(
        recorded.keys() == expected_ids,
        "choices must have exactly one response per packet ID",
    )
    for row in recorded.values():
        _choice(row, "model choice")
    return cases, recorded


def _choice(row: dict, at: str) -> None:
    _object(row, at, {"tool", "arguments"})
    if row["tool"] is None:
        _require(row["arguments"] is None, f"{at} abstention requires null arguments")
    else:
        _string(row["tool"], f"{at} tool")
        _object(row["arguments"], f"{at} arguments")


def _call_matches(case: dict, choice: dict) -> bool:
    return choice["tool"] == case["tool"] and _dump(choice["arguments"]) == _dump(
        case["arguments"]
    )


def replay(key: Any, choices: Any) -> list[dict]:
    """Return replay packets; only an exact recorded call can receive a trace result."""
    cases, recorded = _experiment(key, choices)
    packets = {}
    for case in cases:
        with_id = case["with_mcp"]
        without_id = case["without_mcp"]
        result = case["tool_result"] if _call_matches(case, recorded[with_id]) else None
        packets[with_id] = {
            "id": with_id,
            "prompt": case["prompt"],
            "tool_result": result,
        }
        packets[without_id] = {
            "id": without_id,
            "prompt": case["prompt"],
            "tool_result": None,
        }
    # Random packet identifiers provide an order independent of case and arm.
    for ident, packet in packets.items():
        packet["id"] = _followup_id(ident, recorded[ident], packet)
    return [packets[packet_id] for packet_id in sorted(packets)]


def _followup_id(ident, choice, packet):
    return "a_" + _digest([ident, choice, packet["prompt"], packet["tool_result"]])[:32]


def grade(key: Any, choices: Any, answers: Any) -> dict:
    """Score exact JSON answers and give the direction of each paired change."""
    cases, recorded = _experiment(key, choices)
    submitted = _index(answers, "id", "answers")
    linked = dict(zip(sorted(recorded), replay(key, choices)))
    final = {
        ident: submitted[row["id"]]
        for ident, row in linked.items()
        if row["id"] in submitted
    }
    _require(
        final.keys() == recorded.keys() and len(submitted) == len(recorded),
        "answers must have exactly one response per packet ID",
    )
    for row in final.values():
        _object(row, "model answer", {"answer"})
    scores = []
    for case in cases:
        with_id, without_id = case["with_mcp"], case["without_mcp"]
        choice = recorded[with_id]
        reference = _dump(case["answer"])
        with_correct = _dump(final[with_id]["answer"]) == reference
        without_correct = _dump(final[without_id]["answer"]) == reference
        correct_call = _call_matches(case, choice)
        scores.append(
            {
                "case": case["case"],
                "server": case["server"],
                "version": case["version"],
                "task": case["task"],
                "with_mcp": with_id,
                "without_mcp": without_id,
                "tool_correct": choice["tool"] == case["tool"],
                "arguments_correct": correct_call,
                "recorded_result_available": case["tool_result"] is not None,
                "replayed": correct_call and case["tool_result"] is not None,
                "control_abstained": recorded[without_id]["tool"] is None,
                "with_mcp_correct": with_correct,
                "without_mcp_correct": without_correct,
                "paired_delta": int(with_correct) - int(without_correct),
            }
        )
    targets = [case for case in scores if case["task"] is not None]
    negatives = [case for case in scores if case["task"] is None]
    paired = Counter(case["paired_delta"] for case in targets)
    return {
        "schema_version": "mcp-blind/1",
        "receipt": {
            "key_sha256": _digest(key),
            "choices_sha256": _digest(choices),
            "answers_sha256": _digest(answers),
        },
        "target_pairs": len(targets),
        "correct_tools": sum(case["tool_correct"] for case in targets),
        "correct_calls": sum(case["arguments_correct"] for case in targets),
        "replayed_calls": sum(case["replayed"] for case in targets),
        "with_mcp_correct": sum(case["with_mcp_correct"] for case in targets),
        "without_mcp_correct": sum(case["without_mcp_correct"] for case in targets),
        "improved_pairs": paired[1],
        "tied_pairs": paired[0],
        "harmed_pairs": paired[-1],
        "no_mcp_abstentions": sum(case["control_abstained"] for case in scores),
        "negative_control_pairs": len(negatives),
        "negative_controls_abstained": sum(case["tool_correct"] for case in negatives),
        "cases": scores,
    }


_VERIFY_FILES = (
    "traces", "suite", "packets", "key", "choices", "followups", "answers", "report"
)


def _verify_run(args: argparse.Namespace) -> dict:
    """Rebuild the saved run from the originals, without trusting its private key."""
    expected = args.expect_sha256
    if expected is not None:
        _require(
            re.fullmatch(r"[0-9a-f]{64}", expected) is not None,
            "expected run digest must be 64 lowercase hexadecimal characters",
        )

    files = {}
    for name in _VERIFY_FILES:
        try:
            files[name] = _read(getattr(args, name))
        except (OSError, ValueError, RecursionError):
            raise ExperimentError(f"cannot read valid JSON for {name}") from None

    # Compare serialized JSON, since Python treats True and 1 as equal.
    def check(name: str, derived: Any) -> None:
        _require(
            _dump(files[name]) == _dump(derived),
            f"saved {name} file does not match the reconstructed run",
        )

    packets, key = prepare(files["traces"], files["suite"], args.seed)
    check("packets", packets)
    check("key", key)
    check("followups", replay(key, files["choices"]))
    check("report", grade(key, files["choices"], files["answers"]))

    schema = "mcp-blind-verification/1"
    digest = _digest({"schema_version": schema, "seed": args.seed, **files})
    _require(expected is None or digest == expected, "run digest does not match")
    return {"schema_version": schema, "status": "verified", "run_sha256": digest}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser(
        "prepare", help="write blind packets and the private key"
    )
    replay_parser = commands.add_parser(
        "replay", help="replay recorded tool results from model choices"
    )
    grade_parser = commands.add_parser(
        "grade", help="grade paired tool choices and final answers"
    )
    prepare_parser.add_argument("--seed", required=True, type=int)
    for subparser, fields in (
        (prepare_parser, ("traces", "suite", "packets", "key")),
        (replay_parser, ("key", "choices", "packets")),
        (grade_parser, ("key", "choices", "answers", "report")),
    ):
        for field in fields:
            subparser.add_argument(f"--{field}", type=Path, required=True)
        subparser.epilog = "Use new output paths for every run. Existing files are never overwritten."
    verify_parser = commands.add_parser(
        "verify", help="reconstruct a saved experiment without changing its files"
    )
    verify_parser.add_argument("--seed", type=int, required=True)
    for name in _VERIFY_FILES:
        verify_parser.add_argument(f"--{name}", type=Path, required=True)
    verify_parser.add_argument(
        "--expect-sha256", help="require a run digest recorded independently"
    )
    args = parser.parse_args(argv)
    try:
        paths = [
            value.resolve() for value in vars(args).values() if isinstance(value, Path)
        ]
    except (OSError, RuntimeError):
        # Symlink loops can fail before the role-specific JSON reader runs.
        parser.error("cannot resolve experiment file paths")
    try:
        _require(
            len(paths) == len(set(paths)),
            "each input and output must use a distinct path",
        )
        if args.command == "verify":
            print(json.dumps(_verify_run(args), sort_keys=True))
        elif args.command == "prepare":
            packets, key = prepare(_read(args.traces), _read(args.suite), args.seed)
            _write_outputs((args.key, key), (args.packets, packets))
        elif args.command == "replay":
            packets = replay(_read(args.key), _read(args.choices))
            _write_outputs((args.packets, packets))
        else:
            report = grade(_read(args.key), _read(args.choices), _read(args.answers))
            _write_outputs((args.report, report))
    except RecursionError:
        parser.error("experiment data nested too deeply")
    except (ExperimentError, OSError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
