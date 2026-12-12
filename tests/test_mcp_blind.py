import copy
import json

import pytest

from hermes_rubric.mcp_blind import ExperimentError, grade, main, prepare, replay


@pytest.fixture
def evidence():
    traces = [
        {
            "server": "InternalBrand",
            "version": "v99.3-private",
            "tools": [
                {
                    "name": "get_measurement",
                    "description": "Read a stored sensor measurement via InternalBrand get_measurement.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"sensor": {"type": "integer"}},
                    },
                    "annotations": {
                        "title": "InternalBrand tool named get_measurement"
                    },
                },
                {
                    "name": "list_sensors",
                    "description": "List sensor names.",
                    "inputSchema": {"type": "object"},
                },
                {
                    "name": "sensor_units",
                    "description": "List sensor units.",
                    "inputSchema": {"type": "object"},
                },
            ],
            "cases": [
                {
                    "task": "private_fixture",
                    "tool": "get_measurement",
                    "arguments": {"sensor": 1},
                    "result": {
                        "jsonrpc": "2.0",
                        "id": "private_envelope_identifier",
                        "result": {
                            "content": [
                                {
                                    "type": "text",
                                    "text": "InternalBrand get_measurement: 96531",
                                }
                            ],
                            "_meta": {"private": "private_mcp_metadata"},
                        },
                    },
                    "expected": "private_trace_placeholder",
                    "latency_ms": 2.3,
                }
            ],
        }
    ]
    suite = [
        {
            "id": "private_positive",
            "server": "InternalBrand",
            "version": "v99.3-private",
            "task": "private_fixture",
            "prompt": "What did sensor 1 most recently record? Provide the integer reading.",
            "answer": 96531,
            "distractors": ["list_sensors"],
        },
        {
            "id": "private_negative",
            "server": "InternalBrand",
            "version": "v99.3-private",
            "task": None,
            "prompt": "What is seven plus three? Provide the integer sum.",
            "answer": 10,
            "distractors": ["list_sensors", "sensor_units"],
        },
    ]
    return traces, suite


def _responses(packets, key):
    positive, negative = key
    choices = []
    answers = []
    for packet in packets:
        packet_id = packet["id"]
        call = packet_id == positive["with_mcp"]
        choices.append(
            {
                "id": packet_id,
                "tool": positive["tool"] if call else None,
                "arguments": {"sensor": 1} if call else None,
            }
        )
        answer = None
        if call:
            answer = positive["answer"]
        elif packet_id in (negative["with_mcp"], negative["without_mcp"]):
            answer = negative["answer"]
        answers.append({"id": packet_id, "answer": answer})
    _bind(key, choices, answers)
    return choices, answers


def _bind(key, choices, answers):
    ids = {
        c["id"]: p["id"]
        for c, p in zip(sorted(choices, key=lambda x: x["id"]), replay(key, choices))
    }
    for c, a in zip(choices, answers):
        a["id"] = ids[c["id"]]


def test_private_identity_answer_and_target_are_outside_choice_packets(evidence):
    traces, suite = evidence
    packets, key = prepare(traces, suite, 3)
    assert prepare(traces, suite, 3) == (packets, key)
    assert prepare(traces, suite, 9)[0] != packets
    serialized = json.dumps(packets)
    for hidden in (
        "InternalBrand",
        "v99.3-private",
        "private_positive",
        "private_negative",
        "private_fixture",
        "get_measurement",
        "list_sensors",
        "sensor_units",
        "96531",
        "private_trace_placeholder",
    ):
        assert hidden not in serialized
    assert all(set(packet) == {"id", "prompt", "tools"} for packet in packets)
    assert len({packet["id"] for packet in packets}) == 4

    by_id = {packet["id"]: packet for packet in packets}
    for pair in key:
        available, control = (by_id[pair[arm]] for arm in ("with_mcp", "without_mcp"))
        assert available["prompt"] == control["prompt"]
        assert len(available["tools"]) == 2
        assert control["tools"] == []

    choices, answers = _responses(packets, key)
    followups = replay(key, choices)
    assert followups == replay(key, list(reversed(choices)))
    with_result = [packet for packet in followups if packet["tool_result"] is not None]
    assert with_result == [
        {
            "id": with_result[0]["id"],
            "prompt": suite[0]["prompt"],
            "tool_result": {
                "content": [{"type": "text", "text": "[redacted] [redacted]: 96531"}]
            },
        }
    ]
    report = grade(key, choices, answers)
    assert report["target_pairs"] == 1
    assert (
        report["correct_tools"]
        == report["correct_calls"]
        == report["replayed_calls"]
        == 1
    )
    assert report["improved_pairs"] == 1
    assert report["without_mcp_correct"] == 0
    assert (
        report["negative_control_pairs"] == report["negative_controls_abstained"] == 1
    )


def test_invalid_attempts_do_not_dispatch_or_get_trace_results(evidence):
    packets, key = prepare(*evidence, 3)
    choices, answers = _responses(packets, key)
    for row in choices:
        if row["id"] == key[0]["with_mcp"]:
            row["arguments"] = {"sensor": True}
        elif row["id"] == key[0]["without_mcp"]:
            row.update(tool=key[0]["tool"], arguments={"sensor": 1})
        elif row["id"] == key[1]["with_mcp"]:
            row.update(tool="invented_tool", arguments={})
    _bind(key, choices, answers)
    for choice, row in zip(choices, answers):
        if choice["id"] == key[0]["with_mcp"]:
            row["answer"] = "96531"
        elif choice["id"] == key[0]["without_mcp"]:
            row["answer"] = 96531
    assert all(packet["tool_result"] is None for packet in replay(key, choices))
    report = grade(key, choices, answers)
    assert report["correct_tools"] == 1
    assert report["correct_calls"] == report["replayed_calls"] == 0
    assert report["negative_controls_abstained"] == 0
    assert report["no_mcp_abstentions"] == 1
    assert report["harmed_pairs"] == 1


@pytest.mark.parametrize("error", ["rpc", "tool"])
def test_recorded_errors_are_counted_without_replaying_payload(evidence, error):
    traces, suite = evidence
    envelope = traces[0]["cases"][0]["result"]
    if error == "rpc":
        envelope.pop("result")
        envelope["error"] = {"code": -32000, "message": "Recorded server error"}
    else:
        envelope["result"]["isError"] = True
    packets, key = prepare(traces, suite, 3)
    choices, answers = _responses(packets, key)
    assert all(packet["tool_result"] is None for packet in replay(key, choices))
    report = grade(key, choices, answers)
    assert report["correct_calls"] == 1
    assert report["replayed_calls"] == 0


def test_malformed_or_incomplete_inputs_fail_closed(evidence):
    traces, suite = evidence
    with pytest.raises(ExperimentError, match="duplicate trace"):
        prepare(traces * 2, suite, 3)
    with pytest.raises(ExperimentError, match="duplicate id"):
        prepare(traces, suite * 2, 3)
    with pytest.raises(ExperimentError, match="unlisted distractor"):
        prepare(traces, [dict(suite[0], distractors=["missing"])], 3)
    with pytest.raises(ExperimentError, match="target as a distractor"):
        prepare(traces, [dict(suite[0], distractors=["get_measurement"])], 3)
    with pytest.raises(ExperimentError, match="missing trace case"):
        prepare(traces, [dict(suite[0], task="missing")], 3)
    with pytest.raises(ExperimentError, match="prompt contains a trace identifier"):
        prepare(traces, [dict(suite[0], prompt="What did InternalBrand record?")], 3)
    with pytest.raises(ExperimentError, match="missing required fields"):
        prepare(traces, [{k: v for k, v in suite[0].items() if k != "answer"}], 3)
    branded = copy.deepcopy(traces)
    branded[0]["tools"][0]["inputSchema"]["description"] = "Input for get_measurement."
    with pytest.raises(
        ExperimentError, match="input schema contains a trace identifier"
    ):
        prepare(branded, suite, 3)
    malformed = copy.deepcopy(traces)
    malformed[0]["cases"][0]["result"]["result"]["content"] = [
        "not an MCP content block"
    ]
    with pytest.raises(ExperimentError, match="content block must be an object"):
        prepare(malformed, suite, 3)

    packets, key = prepare(traces, suite, 3)
    choices, answers = _responses(packets, key)
    with pytest.raises(ExperimentError, match="exactly one response per packet ID"):
        replay(key, choices[:-1])
    with pytest.raises(ExperimentError, match="duplicate id"):
        replay(key, choices + choices[:1])
    with pytest.raises(ExperimentError, match="missing required fields"):
        grade(key, choices, [{"id": answers[0]["id"]}, *answers[1:]])
    with pytest.raises(ExperimentError, match="exactly one response per packet ID"):
        grade(key, choices, answers[:-1])


def test_cli_round_trip_and_rejects_duplicate_json_object_keys(
    evidence, tmp_path, capsys
):
    traces, suite = evidence
    traces_path, suite_path, packets_path, key_path = (
        tmp_path / name
        for name in ("traces.json", "suite.json", "packets.json", "key.json")
    )
    traces_path.write_text(json.dumps(traces))
    suite_path.write_text(json.dumps(suite))
    prepare_args = [
        "prepare",
        "--traces",
        str(traces_path),
        "--suite",
        str(suite_path),
        "--packets",
        str(packets_path),
        "--key",
        str(key_path),
        "--seed",
        "42",
    ]
    assert main(prepare_args) == 0
    packets = json.loads(packets_path.read_text())
    key = json.loads(key_path.read_text())
    choices, answers = _responses(packets, key)
    choices_path, answers_path, followups_path, report_path = (
        tmp_path / name
        for name in ("choices.json", "answers.json", "followups.json", "report.json")
    )
    choices_path.write_text(json.dumps(choices))
    answers_path.write_text(json.dumps(answers))
    inputs = ["--key", str(key_path), "--choices", str(choices_path)]
    assert main(["replay", *inputs, "--packets", str(followups_path)]) == 0
    assert len(json.loads(followups_path.read_text())) == 4
    assert (
        main(
            [
                "grade",
                *inputs,
                "--answers",
                str(answers_path),
                "--report",
                str(report_path),
            ]
        )
        == 0
    )
    assert json.loads(report_path.read_text())["improved_pairs"] == 1

    suite_path.write_text('[{"id":"first","id":"duplicate"}]')
    with pytest.raises(SystemExit, match="2"):
        main(prepare_args)
    assert "duplicate JSON object key" in capsys.readouterr().err


def test_bind_packet_and_followup_to_observed_evidence(evidence):
    traces, suite = evidence
    packets, key = prepare(traces, suite, 3)
    choices, answers = _responses(packets, key)
    traces[0]["cases"][0]["result"]["result"]["content"][0]["text"] = "Different"
    _, latest = prepare(traces, suite, 3)
    with pytest.raises(ExperimentError, match="exactly one response"):
        replay(latest, choices)
    next(row for row in choices if row["tool"])["arguments"] = {}
    with pytest.raises(ExperimentError, match="exactly one response"):
        grade(key, choices, answers)


@pytest.mark.parametrize(
    "kind", ["bad-id", "unknown", "missing-media", "missing-structured"]
)
def test_malformed_responses_are_not_replayed(evidence, kind):
    traces, suite = evidence
    raw = traces[0]["cases"][0]["result"]
    if kind == "bad-id":
        raw["id"] = None
    if kind == "unknown":
        raw["result"]["content"] = [{"type": "mystery"}]
    if kind == "missing-media":
        raw["result"]["content"] = [{"type": "image"}]
    if kind == "missing-structured":
        traces[0]["tools"][0]["outputSchema"] = {"type": "object"}
    with pytest.raises(ExperimentError):
        prepare(traces, suite, 3)
