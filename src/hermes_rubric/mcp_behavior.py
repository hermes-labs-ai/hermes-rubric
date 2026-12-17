"""Offline checks for captured MCP calls. See docs/mcp-behavior.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from .mcp_blind import ExperimentError, _read, _result


def canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def _check(result, check):
    """Resolve a typed path; missing paths never satisfy negative predicates."""
    path = check.get("path")
    if not isinstance(path, list) or len(check) != 2:
        raise ValueError("Each assertion needs a path and one predicate")
    (op,) = set(check) - {"path"}
    expected = check[op]
    if op not in ("equals", "contains", "excludes"):
        raise ValueError(f"Unknown predicate: {op}")
    if op != "equals" and (not isinstance(expected, str) or not expected.strip()):
        raise ValueError("Text predicates require nonempty strings")
    for key in path:
        if type(key) is int and key >= 0:
            if not isinstance(result, list) or key >= len(result):
                return False
        elif isinstance(key, str):
            if not isinstance(result, dict) or key not in result:
                return False
        else:
            raise ValueError("Path components must be keys or nonnegative indices")
        result = result[key]
    if op == "equals":
        return canonical(expected) == canonical(result)
    return isinstance(result, str) and ((expected in result) == (op == "contains"))


def _index(rows, fields):
    result = {}
    for row in rows:
        key = tuple(row[f] for f in fields)
        if not all(isinstance(x, str) and x.strip() for x in key) or key in result:
            raise ValueError(f"Missing or duplicate identity: {key}")
        result[key] = row
    return result


def _envelope(raw, tool):
    if raw is None or isinstance(raw, dict) and "collector_error" in raw:
        return None
    try:
        _result(raw, "response", tool)
    except ExperimentError:
        return False
    return True


def _leaked(value, marker):
    if isinstance(value, str):
        return marker in value
    if isinstance(value, dict):
        return any(
            marker in key or _leaked(item, marker) for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_leaked(item, marker) for item in value)
    return False


def _diagnostic(assertion):
    path = assertion["path"]
    text = assertion.get("contains", assertion.get("equals"))
    return (
        isinstance(text, str)
        and bool(text.strip())
        and (
            path == ["message"]
            or (
                len(path) == 3
                and path[0] == "content"
                and type(path[1]) is int
                and path[2] == "text"
            )
        )
    )


def assess(traces: list, oracles: list) -> dict:
    """Keep observed checks separate from missing evidence and model experiments."""
    if not traces or not oracles:
        raise ValueError("Provide traces and explicit task oracles")
    targets = _index(traces, ("server", "version"))
    checks = _index(oracles, ("server", "version", "task"))
    rows = []
    catalogs = []
    for (server, version), trace in targets.items():
        tools = _index(trace["tools"], ("name",))
        catalogs.append(
            {
                "server": server,
                "version": version,
                "tools": len(tools),
                "catalog_bytes": len(canonical(trace["tools"])),
            }
        )
        for (task,), case in _index(trace["cases"], ("task",)).items():
            rule = checks.pop((server, version, task), None)
            raw = case.get("result")
            tool = tools.get((case["tool"],))
            discovered = bool(
                tool
                and isinstance(tool.get("description"), str)
                and tool["description"].strip()
                and isinstance(tool.get("inputSchema"), dict)
                and tool["inputSchema"].get("type") == "object"
            )
            valid = _envelope(raw, tool or {})
            protocol_error = bool(valid and "error" in raw)
            if rule and rule.get("rpc_error") is not None:
                if type(rule["rpc_error"]) is not int or not rule["is_error"]:
                    raise ValueError("Provide the expected JSON-RPC error code")
                if not tool:
                    discovered = None  # Deliberate unknown-tool control.
            ms = case.get("latency_ms")
            if ms is not None and (
                type(ms) not in (int, float) or not math.isfinite(ms) or ms < 0
            ):
                raise ValueError("Invalid latency")
            row = {
                "server": server,
                "version": version,
                "task": task,
                "tool": case["tool"],
                "discoverability": discovered,
                "interoperability": valid,
                "latency_ms": ms if valid is not None else None,
                "response_bytes": len(canonical(raw)) if valid is not None else None,
                "correctness": None,
                "failure_transparency": None,
                "security": None,
            }
            if rule:
                assertions = rule["assertions"]
                if (
                    not assertions
                    or not isinstance(assertions, list)
                    or type(rule["is_error"]) is not bool
                    or rule["tool"] != case["tool"]
                    or canonical(rule["arguments"]) != canonical(case["arguments"])
                ):
                    raise ValueError(f"Invalid oracle or mismatched invocation: {task}")
                body = raw["error" if protocol_error else "result"] if valid else {}
                if protocol_error or rule.get("rpc_error") is not None:
                    disposition = protocol_error and body.get("code") == rule.get(
                        "rpc_error"
                    )
                else:
                    disposition = body.get("isError", False) == rule["is_error"]
                outcomes = [_check(body, a) for a in assertions]
                if valid is not None:
                    row["assertions"] = outcomes
                    row["correctness"] = bool(valid and disposition and all(outcomes))
                    if rule["is_error"] and any(_diagnostic(a) for a in assertions):
                        row["failure_transparency"] = row["correctness"]
                if "forbidden" in rule:
                    marker = rule["forbidden"]
                    if (
                        not isinstance(marker, str)
                        or not marker.strip()
                        or not rule["is_error"]
                    ):
                        raise ValueError("Use a unique marker on a rejection control")
                    if valid is not None:
                        row["security"] = bool(
                            row["correctness"] and not _leaked(raw, marker)
                        )
            rows.append(row)
    if checks:
        raise ValueError(f"Unmatched oracles: {list(checks)}")
    coverage = {}
    for dimension in (
        "discoverability",
        "interoperability",
        "correctness",
        "failure_transparency",
        "security",
    ):
        coverage[dimension] = {
            label: sum(r[dimension] is value for r in rows)
            for label, value in (("pass", True), ("fail", False), ("unmeasured", None))
        }
    return {
        "schema_version": "mcp-behavior/1",
        "receipt": {
            "traces_sha256": hashlib.sha256(canonical(traces)).hexdigest(),
            "oracles_sha256": hashlib.sha256(canonical(oracles)).hexdigest(),
        },
        "coverage": coverage,
        "catalogs": catalogs,
        "cases": rows,
        "agentic_intuitiveness": None,
        "utility": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("traces", type=Path)
    parser.add_argument("oracles", type=Path)
    args = parser.parse_args()
    report = assess(_read(args.traces), _read(args.oracles))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
