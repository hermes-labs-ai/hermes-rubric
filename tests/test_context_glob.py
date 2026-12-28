"""Context globs must disclose a matched file that could not be read."""

from __future__ import annotations

from pathlib import Path

from hermes_rubric.inputs import load_context_path

WINDOW = 1000


def _two_files(tmp_path):
    (tmp_path / "a.md").write_text("alpha")
    (tmp_path / "b.md").write_text("beta")
    return str(tmp_path / "*.md")


def _fail_read_for(monkeypatch, name):
    original = Path.read_text

    def fake(self, *args, **kwargs):
        if self.name == name:
            raise OSError("permission denied")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fake)


def test_unreadable_match_keeps_sibling_and_is_disclosed(tmp_path, monkeypatch):
    pattern = _two_files(tmp_path)
    _fail_read_for(monkeypatch, "b.md")
    loaded = load_context_path(pattern, window_bytes=WINDOW)
    coverage = loaded.coverage(WINDOW)
    assert "alpha" in loaded.content
    assert "beta" not in loaded.content
    assert coverage.total_sources == 2
    assert coverage.considered_sources == 1
    assert coverage.status == "partial"
    limitations = " ".join(coverage.limitations)
    assert "1 matched context source could not be read." in limitations
    assert "b.md" not in limitations and str(tmp_path) not in limitations


def test_unreadable_match_does_not_echo_exception_text(tmp_path, monkeypatch):
    pattern = _two_files(tmp_path)
    _fail_read_for(monkeypatch, "b.md")
    coverage = load_context_path(pattern, window_bytes=WINDOW).coverage(WINDOW)
    assert "permission denied" not in " ".join(coverage.limitations)


def test_all_readable_matches_stay_complete(tmp_path):
    pattern = _two_files(tmp_path)
    loaded = load_context_path(pattern, window_bytes=WINDOW)
    coverage = loaded.coverage(WINDOW)
    assert "alpha" in loaded.content
    assert "beta" in loaded.content
    assert coverage.total_sources == coverage.considered_sources == 2
    assert coverage.status == "complete"
    assert coverage.limitations == ()


def test_several_unreadable_matches_give_one_limitation(tmp_path, monkeypatch):
    pattern = _two_files(tmp_path)

    def fake(self, *args, **kwargs):
        raise OSError("permission denied")

    monkeypatch.setattr(Path, "read_text", fake)
    coverage = load_context_path(pattern, window_bytes=WINDOW).coverage(WINDOW)
    text = " ".join(coverage.limitations)
    assert text.count("2 matched context sources could not be read.") == 1
    assert "a.md" not in text and "b.md" not in text
