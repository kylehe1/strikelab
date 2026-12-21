"""Kick 04 only. Freeze two independent IMAGE passes before opening any labels."""
import argparse
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from time import perf_counter

import av
import numpy as np

from . import pose

REVIEW = Path("outputs/pose/ankle-review")
FULL = REVIEW.parent/"pilot/04"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs():
    selection = REVIEW/"selection.csv"
    expected = json.loads((REVIEW/"score-kyle-01/inputs.json").read_text())
    if digest(selection) != expected["ankle-review/selection.csv"]:
        raise ValueError("Selection changed")
    with selection.open() as file:
        ids = [int(row["frame"]) for row in csv.DictReader(file)]
    if len(ids) != 10 or ids != sorted(set(ids)):
        raise ValueError("Expected ten ordered frames")
    config = json.loads((FULL/"IMAGE/config.json").read_text())
    with np.load(FULL/"IMAGE/observations.npz") as z:
        pts, ms = z["pts"], z["ms"]
        if not np.array_equal(z["index"][ids], ids):
            raise ValueError("Invalid pilot indices")
    path, source = pose.source(4)
    if source != config["source"]:
        raise ValueError("Unexpected recording")
    frames = {}
    for frame in pose.decode(path):
        i = frame.index
        if i not in ids:
            continue
        if frame.pts != pts[i] or frame.time_base != Fraction(config["time_base"]):
            raise ValueError("Source timeline mismatch")
        rgb = pose.rgb(frame.image)
        with av.open(str(REVIEW/f"packet/{i}.png")) as png:
            still = next(png.decode(video=0)).to_ndarray(format="rgb24")
        if not np.array_equal(rgb, still):
            raise ValueError(f"Pixel mismatch at {i}")
        frames[i] = (int(pts[i]), int(ms[i]), rgb)
        if i == ids[-1]:
            break
    if list(frames) != ids:
        raise ValueError("Missing source frame")
    return config, frames


def run_pass(config, frames, path):
    start = perf_counter()
    rows = []
    with pose.worker("IMAGE", heavy=True) as proc:
        info = json.loads(proc.stdout.readline())
        for key in ("mode", "settings", "mediapipe", "numpy", "python"):
            if info[key] != config[key]:
                raise ValueError(f"Pilot mismatch: {key}")
        if info["model"] != json.loads((pose.PILOT/"heavy.json").read_text()):
            raise ValueError("Unexpected worker model")
        info["startup_s"] = perf_counter()-start
        for i, (pts, ms, pixels) in frames.items():
            reply = pose.exchange(proc, i, ms, pixels)
            reply.update(pts=pts, ms=ms, rgb_sha256=hashlib.sha256(pixels).hexdigest())
            rows.append(reply)
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Worker failed")
    info.update(time_base=config["time_base"], source=config["source"], rows=rows,
                total_s=perf_counter()-start)
    with path.open("x") as f:
        json.dump(info, f, indent=2)
    if any("error" in r for r in rows):
        raise RuntimeError("Worker error recorded")
    return [{k: v for k, v in r.items() if k not in ("wrap", "inference")} for r in rows]


def freeze(folder):
    if folder.resolve().parent != REVIEW.resolve():
        raise ValueError("Use a fresh run directory inside the ankle review")
    folder.mkdir()
    config, frames = inputs()
    paths = [folder/"first.json", folder/"repeat.json"]
    first, repeat = [run_pass(config, frames, path) for path in paths]
    if first != repeat:
        raise ValueError("Repeat mismatch. Inspect before scoring.")
    hashes = {p.name: digest(p) for p in paths}
    with (folder/"frozen.json").open("x") as file:
        json.dump(hashes, file, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    freeze(parser.parse_args().folder)
