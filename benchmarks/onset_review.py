"""Blind review of when the ball first moves. Original frames only, under neutral clip IDs."""

import argparse
from collections import OrderedDict
import csv
from datetime import datetime
from fractions import Fraction
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import random
import re
from tempfile import TemporaryDirectory
from threading import Lock
import webbrowser

import av

from strikelab.frames import SIZE, rgb
from strikelab.video import decode

SOURCE = Path("footage/session-02")
TIMELINES = Path("outputs/session-02/native")
FIRST_PASS = Path("outputs/session-02-replay/automatic.sha256")
FOLDER = Path("outputs/session-02-blind")
UI = Path(__file__).with_name("onset")
PLAN = Path(__file__).with_name("onset-review.md")
KINDS = ("shot", "none", "other", "unclear")
EXPOSURE = ("none", "replay", "guess", "both", "unsure")
EMPTY = dict(kind=None, exposure=None, still=None, moved=None, hidden=False, ball=None, notes="")
PREVIEW_FPS = 30


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def text(value):
    return json.dumps(value, indent=1)+"\n"


def encode(pixels, codec, layout, **options):
    context = av.CodecContext.create(codec, "w")
    context.height, context.width = pixels.shape[:2]
    if codec == "mjpeg":
        context.width, context.height = 640, 360
    context.pix_fmt, context.time_base, context.options = layout, Fraction(1), options
    frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
    frame = frame.reformat(context.width, context.height, layout)
    return b"".join(bytes(p) for p in [*context.encode(frame), *context.encode(None)])


def publish(folder, files):
    """Create a read-only folder in one step. An existing one is never replaced."""
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent, prefix=".new-") as temp:
        work = Path(temp)/"files"
        work.mkdir()
        for name, data in files.items():
            (work/name).write_text(data, encoding="utf-8")
            (work/name).chmod(0o444)
        try:
            work.rename(folder)
        except OSError:
            raise FileExistsError(f"{folder} already exists") from None


def sealed(folder, name):
    """Read a published JSON file after checking its hash."""
    digest = sha256(folder/name)
    if (folder/f"{name}.sha256").read_text().split()[0] != digest:
        raise ValueError(f"{folder/name} does not match its saved hash")
    return json.loads((folder/name).read_text(encoding="utf-8")), digest


def seal(folder, name, value):
    data = text(value)
    digest = hashlib.sha256(data.encode()).hexdigest()
    publish(folder, {name: data, f"{name}.sha256": f"{digest}  {name}\n"})
    return digest


# Preparation

def clip(row, source, timelines, previews):
    """Check one original against the inventory and save small browsing previews."""
    path = source/"originals"/row["file"]
    known = json.loads((timelines/f"{path.stem}.json").read_text())
    if not sha256(path) == row["sha256"] == known["sha256"]:
        raise ValueError(f"{path.name} differs from the inventory")
    step = max(1, round(float(row["fps"])/PREVIEW_FPS))
    pts, base = [], Fraction(row["base"])
    previews.mkdir(parents=True)
    for f in decode(path):
        if f.time_base != base:
            raise ValueError(f"{path.name} time base differs from the inventory")
        pts.append(f.pts)
        if f.index % step == 0:
            data = encode(rgb(f.image), "mjpeg", "yuvj420p", qmin="6", qmax="6")
            (previews/f"{f.index}.jpg").write_bytes(data)
    if pts != known["pts"] or len(pts) != int(row["frames"]):
        raise ValueError(f"{path.name} timeline differs from the inventory")
    return dict(path=str(path), sha256=row["sha256"], frames=len(pts), base=str(base), step=step,
                pts=pts)


def prepare(folder, reviewer, linked, source=SOURCE, timelines=TIMELINES, first_pass=FIRST_PASS):
    """Map the inventory to neutral IDs in random order. linked clips were shown before."""
    if folder.exists():
        raise ValueError(f"{folder} already exists. It is never rebuilt over saved answers")
    with (source/"index.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    if not set(linked) <= {r["file"] for r in rows}:
        raise ValueError("Unknown linked recording")
    random.SystemRandom().shuffle(rows)
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent, prefix=".kit-") as temp:
        work = Path(temp)/"kit"
        clips = []
        for n, row in enumerate(rows, 1):
            name = f"R{n:02}"
            clips.append(dict(id=name, linked=row["file"] in linked,
                              **clip(row, source, timelines, work/"previews"/name)))
            print(f"{n} of {len(rows)} clips checked", flush=True)
        seal(work/"private", "manifest.json",
             dict(created=now(), reviewer=reviewer, plan_sha256=sha256(PLAN),
                  inventory_sha256=sha256(source/"index.csv"),
                  first_pass_sha256=sha256(first_pass), clips=clips))
        work.rename(folder)


# Answers

def mark(value, clip):
    if value is None:
        return
    frame = value["frame"]
    if type(frame) is not int or not 0 <= frame < clip["frames"]:
        raise ValueError("Frame outside the clip")
    if type(value["pts"]) is not int or value["pts"] != clip["pts"][frame]:
        raise ValueError("Frame and timestamp do not match")


def check(answer, clip):
    """Reject malformed answers. Return what is still missing from a well-formed one."""
    if set(answer) != set(EMPTY):
        raise ValueError("Unexpected answer fields")
    still, moved, ball = (answer[k] for k in ("still", "moved", "ball"))
    for value, fields in (still, {"frame", "pts"}), (moved, {"frame", "pts"}), \
                         (ball, {"frame", "pts", "x", "y", "radius"}):
        if value is not None and set(value) != fields:
            raise ValueError("Unexpected mark fields")
        mark(value, clip)
    if ball:
        for key, low, high in ("x", 0, SIZE[0]-1), ("y", 0, SIZE[1]-1), ("radius", 1, SIZE[1]/2):
            if type(ball[key]) not in (int, float) or not low <= ball[key] <= high:
                raise ValueError("Ball outline outside the frame")
    if answer["kind"] not in (None, *KINDS) or answer["exposure"] not in (None, *EXPOSURE):
        raise ValueError("Unknown choice")
    if (type(answer["hidden"]) is not bool or not isinstance(answer["notes"], str)
            or len(answer["notes"]) > 2000):
        raise ValueError("Invalid notes")

    missing = []
    if answer["exposure"] is None:
        missing.append("Say whether you have already seen StrikeLab's result for this clip.")
    if answer["kind"] is None:
        missing.append("Choose what happens in the clip.")
    if answer["kind"] == "shot" and not (still and moved) and not answer["notes"].strip():
        missing.append("Mark both frames, or say in the notes why you cannot.")
    if answer["kind"] == "none" and (still or moved):
        missing.append("Clear the two frame marks, or change what happens in the clip.")
    if still and moved and still["frame"] >= moved["frame"]:
        missing.append("The last still frame must come before the first moved frame.")
    if ball and (still and ball["frame"] > still["frame"]
                 or moved and ball["frame"] >= moved["frame"]):
        missing.append("Outline the ball on a frame where it is still.")
    return missing


class Kit:
    def __init__(self, folder):
        self.folder, self.lock, self.decoding = folder, Lock(), Lock()
        self.manifest, self.digest = sealed(folder/"private", "manifest.json")
        self.clips = {c["id"]: c for c in self.manifest["clips"]}
        for c in self.clips.values():
            if sha256(Path(c["path"])) != c["sha256"]:
                raise ValueError(f"The recording behind {c['id']} has changed")
        self.index = {k: {p: i for i, p in enumerate(c["pts"])} for k, c in self.clips.items()}
        self.recent = OrderedDict()
        self.frozen = None
        draft = folder/"answers/draft.json"
        self.answers = {k: dict(EMPTY) for k in self.clips}
        if (folder/"answers/frozen").exists():
            self.frozen, self.frozen_digest = sealed(folder/"answers/frozen", "answers.json")
            if self.frozen["manifest_sha256"] != self.digest:
                raise ValueError("The locked answers belong to another kit")
            self.answers = self.frozen["answers"]
        elif draft.exists():
            saved = json.loads(draft.read_text(encoding="utf-8"))
            if saved["manifest_sha256"] != self.digest or set(saved["answers"]) != set(self.clips):
                raise ValueError("The saved draft belongs to another kit")
            self.answers = saved["answers"]
        for k, answer in self.answers.items():
            check(answer, self.clips[k])

    def corrections(self):
        return sorted((self.folder/"answers/corrections").glob("[0-9]*"))

    def state(self):
        return dict(
            key=self.digest, locked=self.frozen and self.frozen["frozen"],
            corrections=len(self.corrections()),
            clips=[dict(id=k, frames=c["frames"], step=c["step"], pts=c["pts"],
                        base=float(Fraction(c["base"])), answer=self.answers[k],
                        missing=check(self.answers[k], c)) for k, c in self.clips.items()])

    def save(self, data):
        missing = check(data["answer"], self.clips[data["clip"]])
        with self.lock:
            if self.frozen:
                raise PermissionError("Your answers are locked.")
            self.answers[data["clip"]] = data["answer"]
            folder = self.folder/"answers"
            folder.mkdir(exist_ok=True)
            temp = folder/"draft.tmp"
            temp.write_text(text(dict(manifest_sha256=self.digest, saved=now(),
                                      answers=self.answers)), encoding="utf-8")
            os.replace(temp, folder/"draft.json")
        return dict(missing=missing)

    def freeze(self, data):
        with self.lock:
            if self.frozen:
                raise PermissionError("Your answers are already locked.")
            if data["answers"] != self.answers:
                raise ValueError("The page is out of date. Reload it and check your answers.")
            if any(check(a, self.clips[k]) for k, a in self.answers.items()):
                raise ValueError("Some clips are not finished.")
            record = dict(reviewer=self.manifest["reviewer"], frozen=now(),
                          manifest_sha256=self.digest, answers=self.answers)
            self.frozen_digest = seal(self.folder/"answers/frozen", "answers.json", record)
            self.frozen = record
        return dict(locked=record["frozen"], sha256=self.frozen_digest)

    def correct(self, data):
        """Save a later change beside the locked answers, which stay as they are."""
        name, answer, reason = data["clip"], data["answer"], data["reason"]
        if check(answer, self.clips[name]):
            raise ValueError("The correction is not finished.")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
            raise ValueError("Say why you are correcting this clip.")
        with self.lock:
            if not self.frozen:
                raise PermissionError("Your answers are not locked yet.")
            before = self.frozen["answers"][name]
            if answer == before:
                raise ValueError("Nothing changed on this clip.")
            number = len(self.corrections())+1
            seal(self.folder/f"answers/corrections/{number:03}", "correction.json",
                 dict(reviewer=self.manifest["reviewer"], corrected=now(), reason=reason.strip(),
                      frozen_sha256=self.frozen_digest, clip=name, before=before, after=answer))
        return dict(corrections=number)

    def pixels(self, name, i):
        """One native frame by index. Seeks to the keyframe before it and checks every PTS."""
        c = self.clips[name]
        if not 0 <= i < c["frames"]:
            raise KeyError(i)
        with self.decoding:
            if (name, i) not in self.recent:
                self.window(name, i)
            self.recent.move_to_end((name, i))
            return self.recent[name, i]

    def window(self, name, i, margin=8):
        c, index = self.clips[name], self.index[name]
        base, back = Fraction(c["base"]), 0
        with av.open(c["path"]) as container:
            stream = container.streams.video[0]
            stream.codec_context.thread_type = "AUTO"
            while True:
                target = max(c["pts"][0], c["pts"][i]-int(back/base))
                container.seek(target, stream=stream)
                last = None
                for image in container.decode(stream):
                    n = index.get(image.pts)
                    if n is None or image.time_base != base or last is not None and n != last+1:
                        raise ValueError("Source timeline changed")
                    if last is None and n > i:
                        break  # The seek landed late. Start from an earlier keyframe.
                    last = n
                    if n >= i-margin:
                        self.recent[name, n] = rgb(image)
                    if n >= min(i+margin, c["frames"]-1):
                        break
                if (name, i) in self.recent:
                    break
                if target == c["pts"][0]:
                    raise ValueError("Cannot reach the frame")
                back += 1
        while len(self.recent) > 60:
            self.recent.popitem(last=False)


def serve(folder, port=8770):
    kit = Kit(folder)
    pages = {"/": ("index.html", "text/html; charset=utf-8"), "/review.js": ("review.js", "text/javascript")}
    pages = {k: ((UI/name).read_bytes(), mime) for k, (name, mime) in pages.items()}

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, data, mime="application/json"):
            if mime == "application/json":
                data = json.dumps(data).encode()
            self.send_response(status)
            for key, value in {
                "Content-Type": mime, "Content-Length": str(len(data)),
                "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; "
                                           "frame-ancestors 'none'; base-uri 'none'; "
                                           "form-action 'none'; object-src 'none'",
            }.items():
                self.send_header(key, value)
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass  # The page moved on to another frame.

        def log_message(self, *args):
            pass

        def allowed(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.allowed():
                return self.send_error(403)
            if self.path in pages:
                return self.reply(200, *pages[self.path])
            if self.path == "/state":
                with kit.lock:
                    return self.reply(200, kit.state())
            match = re.fullmatch(r"/(preview|frame)/(R\d\d)/(0|[1-9]\d{0,6})", self.path)
            try:
                kind, name, i = match.groups()
                if kind == "preview":
                    data = (folder/"previews"/name/f"{i}.jpg").read_bytes()
                    return self.reply(200, data, "image/jpeg")
                data = encode(kit.pixels(name, int(i)), "png", "rgb24",
                              compression_level="1", pred="up")
                return self.reply(200, data, "image/png")
            except (AttributeError, KeyError, FileNotFoundError):
                return self.send_error(404)
            except (OSError, ValueError):
                return self.send_error(500, "Cannot read this frame")

        def do_POST(self):
            action = {"/save": kit.save, "/freeze": kit.freeze, "/correct": kit.correct}.get(self.path)
            if (not self.allowed() or not action
                    or self.headers.get("Origin") != "http://"+self.headers["Host"]
                    or self.headers.get_content_type() != "application/json"):
                return self.send_error(403)
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 262144:
                    raise ValueError("Too much data")
                return self.reply(200, action(json.loads(self.rfile.read(size))))
            except PermissionError as exc:
                return self.reply(409, dict(error=str(exc)))
            except ValueError as exc:
                return self.reply(400, dict(error=str(exc)))
            except (KeyError, TypeError, AttributeError):
                return self.reply(400, dict(error="The page sent an invalid answer."))
            except OSError:
                return self.reply(500, dict(error="Cannot save. Check disk space and permissions."))

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--prepare", metavar="REVIEWER", help="build the kit once")
    parser.add_argument("--linked", nargs="*", default=[], metavar="FILE",
                        help="recordings whose results were already sent to the reviewer")
    args = parser.parse_args(argv)
    try:
        if args.prepare:
            return prepare(args.folder, args.prepare, args.linked)
        print("Checking the recordings", flush=True)
        server = serve(args.folder, args.port)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Ball movement review · {url} · Ctrl+C to stop", flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
