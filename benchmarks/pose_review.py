"""Isolated visual review and blind reference preparation for Session 01."""

import argparse
import csv
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys

import cv2
import numpy as np

DATA = Path(__file__).parent/"session-01"
FEET = ["left_ankle", "right_ankle", "left_heel", "right_heel",
        "left_forefoot", "right_forefoot"]


def timeline(kick):
    with (DATA/"references.csv").open() as file:
        r = next(r for r in csv.DictReader(file) if int(r["kick"]) == kick)
    v = json.loads((Path("outputs/analysis")/(r["original"]+".json")).read_text())["video"]
    return int(r["mapped_visual"]), v["pts"], Fraction(v["time_base"])


def frames(kick, indices, pts, base):
    with subprocess.Popen([sys.executable, "-m", "benchmarks.pose_frames", str(kick)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        proc.stdin.write(json.dumps(sorted(indices)).encode())
        proc.stdin.close()
        for i in sorted(indices):
            index, stamp, unit = proc.stdout.readline().split()
            if (int(index), int(stamp), Fraction(unit.decode())) != (i, pts[i], base):
                raise ValueError("Source timeline mismatch")
            data = proc.stdout.read(1080*1920*3)
            bgr = np.frombuffer(data, np.uint8).reshape(1080, 1920, 3)[:, :, ::-1].copy()
            y = np.frombuffer(proc.stdout.read(1080*1920), np.uint8).reshape(1080, 1920)
            yield i, bgr, y
        if proc.wait():
            raise RuntimeError("Preview decode failed")


def save(path, image):
    if not cv2.imwrite(str(path), image):
        raise OSError(path)


def selection(kick, anchor, times):
    # Approximate visual phase samples, chosen on unmarked source montages.
    offsets = {
        4: [-480, -128, -20, -24, -8, 48, 168],
    }[kick]
    tags = ["stance", "approach", "backswing", "plant", "forward", "follow", "recovery"]
    chosen = {anchor+d: [tag] for d, tag in zip(offsets, tags)}
    for d in range(-2, 3):
        chosen[anchor+d] = [f"onset{d:+d}"]
    if kick == 4:
        for i, t in enumerate(times):
            if abs(t) <= Fraction(1, 20):
                chosen.setdefault(i, []).append("dense")
    return chosen


def blind(kick, folder):
    k, pts, base = timeline(kick)
    times = [(p-pts[k])*base for p in pts]
    chosen = selection(kick, k, times)
    folder.mkdir(parents=True)
    (folder/"README.md").write_text((DATA.parent/"pose-labels.md").read_text())
    rows, contact = [], []
    for i, image, y in frames(kick, chosen, pts, base):
        tag = chosen[i][0]
        x = {"stance": 0, "approach": 200, "follow": 960, "recovery": 960}.get(tag, 620)
        top = 320
        crop = image[top:top+640, x:x+960]
        save(folder/f"{i}.png", image)
        save(folder/f"{i}-feet.png", cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
        for joint in FEET:
            rows.append([i, pts[i], str(base), float(times[i]*1000), "+".join(chosen[i]),
                         x, top, 2, joint] + [""]*8)
        if tag != "dense":
            small = cv2.resize(image, (384, 216), interpolation=cv2.INTER_AREA)
            contact.append(small)
        if i == k:
            pair = np.hstack([cv2.cvtColor(y, cv2.COLOR_GRAY2BGR), image])
            save(folder/"conversion.png", cv2.resize(pair, (1280, 360), interpolation=cv2.INTER_AREA))
    save(folder/"samples.png", np.vstack([np.hstack(contact[j:j+3]) for j in range(0, 12, 3)]))
    with (folder/"template.csv").open("x", newline="") as file:
        writer = csv.writer(file)
        writer.writerow("frame pts base delta_ms tags crop_x crop_y zoom point role visibility blur ambiguous x y uncertainty_px reviewer".split())
        writer.writerows(rows)
    (folder/"selection.json").write_text(json.dumps(chosen, indent=2))


def marked(image, data, i):
    out = image.copy()
    colors = [(255, 235, 0), (0, 120, 255)]
    if data["detected"][i]:
        points = np.rint(data["xy"][i]).astype(int)
        for side, color in enumerate(colors):
            for chain in ([15, 13, 11, 23, 25, 27, 29, 31, 27], [11, 12], [23, 24]):
                if len(chain) == 2 and side:
                    continue
                path = points[np.array(chain)+side]
                cv2.polylines(out, [path], False, (20, 20, 20), 6, cv2.LINE_AA)
                cv2.polylines(out, [path], False, color, 3, cv2.LINE_AA)
            for j in range(11+side, 33, 2):
                if j in range(17, 23):
                    continue
                confident = min(data["image"][i, j, 3:]) >= .5
                cv2.circle(out, points[j], 7, (15, 15, 15), -1)
                cv2.circle(out, points[j], 5, color, -1 if confident else 2)
    return out


def panel(images, i, dt, width):
    labels = ["Source", "IMAGE", "VIDEO"]
    tiles = []
    for label, image in zip(labels, images):
        small = cv2.resize(image, (width, round(width*image.shape[0]/image.shape[1])),
                           interpolation=cv2.INTER_AREA)
        title = np.full((24, width, 3), 24, np.uint8)
        cv2.putText(title, f"{label}  #{i}  {dt*1000:+.1f} ms", (6, 17),
                    cv2.FONT_HERSHEY_SIMPLEX, min(.55, width/600), (250, 250, 250), 1, cv2.LINE_AA)
        tiles.append(np.vstack([title, small]))
    return np.hstack(tiles)


def playback(times):
    # Source times stay untouched. Render 20 Hz, slowing to 1/4 inside +/-250 ms.
    t = np.clip(times, -.25, .25)
    clock = times + 3*t
    return [int(np.argmin(abs(clock-u))) for u in np.arange(-2.75, 2.01, .05)]


def render(kick, folder, out):
    from .pose_evaluation import evaluate

    k, pts, base = timeline(kick)
    times = np.array([float((p-pts[k])*base) for p in pts])
    samples = {int(i): tags for i, tags in
               json.loads((folder/"blind/selection.json").read_text()).items()}
    out.mkdir()
    results = evaluate(folder, out, pts, base, times, samples)
    stills = {i for i, tags in samples.items() if tags[0] != "dense"}
    sequence = playback(times)
    critical = set(np.flatnonzero(abs(times) <= .25).tolist())
    motion, body, feet, page = [], [], [], []
    for i, image, _ in frames(kick, critical | stills | set(sequence), pts, base):
        images = [image, *(marked(image, data, i) for data in results.values())]
        if i in stills:
            clean = cv2.imread(str(folder/f"blind/{i}.png"))
            if not np.array_equal(clean, image):
                raise ValueError("Reference mismatch")
            body.append(panel(images, i, times[i], 512))
            with (folder/"blind/template.csv").open() as file:
                row = next(r for r in csv.DictReader(file) if int(r["frame"]) == i)
            x, y = int(row["crop_x"]), int(row["crop_y"])
            feet.append(panel([a[y:y+640, x:x+960] for a in images], i, times[i], 720))
        if i in critical:
            page.append(panel([a[320:960, 560:1840] for a in images], i, times[i], 480))
            if len(page) == 12 or i == max(critical):
                save(out/f"critical-through-{i}.jpg", np.vstack(page))
                page.clear()
        if i in sequence:
            motion.append(panel(images, i, times[i], 320))
    save(out/"body.jpg", np.vstack(body))
    save(out/"feet.jpg", np.vstack(feet))
    if len(motion) != len(sequence):
        raise ValueError("Motion frame mismatch")
    anim = cv2.Animation()
    anim.frames = motion
    anim.durations = [50]*len(motion)
    ok, buf = cv2.imencodeanimation(".png", anim, [cv2.IMWRITE_PNG_COMPRESSION, 2])
    valid, decoded = cv2.imdecodeanimation(buf)
    if not (ok and valid and list(decoded.durations) == list(anim.durations)
            and len(decoded.frames) == len(motion)
            and all(np.array_equal(a, b[:, :, :3]) for a, b in zip(motion, decoded.frames))):
        raise ValueError("Motion verification failed")
    (out/"motion.apng").write_bytes(buf.tobytes())
    (out/"motion.json").write_text(json.dumps(dict(indices=sequence, pts=[pts[i] for i in sequence],
                                                    base=str(base), duration_ms=50)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kick", type=int, choices=[4])
    parser.add_argument("folder", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--render", action="store_true")
    action.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    if not args.folder.resolve().is_relative_to(Path("outputs/pose").resolve()):
        parser.error("Choose an experiment under outputs/pose/")
    if args.compare:
        from .pose_evaluation import compare_runs
        _, pts, base = timeline(args.kick)
        repeats = compare_runs(args.folder, pts, base)
        with (args.folder/"repeat.json").open("x") as file:
            json.dump(repeats, file, indent=2)
    elif args.render:
        render(args.kick, args.folder, args.folder/"review")
    else:
        blind(args.kick, args.folder/"blind")
