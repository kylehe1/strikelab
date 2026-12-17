"""Decode every frame, caching native grayscale observations at 5 Hz."""
from fractions import Fraction
from pathlib import Path
from time import perf_counter

import numpy as np

from strikelab.video import decode


def sample(path, output):
    due = None
    frames, indices, pts = [], [], []
    for frame in decode(path):
        if due is None:
            due = frame.timestamp
            base = frame.time_base
        if frame.time_base != base:
            raise ValueError("Time base changed")
        if frame.timestamp >= due:
            frames.append(frame.image.to_ndarray(format="gray"))
            indices.append(frame.index)
            pts.append(frame.pts)
            while due <= frame.timestamp:
                due += Fraction(1, 5)
    if not frames:
        raise ValueError(f"Empty recording: {path}")
    np.savez(output, frames=frames, indices=indices, pts=pts,
             base=[base.numerator, base.denominator], count=frame.index + 1)
    return frame.index + 1, len(frames)


if __name__ == "__main__":
    start = perf_counter()
    root = Path("outputs/localization")
    root.mkdir(parents=True, exist_ok=True)
    for path in sorted(Path("footage/session-01/originals").glob("*.MOV")):
        print(path.name, *sample(path, root / (path.stem + ".npz")), flush=True)
    print(f"Decode and cache: {perf_counter()-start:.2f}s")
