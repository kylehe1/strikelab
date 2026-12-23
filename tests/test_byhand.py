from fractions import Fraction
import csv
import io
import json
from threading import Thread

import av
import numpy as np
import pytest

from strikelab import byhand, frames, replay, web
from test_replay import make_clip, recording  # noqa: F401
from test_web import clip, site  # noqa: F401

PTS, BASE = [10*i for i in range(100)], Fraction(1, 2400)


def choices(pts=PTS, base=BASE, kick=30, ball=27, **circle):
    return dict(time_base=str(base), kick=dict(frame=kick, pts=pts[kick]),
                ball=dict(dict(frame=ball, pts=pts[ball], x=446, y=751.5, radius=54.2), **circle))


def test_good_choices_are_kept_exactly():
    kick, ball = byhand.check(choices(), PTS, BASE)
    assert kick == dict(frame=30, pts=300)
    assert ball == dict(frame=27, pts=270, x=446, y=751.5, radius=54.2)


@pytest.mark.parametrize(("change", "message"), [
    (dict(kick=20), "before the one"), (dict(kick=27), "before the one"),
    (dict(radius=4), "radius must be"), (dict(radius=301), "radius must be"),
    (dict(x=20), "inside the picture"), (dict(y=1050), "inside the picture"),
    (dict(x=float("nan")), "Circle the ball"), (dict(x="446"), "Circle the ball"),
    (dict(radius=True), "Circle the ball"), (dict(y=None), "Circle the ball")])
def test_marks_that_do_not_fit(change, message):
    with pytest.raises(ValueError, match=message):
        byhand.check(choices(**change), PTS, BASE)


@pytest.mark.parametrize(("part", "value", "message"), [
    ("kick", dict(frame=100, pts=0), "from 0 to 99"), ("kick", dict(frame=-1, pts=990), "from 0"),
    ("kick", dict(frame=30.0, pts=300), "from 0"), ("kick", dict(frame=True, pts=10), "from 0"),
    ("kick", dict(frame=30, pts=301), "different video"), ("time_base", "1/600", "different video"),
    ("kick", {}, "first"), ("ball", None, "first"), ("time_base", "1/0", "first")])
def test_marks_from_somewhere_else(part, value, message):
    with pytest.raises(ValueError, match=message):
        byhand.check(dict(choices(), **{part: value}), PTS, BASE)
    for junk in (None, [], 3, {}):
        with pytest.raises(ValueError, match="first"):
            byhand.check(junk, PTS, BASE)


def test_film_gives_the_engines_own_frames(tmp_path):
    path = tmp_path/"kick.mov"
    pts, base = make_clip(path)
    film = byhand.Film(path)
    assert (film.pts, film.base) == (pts, base)
    real = list(frames.read(path, pts, base, 0, 44))
    # Forward, back within reach, far back, far ahead and the last frame twice.
    for i in (0, 1, 30, 28, 2, 44, 44, 0, 20):
        assert film.image(i).pts == pts[i]
        assert np.array_equal(frames.rgb(film.image(i)), real[i]), i
    with av.open(io.BytesIO(film.jpeg(30)), format="mjpeg") as image:
        shown = next(image.decode(video=0)).to_ndarray(format="rgb24")
    assert shown.shape == (1080, 1920, 3) and abs(shown.astype(int)-real[30]).max() <= 3
    film.close()


def miss(result):
    result.update(status="miss", reason="No departure near <selected> placement",
                  warnings=["Low localization score"])
    del result["onset"]


def run(path, tmp_path, hand, *more):
    (tmp_path/"hand.json").write_text(json.dumps(hand))
    return replay.main([str(path), "--out", str(tmp_path/"out"),
                        "--by-hand", str(tmp_path/"hand.json"), *more])


def test_choices_make_a_labeled_replay(recording, tmp_path):  # noqa: F811
    path, result = recording
    miss(result)
    pts, base = result["video"]["pts"], Fraction(result["video"]["time_base"])
    assert run(path, tmp_path, choices(pts, base, 23, 20, x=910)) == 0
    record = json.loads((tmp_path/"out/run.json").read_text())
    onset, ball = record["onset"], record["ball"]
    assert (onset["source"], onset["frame"], onset["pts"]) == ("manual", 23, pts[23])
    assert ball == dict(frame=20, pts=pts[20], x=910, y=751.5, radius=54.2, source="manual",
                        seconds=float(pts[20]*base))
    assert onset["automatic"] == dict(status="miss", reason=result["reason"],
                                      warnings=result["warnings"], ball=result["ball"])
    with (tmp_path/"out/frames.csv").open() as file:
        zero, = [r for r in csv.DictReader(file) if float(r["relative_ms"]) == 0]
    assert (int(zero["frame"]), int(zero["pts"])) == (23, pts[23])
    page = (tmp_path/"out/index.html").read_text()
    assert "Chosen by hand: the kick frame and the ball circle" in page
    assert "near &lt;selected&gt; placement; Low localization score" in page
    assert "BYHAND" not in page and '"manual": true' in page


@pytest.mark.parametrize("status", ["confirmed", "uncertain"])
def test_choices_never_replace_a_found_frame(recording, tmp_path, capsys, status):  # noqa: F811
    path, result = recording
    result["status"] = status
    video = result["video"]
    assert run(path, tmp_path, choices(video["pts"], video["time_base"], 23, 20)) == 1
    assert "found frame 25" in capsys.readouterr().err and not (tmp_path/"out").exists()


def test_bad_choices_stop_before_pose(recording, tmp_path, capsys, monkeypatch):  # noqa: F811
    path, result = recording
    miss(result)
    monkeypatch.setattr(replay, "estimate", lambda *args: pytest.fail("Pose ran"))
    pts, base = result["video"]["pts"], result["video"]["time_base"]
    assert run(path, tmp_path, choices(pts, base, 20, 23)) == 1
    assert "before the one" in capsys.readouterr().err and not (tmp_path/"out").exists()
    (tmp_path/"hand.json").write_text("{")
    assert replay.main([str(path), "--out", str(tmp_path/"out"),
                        "--by-hand", str(tmp_path/"hand.json")]) == 1
    with pytest.raises(SystemExit):
        run(path, tmp_path, choices(pts, base, 23, 20), "--onset-frame", "23")


def test_ordinary_replays_carry_no_hand_label(recording, tmp_path):  # noqa: F811
    path, _ = recording
    assert replay.main([str(path), "--out", str(tmp_path/"out")]) == 0
    page = (tmp_path/"out/index.html").read_text()
    assert "Chosen by hand:" not in page and "BYHAND" not in page and '"manual": false' in page


def test_the_whole_reason_is_shown(recording, tmp_path, capsys):  # noqa: F811
    path, result = recording
    miss(result)
    assert replay.main([str(path), "--out", str(tmp_path/"out")]) == 1
    assert ("near <selected> placement; Low localization score. There is no frame"
            in capsys.readouterr().err)


def test_browser_flow(site, clip):  # noqa: F811
    _, pts, base = clip
    made = site.add("miss.mov")[1]["run"]
    root = f"/runs/{made}/"
    first = site.settle(made)
    assert first["status"] == "declined" and "choose it yourself" in first["next"]
    before = (site.folder/made/"job.json").read_text()
    page = site.ask("GET", root+"manual/")[1].decode()
    assert "did not see it leave its spot" in page and "No departure near selected" in page
    for mark in ("/*DATA*/", "/*STYLE*/", "<!--"):
        assert mark not in page
    assert site.ask("GET", root+"manual/44.jpg")[1][:2] == b"\xff\xd8"
    assert site.ask("GET", root+"manual/45.jpg")[0] == 404
    good = choices(pts, base, 23, 20)
    for body, message in [("", "no frame"), ("{}", "Choose the kick frame"),
                          (json.dumps(choices(pts, base, 20, 23)), "before the one"),
                          (json.dumps(choices(pts, base, 23, 20, x=5)), "inside the picture"),
                          ("x"*1001, "too much")]:
        status, answer, _ = site.ask("POST", root+"manual", body)
        assert status == 400 and message in answer["error"], body[:50]
    # Looking, cancelling and bad choices leave the first answer as it was.
    assert (site.folder/made/"job.json").read_text() == before
    assert not (site.folder/made/"by-hand.json").exists() and site.server.runs.process.poll() is not None
    replies = []
    clicks = [Thread(target=lambda: replies.append(
        site.ask("POST", root+"manual", json.dumps(good))[:2])) for _ in range(4)]
    [c.start() for c in clicks], [c.join() for c in clicks]
    assert sorted(status for status, _ in replies) == [200, 409, 409, 409]
    assert all(answer["run"] == made for _, answer in replies)
    job = site.settle(made)
    assert (job["status"], job["message"], job["detail"]) == ("done", first["message"], first["detail"])
    record = json.loads(site.ask("GET", root+"replay/run.json")[1])
    assert (record["onset"]["frame"], record["ball"]["frame"]) == (23, 20)
    assert record["onset"]["automatic"]["reason"] == first["detail"]
    assert b"Chosen by hand" in site.ask("GET", root+"replay/")[1]
    assert site.ask("GET", root+"manual/")[0] == 303
    assert site.ask("GET", root+"manual/20.jpg")[0] == 409
    assert site.ask("POST", root+"manual", json.dumps(good))[0] == 409


def test_only_a_kick_without_a_frame_can_be_chosen(site, clip):  # noqa: F811
    _, pts, base = clip
    good = json.dumps(choices(pts, base, 23, 20))
    for name, status in (("kick.mov", "done"), ("unsure.mov", "review"), ("broken.mov", "error")):
        made = site.add(name)[1]["run"]
        assert site.settle(made)["status"] == status
        assert site.ask("POST", f"/runs/{made}/manual", good)[0] == 409
        assert site.ask("GET", f"/runs/{made}/manual/")[0] == 303
        assert site.ask("GET", f"/runs/{made}/state")[1]["status"] == status


def test_a_failed_or_stopped_replay_can_be_corrected(site, clip, tmp_path):  # noqa: F811
    _, pts, base = clip
    made = site.add("miss.mov")[1]["run"]
    first = site.settle(made)
    worker = (tmp_path/"worker.py").read_text()
    (tmp_path/"worker.py").write_text("import json\nprint(json.dumps(dict(error='No person')))")
    good = json.dumps(choices(pts, base, 23, 20))
    assert site.ask("POST", f"/runs/{made}/manual", good)[0] == 200
    job = site.settle(made)
    assert job["status"] == "declined" and "was not made" in job["problem"]
    assert (job["message"], job["detail"]) == (first["message"], first["detail"])
    # A server that was closed in the middle comes back to the same place.
    site.server.runs.update(made, status="working")
    job = web.Runs(site.folder).read(made)
    assert job["status"] == "declined" and "closed before" in job["problem"]
    site.server.runs.update(made, status="declined")
    (tmp_path/"worker.py").write_text(worker)
    assert site.ask("POST", f"/runs/{made}/manual", good)[0] == 200
    job = site.settle(made)
    assert job["status"] == "done" and not job["problem"]
