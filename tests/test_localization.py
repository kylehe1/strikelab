from fractions import Fraction
from types import SimpleNamespace

import numpy as np

from benchmarks import sample
from benchmarks.localization import measure
from strikelab.ball import Ball


def test_tolerance_and_stationary_span():
    ball = Ball(110, 100, 60, 3, 8, 5, .6)
    assert measure(ball, 3, 100, 100, 50)["success"]
    assert not measure(ball, 9, 100, 100, 50)["success"]
    assert not measure(ball, 4, 99, 100, 50)["success"]
    assert not measure(ball, 4, 110, 100, 49)["success"]
    assert not measure(None, 4, 110, 100, 49)["success"]


def test_sample_preserves_source_indices_pts_and_origin(monkeypatch, tmp_path):
    base = Fraction(1, 1000)
    image = SimpleNamespace(to_ndarray=lambda format: np.zeros((8, 12), dtype="u1"))
    frames = [SimpleNamespace(index=i, timestamp=t*base, time_base=base, pts=t, image=image)
              for i, t in enumerate([12, 210, 214, 412, 490])]
    monkeypatch.setattr(sample, "decode", lambda _: iter(frames))
    path = tmp_path / "sample.npz"
    assert sample.sample("sample.mov", path) == (5, 3)
    with np.load(path) as cache:
        assert cache["indices"].tolist() == [0, 2, 3]
        assert cache["pts"].tolist() == [12, 214, 412]
        assert cache["base"].tolist() == [1, 1000]
        assert cache["frames"].shape == (3, 8, 12)
