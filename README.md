# StrikeLab

StrikeLab explores how recorded soccer kicks can support technique analysis and actionable coaching feedback.

[Video analysis research and proposed proof of concept](video-analysis.md)

## Local setup

Use uv (tested with 0.13.17) from the repository root. The lockfile targets Python 3.12. The original MOV files stay local in `footage/session-01/originals/`.

```sh
uv sync --locked
uv run --locked python -m pytest
uv run --locked python -m benchmarks.verify
```

Verification checks SHA-256, decoded frame count, native dimensions, strictly increasing presentation timestamps and recorded frame interval statistics. The decoder yields every frame with its original PTS and rational time base. Coordinates use native image pixels with the origin at the top left.

On macOS, importing PyAV and OpenCV together can emit duplicate Objective-C class warnings from bundled FFmpeg libraries. The verification and historical benchmark paths use PyAV without importing OpenCV.

## Historical benchmark

[Reproduce Session 01](benchmarks/README.md) with the verified originals.

```sh
uv run --locked python -m benchmarks.baseline
```

This replays the manual-region detector, including its historical failures. The original algorithm remains available for regression testing.

## Movement at a known location

Run `uv run --locked python -m benchmarks.movement` on the complete originals. The [method and limitations](benchmarks/README.md#known-location-movement) explain when a candidate needs review. Output stays in `outputs/session-01-movement.csv`. Automatic localization remains future work.

## Automatic stationary ball localization

Run the [Step 4 benchmark](benchmarks/README.md#automatic-localization) independently of movement detection. It searches the full image across the recording and reports candidate positions in original pixels.

```sh
uv run --locked python -m benchmarks.sample
uv run --locked python -m benchmarks.localization
```

Review `outputs/localization/review.png` and `outputs/localization/results.csv`. All sampled images and generated diagnostics stay local.
