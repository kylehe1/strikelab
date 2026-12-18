from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import pytest

from benchmarks import windows
from benchmarks.window_review import positions


@pytest.fixture
def source():
    return dict(status="confirmed", warnings=[], onset=dict(frame=100, pts=100),
                video=dict(pts=list(range(201)), time_base="1/20"))


def survey(first=0, stop=0):
    return dict(samples=list(range(0, 201, 4)), active=[first <= i < stop for i in range(50)],
                ambiguity=[], departures=[100])


def test_continuous_walk_back_does_not_extend_to_source_start(source):
    # Only activity flags reach this guard. A backward step could also be technique.
    data = survey(0, 14)
    assert windows.guarded(source, data, windows.WINDOWS["C"], Fraction(1, 4)) == (35, 130)


def test_lateral_approach_and_recovery_get_same_padding(source):
    data = survey(10, 40)
    assert windows.guarded(source, data, windows.WINDOWS["C"], Fraction(1, 2)) == (30, 140)
    assert windows.guarded(source, survey(), windows.WINDOWS["C"], 1) == (40, 130)


@pytest.mark.parametrize("length", [120, 131, 135])
def test_missing_tail_or_safety_margin(source, length):
    source["video"]["pts"] = list(range(length))
    assert windows.guarded(source, survey(0, 30), (3, 2), 1) is None


def test_outward_rounding_on_irregular_timestamps(source):
    source["video"]["pts"].remove(40)
    source["video"]["pts"].remove(130)
    assert windows.interval(source, *windows.WINDOWS["C"]) == (39, 129)


def test_eligibility_cannot_override_prior_hold_or_multiple_events(source):
    previous = dict(verification="passed", status="trimmed")
    assert not windows.eligible(source, survey(), previous)
    assert windows.eligible(source, dict(survey(), departures=[5, 100]), previous)
    assert windows.eligible(source, dict(survey(), ambiguity=["placement"]), previous)
    assert windows.eligible(source, survey(), dict(previous, status="retain", reason="held"))
    assert windows.eligible(dict(source, status="uncertain", warnings=["weak"]), survey(), previous)


def test_review_includes_exact_edges_and_displacement():
    times = [i/20 for i in range(201)]
    row = dict(raw_first=40, raw_last=130, kick=100, first=31, stop=140)
    stills, motion = positions(times, row)
    assert stills == [20, 30, 40, 50, 60, 80, 90, 100, 110, 120, 130, 140, 150, 31, 139]
    assert motion[0] == 20 and motion[-1] == 150 and len(motion) == 79


@pytest.mark.parametrize("status", ["confirmed", "uncertain"])
def test_correct_frame_alone_is_insufficient(source, tmp_path, monkeypatch, status):
    def copy(operation, path, candidate, *args):
        candidate.write_bytes(b"trial")

    replay = dict(status=status, warnings=[], onset=dict(frame=60),
                  video=dict(pts=list(range(91)), time_base="1/20", frames=91))
    monkeypatch.setattr(windows, "media_call", copy)
    monkeypatch.setattr(windows, "analyze", lambda *args: (replay, []))
    dest = tmp_path/"candidate.MOV"
    row = dict(first=40, stop=131, kick=100)
    with ThreadPoolExecutor(1) as worker:
        windows.trial(tmp_path/"original.MOV", row, source, dest, worker)
    assert row["mapped_frame"] == 100
    assert dest.exists() == (status == "confirmed")
