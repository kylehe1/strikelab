"""Send requested full-resolution RGB frames to the separate review process."""
import json
import sys

import numpy as np

from .pose import decode, rgb, source


def main():
    path, _ = source(int(sys.argv[1]))
    wanted = set(json.load(sys.stdin))
    out = sys.stdout.buffer
    for f in decode(path):
        if f.index not in wanted:
            continue
        a = rgb(f.image)
        y = f.image.to_ndarray()[:1080, :1920]
        # Compare the source luma plane with the display conversion.
        shift = 2 if y.dtype == np.uint16 else 0
        out.write(f"{f.index} {f.pts} {f.time_base}\n".encode())
        out.write(np.ascontiguousarray(a))
        out.write((y >> shift).astype(np.uint8))
        wanted.remove(f.index)
        if not wanted:
            break
    if wanted:
        raise ValueError("Missing source frames")


if __name__ == "__main__":
    main()
