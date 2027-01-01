"""Check the offline report against the package and its saved-input contract."""

import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "examples/agreement/report.py"
report = runpy.run_path(str(SCRIPT))
example = report["example"]
compare = report["comparison"]


def test_teaching_cases():
    first, missing, boundary, constant = report["render"]().split("<summary>")[1:]
    assert "3 of 3" in first and "Overall κ<b>1.0" in first
    assert "2.6 → 3.4" in first and "3 → 3" in first
    assert "partial_overlap" in missing and "A only · 2" in missing
    assert "Matched κ<b>1.0" in missing and "Overall κ<b>Unavailable" in missing
    assert "Changed bin" in boundary and "Overall κ<b>0.5714" in boundary
    assert "undefined_constant_marginals" in constant
    assert "Matched κ<b>Unavailable" in constant


def test_match_by_name_including_alias_and_escape_text():
    name = "<script>alert(1)</script>"
    first = {"per_dim_scores": [{"name": name, "score": 2.5}, {"name": "b", "score": 3.5}]}
    second = {"per_dim_scores": [{"name": "b", "score": 4}, {"dim_name": name, "score": 2}]}
    html = compare(first, second)
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "2.5 → 2</td><td>2 → 2" in html
    assert "3.5 → 4</td><td>4 → 4" in html
    assert "target unknown" in html


def test_partial_coverage_and_unscored_rows_are_visible():
    first, second = example(1, 2), example(1, 2, 3)
    first["per_dim_scores"].append({"dim_name": "no score"})
    second["coverage"] = {"status": "partial"}
    html = compare(first, second)
    assert "B only · 3" in html and "incomplete_target_coverage" in html
    assert "unscored_rows" in html and "A 1, B 0" in html
    assert "Overall κ<b>Unavailable" in html


def test_receipt_mismatch_or_invalid_score_stops_comparison():
    left, right = example(1, 2), example(1, 2)
    for run, digest in ((left, "a"), (right, "b")):
        run["receipt"] = {"inputs": {"target_hash_sha256": digest}}
    with pytest.raises(ValueError, match="Different target"):
        compare(left, right)
    with pytest.raises(ValueError, match="Invalid score"):
        compare(example(1, 11), example(1, 10))


def test_command_preserves_files_and_rejects_duplicate_keys(tmp_path):
    source, output = tmp_path / "scores.json", tmp_path / "local report.html"
    args = [sys.executable, str(SCRIPT), str(source), str(source), "--out", str(output)]
    source.write_text('{"per_dim_scores": [], "per_dim_scores": []}', encoding="utf-8")
    assert subprocess.run(args, check=False, capture_output=True).returncode != 0
    assert not output.exists()
    source.write_text(json.dumps(example(1, 2)), encoding="utf-8")
    subprocess.run(args, check=True)
    saved = output.read_text(encoding="utf-8")
    assert "0 of 2" in saved and "Identical assessment records" in saved
    output.write_bytes(b"keep")
    assert subprocess.run(args, check=False, capture_output=True).returncode != 0
    assert output.read_bytes() == b"keep"


def test_download_matches_the_pinned_example(monkeypatch):
    # Keep the historical demo tied to the script's declared dependency.
    version = SCRIPT.read_text(encoding="utf-8").split("hermes-rubric==")[1].split('"')[0]
    monkeypatch.setitem(report["render"].__globals__, "__version__", version)
    assert SCRIPT.with_name("demo.html").read_text(encoding="utf-8") == report["render"]()


def test_identical_record_warning_is_about_the_input_not_the_bins():
    left = example(2.6, 9.6)
    copy = json.loads(json.dumps(left))
    assert "Identical assessment records" in report["render"]([left, copy])
    assert "Identical assessment records" not in report["render"]([left, example(3.4, 10)])
