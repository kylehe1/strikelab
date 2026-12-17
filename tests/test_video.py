from fractions import Fraction
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from benchmarks.verify import check_timing, load
from strikelab import video


def source(monkeypatch, pts):
    container = MagicMock()
    container.decode.return_value = [
        SimpleNamespace(pts=p, time_base=Fraction(1, 600), width=1920, height=1080)
        for p in pts
    ]
    context = MagicMock()
    context.__enter__.return_value = container
    monkeypatch.setattr(video.av, "open", lambda _: context)


def test_preserves_variable_timestamps_and_size(monkeypatch):
    source(monkeypatch, [2, 12, 23])
    frames = list(video.decode("sample.mov"))
    assert [f.index for f in frames] == [0, 1, 2]
    assert [f.timestamp for f in frames] == [Fraction(p, 600) for p in (2, 12, 23)]
    assert (frames[0].image.width, frames[0].image.height) == (1920, 1080)


@pytest.mark.parametrize("pts", [[None], [2, 2], [2, 1]])
def test_invalid_timing(monkeypatch, pts):
    source(monkeypatch, pts)
    with pytest.raises(ValueError):
        list(video.decode("sample.mov"))


def test_gap():
    row = dict(original="sample", median_step_ms=10, max_step_ms=10, mean_fps=100)
    with pytest.raises(ValueError, match="max_step_ms"):
        check_timing([Fraction(p, 100) for p in (0, 1, 2, 5)], row)


def test_manifest():
    assert sum(int(r["decoded_frames"]) for r in load("recordings.csv").values()) == 42486
