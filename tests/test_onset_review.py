import copy
import csv
from fractions import Fraction
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import subprocess
from threading import Thread

import av
import numpy as np
import pytest

from benchmarks import onset_review as review
from strikelab.frames import rgb

NAMES = ("secret-kick.mov", "secret-control.mov")


def make_clip(path, gap=None, frames=70):
    """Moving noise in H.264 with B-frames and sparse keyframes, plus an optional longer interval."""
    noise = np.random.default_rng(1).integers(0, 255, (1080, 1920+frames*4), "u1")
    with av.open(str(path), "w") as container:
        stream = container.add_stream("libx264", rate=240)
        context = stream.codec_context
        context.width, context.height, context.pix_fmt = 1920, 1080, "yuv420p"
        context.time_base = Fraction(1, 2400)
        context.color_range = context.colorspace = 1
        context.color_primaries = context.color_trc = 1
        context.options = dict(preset="ultrafast", bf="2", g="30", crf="30")
        for i in range(frames):
            frame = av.VideoFrame.from_ndarray(noise[:, i*4:i*4+1920].copy(), format="gray")
            frame.time_base = Fraction(1, 2400)
            frame.pts = i*10+(10 if gap is not None and i > gap else 0)
            container.mux(stream.encode(frame))
        container.mux(stream.encode())
    with av.open(str(path)) as container:
        decoded = list(container.decode(video=0))
        return [f.pts for f in decoded], decoded[0].time_base, [rgb(f) for f in decoded]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("onset")
    source, timelines = root/"source", root/"native"
    (source/"originals").mkdir(parents=True)
    timelines.mkdir()
    rows, pixels = [], {}
    for name, gap in zip(NAMES, (20, None)):
        path = source/"originals"/name
        pts, base, pixels[name] = make_clip(path, gap)
        digest = review.sha256(path)
        rows.append(dict(id="K99", file=name, category="kick", action="shot", sha256=digest,
                         frames=len(pts), fps=240, base=str(base)))
        (timelines/f"{path.stem}.json").write_text(json.dumps(dict(sha256=digest, pts=pts)))
    with (source/"index.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, rows[0])
        writer.writeheader()
        writer.writerows(rows)
    first = root/"automatic.sha256"
    first.write_text("saved")
    folder = root/"kit"
    review.prepare(folder, "Tester", [NAMES[0]], source, timelines, first)
    return folder, (source, timelines, first), pixels


@pytest.fixture
def folder(built, tmp_path):
    """The shared kit with its own empty answers."""
    for name in ("private", "previews"):
        (tmp_path/name).symlink_to(built[0]/name)
    return tmp_path


def answer(clip, **values):
    def at(i, **more):
        return dict(frame=i, pts=clip["pts"][i], **more)
    return dict(kind="shot", exposure="none", still=at(20), moved=at(22), hidden=True,
                ball=at(5, x=900.5, y=700, radius=50), notes="", **{}) | values


def finish(kit):
    for name, clip in kit.clips.items():
        assert kit.save(dict(clip=name, answer=answer(clip)))["missing"] == []


def test_every_frame_matches_a_sequential_decode(built):
    folder, _, pixels = built
    kit = review.Kit(folder)
    for name, clip in kit.clips.items():
        expected = pixels[Path(clip["path"]).name]
        assert len(clip["pts"]) == len(expected) == 70
        order = [69, 0, 29, 30, 31, 30, 20, 21, *range(70)]
        for i in order:
            assert np.array_equal(kit.pixels(name, i), expected[i])
        assert len(list((folder/"previews"/name).iterdir())) == 9
        with pytest.raises(KeyError):
            kit.pixels(name, 70)
    gap, = [c for c in kit.clips.values() if c["path"].endswith(NAMES[0])]
    assert gap["pts"][21]-gap["pts"][20] == 2*(gap["pts"][20]-gap["pts"][19])
    assert gap["linked"] and sum(c["linked"] for c in kit.clips.values()) == 1


def test_prepare_checks_the_inventory_and_never_replaces_a_kit(built, tmp_path):
    folder, (source, timelines, first), _ = built
    with pytest.raises(ValueError, match="already exists"):
        review.prepare(folder, "Tester", [], source, timelines, first)
    with pytest.raises(ValueError, match="Unknown linked"):
        review.prepare(tmp_path/"kit", "Tester", ["other.mov"], source, timelines, first)
    for change in (dict(sha256="0"), None):
        other = tmp_path/f"native-{change is None}"
        other.mkdir()
        for name in NAMES:
            file = f"{Path(name).stem}.json"
            known = json.loads((timelines/file).read_text())
            known["pts"][5] += 1
            (other/file).write_text(json.dumps(known | (change or {})))
        with pytest.raises(ValueError, match="differs from the inventory"):
            review.prepare(tmp_path/"kit", "Tester", [], source, other, first)
    assert not (tmp_path/"kit").exists()


@pytest.mark.parametrize("change,message", [
    (dict(kind=None), "Choose"), (dict(exposure=None), "already seen"),
    (dict(moved=None), "Mark both"), (dict(kind="none"), "Clear"),
    (dict(moved=dict(frame=20)), "come before"), (dict(still=dict(frame=2)), "Outline"),
])
def test_unfinished_answers(folder, change, message):
    kit = review.Kit(folder)
    name, clip = next(iter(kit.clips.items()))
    for value in change.values():
        if isinstance(value, dict):
            value["pts"] = clip["pts"][value["frame"]]
    missing = kit.save(dict(clip=name, answer=answer(clip, **change)))["missing"]
    assert len(missing) == 1 and message in missing[0]
    with pytest.raises(ValueError, match="not finished"):
        kit.freeze(dict(answers=kit.answers))
    assert not (folder/"answers/frozen").exists()


def test_a_frame_is_never_forced(folder):
    kit = review.Kit(folder)
    name, clip = next(iter(kit.clips.items()))
    blank = dict(still=None, moved=None, ball=None, hidden=False)
    for values in (dict(kind="shot", notes="Too blurred"), dict(kind="none"), dict(kind="other"),
                   dict(kind="unclear")):
        assert kit.save(dict(clip=name, answer=answer(clip, **blank, **values)))["missing"] == []


@pytest.mark.parametrize("change", [
    dict(still=dict(frame=70, pts=0)), dict(still=dict(frame=20, pts=1)),
    dict(still=dict(frame=20)), dict(still=dict(frame=True, pts=10)), dict(kind="kick"),
    dict(exposure="blind"), dict(hidden=1), dict(notes=None), dict(extra=1),
    dict(ball=dict(frame=0, pts=0, x=float("nan"), y=1, radius=5)),
    dict(ball=dict(frame=0, pts=0, x=1920, y=1, radius=5)),
])
def test_malformed_answers_are_refused(folder, change):
    kit = review.Kit(folder)
    name, clip = next(iter(kit.clips.items()))
    with pytest.raises(ValueError):
        kit.save(dict(clip=name, answer=answer(clip, **change)))
    assert not (folder/"answers").exists()


def test_answers_resume_lock_once_and_keep_corrections_apart(folder):
    kit = review.Kit(folder)
    finish(kit)
    kit = review.Kit(folder)
    with pytest.raises(ValueError, match="out of date"):
        kit.freeze(dict(answers={}))
    locked = kit.freeze(dict(answers=kit.answers))
    path = folder/"answers/frozen/answers.json"
    before = path.read_bytes()
    record = json.loads(before)
    assert record["reviewer"] == "Tester" and record["manifest_sha256"] == kit.digest
    assert locked["sha256"] == review.sha256(path) and path.stat().st_mode & 0o222 == 0
    name, clip = next(iter(kit.clips.items()))

    new = answer(clip, notes="Looked again")
    for again in (kit, review.Kit(folder)):
        with pytest.raises(PermissionError):
            again.freeze(dict(answers=again.answers))
        with pytest.raises(PermissionError):
            again.save(dict(clip=name, answer=new))
    with pytest.raises(FileExistsError):
        review.seal(folder/"answers/frozen", "answers.json", {})
    with pytest.raises(ValueError, match="why"):
        kit.correct(dict(clip=name, answer=new, reason=" "))
    with pytest.raises(ValueError, match="Nothing"):
        kit.correct(dict(clip=name, answer=answer(clip), reason="Same"))
    for n in (1, 2):
        assert kit.correct(dict(clip=name, answer=new, reason="Wrong note")) == dict(corrections=n)
    saved, _ = review.sealed(folder/"answers/corrections/002", "correction.json")
    assert saved["before"]["notes"] == "" and saved["after"]["notes"] == "Looked again"
    assert saved["reason"] == "Wrong note" and saved["frozen_sha256"] == locked["sha256"]
    assert path.read_bytes() == before and kit.answers[name]["notes"] == ""

    path.chmod(0o644)
    path.write_bytes(before.replace(b"Tester", b"Other"))
    with pytest.raises(ValueError, match="saved hash"):
        review.Kit(folder)


@pytest.fixture
def server(folder):
    with review.serve(folder, 0) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server
        finally:
            server.shutdown()


def test_only_neutral_material_is_served(server, folder):
    assert server.server_address[0] == "127.0.0.1"
    conn = HTTPConnection(*server.server_address, timeout=10)
    origin = f"http://127.0.0.1:{server.server_port}"
    post = {"Origin": origin, "Content-Type": "application/json"}
    for method, path, headers, expected in [
        ("GET", "/", {}, 200), ("GET", "/review.js", {}, 200), ("GET", "/state", {}, 200),
        ("GET", "/preview/R01/8", {}, 200), ("GET", "/frame/R02/69", {}, 200),
        ("GET", "/preview/R01/7", {}, 404), ("GET", "/frame/R01/70", {}, 404),
        ("GET", "/frame/R03/0", {}, 404), ("GET", "/private/manifest.json", {}, 404),
        ("GET", "/../private/manifest.json", {}, 404), ("GET", "/answers/draft.json", {}, 404),
        ("GET", "/state", {"Host": "other"}, 403),
        ("POST", "/freeze", {"Origin": "https://other", "Content-Type": "application/json"}, 403),
        ("POST", "/save", post, 400), ("POST", "/other", post, 403),
    ]:
        conn.request(method, path, "{}" if method == "POST" else None, headers=headers)
        response = conn.getresponse()
        data = response.read()
        assert response.status == expected, path
        if path.startswith(("/state", "/review.js")) or path == "/":
            for word in (b"secret", b"originals", b"linked", b"K99", b"sha256\""):
                assert word not in data
    conn.close()


def test_command_reports_a_missing_kit(tmp_path, capsys):
    with pytest.raises(SystemExit) as stop:
        review.main(["--folder", str(tmp_path/"none")])
    assert stop.value.code == 1


@pytest.mark.skipif(not os.getenv("ONSET_TEST_CHROME"), reason="opt-in local Chrome")
def test_review_in_browser(folder, tmp_path_factory, monkeypatch):
    ui = tmp_path_factory.mktemp("ui")
    (ui/"index.html").write_bytes((review.UI/"index.html").read_bytes())
    script = Path(__file__).with_name("onset_browser.js").read_text()
    (ui/"review.js").write_text((review.UI/"review.js").read_text()+script)
    monkeypatch.setattr(review, "UI", ui)
    with review.serve(folder, 0) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            run = subprocess.run([os.environ["ONSET_TEST_CHROME"], "--headless",
                                  "--user-data-dir="+str(ui/"profile"), "--no-first-run",
                                  "--disable-background-networking", "--window-size=1500,1000",
                                  "--virtual-time-budget=120000", "--dump-dom",
                                  f"http://127.0.0.1:{server.server_port}/"],
                                 capture_output=True, text=True, timeout=90, check=True)
        finally:
            server.shutdown()
    assert "REVIEW_PASS" in run.stdout, run.stdout[-1500:]
    kit = review.Kit(folder)
    first, second = kit.frozen["answers"]["R01"], kit.frozen["answers"]["R02"]
    assert (first["still"]["frame"], first["moved"]["frame"]) == (20, 22)
    assert first["ball"]["frame"] == 3 and first["hidden"] and first["notes"] == "foot \"hides\" it"
    assert abs(first["ball"]["x"]-960) < 2 and abs(first["ball"]["radius"]-32) < 2
    assert second == dict(copy.deepcopy(review.EMPTY), kind="none", exposure="unsure")
    assert len(kit.corrections()) == 1
