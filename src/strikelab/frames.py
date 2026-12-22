"""RGB frames in, H.264 out. PyAV runs only in child processes, away from OpenCV."""

from contextlib import contextmanager
from fractions import Fraction
from functools import cache
from multiprocessing import get_context

import numpy as np

SDR = ("yuv420p", 1, 1, 1, 1, 0)
HLG = ("yuv420p10le", 9, 18, 9, 1, 0)
SIZE = (1920, 1080)


@cache
def hlg_table():
    """8-bit BT.2020 HLG RGB to a fixed SDR preview. Not colorimetrically validated."""
    a = np.arange(256)/255
    v = np.where(a <= .5, a*a/3, (np.exp((a-.55991073)/.17883277)+.28466892)/12)
    table = np.empty((256, 256, 256, 3), np.uint8)
    g, b = v[:, None], v[None, :]
    for i, r in enumerate(v):
        luminance = .2627*r+.678*g+.0593*b
        linear = np.stack([1.660491*r-.587641*g-.072850*b,
                           -.124550*r+1.132900*g-.008350*b,
                           -.018151*r-.100579*g+1.118730*b], axis=-1)
        u = np.clip(linear*5/(1+4*luminance[..., None]), 0, 1)
        table[i] = np.rint(255*np.where(u <= .0031308, u*12.92, 1.055*u**(1/2.4)-.055))
    return table


def rgb(image):
    spec = (image.format.name, image.colorspace, image.color_trc, image.color_primaries,
            image.color_range, image.rotation)
    if (image.width, image.height) != SIZE:
        raise ValueError(f"Replay needs 1920 x 1080 video, got {image.width} x {image.height}")
    if spec == SDR:
        return image.reformat(format="rgb24", src_colorspace="ITU709").to_ndarray()
    if spec == HLG:
        wide = image.reformat(format="rgb48le", src_colorspace="BT2020").to_ndarray()
        a = np.rint(wide.astype(np.float32)/257).astype(np.uint8)
        return hlg_table()[a[:, :, 0], a[:, :, 1], a[:, :, 2]]
    raise ValueError(f"Unsupported color or orientation: {spec}")


def send(conn, path, first, last):
    from av import FFmpegError

    from .video import decode

    try:
        for f in decode(path):
            if f.index >= first:
                pixels = rgb(f.image)  # Convert first so a failure is sent as an error.
                conn.send((f.index, f.pts, Fraction(f.time_base)))
                conn.send_bytes(pixels.ravel())
            if f.index == last:
                return
        conn.send("Source frame count changed between passes")
    except (FFmpegError, ValueError) as exc:
        conn.send(str(exc))
    except BrokenPipeError:
        pass  # The reader stopped early.


def encode(conn, path, size, rate, base):
    import av

    with av.open(str(path), "w", options={"movflags": "+faststart"}) as container:
        stream = container.add_stream("libx264", rate=rate)
        context = stream.codec_context
        context.width, context.height = size
        context.pix_fmt, context.time_base = "yuv420p", base
        context.options = dict(crf="16", preset="veryfast", bf="0", threads="2")
        while (pts := conn.recv()) is not None:
            pixels = np.frombuffer(conn.recv_bytes(), np.uint8).reshape(size[1], size[0], 3)
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            frame.time_base, frame.pts = base, pts
            container.mux(stream.encode(frame))
        container.mux(stream.encode())
    conn.send("done")


@contextmanager
def child(target, *args):
    context = get_context("spawn")
    here, there = context.Pipe()
    process = context.Process(target=target, args=(there, *args), daemon=True)
    process.start()
    there.close()
    try:
        yield here
    except (EOFError, BrokenPipeError):
        raise RuntimeError("Video worker stopped unexpectedly") from None
    finally:
        here.close()
        process.join()


def read(path, pts, base, first, last):
    """Yield native RGB frames, checking each index and PTS against the first pass."""
    with child(send, path, first, last) as conn:
        for i in range(first, last+1):
            head = conn.recv()
            if isinstance(head, str):
                raise ValueError(head)
            if head != (i, pts[i], base):
                raise ValueError("Source timeline changed between passes")
            yield np.frombuffer(conn.recv_bytes(), np.uint8).reshape(SIZE[1], SIZE[0], 3)


def write(path, images, stamps, size, rate, base):
    with child(encode, path, size, rate, base) as conn:
        for pts, image in zip(stamps, images, strict=True):
            conn.send(int(pts))
            conn.send_bytes(image.ravel())
        conn.send(None)
        conn.recv()
