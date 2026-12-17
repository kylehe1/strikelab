"""Stationary ball proposals from a full sequence sampled at 5 Hz."""

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Ball:
    x: float
    y: float
    radius: float
    first: int  # sample indices, inclusive
    last: int
    support: int
    confidence: float


def proposals(before, later):
    """Find round regions where a textured object has left a simpler background."""
    diff = cv2.GaussianBlur(cv2.absdiff(before, later), (5, 5), 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    mask = cv2.morphologyEx((diff > 17).astype("u1"), cv2.MORPH_CLOSE, kernel)
    # Inscribed circles separate the object from thin attached shadows.
    distance = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    maxima = cv2.dilate(distance, np.ones((9, 9), "u1"))
    y, x = np.where((distance == maxima) & (distance >= 5))
    r = distance[y, x]
    height, width = mask.shape
    inside = (x >= r) & (y >= r) & (x+r < width) & (y+r < height)
    x, y, r = x[inside], y[inside], r[inside]
    if not len(r):
        return
    angles = np.arange(48) * np.pi / 24

    def ring(image, scale):
        dx = scale * r[:, None] * np.cos(angles)
        dy = scale * r[:, None] * np.sin(angles)
        cols = np.rint(x[:, None] + dx).astype(int).clip(0, width-1)
        rows = np.rint(y[:, None] + dy).astype(int).clip(0, height-1)
        return image[rows, cols]

    # A circular outline leaves most of the outer ring clear.
    shape = 1 - ring(mask, 1.3).mean(axis=1)

    def texture(image):
        return np.hstack([ring(image, k) for k in (.3, .6, .85)]).std(axis=1)

    score = shape * (texture(before) - texture(later))
    for i in np.flatnonzero((shape >= .4) & (score >= 10)):
        yield float(x[i]), float(y[i]), float(r[i]), float(score[i])


def patch(frames, x, y, radius):
    h = int(radius)
    return frames[:, int(y)-h:int(y)+h, int(x)-h:int(x)+h]


def stationary_span(frames, x, y, radius, seed):
    """Extend the proposal while the same pattern persists, bridging two obscured samples."""
    area = patch(frames, x, y, radius).astype(np.float32)
    area -= area.mean(axis=(1, 2), keepdims=True)
    similar = np.flatnonzero(np.abs(area-area[seed]).mean(axis=(1, 2)) < 15)
    for run in np.split(similar, np.flatnonzero(np.diff(similar) > 3) + 1):
        if seed in run:
            return int(run[0]), int(run[-1])


def add_proposal(tracks, i, x, y, radius, score):
    """Associate nearby observations and keep at most one vote per sample."""
    proposal = (i, x, y, radius, score)
    for track in tracks:
        j, a, b, size, previous_score = track[-1]
        if i-j > 3 or np.hypot(x-a, y-b) >= size/2 or abs(radius-size) >= size/2:
            continue
        if j != i:
            track.append(proposal)
        elif score > previous_score:
            track[-1] = proposal
        return
    tracks.append([proposal])


def locate(images):
    """Rank stationary locations. Input contains no labels, regions or event times."""
    if len(images) < 18:  # five history samples, three proposals, ten future samples
        return []
    if images[0].ndim != 2 or any(size % 4 for size in images[0].shape):
        raise ValueError("Expected grayscale frame dimensions divisible by four")
    frames = np.stack([cv2.resize(f, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA)
                       for f in images])
    tracks = []
    for i in range(5, len(frames)-10):
        for lag in (10, 25):
            if i+lag >= len(frames):
                continue
            for x, y, r, score in proposals(frames[i], frames[i+lag]):
                area = patch(frames[i-5:i+1], x, y, r)
                errors = np.abs(area[:-1].astype(np.float32)-area[-1]).mean(axis=(1, 2))
                if np.median(errors) > 10:
                    continue
                add_proposal(tracks, i, x, y, r, score)

    balls = []
    for track in tracks:
        if len(track) < 3:
            continue
        _, x, y, r, quality = np.median(track, axis=0)
        seed = track[len(track)//2][0]
        first, last = stationary_span(frames, x, y, r, seed)
        if last-first < 3:
            continue
        # Saturate support at two seconds. This is a ranking score, not a probability.
        confidence = min(quality/50, 1) * min(len(track)/10, 1)
        # Pixel centers in the reduced image map to centers of 4x4 native blocks.
        balls.append(Ball(4*x+1.5, 4*y+1.5, 4*r, first, last, len(track), confidence))
    if not balls:
        return []
    # A comparable later placement supersedes earlier setup. Preserve runners-up.
    balls.sort(key=lambda b: -b.confidence)
    best = balls[0]
    later = [b for b in balls if b.first > best.last and b.confidence >= .8 * best.confidence]
    if later:
        selected = max(later, key=lambda b: b.last)
        balls.remove(selected)
        balls.insert(0, selected)
    return balls
