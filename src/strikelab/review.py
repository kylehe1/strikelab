"""Local page for choosing the first visible ball movement by hand."""

import html
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import frames

PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>StrikeLab · Choose the frame · NAME</title>
<style>
*{box-sizing:border-box}body{background:#11160f;color:#edf4df;font:16px/1.5 system-ui;margin:1.5vw auto;padding:0 2vw;max-width:1700px}
h1{font-size:26px;margin:8px 0}p{color:#beccb4;margin:8px 0}strong,output{color:#bbf778}
.views{display:grid;grid-template-columns:1.6fr 1fr;gap:12px}figure{margin:0}canvas{width:100%;display:block;background:#000}
figcaption{color:#beccb4;font-size:14px;margin-top:4px}
nav{display:flex;flex-wrap:wrap;gap:9px;align-items:center;margin:12px 0}
button{font:600 15px ui-monospace,monospace;background:#26331f;border:1px solid #526944;color:#e4f4d7;padding:10px 15px;border-radius:6px;cursor:pointer}
button:hover,button:focus-visible{border-color:#bbf778}[hidden]{display:none!important}button:disabled{opacity:.4;cursor:default}#confirm,#make{background:#bbf778;color:#152208}
input[type=range]{width:100%}output{font:600 20px ui-monospace,monospace}
code{display:block;background:#1d2718;border:1px solid #526944;padding:12px;border-radius:6px;overflow-wrap:anywhere;color:#edf4df;user-select:all}
#chosen{border-top:1px solid #435239;margin-top:16px;padding-top:8px}
@media(max-width:900px){.views{grid-template-columns:1fr}}
</style>
<h1>NAME · When does the ball first move?</h1>
<p>StrikeLab stopped because it was unsure: <strong>WARNING</strong>. Step through the original frames and find the first one where the ball has visibly moved.</p>
<div class="views">
<figure><canvas id="full" width="1920" height="1080"></canvas><figcaption>Full frame. The green circle is where StrikeLab thinks the ball was resting.</figcaption></figure>
<figure><canvas id="zoom" width="960" height="864"></canvas><figcaption>Close-up of the same spot. The view and circle stay fixed, so the ball leaves them when it moves.</figcaption></figure>
</div>
<input id="slider" type="range" aria-label="Frame">
<nav><button id="back5">← 5</button><button id="back">← Frame</button><button id="next">Frame →</button><button id="next5">5 →</button>
<button id="guess">StrikeLab's guess</button><label><input id="circle" type="checkbox" checked> Show circle</label>
<output id="where" aria-live="polite"></output></nav>
<p>Use the left and right arrow keys to step. If the circle is on the wrong ball, or you cannot tell when it moves, close this page. Choosing a frame does not fix a wrong ball position.</p>
<nav><button id="confirm">The ball first moves in this frame</button><span id="hint"></span></nav>
<section id="chosen" hidden><p>You chose frame <strong id="number"></strong>. <span id="how">Run this command from the StrikeLab folder to make the replay:</span></p>
<code id="command"></code><nav><button id="copy">Copy command</button><button id="make" hidden>Make the replay</button><button id="clear">Clear choice</button></nav>
<p id="problem" role="alert"></p></section>
<script>
const data=DATA
const $=id=>document.getElementById(id), full=$('full').getContext('2d'), zoom=$('zoom').getContext('2d')
const images=new Map(), slider=$('slider')
let frame=data.start, chosen=null
slider.min=data.first; slider.max=data.last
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
 if($('circle').checked)for(const [c,cx,cy,r,w] of [[full,x,y,radius,4],[zoom,(x-left)*scale,(y-top)*scale,radius*scale,2]]){
  c.strokeStyle='#bbf778';c.lineWidth=w;c.beginPath();c.arc(cx,cy,r,0,7);c.stroke()
 }
 document.body.dataset.drawn=frame
}
function show(i){
 frame=Math.max(data.first,Math.min(data.last,i))
 for(const key of images.keys())if(Math.abs(key-frame)>6)images.delete(key)
 for(let j=0;j<4;j++)for(const n of [frame+j,frame-j])if(n>=data.first&&n<=data.last)load(n)
 const ms=data.ms[frame-data.first], gap=frame-data.guess
 $('where').textContent='Frame '+frame+'   '+(gap?(gap>0?'+':'')+gap+' from guess, '+(ms>0?'+':'')+ms.toFixed(1)+' ms':"StrikeLab's guess")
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
        for key, value in dict(NAME=html.escape(recording.stem),
                               WARNING=html.escape("; ".join(result["warnings"]))).items():
            page = page.replace(key, value)
        # The path is data inside a script, so it cannot be allowed to close the tag.
        page = page.replace("=DATA\n", "="+json.dumps(data).replace("<", "\\u003c")+"\n")
        (work/"index.html").write_text(page)
        (work/"review.json").write_text(json.dumps(record, indent=2)+"\n")
        work.rename(folder)
