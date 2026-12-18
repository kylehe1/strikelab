"""Conservative MOV preparation. All cuts are provisional until human review."""

import argparse
import csv
import hashlib
import json
import tempfile
from bisect import bisect_left, bisect_right
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from multiprocessing import get_context
from pathlib import Path
from time import perf_counter

import numpy as np

from .pipeline import analyze


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def media_call(name, *args):
    # Never transport PyAV types (including errors) into the OpenCV process.
    from . import media

    try:
        return getattr(media, name)(*args)
    except Exception as exc:
        raise ValueError(f"{name}: {exc}") from None


def boundaries(result, audit, before, after):
    """Extend outward until three consecutive quiet survey intervals or source edge."""
    video = result["video"]
    pts, base = video["pts"], Fraction(video["time_base"])
    onset = result["onset"]["pts"]
    lo = bisect_right(pts, onset-before/base)-1
    hi = bisect_left(pts, onset+after/base)
    if lo < 0 or hi >= len(pts):
        return None
    indices, active = audit["samples"], audit["active"]
    left, right = 0, len(pts)-1
    for i in range(len(active)-2):
        if any(active[i:i+3]):
            continue
        if indices[i+2] <= lo:
            left = indices[i+1]
        if indices[i+1] >= hi:
            right = indices[i+2]
            break
    return left, right


def verify_timeline(source, output, first, stop):
    native = source["video"]
    actual = output["video"]
    expected = native["pts"][first:stop]
    if (actual["frames"] != len(expected) or actual["time_base"] != native["time_base"]
            or actual["pts"] != [p-expected[0] for p in expected]):
        raise ValueError("Retained presentation timeline differs from source")
    if not first <= source["onset"]["frame"] < stop:
        raise ValueError("Displacement outside retained interval")


def prepare_one(path, folder, worker, args):
    def call(name, *values):
        return worker.submit(media_call, name, *values).result()

    start = perf_counter()
    original = digest(path)
    row = dict(recording=path.name, status="retain", reason="", verification="skipped",
               original_bytes=path.stat().st_size, generated_bytes=0, playback_bytes=0,
               saving_pct=0, source_sha256=original, human_review="pending")
    result = {}
    audit = {}
    proposed = None
    count = 0
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        candidate = Path(temp)/"native.MOV"
        try:
            info = call("inspect", path)
            count = info["count"]
            row.update(info, retained_frames=count, retained_seconds=info["duration"])
            if info["duration"] <= args.before+args.after:
                row["reason"] = "Already short"
            elif info["fps"] < 50:
                row["reason"] = "Capture timing unverified, possible slow export"
            else:
                result, _ = analyze(path, worker, audit=audit)
                video = result["video"]
                pts = video["pts"]
                if len(pts) != count:
                    raise ValueError("Source count mismatch")
                row.update(detection=result["status"], warnings=result["warnings"],
                           confidence=result.get("ball", {}).get("confidence"),
                           departures=audit.get("departures", []))
                if "onset" in result:
                    row.update(kick=result["onset"]["frame"], kick_seconds=result["onset"]["seconds"])
                    bounds = boundaries(result, audit, args.before, args.after)
                    if bounds:
                        first, stop, payload = call("packet_plan", path, pts, *bounds)
                        proposed = first, stop
                        unit = Fraction(video["time_base"])
                        duration = (float(pts[stop]*unit) if stop < count else info["duration"])
                        duration -= float(pts[first]*unit)
                        row.update(proposed_first=first, proposed_stop=stop,
                                   proposed_seconds=duration, video_payload_bytes=payload)
                if result["status"] != "confirmed":
                    row["reason"] = result["reason"] or ", ".join(result["warnings"])
                elif audit["ambiguity"]:
                    row["reason"] = ", ".join(audit["ambiguity"])
                elif not proposed:
                    row["reason"] = "Insufficient pre/post coverage"
                elif proposed == (0, count):
                    row["reason"] = "No safe reduction after activity and keyframe guards"
                elif args.preview:
                    row.update(status="preview", estimated_saving_pct=round(
                        100*(1-duration/info["duration"]), 2))
                else:
                    row["verification"] = "failed"
                    row["aac_packets"] = call("copy_packets", path, candidate, pts, first, stop)
                    replay, _ = analyze(candidate, worker)
                    verify_timeline(result, replay, first, stop)
                    row["replay_status"] = replay["status"]
                    if "onset" in replay:
                        index = replay["onset"]["frame"]
                        row.update(trim_kick=index, mapped_kick=index+first)
                    if replay["status"] != "confirmed" or row.get("mapped_kick") != row["kick"]:
                        raise ValueError("Trim replay changed prediction or confidence status")
                    if digest(path) != original:
                        raise ValueError("Original changed during preparation")
                    dest = folder/"native"/path.name
                    candidate.rename(dest)
                    size = dest.stat().st_size
                    row.update(status="trimmed", verification="passed", generated_bytes=size,
                               retained_frames=stop-first, retained_seconds=duration,
                               saving_pct=round(100*(1-size/row["original_bytes"]), 2),
                               first_source_frame=first, source_pts_offset=pts[first],
                               time_base=str(unit), output_sha256=digest(dest))
                    if args.playback:
                        try:
                            slow = slow_window(row, result, args)
                            review = Path(temp)/"review.MOV"
                            call("copy_packets", path, review, pts, first, stop, slow)
                            call("verify_review", review, pts[first:stop], video["time_base"], slow)
                            review.rename(folder/"playback"/path.name)
                            row["playback_bytes"] = (folder/"playback"/path.name).stat().st_size
                            row["playback_speed"] = float(slow[-1])
                        except (ValueError, OSError) as exc:
                            row["playback_error"] = str(exc)
        except (ValueError, OSError, IndexError, EOFError) as exc:
            row.update(reason=str(exc), verification="failed")
    row["source_unchanged"] = digest(path) == original
    if not row["source_unchanged"]:
        raise RuntimeError(f"Source changed: {path}")
    selected = proposed if row["status"] in ("trimmed", "preview") else (0, count)
    labels = preview_indices(result, count, selected, proposed)
    try:
        frames = call("previews", path, sorted(set(labels.values()))) if labels else {}
    except (ValueError, OSError) as exc:
        frames = {}
        row["preview_error"] = str(exc)
    row["elapsed_seconds"] = round(perf_counter()-start, 3)
    row["previews"] = labels
    return row, contact(row, labels, frames)


def slow_window(row, result, args):
    unit = Fraction(result["video"]["time_base"])
    pivot = result["onset"]["pts"]-row["source_pts_offset"]
    speed = args.speed or Fraction(1, min((2, 4, 8), key=lambda n: abs(row["fps"]-30*n)))
    return (max(0, pivot-round(args.slow_before/unit)), pivot+round(args.slow_after/unit), speed)


def preview_indices(result, count, selected, proposed):
    if count <= 0:
        return {}
    if "onset" not in result:
        return {f"Sample {j+1}": int(i) for j, i in enumerate(np.linspace(0, count-1, 6))}
    pts = result["video"]["pts"]
    kick = result["onset"]["frame"]
    base = Fraction(result["video"]["time_base"])
    labels = {}
    if proposed and proposed[0]:
        labels["Outside left"] = proposed[0]-1
    labels["First"] = selected[0]
    for delta in (-3, -1, 0, 1):
        t = pts[kick]+delta/base
        if pts[0] <= t <= pts[-1]:
            i = bisect_left(pts, t)
            if i and t-pts[i-1] < pts[i]-t:
                i -= 1
            labels[f"{delta:+} s" if delta else "Displacement"] = i
    labels["Last"] = selected[1]-1
    if proposed and proposed[1] < count:
        labels["Outside right"] = proposed[1]
    return labels


def contact(row, labels, frames):
    import cv2

    sheet = np.full((940, 2560, 3), 22, "u1")
    header = [
        f"{row['recording']}   {row['status'].upper()}   {row.get('fps',0):.2f} fps   "
        f"displacement {row.get('kick','-')}   {row.get('detection','-')}   "
        f"location score {row.get('confidence') or 0:.3f}   verification {row['verification']}",
        f"Proposed [{row.get('proposed_first','-')}, {row.get('proposed_stop','-')})   "
        f"{row.get('duration',0):.3f} s to {row.get('retained_seconds',0):.3f} s   "
        f"saving {row['saving_pct']:.1f}%   {row.get('reason','')}",
        "Human review pending     Outside = adjacent to proposal     " + row.get("preview_error", ""),
    ]
    for j, text in enumerate(header):
        cv2.putText(sheet, text[:155], (12, 34+j*40), 0, .83, (230, 232, 234), 2, cv2.LINE_AA)
    for j, (label, index) in enumerate(labels.items()):
        if index not in frames:
            continue
        seconds, rotation, image = frames[index]
        image = np.rot90(image, round(rotation/90))
        h, w = image.shape[:2]
        scale = min(638/w, 358/h)
        image = cv2.resize(image, (round(w*scale), round(h*scale)))
        h, w = image.shape[:2]
        x, y = j%4*640, 120+j//4*410
        left = x+(640-w)//2
        sheet[y:y+h, left:left+w] = image
        cv2.putText(sheet, f"{label}   #{index}   {seconds:.5f} s", (x+8,y+390),
                    0, .86, (50, 210, 255) if label.startswith("Outside") else (245,)*3,
                    2, cv2.LINE_AA)
    return sheet


def positive(text):
    value = Fraction(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("Expected positive duration or speed")
    return value


def main():
    import cv2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, default=Path("outputs/prepared"))
    parser.add_argument("--before", type=positive, default=Fraction(5))
    parser.add_argument("--after", type=positive, default=Fraction(3))
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--playback", action="store_true", help="Silent retimed review copies")
    parser.add_argument("--speed", type=positive)
    parser.add_argument("--slow-before", type=positive, default=Fraction(1, 2))
    parser.add_argument("--slow-after", type=positive, default=Fraction(1, 2))
    args = parser.parse_args()
    if args.speed and args.speed > 1:
        parser.error("Slow speed must be <= 1")
    paths = sorted(args.source.iterdir()) if args.source.is_dir() else [args.source]
    paths = [p for p in paths if p.is_file() and p.suffix.lower() == ".mov"]
    if not paths:
        parser.error("Supply a MOV file or directory of MOV files")
    args.output.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix="preview-" if args.preview else "run-", dir=args.output))
    for name in ("native", "playback", "diagnostics"):
        (folder/name).mkdir()
    print(folder, flush=True)
    cv2.setNumThreads(1)
    rows, sheets = [], []
    start = perf_counter()
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as worker:
        for path in paths:
            row, sheet = prepare_one(path, folder, worker, args)
            target = folder/"diagnostics"/(path.name+".jpg")
            if not cv2.imwrite(str(target), sheet):
                raise OSError(target)
            sheets.append(cv2.resize(sheet, (1280, 470), interpolation=cv2.INTER_AREA))
            rows.append(row)
            (folder/"report.json").write_text(json.dumps(rows, indent=2)+"\n")
            print(path.name, row["status"], row["reason"], row["elapsed_seconds"], flush=True)
    if not cv2.imwrite(str(folder/"review.jpg"), np.vstack(sheets)):
        raise OSError("Cannot write review sheet")
    with (folder/"report.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} recordings in {perf_counter()-start:.2f}s")
    return int(any(r["verification"] == "failed" or "playback_error" in r for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
