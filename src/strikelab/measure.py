"""Measure the ball's launch and the player's body from one replay. Anything unclear is left out.

The ball is the ruler. Distances are in ball widths, and centimeters assume a size 5 ball.
"""

import numpy as np

from .track import ANKLE, norm

HEEL, TOE = 4, 5
BALL_CM = 22
SMALL = 4  # The search runs at a quarter of the native size, and the fit at half.
CHANGE = 28  # Brightness change, of 255, that counts as something new.
SEARCH_MS = (8, 90)
EMPTY_MS = (-150, -10)  # The ball's way ahead is clear, and the camera has hardly moved.
PLANTED_MS = (-50, -4)
LEAN_MS = (-25, 0)
STRIKE_MS = (-12, 0, 12)
BEHIND = .5  # Ball widths. The middle of the foot is then behind the whole ball.
FOCAL = 1450  # shortcut: pixels for an iPhone's main camera, only used to tell side views apart.
SIDE_ON = 40  # Degrees the ball may leave the picture's plane. Views from behind give 65 or more.


class Collect:
    """Keep the few small pictures the ball search needs while frames stream past."""

    def __init__(self, t):
        self.t, self.i = t, -1
        empty = np.flatnonzero((t >= EMPTY_MS[0]) & (t <= EMPTY_MS[1]))
        self.empty = set(empty[::max(1, len(empty)//12)].tolist())
        self.flight = set(np.flatnonzero((t >= SEARCH_MS[0]) & (t <= SEARCH_MS[1])).tolist())
        self.before, self.after = [], {}
        # Kept whole for the close-ups.
        self.strike = dict.fromkeys(int(abs(t-ms).argmin()) for ms in STRIKE_MS)

    def through(self, images):
        import cv2

        for i, image in enumerate(images):
            if i in self.strike:
                self.strike[i] = image
            if i in self.empty or i in self.flight:
                half = cv2.resize(image, (960, 540), interpolation=cv2.INTER_AREA)
                self.before.append(half) if i in self.empty else self.after.update({i: half})
            yield image


def disc(inner, outer):
    n = int(np.ceil(outer))
    y, x = np.mgrid[-n:n+1, -n:n+1]
    q = x*x+y*y
    kernel = ((q <= outer*outer) & (q >= inner*inner)).astype(np.float32)
    return kernel/kernel.sum()


def launch(seen, ball):
    """Follow a ball-sized thing leaving the ball's spot in a straight line."""
    import cv2

    if len(seen.before) < 3 or len(seen.after) < 4:
        return dict(reason="The video has too few frames around the kick.")
    spot, radius = np.array([ball["x"], ball["y"]]), ball["radius"]
    background = np.median(np.stack(seen.before), axis=0).astype(np.float32)
    ids = sorted(seen.after)
    t = seen.t[ids]
    masks = [(np.abs(seen.after[i].astype(np.float32)-background).max(2) > CHANGE)
             .astype(np.float32) for i in ids]
    r = radius/SMALL
    inside, outside = [], []
    for mask in masks:
        small = cv2.resize(mask, (1920//SMALL, 1080//SMALL), interpolation=cv2.INTER_AREA)
        inside.append(cv2.filter2D(small, -1, disc(0, .85*r), borderType=cv2.BORDER_CONSTANT))
        outside.append(cv2.filter2D(small, -1, disc(1.25*r, 1.8*r),
                                    borderType=cv2.BORDER_CONSTANT))
    inside, outside = np.stack(inside), np.stack(outside)
    # Every straight path at 10 to 190 km/h, starting just before or after the chosen frame.
    speed, angle, late = (g.ravel() for g in np.meshgrid(
        np.arange(.025, .5, .01)*r, np.deg2rad(np.arange(0, 360, 3)), (-6, -2, 2, 6)))
    since = np.maximum(t[:, None]-late, 0)*speed
    x = np.rint(spot[0]/SMALL+since*np.cos(angle)).astype(int)
    y = np.rint(spot[1]/SMALL-since*np.sin(angle)).astype(int)
    height, width = inside.shape[1:]
    clear = ((since > 2.2*r) & (x > r) & (x < width-1-r) & (y > r) & (y < height-1-r))
    row = np.arange(len(t))[:, None]
    x, y = np.clip(x, 0, width-1), np.clip(y, 0, height-1)
    count = clear.sum(0)
    score = np.where(clear, inside[row, y, x]-.8*outside[row, y, x], 0).sum(0)/np.maximum(count, 1)
    score[count < 4] = -1
    unclear = dict(reason="StrikeLab could not follow the ball after the kick.")
    for _ in range(6):
        best = int(score.argmax())
        if score[best] < .4:
            return unclear
        if found := follow(masks, t, clear[:, best], x[:, best], y[:, best], spot, radius,
                               angle[best]):
            break
        # That was a leg. Leave out every path near it and try the next best.
        n = np.flatnonzero(clear[:, best])[-1]
        near = np.hypot(x[n]-x[n, best], y[n]-y[n, best]) < 1.5*r
        score[near] = -1
    else:
        return unclear
    points, line, off = found
    velocity = line[0]
    # A shrinking ball is going away. That tells a side view from a view behind the kicker.
    size = points[:, 3]
    one, two = np.triu_indices(len(points), 2)
    shrink = np.median((1/size[two]-1/size[one])/(points[two, 0]-points[one, 0]))
    turn = float(np.rad2deg(np.arctan(FOCAL*np.median(size)*shrink/norm(velocity))))
    if abs(turn) > SIDE_ON:
        return dict(reason="This needs a view from the side. The ball left at an angle to the "
                           "camera.", turn=turn)
    widths = float(norm(velocity)/np.median(size)/2)
    return dict(degrees=float(np.rad2deg(np.arctan2(-velocity[1], abs(velocity[0])))),
                kmh=widths*BALL_CM*36, direction=int(np.sign(velocity[0])), turn=turn,
                frames=len(points), off=float(np.sqrt((off**2).mean())),
                score=float(score[best]),
                points=[[ids[int(np.flatnonzero(t == p[0])[0])], *map(float, p[1:])]
                        for p in points])


def follow(masks, t, clear, x, y, spot, radius, angle):
    """Fit the ball in each frame of one path, and keep the frames that agree on a line."""
    points = []
    for n in np.flatnonzero(clear):
        if point := settle(masks[n], np.array([x[n], y[n]])*SMALL/2, radius/2, angle):
            points.append((t[n], *point))
    points = np.array(points).reshape(-1, 4)
    for _ in range(3):
        if len(points) < 4:
            return None
        line = np.polyfit(points[:, 0], points[:, 1:3], 1)
        off = norm(points[:, 1:3]-(points[:, :1]*line[0]+line[1]))/radius
        if off.max() < .3:
            # Traced back to the kick, the ball must be where it lay and about its own size.
            v = line[0]
            miss = abs(v[0]*(spot-line[1])[1]-v[1]*(spot-line[1])[0])/norm(v)/radius
            size = 1/np.polyval(np.polyfit(points[:, 0], 1/points[:, 3], 1), 0)/radius
            return (points, line, off) if miss < .4 and .75 < size < 1.3 else None
        points = points[off < .3]
    return None


def settle(mask, guess, radius, angle):
    """Outline the ball near the guess. A leg or a ball still touching the foot is too big."""
    import cv2

    pad = int(np.ceil(3*radius))
    x0, y0 = np.rint(guess).astype(int)-pad
    if x0 < 0 or y0 < 0 or x0+2*pad >= mask.shape[1] or y0+2*pad >= mask.shape[0]:
        # Part of this square is outside the picture, so check the ball itself is not.
        if not (radius < guess[0] < mask.shape[1]-radius
                and radius < guess[1] < mask.shape[0]-radius):
            return None
    patch = np.pad(mask, 2*pad)[y0+2*pad:y0+4*pad+1, x0+2*pad:x0+4*pad+1].astype(np.uint8)
    # Fill the ball's pale patches, then cut thin links such as its shadow or a shoe's edge.
    patch = cv2.morphologyEx(patch, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    outlines, _ = cv2.findContours(patch, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(patch, outlines, -1, 1, -1)
    n = max(3, round(1.1*radius)) | 1
    patch = cv2.morphologyEx(patch, cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n)))
    outlines, _ = cv2.findContours(patch, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    along, across = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    best = None
    for outline in outlines:
        hull = cv2.convexHull(outline)[:, 0].astype(float)
        a, b = hull@along, hull@across
        long, wide = np.ptp(a)+1, np.ptp(b)+1
        center = along*(a.min()+a.max())/2+across*(b.min()+b.max())/2
        off = norm(center-pad)
        # Motion blur can make the ball longer along its path, never wider.
        if (off < radius and .5 < wide/(2*radius) < 1.6 and .93 < long/wide < 1.9
                and cv2.contourArea(outline) > .8*np.pi/4*long*wide
                and (best is None or off < best[0])):
            best = off, center, wide
    if best is None:
        return None
    place = (best[1]+[x0, y0]+.5)*2-.5
    return place[0], place[1], best[2]


def plant(x, t, reasons, ball, kicking, shot):
    """Where the middle of the standing foot is along the shot, from the ball's center."""
    if "reason" in shot:
        return dict(reason=shot["reason"])
    side = 1-kicking
    when = np.flatnonzero((t >= PLANTED_MS[0]) & (t <= PLANTED_MS[1]))
    when = np.array([i for i in when if not reasons[i][side]
                     and np.isfinite(x[i, side, [ANKLE, HEEL, TOE]]).all()], int)
    if len(when) < 3:
        return dict(reason="The standing foot was not clear enough just before the kick.")
    width = 2*ball["radius"]
    foot = x[when, side][:, [HEEL, TOE]].mean(1)
    ahead = (foot[:, 0]-ball["x"])*shot["direction"]/width
    middle = float(np.median(ahead))
    spread = float(np.quantile(ahead, .9)-np.quantile(ahead, .1))
    if spread > .6:
        return dict(reason="The standing foot was still moving, or its position was unclear.")
    typical = when[abs(ahead-middle).argmin()]
    return dict(widths=middle, cm=middle*BALL_CM, spread=spread, frames=len(when),
                index=int(typical), foot=foot[abs(ahead-middle).argmin()].tolist())


def lean(x, t, shot):
    """How far the upper body tips back from upright at the strike, seen from the side."""
    if "reason" in shot:
        return dict(reason=shot["reason"])
    when = np.flatnonzero((t >= LEAN_MS[0]) & (t <= LEAN_MS[1]))
    body = x[when][:, :, [0, 1]].mean(1)  # Middle of the shoulders, then of the hips.
    when, body = (v[np.isfinite(body).all((1, 2))] for v in (when, body))
    if not len(when):
        return dict(reason="The upper body was not clear enough at the kick.")
    across, up = (body[:, 0]-body[:, 1]).T*[[shot["direction"]], [-1]]
    back = -np.rad2deg(np.arctan2(across, up))
    middle = float(np.median(back))
    typical = abs(back-middle).argmin()
    return dict(degrees=middle, index=int(when[typical]), body=body[typical].tolist())


def pictures(seen, ball, folder):
    """Save the strike close up as 1.jpg to 3.jpg, with a line at the resting ball's middle."""
    import cv2

    x, y, r = ball["x"], ball["y"], ball["radius"]
    wide, high = int(3.6*r), int(2.7*r)
    for n, i in enumerate(seen.strike, 1):
        image = cv2.copyMakeBorder(seen.strike[i], high, high, wide, wide, cv2.BORDER_CONSTANT)
        part = image[round(y):round(y)+2*high, round(x):round(x)+2*wide]
        part = cv2.resize(part, (800, 600), interpolation=cv2.INTER_CUBIC)
        if n < 3:  # The ball has left its spot in the last one.
            for a in range(0, 800, 32):
                cv2.line(part, (a, 300), (a+14, 300), (141, 255, 90), 2)
        cv2.imwrite(str(folder/f"{n}.jpg"), cv2.cvtColor(part, cv2.COLOR_RGB2BGR),
                    [cv2.IMWRITE_JPEG_QUALITY, 88])


HEIGHT = "https://commons.nmu.edu/isbs/vol43/iss1/36"
STUDY = "https://doi.org/10.1080/24733938.2022.2055781"
SECTION = """<section id="strike"><h2>How you struck it</h2>
<div class="shots">
<figure><img src="1.jpg" width="800" height="600" alt="The foot and ball just before the strike"><figcaption><b>Just before</b></figcaption></figure>
<figure><img src="2.jpg" width="800" height="600" alt="The foot and ball when the ball first moves"><figcaption><b>The strike</b></figcaption></figure>
<figure><img src="3.jpg" width="800" height="600" alt="The foot and ball just after the strike"><figcaption><b>Just after</b></figcaption></figure></div>
<p>The dashed line marks the middle of the ball. Look for three things:</p>
<ul><li><b>Where on the ball?</b> Did your foot meet it on the line, or under it?</li>
<li><b>Which part of your foot?</b> Your laces, the inside or your toes?</li>
<li><b>Did your ankle hold?</b> Your foot should keep the same shape in all three pictures.</li></ul>
<p class="k">StrikeLab shows you these and does not judge them, because its own foot marks are not exact enough at the strike. Filming at 240 frames per second gives the clearest pictures.</p></section>
<section id="next"><h2>What do you want from your next kick?</h2>
<details name="goal"><summary>Keep it lower</summary><p><b>Hit through the middle of the ball, with your toes pointing down.</b> In the close-up, your foot should meet the ball on the dashed line, not under it.</p>
<p class="k">In <a href="HEIGHT" target="_blank" rel="noreferrer">a study of seven players</a>, low kicks met the ball near its middle and high kicks only about 1 cm lower. Small changes matter.</p></details>
<details name="goal"><summary>Lift it</summary><p><b>Meet the ball just under its middle, and swing through it more level than down.</b> In the close-up, your foot should meet the ball slightly below the dashed line.</p>
<p class="k">In <a href="HEIGHT" target="_blank" rel="noreferrer">a study of seven players</a>, about 1 cm lower was enough to change a low kick into a high one.</p></details>
<details name="goal"OPEN><summary>Hit it harder and straighter</summary><p><b>Plant your standing foot beside the ball.</b> PLANTED</p>
<p class="k">In <a href="STUDY" target="_blank" rel="noreferrer">a study of ten players</a>, the best speed and accuracy were expected with that foot next to the ball or slightly ahead of it.</p></details>
<p>Pick one and change only that. Film five kicks from the same spot, then compare them with this one.</p>
<p class="k">These ideas come from small studies. No coach has checked them for StrikeLab.</p></section>
<section id="measured">MEASURED</section>"""
NUMBERS = """<h2>Your body and the ball</h2><div class="facts">FACTS</div>
<details><summary>How sure is this?</summary><p>These are estimates from one camera, and nobody has checked
them against a radar or a tape measure. The ball is the ruler, and StrikeLab assumes it is size 5. A camera that
is not straight to the side makes them less exact. Speed is taken just after the kick.</p></details>"""


def fact(title, value, about, frame):
    return (f'<div><span class="m k">{title}</span><b>{value}</b><p>{about}</p>'
            f'<button data-see="{frame}">See it</button></div>')


def unclear(title, reason):
    return f'<div><span class="m k">{title}</span><b>Not clear</b><p>{reason}</p></div>'


def section(shot, foot, body):
    """The part of the replay page about the strike, what to try next, and the numbers."""
    planted = "StrikeLab could not measure yours on this kick."
    if "reason" not in foot:
        cm = round(foot["cm"])
        where = f"{abs(cm)} cm {'ahead' if cm > 0 else 'behind'}" if abs(cm) > 2 else "Level"
        if foot["widths"] < -BEHIND:
            planted = f"Yours landed about {-cm} cm behind the middle of the ball, so start here."
        elif foot["widths"] <= BEHIND:
            planted = "Yours was already about there on this kick, so keep it the same."
        else:
            planted = f"Yours landed about {cm} cm ahead of the middle of the ball."
    if "reason" in shot:
        numbers = ("<h2>Not measured</h2><p>"+shot["reason"]+" To get your standing foot, body "
                   "lean and the ball's speed and launch angle, film from the side and leave plenty "
                   "of room in front of the ball.</p>")
    else:
        facts = [unclear("Standing foot", foot["reason"]) if "reason" in foot else
                 fact("Standing foot", where, "The middle of your foot, compared with the middle "
                      "of the ball, just before the kick.", "plant")]
        if "reason" in body:
            facts.append(unclear("Body lean", body["reason"]))
        else:
            n = round(body["degrees"])
            tipped = f"{abs(n)}° {'back' if n > 0 else 'forward'}" if abs(n) > 2 else "Upright"
            facts.append(fact("Body lean", tipped, "Your upper body at the strike. There is no "
                              "right number. Compare it between your own kicks.", "lean"))
        facts.append(fact("Ball", f"{shot['degrees']:.0f}° · {shot['kmh']:.0f} km/h",
                          "How steeply it took off, and roughly how fast.", "launch"))
        numbers = NUMBERS.replace("FACTS", "".join(facts))
    for key, value in dict(HEIGHT=HEIGHT, STUDY=STUDY, PLANTED=planted, MEASURED=numbers,
                           OPEN=" open" if foot.get("widths", 0) < -BEHIND else "").items():
        page = (SECTION if key == "HEIGHT" else page).replace(key, value)
    return page
