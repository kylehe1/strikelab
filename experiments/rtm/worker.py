"""One RTMPose process, on the Mac's graphics chip when it works and the CPU otherwise. Reads RGB frames on stdin and writes JSON lines on stdout."""

from contextlib import contextmanager, redirect_stdout
import hashlib
import io
import json
import os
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
            raise ValueError(f"Missing {name} model at {path}. See 'One-time setup' in DEVELOPING.md")
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        if (path.stat().st_size, digest) != (entry["bytes"], entry["sha256"]):
            raise ValueError(f"Unverified {name} model at {path}")
    return {name: Path(root)/entry["file"] for name, entry in models.items()}


def gpu(**more):
    return [("CoreMLExecutionProvider", dict(ModelFormat="MLProgram", MLComputeUnits="CPUAndGPU",
                                             **more)), "CPUExecutionProvider"]


# Core ML cannot take an empty list of people, so that part of the detector stays on the CPU.
GPU = [gpu(RequireStaticInputShapes="1"), gpu()]


@contextmanager
def quiet():
    """Core ML prints harmless notes straight to the terminal while it loads a model."""
    keep = os.dup(2)
    with open(os.devnull, "w") as nowhere:
        os.dup2(nowhere.fileno(), 2)
    try:
        yield
    finally:
        os.dup2(keep, 2)
        os.close(keep)


def cpu(paths):
    return load(paths, [["CPUExecutionProvider"]]*2), "cpu"


def warm(paths):
    """Return the models and the device they run on, after one trial picture."""
    import numpy as np
    import onnxruntime as ort

    if "CoreMLExecutionProvider" in ort.get_available_providers():
        try:
            with quiet():
                tools = load(paths, GPU)
                blank = np.zeros((1080, 1920, 3), np.uint8)
                tools[0](blank), tools[1](blank, [[600, 200, 1000, 900]])
            return tools, "gpu"
        except Exception:  # Any failure here means this Mac cannot use it.
            pass
    return cpu(paths)


def load(paths, devices):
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
        return factory(sess_options=options, **{**kwargs, "providers": wanted.pop(0)})

    wanted = list(devices)
    ort.InferenceSession = session
    try:
        detector, pose = YOLOX(str(paths["det"])), RTMPose(str(paths["pose"]))
    finally:
        ort.InferenceSession = factory
    for tool, device in zip((detector, pose), devices):
        if len(tool.session.get_providers()) != len(device):
            raise ValueError("The requested device was not used")
    return detector, pose


def look(detector, pose, image):
    import numpy as np

    boxes = np.array(detector(image)).reshape(-1, 4)
    return boxes, *(pose(image, boxes) if len(boxes) else (None, None))


def main():
    try:
        paths = verify()
        with redirect_stdout(io.StringIO()):
            (detector, pose), device = warm(paths)
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps(dict(error=str(exc))), flush=True)
        return 1
    from importlib.metadata import version

    import cv2
    import numpy as np

    print(json.dumps(dict(python=sys.version.split()[0], device=device,
                          models=json.loads(MANIFEST.read_text()),
                          **{p: version(p) for p in ("rtmlib", "onnxruntime", "numpy",
                                                     "opencv-python")})), flush=True)
    stream = sys.stdin.buffer
    while header := stream.readline():
        index, height, width = map(int, header.split())
        pixels = np.frombuffer(stream.read(height*width*3), np.uint8)
        image = cv2.cvtColor(pixels.reshape(height, width, 3), cv2.COLOR_RGB2BGR)
        start = perf_counter()
        try:
            boxes, points, confidence = look(detector, pose, image)
        except Exception:
            if device == "cpu":
                raise
            with redirect_stdout(io.StringIO()):
                (detector, pose), device = cpu(paths)
            boxes, points, confidence = look(detector, pose, image)
        keypoints, scores = [], []
        if len(boxes):
            if points.shape != (len(boxes), 26, 2) or confidence.shape != (len(boxes), 26):
                raise ValueError("Unexpected pose schema")
            keypoints, scores = points.tolist(), confidence.tolist()
        print(json.dumps(dict(index=index, boxes=boxes.tolist(), keypoints=keypoints,
                              scores=scores, seconds=perf_counter()-start), allow_nan=False),
              flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
