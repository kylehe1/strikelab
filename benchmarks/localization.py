"""Score stationary tracks separately from detection and draw local review images."""

import csv
from fractions import Fraction
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from strikelab.ball import locate

DATA = Path(__file__).parent / "session-01"
ROOT = Path("outputs/localization")
PREDICTED = (245, 225, 0)
REFERENCE = (0, 175, 255)


def table(name):
    with (DATA / name).open(newline="") as source:
        return {r["original"]: r for r in csv.DictReader(source)}


def write(name, rows):
    with (ROOT / name).open("w", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def measure(ball, sample, x, y, radius):
    if ball is None:
        return dict(success=False, center_px=None, diameters=None, radius_error_px=None,
                    radius_error_pct=None)
    distance = np.hypot(ball.x-x, ball.y-y)
    relative = distance / (2*radius)
    error = ball.radius - radius
    passed = ball.first <= sample <= ball.last and relative <= .10 and abs(error) <= .20*radius
    return dict(success=bool(passed), center_px=round(distance, 3),
                diameters=round(relative, 5), radius_error_px=round(error, 3),
                radius_error_pct=round(100*error/radius, 2))


def overlay(frame, ball, x, y, radius, label):
    image = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    cv2.circle(image, (x, y), radius, REFERENCE, 2, cv2.LINE_AA)
    cv2.drawMarker(image, (x, y), REFERENCE, cv2.MARKER_CROSS, 13, 2)
    if ball:
        center = round(ball.x), round(ball.y)
        size = (round(ball.radius),)*2
        for angle in range(0, 360, 30):
            cv2.ellipse(image, center, size, 0, angle, angle+18, PREDICTED, 2, cv2.LINE_AA)
        cv2.drawMarker(image, center, PREDICTED, cv2.MARKER_TILTED_CROSS, 11, 2)
    half = round(1.6*radius)
    crop = image[max(y-half, 0):y+half, max(x-half, 0):x+half]
    tile = cv2.resize(crop, (224, 224))
    cv2.rectangle(tile, (0, 0), (224, 25), (20, 20, 20), -1)
    cv2.putText(tile, label, (6, 18), 0, .49, (255, 255, 255), 1, cv2.LINE_AA)
    return image, tile


def save(name, image):
    if not cv2.imwrite(str(ROOT / name), image):
        raise OSError(name)


def main():
    cv2.setNumThreads(1)
    labels = table("balls.csv")
    recordings = table("recordings.csv")
    if labels.keys() != recordings.keys():
        raise ValueError("Annotation and recording lists differ")
    results, tracks, tiles = [], [], []
    start = perf_counter()
    for number, (name, recording) in enumerate(recordings.items(), 1):
        with np.load(ROOT / (Path(name).stem + ".npz")) as cache:
            frames, indices, pts = cache["frames"], cache["indices"], cache["pts"]
            base = Fraction(*map(int, cache["base"]))
            if int(cache["count"]) != int(recording["decoded_frames"]):
                raise ValueError(f"{name}: incomplete decode")
        candidates = locate(frames)
        for rank, b in enumerate(candidates, 1):
            tracks.append(dict(original=name, rank=rank, x=b.x, y=b.y, radius=b.radius,
                               first=indices[b.first], last=indices[b.last],
                               first_seconds=str(int(pts[b.first])*base),
                               last_seconds=str(int(pts[b.last])*base),
                               support=b.support, confidence=b.confidence))
        ref = labels[name]
        frame, x, y, radius = (int(ref[key]) for key in ("frame", "x", "y", "radius"))
        sample = list(indices).index(frame)
        ball = candidates[0] if candidates else None
        second = candidates[1].confidence if len(candidates) > 1 else 0
        uncertain = not ball or ball.confidence < .5 or second >= .8*ball.confidence
        row = dict(kick=number, original=name, view=ref["view"],
                   fps=round(float(recording["mean_fps"])), samples=len(indices),
                   frame=frame, seconds=str(int(pts[sample])*base),
                   x=ball.x if ball else None, y=ball.y if ball else None,
                   radius=round(ball.radius, 2) if ball else None,
                   confidence=round(ball.confidence, 3) if ball else 0,
                   uncertain=uncertain, tracks=len(candidates))
        row.update(measure(ball, sample, x, y, radius))
        results.append(row)
        label = f"{number:02}    frame {frame}    {row['confidence']:.2f}" + (" ?" if uncertain else "")
        image, tile = overlay(frames[sample], ball, x, y, radius, label)
        save(f"kick-{number:02}.png", image)
        tiles.append(tile)
    write("results.csv", results)
    if tracks:
        write("tracks.csv", tracks)
    legend = np.full((224, 448, 3), 20, dtype="u1")
    for i, (text, color) in enumerate([("Solid +    Visual reference", REFERENCE),
                                       ("Dashed x    Prediction", PREDICTED),
                                       ("?    Review low or competing scores", (255,)*3)]):
        cv2.putText(legend, text, (16, 60+50*i), 0, .65, color, 1, cv2.LINE_AA)
    save("review.png", np.vstack([np.hstack(tiles[:5]), np.hstack(tiles[5:10]),
                                  np.hstack(tiles[10:] + [legend])]))
    print(f"{sum(r['success'] for r in results)}/{len(results)} successful, "
          f"{len(tracks)} tracks, {sum(r['samples'] for r in results)} samples, "
          f"{perf_counter()-start:.2f}s including I/O and diagnostics")


if __name__ == "__main__":
    main()
