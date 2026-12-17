"""Check Session 01 source bytes, dimensions and presentation timing."""

import csv
import hashlib
from pathlib import Path
from statistics import median
from time import perf_counter

from strikelab.video import decode

DATA = Path(__file__).parent / "session-01"
ORIGINALS = DATA.parents[1] / "footage/session-01/originals"


def load(filename):
    with (DATA / filename).open(newline="") as file:
        rows = list(csv.DictReader(file))
    result = {row["original"]: row for row in rows}
    if len(result) != 13 or len(result) != len(rows):
        raise ValueError(f"{filename}: expected 13 distinct originals")
    return result


def check_timing(times, row):
    steps = [float(b - a) * 1000 for a, b in zip(times, times[1:])]
    stats = {
        "median_step_ms": median(steps),
        "max_step_ms": max(steps),
        "mean_fps": len(steps) / float(times[-1] - times[0]),
    }
    for field, value in stats.items():
        digits = 3 if field == "mean_fps" else 4
        if round(value, digits) != float(row[field]):
            raise ValueError(f"{row['original']} {field}: {value} vs {row[field]}")


def verify(path, row):
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != row["sha256"]:
            raise ValueError(f"{path}: SHA-256 mismatch")
    size = int(row["width"]), int(row["height"])
    times = []
    for frame in decode(path):
        if (frame.image.width, frame.image.height) != size:
            raise ValueError(f"{path}: unexpected dimensions at {frame.index}")
        times.append(frame.timestamp)
    if len(times) != int(row["decoded_frames"]):
        raise ValueError(f"{path}: unexpected frame count {len(times)}")
    check_timing(times, row)
    return len(times)


def main():
    start = perf_counter()
    count = 0
    for name, row in load("recordings.csv").items():
        frames = verify(ORIGINALS / name, row)
        print(name, frames, "verified", flush=True)
        count += frames
    print(f"{count} frames verified in {perf_counter() - start:.2f}s")


if __name__ == "__main__":
    main()
