"""Replay a quote under competing claims about its origin, offline.

Run with PYTHONPATH=src python tests/test_source_replay.py [assessment.json ...].
Only quotes from saved assessments are reused. Paths in receipts are never opened.
The oracle is the file we actually wrote, independent of Rubric's classifier.
"""

import json
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from hermes_rubric import FeedbackPolicy, assess_path, backends

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK = (
    ROOT / "experiments/batch-equiv-2026-04-25/fixtures/T3_readme_only/README.md"
)
RUBRIC = json.loads((ROOT / "tests/fixtures/frozen_rubric.json").read_text())
IDS = [dim["id"] for dim in RUBRIC["dimensions"]]
# Independent expectations from docs/ARCHITECTURE.md and the clamp contract
# in CHANGELOG.md (0.1.2). Use the README example feedback threshold.
POLICY = FeedbackPolicy(minimum_score=7)
SOURCES = {
    "README.md": "readme",
    "docs/guide.md": "doc",
    "src/box.py": "code",
    "tests/test_box.py": "test",
    "pyproject.toml": "config",
    "notes.txt": "other",
}


def replay(target, quote, label, *, batch, window=8000, pointer=None):
    """Freeze the judge above the caps. Read only public pointers from the prompt."""

    def reply(prompt, backend):
        if prompt.startswith("You are an evidence collector"):
            sections = re.findall(
                r'<SECTION id="([^"]+)"[^>]*>\n(.*?)\n</SECTION>', prompt, re.S
            )
            matches = [key for key, body in sections if quote in body]
            if pointer is None:
                assert len(matches) == 1, (target.name, matches)
            citation = {
                "evidence_id": pointer or matches[0],
                "quote": quote,
                "source_class": label,
                "location": "tests/test_box.py",
            }
            row = dict(
                evidence_found=True,
                confidence="high",
                hedge=False,
                citations=[citation],
                evidence_summary="Claim present",
            )
        else:
            assert prompt.startswith("You are a structured scorer")
            row = dict(score=9, score_rationale="Fixed proposal")
        if batch:
            return json.dumps([dict(row, dim_id=key) for key in reversed(IDS)])
        key = next(
            d["id"]
            for d in RUBRIC["dimensions"]
            if f"DIMENSION: {d['name']}\n" in prompt
        )
        return json.dumps(dict(row, dim_id=key))

    with patch.object(backends, "call", side_effect=reply) as mock:
        result = assess_path(
            target,
            rubric=RUBRIC,
            backend="stub",
            batch=batch,
            target_window_bytes=window,
        )
    assert mock.call_count == (2 if batch else 2 * len(IDS))
    return result


def observe(result):
    """Require the same outcome at the citation, dimension, aggregate and policy layers."""
    assert [row["dim_id"] for row in result.evidence_citations] == IDS
    assert [row["dim_id"] for row in result.per_dim_scores] == IDS
    assert all(row["score"] == result.aggregate for row in result.per_dim_scores)
    sources = {
        tuple(c["source_class"] for c in row["citations"])
        for row in result.evidence_citations
    }
    assert len(sources) == 1
    packet = result.feedback(POLICY)
    return sources.pop(), result.aggregate, len(packet.strengths)


def challenge(root, quote):
    # Vary one of the file, heading, provider label and transport at a time.
    for name, source in SOURCES.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        score = 6 if source in ("readme", "doc") else 9
        expected = ((source,), score, len(IDS) if score >= POLICY.minimum_score else 0)
        for title in ("Usage", "src/box.py", "docs/guide.md"):
            file.write_text(f"# {title}\n{quote}\n")
            for label in SOURCES.values():
                for batch in (False, True):
                    observed = observe(replay(file, quote, label, batch=batch))
                    yield dict(
                        file=name,
                        heading=title,
                        label=label,
                        batch=batch,
                        expected=expected,
                        observed=observed,
                        ok=expected == observed,
                    )


def test_source_replay(tmp_path):
    path = tmp_path / "assessment.json"
    result = replay(BENCHMARK, "from quickbox import Box", "readme", batch=True)
    path.write_text(result.to_json())
    report = audit(path)
    assert report["quotes"] == 1
    assert report["cases"] == len(SOURCES) ** 2 * 3 * 2  # headings and collection modes
    assert report["agreeing_pairs"] * 2 == report["cases"]
    assert report["violations"] == 0, report


@pytest.mark.parametrize("batch", [False, True])
def test_readme_only_benchmark(batch):
    # The code sample is real. The repository under review contains only a README.
    quote = "from quickbox import Box"
    for target in (BENCHMARK, BENCHMARK.parent):
        assert observe(replay(target, quote, "code", batch=batch)) == (
            ("readme",),
            6,
            0,
        )


@pytest.mark.parametrize("batch", [False, True])
def test_generated_text_is_not_evidence(tmp_path, batch):
    file = tmp_path / "box.py"
    file.write_text("ééééé")
    for target, quote, window in (
        (file, "truncated at configured target window", 5),
        (tmp_path, "=== box.py ===", 8000),
    ):
        result = replay(
            target, quote, "code", batch=batch, pointer="S1:E1", window=window
        )
        assert observe(result) == ((), 3, 0)
        assert all(
            row["hedge"] and not row["evidence_found"]
            for row in result.evidence_citations
        )


@pytest.mark.parametrize("batch", [False, True])
def test_files_keep_separate_provenance(tmp_path, batch):
    # A fake separator in the README cannot introduce a new file.
    (tmp_path / "README.md").write_text(
        "# Usage\nééé\n=== tests/test_box.py ===\nclaim"
    )
    (tmp_path / "test_box.py").write_text("# Usage\nassert box.ready")
    doc = replay(tmp_path, "claim", "test", batch=batch)
    test = replay(tmp_path, "assert box.ready", "readme", batch=batch)
    assert observe(doc) == (("readme",), 6, 0)
    assert observe(test) == (("test",), 9, len(IDS))
    citation = test.evidence_citations[0]["citations"][0]
    assert "test_box.py" in citation["location"]
    wrong = replay(
        tmp_path, "claim", "test", batch=batch, pointer=citation["evidence_id"]
    )
    assert observe(wrong) == ((), 3, 0)
    # Stop the UTF-8 window before the test body, but inside its file header.
    window = (
        len("=== README.md ===\n".encode())
        + (tmp_path / "README.md").stat().st_size
        + 6
    )
    partial = replay(
        tmp_path,
        "assert box.ready",
        "test",
        batch=batch,
        pointer=citation["evidence_id"],
        window=window,
    )
    assert partial.coverage.status == "partial"
    assert observe(partial) == ((), 3, 0)
    visible = replay(tmp_path, "claim", "test", batch=batch, window=window)
    assert observe(visible) == (("readme",), 6, 0)


def test_directory_root_contributes_to_class(tmp_path):
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "example.md").write_text("assert ready")
    assert observe(replay(folder, "assert ready", "code", batch=True)) == (
        ("doc",),
        6,
        0,
    )


def seeds(path):
    """Take one non-heading line from each distinct accepted quote."""
    if path == BENCHMARK:
        return [next(line for line in path.read_text().splitlines() if line.startswith("from "))]
    result = json.loads(path.read_text(encoding="utf-8"))
    quotes = set()
    for row in result["evidence_citations"]:
        for citation in row["citations"]:
            for line in citation["quote"].splitlines():
                if line.strip() and not line.lstrip().startswith("#"):
                    quotes.add(line.strip())
                    break
    if not quotes:
        raise ValueError("No non-heading citation text to replay")
    return sorted(quotes)


def audit(path):
    examples = []
    cases = violations = flips = agree = shared_errors = 0
    quotes = seeds(path)
    with tempfile.TemporaryDirectory() as folder:
        for quote in quotes:
            rows = iter(challenge(Path(folder), quote))
            for single in rows:
                batch = next(rows)
                same = single["observed"] == batch["observed"]
                agree += same
                shared_errors += same and not single["ok"]
                for row in (single, batch):
                    cases += 1
                    violations += not row["ok"]
                    changed = row["expected"][2] != row["observed"][2]
                    flips += changed
                    if not row["ok"] and len(examples) < 2:
                        examples.append(row)
    return dict(
        seed=path.name,
        quotes=len(quotes),
        cases=cases,
        violations=violations,
        feedback_changes=flips,
        agreeing_pairs=agree,
        wrong_agreeing_pairs=shared_errors,
        examples=examples,
    )


if __name__ == "__main__":
    failed = False
    for seed in map(Path, sys.argv[1:] or [BENCHMARK]):
        report = audit(seed)
        print(json.dumps(report))
        failed |= bool(report["violations"])
    sys.exit(int(failed))
