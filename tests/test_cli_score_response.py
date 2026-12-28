"""Exercise score validation through the pinned-rubric CLI without a model."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from hermes_rubric import backends, cli

PIN = Path(__file__).parent / "fixtures/frozen_rubric.json"
DIMS = json.loads(PIN.read_text())["dimensions"]


@pytest.mark.parametrize("invalid_retry", [True, False], ids=["reject", "recover"])
def test_invalid_batch_score_requires_valid_retries(tmp_path, capsys, invalid_retry):
    target = tmp_path / "sample.py"
    target.write_text("pass")
    output = tmp_path / "result.json"
    output.write_bytes(b"prior result")
    argv = [
        "hermes-rubric",
        "--target",
        str(target),
        "--pin-rubric",
        str(PIN),
        "--backend",
        "ollama-local",
        "--batch",
        "--out",
        str(output),
    ]
    evidence = [
        {"dim_id": d["id"], "evidence_found": False, "citations": []} for d in DIMS
    ]
    batch = [{"dim_id": d["id"], "score": 1} for d in DIMS]
    batch[-1]["score"] = 99
    values = [1, 2, 3, 99 if invalid_retry else 2]
    retries = [
        {"dim_id": d["id"], "score": v} for d, v in zip(DIMS, values, strict=True)
    ]
    replies = [evidence, batch, *retries]
    with (
        patch.object(sys, "argv", argv),
        patch.object(backends, "call", side_effect=map(json.dumps, replies)) as backend,
    ):
        if invalid_retry:
            with pytest.raises(SystemExit) as failure:
                cli.main()
            assert failure.value.code == 4
        else:
            cli.main()

    assert backend.call_count == len(replies)
    captured = capsys.readouterr()
    assert captured.out == ""
    if invalid_retry:
        assert "ERROR in Stage 3 (scoring)" in captured.err
        assert output.read_bytes() == b"prior result"
    else:
        result = json.loads(output.read_text())
        assert [row["score"] for row in result["per_dim_scores"]] == values
        assert result["aggregate"] == 1.9  # Frozen weights 3, 2, 2, 1 give 15/8.
        assert result["receipt"]["pipeline"]["stage_3_scores"] == len(DIMS)
