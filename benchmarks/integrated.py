"""Score completed automatic results. Labels never enter the analysis process."""

import argparse
import csv
from fractions import Fraction
import json
from pathlib import Path
from statistics import mean
from types import SimpleNamespace

from strikelab.pipeline import compatible, measure, region_for

OUTPUT = Path("outputs")
DATA = Path(__file__).parent / "session-01"


def read(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def compare(folder, other, files):
    for filename in files:
        left, right = folder / filename, other / filename
        if left.suffix == ".json":
            a, b = json.loads(left.read_text()), json.loads(right.read_text())
            a.pop("duration_seconds")
            b.pop("duration_seconds")
            same = a == b
        else:
            same = left.read_bytes() == right.read_bytes()
        if not same:
            raise ValueError(f"Repeat mismatch: {filename}")


def sizes(result):
    """Rerun Step 3 with three region sizes centered on the automatic prediction."""
    video, ball = result["video"], result["ball"]
    base, pts = Fraction(video["time_base"]), video["pts"]
    ratios = [.5, .625, .75]
    regions = [region_for(SimpleNamespace(**ball), r) for r in ratios]
    path = Path("footage/session-01/originals") / result["recording"]
    for ratio, events in zip(ratios, measure(path, regions, base, pts)):
        matches = compatible(events, ball["first"]["frame"], ball["last"]["frame"], pts, base)
        if not matches:
            yield str(ratio), None, "miss"
            continue
        event = matches[-1][0]
        uncertain = (len(matches) > 1 or ball["confidence"] < .5 or
                     ball["runner_up"] >= .8*ball["confidence"] or event.evidence == "uncertain")
        yield str(ratio), event.onset, "uncertain" if uncertain else "confirmed"


def score(name, method, frame, status, video, reference):
    error = ms = None
    if frame is not None:
        error = frame-reference
    if frame is not None and video:
        pts = video["pts"]
        ms = round(float((pts[frame]-pts[reference])*Fraction(video["time_base"])*1000), 4)
    return dict(original=name, method=method, reference=reference, prediction=frame,
                status=status, error_frames=error, error_ms=ms)


def summary(rows):
    errors = [r["error_frames"] for r in rows if r["error_frames"] is not None]
    times = [abs(r["error_ms"]) for r in rows if r["error_ms"] is not None]
    return dict(total=len(rows), exact=errors.count(0),
                within_one=sum(abs(e) <= 1 for e in errors),
                within_two=sum(abs(e) <= 2 for e in errors),
                early=sum(e < -1 for e in errors), late=sum(e > 1 for e in errors),
                misses=len(rows)-len(errors),
                uncertain=sum(r["status"] == "uncertain" for r in rows),
                mae_ms=round(mean(times), 3) if times else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=OUTPUT / "analysis")
    parser.add_argument("--repeat", type=Path)
    parser.add_argument("--sizes", action="store_true")
    args = parser.parse_args()
    previous = {r["original"]: r for r in read(OUTPUT / "session-01-movement.csv")}
    baseline = {r["original"]: r for r in read(OUTPUT / "session-01-baseline.csv")
                if r["mode"] == "full"}
    refs = read(DATA / "references.csv")
    files = ["review.png"]
    rows = []
    for ref in refs:
        name = ref["original"]
        files.extend([name+".json", name+".png"])
        result = json.loads((args.folder / (name+".json")).read_text())
        if result["recording"] != name:
            raise ValueError(f"Mismatched recording: {name}")
        old = previous[name]
        predictions = [
            ("baseline", int(baseline[name]["prediction"]), "historical"),
            ("manual", int(old["onset"]) if old["onset"] else None, old["evidence"]),
            ("auto", result.get("onset", {}).get("frame"), result["status"]),
        ]
        if args.sizes:
            if "ball" in result:
                predictions.extend(sizes(result))
            else:
                predictions.extend((k, None, "miss") for k in ("0.5", "0.625", "0.75"))
        for method, frame, status in predictions:
            rows.append(score(name, method, frame, status, result.get("video", {}),
                              int(ref["mapped_visual"])))
    if args.repeat:
        compare(args.folder, args.repeat, files)
        print("All predictions, timestamps and images reproduced")
    for method in dict.fromkeys(r["method"] for r in rows):
        print(method, summary([r for r in rows if r["method"] == method]))
    for status in ("confirmed", "uncertain"):
        print(status, summary([r for r in rows if r["method"] == "auto" and r["status"] == status]))
    with (args.folder / "comparison.csv").open("w", newline="") as dest:
        writer = csv.DictWriter(dest, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
