"""Local page for making a replay in the browser. One person, one kick at a time."""

import argparse
from contextlib import contextmanager, suppress
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
from threading import Lock, Thread
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser

from . import byhand, frames
from .pages import STYLE, plain
from .track import SIDES

FOLDER = Path("outputs/web")
PORT = 8771
UI = Path(__file__).with_name("web.html")
COMPARE = Path(__file__).with_name("compare.html")
ENGINE = [sys.executable, "-m", "strikelab.replay"]
LIMIT = 4*2**30
SPARE = 2**30  # Room for review frames and the replay.
TYPES = {".html": "text/html; charset=utf-8", ".jpg": "image/jpeg", ".mp4": "video/mp4",
         ".csv": "text/csv; charset=utf-8", ".json": "application/json"}
OTHERWISE = ("If you can see the kick, you can choose it yourself. Or try a video where the whole "
             "ball is visible, away from the edge, and still for a few seconds before the kick.")
CLOSED = "StrikeLab was closed before this kick finished."
# Inherits its color, so it also reads on replays saved with the earlier dark look.
HOME = '<p class="home"><a href="/" style="color:inherit">← All kicks</a></p>\n'


class Refused(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


def check(path):
    """Refuse files the replay engine cannot draw, before the slow work starts."""
    from av import FFmpegError

    from .video import decode

    try:
        frames.rgb(next(decode(path)).image)
    except (FFmpegError, IndexError, StopIteration):
        raise Refused(400, "This file could not be read as a video. It may be damaged or "
                           "incomplete. Copy it from your phone again, or choose another.") from None
    except ValueError as exc:
        message = str(exc)
        if "1920 x 1080" in message:
            size = message.rsplit("got ", 1)[-1]
            message = (f"This video is {size}. StrikeLab needs 1920 x 1080. "
                       "Film in landscape at 1080p.")
        elif message.startswith("Unsupported color"):
            message = ("This video's color format or rotation is not supported. Use an original "
                       "iPhone recording filmed in landscape and right side up.")
        raise Refused(400, message) from None


PROBLEMS = (
    ("No person found", "StrikeLab could not see a person around the kick.",
     "Use a video that shows your whole body from the run-up to the follow-through."),
    (r"No pose environment|(Missing|Unverified) \w+ model",
     "The leg-tracking files are missing or do not match.",
     "Close StrikeLab and open it again. It downloads them if needed. Then add the video again."),
    (".*No space left on device", "The disk is full.",
     "Free some space, then add the video again."),
)


def explain(errors, name):
    """Turn the engine's last words into a result for the page."""
    detail = errors.rpartition(f"No replay made for {name}. ")[2].strip()
    if not detail or detail == errors.strip():
        return dict(status="error", message="StrikeLab stopped unexpectedly.",
                    next="Add the video again. If it stops again, the technical details may say why.",
                    detail=errors.strip()[-1500:])
    if match := re.match(r"Ball onset is \w+: (.*)\. There is no frame to review", detail):
        reason = plain(match[1].split("; "))
        return dict(status="declined", detail=match[1],
                    message=f"StrikeLab could not tell when the ball moved. {reason}".strip(),
                    next=OTHERWISE)
    for start, message, advice in PROBLEMS:
        if re.match(start, detail):
            return dict(status="error", message=message, next=advice, detail=detail)
    return dict(status="error", message="StrikeLab could not make this replay.",
                next="Try the video again, or try another one.", detail=detail)


class Runs:
    """Each run is a folder with the upload, its state and whatever the engine made."""

    def __init__(self, folder):
        self.folder, self.lock = folder.resolve(), Lock()
        self.busy, self.process, self.closing = None, None, False
        self.film, self.viewing = None, Lock()

    def read(self, run):
        try:
            job = json.loads((self.folder/run/"job.json").read_text())
        except (OSError, ValueError):
            raise Refused(404, "There is no such kick.") from None
        if job["status"] == "working" and self.busy != run:
            if "hand" in job:
                job.update(status="declined", problem=CLOSED+" Make the replay again.")
            else:
                job.update(status="error", message=CLOSED+" Add the video again.")
        if job["status"] == "declined":
            job["next"] = OTHERWISE  # Kicks saved before this choice existed say otherwise.
        return job

    def write(self, job):
        path = self.folder/job["id"]/"job.json"
        draft = path.with_suffix(".tmp")
        draft.write_text(json.dumps(job, indent=1)+"\n")
        draft.replace(path)

    def update(self, run, **changes):
        with self.lock:
            job = self.read(run)
            job.update(changes)
            self.write(job)

    def list(self):
        jobs = []
        for path in self.folder.glob("*/job.json"):
            with suppress(Refused):
                jobs.append(self.read(path.parent.name))
        return sorted(jobs, key=lambda job: job["id"], reverse=True)

    def claim(self, run):
        with self.lock:
            if self.busy:
                raise Refused(409, "StrikeLab is already working on a kick. Wait for it to finish.",
                              run=self.busy)
            self.busy = run

    def release(self):
        with self.lock:
            self.busy = None

    def add(self, name, foot, size, stream):
        if foot not in SIDES:
            raise Refused(400, "Choose the kicking foot.")
        if Path(name).suffix.lower() != ".mov":
            raise Refused(400, "Choose a MOV file. StrikeLab cannot use other formats yet.")
        if not 0 < size <= LIMIT:
            raise Refused(400, "This file is empty." if size <= 0 else "This file is over 4 GB.")
        run = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
        self.claim(run)
        folder = self.folder/run
        try:
            stem = re.sub(r"[^\w.-]+", "-", Path(name).stem).strip("-.")[:60] or "kick"
            recording = folder/"original"/f"{stem}.MOV"
            recording.parent.mkdir(parents=True)
            if shutil.disk_usage(folder).free < size+SPARE:
                raise Refused(507, "There is not enough free disk space for this video. "
                                   "Free some space, then try again.")
            with recording.open("xb") as file:
                while size:
                    data = stream.read(min(size, 2**20))
                    if not data:
                        raise Refused(400, "The upload stopped early. Try again.")
                    file.write(data)
                    size -= len(data)
            check(recording)
            self.write(dict(id=run, name=recording.name, foot=foot, status="working",
                            stage="ball", started=time.time()))
            self.start(run)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)  # Only the copy made here.
            self.release()
            raise
        return run

    def delete(self, run):
        """Remove StrikeLab's copy of the video and everything made from it."""
        self.claim(run)  # Never under the feet of a running engine.
        try:
            self.read(run)
            folder = self.folder/run
            with self.viewing:
                if self.film is not None and self.film.path.is_relative_to(folder):
                    self.shut()
                shutil.rmtree(folder)
        finally:
            self.release()

    def choose(self, run, frame):
        self.claim(run)
        try:
            job = self.read(run)
            if job["status"] != "review":
                raise Refused(409, "This kick is not waiting for a frame.", run=run)
            shown = json.loads((self.folder/run/"replay-review/review.json").read_text())
            if type(frame) is not int or not shown["first"] < frame <= shown["last"]:
                raise Refused(400, f"Choose a frame from {shown['first']+1} to {shown['last']}.")
            self.update(run, status="working", stage="ball", frame=frame, started=time.time())
            self.start(run)
        except BaseException:
            self.release()
            raise

    @contextmanager
    def look(self, run):
        """Lend the open video of a kick with no frame. Opening it starts no other work."""
        job = self.read(run)
        if job["status"] != "declined":
            raise Refused(409, "This kick is not waiting for your choices.", run=run)
        path = self.folder/run/"original"/job["name"]
        with self.viewing:
            if self.film is None or self.film.path != path:
                self.shut()
                try:
                    self.film = byhand.Film(path)
                except (OSError, ValueError) as exc:
                    raise Refused(500, f"This video could not be opened again. {exc}") from None
            yield job, self.film

    def shut(self):
        if self.film is not None:
            self.film.close()
            self.film = None

    def by_hand(self, run, hand):
        self.claim(run)
        try:
            with self.look(run) as (_, film):
                try:
                    byhand.check(hand, film.pts, film.base)
                except ValueError as exc:
                    raise Refused(400, str(exc)) from None
                self.shut()
            (self.folder/run/"by-hand.json").write_text(json.dumps(hand, indent=1)+"\n")
            self.update(run, status="working", stage="ball", hand=hand, problem=None,
                        frames=None, started=time.time())
            self.start(run)
        except BaseException:
            self.release()
            raise

    def start(self, run):
        Thread(target=self.work, args=(run,), daemon=True).start()

    def work(self, run):
        folder = self.folder/run
        try:
            job = self.read(run)
            command = [*ENGINE, str(folder/"original"/job["name"]), "--kicking-foot", job["foot"],
                       "--out", str(folder/"replay")]
            if "frame" in job:
                command += ["--onset-frame", str(job["frame"])]
            if "hand" in job:
                command += ["--by-hand", str(folder/"by-hand.json")]
            with (folder/"errors.log").open("w+") as errors:
                with self.lock:
                    if self.closing:
                        return
                    # Its own group, so stopping the page can stop the pose worker too.
                    self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors,
                                                    text=True, start_new_session=True)
                with self.process as process:
                    for line in process.stdout:
                        if match := re.search(r"Estimating pose on (\d+) frames", line):
                            self.update(run, stage="pose", frames=int(match[1]))
                        elif line.startswith("Rendering"):
                            self.update(run, stage="render")
                errors.seek(0)
                said = errors.read()
            if self.closing:
                return
            if process.returncode == 0 and (folder/"replay/index.html").is_file():
                result = dict(status="done")
            elif "frame" not in job and (folder/"replay-review/review.json").is_file():
                result = dict(status="review")
            else:
                result = explain(said, job["name"])
            if "hand" in job and result["status"] != "done":
                # The first answer stands, so the choices can be corrected.
                result = dict(status="declined", problem="That replay was not made. "
                              f"{result['message']} {result.get('next', '')}".strip())
            self.update(run, **result)
        except (OSError, ValueError) as exc:
            with suppress(OSError, Refused):
                self.update(run, status="error", message="StrikeLab could not run.", detail=str(exc))
        finally:
            self.release()

    def close(self):
        with self.lock:
            self.closing, process = True, self.process
        with self.viewing:
            self.shut()
        if process is None or process.poll() is not None:
            return
        # An interrupt lets the engine remove its unfinished files.
        for kind, wait in ((signal.SIGINT, 10), (signal.SIGKILL, 5)):
            with suppress(ProcessLookupError):
                os.killpg(process.pid, kind)
            with suppress(subprocess.TimeoutExpired):
                process.wait(wait)
                return


def serve(folder=FOLDER, port=PORT, public=None, minutes=0):
    """Serve this computer only, or one visitor's temporary space at the address `public`."""
    runs = Runs(folder)
    ends = time.monotonic()+60*minutes

    def note(save=""):
        if not public:
            return ""
        left = max(0, round((ends-time.monotonic())/60))
        return (f'<p class="note" style="padding:12px 20px;margin:0;background:#1f6b3a;color:#fff">'
                f'This private space closes in about {left} minutes and everything in it is erased. '
                f'{save or "Save the replays you want to keep before then."}</p>\n')

    class Handler(BaseHTTPRequestHandler):
        def begin(self, status, mime, length, **extra):
            self.send_response(status)
            for key, value in {
                "Content-Type": mime, "Content-Length": str(length), "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; "
                                           "script-src 'unsafe-inline'; frame-ancestors 'none'; "
                                           "base-uri 'none'; form-action 'none'; object-src 'none'",
                **extra}.items():
                self.send_header(key, value)
            self.end_headers()

        def reply(self, status, data, mime="application/json"):
            if mime == "application/json":
                data = json.dumps(data).encode()
            self.begin(status, mime, len(data))
            self.wfile.write(data)

        def page(self, file=UI):
            text = file.read_text().replace("/*STYLE*/", STYLE).replace("<!--NOTE-->", note())
            if public:
                text = (text.replace("on this computer", "your private space")
                        .replace("1 to 2 minutes", "2 to 3 minutes")
                        .replace("but keep StrikeLab open", "but keep its address"))
            self.reply(200, text.encode(), TYPES[".html"])

        def move(self, place):
            self.send_response(303)
            self.send_header("Location", place)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def file(self, path):
            """Send a file, or the one byte range a video player asks for."""
            with path.open("rb") as file:
                size = os.fstat(file.fileno()).st_size
                first, last, status, extra = 0, size-1, 200, {"Accept-Ranges": "bytes"}
                asked = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
                if asked and any(asked.groups()):
                    a, b = asked.groups()
                    first = int(a) if a else max(0, size-int(b))
                    last = min(size-1, int(b)) if a and b else size-1
                    if first > last:
                        return self.begin(416, "text/plain", 0, **{"Content-Range": f"bytes */{size}"})
                    status, extra["Content-Range"] = 206, f"bytes {first}-{last}/{size}"
                self.begin(status, TYPES[path.suffix], last-first+1, **extra)
                file.seek(first)
                left = last-first+1
                while left and (data := file.read(min(left, 2**18))):
                    self.wfile.write(data)
                    left -= len(data)

        def log_message(self, *args):
            pass

        def allowed(self):
            return self.headers.get("Host") == (public or f"127.0.0.1:{self.server.server_port}")

        def handle_one_request(self):
            with suppress(BrokenPipeError, ConnectionResetError):  # The page moved on.
                super().handle_one_request()

        def do_GET(self):
            if not self.allowed():
                return self.send_error(403)
            try:
                self.get(urlsplit(self.path).path)
            except Refused as exc:
                self.send_error(exc.status, str(exc))
            except FileNotFoundError:
                self.send_error(404)

        def get(self, path):
            if path == "/":
                return self.page()
            if path == "/compare":
                return self.page(COMPARE)
            if path == "/runs":
                return self.reply(200, dict(busy=runs.busy, runs=runs.list()))
            match = re.fullmatch(r"/runs/(\d{8}-\d{6}-[0-9a-f]{6})(/.*)", path)
            if not match:
                return self.send_error(404)
            run, rest = match.groups()
            job = runs.read(run)
            if rest == "/":
                return self.page()
            if rest == "/state":
                return self.reply(200, dict(job, seconds=time.time()-job["started"]))
            if match := re.fullmatch(r"/manual/(?:(\d{1,7})\.jpg)?", rest):
                if not match[1] and job["status"] != "declined":
                    return self.move("../")
                with runs.look(run) as (job, film):
                    if not match[1]:
                        return self.reply(200, byhand.page(job, film).encode(), TYPES[".html"])
                    if int(match[1]) >= len(film.pts):
                        raise Refused(404, "There is no such frame.")
                    try:
                        data = film.jpeg(int(match[1]))
                    except (OSError, ValueError):
                        runs.shut()  # Start again from a fresh copy next time.
                        raise Refused(500, "This frame could not be read.") from None
                return self.reply(200, data, TYPES[".jpg"])
            match = re.fullmatch(r"/(review|replay)/(|replay\.mp4|frames\.csv|run\.json|\d{1,7}\.jpg)",
                                 rest)
            if not match:
                return self.send_error(404)
            kind, name = match.groups()
            if job["status"] != dict(review="review", replay="done")[kind]:
                return self.move("../") if not name else self.send_error(404)
            folder = runs.folder/run/("replay" if kind == "replay" else "replay-review")
            if name:
                return self.file(folder/name)
            page = (folder/"index.html").read_text().replace("<h1>", HOME+"<h1>", 1)
            if kind == "replay":
                save = '<a href="replay.mp4" download style="color:inherit">Save this replay</a>'
                page = page.replace("<main>", note(save)+"<main>", 1)
            self.reply(200, page.encode(), TYPES[".html"])

        def do_POST(self):
            size = self.headers.get("Content-Length", "")
            left = int(size) if size.isdecimal() else 0
            body = self.rfile

            class Body:
                def read(self, n):
                    nonlocal left
                    data = body.read(min(n, left))
                    left -= len(data)
                    return data

            try:
                if (not self.allowed()
                        or self.headers.get("Origin") != ("https://" if public else "http://")+self.headers["Host"]):
                    return self.send_error(403)
                url = urlsplit(self.path)
                if url.path == "/runs":
                    asked = parse_qs(url.query)
                    run = runs.add(asked.get("name", [""])[0], asked.get("foot", [""])[0], left, Body())
                    return self.reply(201, dict(run=run))
                match = re.fullmatch(r"/runs/(\d{8}-\d{6}-[0-9a-f]{6})/(onset|manual|delete)", url.path)
                if not match:
                    return self.send_error(404)
                if match[2] == "delete":
                    runs.delete(match[1])
                    return self.reply(200, dict(deleted=match[1]))
                if left > 1000:
                    raise Refused(400, "The page sent too much data.")
                try:
                    sent = json.loads(Body().read(left))
                    frame = sent["frame"] if match[2] == "onset" else None
                except (ValueError, KeyError, TypeError):
                    raise Refused(400, "The page sent no frame.") from None
                if match[2] == "onset":
                    runs.choose(match[1], frame)
                else:
                    runs.by_hand(match[1], sent)
                self.reply(200, dict(run=match[1]))
            except Refused as exc:
                # Browsers only show a refusal once the whole upload was taken.
                while left and Body().read(2**20):
                    pass
                self.reply(exc.status, dict(error=str(exc), **exc.extra))
            except OSError as exc:
                if isinstance(exc, ConnectionError):
                    raise
                self.reply(500, dict(error="Cannot save the video. Check disk space and permissions."))

    server = ThreadingHTTPServer(("0.0.0.0" if public else "127.0.0.1", port), Handler)
    server.runs = runs
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(prog="strikelab.web", description=__doc__)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--public", metavar="HOST", help="address of a visitor's temporary space")
    parser.add_argument("--minutes", type=int, default=0, help="how long that space stays open")
    args = parser.parse_args(argv)
    try:
        server = serve(port=args.port, public=args.public, minutes=args.minutes)
    except OSError as exc:
        parser.exit(1, f"Cannot open port {args.port}: {exc.strerror}. StrikeLab may already be "
                       f"running at http://127.0.0.1:{args.port}/\n")
    # Closing the terminal window sends a hangup.
    for kind in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(kind, signal.default_int_handler)
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"StrikeLab · {url} · Ctrl+C to stop", flush=True)
        try:
            if not args.public:
                webbrowser.open(url)
            server.serve_forever()
        except KeyboardInterrupt:
            print("Stopping", flush=True)
        finally:
            server.runs.close()


if __name__ == "__main__":
    main()
