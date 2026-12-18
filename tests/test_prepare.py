from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from types import SimpleNamespace

import pytest

from strikelab import prepare
from strikelab.media import retime


def detection():
    return dict(status="confirmed", reason=None, warnings=[], ball={"confidence": .8},
                onset=dict(frame=70, pts=70, seconds=7),
                video=dict(pts=list(range(140)), frames=140, time_base="1/10"))


def audit():
    return dict(samples=list(range(0, 140, 2)), active=[False]*69,
                ambiguity=[], departures=[70])


def test_guards_expand_only_outward():
    data = audit()
    assert prepare.boundaries(detection(), data, 5, 3) == (18, 102)
    data["active"][7:55] = [True]*48
    left, right = prepare.boundaries(detection(), data, 5, 3)
    assert left < 14 and right >= 110
    data["active"] = [True]*69
    assert prepare.boundaries(detection(), data, 5, 3) == (0, 139)
    assert prepare.boundaries(detection(), data, 8, 3) is None
    assert prepare.boundaries(detection(), data, 5, 7) is None


def test_variable_timestamp_preservation():
    source = detection()
    source["video"]["pts"][70:74] = [70, 72, 75, 76]
    result = dict(video=dict(pts=[0, 2, 5, 6], time_base="1/10", frames=4))
    prepare.verify_timeline(source, result, 70, 74)
    result["video"]["pts"] = [0, 2, 2, 6]
    with pytest.raises(ValueError, match="timeline"):
        prepare.verify_timeline(source, result, 70, 74)


@pytest.mark.parametrize("fps,factor", [(60, 2), (120, 4), (240, 8)])
def test_playback_speed_and_boundaries(fps, factor):
    args = SimpleNamespace(speed=None, slow_before=Fraction(1, 2), slow_after=Fraction(1, 2))
    slow = prepare.slow_window(dict(fps=fps, source_pts_offset=10), detection(), args)
    assert slow == (55, 65, Fraction(1, factor))
    assert [retime(t, slow) for t in (54, 55, 56, 65, 66)] == [
        54, 55, 55+factor, 55+10*factor, 56+10*factor]


@pytest.mark.parametrize("case", ["short", "low", "ambiguous", "miss", "preview",
                                  "retimed", "replay", "decode", "success"])
def test_safe_output(tmp_path, monkeypatch, case):
    source = tmp_path/"test.MOV"
    source.write_bytes(b"original")
    dest = tmp_path/"run"
    (dest/"native").mkdir(parents=True)
    args = SimpleNamespace(before=5, after=3, preview=case=="preview", playback=False)

    def analyze(path, worker, audit=None):
        r = detection()
        if path == source:
            audit.update(globals_audit())
            if case == "ambiguous":
                audit["ambiguity"].append("Multiple departures")
            if case == "low":
                r.update(status="uncertain", warnings=["Low localization score"])
            if case == "miss":
                r.pop("onset")
                r.update(status="miss", reason="No event")
            if case == "decode":
                raise ValueError("Bad PTS")
        else:
            r["video"].update(pts=list(range(100)), frames=100)
            r["onset"]["frame"] = 60 if case != "replay" else 61
            if case == "retimed":
                r["video"]["pts"][40] += 1
        return r, []

    def media(name, *values):
        if name == "inspect":
            return dict(duration=6 if case=="short" else 14, count=140, fps=60)
        if name == "packet_plan":
            return 10, 110, 20
        if name == "copy_packets":
            assert case in ("retimed", "replay", "success")
            values[1].write_bytes(b"clip")
            return 10
        assert name == "previews"
        return {}

    globals_audit = audit
    monkeypatch.setattr(prepare, "analyze", analyze)
    monkeypatch.setattr(prepare, "media_call", media)
    with ThreadPoolExecutor(1) as worker:
        row, _ = prepare.prepare_one(source, dest, worker, args)
    assert source.read_bytes() == b"original"
    assert (dest/"native"/source.name).exists() == (case=="success")
    assert not list(dest.glob("tmp*"))
    if case in ("retimed", "replay", "decode"):
        assert row["verification"] == "failed"
    if case == "preview":
        assert row["estimated_saving_pct"] > 0


def test_packet_copy_and_retiming(tmp_path):
    import av
    import numpy as np
    from strikelab.media import copy_packets, decode, packet_plan, verify_review

    source = tmp_path/"fixture.MOV"
    with av.open(str(source), "w") as container:
        stream = container.add_stream("libx264", rate=120)
        stream.cctx.width, stream.cctx.height = 96, 64
        stream.cctx.pix_fmt = "yuv420p"
        stream.cctx.time_base = Fraction(1, 2400)
        stream.cctx.gop_size = 30
        stream.set_display_rotation(90)
        for i in range(150):
            frame = av.VideoFrame.from_ndarray(np.full((64, 96), i, "u1"), format="gray")
            frame.pts = i*20+i//7
            frame.time_base = stream.cctx.time_base
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    frames = list(decode(source))
    pts = [f.pts for f in frames]
    first, stop, _ = packet_plan(source, pts, 40, 100)
    assert 0 < first <= 40 and 100 < stop < 150
    native, review = tmp_path/"native.mov", tmp_path/"review.mov"
    copy_packets(source, native, pts, first, stop)
    output = list(decode(native))
    assert len(output) == stop-first
    assert output[0].image.rotation == frames[first].image.rotation
    for original, clipped in zip(frames[first:stop], output):
        assert original.timestamp-frames[first].timestamp == clipped.timestamp
        assert np.array_equal(original.image.to_ndarray(), clipped.image.to_ndarray())
    slow = (pts[50]-pts[first], pts[80]-pts[first], Fraction(1, 4))
    copy_packets(source, review, pts, first, stop, slow)
    verify_review(review, pts[first:stop], str(frames[0].time_base), slow)
