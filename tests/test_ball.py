import numpy as np

from strikelab.ball import locate


def scene(x=None, y=125, radius=38, invert=False):
    rows, cols = np.indices((240, 400))
    image = np.full(rows.shape, 115, dtype="u1")
    # Stationary circular distractor.
    image[(rows-40)**2 + (cols-210)**2 < 28**2] = 230
    if x is not None:
        inside = (rows-y)**2 + (cols-x)**2 <= radius**2
        image[inside] = np.where(((cols[inside]-x)//14) % 2, 235, 10)
    return 255-image if invert else image


def test_static_and_transient():
    assert not locate([scene(90)] * 32)
    assert not locate([scene()] * 12 + [scene(90)] * 2 + [scene()] * 15)


def test_placement_occlusion_and_scale():
    for x, r, invert in [(80, 30, False), (305, 54, True)]:
        ball = scene(x, radius=r, invert=invert)
        empty = scene(invert=invert)
        images = [empty]*6 + [ball]*15 + [empty]*2 + [ball]*14 + [empty]*20
        result = locate(images)[0]
        assert np.hypot(result.x-x, result.y-125) <= .2*r
        assert abs(result.radius-r) <= .2*r
        assert result.first == 6 and result.last == 36
        assert 0 < result.confidence <= 1


def test_repositioning():
    frames = [scene(85)]*35 + [scene(310)]*25 + [scene()]*27
    results = locate(frames)
    assert abs(results[0].x-310) < 8
    assert any(abs(b.x-85) < 8 for b in results)
    assert results == locate(frames)
