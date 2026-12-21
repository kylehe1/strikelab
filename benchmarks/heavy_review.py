"""Score frozen Kick 04 passes offline. No model imports or inference."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

REVIEW = Path("outputs/pose/ankle-review")
PRIOR = REVIEW/"score-kyle-01"
BALL = 104


def read(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def verify(root, hashes):
    for name, sha in hashes.items():
        if hashlib.sha256((root/name).read_bytes()).hexdigest() != sha:
            raise ValueError(f"Input changed: {name}")


def measure(refs, radii, xy):
    # Rows are predicted sides, columns are fixed reference sides.
    errors = np.linalg.norm(xy[:, None] - refs, axis=2)
    nearest = ""
    row = {}
    for j, side in enumerate("LR"):
        x, y = xy[j]
        left, right = errors[j]
        valid = np.isfinite([x, y]).all()
        nearest += ("-" if not valid else "?" if abs(left-right) <= sum(radii)
                    else "L" if left < right else "R")
        status = ("missing" if not valid else "in" if 0 <= x < 1920 and 0 <= y < 1080
                  else "outside")
        row.update({side+"_status": status, side+"_x": x, side+"_y": y, side+"_u": radii[j]})
        for kind, value in (("original", errors[j, j]), ("exchanged", errors[1-j, j])):
            key = side+"_"+kind
            row[key] = value
            row[key+"_diameters"] = value/BALL
    separation = np.linalg.norm(refs[0]-refs[1])
    residual = errors.min(axis=1)
    for divisor, field in [(4, "pattern"), (5, "sensitivity")]:
        limit = separation/divisor
        row[field] = ("missing" if "-" in nearest else "unresolved" if "?" in nearest else
                      "misplaced" if residual.min() > limit else
                      "mixed" if nearest in ("LL", "RR") or residual.max() > limit else
                      "reversal" if nearest == "RL" else "same")
    return dict(nearest=nearest, **row)


def panels(image, refs, predictions, label):
    # Common crop for review only. Reference crosses and hollow predictions.
    x, y = int(label["crop_x"]), int(label["crop_y"])
    tiles = []
    for title, points in predictions.items():
        tile = image[y:y+640, x:x+960].copy()
        for j, color in enumerate([(255, 255, 0), (0, 160, 255)]):
            if points is not None:
                ref = tuple(np.rint(refs[j]-[x, y]).astype(int))
                cv2.drawMarker(tile, ref, (0, 0, 0), cv2.MARKER_CROSS, 25, 7)
                cv2.drawMarker(tile, ref, color, cv2.MARKER_CROSS, 25, 3)
                if np.isfinite(points[j]).all():
                    pos = tuple(np.rint(points[j]-[x, y]).astype(int))
                    cv2.circle(tile, pos, 17, (0, 0, 0), 8)
                    cv2.circle(tile, pos, 17, color, 4)
        cv2.rectangle(tile, (0, 0), (960, 48), (28, 28, 28), -1)
        cv2.putText(tile, label["frame"]+"   "+title, (16, 34),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (245, 245, 245), 2)
        tiles.append(tile)
    return cv2.resize(np.hstack(tiles), (1920, 320), interpolation=cv2.INTER_AREA)


def score(folder):
    frozen = json.loads((folder/"frozen.json").read_text())
    if set(frozen) != {"first.json", "repeat.json"}:
        raise ValueError("Incomplete freeze")
    verify(folder, frozen)
    run = json.loads((folder/"first.json").read_text())
    verify(REVIEW.parent, json.loads((PRIOR/"inputs.json").read_text()))
    labels = read(REVIEW/"ankles-Kyle-2026-12-19.csv")
    prior = {(r["frame"], r["mode"]): r for r in read(PRIOR/"metrics.csv")}
    full = {}
    for mode in ("IMAGE", "VIDEO"):
        with np.load(REVIEW.parent/f"pilot/04/{mode}/observations.npz") as z:
            full[mode] = z["image"], z["pts"]
    rows, sheets = [], []
    for raw, label, selection in zip(run["rows"], labels, read(REVIEW/"selection.csv"), strict=True):
        i = raw["index"]
        key = {k: label[k] for k in ("frame", "pts", "base")}
        if (list(key.values()) != [str(i), str(raw["pts"]), run["time_base"]]
                or selection["frame"] != str(i)):
            raise ValueError("Frame mismatch")
        refs = np.array([[float(label[s+"_"+axis]) for axis in "xy"] for s in ("left", "right")])
        radii = [float(label[s+"_uncertainty_px"]) for s in ("left", "right")]
        image = cv2.imread(str(REVIEW/f"packet/{i}.png"))
        if hashlib.sha256(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)).hexdigest() != raw["rgb_sha256"]:
            raise ValueError("Image changed")
        predictions = {"Source": None}
        for mode in ("IMAGE", "HEAVY", "VIDEO"):
            if mode == "HEAVY":
                points = np.array(raw["image"]) if raw["image"] else np.full((33, 5), np.nan)
            else:
                data, pts = full[mode]
                if pts[i] != raw["pts"]:
                    raise ValueError("Pilot PTS mismatch")
                points = data[i]
            ankles = points[27:29]
            xy = ankles[:, :2]*[1920, 1080]
            predictions[mode] = xy
            result = measure(refs, radii, xy)
            if mode != "HEAVY":
                old = prior[str(i), mode]
                for name in ("L_original", "R_original", "L_exchanged", "R_exchanged"):
                    if not np.isclose(result[name], float(old[name]), rtol=0, atol=1e-9):
                        raise ValueError("Baseline mismatch")
            for j, side in enumerate("LR"):
                result[side+"_visibility"], result[side+"_presence"] = ankles[j, 3:]
                result[side+"_gain"] = float(prior[str(i), "IMAGE"][side+"_original"])-result[side+"_original"]
            rows.append(dict(**key, group=selection["group"], mode=mode, **result))
        sheets.append(panels(image, refs, predictions, label))
    dest = folder/"review"
    dest.mkdir()
    with (dest/"metrics.csv").open("x", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for n in range(2):
        if not cv2.imwrite(str(dest/f"comparison-{n+1}.png"), np.vstack(sheets[n*5:n*5+5])):
            raise OSError("Overlay write failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    target = parser.parse_args().folder
    if target.resolve().parent != REVIEW.resolve():
        parser.error("Expected a frozen ankle review folder")
    score(target)
