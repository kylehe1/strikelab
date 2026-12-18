# Kick 04 blind review

Use only the `blind/` directory until your labels are frozen. Give the second reviewer an independent blank copy and unmarked images. Do not show either reviewer pose predictions or the first reviewer's coordinates. Save each completed CSV locally under ignored outputs. Never edit the original template.

1. Copy `template.csv` to a new reviewer-specific filename. Enter a reviewer identifier and revision date in `reviewer`. Preserve source frame numbers, PTS, time base and tags. Use the athlete's own anatomical left/right even after a turn. Set `role` to kicking, supporting or unknown.
2. Inspect `FRAME.png` in native 1920 × 1080 pixels. Check adjacent clean views to resolve identity. `FRAME-feet.png` enlarges a 960 × 640 region 2×. For zero-based crop pixel centers (u, v), use x = crop_x + (u + 0.5) / zoom − 0.5, y = crop_y + (v + 0.5) / zoom − 0.5. Use full images if a point leaves the crop. Record native x to the right and y down from the upper left.
3. Mark the ankle center between visible ankle contours just above the shoe collar. Mark the heel at the rear center of the visible shoe counter above the sole. Mark the forefoot at the center of the visible toe cap near the front, along the shoe axis. These are shoe proxies. Do not infer individual toes inside the boot.
4. Mark visibility as visible, partial, occluded, outside, absent or unknown. Mark blur and ambiguous separately as yes/no. Enter a plausible uncertainty radius in native pixels. Leave coordinates blank when unresolvable, especially under leg or ball overlap. Do not copy an adjacent frame's coordinates.
5. Cover all six points on each of the twelve phase samples and prioritize the kicking ankle, heel and forefoot on all dense frames. Overlapping tags share one annotation. Preserve the distinction between a skipped point and one reviewed as unobservable.
6. A second reviewer should independently label frames 2053, 2405, 2513, 2525, 2532, 2533, 2534 and 2581 across all six points. Retain both originals and disagreement. Do not use model predictions to adjudicate.

The event marks first visible ball displacement. Physical contact time is unknown.
