"""One CPU RTMPose process. Reads RGB frames on stdin and writes JSON lines on stdout."""

from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).with_name("models.json")


def verify(manifest=MANIFEST, root=ROOT):
    """Check the cached model files. Never download or fall back to another file."""
    models = json.loads(Path(manifest).read_text())
    for name, entry in models.items():
        path = Path(root)/entry["file"]
        if not path.is_file():
            raise ValueError(f"Missing {name} model at {path}. See 'Make a replay' in README.md")
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        if (path.stat().st_size, digest) != (entry["bytes"], entry["sha256"]):
            raise ValueError(f"Unverified {name} model at {path}")
    return {name: Path(root)/entry["file"] for name, entry in models.items()}


def load(paths):
    import cv2
    import onnxruntime as ort
    from rtmlib import RTMPose, YOLOX

    cv2.setNumThreads(1)
    factory = ort.InferenceSession

    def session(**kwargs):
        # rtmlib exposes no thread settings.
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        return factory(sess_options=options, **kwargs)

    ort.InferenceSession = session
    try:
        detector, pose = YOLOX(str(paths["det"])), RTMPose(str(paths["pose"]))
    finally:
        ort.InferenceSession = factory
    for tool in (detector, pose):
        if tool.session.get_providers() != ["CPUExecutionProvider"]:
            raise ValueError("Expected CPU inference")
    return detector, pose


def main():
    try:
        paths = verify()
        with redirect_stdout(io.StringIO()):
            detector, pose = load(paths)
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps(dict(error=str(exc))), flush=True)
        return 1
    from importlib.metadata import version

    import cv2
    import numpy as np

    print(json.dumps(dict(python=sys.version.split()[0], models=json.loads(MANIFEST.read_text()),
                          **{p: version(p) for p in ("rtmlib", "onnxruntime", "numpy",
                                                     "opencv-python")})), flush=True)
    stream = sys.stdin.buffer
    while header := stream.readline():
        index, height, width = map(int, header.split())
        pixels = np.frombuffer(stream.read(height*width*3), np.uint8)
        image = cv2.cvtColor(pixels.reshape(height, width, 3), cv2.COLOR_RGB2BGR)
        start = perf_counter()
        boxes = np.array(detector(image)).reshape(-1, 4)
        keypoints, scores = [], []
        if len(boxes):
            points, confidence = pose(image, boxes)
            if points.shape != (len(boxes), 26, 2) or confidence.shape != (len(boxes), 26):
                raise ValueError("Unexpected pose schema")
            keypoints, scores = points.tolist(), confidence.tolist()
        print(json.dumps(dict(index=index, boxes=boxes.tolist(), keypoints=keypoints,
                              scores=scores, seconds=perf_counter()-start), allow_nan=False),
              flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
