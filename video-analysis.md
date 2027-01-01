# Can StrikeLab measure a kick from phone video?

Research reviewed December 15, 2026. The initial repository contained only a title in README.md. No footage or benchmark results are available. All experiments and thresholds below are proposals.

**Start by measuring when a stationary ball visibly moves.** Compare native video review with a simple local tracker on the same clips. A reviewer can describe a run-up or follow-through from sparse samples. A trajectory requires consistent point identities and timestamps across frames. Plan for dedicated computer vision for those measurements unless testing demonstrates comparable accuracy and coverage from native review.

## What OpenAI can do

The [OpenAI video understanding guide](https://developers.openai.com/api/docs/guides/tools-video-understanding) currently lists GPT-6.3 Astra as the sole model supporting native video understanding in the Responses API. The model uses `video_read` to select segments, sampling rates and resolution. It can request frames and audio. A hosted MP4 upload via the Files API is the simplest trial. Alternatively, the client can return requested media while keeping the original local. Selected content still leaves the device.

- **Review** — Ask for kick phases, visible evidence and uncertain observations. Check actual returned frame timestamps against the event. Requested sampling rates alone do not establish coverage. Record missing read results as unknown.
- **Measurement** — The guide gives no guarantee of source-frame coverage, landmark accuracy or contact timing. Even a precise-looking timestamp could fall between observations. Audio can corroborate movement, but microphone distance, synchronization and unrelated sounds complicate timing.
- **Cost and privacy** — Use short, consented clips. Count repeated reads, processed frames, audio and text usage. Delete hosted originals after testing or set expiration. For later coaching trials, send compact validated measurements first and add selected crops only when they resolve a specific question. Compare cost per usable result.

## The time scale matters

[Shinkai and colleagues](https://pubmed.ncbi.nlm.nih.gov/19276844/) measured 9.0 ± 0.4 ms of ball impact in their instep-kick study. This is an example, not a universal duration. At constant capture rates, frame spacing is 1,000 divided by fps.

| Capture fps | Spacing | Expected sampling instants in 9 ms on average |
| ---: | ---: | ---: |
| 30 | 33.33 ms | 0.27 |
| 60 | 16.67 ms | 0.54 |
| 120 | 8.33 ms | 1.08 |
| 240 | 4.17 ms | 2.16 |

These averages assume random timing relative to impact and instantaneous exposures. At 60 fps the entire impact can occur between frames. Even 240 fps leaves little evidence for deformation or precise contact boundaries.

- Favor bright light, short exposure, a fixed side view, and original 120–240 fps footage. Check blur, rolling shutter distortion, compression and whether the shoe hides the ball. Higher fps alone cannot fix a long exposure.
- Preserve per-frame presentation timestamps. Verify capture versus playback speed for slow-motion exports. Flag duplicate frames, gaps and unknown time scaling. Interpolation adds no independent evidence.
- A single side view supports projected distances and angles. Depth, lateral plant-foot spacing, true 3D joint rotation and force cannot be reliably inferred from this setup alone. Keep units in pixels or projected ball diameters until calibrated.

## Smallest useful experiment

**Question** — Can we locate the first visible ball displacement consistently, and how often must we abstain?

1. Gather 10 short original clips of one player striking a stationary ball once per clip. Include two deliberately difficult views with occlusion or blur. Keep the ball, plant foot and kicking leg in frame. Use two clips for setup and reserve eight for evaluation. Derive 60 and 30 fps versions by dropping frames from the same source to isolate sampling effects. These are paired comparisons and do not simulate longer camera exposures.
2. Before running either method, manually mark the last clearly stationary frame and first clearly displaced frame in each version. Label ambiguous cases separately. Mark visible ball centers around the event and repeat the labels independently to estimate human disagreement. Report the observation interval. Physical contact may begin earlier.
3. **Native baseline** — Give Astra the trimmed clip without labels. Request the two timestamps, supporting observations or an explicit unknown. Log actual sampled timestamps, usage and latency. Repeat a few clips to check consistency. Skip uploads unless consent and API access are confirmed.
4. **Local baseline** — Decode every original frame near the kick. Manually select the initial ball region, then try template matching in a bounded search area. Estimate stationary jitter before the kick. Require displacement beyond that jitter on two consecutive reliable frames and report the first. Reject weak matches and occlusions. Freeze thresholds after setup. Record manual initialization time as a cost.
5. Save a local CSV with clip, method, frame timestamps, center coordinates, visibility and failure reason. Compare against labels by capture rate. Report median and worst absolute timing error in milliseconds, center error in ball diameters where available, interval widths, misses, abstentions and false calls on ambiguous clips. Count missing outputs explicitly.

**Provisional decision rule** — On held-out high-rate footage, aim for first displacement within one source frame on at least 80% of clearly labeled clips, counting abstentions as misses, with no confident calls on ambiguous clips. Publish raw counts. A wide interval alone earns no credit. If human labels disagree by more than a frame, revise capture or labeling first. This pilot can reject weak approaches but cannot establish general accuracy.

## Roadmap and decisions

| Phase | Test | Decision before expanding |
| --- | --- | --- |
| 1. Ball movement | Run the paired pilot above. | Choose the simplest method meeting the timing and coverage targets. If both fail, inspect capture and tracking errors separately. |
| 2. Foot paths | Trial [MediaPipe Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker) as a 33-landmark baseline. Compare ankle, heel and toe estimates to manual points through the swing. | Measure point error, left/right swaps and missing frames. Add a dedicated ball detector only if manual seeding or tracking failures warrant it. |
| 3. Technique measures | Test projected plant-foot offset and kicking-leg trajectory across players and camera positions. | Validate repeatability against manual annotations. Require synchronized higher-speed reference footage before claiming contact accuracy. Discuss calibration or additional views for depth. |
| 4. Coaching | Compare simple rules with model explanations grounded in verified observations. | Have a coach review evidence, usefulness and unsupported claims. Personalize only after repeatable within-player comparisons. |

Before implementation, agree on available footage, acceptable cloud processing, the first measurement and tolerance. No runtime, model integration, storage architecture or interface has been selected.

## Initial foot tracking evidence

The [Session 01 pose pilot](benchmarks/pose.md) found continuous pose returns near Kick 04 displacement but visible confusion between the kicking and planted shoes. A smooth, high-visibility trajectory can follow the wrong limb. Preserve native presentation times and independent anatomical references. Defer foot measurements and lag claims until the identity failures and blind labels are reviewed.

### Kick 04 ankle annotation

The [local reviewer](DEVELOPING.md#local-ankle-review) uses only unmarked stills and a slow animation for continuity. It preserves the template frame, PTS, time base and crop metadata. For either axis, a crop pixel center maps to `origin + (pixel + 0.5) / zoom - 0.5`. Uncertainty is a radius in original pixels. Unresolvable ankles keep their state with blank measurements and a side-specific note.

The ten frames were selected after inspecting results. Record each reviewer’s prior exposure. These labels can clarify individual examples, but this sample cannot establish an overall error rate.

### Heavy IMAGE follow-up

On six deliberately selected challenging Kick 04 stills, the median right ankle error fell from 297.1 px with Full IMAGE to 10.6 px with Heavy. On control frame 2566 the Heavy estimate fell near the bent leg instead of the extended kicking ankle, with 292.4 px error despite returning an in-frame landmark. The control left median also increased by 1.3 px. The [comparison](benchmarks/pose.md#heavy-image-comparison) failed the predeclared criteria. These informed, single-reviewer examples cannot establish reliability across recordings or over time.

### Independent Session 01 packet handling

The [separate review packets](DEVELOPING.md#separate-ankle-review-packets) isolate browser drafts and CSV exports by kick. Record exposure independently for each packet. Keep original timestamps and all selected frames, including obscured ankles. Freeze human responses before inspecting pose output.

### RTMPose replay prototype

The [replay command](DEVELOPING.md#make-a-replay-from-the-terminal) uses RTMPose-m with Halpe26 keypoints and a YOLOX-m person detector. MediaPipe Heavy VIDEO remains for comparison only. On the 13 Session 01 kicks, with the same tracking rules, the two models compared as follows.

| Session 01 development data | Heavy VIDEO | RTMPose |
| --- | ---: | ---: |
| 44 ankle labels, wrong / correct / withheld | 3 / 35 / 6 | 2 / 41 / 1 |
| Kicking ankle shown, swing to landing | 963 of 1190 | 1026 of 1190 |
| Left/right exchange episodes | 17 | 5 |

Both RTMPose misses are one frame whose left and right labels are disputed. The clearest gain is in rear views, where Heavy loses the kicking foot soon after the strike.

- **The evidence is limited.** The labels cover 22 frames from three kicks and were known when the rules were written. They support a prototype choice, not a general accuracy claim. Shown means not withheld. It does not mean correct.
- **Occlusion is unsolved.** When the kicking foot passes behind the body, the ankle can land on the thigh or the supporting foot. The tracker withholds many of these frames, but not all.
- **Shin length causes the longest gaps.** The [frozen v3 rules](src/strikelab/rules/track-v3.json) withhold a leg whose projected shin is far from the clip's median, which may happen through foreshortening alone. Tuning is deferred until there are new blind labels.
- **Phases are approximate.** They come from ankle motion in the image, so ankle errors can move them. Landing stays unassigned when the replay window does not support it.

### Session 02 first pass

The replay command ran once on each of the 17 Session 02 recordings, with no tuning before or during the pass. All are 1920 × 1080. The shots and juggling run at about 240 FPS, and the four clips with no intended shot at about 120 FPS.

| Recordings | Replay made | Refused, uncertain | Refused, no movement found |
| --- | ---: | ---: | ---: |
| 12 intended shots | 2 | 7 | 3 |
| 4 clips with no intended shot | 0 | 0 | 4 |
| 1 juggling clip | 0 | 0 | 1 |

- **The ball detector is the bottleneck.** It accepted only 2 of 12 shots without help. There were no input or runtime errors.
- **No false triggers appeared, but five clips are too few to estimate a rate.** The detector also refuses most real shots, so its caution may explain part of this result. The four clips also differ from the shots in frame rate.
- **Timing is not scored.** Session 02 has no independent movement labels yet. A [single-reviewer process and scoring plan](benchmarks/onset-review.md) is ready. A replay means the detector accepted a frame, not that the frame is right.
- **Uncertain shots can be recovered by hand.** The [review page](DEVELOPING.md#when-strikelab-is-unsure) covers the seven uncertain shots. The [local browser page](DEVELOPING.md#make-a-replay-in-the-browser) runs the same command, so its limits are the same.
- **Shots with no frame can be made by hand.** When StrikeLab finds nothing, the browser page lets the user [choose the kick frame and circle the ball](DEVELOPING.md#choose-the-kick-yourself). IMG_2845 and IMG_2850 were made this way from scripted choices. This is not detection: nothing checks that the chosen moment is a kick, and it has not been tested with a second person near the ball.

### Ball launch and standing foot

Checked December 31, 2026 on 25 replays: 11 automatic and one assisted from Session 01, and 13 from Session 02 made at the locked reviewer frames. These are the developer's own checks by eye. No radar, tape measure, coach or independent reviewer was involved.

| | Replays |
| --- | ---: |
| Launch angle and speed given | 17 |
| Standing foot also given | 16 |
| Refused, ball leaves at an angle to the camera | 5 |
| Refused, ball not followed | 3 |
| Tip shown | 2 |

- **Tracking.** The limits were set on 20 replays and then fixed. The last five (IMG_2850 to IMG_2853 and one 120 FPS clip) were run afterwards. Every accepted path followed the ball. Before the check that a path must lead back to the resting ball, IMG_2808 followed a shin.
- **View.** The ball's direction came out at 56° to 84° for views from behind, and 32° or less for side views.
- **Sensitivity.** Moving the chosen frame by one, the ball center by 15% of its radius or its size by 10% changed Session 01 side views by at most 0.3°, 2.1 km/h and 0.11 ball widths. On IMG_2797 and IMG_2802 some of these changes led to a refusal instead. Making IMG_2802 from the source instead of from its saved replay moved the angle by one degree.
- **Standing foot.** In all 16 replays the heel and toe marks sat on the visible shoe, or where the hidden shoe had to be.
- **No link to ball height.** Across the 16 kicks, foot position and launch angle had a correlation of 0.09. The kicks differ in player, ball and camera, so this rules nothing out, but it is why the tip promises nothing about height.
- **What the tip rests on.** [Ou, Lei and Cheng](https://pubmed.ncbi.nlm.nih.gov/35300563/) had ten players use nine standing-foot spots and expected the best speed and accuracy next to or slightly ahead of the ball. Only the abstract was read. [Petrone and colleagues](https://ojs.ub.uni-konstanz.de/cpa/article/view/220/180) found the forward position differed between high and low targets for two of four players.
- **Next check.** Have independent reviewers mark heel and toe before seeing these results, and film a few kicks past a speed radar.

### Technique at the strike

Checked December 31, 2026 on 17 side-view kicks, by the developer's eye only.

- **Foot marks are not good enough at the strike.** On several kicks (IMG_2800 to IMG_2802 among them) the visible toe is under the ball while the model's toe mark sits well above it. Foot angle from those marks had a rank correlation of 0.66 with launch angle, the strongest of 15 quantities tried, but with marks this wrong and this many tries it is not used.
- **The height of contact is out of reach.** [Inoue, Smith and Nunome](https://commons.nmu.edu/isbs/vol43/iss1/36) filmed seven players at 2000 Hz. Contact was near the ball's center for low targets and about 10 mm lower for high ones. That is about 6 pixels here, less than the error of the marks. Only the abstract was read.
- **So the page shows the strike instead of judging it.** The three close-ups use the original pixels.
- **Body lean** followed the visible back on all 17 kicks and the demo, from 4° to 20° back. Its rank correlation with launch angle was 0.33 in a few mixed kicks, so the page calls no value right or wrong.
