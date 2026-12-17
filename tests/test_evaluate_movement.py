from fractions import Fraction

from benchmarks.movement import evaluate
from strikelab.movement import Event


def test_last_placement_and_actual_pts_error():
    times = [Fraction(v, 1000) for v in (0, 10, 21, 31, 40, 49, 60, 72)]
    events = [Event(0, 1, 2, 3, "translation"), Event(3, 4, 5, 7, "uncertain")]
    ref = dict(kick="test", mapped_visual=6)
    row = evaluate("test.mov", times, events, ref, dict(full=0))
    assert row["candidates"] == "2 5"
    assert row["onset"] == 5
    assert row["confirmation"] == 7
    assert row["error_frames"] == -1
    assert row["error_ms"] == -11
    assert row["evidence"] == "uncertain"


def test_abstention_has_no_numeric_error():
    row = evaluate("test.mov", [0, 1], [], dict(kick="test", mapped_visual=1), dict(full=0))
    assert row["onset"] is None
    assert row["error_ms"] is None
