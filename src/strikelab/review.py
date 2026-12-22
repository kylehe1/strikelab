"""Local page for choosing the first visible ball movement by hand."""

import html
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import frames
from .pages import STYLE, plain

PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>StrikeLab · Choose the frame · NAME</title>
<style>
STYLE
h1{font-size:clamp(24px,2.6vw,36px)}.band p:not(.home){max-width:1000px;margin:8px 0 0}
.views{display:grid;grid-template-columns:1.6fr 1fr;border-bottom:1px solid var(--ink)}
figure{margin:0}figure+figure{border-left:1px solid var(--ink)}canvas{width:100%;display:block;background:var(--ink)}
figcaption{color:var(--muted);font-size:14px;padding:8px 20px}
.three{display:grid;grid-template-columns:repeat(3,1fr);border-bottom:1px solid var(--ink)}
.three>div{padding:10px 20px;border-right:1px solid var(--ink)}.three>div:last-child{border:0}
.three b,.three output{display:block;font:800 20px/1.3 var(--display);letter-spacing:-.03em}
.three .seen{background:var(--ink);color:#fff}.three .mine.set{background:var(--green);color:#fff}
.three small{font:12px var(--mono);display:block;min-height:1.5em}
/* Always in reach while looking at the frames. */
.dock{position:sticky;bottom:0;background:var(--paper);border-bottom:1px solid var(--ink)}
.scrub{position:relative;margin:0 20px;padding-top:26px}
input[type=range]{width:100%;margin:0;display:block;height:28px;appearance:none;-webkit-appearance:none;background:linear-gradient(var(--ink),var(--ink)) center/100% 2px no-repeat;cursor:pointer}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:16px;height:26px;background:var(--ink);border:0}
input[type=range]::-moz-range-thumb{width:16px;height:26px;background:var(--ink);border:0;border-radius:0}
.flag{position:absolute;top:6px;height:24px;border-left:2px solid var(--green);padding-left:5px;font:11px/1 var(--mono);white-space:nowrap;color:var(--green);pointer-events:none}
.flag.left{border-left:0;border-right:2px solid var(--ink);padding:0 5px 0 0;color:var(--ink);transform:translateX(-100%)}
.steps{padding:10px 20px 14px}.steps label{font-size:15px}
#confirm{margin-left:auto}#hint:not(:empty){font-size:14px}
code{display:block;background:#fff;border:1px solid var(--ink);padding:12px;font:14px/1.5 var(--mono);overflow-wrap:anywhere;user-select:all;margin-bottom:12px}
#chosen{border-bottom:1px solid var(--ink);padding:16px 20px}#chosen p{margin:0 0 12px}
.foot{margin:0;padding:16px 20px;color:var(--muted);max-width:1000px}
@media(max-width:900px){.views{grid-template-columns:1fr}figure+figure{border-left:0;border-top:1px solid var(--ink)}}
@media(max-width:700px){#confirm{width:100%}.three>div{padding:10px}.three b,.three output{font-size:15px}.three small{font-size:11px}}
</style>
<div class="sheet">
<header class="top"><span class="brand">strikelab</span><span class="m">Choose the frame / NAME</span><span class="lines"></span></header>
<div class="band"><h1>When does the ball first move?</h1>
<p>StrikeLab was not sure, so it needs your eyes. REASON Step through the frames and confirm the first one where the ball has visibly moved.</p></div>
<main>
<div class="views">
<figure><canvas id="full" width="1920" height="1080"></canvas><figcaption>Full frame. The green circle is where StrikeLab thinks the ball was resting.</figcaption></figure>
<figure><canvas id="zoom" width="960" height="864"></canvas><figcaption>Close-up. The circle stays put, so the ball leaves it when it moves.</figcaption></figure>
</div>
<div class="three">
<div><span class="m k">StrikeLab suggests</span><b id="suggested"></b><small>A guess to check</small></div>
<div class="seen"><span class="m">You are looking at</span><output id="where" aria-live="polite"></output><small id="gap"></small></div>
<div class="mine" id="mine"><span class="m">You confirmed</span><b id="confirmed">Nothing yet</b><small id="mark"></small></div>
</div>
<div class="dock"><div class="scrub"><span class="flag left" id="guessflag">Suggested</span><span class="flag" id="myflag" hidden>Yours</span>
<input id="slider" type="range" aria-label="Frame"></div>
<nav class="steps" aria-label="Frames"><button id="back5">← 5</button><button id="back">← Frame</button><button id="next">Frame →</button><button id="next5">5 →</button>
<button id="guess">Go to suggested frame</button><label><input id="circle" type="checkbox" checked> Show circle</label>
<span id="hint"></span><button class="go" id="confirm"></button></nav></div>
<section id="chosen" hidden><p>You confirmed frame <strong id="number"></strong>. <span id="how">Run this command from the StrikeLab folder to make the replay:</span></p>
<code id="command"></code><nav><button id="copy">Copy command</button><button class="go" id="make" hidden>Make the replay</button><button id="clear">Clear my choice</button></nav>
<p id="problem" class="problem" role="alert"></p></section>
<p class="foot">The left and right arrow keys step one frame. If the circle is on the wrong ball, or you cannot tell when it moves, stop here without confirming. Choosing a frame does not fix a wrong ball position.</p>
<details class="foot"><summary>Exact detector message</summary><p>WARNING</p></details>
</main></div>
<script>
const data=DATA
const $=id=>document.getElementById(id), full=$('full').getContext('2d'), zoom=$('zoom').getContext('2d')
const images=new Map(), slider=$('slider')
let frame=data.start, chosen=null
slider.min=data.first; slider.max=data.last
$('suggested').textContent='Frame '+data.guess
// The slider's 16px thumb never hangs over its ends.
const place=(flag,i)=>{const p=(i-data.first)/(data.last-data.first);flag.style.left='calc(8px + '+p+' * (100% - 16px))'}
place($('guessflag'),data.guess)
// Keep a few decoded neighbours only. Native frames are large.
function load(i){
 if(!images.has(i)){const image=new Image();image.onload=()=>{if(i===frame)draw()};image.src=i+'.jpg';images.set(i,image)}
 return images.get(i)
}
function draw(){
 const image=images.get(frame)
 if(!image?.complete||!image.naturalWidth)return
 const {x,y,radius}=data.ball, wide=Math.min(1920,radius*7), high=wide*.9, scale=960/wide
 const left=Math.max(0,Math.min(1920-wide,x-wide/2)), top=Math.max(0,Math.min(1080-high,y-high/2))
 full.drawImage(image,0,0)
 zoom.imageSmoothingEnabled=false
 zoom.drawImage(image,left,top,wide,high,0,0,960,864)
 if($('circle').checked)for(const [c,cx,cy,r,w] of [[full,x,y,radius,4],[zoom,(x-left)*scale,(y-top)*scale,radius*scale,3]]){
  c.strokeStyle='#8dff5a';c.lineWidth=w;c.beginPath();c.arc(cx,cy,r,0,7);c.stroke()
 }
 document.body.dataset.drawn=frame
}
function show(i){
 frame=Math.max(data.first,Math.min(data.last,i))
 for(const key of images.keys())if(Math.abs(key-frame)>6)images.delete(key)
 for(let j=0;j<4;j++)for(const n of [frame+j,frame-j])if(n>=data.first&&n<=data.last)load(n)
 const ms=data.ms[frame-data.first], gap=frame-data.guess
 $('where').textContent='Frame '+frame
 $('gap').textContent=gap?Math.abs(gap)+(gap>0?' after':' before')+' suggested, '+(ms>0?'+':'')+ms.toFixed(1)+' ms':'The suggested frame'
 $('confirm').textContent='The ball first moves in frame '+frame
 slider.value=frame
 $('back').disabled=$('back5').disabled=frame===data.first
 $('next').disabled=$('next5').disabled=frame===data.last
 $('confirm').disabled=frame===data.first
 $('hint').textContent=frame===data.first?'Step forward first, so you can see the ball still before it moves.':''
 draw()
}
function choose(i){
 chosen=i
 $('chosen').hidden=i===null
 $('number').textContent=i??''
 $('confirmed').textContent=i===null?'Nothing yet':'Frame '+i
 $('mark').textContent=i===null?'':'This becomes time zero'
 $('mine').classList.toggle('set',i!==null)
 $('myflag').hidden=i===null
 if(i!==null)place($('myflag'),i)
 $('command').textContent=i===null?'':data.command+' --onset-frame '+i
 $('copy').textContent='Copy command'
}
$('back').onclick=()=>show(frame-1); $('next').onclick=()=>show(frame+1)
$('back5').onclick=()=>show(frame-5); $('next5').onclick=()=>show(frame+5)
$('guess').onclick=()=>show(data.guess); $('circle').onchange=draw
slider.oninput=()=>show(Number(slider.value))
$('confirm').onclick=()=>{choose(frame);$('chosen').scrollIntoView({block:'nearest'})}
$('clear').onclick=()=>choose(null)
$('copy').onclick=async()=>{
 try{await navigator.clipboard.writeText($('command').textContent);$('copy').textContent='Copied'}
 catch{getSelection().selectAllChildren($('command'));$('copy').textContent='Press Cmd+C or Ctrl+C'}
}
// Opened from the local StrikeLab page, the choice continues the same kick without a command.
if(location.pathname.startsWith('/runs/')){
 $('command').hidden=$('copy').hidden=true;$('make').hidden=false;$('how').textContent='It becomes time zero in the replay.'
 $('make').onclick=async()=>{
  $('make').disabled=true;$('problem').textContent=''
  try{
   const reply=await fetch('../onset',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({frame:chosen})})
   const answer=await reply.json()
   if(reply.ok||location.pathname.includes(answer.run))return location.replace('../')
   $('problem').textContent=answer.error
  }catch{$('problem').textContent='StrikeLab is not answering. Check that it is still running, then try again.'}
  $('make').disabled=false
 }
}
document.onkeydown=e=>{
 if(e.target===slider||!['ArrowLeft','ArrowRight'].includes(e.key))return
 e.preventDefault();show(frame+(e.key==='ArrowRight'?1:-1))
}
show(frame)
</script></html>
"""


def make(folder, recording, result, source, first, last, command):
    """Save every native frame from first to last with a page to step through them."""
    import cv2
    from fractions import Fraction

    record = dict(recording=recording.name, source_sha256=source, first=first, last=last,
                  onset=result["onset"], ball=result["ball"], warnings=result["warnings"],
                  command=command)
    if folder.exists():
        try:
            same = json.loads((folder/"review.json").read_text()) == record
        except (OSError, ValueError):
            same = False
        if not same:
            raise ValueError(f"{folder} already exists. Choose another --out")
        return
    pts, base = result["video"]["pts"], Fraction(result["video"]["time_base"])
    guess = result["onset"]["frame"]
    data = dict(first=first, last=last, guess=guess, start=max(first, guess-5), command=command,
                ball={key: result["ball"][key] for key in ("x", "y", "radius")},
                ms=[float((p-pts[guess])*base*1000) for p in pts[first:last+1]])
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent, prefix=".review-") as temp:
        work = Path(temp)/"review"
        work.mkdir()
        for i, image in enumerate(frames.read(recording, pts, base, first, last), first):
            if not cv2.imwrite(str(work/f"{i}.jpg"), image[:, :, ::-1],
                               [cv2.IMWRITE_JPEG_QUALITY, 95]):
                raise OSError(f"Cannot write review frame {i}")
        page = PAGE
        for key, value in dict(STYLE=STYLE, REASON=html.escape(plain(result["warnings"])),
                               WARNING=html.escape("; ".join(result["warnings"])),
                               NAME=html.escape(recording.stem)).items():
            page = page.replace(key, value)
        # The path is data inside a script, so it cannot be allowed to close the tag.
        page = page.replace("=DATA\n", "="+json.dumps(data).replace("<", "\\u003c")+"\n")
        (work/"index.html").write_text(page)
        (work/"review.json").write_text(json.dumps(record, indent=2)+"\n")
        work.rename(folder)
