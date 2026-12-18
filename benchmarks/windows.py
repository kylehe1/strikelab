"""Session 01 window experiment. No change to the production preparation defaults."""

import argparse
import csv
from bisect import bisect_left, bisect_right
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
import json
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

from strikelab.pipeline import analyze
from strikelab.prepare import boundaries, digest, media_call, positive, verify_timeline

ORIGINALS = Path("footage/session-01/originals")
WINDOWS = {"A": (5, 3), "B": (4, 2), "C": (3, Fraction(3, 2))}


def interval(result, before, after):
    pts = result["video"]["pts"]
    base = Fraction(result["video"]["time_base"])
    origin = result["onset"]["pts"]
    left = bisect_right(pts, origin-before/base)-1
    right = bisect_left(pts, origin+after/base)
    if left < 0 or right >= len(pts):
        return None
    return left, right


def guarded(result, audit, window, pad):
    """Treat activity as a review signal. Never infer a safe direction from a silhouette."""
    bounds = interval(result, *window)
    if bounds is None:
        return None
    pts = result["video"]["pts"]
    base = Fraction(result["video"]["time_base"])
    samples = audit["samples"]

    def active(i):
        return any(flag and pts[a] <= pts[i]+Fraction(2, 5)/base
                   and pts[b] >= pts[i]-Fraction(2, 5)/base
                   for flag, a, b in zip(audit["active"], samples, samples[1:]))

    start, end = bounds
    lead = pad if active(start) else 0
    tail = pad if active(end) else 0
    return interval(result, window[0]+lead, window[1]+tail)


def eligible(result, audit, previous):
    if result["status"] != "confirmed":
        return ", ".join(result["warnings"]) or result["reason"]
    if audit["ambiguity"] or len(audit["departures"]) != 1:
        return "Ambiguous placement or departure"
    if previous["verification"] != "passed" or previous["status"] != "trimmed":
        return previous["reason"] or "Previous guard retained source"
    return ""


def plan(path, previous, result, audit, strategy, window, pad, worker):
    video = result["video"]
    pts = video["pts"]
    base = Fraction(video["time_base"])
    if "onset" not in result:
        return dict(recording=path.name, strategy=strategy, reason="Missing displacement")
    raw = interval(result, *window)
    bounds = (boundaries(result, audit, *window) if strategy == "A"
              else guarded(result, audit, window, pad))
    row = dict(recording=path.name, strategy=strategy, target_s=float(sum(window)),
               reason=eligible(result, audit, previous), source_s=previous["duration"],
               source_bytes=previous["original_bytes"], source_frames=len(pts),
               kick=result["onset"]["frame"], kick_s=result["onset"]["seconds"],
               confidence=result["ball"]["confidence"], detection=result["status"])
    if not raw or not bounds:
        row["reason"] = "Insufficient source coverage"
        return row
    first, stop, payload = worker.submit(media_call, "packet_plan", path, pts, *bounds).result()

    def time(i):
        return float(pts[i]*base) if i < len(pts) else previous["duration"]

    guarded_s = time(bounds[1]+1)-time(bounds[0])
    raw_s = time(raw[1]+1)-time(raw[0])
    duration = time(stop)-time(first)
    row.update(raw_first=raw[0], raw_last=raw[1], raw_s=raw_s,
               guard_s=guarded_s-raw_s, pre_pad=time(raw[0])-time(bounds[0]),
               post_pad=time(bounds[1]+1)-time(raw[1]+1), keyframe_s=duration-guarded_s,
               first=first, stop=stop, start_s=time(first), end_s=time(stop),
               seconds=duration, frames=stop-first, payload_bytes=payload,
               estimated_bytes=round(payload+duration*16000))
    if (first, stop) == (0, len(pts)) and not row["reason"]:
        row["reason"] = "No reduction"
    if strategy == "A":
        if (first, stop) != (previous["proposed_first"], previous["proposed_stop"]):
            raise ValueError("Baseline boundaries changed")
        row["verified_bytes"] = previous["generated_bytes"]
    return row


def collect(previous, worker):
    path = ORIGINALS/previous["recording"]
    if digest(path) != previous["source_sha256"]:
        raise ValueError(f"Source hash mismatch: {path}")
    audit = {}
    result, _ = analyze(path, worker, audit=audit)
    return result, audit


def validate(previous, path, result, audit):
    old = json.loads((Path("outputs/analysis")/(path.name+".json")).read_text())
    old.pop("duration_seconds")
    if (old != result or previous["departures"] != audit.get("departures", [])
            or previous["count"] != len(result["video"]["pts"])
            or previous.get("kick") != result.get("onset", {}).get("frame")):
        raise ValueError(f"Regression: {path}")


def trial(path, row, result, dest, worker):
    """Keep the first passing trial. Subsequent comparisons use temporary space."""
    video = result["video"]
    first, stop = row["first"], row["stop"]
    with TemporaryDirectory(dir=dest.parent) as temp:
        candidate = Path(temp)/path.name
        try:
            worker.submit(media_call, "copy_packets", path, candidate, video["pts"],
                          first, stop).result()
            replay, _ = analyze(candidate, worker)
            verify_timeline(result, replay, first, stop)
            row["replay"] = replay["status"]
            row["replay_warnings"] = ", ".join(replay["warnings"])
            row["replay_confidence"] = replay.get("ball", {}).get("confidence")
            if "onset" in replay:
                row["mapped_frame"] = replay["onset"]["frame"]+first
            if replay["status"] != "confirmed" or row.get("mapped_frame") != row["kick"]:
                raise ValueError("Replay changed confidence or displacement")
            row["output_sha256"] = digest(candidate)
            row["verified_bytes"] = candidate.stat().st_size
            if not dest.exists():
                candidate.rename(dest)
                row["kept"] = True
        except (ValueError, OSError, EOFError, IndexError) as exc:
            row["reason"] = str(exc)


def run(folder, baseline, windows, padding, review, worker):
    target = folder/("verified" if review is not None else "estimates")
    if any(target.with_suffix(ext).exists() for ext in (".csv", ".json")):
        raise FileExistsError(target)
    estimates = None
    if review is not None:
        estimates = json.loads((folder/"estimates.json").read_text())
    rows = []
    source = folder/"source"
    source.mkdir(exist_ok=True)
    native = folder/"native"
    native.mkdir(exist_ok=True)
    for previous in json.loads(baseline.read_text()):
        name = previous["recording"]
        if Path(name).name != name or not name.endswith(".MOV"):
            raise ValueError("Expected an original MOV filename")
        path = ORIGINALS/name
        cache = source/(name+".json")
        if cache.exists():
            result, audit = json.loads(cache.read_text())
        else:
            result, audit = collect(previous, worker)
            cache.write_text(json.dumps([result, audit]))
        if digest(path) != previous["source_sha256"] or result["recording"] != name:
            raise ValueError(f"Unverified source: {name}")
        validate(previous, path, result, audit)
        plans = {s: plan(path, previous, result, audit, s, window, padding, worker)
                 for s, window in windows.items()}
        if review is not None:
            if estimates[len(rows):len(rows)+len(plans)] != list(plans.values()):
                raise ValueError("Reviewed estimates differ, start a new experiment")
            dest = native/name
            if dest.exists():
                raise FileExistsError(dest)
            for s in sorted(("C", "B"), key=lambda s: plans[s].get("frames", 0)):
                row = plans[s]
                if not row["reason"] and review.get(name) != "safe":
                    row["reason"] = "Coverage unresolved"
                if not row["reason"]:
                    trial(path, row, result, dest, worker)
        if digest(path) != previous["source_sha256"]:
            raise ValueError(f"Source changed: {name}")
        rows.extend(plans.values())
        print(name, [(s, r.get("verified_bytes"), r["reason"]) for s, r in plans.items()],
              flush=True)
    with target.with_suffix(".csv").open("x", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)
    with target.with_suffix(".json").open("x") as file:
        json.dump(rows, file, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--before", type=positive, default=WINDOWS["C"][0], help="C lead seconds")
    parser.add_argument("--after", type=positive, default=WINDOWS["C"][1], help="C tail seconds")
    parser.add_argument("--padding", type=positive, default=Fraction(1, 4))
    parser.add_argument("--review", type=Path, help="Visual screening decisions for provisional trials")
    args = parser.parse_args()
    windows = dict(WINDOWS, C=(args.before, args.after))
    if not args.folder.resolve().is_relative_to(Path("outputs").resolve()):
        parser.error("Choose a fresh experiment folder under outputs/")
    args.folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
        run(args.folder, args.baseline, windows, args.padding,
            json.loads(args.review.read_text()) if args.review else None, pool)
