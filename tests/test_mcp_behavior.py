import pytest

from hermes_rubric.mcp_behavior import assess


@pytest.fixture
def example():
    minimal = {"server": "fixture", "version": "test"}
    tool = {
        "name": "lookup",
        "description": "Read a synthetic key.",
        "inputSchema": {"type": "object"},
    }
    call = {"task": "Check a bad key", "tool": "lookup", "arguments": {"key": "marker"}}
    result = {"isError": True, "content": [{"type": "text", "text": "Invalid key"}]}
    trace = dict(
        minimal,
        tools=[tool],
        cases=[
            dict(
                call, result={"jsonrpc": "2.0", "id": 1, "result": result}, latency_ms=1
            )
        ],
    )
    rule = dict(
        minimal,
        **call,
        is_error=True,
        forbidden="marker",
        assertions=[{"path": ["content", 0, "text"], "contains": "Invalid key"}],
    )
    return trace, rule


def test_specific_rejection_and_leak_are_separate(example):
    trace, rule = example
    row = assess([trace], [rule])["cases"][0]
    assert row["security"] and row["failure_transparency"]
    trace["cases"][0]["result"]["result"]["content"][0]["text"] += " marker"
    row = assess([trace], [rule])["cases"][0]
    assert row["correctness"] and not row["security"]


def test_unknown_and_wrong_are_distinct(example):
    trace, rule = example
    case = trace["cases"][0]
    case["result"]["result"]["isError"] = False
    assert assess([trace], [rule])["cases"][0]["correctness"] is False
    case["result"] = {"collector_error": "deadline"}
    row = assess([trace], [rule])["cases"][0]
    assert row["correctness"] is row["latency_ms"] is row["security"] is None


def test_unlisted_control_and_rpc_error(example):
    trace, rule = example
    trace["tools"] = []
    trace["cases"][0]["result"] = {
        "jsonrpc": "2.0",
        "id": 3,
        "error": {"code": -32601, "message": "Unknown tool"},
    }
    rule.update(
        rpc_error=-32601, assertions=[{"path": ["message"], "contains": "Unknown tool"}]
    )
    row = assess([trace], [rule])["cases"][0]
    assert (
        row["discoverability"] is None
        and row["interoperability"]
        and row["correctness"]
    )
    rule["rpc_error"] = -32602
    assert not assess([trace], [rule])["cases"][0]["correctness"]


def test_bind_call_and_require_evidence(example):
    trace, rule = example
    with pytest.raises(ValueError):
        assess([trace], [rule, rule])
    with pytest.raises(ValueError):
        assess([trace], [dict(rule, arguments={"key": "different"})])
    with pytest.raises(ValueError):
        assess([trace], [dict(rule, assertions=[])])
    rule["assertions"] = [{"path": ["missing"], "excludes": "marker"}]
    assert not assess([trace], [rule])["cases"][0]["correctness"]
    rule["assertions"] = [{"path": ["isError"], "equals": 1}]
    assert not assess([trace], [rule])["cases"][0]["correctness"]
    trace["cases"][0]["result"]["result"]["isError"] = "true"
    assert not assess([trace], [rule])["cases"][0]["interoperability"]


@pytest.mark.parametrize("marker", ['quote"inside', "new\nline", "back\\slash"])
def test_escaped_marker_leak_in_keys_and_text(example, marker):
    trace, rule = example
    rule["forbidden"] = marker
    content = trace["cases"][0]["result"]["result"]["content"][0]
    content[marker] = True
    assert assess([trace], [rule])["cases"][0]["security"] is False
    del content[marker]
    content["text"] += marker
    assert assess([trace], [rule])["cases"][0]["security"] is False


def test_block_type_is_not_a_diagnostic(example):
    trace, rule = example
    rule["assertions"] = [{"path": ["content", 0, "type"], "contains": "text"}]
    trace["cases"][0]["result"]["result"]["content"][0]["text"] = ""
    assert assess([trace], [rule])["cases"][0]["failure_transparency"] is None
