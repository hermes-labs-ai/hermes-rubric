import copy
import hashlib
import json
import os

import pytest

from hermes_rubric import mcp_blind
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


@pytest.fixture
def prepare_args(evidence, tmp_path):
    traces, suite = evidence
    traces_path, suite_path, packets_path, key_path = (
        tmp_path / name
        for name in ("traces.json", "suite.json", "packets.json", "key.json")
    )
    traces_path.write_text(json.dumps(traces))
    suite_path.write_text(json.dumps(suite))
    return [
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


@pytest.mark.parametrize("existing", ["key.json", "packets.json"])
def test_prepare_preserves_prior_run_and_leaves_no_half_pair(
    prepare_args, tmp_path, existing, capsys
):
    original = tmp_path / existing
    original.write_bytes(b"prior run")
    with pytest.raises(SystemExit, match="2"):
        main(prepare_args)
    assert original.read_bytes() == b"prior run"
    assert "new output path" in capsys.readouterr().err
    assert {p.name for p in tmp_path.iterdir()} == {"traces.json", "suite.json", existing}


def test_prepare_rejects_output_linked_to_input(prepare_args, tmp_path):
    source = tmp_path / "traces.json"
    before = source.read_bytes()
    (tmp_path / "packets.json").hardlink_to(source)
    with pytest.raises(SystemExit, match="2"):
        main(prepare_args)
    assert source.read_bytes() == before
    assert not (tmp_path / "key.json").exists()


@pytest.mark.skipif(os.name != "posix", reason="requires symlinks")
def test_prepare_does_not_follow_dangling_output_link(prepare_args, tmp_path):
    link = tmp_path / "packets.json"
    target = tmp_path / "absent"
    link.symlink_to(target)
    with pytest.raises(SystemExit, match="2"):
        main(prepare_args)
    assert link.is_symlink()
    assert not target.exists()
    assert not (tmp_path / "key.json").exists()


@pytest.mark.parametrize("replace_key", [False, True])
def test_prepare_rolls_back_partial_writes_only_for_its_own_files(
    prepare_args, tmp_path, monkeypatch, replace_key
):
    if replace_key and os.name != "posix":
        pytest.skip("requires replacing an open file")
    key = tmp_path / "key.json"
    packets = tmp_path / "packets.json"
    dump = json.dump

    def fail_second_write(value, stream, **kwargs):
        if os.fspath(stream.name) == str(packets):
            stream.write("[")
            if replace_key:
                key.unlink()
                key.write_bytes(b"replacement")
            raise OSError("write interrupted")
        return dump(value, stream, **kwargs)

    monkeypatch.setattr(json, "dump", fail_second_write)
    with pytest.raises(SystemExit, match="2"):
        main(prepare_args)
    assert not packets.exists()
    if replace_key:
        assert key.read_bytes() == b"replacement"
    else:
        assert not key.exists()


def test_prepare_cleans_up_if_second_destination_is_missing(prepare_args, tmp_path):
    prepare_args[prepare_args.index("--packets") + 1] = str(tmp_path / "absent" / "packets")
    with pytest.raises(SystemExit, match="2"):
        main(prepare_args)
    assert not (tmp_path / "key.json").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")
def test_prepare_uses_private_permissions_at_creation(prepare_args, tmp_path):
    previous = os.umask(0)
    try:
        assert main(prepare_args) == 0
    finally:
        os.umask(previous)
    for name in ("key.json", "packets.json"):
        assert (tmp_path / name).stat().st_mode & 0o777 == 0o600


def test_cli_round_trip_and_rejects_duplicate_json_object_keys(
    prepare_args, tmp_path, capsys
):
    key_path = tmp_path / "key.json"
    packets_path = tmp_path / "packets.json"
    suite_path = tmp_path / "suite.json"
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

    for command, path in [
        (["replay", *inputs, "--packets", str(followups_path)], followups_path),
        (["grade", *inputs, "--answers", str(answers_path), "--report", str(report_path)], report_path),
    ]:
        path.write_bytes(b"previous result")
        with pytest.raises(SystemExit, match="2"):
            main(command)
        assert path.read_bytes() == b"previous result"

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


def _saved_run(evidence, seed):
    traces, suite = evidence
    packets, key = prepare(traces, suite, seed)
    choices, answers = _responses(packets, key)
    return {
        "traces": traces,
        "suite": suite,
        "packets": packets,
        "key": key,
        "choices": choices,
        "followups": replay(key, choices),
        "answers": answers,
        "report": grade(key, choices, answers),
    }


def _verify_args(tmp_path, files, seed=3):
    args = ["verify", "--seed", str(seed)]
    for name, data in files.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        args.extend([f"--{name}", str(path)])
    return args


def test_verify_is_read_only_and_can_pin_a_complete_run(evidence, tmp_path, capsys):
    files = _saved_run(evidence, 3)
    args = _verify_args(tmp_path, files)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    assert main(args) == 0
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before
    schema = "mcp-blind-verification/1"
    payload = json.dumps({"schema_version": schema, "seed": 3, **files}, sort_keys=True)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    receipt = {"schema_version": schema, "status": "verified", "run_sha256": digest}
    assert json.loads(capsys.readouterr().out) == receipt

    # Whitespace and JSON object member order are immaterial.
    (tmp_path / "report.json").write_text(json.dumps(files["report"], sort_keys=True, indent=4))
    pin = ["--expect-sha256", digest]
    assert main(args + pin) == 0
    assert json.loads(capsys.readouterr().out) == receipt

    with pytest.raises(SystemExit, match="2"):
        main(args + ["--expect-sha256", ""])
    result = capsys.readouterr()
    assert not result.out and "expected run digest" in result.err

    replacement = _verify_args(tmp_path, _saved_run(evidence, 9), seed=9)
    assert main(replacement) == 0
    assert json.loads(capsys.readouterr().out)["run_sha256"] != digest
    with pytest.raises(SystemExit, match="2"):
        main(replacement + pin)
    result = capsys.readouterr()
    assert not result.out and "run digest does not match" in result.err


def test_verify_rejects_a_regraded_answer_key_even_with_matching_receipts(
    evidence, tmp_path, capsys
):
    files = _saved_run(evidence, 3)
    files["key"][0]["answer"] = "private-altered-reference"
    revised = grade(files["key"], files["choices"], files["answers"])
    assert files["report"]["improved_pairs"] == 1 and revised["improved_pairs"] == 0
    files["report"] = revised
    with pytest.raises(SystemExit, match="2"):
        main(_verify_args(tmp_path, files))
    result = capsys.readouterr()
    assert not result.out and "saved key" in result.err
    assert "private-altered-reference" not in result.err


@pytest.mark.parametrize(
    "part", ["traces", "suite", "seed", "packets", "choices", "followups", "answers", "report"]
)
def test_verify_rejects_inconsistent_study_files(part, evidence, tmp_path, capsys):
    files = _saved_run(evidence, 3)
    if part == "report":
        assert files[part]["correct_calls"] == 1
        files[part]["correct_calls"] = True
    elif part != "seed":
        files[part][0]["extra"] = "private-edited-data"
    args = _verify_args(tmp_path, files, seed=42 if part == "seed" else 3)
    with pytest.raises(SystemExit, match="2"):
        main(args)
    result = capsys.readouterr()
    assert not result.out and "private-edited-data" not in result.err
    assert "Traceback" not in result.err


@pytest.mark.parametrize("invalid", [None, '{"private":1,"private":2}', "[NaN]", "{"])
def test_verify_rejects_missing_or_invalid_artifacts(invalid, evidence, tmp_path, capsys):
    args = _verify_args(tmp_path, _saved_run(evidence, 3))
    path = tmp_path / "followups.json"
    if invalid is None:
        path.unlink()
    else:
        path.write_text(invalid)
    with pytest.raises(SystemExit, match="2"):
        main(args)
    result = capsys.readouterr()
    assert not result.out and "cannot read valid JSON for followups" in result.err
    assert "private" not in result.err


@pytest.mark.skipif(os.name != "posix", reason="requires symlinks")
def test_verify_does_not_expose_an_unresolvable_path(evidence, tmp_path, capsys):
    args = _verify_args(tmp_path, _saved_run(evidence, 3))
    link = tmp_path / "private-path-loop"
    link.symlink_to(link.name)
    args[args.index("--traces") + 1] = str(link)
    with pytest.raises(SystemExit, match="2"):
        main(args)
    result = capsys.readouterr()
    assert not result.out and "Traceback" not in result.err
    assert str(tmp_path) not in result.err and link.name not in result.err


@pytest.mark.parametrize("stage", ["prepare", "replay", "grade"])
def test_verify_handles_recursion_after_json_loading(
    stage, evidence, tmp_path, capsys, monkeypatch
):
    args = _verify_args(tmp_path, _saved_run(evidence, 3))

    # A nested result may fit the JSON decoder but exhaust the Python stack
    # during reconstruction. The depth threshold varies by interpreter.
    def exhausted(*args):
        raise RecursionError("private result")

    monkeypatch.setattr(mcp_blind, stage, exhausted)
    with pytest.raises(SystemExit, match="2"):
        mcp_blind.main(args)
    result = capsys.readouterr()
    assert not result.out and "nested too deeply" in result.err
    assert "private result" not in result.err and "Traceback" not in result.err
