"""Offline two-pass analysis. Only the decoder worker imports PyAV."""

from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .movement import Region, detect, sample, tiles


def decode(path):
    from av import FFmpegError
    from .video import decode as read_frames

    try:
        yield from read_frames(path)
    except FFmpegError as exc:
        raise ValueError(f"Video decode failed: {exc}") from None


def survey(path, cache):
    """Keep every source PTS and spool only 5 Hz grayscale frames to disk."""
    pts, indices = [], []
    with cache.open("wb") as stream:
        for f in decode(path):
            size = (f.image.height, f.image.width)
            if not pts:
                base, shape, due = f.time_base, size, f.timestamp
            if size != shape or base != f.time_base:
                raise ValueError("Dimensions or time base changed during decode")
            pts.append(f.pts)
            if f.timestamp >= due:
                f.image.to_ndarray(format="gray").tofile(stream)
                indices.append(f.index)
                while due <= f.timestamp:
                    due += Fraction(1, 5)
    if len(pts) < 2:
        raise ValueError("Fewer than two timestamped video frames")
    # Sending an AVRational through the process pool imports PyAV in the OpenCV process.
    return shape, Fraction(base.numerator, base.denominator), pts, indices


def measure(path, regions, base, pts):
    """Decode in presentation order once for all requested region sizes."""
    crops = [[] for _ in regions]
    for f in decode(path):
        if f.index >= len(pts) or (f.pts, f.time_base) != (pts[f.index], base):
            raise ValueError("Source timeline changed between passes")
        for region, values in zip(regions, crops):
            values.append(sample(f.image, region))
    if len(crops[0]) != len(pts):
        raise ValueError("Source frame count changed between passes")
    times = np.array([float(p*base) for p in pts])
    results = []
    for values in crops:
        array = np.stack(values)
        departures = []
        for event in detect(times, array):
            stationary = last_stationary(array, event)
            images = [(i, array[i].copy()) for i in (stationary, event.onset, event.onset+1)]
            departures.append((event, images))
        results.append(departures)
    return results


def region_for(ball, ratio=.625):
    return Region(round(ball.x), round(ball.y), round(ratio*ball.radius))


def last_stationary(crops, event):
    """Extend Step 3's stable window only while most tiles still match."""
    blocks = tiles(crops[event.stable_start:event.onset])
    count = event.stable_end-event.stable_start+1
    reference = np.median(blocks[:count], axis=0)
    change = np.abs(blocks[count:]-reference).mean(axis=2)
    lost = np.flatnonzero((change > 12).sum(axis=1) >= 5)
    return event.stable_end + int(lost[0]) if lost.size else event.onset-1


def compatible(events, first, last, pts, base):
    # Require overlap with the selected placement, allowing two obscured 5 Hz samples.
    return [(e, images) for e, images in events if e.stable_end >= first and
               abs((pts[e.onset]-pts[last])*base) <= Fraction(3, 5)]


def analyze(path, worker, *, audit=None):
    from .ball import locate

    result = dict(recording=path.name, status="miss", reason=None, warnings=[])
    with TemporaryDirectory() as temp:
        cache = Path(temp) / "survey.gray"
        shape, base, pts, indices = worker.submit(survey, path, cache).result()
        frames = np.memmap(cache, mode="r", dtype="u1", shape=(len(indices), *shape))
        result["video"] = dict(width=shape[1], height=shape[0], frames=len(pts),
                               time_base=str(base), pts=pts,
                               mean_fps=float((len(pts)-1)/((pts[-1]-pts[0])*base)))
        balls = locate(frames)
        if audit is not None:
            import cv2
            small = np.stack([cv2.resize(f, (160, 90), interpolation=cv2.INTER_AREA)
                              for f in frames]).astype(np.float32)
            changes = np.diff(small, axis=0)
            changes -= np.median(changes, axis=(1, 2), keepdims=True)
            audit["samples"] = indices
            audit["active"] = ((np.abs(changes) > 20).sum(axis=(1, 2)) >= 25).tolist()
        del frames

    def stamp(index):
        return dict(frame=index, pts=pts[index], seconds=float(pts[index]*base))

    if not balls:
        result["reason"] = "No persistent departing ball found at 5 Hz"
        return result, []
    ball = balls[0]
    region = region_for(ball)
    first, last = indices[ball.first], indices[ball.last]
    second = balls[1].confidence if len(balls) > 1 else 0
    result["ball"] = dict(x=ball.x, y=ball.y, radius=ball.radius,
                          confidence=ball.confidence, support=ball.support,
                          first=stamp(first), last=stamp(last), candidates=len(balls),
                          runner_up=second, region=asdict(region))
    warnings = result["warnings"]
    if ball.confidence < .5:
        warnings.append("Low localization score")
    if second >= .8*ball.confidence:
        warnings.append("Competing stationary locations")
    if min(region.x, region.y, shape[1]-region.x, shape[0]-region.y) < 3*region.half:
        result["reason"] = "Insufficient image margin around ball"
        return result, []
    regions = [region]
    if audit is not None:
        # Audit other placements without changing the preferred region or prediction.
        audit["ambiguity"] = []
        for other in balls[1:]:
            if other.confidence >= .5*ball.confidence:
                audit["ambiguity"].append("Competing placement")
            candidate = region_for(other)
            margin = min(candidate.x, candidate.y, shape[1]-candidate.x, shape[0]-candidate.y)
            if margin >= 3*candidate.half and candidate not in regions:
                if len(regions) >= 5:
                    audit["ambiguity"].append("Too many placements to disambiguate")
                    break
                regions.append(candidate)
    events, *others = worker.submit(measure, path, regions, base, pts).result()
    if audit is not None:
        audit["departures"] = [e.onset for group in [events, *others] for e, _ in group]
        if len(audit["departures"]) > 1:
            audit["ambiguity"].append("Multiple plausible departures")
    matches = compatible(events, first, last, pts, base)
    if not matches:
        result["reason"] = ("No departure near selected placement" if events else
                            "No supported departure after a stable interval")
        return result, []
    if len(matches) > 1:
        warnings.append("Multiple compatible departures")
    event, images = matches[-1]
    if event.evidence == "uncertain":
        warnings.append("No consistent patch translation")
    stationary = images[0][0]
    result.update(status="uncertain" if warnings else "confirmed",
                  evidence=event.evidence, stable_start=stamp(event.stable_start),
                  stable_end=stamp(event.stable_end), last_stationary=stamp(stationary),
                  onset=stamp(event.onset), confirmation=stamp(event.confirmation))
    return result, images
