"""Run known-location detection, then join predictions to visual labels."""

import csv
from pathlib import Path
from time import perf_counter

import numpy as np

from benchmarks.verify import ORIGINALS, load
from strikelab.movement import Region, detect, sample
from strikelab.video import decode


def analyze(path, region):
    times, crops = [], []
    for frame in decode(path):
        times.append(frame.timestamp)
        crops.append(sample(frame.image, region))
    events = detect(np.asarray(times, dtype=float), np.stack(crops))
    return times, events


def evaluate(name, times, events, ref, baseline):
    visual = int(ref["mapped_visual"])
    full = int(baseline["full"])
    row = dict(kick=ref["kick"], original=name, frames=len(times), visual=visual,
               full=full, full_error_frames=full-visual,
               full_error_ms=round(float(times[full]-times[visual])*1000, 3),
               candidates=" ".join(str(e.onset) for e in events),
               evidence="no supported departure", onset=None, error_frames=None, error_ms=None)
    for key in ("stable_start", "stable_end", "onset", "confirmation"):
        row[key] = row[key + "_seconds"] = None
    if events:
        # Single intended kick per recording, following any setup movements.
        event = events[-1]
        for key in ("stable_start", "stable_end", "onset", "confirmation"):
            index = getattr(event, key)
            row[key] = index
            row[key + "_seconds"] = str(times[index])
        row.update(evidence=event.evidence, error_frames=event.onset-visual,
                   error_ms=round(float(times[event.onset]-times[visual])*1000, 3))
    return row


def main():
    start = perf_counter()
    references = load("references.csv")
    old = load("expected-baseline.csv")
    results = []
    for name, ref in references.items():
        # Session 01 manual boxes are on a 480 x 270 grid at 1/4 native scale.
        region = Region(*(4 * int(ref[key]) for key in ("x", "y", "half_width")))
        times, events = analyze(ORIGINALS / name, region)
        row = evaluate(name, times, events, ref, old[name])
        results.append(row)
        print(name, row["onset"], row["error_frames"], row["evidence"], flush=True)
    output = Path("outputs/session-01-movement.csv")
    output.parent.mkdir(exist_ok=True)
    with output.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    elapsed = perf_counter() - start
    frames = sum(r["frames"] for r in results)
    print(f"{frames} frames in {elapsed:.2f}s ({frames/elapsed:.1f} fps), {output}")


if __name__ == "__main__":
    main()
