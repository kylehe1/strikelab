"use strict";
const $ = id => document.getElementById(id);
const sides = ["left", "right"];
const names = {left:"Left · supporting", right:"Right · kicking"};
let draft, active, ready = false, crop = true;
let historyRows = [];
const current = () => draft.answers[draft.index];
const frame = () => packet.frames[draft.index];
const key = id => "ankles:" + packet.key + ":" + id;
const sessionKey = () => "active:" + packet.key;
const reviewed = point => point.x != null || point.unresolved;
const complete = row => row.quality && sides.every(side => {
  const p = row[side];
  return p.state && (p.unresolved || (p.x != null && p.radius != null));
});

function mapping(rect, width, height, view) {
  // Client positions and getBoundingClientRect use CSS pixels, including at browser zoom.
  const sx = rect.width * view.zoom / width, sy = rect.height * view.zoom / height;
  return {
    sx, sy,
    native(x, y) {
      if (x < rect.left || x >= rect.right || y < rect.top || y >= rect.bottom) return null;
      const clamp = (v, max) => Math.max(0, Math.min(max, Math.round(v * 1000) / 1000));
      return {x:clamp(view.x + (x - rect.left) / sx - .5, 1919),
              y:clamp(view.y + (y - rect.top) / sy - .5, 1079)};
    },
    display(p) {
      return [rect.left + (p.x - view.x + .5) * sx, rect.top + (p.y - view.y + .5) * sy];
    }
  };
}

function transform() {
  const img = $("photo");
  return mapping(img.getBoundingClientRect(), img.naturalWidth, img.naturalHeight,
    crop && frame().crop ? frame() : {x:0,y:0,zoom:1});
}

function draw() {
  const canvas = $("marks"), stage = $("stage").getBoundingClientRect();
  const ratio = devicePixelRatio || 1;
  canvas.width = Math.round(stage.width * ratio);
  canvas.height = Math.round(stage.height * ratio);
  canvas.style.width = stage.width + "px";
  canvas.style.height = stage.height + "px";
  if (!ready) return;
  const ctx = canvas.getContext("2d"), map = transform();
  ctx.scale(ratio, ratio);
  ctx.translate(-stage.left, -stage.top);
  const rect = $("photo").getBoundingClientRect();
  ctx.beginPath();
  ctx.rect(rect.left, rect.top, rect.width, rect.height);
  ctx.clip();
  for (const side of sides) {
    const p = current()[side];
    if (p.x == null) continue;
    const [x,y] = map.display(p);
    const color = getComputedStyle($(side)).getPropertyValue("--tone");
    ctx.beginPath();
    ctx.arc(x,y,5,0,2*Math.PI);
    if (p.radius > 0) {
      ctx.moveTo(x+p.radius*map.sx,y);
      ctx.ellipse(x,y,p.radius*map.sx,p.radius*map.sy,0,0,2*Math.PI);
    }
    ctx.lineWidth = 3.5;
    ctx.strokeStyle = "#10171d";
    ctx.stroke();
    ctx.lineWidth = 2;
    ctx.strokeStyle = color;
    ctx.stroke();
    const dx = side === "left" ? -23 : 12;
    const tx = Math.min(rect.right-15, Math.max(rect.left+3,x+dx));
    const ty = y < rect.top+25 ? y+23 : y-10;
    ctx.font = "bold 16px system-ui";
    const letter = side[0].toUpperCase();
    ctx.lineWidth = 4;
    ctx.strokeStyle = "#10171d";
    ctx.strokeText(letter,tx,ty);
    ctx.fillStyle = color;
    ctx.fillText(letter,tx,ty);
  }
}

function save() {
  try {
    localStorage.setItem(key(draft.reviewer),JSON.stringify(draft));
    sessionStorage.setItem(sessionKey(),draft.reviewer);
    $("saved").textContent = "Draft saved locally";
  } catch {
    $("saved").textContent = "Draft not saved — allow browser storage";
  }
}

function refresh() {
  const row = current();
  $("prompt").textContent = active ? names[active] + " ankle" : "Check both ankles";
  $("photo").style.cursor = active ? "crosshair" : "default";
  $("progress").textContent = "Frame " + row.frame + "  ·  " +
    draft.answers.filter(complete).length + " / " + packet.frames.length + " complete";
  $("undo").disabled = !historyRows.length;
  $("prev").disabled = draft.index === 0;
  $("next").disabled = draft.index === packet.frames.length-1;
  $("crop").disabled = !frame().crop;
  $("crop").setAttribute("aria-pressed",crop && frame().crop);
  $("full").setAttribute("aria-pressed",!crop || !frame().crop);
  Array.from($("frames").children).forEach((button,i) => {
    button.classList.toggle("done",!!complete(draft.answers[i]));
    button.setAttribute("aria-current",draft.index === i);
  });
  for (const side of sides) {
    const p = row[side];
    $(side).classList.toggle("active",active === side);
    $(side+"Info").textContent = p.unresolved ? "Unresolvable" : p.x == null ? "Unreviewed" :
      "x " + p.x.toFixed(1) + "  ·  y " + p.y.toFixed(1);
    $(side+"State").value = p.state;
    $(side+"Radius").disabled = p.x == null;
    for (const btn of $(side+"Radii").children) {
      btn.disabled = p.x == null;
      btn.setAttribute("aria-pressed",p.radius === Number(btn.value));
    }
    if (document.activeElement !== $(side+"Radius") || p.x == null) $(side+"Radius").value = p.radius ?? "";
    $(side+"Skip").disabled = !!p.unresolved;
    $(side+"Edit").textContent = p.x == null ? "Select" : "Correct";
  }
  $("quality").value = row.quality;
  if (document.activeElement !== $("notes")) $("notes").value = row.notes;
  draw();
}

function change(fn) {
  historyRows.push({row:structuredClone(current()), active});
  fn(current());
  $("notice").textContent = "";
  save();
  refresh();
}

function advance() {
  active = sides.find(s => !reviewed(current()[s]));
}

function showImage() {
  ready = false;
  $("photo").style.visibility = "hidden";
  $("photo").src = "/" + frame().frame + (crop && frame().crop ? "-feet" : "") + ".png";
  refresh();
}

function go(index) {
  if (index < 0 || index >= packet.frames.length) return;
  draft.index = index;
  historyRows = [];
  advance();
  save();
  showImage();
}

$("photo").onload = () => {
  ready = true;
  $("photo").style.visibility = "visible";
  draw();
};
$("photo").onerror = () => { $("notice").textContent = "Image unavailable. Check the local launcher."; };
$("photo").onclick = event => {
  if (!ready || !active || event.detail > 1) return;
  const point = transform().native(event.clientX,event.clientY);
  if (!point) return;
  change(row => {
    Object.assign(row[active],point,{unresolved:false});
    advance();
  });
};
new ResizeObserver(draw).observe($("stage"));
window.addEventListener("resize", draw);
$("prev").onclick = () => go(draft.index-1);
$("next").onclick = () => go(draft.index+1);
$("incomplete").onclick = () => {
  for (let i=1; i<=packet.frames.length; i++) {
    const idx = (draft.index+i) % packet.frames.length;
    if (!complete(draft.answers[idx])) return go(idx);
  }
  $("notice").textContent = "Every frame is complete.";
};
$("undo").onclick = () => {
  const previous = historyRows.pop();
  draft.answers[draft.index] = previous.row;
  active = previous.active;
  save();
  refresh();
};
$("crop").onclick = () => {crop = true; showImage();};
$("full").onclick = () => {crop = false; showImage();};
$("play").onclick = () => { $("movie").src="/motion.apng"; $("motion").showModal(); };
$("close").onclick = () => $("motion").close();
$("motion").onclose = () => $("movie").removeAttribute("src");
$("notes").oninput = e => change(row => {row.notes = e.target.value;});
$("quality").onchange = e => change(row => {row.quality = e.target.value;});

function setupSide(side) {
  const box = document.createElement("div");
  box.className = "side";
  box.id = side;
  box.innerHTML = '<div class="row"><b>'+names[side]+'</b><button class="push" id="'+side+'Edit"></button></div>'+
    '<small id="'+side+'Info"></small><div class="row"><label>State<select id="'+side+'State">'+
    '<option value="">Choose</option></select></label><label>Radius · native px<input id="'+side+
    'Radius" type="number" min="0" max="1920" step="any" placeholder="px"></label></div>'+
    '<div class="radii" id="'+side+'Radii"></div>'+
    '<div class="row"><button id="'+side+'Skip">Unresolvable</button><small>Clears this point</small></div>';
  $("sides").append(box);
  packet.states.forEach(v => $(side+"State").add(new Option(v,v)));
  for (const radius of [3,6,12,20]) {
    const btn = document.createElement("button");
    btn.value = radius;
    btn.textContent = radius + " px";
    btn.onclick = () => change(row => {row[side].radius = radius;});
    $(side+"Radii").append(btn);
  }
  $(side+"Edit").onclick = () => {active = side; refresh();};
  $(side+"State").onchange = e => change(row => {row[side].state = e.target.value;});
  $(side+"Radius").oninput = e => change(row => {
    row[side].radius = e.target.validity.valid && e.target.value !== "" ? e.target.valueAsNumber : null;
  });
  $(side+"Skip").onclick = () => change(row => {
    row[side] = {state:row[side].state, unresolved:true};
    advance();
  });
}

function message(title, text) {
  $("resultTitle").textContent = title;
  $("message").textContent = text;
  $("result").showModal();
}
$("return").onclick = () => $("result").close();
$("finish").onclick = async () => {
  const missing = draft.answers.filter(row => !complete(row));
  if (missing.length) {
    message("Review incomplete","Check points, states, uncertainty and quality on frames " +
      missing.map(r => r.frame).join(", ") + ". Use Incomplete to jump to them.");
    return;
  }
  $("finish").disabled = true;
  try {
    const response = await fetch("/finish", {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify(draft)});
    const result = await response.json();
    if (!response.ok) throw Error(result.error);
    $("notice").textContent = "CSV saved · " + result.path;
    message("CSV saved",result.path);
  } catch (err) {
    message("Could not save CSV",err.message + " · Check the local launcher.");
  } finally { $("finish").disabled = false; }
};

function read(id) {
  return JSON.parse(localStorage.getItem(key(id)));
}

function identify() {
  const id = $("reviewer").value.trim();
  const previous = read(id);
  $("day").value = previous?.day ?? new Date().toLocaleDateString("sv-SE");
  $("exposure").disabled = packet.kick === "04" && id.toLowerCase() === "kyle";
  $("exposure").value = $("exposure").disabled ? "both" : previous?.exposure ?? "";
  $("resume").textContent = previous ? "Resume this reviewer's local draft." : "New draft";
}

function openDraft(id, prior) {
  crop = true;
  draft = prior ?? {key:packet.key, reviewer:id, index:0, answers:packet.frames.map(f => ({
    frame:f.frame, left:{state:""}, right:{state:""}, notes:"", quality:""
  }))};
  draft.day = $("day").value;
  draft.exposure = $("exposure").value;
  $("identity").textContent = id + " · Reviewer";
  $("notice").textContent = "";
  $("setup").close();
  go(draft.index);
}

$("setup").showModal();
$("setup").oncancel = e => { if (!draft) e.preventDefault(); };
$("profile").onsubmit = e => {
  e.preventDefault();
  const id = $("reviewer").value;
  openDraft(id,read(id));
};
$("identity").onclick = () => {
  $("reviewer").value = draft.reviewer;
  identify();
  $("setup").showModal();
};
$("reviewer").oninput = identify;
const packet = JSON.parse($("setup").dataset.packet);
try {
  sides.forEach(setupSide);
  packet.quality.forEach(v => $("quality").add(new Option(v,v)));
  packet.exposure.forEach(v => $("exposure").add(new Option(v,v)));
  packet.frames.forEach((f,i) => {
    const button = document.createElement("button");
    button.textContent = i+1;
    button.title = "Frame " + f.frame;
    button.onclick = () => go(i);
    $("frames").append(button);
  });
  const previous = sessionStorage.getItem(sessionKey());
  if (previous) $("reviewer").value = previous;
  identify();
  $("begin").disabled = false;
  if (previous && read(previous)) openDraft(previous,read(previous));
} catch (error) {
  $("resume").textContent = error.name === "SecurityError"
    ? "Allow local site storage for 127.0.0.1 and reload to use drafts."
    : "Review setup failed · " + error.message;
}
