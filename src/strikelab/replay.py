"""Make a slow-motion replay with leg tracking from one untrimmed kick recording."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from fractions import Fraction
import hashlib
import html
from importlib.metadata import version
import json
from multiprocessing import get_context
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from . import frames
from .phases import phases
from .pipeline import analyze
from .track import ANKLE, SIDES, chains, load_rules, missing, select, track

RTM = Path(__file__).resolve().parents[2]/"experiments/rtm"
PYTHON = RTM/".venv"/("Scripts/python.exe" if os.name == "nt" else "bin/python")
SLOW = 8

PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>StrikeLab · NAME</title>
<style>
body{background:#11160f;color:#edf4df;font:16px/1.5 system-ui;margin:2vw auto;padding:0 3vw;max-width:1536px}
video{width:100%;display:block;aspect-ratio:1920/760;background:#000}
nav{display:flex;flex-wrap:wrap;gap:9px;align-items:center;margin:14px 0}
button{font:600 14px ui-monospace,monospace;background:#26331f;border:1px solid #526944;color:#e4f4d7;padding:10px 15px;border-radius:6px;cursor:pointer}
button:hover,button:focus-visible{border-color:#bbf778}a{color:#bbf778}p{color:#beccb4}
</style>
<h1>NAME</h1>
<video controls playsinline preload="auto" src="replay.mp4" aria-label="Original and overlay in slow motion"></video>
<nav><button id="prev">← Frame</button><button id="next">Frame →</button><button id="zero">Ball starts moving</button>
<a href="replay.mp4">MP4</a><a href="frames.csv">Frame CSV</a><a href="run.json">Run details</a></nav>
<p>SUMMARY</p>
<p>Prototype, not validated. 8× slow motion. Cyan is the left leg and orange is the right. Grey dashes are withheld estimates. Phases are approximate, and zero is the first visible ball movement, not measured contact.</p>
<script>
const times=TIMES,onset=ONSET,v=document.querySelector('video')
const seek=i=>{v.pause();v.currentTime=times[Math.max(0,Math.min(times.length-1,i))]+.009}
const step=n=>seek(times.findLastIndex(t=>t<=v.currentTime+.0001)+n)
document.querySelector('#prev').onclick=()=>step(-1)
document.querySelector('#next').onclick=()=>step(1)
document.querySelector('#zero').onclick=()=>seek(onset)
</script></html>
"""


def window(pts, base, onset, before, after):
    """Inclusive native indices nearest the requested offsets, bounded by the source."""
    delta = (np.array(pts)-pts[onset])*float(base)
    return np.arange(abs(delta+before).argmin(), abs(delta-after).argmin()+1)


def reply(process):
    line = process.stdout.readline()
    if not line:
        raise RuntimeError("Pose worker stopped unexpectedly")
    data = json.loads(line)
    if "error" in data:
        raise ValueError(data["error"])
    return data


def estimate(images, ids, pts, target, command=None):
    """Run the isolated worker once per frame and save its raw output unchanged."""
    records = []
    command = command or [str(PYTHON), str(RTM/"worker.py")]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            info = reply(process)
            with target.open("w") as out:
                for i, image in zip(ids.tolist(), images, strict=True):
                    process.stdin.write(f"{i} {image.shape[0]} {image.shape[1]}\n".encode())
                    process.stdin.write(memoryview(image))
                    process.stdin.flush()
                    data = reply(process)
                    if data["index"] != i:
                        raise ValueError("Pose worker frame mismatch")
                    data.update(pts=pts[i], rgb_sha256=hashlib.sha256(image).hexdigest())
                    out.write(json.dumps(data)+"\n")
                    records.append(data)
            process.stdin.close()
            if process.wait():
                raise RuntimeError("Pose worker failed")
        except BaseException:
            process.kill()
            raise
    return info, records


def verified(images, records):
    for image, record in zip(images, records, strict=True):
        if hashlib.sha256(image).hexdigest() != record["rgb_sha256"]:
            raise ValueError("Decoded pixels changed between passes")
        yield image


def table(path, ids, pts, base, t, phase, views):
    rows = []
    for i, n in enumerate(ids.tolist()):
        row = dict(frame=n, pts=pts[n], base=str(base), relative_ms=round(t[i], 6), phase=phase[i])
        for name, (x, exchanged, reasons) in views.items():
            row[f"RTMPose_{name}_swapped"] = int(exchanged[i])
            for side, label in enumerate(SIDES):
                prefix = f"RTMPose_{name}_{label}_"
                row[prefix+"reason"] = reasons[i][side]
                for axis, value in zip("xy", x[i, side, ANKLE]):
                    row[prefix+axis] = value if np.isfinite(value) else ""
        rows.append(row)
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def replay(recording, kicking, out):
    from .render import SIZE, draw

    start = perf_counter()
    if not PYTHON.is_file():
        raise ValueError(f"No pose environment at {PYTHON}. See 'Make a replay' in README.md")
    with recording.open("rb") as file:
        source = hashlib.file_digest(file, "sha256").hexdigest()
    rules, digest = load_rules()
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as worker:
        result, _ = analyze(recording, worker)
    if result["status"] != "confirmed":
        detail = "; ".join(result["warnings"]) or result["reason"]
        frame = f" near frame {result['onset']['frame']}" if "onset" in result else ""
        raise ValueError(f"Ball onset is {result['status']}{frame}: {detail}")
    found = perf_counter()
    video, ball, onset = result["video"], result["ball"], result["onset"]["frame"]
    pts, base = video["pts"], Fraction(video["time_base"])
    ids = window(pts, base, onset, rules["window_seconds"]["before"],
                 rules["window_seconds"]["after"])
    print(f"Ball starts moving at frame {onset}. Estimating pose on {len(ids)} frames", flush=True)
    ts = np.array(pts)[ids]
    t = (ts-pts[onset])*float(base*1000)
    side = SIDES.index(kicking)

    out.parent.mkdir(parents=True, exist_ok=True)
    # Publish the folder only once every file is complete.
    with TemporaryDirectory(dir=out.parent, prefix=".replay-") as temp:
        folder = Path(temp)/"replay"
        folder.mkdir()
        span = (recording, pts, base, int(ids[0]), int(ids[-1]))
        info, records = estimate(frames.read(*span), ids, pts, folder/"pose.jsonl")
        choice, review = select([np.array(r["boxes"]).reshape(-1, 4) for r in records],
                                onset-ids[0], np.array([ball["x"], ball["y"]]))
        raw = chains([r["keypoints"] for r in records], choice, rules)
        if not np.isfinite(raw).any():
            raise ValueError("No person found around the kick")
        x, exchanged, reasons = track(raw, ts, frames.SIZE, rules)
        phase = phases(raw, t, ball, side)
        posed = perf_counter()
        print("Rendering", flush=True)
        slow = base*SLOW
        images = draw(recording.stem, ids, t, x, exchanged, reasons, phase, ball, side,
                      verified(frames.read(*span), records))
        frames.write(folder/"replay.mp4", images, ts-ts[0], SIZE,
                     Fraction(round(video["mean_fps"]), SLOW), slow)
        table(folder/"frames.csv", ids, pts, base, t, phase,
              dict(raw=(raw, np.zeros(len(ids), bool), missing(raw)),
                   v3=(x, exchanged, reasons)))
        shown = sum(not r[side] for r in reasons)
        summary = (f"{kicking.capitalize()} kicking ankle shown on {shown} of {len(ids)} frames. "
                   "This is coverage, not accuracy.")
        page = PAGE
        for key, value in dict(NAME=html.escape(recording.stem), SUMMARY=summary,
                               TIMES=json.dumps([float((p-ts[0])*slow) for p in ts.tolist()]),
                               ONSET=str(onset-ids[0])).items():
            page = page.replace(key, value)
        (folder/"index.html").write_text(page)
        done = perf_counter()
        record = dict(
            recording=recording.name, source_sha256=source, kicking_foot=kicking,
            onset=dict(source="automatic", **result["onset"]), ball=ball,
            window=dict(first=int(ids[0]), last=int(ids[-1]), frames=len(ids),
                        time_base=str(base), **rules["window_seconds"]),
            rules=dict(name=rules["name"], sha256=digest),
            phases={p: int(ids[phase == p][0]) for p in dict.fromkeys(phase.tolist()) if p},
            shown=shown, exchanged_frames=int(exchanged.sum()),
            no_person_frames=int((choice < 0).sum()), review_person_frames=ids[review].tolist(),
            pose=info, seconds=dict(ball=round(found-start, 2), pose=round(posed-found, 2),
                                    render=round(done-posed, 2), total=round(done-start, 2)),
            versions=dict(python=platform.python_version(),
                          **{p: version(p) for p in ("strikelab", "numpy", "av",
                                                     "opencv-python-headless")}))
        (folder/"run.json").write_text(json.dumps(record, indent=2, allow_nan=False)+"\n")
        folder.rename(out)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(prog="strikelab.replay", description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--kicking-foot", choices=SIDES, default="right")
    parser.add_argument("--out", type=Path, required=True, help="a new folder for the replay")
    args = parser.parse_args(argv)
    if not args.recording.is_file():
        parser.error(f"No recording at {args.recording}")
    if args.out.exists():
        parser.error(f"{args.out} already exists. Choose a new folder")
    try:
        record = replay(args.recording, args.kicking_foot, args.out)
    except (OSError, ValueError, IndexError, EOFError, RuntimeError) as exc:
        print(f"No replay made for {args.recording.name}. {exc}", file=sys.stderr)
        return 1
    print(f"Open {args.out/'index.html'}  ({record['seconds']['total']} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
