# StrikeLab

StrikeLab analyzes an untrimmed MOV on the local CPU. It estimates the stationary ball location and first visible displacement during one intended kick. No manual regions, labels, network services or model weights are required for analysis.

[Video analysis research and proposed proof of concept](video-analysis.md)

## Local setup

Use uv (tested with 0.13.17) from the repository root. The lockfile targets Python 3.12. Use original recordings with an approximately fixed camera, a textured ball and visible turf before and after the kick.

```sh
uv sync --locked
uv run --locked python -m pytest
```

## Analyze a recording or directory

```sh
uv run --locked python -m strikelab footage/session-01/originals/IMG_2802.MOV -o outputs/single
uv run --locked python -m strikelab footage/session-01/originals
```

Replace the example path with any local MOV or folder containing MOVs. Folder scans are nonrecursive. Outputs default to `outputs/analysis/`. Reusing an output folder replaces matching files. Keep personal results under the ignored `outputs/` directory.

- Each recording gets a JSON report and PNG diagnostic. A directory also gets `review.png`. The three panels show the last supported stationary frame, predicted onset and next frame. Cyan marks the original ball circle and gold marks the central analysis region. The overlays stay fixed to show departure.
- JSON stores the native pixel coordinates, zero-based frame indices and full presentation timeline. Multiply each integer in `video.pts` by the rational `video.time_base` for source seconds. The time of visible displacement can differ from foot contact.
- `confirmed` means the appearance and translation checks passed without ambiguity flags. `uncertain` retains a prediction for review. `miss` means no supported event. `error` indicates an input or processing problem. Check `warnings` and `reason`. Input errors produce a nonzero exit after processing the remaining files.
- The first pass samples at 5 Hz in a temporary directory and the second examines the selected region at every source frame. The decoder runs separately from OpenCV to avoid macOS FFmpeg library conflicts. Allow roughly 10 MiB of temporary disk per second of 1080p footage. The analysis assumes stable dimensions divisible by four and enough margin around the ball.

Camera pans, occlusion, featureless balls, busy backgrounds and several plausible placements can cause misses or wrong selections. Leave several seconds before and after the intended kick. The pipeline does not estimate physical contact, speed or pose.

## Session 01 regression checks

For the original Session 01 files under `footage/session-01/originals/`, run `uv run --locked python -m benchmarks.verify` first. This checks hashes, dimensions, counts and timing. The [integrated benchmark](benchmarks/README.md#end-to-end-evaluation) scores saved results separately. All reference labels reside outside the analysis package.

## Historical benchmark

[Reproduce Session 01](benchmarks/README.md) with the verified originals.

```sh
uv run --locked python -m benchmarks.baseline
```

This replays the manual-region detector, including its historical failures. The original algorithm remains available for regression testing.

## Movement at a known location

Run `uv run --locked python -m benchmarks.movement` on the complete originals. The [method and limitations](benchmarks/README.md#known-location-movement) explain when a candidate needs review. Output stays in `outputs/session-01-movement.csv`.

## Automatic stationary ball localization

Run the [Step 4 benchmark](benchmarks/README.md#automatic-localization) independently of movement detection. It searches the full image across the recording and reports candidate positions in original pixels.

```sh
uv run --locked python -m benchmarks.sample
uv run --locked python -m benchmarks.localization
```

Review `outputs/localization/review.png` and `outputs/localization/results.csv`. All sampled images and generated diagnostics stay local.
