import json
import subprocess
import sys
from fractions import Fraction
from types import SimpleNamespace

import av
import numpy as np
import pytest

from strikelab import pipeline
from strikelab.movement import Event


def test_last_stationary_requires_matching_texture():
    crops = np.zeros((10, 96, 96), dtype="u1")
    event = Event(1, 5, 9, 25, "translation")
    assert pipeline.last_stationary(crops, event) == 8
    crops[7:, ::4] = 255
    assert pipeline.last_stationary(crops, event) == 6


def test_timestamp_mismatch(monkeypatch):
    frame = SimpleNamespace(index=0, pts=1, time_base=Fraction(1, 60))
    monkeypatch.setattr(pipeline, "decode", lambda _: [frame])
    with pytest.raises(ValueError, match="timeline changed"):
        pipeline.measure("test.mov", [], frame.time_base, [0])


def make_clip(path, kick):
    yy, xx = np.indices((240, 400))
    with av.open(str(path), "w") as container:
        stream = container.add_stream("mpeg4", rate=30)
        stream.cctx.width, stream.cctx.height = 400, 240
        stream.cctx.pix_fmt = "yuv420p"
        for i in range(180):
            x = 140 + (max(0, i-89)*18 if kick else 0)
            gray = np.full(xx.shape, 115, "u1")
            mask = (xx-x)**2 + (yy-120)**2 <= 40**2
            pattern = np.where(((xx-x)//12 + yy//15) % 2, 230, 10)
            gray[mask] = pattern[mask]
            for packet in stream.encode(av.VideoFrame.from_ndarray(gray, format="gray")):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


def test_session_cli_with_no_benchmark_files(tmp_path):
    make_clip(tmp_path / "kick.mov", True)
    make_clip(tmp_path / "static.MOV", False)
    (tmp_path / "broken.mov").write_bytes(b"not a video")
    output = tmp_path / "out"
    cli = subprocess.run([sys.executable, "-m", "strikelab", ".", "-o", str(output)],
                         cwd=tmp_path, capture_output=True, text=True)
    assert cli.returncode == 1
    assert "AVFFrameReceiver" not in cli.stderr
    assert (output / "review.png").is_file(), cli.stderr
    broken = json.loads((output / "broken.mov.json").read_text())
    assert broken["status"] == "error" and broken["reason"]
    static = json.loads((output / "static.MOV.json").read_text())
    assert static["status"] == "miss" and static["reason"]
    result = json.loads((output / "kick.mov.json").read_text())
    assert result["status"] in ("confirmed", "uncertain"), cli.stdout
    assert result["onset"]["frame"] == 90
    assert result["last_stationary"]["frame"] < 90 < result["confirmation"]["frame"]
    video = result["video"]
    assert len(video["pts"]) == video["frames"] == 180
    assert result["onset"]["seconds"] == float(video["pts"][90] * Fraction(video["time_base"]))


def test_associate_only_selected_stationary_position():
    events = [(Event(i-8, i-2, i, i+10, "translation"), []) for i in (20, 80, 140)]
    assert pipeline.compatible(events, 50, 70, list(range(150)), Fraction(1, 30)) == events[1:2]


@pytest.mark.parametrize(("confidence", "runner", "kind", "status"), [
    (.8, .2, "translation", "confirmed"),
    (.4, .1, "translation", "uncertain"),
    (.8, .7, "translation", "uncertain"),
    (.8, .1, "uncertain", "uncertain"),
])
def test_evidence_propagation(monkeypatch, tmp_path, confidence, runner, kind, status):
    from concurrent.futures import ThreadPoolExecutor
    from strikelab import ball

    def survey(path, cache):
        cache.write_bytes(bytes(20*100*100))
        return (100, 100), Fraction(1, 50), list(range(200)), list(range(0, 200, 10))

    def measure(*args):
        return [[(Event(80, 97, 100, 128, kind), [(99, None)])]]

    def locate(images):
        return [ball.Ball(50, 50, 16, 0, 9, 5, c) for c in (confidence, runner)]

    monkeypatch.setattr(pipeline, "survey", survey)
    monkeypatch.setattr(pipeline, "measure", measure)
    monkeypatch.setattr(ball, "locate", locate)
    with ThreadPoolExecutor(1) as worker:
        result, _ = pipeline.analyze(tmp_path / "test.mov", worker)
    assert result["status"] == status
    assert bool(result["warnings"]) == (status == "uncertain")
    assert result["ball"]["region"]["half"] == 10
