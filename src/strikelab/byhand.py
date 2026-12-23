"""Let a person choose the kick frame and circle the ball when StrikeLab finds neither."""

from bisect import bisect_left
from collections import deque
from fractions import Fraction
import html
import json
import math
from pathlib import Path

from . import frames
from .pages import PICKER, plain

UI = Path(__file__).with_name("byhand.html")
RADIUS = (5, 300)
KEEP = 24  # Decoded frames kept, so stepping back does not decode again.


def check(hand, pts, base):
    """Return both marks if they fit this video. The kick itself cannot be checked."""
    try:
        kick, ball = hand["kick"], hand["ball"]
        marks = [(mark["frame"], mark["pts"]) for mark in (kick, ball)]
        circle = [ball[key] for key in ("x", "y", "radius")]
        same_clock = Fraction(hand["time_base"]) == base
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        raise ValueError("Choose the kick frame and circle the ball first.") from None
    for frame, stamp in marks:
        if type(frame) is not int or not 0 <= frame < len(pts):
            raise ValueError(f"Choose frames from 0 to {len(pts)-1}.")
        if not same_clock or stamp != pts[frame]:
            raise ValueError("These choices belong to a different video. Choose both again.")
    if marks[1][0] >= marks[0][0]:
        raise ValueError("Circle the ball in a frame before the one where it first moves.")
    if not all(type(v) in (int, float) and math.isfinite(v) for v in circle):
        raise ValueError("Circle the ball first.")
    x, y, radius = circle
    if not RADIUS[0] <= radius <= RADIUS[1]:
        raise ValueError(f"The circle's radius must be from {RADIUS[0]} to {RADIUS[1]} pixels.")
    width, height = frames.SIZE
    if min(x, y) < radius or x+radius > width or y+radius > height:
        raise ValueError("Keep the whole circle inside the picture.")
    return (dict(frame=marks[0][0], pts=marks[0][1]),
            dict(x=x, y=y, radius=radius, frame=marks[1][0], pts=marks[1][1]))


class Film:
    """Native frames of one video on demand, by the same index and PTS the engine uses."""

    def __init__(self, path):
        import av

        self.path = path
        with av.open(str(path)) as container:
            stream = container.streams.video[0]
            self.base = Fraction(stream.time_base)
            self.pts = sorted(p.pts for p in container.demux(stream)
                              if p.pts is not None and not p.is_discard)
        if len(self.pts) < 2 or len(set(self.pts)) != len(self.pts):
            raise ValueError("Its frame times cannot be read.")
        self.container = av.open(str(path))
        self.stream = self.container.streams.video[0]
        self.stream.codec_context.thread_type = "AUTO"
        self.recent, self.decoder = deque(maxlen=KEEP), None

    def close(self):
        self.recent.clear()
        self.container.close()

    def image(self, index):
        want = self.pts[index]
        for image in self.recent:
            if image.pts == want:
                return image
        # Carry on from here if the frame is close ahead. Otherwise start at the keyframe before it.
        near = self.recent and 0 < index-bisect_left(self.pts, self.recent[-1].pts) <= 60
        if not near:
            self.recent.clear()
            self.container.seek(want, stream=self.stream, backward=True)
            self.decoder = self.container.decode(self.stream)
        for image in self.decoder:
            self.recent.append(image)
            if image.pts >= want:
                break
        if not self.recent or self.recent[-1].pts != want:
            self.recent.clear()
            raise ValueError(f"Frame {index} could not be read")
        return self.recent[-1]

    def jpeg(self, index):
        import av

        image = av.VideoFrame.from_ndarray(frames.rgb(self.image(index)), format="rgb24")
        image = image.reformat(format="yuvj420p", dst_colorspace="ITU601", dst_color_range="JPEG")
        codec = av.CodecContext.create("mjpeg", "w")
        codec.width, codec.height, codec.pix_fmt = image.width, image.height, "yuvj420p"
        codec.time_base = Fraction(1, 25)
        codec.options = dict(qmin="2", qmax="2")
        image.pts = 0
        return b"".join(bytes(p) for p in [*codec.encode(image), *codec.encode(None)])


def page(job, film):
    data = dict(pts=film.pts, base=[film.base.numerator, film.base.denominator],
                time_base=str(film.base), radius=RADIUS, key=job["id"])
    reason = plain(job["detail"].split("; "))
    text = UI.read_text()
    for key, value in {"/*STYLE*/": PICKER, "<!--REASON-->": html.escape(reason),
                       "<!--DETAIL-->": html.escape(job["detail"]),
                       "<!--NAME-->": html.escape(job["name"]),
                       "/*DATA*/": json.dumps(data).replace("<", "\\u003c")}.items():
        text = text.replace(key, value)
    return text
