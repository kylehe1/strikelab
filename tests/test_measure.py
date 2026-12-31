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
    page = measure.section(away, foot)
    assert "Not measured" in page and "One thing" not in page and "See it" not in page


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
    page = measure.section(shot, foot)
    assert ("One thing to try" in page) == tip and ("behind" in page) and "ten players" in page


def test_unclear_foot_gives_no_number():
    shot = dict(degrees=12., kmh=70., direction=1, turn=0.)
    x, reasons = feet(-.8)
    held = [["withheld", ""] for _ in T]
    assert "not clear" in measure.plant(x, T, held, BALL, 1, shot)["reason"]
    x[:, 0, :, 0] += T[:, None]*3  # Still sliding.
    foot = measure.plant(x, T, reasons, BALL, 1, shot)
    assert "moving" in foot["reason"]
    assert "Not clear" in measure.section(shot, foot) and "One thing" not in measure.section(shot, foot)


def test_proof_sits_on_the_original_panel():
    shot = dict(points=[[250, 1000., 790., 50.], [255, 1100., 770., 50.]])
    marks = proof(shot, dict(index=235, foot=[800., 850.]), BALL)
    assert marks["launch"]["frame"] == 255 and marks["plant"]["frame"] == 235
    assert marks["launch"]["circles"][1] == [550, 477, 25]
    assert proof(dict(reason="x"), dict(reason="x"), BALL) == {}
