"""One fresh CPU landmarker per process. No footage paths or benchmark labels."""

import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

import mediapipe as mp
import numpy as np


def verified_model():
    manifest = json.loads(Path(__file__).with_name("model.json").read_text())
    revision = manifest["revision"]
    path = Path("outputs/pose/models") / revision / manifest["name"]
    data = path.read_bytes()
    if (revision != "e356612f3ba14ec42a14f14d0d7d0a14d450de59"
            or path.name != "pose_landmarker_full.task"
            or len(data) != manifest["bytes"]
            or hashlib.sha256(data).hexdigest() != manifest["sha256"]):
        raise ValueError("Unverified model")
    return data, manifest


def points(poses):
    if not poses:
        return None
    if len(poses) != 1 or len(poses[0]) != 33:
        raise ValueError("Unexpected pose count or schema")
    return [[p.x, p.y, p.z, p.visibility, p.presence] for p in poses[0]]


def main(mode):
    start = perf_counter()
    model, manifest = verified_model()
    vision = mp.tasks.vision
    base = mp.tasks.BaseOptions
    settings = dict(num_poses=1, min_pose_detection_confidence=.5,
                    min_pose_presence_confidence=.5, min_tracking_confidence=.5,
                    output_segmentation_masks=False)
    options = vision.PoseLandmarkerOptions(
        base_options=base(model_asset_buffer=model, delegate=base.Delegate.CPU),
        running_mode=vision.RunningMode[mode], **settings)
    with vision.PoseLandmarker.create_from_options(options) as pose:
        print(json.dumps(dict(settings=settings, mode=mode, model=manifest,
                              init_s=perf_counter()-start, mediapipe=mp.__version__,
                              numpy=np.__version__, python=sys.version)), flush=True)
        stream = sys.stdin.buffer
        while header := stream.readline():
            index, ms, h, w = map(int, header.split())
            pixels = stream.read(h*w*3)
            array = np.frombuffer(pixels, np.uint8).reshape(h, w, 3)
            t = perf_counter()
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=array)
            begin = perf_counter()
            try:
                result = pose.detect(image) if mode == "IMAGE" else pose.detect_for_video(image, ms)
            except (RuntimeError, ValueError) as exc:
                response = dict(error=str(exc))
            else:
                elapsed = perf_counter()-begin
                response = dict(inference=elapsed, image=points(result.pose_landmarks),
                                world=points(result.pose_world_landmarks))
            print(json.dumps(dict(index=index, wrap=begin-t, **response)), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
