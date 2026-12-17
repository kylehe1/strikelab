"""Sequential decoding in presentation order, in native image coordinates."""

from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av


@dataclass(frozen=True)
class Frame:
    index: int
    pts: int
    time_base: Fraction
    image: av.VideoFrame

    @property
    def timestamp(self) -> Fraction:
        return self.pts * self.time_base


def decode(path: Path) -> Iterator[Frame]:
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        previous = None
        for index, image in enumerate(container.decode(stream)):
            if image.pts is None or image.time_base is None:
                raise ValueError(f"{path} frame {index}: missing timing")
            frame = Frame(index, image.pts, image.time_base, image)
            if previous is not None and frame.timestamp <= previous:
                raise ValueError(f"{path} frame {index}: non-increasing timestamp")
            previous = frame.timestamp
            yield frame
