"""Draw Original | Overlay frames with a phase strip."""

import cv2
import numpy as np

from .track import ANKLE, SIDES, norm

SIZE = (1920, 760)
PANEL = slice(92, 632)
INK, WHITE, MUTED = (16, 23, 20), (241, 246, 232), (168, 187, 170)
GREEN, AMBER, GREY = (179, 247, 102), (255, 173, 72), (195, 197, 196)
LEGS = ((78, 227, 255), (255, 144, 78))
COLORS = {"Approach": (111, 152, 129), "Plant": (251, 209, 104), "Swing": (102, 209, 230),
          "Strike": WHITE, "Follow-through": GREEN, "Landing": (179, 153, 237),
          "": (45, 54, 50)}
CHAIN = [0, 1, 2, 3, 4, 5, 3]  # Shoulder to toe, then close the foot.
TRAIL_MS = 150


def text(image, string, x, y, size=.67, color=WHITE):
    cv2.putText(image, string, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, color, 2, cv2.LINE_AA)


def point(native):
    return tuple(int(v) for v in np.rint(np.asarray(native)/2))


def dashed(image, points):
    for a, b in zip(points, points[1:]):
        length = max(norm(b-a), 1)
        for offset in range(0, int(length), 13):
            start = tuple(int(v) for v in np.rint(a+(b-a)*offset/length))
            stop = tuple(int(v) for v in np.rint(a+(b-a)*min(1, (offset+7)/length)))
            for color, width in ((INK, 5), (GREY, 3)):
                cv2.line(image, start, stop, color, width, cv2.LINE_AA)


def trail(image, ankle, t, i, reasons, side):
    """Fade the accepted path over 150 ms. Never bridge a withheld frame."""
    start = t.searchsorted(t[i]-TRAIL_MS)
    held = [h for h in range(start, i+1) if reasons[h][side]]
    if held:
        start = held[-1]+1
    for h in range(start+1, i+1):
        a, b = point(ankle[h-1]), point(ankle[h])
        alpha = 1-(t[i]-t[h])/TRAIL_MS
        x0, y0 = max(0, min(a[0], b[0])-5), max(0, min(a[1], b[1])-5)
        area = image[y0:max(a[1], b[1])+6, x0:max(a[0], b[0])+6]
        if not area.size:
            continue
        layer = area.copy()
        cv2.line(layer, (a[0]-x0, a[1]-y0), (b[0]-x0, b[1]-y0), LEGS[side], 5, cv2.LINE_AA)
        cv2.addWeighted(layer, alpha, area, 1-alpha, 0, area)


def skeleton(image, pose, reasons):
    for side, color in enumerate(LEGS):
        if not np.isfinite(pose[side]).all():
            continue
        points = np.array([point(p) for p in pose[side, CHAIN]], np.int32)
        if reasons[side]:
            dashed(image, points)
            continue
        for shade, width in ((INK, 6), (color, 3)):
            cv2.polylines(image, [points], False, shade, width, cv2.LINE_AA)
            for p in points:
                cv2.circle(image, tuple(map(int, p)), 6 if width == 6 else 4, shade, -1,
                           cv2.LINE_AA)
    for joint in (0, 1):
        if np.isfinite(pose[:, joint]).all():
            cv2.line(image, point(pose[0, joint]), point(pose[1, joint]), WHITE, 2, cv2.LINE_AA)


def draw(name, ids, t, x, exchanged, reasons, phase, ball, kicking, images,
         manual=False):
    """Yield one composed RGB frame per native source frame."""
    cv2.setNumThreads(1)

    def position(time):
        return round(28+1864*(time-t[0])/(t[-1]-t[0]))

    base = np.full((SIZE[1], SIZE[0], 3), INK, np.uint8)
    text(base, f"STRIKELAB   /   {name[:24]}   /   prototype, not validated", 26, 36, .77, GREEN)
    text(base, "ORIGINAL", 26, 77)
    text(base, "OVERLAY   /   RTMPose", 986, 77)
    for side, x0 in enumerate((1340, 1470)):
        text(base, SIDES[side].upper(), x0, 77, .62, LEGS[side])
    text(base, f"{SIDES[kicking]} foot trail {TRAIL_MS} ms", 1610, 77, .62, LEGS[kicking])
    text(base, "APPROXIMATE PHASES", 26, 671, .62, MUTED)
    for i, label in enumerate(phase):
        a = position(t[i])
        b = position(t[i+1]) if i+1 < len(t) else a+4
        base[692:705, a:b] = COLORS[label]
        if reasons[i][kicking]:
            base[709:717, a:b] = AMBER
    text(base, f"{t[0]:+.0f} ms", 26, 746, .58, MUTED)
    text(base, f"{t[-1]:+.0f} ms", 1792, 746, .58, MUTED)
    text(base, f"Amber = {SIDES[kicking]} leg withheld", 235, 746, .56, MUTED)
    zero = position(0)
    marker = "0   BALL STARTS MOVING"+("   (chosen by hand)" if manual else "")
    text(base, marker, zero-9, 746, .57, GREEN)
    cv2.line(base, (zero, 682), (zero, 719), WHITE, 3)
    spot, radius = point((ball["x"], ball["y"])), round(ball["radius"]/2)

    for i, image in enumerate(images):
        frame = base.copy()
        small = cv2.resize(image, (960, 540), interpolation=cv2.INTER_AREA)
        frame[PANEL, :960] = small
        overlay = frame[PANEL, 960:]
        overlay[:] = small
        trail(overlay, x[:, kicking, ANKLE], t, i, reasons, kicking)
        skeleton(overlay, x[i], reasons[i])
        if t[i] <= 0:
            cv2.circle(overlay, spot, radius, GREEN, 2, cv2.LINE_AA)
        text(frame, f"8x slow     /     frame {ids[i]}     /     {t[i]:+.1f} ms", 1375, 36, .69)
        text(frame, phase[i] or "Unassigned", 310, 671, .82,
             COLORS[phase[i]] if phase[i] else MUTED)
        if 0 <= t[i] < TRAIL_MS:
            text(frame, f"Ball starts moving   /   frame {ids[t == 0][0]}", 640, 671, .68, GREEN)
        held = [side for side, reason in zip(SIDES, reasons[i]) if reason]
        if "missing" in reasons[i][0]:
            status = "No pose available"
        else:
            status = "Withheld   /   "+" + ".join(held) if held else "Both legs shown"
            status += "   /   sides exchanged" if exchanged[i] else ""
        text(frame, status, 1360, 671, .61, AMBER if held else MUTED)
        now = position(t[i])
        cv2.line(frame, (now, 682), (now, 720), WHITE, 3)
        cv2.circle(frame, (now, 686), 5, WHITE, -1)
        yield frame
