"""Read-only source inspection, packet copying and checks in the PyAV worker."""
from fractions import Fraction
from hashlib import sha256
from math import lcm
from struct import unpack

import av

from .video import decode


def require(condition, message):
    if not condition:
        raise ValueError(message)


def matrix(frame):
    for key, side in frame.side_data.items():
        if key.name == "DISPLAYMATRIX":
            return unpack("=9i", bytes(side))
    return None


def inspect(path):
    with av.open(str(path)) as source:
        require(len(source.streams.video) == 1, "Expected one video track")
        video = source.streams.video[0]
        require(video.duration and video.frames, "Unknown source duration or count")
        return dict(duration=float(video.duration*video.time_base), count=video.frames,
                    fps=float(video.average_rate or 0), width=video.width, height=video.height,
                    audio=[s.name for s in source.streams.audio])


def packet_plan(path, pts, left, right):
    """Use a preceding random-access point and finish a complete decode group."""
    with av.open(str(path)) as source:
        video = source.streams.video[0]
        packets = [(p.pts, p.is_keyframe, p.size) for p in source.demux(video) if p.size]
        require(all(p[0] is not None for p in packets) and
                sorted(p[0] for p in packets) == pts, "Ambiguous packet/frame mapping")
        require(pts[0] == 0, "Unsupported nonzero video origin")
        starts = [i for i, (t, key, _) in enumerate(packets) if key and t <= pts[left]]
        require(starts, "No safe random access point")
        start = packets[starts[-1]][0]
        # HEVC leading pictures can follow a keyframe in decode order.
        # Stop only where the prefix is also contiguous in presentation order.
        end = len(pts)
        high = -1
        for i, (t, key, _) in enumerate(packets):
            if key and i > right and high == pts[i-1]:
                end = i
                break
            high = max(t, high)
        first = pts.index(start)
        size = sum(n for t, _, n in packets if start <= t <= pts[end-1])
        return first, end, size


def format_info(stream):
    c = stream.codec_context
    return (stream.name, c.width, c.height, c.pix_fmt, c.color_range, c.colorspace,
            c.color_primaries, c.color_trc, stream.sample_aspect_ratio)


def retime(value, slow):
    if slow is None:
        return value
    begin, end, speed = slow
    return value + round(max(0, min(value, end)-begin)*(1/speed-1))


def copy_packets(source_path, target, pts, start, stop, slow=None):
    """Stream-copy an inclusive/exclusive presentation range. Review is silent."""
    origin = pts[start]
    expected = {"video": [], "audio": []}
    orientation = matrix(next(decode(source_path)).image)
    with av.open(str(source_path)) as src:
        v = src.streams.video[0]
        require(v.name in ("hevc", "h264"), "Unsupported video codec")
        tb = Fraction(v.time_base.numerator, v.time_base.denominator)
        require(tb.numerator == 1, "Unsupported MOV time base")
        end = pts[stop] if stop < len(pts) else v.duration
        info = format_info(v)
        tracks = [v]
        if slow is None and src.streams.audio:
            aac = [s for s in src.streams.audio if s.name == "aac"]
            require(len(aac) == 1, "Expected one primary AAC track")
            require(all(s.name in ("aac", "apple_apac") for s in src.streams.audio),
                    "Unrecognized additional audio")
            tracks.extend(aac)
        scale = lcm(*(s.time_base.denominator for s in tracks))
        options = dict(movie_timescale=str(scale), video_track_timescale=str(tb.denominator),
                       movflags="use_metadata_tags")
        with av.open(str(target), "w", options=options) as dst:
            dst.metadata.update({k: val for k, val in src.metadata.items()
                                 if k == "creation_time" or k.startswith("com.apple.quicktime.")
                                 and "location" not in k})
            outputs = {}
            for stream in tracks:
                out = dst.add_stream_from_template(stream)
                out.metadata.update(stream.metadata)
                outputs[stream.index] = out
                if stream.type == "video":
                    out.codec_context.codec_tag = stream.codec_context.codec_tag
                    if orientation:
                        out.set_display_matrix(orientation)
            for packet in src.demux(*tracks):
                if not packet.size:
                    continue
                require(packet.pts is not None and packet.dts is not None, "Missing packet time")
                stream = packet.stream
                unit = Fraction(stream.time_base.numerator, stream.time_base.denominator)
                offset = origin*tb/unit
                require(offset.denominator == 1, "Inexact audio alignment")
                if not (origin*tb <= packet.pts*unit < end*tb):
                    if stream.type != "audio" or origin or packet.pts >= 0:
                        continue
                packet.pts = retime(packet.pts-int(offset), slow)
                packet.dts = retime(packet.dts-int(offset), slow)
                expected[stream.type].append((packet.pts*unit, sha256(packet).digest()))
                packet.stream = outputs[stream.index]
                dst.mux(packet)
    require(len(expected["video"]) == stop-start, "Incomplete source selection")
    if len(tracks) > 1:
        require(expected["audio"], "Missing audio in selected interval")
    actual = {"video": [], "audio": []}
    with av.open(str(target)) as output:
        require(format_info(output.streams.video[0]) == info, "Video format or color mismatch")
        for packet in output.demux():
            if packet.size:
                actual[packet.stream.type].append((packet.pts*packet.time_base,
                                                   sha256(packet).digest()))
    for kind in expected:
        require(actual[kind] == expected[kind], f"{kind} packet timing or payload mismatch")
    require(matrix(next(decode(target)).image) == orientation, "Display matrix mismatch")
    if expected["audio"]:
        with av.open(str(target)) as output:
            require(sum(f.samples for f in output.decode(audio=0)) > 0, "Undecodable AAC")
    return len(expected["audio"])


def previews(path, wanted):
    frames = {}
    for frame in decode(path):
        if frame.index in wanted:
            image = frame.image
            arr = image.reformat(width=640, height=round(640*image.height/image.width),
                                 format="bgr24").to_ndarray()
            frames[frame.index] = (float(frame.timestamp), image.rotation, arr)
        if frame.index >= max(wanted):
            break
    return frames


def verify_review(path, pts, base, slow):
    expected = [retime(p-pts[0], slow)*Fraction(base) for p in pts]
    require([frame.timestamp for frame in decode(path)] == expected, "Playback timing mismatch")
