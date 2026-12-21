"""Offline Step 1A pilot. Run each mode in a fresh interpreter."""

import argparse
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

import numpy as np

from .verify import ORIGINALS, check_timing, decode, load

PILOT = Path("experiments/pose")
PYTHON = PILOT/".venv"/("Scripts/python.exe" if os.name == "nt" else "bin/python")
MODES = ("IMAGE", "VIDEO")


def source(kick):
    if kick != 4:
        raise ValueError("Only the Kick 04 gate is implemented")
    row = list(load("recordings.csv").values())[kick-1]
    name = row["original"]
    path = ORIGINALS/name
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != row["sha256"]:
            raise ValueError("Original hash mismatch")
    return path, row


def milliseconds(time, previous):
    ms = round(time*1000)
    if previous is not None and ms <= previous:
        raise ValueError("Non-increasing model time")
    return ms


def color(image):
    return (image.format.name, image.colorspace, image.color_trc, image.color_primaries,
            image.color_range, image.rotation)


def rgb(image):
    spec = color(image)
    if spec == ("yuv420p", 1, 1, 1, 1, 0):
        return image.reformat(format="rgb24", src_colorspace="ITU709").to_ndarray()
    raise ValueError(f"Unsupported color or orientation: {spec}")


def project(points, width, height):
    xy = points[..., :2] * [width, height]
    return xy, ((xy < 0) | (xy >= [width, height])).any(axis=-1)


def worker(mode, *, heavy=False):
    cmd = [str(PYTHON), str(PILOT/"worker.py"), mode]
    if heavy:
        cmd.append("--heavy")
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def exchange(proc, index, ms, pixels):
    h, w, _ = pixels.shape
    proc.stdin.write(f"{index} {ms} {h} {w}\n".encode())
    proc.stdin.write(memoryview(np.ascontiguousarray(pixels)))
    proc.stdin.flush()
    reply = json.loads(proc.stdout.readline())
    if reply["index"] != index:
        raise ValueError("Frame mismatch")
    return reply


def check_count(indices, expected):
    if list(indices) != list(range(expected)):
        raise ValueError("Incomplete frame sequence")


def run(kick, mode, folder):
    path, row = source(kick)
    folder.mkdir(parents=True)
    start = perf_counter()
    n = int(row["decoded_frames"])
    image = np.full((n, 33, 5), np.nan)
    world = np.full_like(image, np.nan)
    timings = np.zeros((n, 5))
    indices, pts, times, stamps, errors = [], [], [], [], {}
    with worker(mode) as proc:
        config = json.loads(proc.stdout.readline())
        config.update(startup_s=perf_counter()-start, source=row, os=platform.platform(),
                      python=sys.version, numpy_decoder=np.__version__, command=sys.argv)
        last = perf_counter()
        for f in decode(path):
            decoded = perf_counter()
            i = f.index
            if i == 0:
                spec, base = color(f.image), Fraction(f.time_base)
                config.update(color=spec, time_base=str(base))
            if (color(f.image) != spec or base != f.time_base or
                    (f.image.width, f.image.height) != (1920, 1080)):
                raise ValueError("Source format changed")
            ms = milliseconds(f.timestamp, stamps[-1] if stamps else None)
            indices.append(i)
            pts.append(f.pts)
            times.append(f.timestamp)
            stamps.append(ms)
            t = perf_counter()
            pixels = rgb(f.image)
            sent = perf_counter()
            reply = exchange(proc, i, ms, pixels)
            received = perf_counter()
            infer = reply.get("inference", 0)
            ipc = received-sent-infer-reply["wrap"]
            timings[i] = decoded-last, sent-t, ipc, reply["wrap"], infer
            if "error" in reply:
                errors[i] = reply["error"]
            elif reply["image"] is not None:
                image[i], world[i] = reply["image"], reply["world"]
            if i % 500 == 0:
                print(mode, i, round(received-start, 2), flush=True)
            last = perf_counter()
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Worker failed")
    check_count(indices, n)
    check_timing(times, row)
    xy, outside = project(image, 1920, 1080)
    begin = perf_counter()
    np.savez_compressed(folder/"observations.npz", index=indices, pts=pts, ms=stamps,
                        image=image, world=world, xy=xy, outside=outside,
                        detected=np.isfinite(image[:, 0, 0]), timings=timings)
    config.update(errors=errors, write_s=perf_counter()-begin, total_s=perf_counter()-start,
                  stages=["decode", "convert", "ipc_and_serialization", "wrap", "inference"],
                  seconds=timings.sum(axis=0).tolist(), inference_ms=np.percentile(
                      timings[1:, 4]*1000, [50, 95]).tolist(), first_ms=timings[0, 4]*1000)
    if os.name == "posix":
        import resource
        config["peak_rss"] = [resource.getrusage(who).ru_maxrss for who in
                              (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    (folder/"config.json").write_text(json.dumps(config, indent=2))
    print(n, mode, config["total_s"], "errors", len(errors))
    if errors:
        raise RuntimeError("Inference errors recorded")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kick", type=int, choices=[4])
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if not args.folder.resolve().is_relative_to(Path("outputs/pose").resolve()):
        parser.error("Use a fresh mode directory under outputs/pose/")
    run(args.kick, args.mode, args.folder)
