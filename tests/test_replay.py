from concurrent.futures import ThreadPoolExecutor
import csv
from fractions import Fraction
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import sys

import av
import numpy as np
import pytest

from strikelab import replay
from strikelab.frames import read

WORKER = '''
import json, sys
print(json.dumps(dict(python="stub")), flush=True)
stream = sys.stdin.buffer
while header := stream.readline():
    index, height, width = map(int, header.split())
    stream.read(height*width*3)
    points = [[0, 0]]*26
    for side in (0, 1):
        for joint, y in ((5, 300), (11, 500), (13, 600), (15, 700), (24, 710), (20, 715)):
            points[joint+side] = [600+200*side+index, y]
    print(json.dumps(dict(index=index, boxes=[[500, 200, 1000, 800]], keypoints=[points],
                          scores=[[1]*26], seconds=0)), flush=True)
'''


@pytest.mark.parametrize(("n", "onset", "expected"), [
    (1000, 500, (260, 680)),
    (300, 100, (0, 280)),
    (300, 250, (10, 299)),
])
def test_window_is_bounded_by_the_source(n, onset, expected):
    ids = replay.window(list(range(0, n*10, 10)), Fraction(1, 2400), onset, 1, .75)
    assert (ids[0], ids[-1]) == expected and np.all(np.diff(ids) == 1)


def test_window_uses_timestamps_not_frame_rate():
    pts = [0, 10, 20, 500, 1000, 1010, 1700, 1760, 1900]
    assert replay.window(pts, Fraction(1, 1000), 4, 1, .75).tolist() == list(range(0, 8))


def test_model_verification(tmp_path):
    spec = spec_from_file_location("rtm_worker", replay.RTM/"worker.py")
    worker = module_from_spec(spec)
    spec.loader.exec_module(worker)
    data = b"model"
    entry = dict(file="pose.onnx", bytes=len(data), sha256=sha256(data).hexdigest())
    manifest = tmp_path/"models.json"
    manifest.write_text(json.dumps(dict(pose=entry)))
    with pytest.raises(ValueError, match="Missing pose model"):
        worker.verify(manifest, tmp_path)
    (tmp_path/"pose.onnx").write_bytes(data)
    assert worker.verify(manifest, tmp_path) == dict(pose=tmp_path/"pose.onnx")
    (tmp_path/"pose.onnx").write_bytes(b"other")
    with pytest.raises(ValueError, match="Unverified pose model"):
        worker.verify(manifest, tmp_path)


def make_clip(path, size=(1920, 1080), frames=45):
    with av.open(str(path), "w") as container:
        stream = container.add_stream("libx264", rate=20)
        context = stream.codec_context
        context.width, context.height = size
        context.pix_fmt = "yuv420p"
        context.color_range = context.colorspace = 1
        context.color_primaries = context.color_trc = 1
        context.options = dict(preset="ultrafast")
        for i in range(frames):
            gray = np.full((size[1], size[0]), 60+i, "u1")
            container.mux(stream.encode(av.VideoFrame.from_ndarray(gray, format="gray")))
        container.mux(stream.encode())
    with av.open(str(path)) as container:
        frames = list(container.decode(video=0))
    return [f.pts for f in frames], Fraction(frames[0].time_base)


@pytest.fixture
def recording(tmp_path, monkeypatch):
    path = tmp_path/"<kick>.mov"
    pts, base = make_clip(path)
    result = dict(recording=path.name, status="confirmed", reason=None, warnings=[],
                  video=dict(pts=pts, time_base=str(base), mean_fps=20., frames=len(pts)),
                  ball=dict(x=900., y=700., radius=50.), onset=dict(frame=25, pts=pts[25]))
    monkeypatch.setattr(replay, "analyze", lambda *args: (result, []))
    monkeypatch.setattr(replay, "ProcessPoolExecutor", lambda *a, **k: ThreadPoolExecutor(1))
    (tmp_path/"rtm").mkdir()
    (tmp_path/"rtm/worker.py").write_text(WORKER)
    monkeypatch.setattr(replay, "RTM", tmp_path/"rtm")
    monkeypatch.setattr(replay, "PYTHON", replay.Path(sys.executable))
    return path, result


@pytest.mark.parametrize("foot", ["left", "right"])
def test_replay_end_to_end(recording, tmp_path, foot):
    path, result = recording
    out = tmp_path/"new/replay"
    assert replay.main([str(path), "--kicking-foot", foot, "--out", str(out)]) == 0
    with (out/"frames.csv").open() as file:
        rows = list(csv.DictReader(file))
    pts, base = result["video"]["pts"], Fraction(result["video"]["time_base"])
    assert [int(r["frame"]) for r in rows] == list(range(5, 41))
    assert [int(r["pts"]) for r in rows] == pts[5:41]
    assert float(rows[0]["RTMPose_v3_right_x"]) == 805
    with av.open(str(out/"replay.mp4")) as video:
        stamps = [f.pts*f.time_base for f in video.decode(video=0)]
    assert stamps == [(p-pts[5])*base*8 for p in pts[5:41]]
    run = json.loads((out/"run.json").read_text())
    assert run["source_sha256"] == sha256(path.read_bytes()).hexdigest()
    assert run["kicking_foot"] == foot and run["window"]["frames"] == 36
    assert "<kick>" not in (out/"index.html").read_text()
    assert len((out/"pose.jsonl").read_text().splitlines()) == 36
    assert [p.name for p in (tmp_path/"new").iterdir()] == ["replay"]


@pytest.mark.parametrize("status", ["uncertain", "miss"])
def test_uncertain_onset_stops_before_pose(recording, tmp_path, monkeypatch, capsys, status):
    path, result = recording
    result.update(status=status, reason="No departure", warnings=[])
    if status == "uncertain":
        result["warnings"] = ["Low localization score"]
    monkeypatch.setattr(replay, "estimate", lambda *args: pytest.fail("Pose ran"))
    assert replay.main([str(path), "--out", str(tmp_path/"out")]) == 1
    message = capsys.readouterr().err
    assert status in message and (result["warnings"] or [result["reason"]])[0] in message
    assert not (tmp_path/"out").exists()


def test_worker_error_leaves_no_folder(recording, tmp_path, capsys):
    path, _ = recording
    (tmp_path/"rtm/worker.py").write_text(
        "import json\nprint(json.dumps(dict(error='Unverified pose model')))")
    assert replay.main([str(path), "--out", str(tmp_path/"new/out")]) == 1
    assert "Unverified pose model" in capsys.readouterr().err
    assert not list((tmp_path/"new").iterdir())


def test_existing_output_is_kept(recording, tmp_path):
    out = tmp_path/"out"
    out.mkdir()
    with pytest.raises(SystemExit):
        replay.main([str(recording[0]), "--out", str(out)])


def test_wrong_size_and_timeline(tmp_path):
    path = tmp_path/"small.mov"
    pts, base = make_clip(path, (640, 360), 3)
    with pytest.raises(ValueError, match="1920 x 1080"):
        list(read(path, pts, base, 0, 2))
    path = tmp_path/"full.mov"
    pts, base = make_clip(path, frames=3)
    with pytest.raises(ValueError, match="timeline changed"):
        list(read(path, [p+1 for p in pts], base, 0, 2))
