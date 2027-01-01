import cv2
import numpy as np
import pytest

from strikelab import measure
from strikelab.replay import proof
from strikelab.track import SIDES

BALL = dict(x=960., y=800., radius=50.)
T = np.arange(-240, 181)*1000/240


def film(degrees=12, kmh=70, left=False, shrink=0, hidden=False):
    """A drawn ball leaves its spot while a leg swings behind it."""
    speed = kmh/36/measure.BALL_CM*2*BALL["radius"]  # Pixels per ms.
    a = np.deg2rad(degrees)
    sign = -1 if left else 1
    for t in T:
        image = np.full((1080, 1920, 3), (60, 130, 60), np.uint8)
        gone = max(t, 0)
        x = BALL["x"]+sign*np.cos(a)*speed*gone
        y = BALL["y"]-np.sin(a)*speed*gone
        foot = BALL["x"]-sign*(60-2.5*np.clip(t, -200, 90))
        cv2.line(image, (int(BALL["x"]-sign*150), 300), (int(foot), int(790-gone)), (20, 20, 20), 70)
        if not (hidden and t > 0):
            cv2.circle(image, (round(x), round(y)), round(BALL["radius"]/(1+shrink*gone)),
                       (250, 250, 250), -1)
        yield image


def launch(**kwargs):
    seen = measure.Collect(T)
    for _ in seen.through(film(**kwargs)):
        pass
    return measure.launch(seen, BALL)


def feet(widths):
    """A still standing (left) foot whose middle is this far along from the ball."""
    x = np.zeros((len(T), 2, 6, 2))
    x[:, 0, measure.HEEL] = BALL["x"]+100*widths-60, 850
    x[:, 0, measure.TOE] = BALL["x"]+100*widths+60, 850
    return x, [["", ""] for _ in T]


@pytest.mark.parametrize(("degrees", "kmh", "left"), [(12, 70, False), (25, 45, True), (3, 95, False)])
def test_side_view_gives_angle_and_speed(degrees, kmh, left):
    shot = launch(degrees=degrees, kmh=kmh, left=left)
    assert shot["degrees"] == pytest.approx(degrees, abs=1)
    assert shot["kmh"] == pytest.approx(kmh, rel=.06)
    assert shot["direction"] == (-1 if left else 1) and abs(shot["turn"]) < 15


def test_unclear_views_are_left_out():
    away, hidden = launch(kmh=25, shrink=.006), launch(hidden=True)
    assert "from the side" in away["reason"] and "degrees" not in away
    assert "could not follow" in hidden["reason"]
    foot = measure.plant(*reorder(feet(0)), BALL, SIDES.index("right"), away)
    assert "cm" not in foot
    page = measure.section(away, foot, measure.lean(reorder(feet(0))[0], T, away))
    assert "Not measured" in page and "could not measure yours" in page and "See it" not in page
    assert "2.jpg" in page


def reorder(pose):
    x, reasons = pose
    return x, T, reasons


@pytest.mark.parametrize(("widths", "left", "tip"), [(-.8, False, True), (-.3, False, False),
                                                     (.8, False, False), (.8, True, True)])
def test_foot_is_measured_along_the_shot(widths, left, tip):
    shot = dict(degrees=12., kmh=70., direction=-1 if left else 1, turn=0.)
    foot = measure.plant(*reorder(feet(widths)), BALL, SIDES.index("right"), shot)
    ahead = -widths if left else widths
    assert foot["cm"] == pytest.approx(ahead*measure.BALL_CM)
    page = measure.section(shot, foot, dict(reason="x"))
    assert ("so start here" in page) == ('name="goal" open' in page) == tip
    assert f"{round(abs(foot['cm']))} cm {'ahead' if ahead > 0 else 'behind'}" in page


def test_unclear_foot_gives_no_number():
    shot = dict(degrees=12., kmh=70., direction=1, turn=0.)
    x, reasons = feet(-.8)
    held = [["withheld", ""] for _ in T]
    assert "not clear" in measure.plant(x, T, held, BALL, 1, shot)["reason"]
    x[:, 0, :, 0] += T[:, None]*3  # Still sliding.
    foot = measure.plant(x, T, reasons, BALL, 1, shot)
    assert "moving" in foot["reason"]
    page = measure.section(shot, foot, dict(reason="x"))
    assert "Not clear" in page and "goal\" open" not in page


def test_proof_sits_on_the_original_panel():
    shot = dict(points=[[250, 1000., 790., 50.], [255, 1100., 770., 50.]])
    marks = proof(shot, dict(index=235, foot=[800., 850.]), dict(reason="x"), BALL)
    assert marks["launch"]["frame"] == 255 and marks["plant"]["frame"] == 235
    assert marks["launch"]["circles"][1] == [550, 477, 25]
    assert proof(*[dict(reason="x")]*3, BALL) == {}


@pytest.mark.parametrize("left", [False, True])
def test_lean_is_measured_against_the_shot(left):
    x = np.zeros((len(T), 2, 6, 2))
    x[:, :, 1], x[:, :, 0] = (900, 600), (900+(100 if left else -100), 600-100*3**.5)
    shot = dict(degrees=12., kmh=70., direction=-1 if left else 1, turn=0.)
    body = measure.lean(x, T, shot)
    assert body["degrees"] == pytest.approx(30)
    assert "30° back" in measure.section(shot, dict(reason="x"), body)
    assert proof(shot, dict(reason="x"), body, BALL)["lean"]["frame"] == body["index"]
    assert "reason" in measure.lean(x*np.nan, T, shot)


def test_close_ups_show_the_ball_even_at_the_edge(tmp_path):
    ball = dict(x=30., y=1050., radius=50.)
    seen = measure.Collect(T)
    images = []
    for i, _ in enumerate(T):
        image = np.zeros((1080, 1920, 3), np.uint8)
        cv2.circle(image, (30, 1050), 50, (200, 40, 40), -1)
        images.append(image)
    assert sum(1 for _ in seen.through(images)) == len(T)
    assert [round(T[i]) for i in seen.strike] == [-12, 0, 12]
    measure.pictures(seen, ball, tmp_path)
    for n in (1, 2, 3):
        picture = cv2.imread(str(tmp_path/f"{n}.jpg"))
        assert picture.shape == (600, 800, 3)
        assert picture[330, 400, 2] > 150 > picture[330, 400, 0]  # Red, just under the line.
