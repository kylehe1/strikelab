import json

import pytest

from benchmarks import heavy, pose


def test_worker_selection(monkeypatch):
    monkeypatch.setattr(pose.subprocess, "Popen", lambda cmd, **kwargs: cmd)
    assert pose.worker("IMAGE")[-1] == "IMAGE"
    assert pose.worker("IMAGE", heavy=True)[-2:] == ["IMAGE", "--heavy"]


@pytest.mark.parametrize("repeat", [1, 2])
def test_freeze_before_scoring(tmp_path, monkeypatch, repeat):
    monkeypatch.setattr(heavy, "REVIEW", tmp_path)
    monkeypatch.setattr(heavy, "inputs", lambda: ({}, {}))
    folder = tmp_path/"new"

    def simulate(config, frames, path):
        value = 1 if path.name == "first.json" else repeat
        path.write_text(str(value))
        return [value]

    monkeypatch.setattr(heavy, "run_pass", simulate)
    if repeat == 1:
        heavy.freeze(folder)
        frozen = json.loads((folder/"frozen.json").read_text())
        assert frozen == {name: heavy.digest(folder/name) for name in ("first.json", "repeat.json")}
    else:
        with pytest.raises(ValueError, match="Repeat mismatch"):
            heavy.freeze(folder)
        assert not (folder/"frozen.json").exists()
    with pytest.raises(FileExistsError):
        heavy.freeze(folder)


@pytest.mark.parametrize("points, nearest, pattern", [
    ([[0, 0], [100, 0]], "LR", "same"),
    ([[99, 0], [1, 0]], "RL", "reversal"),
    ([[0, 0], [10, 0]], "LL", "mixed"),
    ([[30, 0], [70, 0]], "LR", "misplaced"),
    ([[47, 0], [100, 0]], "?R", "unresolved"),
    ([[float("nan"), 0], [100, 0]], "-R", "missing"),
])
def test_ankle_patterns(points, nearest, pattern):
    import numpy as np
    from benchmarks.heavy_review import measure
    r = measure(np.array([[0, 0], [100, 0]]), [3, 3], np.array(points))
    assert (r["nearest"], r["pattern"]) == (nearest, pattern)
    assert r["L_exchanged"] == points[1][0]


def test_uncertainty_and_neighborhood_boundaries():
    import numpy as np
    from benchmarks.heavy_review import measure
    refs = np.array([[0, 0], [100, 0]])
    r = measure(refs, [3, 3], np.array([[-25, 0], [100, 0]]))
    assert r["L_status"] == "outside"
    assert r["L_original"] == 25 and r["L_original_diameters"] == 25/104
    assert r["pattern"] == "same" and r["sensitivity"] == "mixed"


def test_changed_prediction_rejected(tmp_path):
    from benchmarks.heavy_review import verify
    file = tmp_path/"first.json"
    file.write_text("original")
    hashes = {file.name: heavy.digest(file)}
    verify(tmp_path, hashes)
    file.write_text("changed")
    with pytest.raises(ValueError, match="Input changed"):
        verify(tmp_path, hashes)
