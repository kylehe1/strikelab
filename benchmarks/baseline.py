"""Replay the fixed-region experiment on original Session 01 videos."""

import csv
from bisect import bisect_left
from pathlib import Path
from time import perf_counter

import numpy as np

from benchmarks.verify import ORIGINALS, load
from strikelab.video import decode


def scores(patches):
    reference = np.median(patches[:15], axis=0)
    return np.abs(patches - reference).mean(axis=(1, 2))


def first_change(values):
    changed = values > 22
    pairs = np.flatnonzero(changed[:-1] & changed[1:])
    return int(pairs[0]) if pairs.size else None


def replay(path, ref):
    x, y, half = (int(ref[key]) for key in ("x", "y", "half_width"))
    times, patches = [], []
    for frame in decode(path):
        gray = frame.image.reformat(width=480, height=270, format="gray").to_ndarray()
        patches.append(gray[y-half:y+half, x-half:x+half].copy())
        times.append(frame.timestamp)
    patches = np.stack(patches)
    visual = int(ref["mapped_visual"])
    if abs(float(times[visual]) - float(ref["seconds"])) > 0.00000051:
        raise ValueError(f"{path}: reference time mismatch")
    windows = {
        "matched": (int(ref["start_inclusive"]), int(ref["end_exclusive"])),
        "full": (0, len(times)),
        "one_second_lead": (bisect_left(times, times[visual] - 1), len(times)),
    }
    for mode, (start, end) in windows.items():
        if not 0 <= start <= visual < end <= len(times) or end - start < 15:
            raise ValueError(f"{path}: invalid {mode} window")
        values = scores(patches[start:end])
        offset = first_change(values)
        yield {
            "kick": ref["kick"],
            "original": path.name,
            "mode": mode,
            "visual": visual,
            "prediction": start + offset if offset is not None else "miss",
            "error_frames": start + offset - visual if offset is not None else "miss",
            "scores_at_visual_and_next_two": " ".join(
                f"{v:.2f}" for v in values[visual-start:visual-start+3]
            ),
            "decoded_frames": len(times),
        }


def main():
    start = perf_counter()
    references = load("references.csv")
    expected = load("expected-baseline.csv")
    results = []
    frames = 0
    for name, ref in references.items():
        rows = list(replay(ORIGINALS / name, ref))
        frames += rows[0]["decoded_frames"]
        for row in rows:
            row["expected"] = expected[name][row["mode"]]
            row["reproduced"] = str(row["prediction"]) == row["expected"]
        results.extend(rows)
        print(name, *(row["prediction"] for row in rows), flush=True)
    output = Path("outputs/session-01-baseline.csv")
    output.parent.mkdir(exist_ok=True)
    with output.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    elapsed = perf_counter() - start
    matches = sum(row["reproduced"] for row in results)
    print(f"{matches}/{len(results)} reproduced, {frames} frames in {elapsed:.2f}s "
          f"({frames / elapsed:.1f} frames/s), {output}")
    if matches != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
