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
    assert "Could not read context source" in limitations
    assert "b.md" in limitations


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
