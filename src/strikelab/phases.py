"""Approximate kick phases from ankle motion relative to the stationary ball."""

import numpy as np

from .track import ANKLE, norm

PHASES = ("Approach", "Plant", "Swing", "Strike", "Follow-through", "Landing")


def phases(x, t, ball, kicking):
    """Label each frame. Time is in ms from onset. Unsupported frames stay blank."""
    support = 1-kicking
    radius = ball["radius"]
    spot = np.array([ball["x"], ball["y"]])
    # The median filter is for phase inference only.
    ankles = np.array([np.median(x[max(0, i-3):i+4, :, ANKLE], axis=0) for i in range(len(t))])
    distance = norm(ankles-spot)/radius

    def sustained(mask, ms):
        for i in np.flatnonzero(mask):
            j = t.searchsorted(t[i]+ms)
            if j < len(t) and mask[i:j+1].all():
                return i
        return None

    onset = int(np.flatnonzero(t == 0)[0])
    phase = np.full(len(t), "", dtype="<U16")
    phase[onset] = "Strike"
    # A stable support foot near the ball, then net closing of the kicking ankle.
    for i in np.flatnonzero((t < 0) & (distance[:, support] < 4)):
        j = t.searchsorted(t[i]+40)
        if j >= onset:
            break
        if norm(ankles[i:j+1, support]-ankles[i, support]).max() > .6*radius:
            continue
        phase[:i] = "Approach"
        for h in range(i+1, onset):
            if (distance[i, kicking]-distance[h, kicking] >= 1 and
                    distance[h, kicking]-distance[onset, kicking] >= 1):
                phase[i:h] = "Plant"
                phase[h:onset] = "Swing"
                break
        if not phase[i]:
            phase[i:j+1] = "Plant"
        break
    # Lift, then a sustained return to the ball's image height.
    height = (spot[1]-ankles[:, kicking, 1])/radius
    lift = sustained((t > 0) & (height > 1.5), 35)
    if lift is not None:
        land = sustained((t > t[lift]) & (abs(height) < 1), 60)
        phase[onset+1:land] = "Follow-through"
        if land is not None:
            phase[land:] = "Landing"
    phase[~np.isfinite(x[:, :, ANKLE]).all((1, 2))] = ""
    return phase
