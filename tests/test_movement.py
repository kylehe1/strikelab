import av
import numpy as np
import pytest

from strikelab.movement import Region, detect, sample


def scene():
    rng = np.random.default_rng(4)
    turf = rng.integers(90, 120, (96, 96), dtype="u1")
    ball = turf.copy()
    ball[24:72, 24:72] = rng.integers(50, 240, (48, 48), dtype="u1")
    return turf, ball


def kick(turf, ball):
    frames = []
    for dx in (6, 18, 42):
        frame = turf.copy()
        frame[:, 24+dx:] = ball[:, 24:96-dx]
        frames.append(frame)
    return frames


def run(sequence, fps=60):
    return detect(np.arange(len(sequence)) / fps, np.stack(sequence))


@pytest.mark.parametrize("fps", [60, 120, 240])
def test_placement_and_departure(fps):
    turf, ball = scene()
    events = run([turf]*fps + [ball]*fps + kick(turf, ball) + [turf]*fps, fps)
    event, = events
    assert event.onset == 2*fps
    assert fps <= event.stable_start < event.stable_end < event.onset < event.confirmation
    assert event.evidence == "translation"


def test_multiple_placements():
    turf, ball = scene()
    first = [ball]*60 + kick(turf, ball) + [turf]*60
    second = [np.flipud(ball)]*60 + kick(turf, np.flipud(ball)) + [turf]*60
    events = run(first + second)
    assert [e.onset for e in events] == [60, len(first)+60]


def test_shadow_occlusion_and_setup():
    turf, ball = scene()
    shoe = np.full_like(ball, 220)
    assert not run([ball]*60 + [ball-35]*60)
    assert not run([ball]*60 + [shoe, turf, shoe]*3 + [ball]*60)
    assert not run([turf]*60 + [ball]*60)
    assert not run([ball]*10 + kick(turf, ball) + [turf]*60)
    assert not run([ball]*60 + kick(turf, ball))


def test_camera_shift():
    _, ball = scene()
    assert not run([ball]*60 + [np.roll(ball, d, axis=1) for d in (4, 8, 12)]
                   + [np.roll(ball, 40, axis=1)]*60)


@pytest.mark.parametrize("fmt", ["yuv420p", "yuv420p10le"])
def test_sampling_native_center_and_padding(fmt):
    image = av.VideoFrame(110, 100, fmt)
    plane = image.planes[0]
    ten = fmt.endswith("10le")
    rows = np.frombuffer(plane, "<u2" if ten else "u1").reshape(100, -1)
    rows[:] = 0
    rows[50, 55] = 800 if ten else 200
    crop = sample(image, Region(55, 50, 16))
    assert crop[48, 48] == 200 and crop.sum() == 200
    with pytest.raises(ValueError):
        sample(image, Region(0, 0, 16))


def test_uncertain_when_pattern_vanishes_without_translation():
    turf, ball = scene()
    curtain = np.full_like(ball, 125)
    events = run([ball]*60 + [curtain, np.flipud(ball)] + [turf]*60)
    assert len(events) == 1
    assert events[0].evidence == "uncertain"


def test_insufficient_video():
    assert detect([], []) == []
    with pytest.raises(ValueError):
        detect([0], [])
