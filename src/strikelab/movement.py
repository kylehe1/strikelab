"""Offline departure detection at a supplied location. No event labels."""

from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


@dataclass(frozen=True)
class Region:
    """Center and half-width in original pixels."""

    x: int
    y: int
    half: int


@dataclass(frozen=True)
class Event:
    stable_start: int
    stable_end: int
    onset: int
    confirmation: int
    evidence: str


def sample(image, region):
    """Normalize a six-half-width neighborhood, preserving native coordinates."""
    offsets = np.rint(np.arange(-48, 48) * region.half / 16).astype(int)
    x, y = region.x + offsets, region.y + offsets
    if (region.half <= 0 or min(x[0], y[0]) < 0 or
            x[-1] >= image.width or y[-1] >= image.height):
        raise ValueError("Region needs a three-half-width margin")
    # Read luma directly, respecting row padding and the iPhone's bit depth.
    if image.format.name in ("yuv420p", "yuv420p10le"):
        plane = image.planes[0]
        ten = image.format.name == "yuv420p10le"
        rows = np.frombuffer(plane, "<u2" if ten else "u1").reshape(image.height, -1)
        return (rows[y[:, None], x] >> (2 if ten else 0)).astype("u1")
    return image.to_ndarray(format="gray")[y[:, None], x]


def tiles(crops):
    """Nine locally brightness-centered tiles around the supplied point."""
    core = crops[:, 24:72:2, 24:72:2].astype(np.float32)
    blocks = core.reshape(len(core), 3, 8, 3, 8).transpose(0, 1, 3, 2, 4)
    blocks = blocks.reshape(len(core), 9, 64)
    return blocks - blocks.mean(axis=2, keepdims=True)


def patch_shift(before, after, y, x, radius):
    """Find best translation by mean-centered absolute difference."""
    patch = before[y-10:y+10:2, x-10:x+10:2].astype(np.float32)
    edge = 10 + radius
    top, left = max(0, y-edge), max(0, x-edge)
    area = after[top:y+edge, left:x+edge]
    windows = sliding_window_view(area, (20, 20))[:, :, ::2, ::2]
    delta = windows - patch
    error = np.abs(delta - delta.mean((2, 3), keepdims=True)).mean((2, 3))
    row, col = np.unravel_index(error.argmin(), error.shape)
    best = error[row, col]
    if best >= 0.65 * patch.std() or error[y-10-top, x-10-left] - best <= 5:
        return None
    return np.array([col + left + 10 - x, row + top + 10 - y])


def motion(before, after):
    # Reject a shared shift of the surrounding scene.
    corners = [patch_shift(before, after, y, x, 8)
               for y in (18, 78) for x in (18, 78)]
    if consensus(corners, 3) is not None:
        return "camera"
    # Prefer nearby matches. Fast kicks can cross the whole search area.
    for radius in (22, 48):
        shifts = [patch_shift(before, after, y, x, radius)
                  for y in (32, 48, 64) for x in (32, 48, 64)]
        shift = consensus(shifts, 2)
        if shift is not None:
            break
    if shift is None:
        return "uncertain"
    if np.linalg.norm(shift) < 3:
        return "jitter"
    return "translation"


def consensus(shifts, minimum):
    valid = np.array([s for s in shifts if s is not None])
    if len(valid) < minimum:
        return None
    neighbors = np.linalg.norm(valid[:, None] - valid, axis=2) <= 2
    group = neighbors[neighbors.sum(axis=1).argmax()]
    return np.median(valid[group], axis=0) if group.sum() >= minimum else None


def detect(times, crops):
    """Return supported departures in time order, retaining earlier placements."""
    if len(times) != len(crops):
        raise ValueError("Every crop needs its source timestamp")
    if len(times) < 3:
        return []
    blocks = tiles(crops)
    change = np.abs(np.diff(blocks, axis=0)).mean(axis=2)
    moving = (change > 12).sum(axis=1)
    # A majority changes together, with continuing motion in the next frame.
    candidates = np.flatnonzero((moving[:-1] >= 5) & (moving[1:] >= 3)) + 1
    events = []
    reset_at = -np.inf
    for i in candidates:
        if times[i] - reset_at < 0.35:
            continue
        # Leave a short gap for approach and partial shoe occlusion.
        bounds = times[i] + np.array([-0.35, -0.05, 0.25, 0.55])
        start, end, post, stop = times.searchsorted(bounds)
        if times[i] - times[0] < 0.35 or stop >= len(times) or min(end-start, stop-post) < 3:
            continue
        stable = blocks[start:end]
        reference = np.median(stable, axis=0)
        variation = np.abs(stable - reference).mean(axis=(1, 2))
        texture = reference.std()
        if texture < 20 or np.quantile(variation, 0.9) > 0.25 * texture:
            continue
        # A passing shoe can briefly hide the pattern. Check for its return.
        later = blocks[post:stop].std(axis=(1, 2))
        if np.median(later) >= 0.9 * texture:
            continue
        kind = motion(np.median(crops[start:end], axis=0), crops[i])
        if kind == "camera":
            reset_at = times[i]
            continue
        if kind == "jitter":
            continue
        # Keep widespread change without coherent translation as tentative.
        if kind == "uncertain" and min(moving[i-1], moving[i]) < 7:
            continue
        reset_at = times[i]
        events.append(Event(int(start), int(end-1), int(i), int(stop), kind))
    return events
