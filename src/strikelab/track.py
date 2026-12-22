"""Athlete selection and left/right leg tracking under the frozen v3 rules.

Chains are [frame, side, joint, xy] in native pixels. Side 0 is left. Joints are shoulder,
hip, knee, ankle, heel and big toe. Missing estimates are NaN.
"""

from hashlib import sha256
from itertools import product
import json
from pathlib import Path

import numpy as np

RULES = Path(__file__).with_name("rules")/"track-v3.json"
SIDES = ("left", "right")
HIP, KNEE, ANKLE = 1, 2, 3


def load_rules():
    data = RULES.read_bytes()
    return json.loads(data), sha256(data).hexdigest()


def norm(values):
    return np.linalg.norm(values, axis=-1)


def center(box):
    return .5*(box[:2]+box[2:])


def overlap(a, b):
    inter = np.maximum(0, np.minimum(a[2:], b[2:])-np.maximum(a[:2], b[:2])).prod()
    return inter/max(1e-8, (a[2:]-a[:2]).prod()+(b[2:]-b[:2]).prod()-inter)


def select(boxes, anchor, ball):
    """Follow one athlete outward from the box nearest the ball at onset. -1 means missing.

    Also return the frames with several boxes or no overlap with the previous choice.
    """
    choice = np.full(len(boxes), -1)
    review = []
    available = [i for i, found in enumerate(boxes) if len(found)]
    if not available:
        return choice, review
    seed = min(available, key=lambda i: abs(i-anchor))

    def rank(h):
        box = boxes[seed][h]
        return norm(ball-np.clip(ball, box[:2], box[2:])), norm(center(box)-ball), h

    choice[seed] = min(range(len(boxes[seed])), key=rank)
    if len(boxes[seed]) > 1:
        review.append(seed)
    for step in (-1, 1):
        last = seed
        for i in range(seed+step, len(boxes) if step == 1 else -1, step):
            if not len(boxes[i]):
                continue
            old = boxes[last][choice[last]]
            cost, _, choice[i] = min((-overlap(old, box), norm(center(box)-center(old)), h)
                                     for h, box in enumerate(boxes[i]))
            if len(boxes[i]) > 1 or cost == 0:
                review.append(i)
            last = i
    return choice, sorted(review)


def chains(keypoints, choice, rules):
    """Map the chosen person's Halpe26 keypoints to both leg chains."""
    joints = np.array([rules["halpe26"][side] for side in SIDES])
    x = np.full((len(choice), *joints.shape, 2), np.nan)
    for i, h in enumerate(choice):
        if h >= 0:
            x[i] = np.asarray(keypoints[i])[h][joints]
    return x


def solve(legs, ts, rules):
    """Exact second-order Viterbi over keeping or exchanging both legs in each frame."""
    penalty, weight = rules["exchange_cost"], rules["velocity_weight"]
    n = len(ts)
    if n == 1:
        return np.zeros(1, int), np.array([penalty])
    # Knee and foot points only. Hips move too little to separate the sides.
    q = np.stack([legs[:, :, 1:], legs[:, ::-1, 1:]], axis=1)
    step = np.empty((n, 2, 2))
    velocity = np.zeros((n, 2, 2, 2))
    dt = np.diff(ts)
    for a, b in product(range(2), repeat=2):
        motion = q[1:, b]-q[:-1, a]
        step[1:, a, b] = norm(motion).mean((1, 2))+penalty*b
        prediction = motion[:-1]*(dt[1:]/dt[:-1])[:, None, None, None]
        for c in range(2):
            velocity[2:, a, b, c] = weight*norm(q[2:, c]-q[1:-1, b]-prediction).mean((1, 2))
    forward = np.zeros((n, 2, 2))
    reverse = np.zeros_like(forward)
    back = np.zeros_like(forward, dtype=int)
    forward[1] = step[1]+np.array([[0], [penalty]])
    for i in range(2, n):
        cost = forward[i-1, :, :, None]+velocity[i]
        back[i] = cost.argmin(0)
        forward[i] = step[i]+cost.min(0)
    for i in range(n-1, 1, -1):
        reverse[i-1] = (velocity[i]+step[i]+reverse[i]).min(2)
    path = np.zeros(n, int)
    path[-2:] = np.unravel_index(forward[-1].argmin(), (2, 2))
    for i in range(n-1, 1, -1):
        path[i-2] = back[i, path[i-1], path[i]]
    full = forward+reverse
    marginal = np.vstack([full[1].min(1), full[1:].min(1)])
    return path, abs(marginal[:, 1]-marginal[:, 0])


def missing(x):
    """Raw availability in the same shape as the tracked withholding reasons."""
    lost = ~np.isfinite(x[:, :, ANKLE]).all(2)
    return [["missing" if side else "" for side in pair] for pair in lost]


def track(x, ts, size, rules):
    """Return assigned chains, exchanged frames and per-side reasons for withholding."""
    limits = rules["withhold"]
    n = len(x)
    raw = x[:, :, HIP:]
    shin = norm(raw[:, :, 1]-raw[:, :, 2])
    valid = np.isfinite(shin) & (shin > 0)
    scale = np.median(shin[valid]) if valid.any() else np.nan
    ok = np.isfinite(raw).all((1, 2, 3)) & np.isfinite(scale)
    exchanged = np.zeros(n, bool)
    margin = np.full(n, np.nan)
    residual = np.zeros((n, 2))
    assigned = raw.copy()
    for start, end in np.flatnonzero(np.diff(np.r_[False, ok, False])).reshape(-1, 2):
        path, margin[start:end] = solve(raw[start:end]/scale, ts[start:end], rules["assignment"])
        exchanged[start:end] = path
        block = assigned[start:end]
        block[path == 1] = block[path == 1, ::-1]
        dt = np.diff(ts[start:end])
        move = np.diff(block[:, :, 2], axis=0)
        residual[start+2:end] = norm(
            move[1:]-move[:-1]*(dt[1:]/dt[:-1])[:, None, None])/scale
    ankle = assigned[:, :, 2]
    length = norm(ankle-assigned[:, :, 1])
    low, high = limits["shin_scale"]
    checks = {
        "missing": np.repeat(~ok[:, None], 2, axis=1),
        "ambiguous": np.repeat((margin <= limits["ambiguous_margin"])[:, None], 2, axis=1),
        "shin": (length < low*scale) | (length > high*scale),
        "outside": ((ankle < 0) | (ankle >= size)).any(2),
        "residual": residual > limits["residual_scale"],
    }
    reasons = [["|".join(name for name, test in checks.items() if test[i, side])
                for side in range(2)] for i in range(n)]
    tracked = x.copy()
    tracked[:, :, HIP:] = assigned
    return tracked, exchanged, reasons
