from fractions import Fraction

import numpy as np
import pytest

from benchmarks import pose
from benchmarks.pose_evaluation import eligible, gap, inspect_mode, read_run
from benchmarks.pose_review import playback, selection


def test_absolute_timing():
    pts = [0, 10, 20, 31, 41]
    assert [pose.milliseconds(Fraction(t, 2400), None) for t in pts] == [0, 4, 8, 13, 17]
    with pytest.raises(ValueError, match="model time"):
        pose.milliseconds(Fraction(21, 2400), 9)


def test_geometry_preserves_outside_and_missing():
    points = np.array([[.5, .25], [-.1, .9], [1, .2], [np.nan, np.nan]])
    xy, outside = pose.project(points, 1920, 1080)
    assert xy[:3].tolist() == [[960, 270], [-192, 972], [1920, 216]]
    assert outside.tolist() == [False, True, True, False]
    assert np.isnan(xy[-1]).all()


def test_fresh_process_per_mode(monkeypatch):
    calls = []

    def start(cmd, **kwargs):
        calls.append(cmd)
        return object()

    monkeypatch.setattr(pose.subprocess, "Popen", start)
    first = pose.worker("VIDEO")
    assert pose.worker("VIDEO") is not first
    pose.worker("IMAGE")
    assert [cmd[-1] for cmd in calls] == ["VIDEO", "VIDEO", "IMAGE"]


@pytest.mark.parametrize("indices", [[0, 2], [0, 1, 1], [0, 2, 1], []])
def test_incomplete(indices):
    with pytest.raises(ValueError, match="Incomplete"):
        pose.check_count(indices, 3)


def test_gap_irregular():
    assert gap([True, False, False, True], np.array([0, 4, 8, 13]), Fraction(1, 1000)) == (2, 9)
    assert gap([True], [5], Fraction(1, 1000)) == (0, 0)


def test_screen_excludes_missing_low_and_outside():
    image = np.ones((3, 33, 5))*.7
    image[0] = np.nan
    image[1, 27, 3] = .1
    outside = np.zeros((3, 33), bool)
    outside[1, 28] = True
    mask = eligible(dict(image=image, outside=outside))
    assert not mask[0].any() and not mask[1, 27:29].any() and mask[2].all()


def test_swaps_are_only_review_candidates():
    image = np.ones((5, 33, 5))
    xy = np.zeros((5, 33, 2))
    xy[:, ::2] = 120
    xy[2] = 120-xy[2]
    data = dict(image=image, xy=xy, outside=np.zeros((5, 33), bool), detected=np.ones(5, bool))
    result = inspect_mode(data, np.arange(-2, 3)/240)
    assert result["swap_candidates"] == [2, 3]
    assert xy[2, 27, 0] == 120


def test_reference_overlap_and_preview_clock():
    times = [Fraction(i-600, 240) for i in range(1000)]
    selected = selection(4, 600, times)
    assert [i for i in sorted(selected) if "dense" in selected[i]] == list(range(588, 613))
    assert selected[600] == ["onset+0", "dense"]
    preview = playback(np.array(times, float))
    assert preview[0] == 120 and 600 in preview
    assert np.diff(preview).min() == 3 and np.diff(preview).max() == 12


def test_reject_mapping_mismatch(tmp_path):
    tmp_path = tmp_path/"IMAGE"
    tmp_path.mkdir()
    (tmp_path/"config.json").write_text('{"time_base":"1/600","errors":{},"mode":"IMAGE"}')
    np.savez(tmp_path/"observations.npz", index=[0, 1], pts=[10, 21])
    with pytest.raises(ValueError, match="timeline"):
        read_run(tmp_path, [10, 20], Fraction(1, 600))


def test_gap_at_review_boundary():
    assert gap([False, False], [20, 31, 41], Fraction(1, 1000)) == (2, 21)


def test_preprocessing_and_orientation():
    from types import SimpleNamespace
    import av

    frame = av.VideoFrame.from_ndarray(np.full((16, 16, 3), [220, 20, 40], np.uint8),
                                       format="rgb24").reformat(format="yuv420p", dst_colorspace="ITU709")
    image = SimpleNamespace(format=frame.format, colorspace=1, color_trc=1,
                            color_primaries=1, color_range=1, rotation=0, reformat=frame.reformat)
    pixels = pose.rgb(image)
    assert pixels.shape == (16, 16, 3)
    np.testing.assert_allclose(pixels[0, 0], [220, 20, 40], atol=5)
    image.rotation = 90
    with pytest.raises(ValueError, match="orientation"):
        pose.rgb(image)


def test_worker_response_identity():
    from io import BytesIO
    from types import SimpleNamespace

    proc = SimpleNamespace(stdin=BytesIO(), stdout=BytesIO(b'{"index":7}\n'))
    with pytest.raises(ValueError, match="Frame mismatch"):
        pose.exchange(proc, 8, 100, np.zeros((2, 2, 3), np.uint8))
