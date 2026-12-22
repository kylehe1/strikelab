# Session 02 ball movement review

One reviewer marks when the ball first moves in the 17 original Session 02 recordings. The review page never shows StrikeLab's results. This plan was written before any answers were collected, and the kit records its hash.

## Review

Start the local page from the repository root and keep the terminal open.

```sh
.venv/bin/python -m benchmarks.onset_review
```

The page shows neutral clip IDs in random order and starts every clip at frame zero. Small previews help find the moment. The marks need the original frame, which the server decodes on demand as lossless RGB. HLG recordings use the same fixed SDR conversion as the replay tool.

For each clip, the reviewer records:

- whether they had already seen StrikeLab's result for it
- one intended shot, no intended shot, several shots or another activity, or unclear
- the last frame where the ball is clearly still and the first where it has clearly moved
- whether something hides the ball between those frames
- an optional ball outline on a still frame, and notes

Marks may stay empty when the notes explain why. Answers save as they change. **Lock my answers** writes them once, read-only, with SHA-256 and the kit's manifest hash. Later corrections go to separate files with the reason, the old answer and the new one.

Everything stays under the ignored `outputs/session-02-blind/`. The reviewer should not open `private/`, which maps clip IDs to recordings.

## Building the kit

The kit was built once with `--prepare REVIEWER`. `--linked FILE ...` privately flags recordings whose results had already been sent to the reviewer. Preparation checks every source hash, frame count, time base and native timestamp against the inventory. It refuses to replace an existing kit.

## Scoring plan

Scoring starts only after the answers are locked. It uses the first automatic run from `f27a84a`, unchanged, after checking its saved hashes. The locked answers give the main result. Any corrections are scored separately and shown beside it.

**Groups.** The reviewer's own answer decides whether a clip is a shot, no shot, other or unclear. Disagreements with the inventory are listed.

| Set | Clips |
| --- | --- |
| Main timing set | One intended shot, no prior exposure, both marks set, nothing hiding the ball, and at most two frames between the marks |
| Interval set | Other unexposed shots with both marks |
| Exposed set | Shots with any prior exposure or "not sure" |
| No usable marks | Shots with a missing mark |

**Automatic success.** Count confirmed detections at the exact first moved frame, and within one native frame of it. The denominator is every clip in the main timing set, including those where the detector was unsure or found nothing. Also report accuracy among confirmed detections alone. Give each signed error in frames and in milliseconds from native timestamps, with positive meaning late.

**Uncertain candidates.** Score the detector's unconfirmed frames the same way in a separate table. They never count as automatic success.

**Interval set.** Report whether the detector's frame falls after the last still frame and no later than the first moved frame, and by how much it misses. Do not call this exact timing.

**Coverage.** For all intended shots, whatever the exposure, count confirmed, uncertain with a candidate, and missed.

**No intended shot.** Count confirmed detections as false triggers and list uncertain candidates. Report other activity and unclear clips as their own groups.

**Exposure.** Exposed marks are reported separately and never called blind. If the reviewer reports no exposure on a flagged recording, their answer stands, and the main result is also shown without that clip.

**Limits.** The reference comes from one person, so it has no measure of agreement between reviewers. Results are counts, not a general accuracy claim. If Session 02 informs a detector change, it becomes development data. The confirmation test then needs new recordings, including clips with no shot at the same frame rate as the shots.
