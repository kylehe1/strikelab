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

## Known-location movement

Run `uv run --locked python -m benchmarks.movement` after verification. This decodes every original frame once and overwrites the local report in `outputs/session-01-movement.csv`. Only the path and manual region enter analysis. The evaluation function uses the mapped visual and archived full-recording prediction to compute signed errors. Timestamp columns contain exact rational seconds. Millisecond differences use decoded timestamps.

1. Multiply manual coordinates and half-width by four for the original 1920 × 1080 frames. Sample a 96 × 96 neighborhood spanning six half-widths using the luma plane. Each 16 sample steps correspond to one supplied half-width. Store crops for one recording at a time.
2. Subtract local brightness in nine tiles across the central 48 × 48 area. Flag a possible onset when at least five tiles change by more than 12 mean absolute intensity levels and at least three change again on the next frame.
3. Require a textured stationary interval 350 to 50 ms before the candidate. Compare tiles to their temporal median. Require texture standard deviation of at least 20 and 90th-percentile deviation at most one quarter of that texture. The reported stable bounds describe the interval checked, not the instant the player first placed the ball.
4. Match nine small patches from the stationary median to the candidate. Search nearby first, expanding for fast motion. Two agreeing shifts within two normalized samples support translation. Reject shifts under three samples as jitter. Three matching corner shifts indicate camera motion and reset the stationarity check. Without matching displacement, retain only widespread changes across at least seven tiles on both transitions and mark them uncertain.
5. Check for sustained loss of ball texture from 250 to 550 ms after onset. Median texture must fall below 90% of the reference. Confirmation records the first frame at or beyond the end of this check. Earlier candidates remain available. The evaluator chooses the last qualifying departure under the assumption of a single intended kick after setup.

### Session 01 findings

All 13 candidate times were within one frame, including 11 exact. Kicks 09 and 11 were one frame early. Kicks 01, 08 and 09 had uncertain motion evidence. Requiring matched translation leaves 10/13 within tolerance and 9/13 exact. Treat these as development results on previously inspected clips.

A single central patch stayed fixed on the field stripe in Kick 06. Using the preceding frame also gave inconsistent local matches during shoe overlap. The stationary median supported two agreeing translations at frame 2106. An early trial based on tile changes alone fired one frame early on five recordings. A synthetic camera pan initially retriggered after the first rejected frame. Requiring fresh stationary evidence after camera motion fixed that case.

### Limits

The texture drop assumes a patterned object leaving a simpler background. A smooth ball, highly textured turf, persistent occlusion, abrupt camera pan or strongly changing light can defeat this rule. A later unrelated departure can supersede the intended kick. Repositioning outside the supplied neighborhood requires a new region. The detector does not infer intent or physical contact. Check fresh untrimmed clips with repeated placements and no-kick controls before changing thresholds or claiming accuracy.

## Automatic localization

Run from the repository root after verifying the originals. Allow about 2.5 GiB for local samples. Run both commands again if the recordings change.

```sh
uv run --locked python -m benchmarks.sample
uv run --locked python -m benchmarks.localization
```

The first process uses PyAV and decodes every source frame. Starting at the first PTS, each 200 ms interval contributes the first available frame at or after its boundary. The local NPZ contains native grayscale samples, source indices, PTS, time base and decoded count. The second process uses OpenCV and NumPy. This keeps the two FFmpeg builds apart during analysis and lets us repeat scoring without decoding again.

### Definition of success

The selected stationary span must include the annotated sample. Center distance must be at most 10% of the reference diameter and absolute radius error at most 20% of the reference radius. Both allow about one fifth of a radius for outline uncertainty while keeping the estimated center well within the ball. All three checks must pass. Missing predictions fail. Low-confidence predictions count if geometrically correct and carry a separate review flag.

[balls.csv](session-01/balls.csv) has one visual outline estimate per recording. For review only, the earlier manual regions and visual event estimates helped find a clear sample about 0.55 s before displacement. Center and radius were read from enlarged native crops with grid marks and checked with circle overlays. These are single-review estimates with several pixels of possible uncertainty. They do not validate every frame or the exact start of stationarity. The detector receives only image arrays.

### Method

- Search every 5 Hz observation with enough history and future support at quarter width and height. Compare against samples two and five seconds later to reveal departing objects even if the player temporarily obscures the background.
- Threshold blurred absolute differences and close small gaps. Distance-transform peaks find circles inside changed regions, including shapes joined to thin shadows. Sample an outer ring for circularity and inner rings for texture loss. No color, expected ball diameter, position or direction is supplied.
- Require a stable patch over preceding observations. Associate nearby centers and radii across samples and keep the strongest vote per sample. Require three votes. Extend each stationary span by comparing brightness-centered patches to a representative observation, bridging up to two missing samples.
- Use median center and radius mapped back to native pixels. Confidence is median shape-weighted texture loss divided by 50, multiplied by supporting samples divided by 10, with each factor capped at one. It ranks hypotheses and has no probability calibration. Prefer a later nonoverlapping placement with at least 80% of the best score. Flag scores below 0.5 or a runner-up within 20% of the selected score.
- Span endpoints are sampled bounds. The 5 Hz search does not resolve kick timing. No Step 3 features or predictions enter localization.

### Session 01 observations

Hough circles produced substantial background clutter. Whole-contour circularity missed objects joined to shadows. The shorter comparison alone favored background clutter in Kick 08 while the player obscured the vacated patch. A second lag improved visibility. Synthetic repositioning initially favored the first placement on tied scores, motivating the later-placement rule.

The selected candidate passed in all 13 recordings. Mean center error was 3.15 px (2.95% of diameter). Mean absolute radius error was 1.38 px (2.15%). Kick 13 triggered review. A midpoint visual check of 13 secondary tracks found 11 apparent background or shadow matches, an earlier ball position in Kick 07 and a duplicate in Kick 08. This development set contains no independently labeled negative recordings.

All local products are under `outputs/localization/`. The results CSV shows signed radius errors. The tracks CSV lists all candidates, inclusive sampled endpoints and exact rational seconds. The review sheet and native kick PNGs use orange solid circles for labels and cyan dashed circles for estimates.

### Limits

Requires a near-fixed camera, a visible textured ball that eventually leaves the region, enough lead and follow-through footage, and a less textured background afterward. The five-pixel distance minimum at quarter scale gives a practical lower radius around 20 native pixels. Inputs use dimensions divisible by four. Adjacent objects, lighting changes, small balls, long occlusions and competing placements can cause misses or false selections. A stationary ball that never departs can be missed by design. The benchmark provides no evidence of generalization to new sessions.

## End-to-end evaluation

Session 01 is a development and regression set. Keep the original component benchmarks separate from the CLI. From the repository root with the verified originals, run the following commands.

```sh
uv run --locked python -m benchmarks.baseline
uv run --locked python -m benchmarks.movement
uv run --locked python -m benchmarks.sample
uv run --locked python -m benchmarks.localization
uv run --locked python -m strikelab footage/session-01/originals
uv run --locked python -m strikelab footage/session-01/originals -o outputs/repeat
uv run --locked python -m benchmarks.integrated --repeat outputs/repeat --sizes
```

The two CLI runs consume MOVs alone. The evaluator reads saved predictions, joins visual labels and writes `outputs/analysis/comparison.csv`. Omit `--repeat` to skip equality checks. Comparison excludes processing duration and checks the full JSON timeline and all PNG bytes. Omit `--sizes` to skip the extra decode for the three size trials. Timing errors use the signed difference of source presentation timestamps, with positive values indicating delay. Errors outside ±1 frame count as early or late failures. Misses stay in all agreement denominators and have no numeric timing error.

### Integration rules

1. Run the Step 4 search over the full video. Retain the highest-ranked placement after its repositioning rule. Record its sampled bounds, native center and radius, support and competing score. Never switch to a weaker placement based on the reference or on the movement result.
2. Round native x and y and 0.625 times radius to the nearest integer. The half-width is the scale used by Step 3. Its central tiles collectively span three half-widths. At this scale they cover about 94% of the estimated ball diameter. The surrounding six-half-width crop includes background for camera motion checks.
3. Decode all frames again, checking every PTS and time base against the first pass. Run Step 3 unchanged. Accept departures whose verified stationary interval ends at or after the selected placement starts and whose onset falls within 600 ms of its last sampled observation. This allows for the 200 ms sampling interval plus two obscured samples. Use the last compatible departure and warn if several qualify.
4. For reporting only, extend the verified stationary window up to the last consecutive match before onset. Stop when a majority of the nine brightness-centered tiles differs from its stationary median by more than 12 intensity levels. Occlusion can leave a gap between last supported stationarity and onset. Confirmation records when the later texture check completes.
5. Flag low localization scores, close competing scores, multiple compatible departures or weak translation evidence as uncertain. The scores are heuristic. No ball, inadequate frame margins or missing compatible movement produce a miss with a reason. The pipeline cannot determine intent when several actions are plausible.

### Region size experiment

Ratios apply to estimated radius, with one setting shared by all original videos. The motion code, placement selection and confidence rules stay fixed.

| Half-width / radius | Exact | Within ±1 | Confirmed | Uncertain | Miss |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.500 | 12 | 13 | 10 | 3 | 0 |
| 0.625 | 11 | 13 | 11 | 2 | 0 |
| 0.750 | 9 | 12 | 7 | 5 | 1 |

Choose 0.625 for the near-diameter central coverage and higher number of translation-supported predictions without localization warnings. The smaller region matched one more provisional label exactly but lost consistent translation on Kick 01. The largest region missed Kick 02. This selection used Session 01 and needs independent validation.

### Before and after

| Method | Exact | Within ±1 | Within ±2 | Early failures | Late failures | Misses | Uncertain | Mean absolute ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Historical full recording | 1 | 1 | 1 | 12 | 0 | 0 | Unavailable | 7287.179 |
| Step 3 manual regions | 11 | 13 | 13 | 0 | 0 | 0 | 3 | 0.641 |
| Step 5 automatic | 11 | 13 | 13 | 0 | 0 | 0 | 2 | 0.641 |

Automatic and manual Step 3 onset indices agreed on all 13 recordings. Kicks 09 and 11 were one frame early. The 11 confirmed predictions included 10 exact matches. The two uncertain predictions were Kick 09 (weak translation) and Kick 13 (low localization score). Kicks 01 and 08 gained consistent translation evidence.

The Kick 06 center moved from (1508, 932) to (1521.5, 861.5), a 71.8 px difference. A controlled replay at both rounded centers with both 32 and 37 px half-widths found frame 2106 with translation evidence in all four cases. The final stationary match changed from frame 2105 to 2104 at the automatic center. The field marking changes appearance evidence, while this event's onset remained stable.

### Session 02 validation

Freeze the detector and sizing rule before collecting a new session. Include original 60, 120 and 240 fps recordings, both feet, new players and ball patterns, side and rear views, near and distant placements, hard shadows, low contrast and modest camera shake. Include repeated placements, long occlusions, several visible balls and no-kick controls such as a walk-by or a ball moved only during setup. Record several seconds on both sides of the intended kick.

Have two reviewers independently identify the intended ball, annotate several stationary frames per placement and mark the last visible stationary frame and earliest displacement before seeing predictions. Record disagreements and ambiguous intervals. Score frozen predictions by perspective, rate and visibility. Report abstentions, confirmed-only coverage, false triggers per negative clip, premature placement selections and timing errors. Keep any subsequent tuning separate from this first validation pass.
