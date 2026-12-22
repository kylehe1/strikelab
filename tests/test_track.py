from itertools import product

import numpy as np
import pytest

from strikelab.phases import phases
from strikelab.track import ANKLE, chains, load_rules, missing, select, solve, track

RULES, _ = load_rules()
SIZE = (1920, 1080)


def legs(n=40):
    x = np.zeros((n, 2, 6, 2))
    x[:, 0, :, 0], x[:, 1, :, 0] = 100, 400
    x[:, :, :, 1] = [50, 100, 200, 300, 310, 320]
    x[..., 0] += np.arange(n)[:, None, None]
    return x


def box(x, width=100):
    return np.array([x, 0, x+width, 200.])


def test_solution_matches_exhaustive_search():
    rng = np.random.default_rng(175)
    rules = RULES["assignment"]
    for n in range(1, 8):
        q, ts = rng.random((n, 2, 5, 2)), np.cumsum(rng.integers(8, 14, n))

        def cost(path):
            total, previous = .015*sum(path), None
            for i in range(1, n):
                delta = q[i, ::1-2*path[i], 1:]-q[i-1, ::1-2*path[i-1], 1:]
                total += np.linalg.norm(delta, axis=-1).mean()
                if previous is not None:
                    residual = delta-previous*(ts[i]-ts[i-1])/(ts[i-1]-ts[i-2])
                    total += .5*np.linalg.norm(residual, axis=-1).mean()
                previous = delta
            return total

        costs = {path: cost(path) for path in product(range(2), repeat=n)}
        path, margin = solve(q, ts, rules)
        assert tuple(path) == min(costs, key=costs.get)
        for i in range(n):
            other = min(v for p, v in costs.items() if p[i] != path[i])
            assert margin[i] == pytest.approx(other-costs[tuple(path)])


def test_exchanged_legs_are_restored_without_changing_raw():
    x = legs()
    x[14:20, :, 1:] = x[14:20, ::-1, 1:]
    saved = x.copy()
    y, exchanged, reasons = track(x, np.arange(len(x)), SIZE, RULES)
    assert np.array_equal(y, legs()) and np.array_equal(x, saved)
    assert np.flatnonzero(exchanged).tolist() == list(range(14, 20))
    assert not any(any(pair) for pair in reasons)


def test_withholding():
    x = legs()
    x[7, :, 1:, 0] = 250
    x[18] = np.nan
    x[30, 1, ANKLE] = [-5, 320]
    reasons = track(x, np.arange(len(x)), SIZE, RULES)[2]
    assert all("ambiguous" in reason for reason in reasons[7])
    assert reasons[18] == ["missing", "missing"] == missing(x)[18]
    assert not any(reasons[19])
    assert all(name in reasons[30][1] for name in ("shin", "outside", "residual"))


def test_v3_has_no_opposite_knee_veto():
    # The kicking ankle passes the support knee at a plausible shin length.
    x = legs()
    x[:, 1, 1:, 0] -= 200
    x[:, 1, ANKLE:, 1] = 190
    x[:, 1, ANKLE, 0] = x[:, 0, 2, 0]+15
    ankle, own, other = x[20, 1, ANKLE], x[20, 1, 2], x[20, 0, 2]
    assert np.linalg.norm(ankle-other) < np.linalg.norm(ankle-own)
    reasons = track(x, np.arange(len(x)), SIZE, RULES)[2]
    assert not any(any(pair) for pair in reasons)


def test_all_missing():
    x = np.full((5, 2, 6, 2), np.nan)
    assert track(x, np.arange(5), SIZE, RULES)[2] == [["missing"]*2]*5


def test_selection_follows_overlap():
    a, b = box(0), box(500)
    boxes = [np.array([b, a+5]), np.empty((0, 4)), np.array([a]), np.array([b, a+3]),
             np.array([b])]
    choice, review = select(boxes, 3, np.array([50., 190.]))
    assert choice.tolist() == [1, -1, 0, 1, 0]
    assert review == [0, 3, 4]
    assert select([np.empty((0, 4))]*2, 0, np.zeros(2))[0].tolist() == [-1, -1]


def test_halpe_mapping():
    people = np.arange(2*26*2).reshape(2, 26, 2)
    x = chains([people, []], [1, -1], RULES)
    assert np.array_equal(x[0, 0, ANKLE], people[1, 15])
    assert np.array_equal(x[0, 1, 5], people[1, 21])
    assert np.isnan(x[1]).all()


def kick(kicking):
    """Ball at (1000, 800), radius 50, 100 fps. Plant, swing, lift, then landing."""
    t = np.arange(-600, 751, 10.)
    ankle = np.zeros((len(t), 2, 2))
    ankle[:, 1-kicking] = [900, 800]
    ankle[t < -200, 1-kicking, 0] = 900+(t[t < -200]+200)*2
    ankle[:, kicking, 0] = np.interp(t, [-600, -150, 0, 200], [0, 600, 960, 1200])
    ankle[:, kicking, 1] = np.interp(t, [0, 150, 300, 450], [800, 500, 500, 800])
    x = np.zeros((len(t), 2, 6, 2))
    x[:, :, ANKLE] = ankle
    return x, t


@pytest.mark.parametrize("kicking", [0, 1])
def test_phases_follow_the_kicking_foot(kicking):
    x, t = kick(kicking)
    ball = dict(x=1000, y=800, radius=50)
    phase = phases(x, t, ball, kicking)
    assert list(dict.fromkeys(phase)) == ["Approach", "Plant", "Swing", "Strike",
                                          "Follow-through", "Landing"]
    assert phase[t == 0] == "Strike"
    assert 400 < t[phase == "Landing"][0] <= 460
    # A window that ends mid-flight leaves landing unassigned.
    early = t <= 350
    assert "Landing" not in phases(x[early], t[early], ball, kicking)
    x[5] = np.nan
    assert phases(x, t, ball, kicking)[5] == ""
