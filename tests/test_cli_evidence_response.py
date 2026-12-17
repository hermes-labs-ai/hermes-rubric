"""The CLI must distinguish a broken evidence response from a valid negative."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from hermes_rubric import assessment, backends, cli

PIN = Path(__file__).parent / "fixtures/frozen_rubric.json"
IDS = [d["id"] for d in json.loads(PIN.read_text())["dimensions"]]
SCORES = [{"dim_id": key, "score": 8} for key in IDS]
CITED = {
    "evidence_found": True,
    "confidence": "high",
    "hedge": False,
    "citations": [{"evidence_id": "S1:E1", "quote": "assert ready"}],
    "evidence_summary": "PROVIDER_MARKER",
}


@pytest.fixture
def command(tmp_path, monkeypatch):
    target = tmp_path / "sample.py"
    target.write_text("assert ready")
    output = tmp_path / "result.json"
    output.write_bytes(b"prior result")
    argv = ["hermes-rubric", "--target", str(target), "--out", str(output)]
    argv.extend(["--pin-rubric", str(PIN), "--backend", "ollama-local"])
    monkeypatch.setattr(sys, "argv", argv)
    return output


@pytest.mark.parametrize("batch", [False, True], ids=["individual", "batch-retry"])
@pytest.mark.parametrize("fault", ["string-boolean", "invalid-json"])
def test_invalid_evidence_stops_before_scoring(command, capsys, batch, fault):
    rows = [{**CITED, "dim_id": key} for key in IDS]
    rows[0]["evidence_found"] = "false"
    replies = list(map(json.dumps, rows))
    if batch:
        sys.argv.append("--batch")
        replies.insert(0, json.dumps(rows))
    if fault == "invalid-json":
        replies = ["PROVIDER_MARKER invalid JSON"] * len(replies)
    # A wrongly accepted response must not fail merely because the script ran out.
    replies.extend(map(json.dumps, [SCORES] if batch else SCORES))
    with (
        patch.object(backends, "call", side_effect=replies) as calls,
        patch.object(
            assessment, "score_dimensions", wraps=assessment.score_dimensions
        ) as score,
        pytest.raises(SystemExit) as failure,
    ):
        cli.main()

    assert failure.value.code == 3
    assert calls.call_count == (2 if batch else 1)
    score.assert_not_called()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "ERROR in Stage 2 (evidence collection)" in captured.err
    assert "PROVIDER_MARKER" not in captured.err
    assert command.read_bytes() == b"prior result"


def test_valid_negative_and_verified_quote_reach_scoring(command):
    sys.argv.append("--batch")
    rows = [{**CITED, "dim_id": key} for key in IDS]
    rows[0].update(evidence_found=False, citations=[], confidence="low", hedge=True)
    with patch.object(backends, "call", side_effect=map(json.dumps, [rows, SCORES])):
        cli.main()

    result = json.loads(command.read_text())
    assert result["evidence_citations"][1]["citations"][0]["quote"] == "assert ready"
    # _apply_clamps caps the valid no-evidence row only.
    assert [row["score"] for row in result["per_dim_scores"]] == [3, 8, 8, 8]
