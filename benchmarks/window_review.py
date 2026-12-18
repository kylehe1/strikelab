"""Full-frame C contact sheets and real-time animated previews from original PTS."""

import argparse
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
import json
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from .windows import ORIGINALS, media_call


def band(width, *lines, color=(240, 240, 240), scale=.55):
    import cv2
    out = np.full((26*len(lines), width, 3), 24, np.uint8)
    for i, line in enumerate(lines):
        cv2.putText(out, line, (6, 19+26*i), cv2.FONT_HERSHEY_SIMPLEX,
                    scale, color, 1, cv2.LINE_AA)
    return out


def positions(times, row):
    def nearest(t):
        i = bisect_left(times, t)
        return min(i, len(times)-1) if not i or i == len(times) else (
            i if times[i]-t < t-times[i-1] else i-1)

    start, end = row["raw_first"], row["raw_last"]
    a, k, b = times[start], times[row["kick"]], times[end]
    stills = [nearest(a-1), nearest(a-.5), start, nearest(a+.5), nearest(k-2),
              nearest(k-1), nearest(k-.5), row["kick"], nearest(k+.5), nearest(k+1),
              end, nearest(b+.5), nearest(b+1), row["first"], row["stop"]-1]
    lo, hi = max(times[0], a-1), min(times[-1], b+1)
    motion = [nearest(lo+i/12) for i in range(round((hi-lo)*12)+1)]
    return stills, motion


def review(folder, number, r, worker):
    import cv2
    name = r["recording"]
    result, _ = json.loads((folder/"source"/(name+".json")).read_text())
    video = result["video"]
    times = [float(Fraction(video["time_base"])*p) for p in video["pts"]]
    stills, motion = positions(times, r)
    frames = worker.submit(media_call, "previews", ORIGINALS/name, set(stills+motion)).result()

    def tile(i, width, tag=""):
        t, rotation, image = frames[i]
        image = np.rot90(image, round(rotation/90))
        if r["raw_first"] <= i <= r["raw_last"]:
            state, color = "IN", (120, 235, 105)
        elif r["first"] <= i < r["stop"]:
            state, color = "EXTRA", (75, 190, 255)
        else:
            state, color = "OUT", (130, 130, 255)
        scale = min(width/image.shape[1], (width*9//16)/image.shape[0])
        small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        canvas = np.zeros((width*9//16, width, 3), np.uint8)
        y, x = [(c-s)//2 for c, s in zip(canvas.shape[:2], small.shape[:2])]
        canvas[y:y+small.shape[0], x:x+small.shape[1]] = small
        title = f"{state}  #{i}  {t:.3f}s  {tag}"
        return np.vstack([band(width, title, color=color, scale=min(.55, width/1024+.16)), canvas])

    prefix = folder/f"kick-{number:02}"
    anim = cv2.Animation()
    anim.frames = [tile(i, 320) for i in motion]
    anim.durations = [round((i+1)*1000/12)-round(i*1000/12) for i in range(len(motion))]
    ok, data = cv2.imencodeanimation(".png", anim, [cv2.IMWRITE_PNG_COMPRESSION, 2])
    valid, decoded = cv2.imdecodeanimation(data)
    if not (ok and valid and len(decoded.frames) == len(motion)
            and all(np.array_equal(a, b[:, :, :3]) for a,b in zip(decoded.frames, anim.frames))):
        raise ValueError("Preview verification failed")
    prefix.with_suffix(".apng").write_bytes(data.tobytes())

    def stamp(i):
        return f"#{i} {times[i]:.3f}s"

    size = r.get("verified_bytes") or r["estimated_bytes"]
    kind = "verified" if r.get("verified_bytes") else "estimate only"
    title = (f"Kick {number:02}   {name}   {r['source_s']:.2f}s   displacement {stamp(r['kick'])}"
             f" ({r['detection']})   C target {stamp(r['raw_first'])} to {stamp(r['raw_last'])}"
             f"   aligned {stamp(r['first'])} to {stamp(r['stop']-1)} inclusive")
    status = r["reason"] or ("Passed replay" if r.get("verified_bytes") else "Unverified")
    detail = (f"Padding {r['pre_pad']:.2f}s / {r['post_pad']:.2f}s   keyframes +{r['keyframe_s']:.2f}s"
              f"   proposal {r['seconds']:.2f}s   {100*(1-size/r['source_bytes']):.1f}% saving ({kind})"
              f"   {status}   Human review pending   IN target / EXTRA aligned / OUT excluded")
    labels = ["start -1", "start -0.5", "target start", "start +0.5", "kick -2",
              "kick -1", "kick -0.5", "displacement", "kick +0.5", "kick +1",
              "target end", "end +0.5", "end +1", "aligned first", "aligned last"]
    tiles = [tile(i, 480, tag) for i, tag in zip(stills, labels)]
    sheet = np.vstack([band(2400, title, detail, scale=.68),
                       *(np.hstack(tiles[j:j+5]) for j in range(0, 15, 5))])
    if not cv2.imwrite(str(prefix.with_suffix(".png")), sheet):
        raise OSError(prefix)
    return np.vstack([band(2400, title, detail, scale=.61),
                      np.hstack([tile(stills[j], 240) for j in (13,1,2,3,5,7,9,10,11,14)])])


if __name__ == "__main__":
    import cv2
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    if not args.report.resolve().is_relative_to(Path("outputs").resolve()):
        parser.error("Expected an experiment report under outputs/")
    rows = [r for r in json.loads(args.report.read_text()) if r["strategy"] == "C"]
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
        sheets = []
        for number, row in enumerate(rows, 1):
            if "first" not in row:
                print(row["recording"], row["reason"], flush=True)
                continue
            sheets.append(review(args.report.parent, number, row, pool))
            print(row["recording"], flush=True)
        if sheets and not cv2.imwrite(str(args.report.parent/"overview.png"), np.vstack(sheets)):
            raise OSError("Overview write failed")
