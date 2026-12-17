"""The text digest alone cannot distinguish a file boundary from quoted text."""

import hashlib
import json
import re
from pathlib import Path
from unittest.mock import patch

from hermes_rubric import assess, assess_path, backends

RUBRIC = json.loads((Path(__file__).parent / "fixtures/frozen_rubric.json").read_text())
IDS = [dim["id"] for dim in RUBRIC["dimensions"]]


def layout_hash(text, assess_target, target, **kwargs):
    evidence = [dict(dim_id=key, evidence_found=False, citations=[]) for key in IDS]
    scores = [dict(dim_id=key, score=1, score_rationale="No evidence") for key in IDS]
    with patch.object(
        backends, "call", side_effect=[json.dumps(evidence), json.dumps(scores)]
    ):
        result = assess_target(
            target, rubric=RUBRIC, backend="stub", batch=True, **kwargs
        )
    inputs = result.receipt["inputs"]
    assert (
        inputs["target_hash_sha256"] == hashlib.sha256(text.encode()).hexdigest()[:16]
    )
    digest = inputs["source_layout_sha256"]
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    return digest


def test_same_joined_text_with_different_file_boundaries(tmp_path):
    readme = tmp_path / "README.md"
    readme.write_text("See example\n\n=== test_box.py ===\nassert ready")
    text = "=== README.md ===\n" + readme.read_text()
    quoted = layout_hash(text, assess_path, tmp_path)
    readme.write_text("See example")
    (tmp_path / "test_box.py").write_text("assert ready")
    split = layout_hash(text, assess_path, tmp_path)
    assert quoted != split
    assert split == layout_hash(text, assess_path, tmp_path)


def test_identical_text_under_different_logical_names():
    text = "assert ready"
    readme = layout_hash(text, assess, text, target_name="README.md")
    assert readme == layout_hash(text, assess, text, target_name="README.md")
    assert readme != layout_hash(text, assess, text, target_name="test_box.py")
