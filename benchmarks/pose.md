# MediaPipe Full feasibility gate

This is an opt-in Session 01 benchmark. Only Kick 04 was cleared for initial evaluation. The model lost foot identity during the visible swing. The gate to 05 and 02 remains closed. The main StrikeLab CLI and default preparation rules are independent of these experiments.

## Reproduction

Use Python 3.12 and uv from the repository root. Run the existing original analysis first if the saved `outputs/analysis/IMG_2800.MOV.json` timeline is absent. Use a new ignored run directory each time. Preserve the original MOV and all previous outputs.

The isolated worker requires the approved [Full bundle](https://huggingface.co/litert-community/MediaPipe-PoseLandmarker-Full/blob/e356612f3ba14ec42a14f14d0d7d0a14d450de59/README.md) at `outputs/pose/models/e356612f3ba14ec42a14f14d0d7d0a14d450de59/pose_landmarker_full.task`. See the [pinned artifact manifest](../experiments/pose/model.json) for provenance, Apache-2.0 license, size and published SHA-256. The worker checks the cached bytes before loading. It never downloads a model or falls back to another path. A similarly named numbered Google object had a different digest.

```sh
uv sync --locked --project experiments/pose
uv pip check --python experiments/pose/.venv/bin/python
d=outputs/pose/new-pilot/04
uv run --locked python -m benchmarks.pose_review 4 "$d"
for mode in IMAGE VIDEO; do
  uv run --locked python -m benchmarks.pose 4 "$mode" "$d/$mode"
done
for mode in IMAGE VIDEO; do
  uv run --locked python -m benchmarks.pose 4 "$mode" "$d/$mode-repeat"
done
uv run --locked python -m benchmarks.pose_review 4 "$d" --compare
uv run --locked python -m benchmarks.pose_review 4 "$d" --render
uv run --locked python -m pytest -q
```

Run each invocation separately to measure per-process peak memory. The first review command creates clean, native-resolution references and 2× crops. Give reviewers only `blind/` and follow the [annotation instructions](pose-labels.md). Keep labels local. Twelve distinct phase samples overlap six of the 25 exact-PTS frames within ±50 ms of first visible displacement. The 31 unique frames therefore require at most 186 foot annotations. Phase samples are approximate visual choices, not independent measurements of limb position or contact.

## Observation contract

The decoder uses the original hash-checked MOV in presentation order. Only upright 1920 × 1080 limited-range 8-bit BT.709 is accepted. PyAV converts to full RGB24 with the BT.709 matrix. No resizing, tone mapping or manual region enters inference. Each synchronous worker receives one RGB image at a time with an index and separately rounded millisecond timestamp. API calls in IMAGE mode ignore that timestamp. VIDEO requires strict increase. No ball labels or predictions enter the worker. Only the review process joins the saved timeline and visual anchor. Source frame 2533 denotes first visible ball displacement.

One CPU process per recording and mode isolates PyAV from the worker's OpenCV distribution. Settings are one pose, detection, presence and tracking thresholds 0.5, segmentation off. The [v1.5.0 graph](https://github.com/google-ai-edge/mediapipe/blob/v1.5.0/mediapipe/tasks/cc/vision/pose_landmarker/pose_landmarker_graph.cc) reuses tracked regions and enables [internal smoothing](https://github.com/google-ai-edge/mediapipe/blob/v1.5.0/mediapipe/tasks/cc/vision/pose_landmarker/pose_landmarks_detector_graph.cc) for single-pose VIDEO. No external smoothing or corrections are applied.

Each mode has a config JSON with rational time base, source and model identity, versions, command, settings, errors, processing costs and peak RSS (bytes on macOS). The NPZ file holds zero-based index, integer pts, rounded ms, API image and world observations in 33 × (x,y,z,visibility,presence) order, unclipped xy pixels, outside flags, detected mask and per-frame timing columns in config order. Missing observations use NaN. Decode measures time waiting for the next frame with threaded decoding. IPC includes protocol, copying, serialization and scheduling. Neither measures kinematic lag.

## Interpretation

- `repeat.json` compares all observation arrays except timing. `review/availability.csv` contains whole-clip, critical ±250 ms, strike ±50 ms and individual phase samples. Any pose means API return. Other rows require finite values, in-frame coordinates and visibility and presence both at least 0.5. Body16 includes shoulders, elbows, wrists, hips, knees, ankles, heels and forefeet bilaterally. Feet6 requires both ankles, heels and forefeet. Gap time ends at the next PTS or the last observed PTS at end of file.
- `review/screen.json` records misses, median adjacent pixel motion during a stance window from −2.0 to −1.75 seconds and potential foot exchanges. The order is left/right ankle, left/right heel, left/right forefoot. The exchange screen flags when swapping sides more than halves mean adjacent travel across the six points. It misses gradual and sustained errors. Inspect all critical sheets.
- Sheets show source, IMAGE and VIDEO. Cyan represents anatomical left, orange right, hollow circles indicate lower scores. The lossless APNG uses source PTS nearest a 20 Hz presentation clock, slowed to quarter speed over ±250 ms. Verify frame indices against `motion.json`. Diagnostics are never measurement inputs.

On the inspected kick the presumed right kicking foot visibly trails the left plant foot before the legs cross. Both modes at times attach right landmarks to the supporting shoe despite high visibility. This is a qualitative visual finding. Confidence, nearby frame agreement and smooth trajectories cannot establish anatomical correctness. Independent point accuracy, visible-joint coverage and lag require blind labels. No model adoption or change to frame sampling follows from this gate.

## Heavy IMAGE comparison

Separate, opt-in Kick 04 test. Requires the original pilot, frozen ankle packet, selection, Kyle export and score-kyle-01 inputs under ignored outputs. The [Heavy manifest](../experiments/pose/heavy.json) pins the unmodified LiteRT Community BlazePose GHUM Heavy bundle and its Apache-2.0 model card. See the [Apache license](https://www.apache.org/licenses/LICENSE-2.0). Place only that verified file under `outputs/pose/models/<revision>/`. No automatic downloads. Use a fresh sibling directory for each separately authorized experiment.

```sh
d=outputs/pose/ankle-review/heavy-01
.venv/bin/python -m benchmarks.heavy "$d"
.venv/bin/python -m benchmarks.heavy_review "$d"
```

The first command verifies the pilot timeline and packet against original RGB through the final selected frame. It sends only the ten selected native frames to each of two new CPU workers, using the Full IMAGE settings. The second command verifies frozen hashes, checks 80 saved distances, scores the unmodified first pass and renders matched crops for display only. Output columns IMAGE and VIDEO refer to Full. HEAVY is IMAGE. Crosses indicate reference points and rings show estimates. Cyan is anatomical left and orange is right.

Keep the reference fixed for exchanged errors. Positive gain means Full IMAGE error minus candidate error. One ball diameter is 104 native pixels. At a nearest-side distance difference of 6 px or less, identity is unresolved. Compare nearest distances to one quarter of reference separation and report one fifth as sensitivity. Both within range on the correct sides is same, both reversed is reversal, both beyond range is misplaced, and other resolved pairs are mixed. Inspect the person visually.

All conditions are required for proposing independent validation on a separate sample.

- Correct athlete and 20/20 valid in-frame ankles.
- Six focus frames with right median at most half of Full IMAGE, at least four right gains strictly above 6 px, and no right regression over 6 px.
- At least four focus pairs near the correct references, with no new robust wrong-side preference on a previously correct side.
- No increase in focus left or either four-control median. No left or control-right regression over 6 px.

The Heavy run failed the control requirements, including a 253.2 px right regression on frame 2566. No adoption or further recordings follow from this result.
