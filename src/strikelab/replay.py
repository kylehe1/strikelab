"""Make a slow-motion replay with leg tracking from one untrimmed kick recording."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from fractions import Fraction
import hashlib
import html
from importlib.metadata import version
import json
from multiprocessing import get_context
import os
from pathlib import Path
import platform
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from . import byhand, frames, measure
from .pages import STYLE
from .phases import PHASES, phases
from .pipeline import analyze
from .track import ANKLE, SIDES, chains, load_rules, missing, select, track

RTM = Path(__file__).resolve().parents[2]/"experiments/rtm"
PYTHON = RTM/".venv"/("Scripts/python.exe" if os.name == "nt" else "bin/python")
SLOW = 8
REVIEW_SECONDS = .25

PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>StrikeLab · NAME</title>
<style>
STYLE
#player{position:relative}#player svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
video{width:100%;display:block;aspect-ratio:1920/760;background:var(--ink)}
.rail{position:relative;height:42px;margin:0 20px;cursor:pointer}
.rail i{position:absolute;top:18px;height:7px;background:var(--soft)}
.rail i.on{background:var(--green);border-left:2px solid var(--paper)}
#head{position:absolute;top:14px;width:15px;height:15px;background:var(--ink);transform:translateX(-50%) rotate(45deg)}
#phases{display:grid;grid-template-columns:repeat(6,1fr);gap:0;align-items:stretch;border:solid var(--ink);border-width:1px 0}
#phases button{display:flex;flex-direction:column;border:0;border-right:1px solid var(--ink);padding:12px 14px;text-align:left;font-weight:400;font-size:12px;line-height:1.5}
#phases button:last-child{border-right:0}#phases button:focus-visible{outline-offset:-4px}
#phases b{display:block;font:800 clamp(13px,1.25vw,18px)/1.4 var(--display);letter-spacing:-.03em}
#phases [aria-current=true]{background:var(--green);color:#fff}#phases span{display:block}
#hand{margin:12px 0 0;padding:10px 14px;background:var(--green);color:#fff;font-weight:600}
.bar{padding:14px 20px;border-bottom:1px solid var(--ink)}
#where{margin-left:auto;font:600 15px var(--mono)}
#strike,#next,#measured{padding:20px;border-bottom:1px solid var(--ink)}#strike p,#strike ul,#next p{max-width:820px}#strike li{margin:6px 0}
.shots{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:16px 0}.shots figure{margin:0;border:1px solid var(--ink)}.shots img{display:block;width:100%;height:auto}.shots figcaption{padding:10px 14px}
#next details{margin:0;border:1px solid var(--ink);border-bottom:0}#next details:last-of-type{border-bottom:1px solid var(--ink)}#next h2{margin-bottom:16px}
#next summary{padding:14px 16px;font:800 17px/1.3 var(--display);letter-spacing:-.03em}#next [open] summary{background:var(--green);color:#fff}#next details p{margin:12px 16px;font:inherit;color:inherit}#next details .k{color:var(--muted)}
.facts{display:grid;grid-template-columns:repeat(3,1fr);margin:16px 0;border:1px solid var(--ink)}.facts div{padding:16px}.facts div+div{border-left:1px solid var(--ink)}
.facts b{display:block;font:800 clamp(24px,2.8vw,40px)/1.2 var(--display);letter-spacing:-.04em}.facts p{margin:6px 0 12px}
.notes{display:grid;grid-template-columns:1fr 1fr}.notes section{padding:20px}.notes section+section{border-left:1px solid var(--ink)}
@media(max-width:700px){.facts,.shots{grid-template-columns:1fr}.facts div+div{border-left:0;border-top:1px solid var(--ink)}#phases{grid-template-columns:1fr 1fr}#phases button{border-bottom:1px solid var(--ink)}#phases button:nth-child(2n){border-right:0}
.notes{grid-template-columns:1fr}.notes section+section{border-left:0;border-top:1px solid var(--ink)}#where{margin-left:0;width:100%}}
</style>
<div class="sheet">
<header class="top"><span class="brand">strikelab</span><span class="m">Slow-motion replay / 8× slower</span><span class="lines"></span></header>
<div class="band"><h1>NAME</h1>BYHAND</div>
<main>
<div id="player"><video controls playsinline preload="auto" src="replay.mp4" aria-label="Original and overlay in slow motion"></video>
<svg id="proof" viewBox="0 0 1920 760" fill="none" stroke="#8dff5a" stroke-width="3" aria-hidden="true"></svg></div>
<div class="rail" id="rail" aria-hidden="true"><span id="head"></span></div>
<nav id="phases" aria-label="Approximate phases"></nav>
<nav class="bar" aria-label="Frames"><button id="prev">← Frame</button><button id="next">Frame →</button><button class="go" id="zero">Ball starts moving</button>
<output id="where" aria-live="off"></output></nav>
MEASURED
<div class="notes"><section><h2>Reading the replay</h2>
<p>Pick a phase to jump to its first frame. The left and right arrow keys step one frame.</p>
<p>Cyan is the left leg and orange is the right. Grey dashes are withheld estimates. Phases are approximate, and zero is the first visible ball movement, not measured contact.</p>
<p>Prototype, not validated.</p></section>
<section><h2>This kick</h2><p>SUMMARY</p>DETAILS
<p><a href="replay.mp4">MP4</a> · <a href="frames.csv">Frame CSV</a> · <a href="run.json">Run details</a></p></section></div>
</main></div>
<script>
const {times,onset,first,names,spans,manual,proof}=DATA
const $=id=>document.getElementById(id), v=document.querySelector('video'), last=times.length-1
const at=()=>Math.max(0,times.findLastIndex(t=>t<=v.currentTime+.0001))
const seek=i=>{v.pause();v.currentTime=times[Math.max(0,Math.min(last,i))]+.009}
const ms=i=>{const n=(times[i]-times[onset])*125;return (n>0?'+':'')+n.toFixed(1)+' ms'}
const step=n=>seek(at()+n)
$('prev').onclick=()=>step(-1)
$('next').onclick=()=>step(1)
$('zero').onclick=()=>seek(onset)
// Spans are runs of frames with one phase. An empty name means the phase is unknown there.
spans.forEach(([name,from],k)=>{
 const bar=document.createElement('i'), end=times[spans[k+1]?.[1]??last]
 bar.className=name?'on':'';bar.style.left=times[from]/times[last]*100+'%';bar.style.width=(end-times[from])/times[last]*100+'%'
 $('head').before(bar)
})
const buttons=names.map((name,k)=>{
 const button=document.createElement('button'), title=document.createElement('b'), found=spans.find(s=>s[0]===name)
 title.textContent=name
 button.append(String(k+1).padStart(2,'0'),title)
 const lines=!found?['Not detected']:name==='Strike'?['Frame '+(first+found[1]),manual?'Chosen by hand':'Ball starts moving']:
  ['About frame '+(first+found[1]),found[1]?ms(found[1]):'Start of replay']
 for(const line of lines){const span=document.createElement('span');span.textContent=line;button.append(span)}
 button.disabled=!found
 if(found)button.onclick=()=>seek(found[1])
 $('phases').append(button);return button
})
$('rail').onclick=e=>{const box=$('rail').getBoundingClientRect(), t=(e.clientX-box.left)/box.width*times[last];seek(times.findLastIndex(x=>x<=Math.max(0,t)))}
// Each measurement has one frame that shows where it came from.
let seen
document.querySelectorAll('[data-see]').forEach(b=>b.onclick=()=>{seen=proof[b.dataset.see];seek(seen.frame);mark(seen.frame);v.scrollIntoView({block:'nearest'})})
const mark=i=>{
 $('proof').innerHTML=seen?.frame!==i?'':
  seen.lines.map(l=>'<polyline points="'+l.join(' ')+'"/>').join('')+seen.circles.map(([x,y,r])=>'<circle cx="'+x+'" cy="'+y+'" r="'+r+'"/>').join('')
}
let shown
function show(){
 const i=at()
 if(i!==shown){
  shown=i;mark(i)
  const name=spans.findLast(s=>s[1]<=i)[0]
  $('head').style.left=times[i]/times[last]*100+'%'
  $('where').textContent='Frame '+(first+i)+' / '+ms(i)
  buttons.forEach((b,k)=>b.setAttribute('aria-current',names[k]===name))
 }
 if(!v.paused)requestAnimationFrame(show)
}
for(const event of ['play','pause','seeking','seeked','timeupdate'])v.addEventListener(event,show)
show()
// Captured first, or a focused player would jump by seconds.
addEventListener('keydown',e=>{
 if(!['ArrowLeft','ArrowRight'].includes(e.key)||e.altKey||e.ctrlKey||e.metaKey)return
 e.preventDefault();e.stopPropagation();step(e.key==='ArrowRight'?1:-1)
},true)
</script></html>
"""


def window(pts, base, onset, before, after):
    """Inclusive native indices nearest the requested offsets, bounded by the source."""
    delta = (np.array(pts)-pts[onset])*float(base)
    return np.arange(abs(delta+before).argmin(), abs(delta-after).argmin()+1)


def reply(process):
    line = process.stdout.readline()
    if not line:
        raise RuntimeError("Pose worker stopped unexpectedly")
    data = json.loads(line)
    if "error" in data:
        raise ValueError(data["error"])
    return data


def estimate(images, ids, pts, target, command=None):
    """Run the isolated worker once per frame and save its raw output unchanged."""
    records = []
    command = command or [str(PYTHON), str(RTM/"worker.py")]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            info = reply(process)
            with target.open("w") as out:
                for i, image in zip(ids.tolist(), images, strict=True):
                    process.stdin.write(f"{i} {image.shape[0]} {image.shape[1]}\n".encode())
                    process.stdin.write(memoryview(image))
                    process.stdin.flush()
                    data = reply(process)
                    if data["index"] != i:
                        raise ValueError("Pose worker frame mismatch")
                    data.update(pts=pts[i], rgb_sha256=hashlib.sha256(image).hexdigest())
                    out.write(json.dumps(data)+"\n")
                    records.append(data)
            process.stdin.close()
            if process.wait():
                raise RuntimeError("Pose worker failed")
        except BaseException:
            process.kill()
            raise
    return info, records


def verified(images, records):
    for image, record in zip(images, records, strict=True):
        if hashlib.sha256(image).hexdigest() != record["rgb_sha256"]:
            raise ValueError("Decoded pixels changed between passes")
        yield image


def proof(shot, foot, body, ball):
    """Lines and circles over the original panel, at the frame behind each measurement."""
    def place(x, y):
        return [round(float(x)/2, 1), round(float(y)/2+92, 1)]

    x, y, radius = ball["x"], ball["y"], ball["radius"]
    marks = {}
    if "points" in shot:
        end = shot["points"][-1]
        marks["launch"] = dict(
            frame=end[0], circles=[[*place(*p[1:3]), round(p[3]/2, 1)] for p in shot["points"]],
            lines=[[place(x, y), place(*end[1:3])], [place(x, y), place(end[1], y)]])
    if "foot" in foot:
        middle, low, high = foot["foot"][0], y+1.6*radius, y-1.6*radius
        marks["plant"] = dict(
            frame=foot["index"], circles=[[*place(x, y), round(radius/2, 1)]],
            lines=[[place(x, high), place(x, low)], [place(middle, high), place(middle, low)],
                   [place(x, low), place(middle, low)]])
    if "body" in body:
        shoulders, hips = body["body"]
        marks["lean"] = dict(frame=body["index"], circles=[], lines=[
            [place(*hips), place(*shoulders)], [place(*hips), place(hips[0], shoulders[1])]])
    return marks


def table(path, ids, pts, base, t, phase, views):
    rows = []
    for i, n in enumerate(ids.tolist()):
        row = dict(frame=n, pts=pts[n], base=str(base), relative_ms=round(t[i], 6), phase=phase[i])
        for name, (x, exchanged, reasons) in views.items():
            row[f"RTMPose_{name}_swapped"] = int(exchanged[i])
            for side, label in enumerate(SIDES):
                prefix = f"RTMPose_{name}_{label}_"
                row[prefix+"reason"] = reasons[i][side]
                for axis, value in zip("xy", x[i, side, ANKLE]):
                    row[prefix+axis] = value if np.isfinite(value) else ""
        rows.append(row)
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def command(recording, kicking, out):
    python = Path(sys.executable)
    if python.is_relative_to(Path.cwd()):
        python = python.relative_to(Path.cwd())
    return shlex.join([str(python), "-m", "strikelab.replay", str(recording),
                       "--kicking-foot", kicking, "--out", str(out)])


def choose_onset(result, manual, review):
    """Return the onset record. Only an uncertain proposal can be replaced by hand."""
    status, onset = result["status"], result.get("onset")
    if status == "confirmed":
        if manual is not None:
            raise ValueError(f"Ball onset was found automatically at frame {onset['frame']}. "
                             "Run again without --onset-frame")
        return dict(source="automatic", **onset)
    detail = "; ".join(result["warnings"]) or result["reason"]
    if status != "uncertain" or onset is None or "ball" not in result:
        detail = "; ".join(filter(None, [result["reason"], *result["warnings"]]))
        raise ValueError(f"Ball onset is {status}: {detail}. There is no frame to review")
    pts, base = result["video"]["pts"], Fraction(result["video"]["time_base"])
    shown = window(pts, base, onset["frame"], REVIEW_SECONDS, REVIEW_SECONDS)
    first, last = int(shown[0]), int(shown[-1])
    if manual is None:
        page = review(first, last)
        raise ValueError(f"Ball onset is uncertain near frame {onset['frame']}: {detail}\n"
                         f"Choose the frame yourself at {page}")
    if not first < manual <= last:
        raise ValueError(f"--onset-frame must be from {first+1} to {last}, the frames on the "
                         "review page that have an earlier frame to compare")
    return dict(source="manual", frame=manual, pts=pts[manual], seconds=float(pts[manual]*base),
                automatic=dict(status=status, warnings=result["warnings"], **onset))


def use_hand(result, hand):
    """Return the onset and ball a person chose. Only a kick with no frame to review allows it."""
    status, onset = result["status"], result.get("onset")
    if status == "confirmed" or onset is not None:
        raise ValueError(f"StrikeLab found frame {onset['frame']} in this video. "
                         "Run again without --by-hand")
    video = result["video"]
    pts, base = video["pts"], Fraction(video["time_base"])
    kick, ball = byhand.check(hand, pts, base)
    for mark in (kick, ball):
        mark.update(source="manual", seconds=float(mark["pts"]*base))
    automatic = {key: result[key] for key in ("status", "reason", "warnings", "ball")
                 if key in result}
    return dict(kick, automatic=automatic), ball


def replay(recording, kicking, out, manual=None, hand=None):
    from .render import SIZE, draw

    start = perf_counter()
    if not PYTHON.is_file():
        raise ValueError(f"No pose environment at {PYTHON}. See 'One-time setup' in DEVELOPING.md")
    with recording.open("rb") as file:
        source = hashlib.file_digest(file, "sha256").hexdigest()
    rules, digest = load_rules()
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as worker:
        result, _ = analyze(recording, worker)

    def review(first, last):
        from .review import make

        folder = out.with_name(out.name+"-review")
        make(folder, recording, result, source, first, last, command(recording, kicking, out))
        return folder/"index.html"

    if hand is None:
        chosen, ball = choose_onset(result, manual, review), result["ball"]
    else:
        chosen, ball = use_hand(result, hand)
    by_person = chosen["source"] == "manual"
    found = perf_counter()
    video, onset = result["video"], chosen["frame"]
    pts, base = video["pts"], Fraction(video["time_base"])
    ids = window(pts, base, onset, rules["window_seconds"]["before"],
                 rules["window_seconds"]["after"])
    print(f"Ball starts moving at frame {onset}. Estimating pose on {len(ids)} frames", flush=True)
    ts = np.array(pts)[ids]
    t = (ts-pts[onset])*float(base*1000)
    side = SIDES.index(kicking)

    out.parent.mkdir(parents=True, exist_ok=True)
    # Publish the folder only once every file is complete.
    with TemporaryDirectory(dir=out.parent, prefix=".replay-") as temp:
        folder = Path(temp)/"replay"
        folder.mkdir()
        span = (recording, pts, base, int(ids[0]), int(ids[-1]))
        seen = measure.Collect(t)
        info, records = estimate(seen.through(frames.read(*span)), ids, pts, folder/"pose.jsonl")
        choice, review = select([np.array(r["boxes"]).reshape(-1, 4) for r in records],
                                onset-ids[0], np.array([ball["x"], ball["y"]]))
        raw = chains([r["keypoints"] for r in records], choice, rules)
        if not np.isfinite(raw).any():
            raise ValueError("No person found around the kick")
        x, exchanged, reasons = track(raw, ts, frames.SIZE, rules)
        phase = phases(raw, t, ball, side)
        shot = measure.launch(seen, ball)
        foot = measure.plant(x, t, reasons, ball, side, shot)
        body = measure.lean(x, t, shot)
        measure.pictures(seen, ball, folder)
        posed = perf_counter()
        print("Rendering", flush=True)
        slow = base*SLOW
        images = draw(recording.stem, ids, t, x, exchanged, reasons, phase, ball, side,
                      verified(frames.read(*span), records), by_person)
        frames.write(folder/"replay.mp4", images, ts-ts[0], SIZE,
                     Fraction(round(video["mean_fps"]), SLOW), slow)
        table(folder/"frames.csv", ids, pts, base, t, phase,
              dict(raw=(raw, np.zeros(len(ids), bool), missing(raw)),
                   v3=(x, exchanged, reasons)))
        shown = sum(not r[side] for r in reasons)
        summary = (f"{kicking.capitalize()} kicking ankle shown on {shown} of {len(ids)} frames. "
                   "This is coverage, not accuracy.")
        details = label = ""
        if manual is not None:
            guess = chosen["automatic"]
            summary += (f" Ball start chosen by hand at frame {onset}. StrikeLab was unsure and "
                        f"had suggested frame {guess['frame']}.")
            details = ("<details><summary>Why StrikeLab was unsure</summary><p>"
                       f"{html.escape('; '.join(guess['warnings']))}</p></details>")
        if hand is not None:
            missed = chosen["automatic"]
            label = ('<p id="hand">Chosen by hand: the kick frame and the ball circle. '
                     "StrikeLab did not find this kick by itself.</p>")
            summary += (f" You chose frame {onset} as the first ball movement and circled the "
                        f"ball in frame {ball['frame']}. StrikeLab did not check that this is a kick.")
            why = "; ".join([missed["reason"], *missed["warnings"]])
            details = ("<details><summary>Why StrikeLab found no frame</summary><p>"
                       f"{html.escape(why)}</p></details>")
        # Same first frames as run.json, plus where the phase is unknown.
        spans = [[p, i] for i, p in enumerate(phase.tolist()) if i == 0 or p != phase[i-1]]
        data = dict(times=[float((p-ts[0])*slow) for p in ts.tolist()], onset=int(onset-ids[0]),
                    first=int(ids[0]), names=PHASES, spans=spans, manual=by_person,
                    proof=proof(shot, foot, body, ball))
        page = PAGE
        for key, value in dict(STYLE=STYLE, DATA=json.dumps(data), DETAILS=details,
                               BYHAND=label, MEASURED=measure.section(shot, foot, body),
                               SUMMARY=html.escape(summary),
                               NAME=html.escape(recording.stem)).items():
            page = page.replace(key, value)
        (folder/"index.html").write_text(page)
        done = perf_counter()
        record = dict(
            recording=recording.name, source_sha256=source, kicking_foot=kicking,
            onset=chosen, ball=ball,
            window=dict(first=int(ids[0]), last=int(ids[-1]), frames=len(ids),
                        time_base=str(base), **rules["window_seconds"]),
            rules=dict(name=rules["name"], sha256=digest),
            phases={p: int(ids[phase == p][0]) for p in dict.fromkeys(phase.tolist()) if p},
            measured=dict(launch=shot, plant=foot, lean=body), page=data,
            shown=shown, exchanged_frames=int(exchanged.sum()),
            no_person_frames=int((choice < 0).sum()), review_person_frames=ids[review].tolist(),
            pose=info, seconds=dict(ball=round(found-start, 2), pose=round(posed-found, 2),
                                    render=round(done-posed, 2), total=round(done-start, 2)),
            versions=dict(python=platform.python_version(),
                          **{p: version(p) for p in ("strikelab", "numpy", "av",
                                                     "opencv-python-headless")}))
        (folder/"run.json").write_text(json.dumps(record, indent=2, allow_nan=False)+"\n")
        folder.rename(out)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(prog="strikelab.replay", description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--kicking-foot", choices=SIDES, default="right")
    parser.add_argument("--out", type=Path, required=True, help="a new folder for the replay")
    parser.add_argument("--onset-frame", type=int, metavar="N",
                        help="first frame where the ball moves, from the review page")
    parser.add_argument("--by-hand", type=Path, metavar="JSON",
                        help="kick frame and ball circle saved by the local page, for a kick "
                             "where no frame was found")
    args = parser.parse_args(argv)
    if not args.recording.is_file():
        parser.error(f"No recording at {args.recording}")
    if args.out.exists():
        parser.error(f"{args.out} already exists. Choose a new folder")
    try:
        if args.by_hand and args.onset_frame is not None:
            parser.error("Use --by-hand or --onset-frame, not both")
        hand = json.loads(args.by_hand.read_text()) if args.by_hand else None
        record = replay(args.recording, args.kicking_foot, args.out, args.onset_frame, hand)
    except (OSError, ValueError, IndexError, EOFError, RuntimeError) as exc:
        print(f"No replay made for {args.recording.name}. {exc}", file=sys.stderr)
        return 1
    print(f"Open {args.out/'index.html'}  ({record['seconds']['total']} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
