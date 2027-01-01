from hashlib import sha256
from http.client import HTTPConnection
import json
import os
import signal
import subprocess
import sys
from threading import Thread
import time

import pytest

from strikelab import web
from test_replay import WORKER, make_clip

# The real engine with a stand-in ball result and pose worker.
ENGINE = '''
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from strikelab import replay

here = Path(__file__).parent
if __name__ == "__main__":
    video = json.loads((here/"video.json").read_text())
    name = Path(sys.argv[1]).stem
    result = dict(recording=name, status="confirmed", reason=None, warnings=[], video=video,
                  ball=dict(x=900., y=700., radius=50.), onset=dict(frame=25, pts=video["pts"][25]))
    if name.startswith("unsure"):
        result.update(status="uncertain", warnings=["No consistent <patch> translation"])
    if name.startswith("miss"):
        result.update(status="miss", reason="No departure near selected placement")
        del result["onset"]
    if name.startswith("broken"):
        raise SystemExit("Traceback: broken")
    if name.startswith("slow"):
        (here/"started").touch()
        time.sleep(60)
    replay.analyze = lambda *args: (result, [])
    replay.ProcessPoolExecutor = lambda *a, **k: ThreadPoolExecutor(1)
    replay.RTM, replay.PYTHON = here, Path(sys.executable)
    raise SystemExit(replay.main(sys.argv[1:]))
'''


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("clip")/"kick.mov"
    return path, *make_clip(path)


@pytest.fixture
def site(clip, tmp_path, monkeypatch):
    path, pts, base = clip
    (tmp_path/"worker.py").write_text(WORKER)
    (tmp_path/"engine.py").write_text(ENGINE)
    (tmp_path/"video.json").write_text(json.dumps(
        dict(pts=pts, time_base=str(base), mean_fps=20., frames=len(pts))))
    monkeypatch.setattr(web, "ENGINE", [sys.executable, str(tmp_path/"engine.py")])
    with web.serve(tmp_path/"web", 0) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        yield Site(server, path.read_bytes())
        server.runs.close()
        server.shutdown()


class Site:
    def __init__(self, server, data):
        self.server, self.data, self.folder = server, data, server.runs.folder

    def ask(self, method, path, body=None, **headers):
        conn = HTTPConnection(*self.server.server_address, timeout=30)
        headers.setdefault("Origin", f"http://127.0.0.1:{self.server.server_port}")
        conn.request(method, path, body, headers)
        reply = conn.getresponse()
        data = reply.read()
        conn.close()
        if reply.headers["Content-Type"] == "application/json" and method+path[-4:] != "GETjson":
            data = json.loads(data)
        return reply.status, data, reply.headers

    def add(self, name="kick.mov", foot="right", data=None):
        return self.ask("POST", f"/runs?name={name}&foot={foot}",
                        self.data if data is None else data)[:2]

    def settle(self, run):
        for _ in range(600):
            job = self.ask("GET", f"/runs/{run}/state")[1]
            if job["status"] != "working" and not self.ask("GET", "/runs")[1]["busy"]:
                return job
            time.sleep(.05)
        raise AssertionError(job)


def test_upload_to_replay(site):
    status, answer = site.add("My%20kick.mov", "left")
    assert status == 201
    base = f"/runs/{answer['run']}/"
    assert site.settle(answer["run"])["status"] == "done"
    folder = site.folder/answer["run"]
    assert (folder/"original/My-kick.MOV").read_bytes() == site.data
    status, data, _ = site.ask("GET", base+"replay/run.json")
    run = json.loads(data)
    assert (run["kicking_foot"], run["onset"]["source"]) == ("left", "automatic")
    assert run["source_sha256"] == sha256(site.data).hexdigest()
    status, page, _ = site.ask("GET", base+"replay/")
    assert status == 200 and b"All kicks" in page and b"replay.mp4" in page
    assert b"All kicks" not in (folder/"replay/index.html").read_bytes()
    assert site.ask("GET", base+"review/")[0] == 303
    video = (folder/"replay/replay.mp4").read_bytes()
    for asked, status, expected in [("bytes=0-", 206, video), ("bytes=10-19", 206, video[10:20]),
                                    ("bytes=-5", 206, video[-5:]), ("bytes=99999999-", 416, b""),
                                    ("bytes=20-10", 416, b""), ("other", 200, video)]:
        got = site.ask("GET", base+"replay/replay.mp4", Range=asked)
        assert got[:2] == (status, expected), asked
        if status == 206:
            assert got[2]["Content-Range"].endswith(f"/{len(video)}")
    for private in ("job.json", "original/My-kick.MOV", "replay/pose.jsonl", "errors.log",
                    "replay/../job.json", "replay/%2e%2e/job.json"):
        assert site.ask("GET", base+private)[0] == 404


def test_review_to_replay(site, clip):
    run = site.add("unsure.mov")[1]["run"]
    base = f"/runs/{run}/"
    assert site.settle(run)["status"] == "review"
    assert site.ask("GET", base+"replay/")[0] == 303
    page = site.ask("GET", base+"review/")[1]
    assert b"No consistent &lt;patch&gt; translation" in page
    assert site.ask("GET", base+"review/20.jpg")[1][:2] == b"\xff\xd8"
    assert site.ask("GET", base+"review/19.jpg")[0] == 404
    for frame in (20, 31, -1, "23", 23.0, True, None, [23]):
        status, answer, _ = site.ask("POST", base+"onset", json.dumps(dict(frame=frame)))
        assert (status, answer["error"]) == (400, "Choose a frame from 21 to 30."), frame
    for body in ("", "[]", "{", "{}"):
        assert site.ask("POST", base+"onset", body)[0] == 400
    assert site.ask("GET", base+"state")[1]["status"] == "review"
    replies = []
    clicks = [Thread(target=lambda: replies.append(
        site.ask("POST", base+"onset", '{"frame": 23}')[:2])) for _ in range(4)]
    [c.start() for c in clicks], [c.join() for c in clicks]
    assert sorted(status for status, _ in replies) == [200, 409, 409, 409]
    assert all(answer["run"] == run for _, answer in replies)
    assert site.settle(run)["status"] == "done"
    onset = json.loads((site.folder/run/"replay/run.json").read_text())["onset"]
    assert (onset["source"], onset["frame"], onset["pts"]) == ("manual", 23, clip[1][23])
    assert onset["automatic"]["frame"] == 25
    assert onset["automatic"]["warnings"] == ["No consistent <patch> translation"]
    assert b"chosen by hand at frame 23" in site.ask("GET", base+"replay/")[1]
    assert site.ask("POST", base+"onset", '{"frame": 24}')[0] == 409


def test_no_candidate_and_crash(site):
    run = site.add("miss.mov")[1]["run"]
    job = site.settle(run)
    assert job["status"] == "declined" and job["detail"] == "No departure near selected placement"
    assert site.ask("POST", f"/runs/{run}/onset", '{"frame": 24}')[0] == 409
    job = site.settle(site.add("broken.mov")[1]["run"])
    assert (job["status"], job["detail"]) == ("error", "Traceback: broken")


def test_bad_uploads_leave_nothing(site, tmp_path):
    make_clip(tmp_path/"small.mov", (640, 360), 3)
    small = (tmp_path/"small.mov").read_bytes()
    for name, foot, data, message in [
        ("kick.mov", "right", b"not a video", "could not be read"),
        ("kick.mov", "right", small, "This video is 640 x 360. StrikeLab needs 1920 x 1080."),
        ("kick.mov", "right", b"", "empty"), ("kick.avi", "right", b"x", "MOV"),
        ("kick.mov", "both", b"x", "kicking foot")]:
        status, answer = site.add(name, foot, data)
        assert status == 400 and message in answer["error"]
    assert not site.folder.exists() or not list(site.folder.iterdir())
    assert site.ask("GET", "/runs")[1] == dict(busy=None, runs=[])


def test_one_kick_at_a_time_and_stopping(site, tmp_path):
    run = site.add("slow.mov")[1]["run"]
    status, answer = site.add()
    assert status == 409 and answer["run"] == run
    assert len(list(site.folder.iterdir())) == 1
    while not (tmp_path/"started").exists():
        time.sleep(.02)
    process = site.server.runs.process
    site.server.runs.close()
    assert process.poll() is not None
    # A new server finds the unfinished kick and says so.
    job = web.Runs(site.folder).list()[0]
    assert job["status"] == "error" and "closed before" in job["message"]


def test_only_this_page_may_ask(site):
    for method, path, headers, expected in [
        ("GET", "/", dict(Host="other"), 403), ("POST", "/runs", dict(Origin="https://other"), 403),
        ("POST", "/other", {}, 404), ("GET", "/runs/20260101-000000-abcdef/", {}, 404),
        ("GET", "/../pyproject.toml", {}, 404), ("GET", "/", {}, 200)]:
        assert site.ask(method, path, **headers)[0] == expected, path
    assert site.server.server_address[0] == "127.0.0.1"


@pytest.mark.parametrize("kind", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_command_starts_and_stops(tmp_path, kind):
    command = [sys.executable, "-m", "strikelab.web", "--port", "0"]
    with subprocess.Popen(command, cwd=tmp_path, stdout=subprocess.PIPE, text=True,
                          env=dict(os.environ, BROWSER="true")) as process:
        assert "http://127.0.0.1:" in process.stdout.readline()
        process.send_signal(kind)
        assert process.wait(10) == 0


@pytest.mark.parametrize(("said", "status", "message"), [
    ("Ball onset is miss: No departure near selected placement. There is no frame to review",
     "declined", "did not see it leave its spot"),
    ("No person found around the kick", "error", "could not see a person"),
    ("Unverified det model at outputs/det.onnx", "error", "leg-tracking files"),
    ("[Errno 28] No space left on device", "error", "disk is full"),
    ("Something new", "error", "could not make this replay")])
def test_problems_say_what_happened_and_what_to_do(said, status, message):
    result = web.explain(f"noise\nNo replay made for kick.MOV. {said}\n", "kick.MOV")
    assert result["status"] == status and message in result["message"] and result["next"]
    assert result["detail"] in said


def test_pages_carry_their_own_style(site):
    page = site.ask("GET", "/")[1].decode()
    assert "--paper" in page and "/*STYLE*/" not in page and "http" not in page


def test_compare_and_delete(site):
    runs = [site.add()[1]["run"]]
    site.settle(runs[0])
    status, page, _ = site.ask("GET", "/compare?a=x&b=y")
    assert status == 200 and b"--paper" in page and b"/*STYLE*/" not in page
    data = json.loads(site.ask("GET", f"/runs/{runs[0]}/replay/run.json")[1])
    assert set(data["measured"]) == {"launch", "plant", "lean"}
    assert data["page"]["times"][data["page"]["onset"]] > 0
    path = f"/runs/{runs[0]}/delete"
    assert site.ask("POST", path, Origin="http://elsewhere")[0] == 403
    site.server.runs.claim("other")
    assert site.ask("POST", path)[0] == 409 and (site.folder/runs[0]).is_dir()
    site.server.runs.release()
    assert site.ask("POST", path)[0] == 200 and not (site.folder/runs[0]).exists()
    assert site.ask("POST", path)[0] == 404
    assert site.ask("GET", "/runs")[1] == dict(busy=None, runs=[])


def test_a_visitors_space_answers_only_to_its_own_address(clip, tmp_path):
    host = "space.example"
    with web.serve(tmp_path/"web", 0, host, 30) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        visitor = Site(server, clip[0].read_bytes())
        status, page, _ = visitor.ask("GET", "/", Host=host)
        assert status == 200
        assert b"closes in about 30 minutes" in page and b"your private space" in page
        assert visitor.ask("GET", "/")[0] == 403
        for origin, expected in ((f"http://{host}", 403), ("https://other", 403),
                                 (f"https://{host}", 400)):
            assert visitor.ask("POST", "/runs?name=a.mp4&foot=left", b"x", Host=host,
                               Origin=origin)[0] == expected
        server.shutdown()
