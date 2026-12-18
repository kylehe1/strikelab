# Milestone 1.5 window comparison

Session 01 only. All 13 originals remain authoritative. Every decision needs human review. The benchmark is separate from normal preparation.

## Recommendation

Keep A as the default pending independent review. For assisted preparation, review C first with B as a fallback when C loses replay confidence or appears too short. Retain the original whenever coverage remains unresolved. On the seven visually screened recordings this combination would save 69.0% of bytes. The six holds account for 460.11 MB, so even removing every byte from the screened set could save only 60.1% session-wide. A second session with long, curved, lateral and backward approaches, repeated placements, multiple kicks, moving cameras and no-kick controls is needed before changing defaults.

## What changed

A starts with 5 s before displacement and 3 s after. Its 5 Hz whole-image activity mask needs three quiet intervals in a row to stop expanding each edge. A return walk, shadows or a retreat can extend the selection to the source edge. On its eight accepted recordings this added 3.72 s on average before another 1.07 s for safe packet cuts. Five untouched sources contributed 371.16 MB to the 885.64 MB working set.

B (4 + 2 s) and C (3 + 1.5 s) round outwards in source presentation time. Each edge gets one 250 ms extension if an active survey interval intersects the surrounding ±400 ms. This spans two sampling intervals each way. These are experimental margins, with no claim of identifying the athlete. Survey flags carry no direction. In the rear views the athlete enters late, and in close views the torso or feet disappear. Image-plane motion toward a ball cannot rule out a placement, and sideways or backward steps can initiate an approach. No direction classifier was trained or assumed. All active edges require visual screening, as do quiet ones.

The table averages **proposals over all 13**, even blocked cuts. Time is in seconds. The raw interval includes rounding and the final sampled frame. Keyframe overhead includes closing the decode group. Estimated bytes use measured video payload plus a nominal 128 kb/s audio allowance, excluding container overhead.

| Strategy | Raw | Activity added | Alignment added | Aligned | All proposals MB, unsafe to adopt |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 8.010 | 5.354 | 0.779 | 14.143 | 839.46 |
| B | 6.009 | 0.442 | 0.940 | 7.392 | 455.79 |
| C | 4.509 | 0.462 | 0.998 | 5.968 | 368.11 |

Confidence and coverage holds dominate remaining costs. Keyframe alignment adds about twice the new guard time. Starting at an arbitrary inter-frame picture may lose decoding references. Re-encoding edges could shorten clips but would change payloads and complicate timing and HDR verification. No transcoding was used for native copies.

## Verified working sets

Use original bytes, duration and frame count for every rejected or untested cut. MB are decimal. Verified MB counts only passing native trials, including temporary comparison files. Frame reduction estimates potential per-frame pose work at native rate. It excludes preparation overhead and assumes equal work per frame.

| Strategy | Pass | Verified MB | Working MB | Savings | Seconds | Frames | Frame reduction | Savings on same seven screened sources |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | — | — | 1152.15 | — | 250.09 | 42486 | — | — |
| A | 8 | 514.48 | 885.64 | 23.13% | 197.49 | 33128 | 22.03% | 35.55% |
| B | 6 | 232.81 | 769.95 | 33.17% | 176.94 | 28532 | 32.84% | 55.23% |
| C | 6 | 165.61 | 738.51 | 35.90% | 161.40 | 27371 | 35.58% | 59.77% |
| Shortest passing B/C | 7 | 214.39 | 674.50 | 41.46% | 151.61 | 25022 | 41.11% | 69.02% |

Each cell below gives seconds / frames / MB. Full means use the original. The last three columns include even rejected proposals. The two additions are activity + keyframe seconds. The machine-readable reports include all source indices, timestamps, bytes and padding for each side.

| Kick | Original | A | B | C | B additions | C additions | C proposed s |
| --- | --- | --- | --- | --- | --- | --- | ---: |
| 01 | 26.34/1580/46.28 | Full | Full | Full | 0.50+0.90 | 0.50+1.47 | 6.49 |
| 02 | 27.55/3305/90.83 | 16.42/1969/52.39 | 7.71/925/24.37 | 5.78/693/18.38 | 0.50+1.20 | 0.50+0.77 | 5.78 |
| 03 | 23.30/2795/77.03 | 10.61/1273/33.87 | Full | 5.78/693/18.30 | 0.50+0.23 | 0.50+0.77 | 5.78 |
| 04 | 18.48/4434/117.62 | 13.76/3301/85.28 | 7.86/1885/49.16 | 5.89/1413/37.08 | 0.50+1.35 | 0.50+0.88 | 5.89 |
| 05 | 21.98/5272/140.14 | 12.78/3065/79.39 | 6.87/1649/42.76 | 5.89/1413/36.65 | 0.25+0.62 | 0.50+0.88 | 5.89 |
| 06 | 17.65/4234/112.79 | 11.79/2829/73.51 | 7.86/1885/48.78 | Full | 0.50+1.35 | 0.50+0.88 | 5.89 |
| 07 | 17.39/2086/57.34 | Full | Full | Full | 0.50+0.23 | 0.50+0.77 | 5.78 |
| 08 | 20.38/2444/67.51 | Full | Full | Full | 0.50+1.20 | 0.25+1.02 | 5.78 |
| 09 | 14.07/3376/90.92 | Full | Full | Full | 0.50+0.37 | 0.50+0.88 | 5.89 |
| 10 | 17.85/2141/59.37 | 14.48/1737/46.50 | 7.71/925/24.85 | 5.78/693/18.41 | 0.50+1.20 | 0.50+0.77 | 5.78 |
| 11 | 14.53/3486/94.27 | 11.79/2829/75.04 | 6.87/1649/42.89 | 5.89/1413/36.78 | 0.25+0.62 | 0.50+0.88 | 5.89 |
| 12 | 13.70/3287/88.95 | 10.81/2593/68.49 | Full | Full | 0.25+1.60 | 0.25+1.13 | 5.89 |
| 13 | 16.86/4046/109.10 | Full | Full | Full | 0.50+1.35 | 0.50+1.87 | 6.87 |

## Visual screening of C

All 13 require human review. Safe means visually suitable for a provisional trial only. B covers the same core with wider margins in this run. The observations use full-frame sheets, sampled sequences around the edges and additional frames from the motion previews. Y means the visible phase appears inside the interval. ? marks insufficient visibility. Strike denotes the interaction interval, without asserting physical contact at any particular frame. The immediate ball departure is inside every proposed interval, with trajectory visibility limited by framing. No clear loss of useful source motion was seen on the seven screened cuts.

| Kick | Approach | Backswing | Plant | Strike | Follow-through | Recovery | Assessment and residual setup or possible loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 01 | Y | Y | Y | Y | Y | Y | Retain original. Settling steps retained. Candidate departures at 132 and 750. Earlier event excluded by C and unresolved. |
| 02 | Y | Y | Y | Y | Y | Y | Safe. Backward setup ends before the weight shift. Turn follows landing. |
| 03 | Y | Y | Y | Y | Y | Y | Safe. Stance and pause retained. Later walk is expendable. B failed replay. |
| 04 | Y | Y | Y | Y | Y | Y | Safe. Last retreat, pause, approach and balance step visible before exit. |
| 05 | Y | Y | Y | Y | Y | Y | Safe. Some walk-back remains. Recovers before leaving right. |
| 06 | Y | Y | Y | Y | Y | Y | Safe visually. Retreat ends before approach. Arms still balancing near +1 s. Use verified B for review because C failed replay. |
| 07 | ? | Y | Y | Y | Y | Y | Retain original. Empty foreground before late entry. Competing placement and departures at 506 and 1104. C drops earlier evidence. |
| 08 | ? | Y | Y | Y | Y | Y | Insufficient evidence. Empty lead and cropped rear entry. A ran to both source edges. C could save space but cannot establish the starting stance. |
| 09 | ? | Y | Y | Y | Y | Y | Retain original. Late entry after empty lead. Initial approach obscured and translation uncertain. |
| 10 | Y | Y | Y | Y | Y | Y | Safe. Stance held. Landing before right exit. C replay confidence 0.506 merits extra review. |
| 11 | Y | Y | Y | Y | Y | Y | Safe. Stance and first recovery visible before exit. Later recovery outside camera view. |
| 12 | ? | Y | Y | Y | ? | ? | Potentially too aggressive. Raw start misses earlier left-edge movement. Alignment restores some retreat, but stance, swing extent and recovery are cropped. Hold B and C. |
| 13 | ? | Y | Y | Y | Y | ? | Retain original. Final adjustment visible but close crop limits stance and balance assessment. Source localization 0.449. |

Kicks 01 and 07 might include distractors. Removing the ambiguity check would discard evidence needed to resolve that question. Kick 08 shows a cost of the quiet guard, but absent stance evidence prevents clearance. No historical hold was relaxed. Pose-based visibility, sustained approach direction, weight transfer, landing and recovery boundaries should wait for Milestone 2.

## Integrity and reproducibility

Original SHA-256 checks passed for 13 files. A reproduced all 13 proposed ranges and all eight stored native hashes matched. B and C each attempted seven native exports. All 14 decoded completely with source-relative PTS and matching displacement indices. B on 03 mapped to frame 1090 but scored 0.420. C on 06 mapped to 2106 but scored 0.469. Both fell below 0.50. The survey is sampled relative to clip start and support depends on available context. These results demonstrate sensitivity to the interval, without isolating a single cause. Keep both failures. No thresholds changed.

The existing [packet checks and metadata limits](README.md#conservative-preparation) apply. Video and primary AAC payloads and timing, orientation, format and color fields are checked. Auxiliary spatial audio, sensor and location data and all proprietary HDR metadata cannot be assumed to survive. Native spatial coordinates and inter-frame timing are unchanged. Use the original for archival purposes. No slow-motion copies were requested. Future playback speed can be selected at viewing time.

64 tests passed including 10 new cases. Direction cases exercise the same activity flags because this guard does not classify direction. Historical 39/39, Step 3 CSV identical, Step 4 cached survey rerun 13/13 with matching tables and image checksums. Fresh Milestone 1 analysis matched all 13 saved results excluding elapsed time, with identical preparation departure lists. All 39 window records reproduced and the seven kept clips matched by SHA-256. With source audits available, trials took about 48 s and review rendering 58 s locally.

### Repeat locally

Use the original Session 01 files, matching Milestone 1 JSON in `outputs/analysis/` and the preserved default preparation report. Substitute your local run path. Use a fresh folder under `outputs/` for each configuration.

```sh
base=outputs/prepared/run-svwy7vfr/report.json
out=outputs/window-repeat
uv run --locked python -m benchmarks.windows "$base" "$out"
uv run --locked python -m benchmarks.window_review "$out/estimates.json"
# After visual screening, supply a local JSON file as described below.
uv run --locked python -m benchmarks.windows "$base" "$out" --review "$out/screen.json"
```

Use identical options for both passes. C accepts `--before 3 --after 1.5` and both shorter proposals use `--padding 0.25`. The estimate pass saves the analysis and guard evidence for reuse. The second pass rejects changed estimates. For the provisional trial list use a JSON object mapping reviewed filenames to the string `"safe"`. Unlisted files stay full. The screened set here was 02–06, 10 and 11. This list never enters detection. Only the shortest passing candidate is kept per source. The benchmark grants no approval to replace originals.

The local review folder is `outputs/refinement/`. Open `overview.png`, then `kick-01.png` through `kick-13.png` and corresponding `.apng` animations in an animation-capable viewer. IN is the raw target, EXTRA the outward extension, OUT the excluded region. All refer to proposals even for holds. Sheets show inclusive indices. CSV stop is exclusive. Animations sample 79 images at 12 Hz around each event, with source times shown. They are low-resolution diagnostics only. To refresh the labels after trials, run the review command with `verified.json` in place of `estimates.json`. It regenerates the diagnostic images in that experiment folder. The repeat run here also saved `reproduced.csv` and `reproduced.json` with replay scores and hashes.

### Disk accounting

Actual space freed was zero. New retained native files total 214.39 MB (C 165.61 MB plus B 48.78 MB). Sheets use 49.68 MB and animations 100.94 MB. Including reports, the experiment occupies about 365.45 MB plus 50.22 MB of separate regression and inspection work under `outputs/window-check/`. Temporary trial files are excluded.

Existing regenerable candidates include the Step 4 localization folder (2646.78 MB including diagnostics), optional A playback (512.32 MB), and repeat diagnostics (about 5 MiB). Older numbered NPZ files total 391.90 MB. Confirm their scratch provenance before cleanup. Preserve A native copies (514.48 MB), its reports and all originals. No pre-existing files were removed.
