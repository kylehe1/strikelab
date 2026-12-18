"""Screen model outputs separately from any human accuracy assessment."""

import csv
from fractions import Fraction
import json

import numpy as np


JOINTS = {i: side+"_"+joint for start, joint in zip(
    (11, 13, 15, 23, 25, 27, 29, 31),
    ("shoulder", "elbow", "wrist", "hip", "knee", "ankle", "heel", "forefoot"))
    for i, side in enumerate(("left", "right"), start)}
MODES = ("IMAGE", "VIDEO")


def eligible(data):
    # Availability screen only. A visible score is not an independent label.
    points = data["image"]
    return (np.isfinite(points).all(axis=2) & ~data["outside"] &
            (points[:, :, 3:] >= .5).all(axis=2))


def gap(mask, pts, base):
    """Longest consecutive missing run, measured to next frame or final observed PTS."""
    edges = np.diff(np.r_[0, ~np.asarray(mask, bool), 0])
    spans = zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))
    a, b = max(spans, key=lambda s: s[1]-s[0], default=(0, 0))
    return int(b-a), float((pts[min(b, len(pts)-1)]-pts[a])*base*1000)


def read_run(path, pts, base):
    config = json.loads((path/"config.json").read_text())
    with np.load(path/"observations.npz") as raw:
        data = dict(raw)
    if (Fraction(config["time_base"]) != base or config["errors"]
            or config["mode"] != path.name.split("-")[0]
            or not np.array_equal(data["index"], np.arange(len(pts)))
            or not np.array_equal(data["pts"], pts)
            or not np.array_equal(data["ms"], [round(t*base*1000) for t in pts])
            or data["image"].shape != (len(pts), 33, 5)
            or not np.array_equal(data["image"][:, :, :2]*[1920, 1080],
                                  data["xy"], equal_nan=True)):
        raise ValueError("Observation geometry or timeline mismatch")
    return data


def stats(data, pts, base, times, samples):
    ok = eligible(data)
    masks = {"any_pose": data["detected"], "body16": ok[:, list(JOINTS)].all(axis=1),
             "feet6": ok[:, 27:33].all(axis=1)}
    masks.update({name: ok[:, i] for i, name in JOINTS.items()})
    windows = {"all": np.arange(len(pts)),
               "critical": np.flatnonzero(np.abs(times) <= .25),
               "strike": np.flatnonzero(np.abs(times) <= .05)}
    for i, tags in samples.items():
        if tags[0] != "dense":
            windows[tags[0]] = [i]
    for phase, ids in windows.items():
        for joint, mask in masks.items():
            selected = mask[ids]
            # Include the next PTS for runs ending at a review window boundary.
            window_pts = np.asarray(pts)[ids[0]:ids[-1]+2]
            length, duration = gap(selected, window_pts, base)
            yield [phase, joint, len(ids), int(selected.sum()), int((~selected).sum()),
                   length, round(duration, 3)]


def inspect_mode(data, times):
    xy = data["xy"][:, 27:33]
    delta = np.linalg.norm(np.diff(xy, axis=0), axis=2)
    stance = (times[1:] >= -2) & (times[1:] < -1.75)
    good = eligible(data)[:, 27:33]
    stable = np.where((good[1:] & good[:-1])[stance], delta[stance], np.nan)
    # Flag when exchanging left and right would substantially reduce frame-to-frame travel.
    cross = np.linalg.norm(xy[1:, [1, 0, 3, 2, 5, 4]]-xy[:-1], axis=2)
    suspects = (delta.mean(axis=1) > 2*cross.mean(axis=1)) & (np.abs(times[1:]) <= .25)
    return dict(stance_step_px=[float(np.nanmedian(col)) if np.isfinite(col).any() else None
                               for col in stable.T],
                swap_candidates=(np.flatnonzero(suspects)+1).tolist(),
                critical_misses=np.flatnonzero((np.abs(times) <= .25) &
                                               ~data["detected"]).tolist(),
                missed=np.flatnonzero(~data["detected"]).tolist())


def evaluate(folder, out, pts, base, times, samples):
    results, screen = {}, {}
    with (out/"availability.csv").open("x", newline="") as file:
        writer = csv.writer(file)
        writer.writerow("mode phase joint frames available excluded gap_frames gap_ms".split())
        for mode in MODES:
            data = read_run(folder/mode, pts, base)
            results[mode] = data
            for row in stats(data, pts, base, times, samples):
                writer.writerow([mode, *row])
            screen[mode] = inspect_mode(data, times)
    (out/"screen.json").write_text(json.dumps(screen, indent=2))
    return results


def compare_runs(folder, pts, base):
    """Compare observations, excluding elapsed times and process metadata."""
    rows = {}
    for mode in MODES:
        first = read_run(folder/mode, pts, base)
        repeat = read_run(folder/(mode+"-repeat"), pts, base)
        equal = {k: np.array_equal(first[k], repeat[k], equal_nan=True)
                 for k in first if k != "timings"}
        rows[mode] = dict(equal=equal,
                          changed_detections=int(np.count_nonzero(first["detected"] != repeat["detected"])),
                          max_delta_px=float(np.nanmax(abs(first["xy"]-repeat["xy"]))))
    return rows
