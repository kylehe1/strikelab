"""Analyze one MOV or a directory of recordings."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from multiprocessing import get_context
from pathlib import Path
from time import perf_counter

import numpy as np

from .pipeline import analyze


def diagnostic(result, images):
    import cv2

    strip = np.full((230, 576, 3), 24, "u1")
    title = f"{result['recording']}    {result['status']}"
    cv2.putText(strip, title, (8, 23), 0, .58, (245, 245, 245), 1, cv2.LINE_AA)
    if not images:
        cv2.putText(strip, result["reason"][:64], (8, 110), 0, .45, (255,)*3, 1)
        return strip
    ball = result["ball"]
    region = ball["region"]
    scale = 32 / region["half"]
    center = tuple(round(96 + (ball[k]-region[k])*scale) for k in ("x", "y"))
    for n, (index, gray) in enumerate(images):
        image = cv2.cvtColor(cv2.resize(gray, (192, 192)), cv2.COLOR_GRAY2BGR)
        cv2.circle(image, center, round(scale*ball["radius"]), (255, 215, 0), 1)
        cv2.rectangle(image, (64, 64), (128, 128), (0, 200, 255), 1)
        label = ("Stationary", "Onset", "Next")[n]
        cv2.rectangle(image, (0, 0), (192, 21), (30,)*3, -1)
        cv2.putText(image, f"{label}  {index}", (5, 16), 0, .46, (255,)*3, 1, cv2.LINE_AA)
        strip[32:224, n*192:(n+1)*192] = image
    return strip


def main():
    import cv2

    cv2.setNumThreads(1)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", "--output", type=Path, default=Path("outputs/analysis"))
    args = parser.parse_args()
    source = args.input
    paths = sorted(source.iterdir()) if source.is_dir() else [source]
    paths = [p for p in paths if p.is_file() and p.suffix.lower() == ".mov"]
    if not paths:
        parser.error("Supply a MOV file or a directory containing MOV recordings")
    args.output.mkdir(parents=True, exist_ok=True)
    strips = []
    errors = 0
    start = perf_counter()
    # Keep PyAV's bundled FFmpeg separate from OpenCV on macOS.
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as worker:
        for path in paths:
            then = perf_counter()
            try:
                result, images = analyze(path, worker)
            except (OSError, ValueError, IndexError, EOFError) as exc:
                result = dict(recording=path.name, status="error", reason=str(exc))
                images = []
                errors += 1
            result["duration_seconds"] = round(perf_counter()-then, 4)
            strip = diagnostic(result, images)
            strips.append(strip)
            target = args.output / path.name
            Path(f"{target}.json").write_text(json.dumps(result, allow_nan=False) + "\n")
            if not cv2.imwrite(f"{target}.png", strip):
                raise OSError(f"Cannot write diagnostic for {path.name}")
            print(path.name, result["status"], result.get("onset", {}).get("frame"),
                  result["duration_seconds"], flush=True)
    if source.is_dir():
        if len(strips) % 2:
            strips.append(np.zeros_like(strips[0]))
        sheet = np.vstack([np.hstack(strips[i:i+2]) for i in range(0, len(strips), 2)])
        if not cv2.imwrite(str(args.output / "review.png"), sheet):
            raise OSError("Cannot write review sheet")
    print(f"{len(paths)} recordings in {perf_counter()-start:.2f}s")
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
