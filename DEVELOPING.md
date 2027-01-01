# Developing StrikeLab

For what StrikeLab does, see the [README](README.md). This file covers setup, commands and benchmarks.

The ball analysis reads an untrimmed MOV on the local CPU. It estimates the stationary ball location and first visible displacement during one intended kick. No manual regions, labels, network services or model weights are required for analysis.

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

Camera pans, occlusion, featureless balls, busy backgrounds and several plausible placements can cause misses or wrong selections. Leave several seconds before and after the intended kick. The ball analysis does not estimate physical contact, speed or pose.

## Make a replay in the browser

On a Mac, double-click [StrikeLab.command](StrikeLab.command). It needs uv, does the [one-time setup](#one-time-setup) when something is missing, and opens `http://127.0.0.1:8771/`. The same page from a terminal, after the setup:

```sh
.venv/bin/python -m strikelab.web
```

1. Choose a kick video and the kicking foot, then select **Make the replay**. Use an original 1920 × 1080 MOV filmed in landscape, with one kick.
2. Watch the progress. A 240 FPS kick took about one minute on an M2 MacBook. You can reload or close the page while it works, but keep the command running.
3. If StrikeLab is unsure when the ball moved, it shows the original frames. The page keeps its suggestion, the frame you are viewing and the frame you confirmed apart. Confirm the first one where the ball has visibly moved, then select **Make the replay**. The same kick continues with your frame as time zero.
4. If StrikeLab finds no frame at all, it says why and offers **Choose the kick yourself**. See [below](#choose-the-kick-yourself).
5. Play the slow-motion replay, step through it with the arrow keys, or select a phase to jump to its first frame. Phases are approximate, and one that was not found says **Not detected**.
6. Read the [measurements](#measurements) under the replay. Each **See it** button jumps to its frame and draws the evidence.
7. To compare, tick two finished kicks under **Earlier kicks**. Both videos follow one clock with zero at the first ball movement. Differences below 3°, 8 km/h or 5 cm are called too close.

- **Stop it** with Ctrl+C or by closing the terminal window. A kick that is still being processed is lost and must be added again. Finished kicks and kicks waiting for a frame stay listed under **Earlier kicks**.
- **Everything stays on this computer.** The page accepts connections from this computer only. Each kick has its own folder under `outputs/web/`, holding a copy of your video, the replay and any review frames. Your original file is not touched. **Delete** removes that folder, including StrikeLab's copy of the video.
- **One kick at a time.** When StrikeLab suggests a frame, choosing another one cannot fix a circle on the wrong ball.
- Use `--port` if another program is using 8771.
- After updating StrikeLab, stop the page and start it again. Replays made earlier keep the look they were saved with, and have to be made again before they can be compared.

### Choose the kick yourself

This is offered only when StrikeLab finds no frame in a video it can read. It never replaces a frame StrikeLab found.

1. **Kick frame.** Drag the slider near the kick, then step to the first frame where the ball has visibly moved. Click the ball to see it close up.
2. **Ball circle.** The page goes back a few frames. Click the center of the resting ball, then fit the circle to its edge.
3. **Check.** Compare the two pictures, then select **Yes, make the replay**.

- **Only you can tell if it was a real kick.** StrikeLab does not check it, and would also make a replay of a pass or of a ball being placed.
- **The kick frame matters most.** Every time in the replay counts from it, and a wrong choice is not corrected. A slightly loose circle mostly moves the approximate phase markers by a few frames.
- The replay and `run.json` say **Chosen by hand** and keep StrikeLab's original reason. `run.json` also has both frames, their exact timestamps and the circle.
- **Cancel** leaves the kick as it was. Nothing is made until the last step.
- It has not been tested with another person near the ball. Check in the replay that the legs drawn are the kicker's.

## The public website

[strikelab-jet.vercel.app](https://strikelab-jet.vercel.app) is the `site/` folder on Vercel. Its front page calls `site/api/start.js`, which opens a [Vercel Sandbox](https://vercel.com/docs/sandbox) for that visitor from a saved snapshot and runs `strikelab.web --public` in it. The browser then talks to the sandbox directly. The sandbox has no outgoing internet access, is not persistent, and stops after 30 minutes.

After changing the front page or the starter, run this in `site/`:

```sh
npm install
npm run release
```

The example at `/demo` is a finished replay folder, copied in with `node demo.js ../outputs/site-demo`. It shows a real person, so `public/demo/` stays out of Git and must exist on the computer that releases the site. `still.jpg` beside it is one overlay frame, used on the front page.

After changing anything in `src/` or `experiments/rtm/`, commit first, because only committed files are used. Then build a new snapshot, give its ID to the site, and release:

```sh
vercel env pull .env.local
npm run engine
vercel env update STRIKELAB_SNAPSHOT production
npm run release
```

- A 240 FPS kick took 99 to 140 seconds and about 6 minutes of processor time on 4 vCPUs. The free Hobby plan includes 5 hours a month and 10 sandboxes at once, then refuses new ones without charging.
- `shortcut`: nothing limits how many spaces one person can open. Add a Vercel Firewall rate limit on `/api/start` if someone uses up the month.
- Only made-up clips were used to test it, in BT.709 H.264 and HLG HEVC. No real footage was uploaded for testing. The example replay was made on a Mac.

## Make a replay from the terminal

One command turns an untrimmed kick recording into an 8× slow-motion **Original | Overlay** replay with both legs, a kicking-foot trail, the ball, approximate phases and the first visible ball movement. This is a prototype. Its tracking has not been validated.

```sh
.venv/bin/python -m strikelab.replay footage/session-01/originals/IMG_2800.MOV --kicking-foot right --out outputs/replay/04
```

Open `index.html` in the new folder. It has the video and clickable phases, and works without a connection or a running server. It sits beside `replay.mp4`, `frames.csv` (raw and tracked ankles per source frame), `pose.jsonl` (unchanged model output) and `run.json` (hashes, onset, window, timings and versions).

- `--kicking-foot` is `right` by default. Footedness is not detected.
- `--out` must be a new folder. It appears only when the replay is complete.
- The replay covers 1 second before to 0.75 seconds after the ball starts moving. A 240 FPS kick took about one minute on an M2 MacBook, mostly for pose. Pose uses the graphics chip through Core ML and falls back to the processor, which takes about three times as long. `run.json` records which one ran.
- If the ball's first movement is uncertain, the command stops and saves a page where you can [choose the frame yourself](#when-strikelab-is-unsure). If it finds no movement at all, it prints the reason and stops. The [browser page](#choose-the-kick-yourself) can continue from there.
- Use upright 1920 × 1080 recordings in standard BT.709 or iPhone HLG color. Other formats are refused.
- Grey dashed legs are withheld estimates. A leg that is shown can still be wrong, especially when the kicking foot passes behind the body.

### When StrikeLab is unsure

An uncertain ball start takes two commands. The first one stops before pose and saves a review page beside the requested folder.

```sh
.venv/bin/python -m strikelab.replay footage/session-01/originals/IMG_2805.MOV --kicking-foot right --out outputs/assisted/kick-09
```

Open `outputs/assisted/kick-09-review/index.html`. Step through the original frames, starting just before StrikeLab's guess, and confirm the first one where the ball has visibly moved. The page then shows the second command with your frame number.

```sh
.venv/bin/python -m strikelab.replay footage/session-01/originals/IMG_2805.MOV --kicking-foot right --out outputs/assisted/kick-09 --onset-frame 1502
```

- The page covers 0.25 seconds on each side of the guess. Nothing is chosen until you confirm it.
- Your frame becomes time zero. The replay page, the video and `run.json` mark it as chosen by hand and keep the detector's own proposal and warning.
- Check that the green circle is on the right ball. Choosing a frame cannot fix a wrong ball position, so close the page if the ball is wrong or the movement is unclear.
- `--onset-frame` works only for an uncertain start. It cannot override a confirmed one or fill in a missing one.
- The review folder holds full-size frames from your video, about 120 MB for a 240 FPS clip. You can delete it afterwards.

### Measurements

[measure.py](src/strikelab/measure.py) works on the same decoded frames as the pose model.

- **Launch.** Changed pixels from 8 to 90 ms after the first movement are searched for a ball-sized disc on a straight path from the resting ball. The ball is then outlined in each frame. At least four outlines must agree on one line that leads back to the resting ball at its own size, which rejects legs. The ball's width in flight is the ruler, and centimeters assume 22 cm.
- **View.** A ball that shrinks or grows is leaving at an angle to the camera. Above 40° nothing is reported.
- **Standing foot.** The midpoint of heel and big toe, relative to the ball's center along the shot, as a median over 50 to 4 ms before the first movement. It is left out when the leg is withheld or the foot still moves.
- **Body lean.** The angle from mid-hips to mid-shoulders against the picture's vertical, along the shot, as a median over the last 25 ms. It assumes a level phone.
- **Close-ups.** `1.jpg` to `3.jpg` are native pixels around the resting ball at about -12, 0 and +12 ms. They are made for every view.
- **Suggestions.** One per goal. Height cites [Inoue, Smith and Nunome](https://commons.nmu.edu/isbs/vol43/iss1/36), and speed and accuracy cite [Ou, Lei and Cheng](https://doi.org/10.1080/24733938.2022.2055781). The standing-foot one opens by itself when the foot's middle is more than half a ball width behind the ball's center.

See the [results and limits](video-analysis.md#ball-launch-and-standing-foot).

### One-time setup

RTMPose has its own environment, separate from the main one. Nothing is downloaded when a replay runs.

```sh
uv sync --locked
uv sync --locked --project experiments/rtm
.venv/bin/python -m strikelab.models
```

Every run checks both model files against the size and SHA-256 in [models.json](experiments/rtm/models.json) and stops on a mismatch.

**License.** OpenMMLab releases the RTMPose and YOLOX code and weights used here under Apache-2.0. The training datasets have their own terms. Recheck both before any commercial use or redistribution of the weights.

## Session 01 regression checks

For the original Session 01 files under `footage/session-01/originals/`, run `uv run --locked python -m benchmarks.verify` first. This checks hashes, dimensions, counts and timing. The [integrated benchmark](benchmarks/README.md#end-to-end-evaluation) scores saved results separately. All reference labels reside outside the analysis package.

## Session 02 ball movement review

A local page lets one reviewer mark when the ball first moves in the original Session 02 clips, without showing StrikeLab's results. Answers are saved as they change and then locked with a hash. See the [review steps and scoring plan](benchmarks/onset-review.md).

```sh
.venv/bin/python -m benchmarks.onset_review
```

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

## Prepare video conservatively (Milestone 1.5)

Use a direct, unretimed high-frame-rate MOV. The default request is 5 source seconds before visible displacement and 3 seconds after it. A quiet-boundary check and keyframe alignment can extend either side. A stop without a new file means use the original.

```sh
# Estimate one proposed cut, without writing video
uv run --locked python -m strikelab.prepare footage/session-01/originals/IMG_2802.MOV --preview

# Prepare one native clip with a longer lead
uv run --locked python -m strikelab.prepare footage/session-01/originals/IMG_2802.MOV --before 7 --after 3

# Batch, including optional silent slow-motion review copies
uv run --locked python -m strikelab.prepare footage/session-01/originals --playback

# Override the playback speed and the normal-speed transition points
uv run --locked python -m strikelab.prepare recording.MOV --playback --speed 0.25 --slow-before 0.75 --slow-after 0.6
```

Each invocation prints a new directory under `outputs/prepared/` (change the parent with `-o`). Check `report.json`, `report.csv`, `review.jpg` and the full-size sheets under `diagnostics/`. The preview estimate is duration-based. Native output uses packet copying, and actual byte savings depend on bitrate and removed auxiliary tracks.

Only `native/` contains verified analysis clips. For a trimmed recording, add `first_source_frame` to its zero-based frame index and `source_pts_offset` to its PTS in the reported time base. For every other status, keep using the original. `playback/` is silent, has altered timing and must never feed analysis. Optional playback is generated only for verified trims.

Originals remain untouched. Generated copies consume additional disk. Review the complete approach and recovery against the original before adopting any cut. Automated checks cannot establish full technique coverage. See [verification, audio and metadata limits](benchmarks/README.md#conservative-preparation).

[Milestone 1.5 window comparison](benchmarks/windows.md) covers the experimental 6 s and 4.5 s proposals, replay failures and local visual review workflow. The default remains 5 s before displacement and 3 s after, with the original quiet-interval guard.

## Experimental pose benchmark

The [Kick 04 feasibility gate](benchmarks/pose.md) runs MediaPipe Full in an isolated Python project using the original timeline. It is opt-in. Both modes showed foot identity errors during the swing. Use the existing ball analysis and preparation commands unchanged.

### Local ankle review

From the repository root, with the existing Kick 04 packet in `outputs/pose/ankle-review/packet/`, run

```sh
.venv/bin/python -m benchmarks.annotate
```

Keep the terminal open. If the browser does not open, visit `http://127.0.0.1:8765/`. Use a unique reviewer ID and one tab per review. Drafts stay in that browser profile, keyed by packet and ID. Use the same browser and ID to resume.

Mark the athlete’s left supporting ankle, then right kicking ankle, just above the shoe collar. Use **Full frame** for context and **Feet** for placement. Choose each state and uncertainty radius in original pixels, or mark an unresolvable point and still choose its state. Choose frame quality and note side differences. **Incomplete** finds unfinished frames.

**Finish / Save CSV** creates a new file under `outputs/pose/ankle-review/` and shows its exact path. Repeated exports get numeric suffixes. No spreadsheet editing or model run is needed. Stop the launcher with Ctrl+C.

### Kick 04 Heavy comparison

The [matched IMAGE benchmark](benchmarks/pose.md#heavy-image-comparison) checks ten selected Session 01 frames against the frozen Full pilot. Heavy improved swing localization but failed the control safeguards. Both models remain experimental.

### Separate ankle review packets

With the local paired packets available, run `.venv/bin/python -m benchmarks.annotate --kick 05` or `.venv/bin/python -m benchmarks.annotate --kick 09`. Ports 8766 and 8767 keep these reviews separate from the default Kick 04 session. Check the kick number, enter prior exposure for that kick alone and follow the athlete's anatomy in the clean slow motion. Each review has six stills. Save the CSV in the utility and retain the displayed path. Files stay under `outputs/pose/ankle-review/paired-01/<kick>/`.
