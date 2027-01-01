# StrikeLab goal and roadmap

## The finished website

Upload a smartphone video of one soccer kick. StrikeLab returns a slow-motion replay with a skeleton over the athlete, a kicking-foot trail, and markers for the approach, plant, swing, first visible ball movement, follow-through, and landing. You can step through the replay and see the frames behind each observation.

The site compares your kick with your own previous attempts or a professional reference filmed from a similar angle for a similar shot. The comparison helps you see differences, such as where you plant your foot relative to the ball. Which differences matter depends on what you are trying to do, such as keeping the ball low, increasing speed, or improving placement.

StrikeLab gives you one small adjustment to try and a way to check it on the next few kicks. For example, “Your support foot landed farther behind the ball on these attempts. Try planting a little closer to level with the ball, then see whether your shots stay lower.” Each suggestion links to the evidence in the replay. If the angle or visibility makes a measurement unreliable, the site explains what it could see and leaves that tip out.

## Roadmap

| Stage | Outcome | How we know it is ready |
| --- | --- | --- |
| **1. Build the replay · done** | A local command produces an original-and-overlay replay with leg tracking, a ball marker, and approximate phases. | It produced 11 of 13 Session 01 replays and refused two uncertain starts. Its ankle output matched the earlier demo. |
| **2. Try new footage · in progress** | Test on Session 02 and let the user confirm the first frame where the ball moves when StrikeLab is unsure. A [local browser page](DEVELOPING.md#make-a-replay-in-the-browser) covers the whole flow on one computer. | Report successful replays, refusals, and false triggers on clips with no intended shot. Verify that a chosen frame becomes replay time zero. |
| **3. Validate the first measurement · built, not validated** | Measure where the support foot lands relative to the ball in a consistent side view, plus the ball's launch angle and speed. | Independent reviewers mark the same frames before seeing StrikeLab's output. Check that measurement error is small enough to distinguish real changes across repeated kicks. |
| **4. Test one useful tip · started** | One early tip and a page that compares two kicks exist. Next, compare repeat attempts and add a small set of professional references with permission to use the footage. Suggest one change tied to the player's goal. | A coach reviews whether the advice follows from the replay. The player tries it and records a few more kicks to see whether the intended outcome changes. |
| **5. Ship the website · early version online** | A player can upload a supported video, see the replay, confirm an uncertain frame if needed, and get a short, evidence-backed tip. | People can complete the flow on their own. The site explains what to film, what went wrong when a clip cannot be scored, and how to delete their footage. |

Feedback from a player on December 31, 2026 set the direction for technique: how the ball is struck matters more to someone who wants to improve than its speed or angle. The strike close-ups and goal-based suggestions came from that. Still open from the same feedback:

- **Name the technique** (laces, inside, outside, toe). This needs many close-ups labeled by people who play, because the current foot marks miss the toe at the strike.
- **Compare with strong players.** This needs side-view footage of them that we have permission to use, for each type of shot.
- **A grade.** Only after both of those, and once a coach agrees that the grade means something.

The next milestone is to find out how far the measurements can be trusted. That takes independent marks of the standing foot, a few kicks measured with a speed radar, and a coach's opinion on the first tip. Broader camera angles and more technique tips follow as they earn the same checks.

[Current replay setup](DEVELOPING.md#make-a-replay-in-the-browser) · [Video analysis research and benchmark history](video-analysis.md)
