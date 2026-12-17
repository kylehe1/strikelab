from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from benchmarks import baseline
from benchmarks.verify import load


@pytest.mark.parametrize(("values", "answer"), [
    ([22, 23, 22], None),
    ([23, 23, 0], 0),
    ([20.06, 24.96, 21.60], None),
    ([0, 23, 24, 25], 1),
])
def test_pair_rule(values, answer):
    assert baseline.first_change(np.array(values)) == answer


def test_median_and_unsigned_subtraction():
    patches = np.array([[[255, 0]]] * 8 + [[[0, 255]]] * 10, dtype=np.uint8)
    assert baseline.scores(patches)[8] == 255


def test_windows_use_source_indices_and_fresh_references(monkeypatch):
    class Image:
        def __init__(self, index):
            self.index = index

        def reformat(self, **kwargs):
            assert kwargs == dict(width=480, height=270, format="gray")
            return self

        def to_ndarray(self):
            gray = np.zeros((270, 480), dtype=np.uint8)
            if 15 <= self.index < 40:
                gray[1:3, 1:3] = 25
            return gray

    frames = [SimpleNamespace(timestamp=Fraction(i, 20), image=Image(i))
              for i in range(50)]
    monkeypatch.setattr(baseline, "decode", lambda _: frames)
    ref = dict(kick=1, x=2, y=2, half_width=1, mapped_visual=40, seconds=2,
               start_inclusive=15, end_exclusive=41)
    rows = list(baseline.replay(Path("sample.mov"), ref))
    assert {r["mode"]: r["prediction"] for r in rows} == {
        "matched": "miss", "full": 15, "one_second_lead": 40,
    }


def test_session_inputs():
    assert load("references.csv").keys() == load("recordings.csv").keys() == (
        load("expected-baseline.csv").keys()
    )
