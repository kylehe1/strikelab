# Session 01 reproduction

Run from the repository root after [local setup](../README.md).

```sh
uv run --locked python -m benchmarks.verify
uv run --locked python -m benchmarks.baseline
```

The second command prints the original filename and predictions in matched, full and one-second lead order. It writes `outputs/session-01-baseline.csv` and exits unsuccessfully if any prediction disagrees with its historical value. Each run replaces that local report.

## Input provenance

The three CSVs in `session-01/` are projections of the original local review files under `footage/session-01/`. Reproduction only needs these versioned tables and the 13 original MOVs.

- `recordings.csv` preserves original identifiers, dimensions, frame counts, timing statistics and hashes from `originals/comparison.csv`. Mean fps uses the number of intervals divided by the span between first and last timestamps.
- `references.csv` joins manual x, y and half-width from `index.csv` by case-insensitive original filename with kick IDs, window boundaries and visual estimates from `originals/movement-results.csv`. These estimates came from a single review of exports mapped back to the originals. Use zero-based original frame indices. The manual regions are in 480 × 270 image coordinates and only apply to this historical experiment.
- `expected-baseline.csv` contains the three archived detector predictions per recording from `originals/movement-results.csv`. They are used for comparison only.

## Frozen method

Decode each file once in presentation order. Use PyAV to reformat each frame to 480 × 270 gray. Copy the square from center minus half-width inclusive to center plus half-width exclusive along both axes. Keep just those patches and timestamps for the current recording.

| Mode | First frame | End (exclusive) |
| --- | --- | --- |
| matched | start_inclusive | end_exclusive |
| full | 0 | decoded frame count |
| one_second_lead | First timestamp at or after visual frame PTS time minus one second | decoded frame count |

For each window independently, compute the pixelwise median of its first 15 patches. Starting at the window's first frame, find the first pair of consecutive patches each with mean absolute difference from that median strictly above 22 on the 0–255 scale. Return the first frame of the pair or `miss`. Signed error is predicted frame minus visual frame.

The matched and lead windows use prior event information. All modes use a manually supplied region. A successful replay includes early triggers and misses. Agreement with provisional first visible displacement labels is a separate metric from reproduction. These results do not establish contact time or generalization to unseen recordings.
