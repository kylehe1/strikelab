const $ = id => document.getElementById(id);
const full = $("full").getContext("2d"), zoom = $("zoom").getContext("2d");
const images = new Map();
let state, clip, frame = 0, native = false, aim = {x: 960, y: 540}, outlining = false, drag = null;
let playing = 0, idle, waiting = 0, broken = false, queue = Promise.resolve();

function image(path) {
  if (!images.has(path)) {
    const img = new Image();
    img.onload = () => draw();
    img.onerror = () => {
      images.delete(path);
      if (path === nativePath(frame)) $("problem").textContent = "Cannot read this frame. Step away and back to retry.";
    };
    img.src = path;
    images.set(path, img);
  }
  return images.get(path);
}
const ready = img => img && img.complete && img.naturalWidth > 0;
const nativePath = i => `/frame/${clip.id}/${i}`;
const previewPath = i => `/preview/${clip.id}/${i - i % clip.step}`;
const seconds = i => (clip.pts[i] - clip.pts[0]) * clip.base;

function region() {
  const w = Number($("wide").value), h = w * .9;
  return {w, h, x: Math.max(0, Math.min(1920 - w, aim.x - w / 2)), y: Math.max(0, Math.min(1080 - h, aim.y - h / 2))};
}
function circle(c, x, y, r, width) {
  c.strokeStyle = "#9cf0bd"; c.lineWidth = width;
  c.beginPath(); c.arc(x, y, r, 0, 7); c.stroke();
}
function draw() {
  const exact = images.get(nativePath(frame)), quick = images.get(previewPath(frame));
  native = ready(exact);
  const img = native ? exact : ready(quick) ? quick : null;
  if (img) {
    const r = region(), k = img.naturalWidth / 1920, ball = drag || clip.answer.ball;
    full.drawImage(img, 0, 0, 1920, 1080);
    zoom.imageSmoothingEnabled = !native;
    zoom.drawImage(img, r.x * k, r.y * k, r.w * k, r.h * k, 0, 0, 960, 864);
    full.strokeStyle = "#ffffff90"; full.lineWidth = 3;
    full.strokeRect(r.x, r.y, r.w, r.h);
    // Only the reviewer's own outline is ever drawn, and only on the frame where it was made.
    if (ball && ball.frame === frame) {
      const s = 960 / r.w;
      circle(zoom, (ball.x - r.x) * s, (ball.y - r.y) * s, ball.radius * s, 2);
    }
  }
  label();
}
function label() {
  $("where").textContent = `Frame ${frame} of ${clip.frames - 1}   ${seconds(frame).toFixed(3)} s` + (native ? "" : "   preview");
  for (const id of ["setStill", "setMoved", "setBall"]) $(id).disabled = !native;
  $("back").disabled = $("back10").disabled = frame === 0;
  $("next").disabled = $("next10").disabled = frame === clip.frames - 1;
  document.body.dataset.drawn = native ? `${clip.id}/${frame}` : "";
}
function trim() {
  for (const path of images.keys()) {
    const [, kind, id, i] = path.split("/");
    if (id !== clip.id || Math.abs(i - frame) > (kind === "frame" ? 6 : 400)) images.delete(path);
  }
}
function show(i, settle = 0) {
  frame = Math.max(0, Math.min(clip.frames - 1, i));
  $("slider").value = frame;
  $("problem").textContent = "";
  if (outlining) outline(false);
  trim();
  image(previewPath(frame));
  clearTimeout(idle);
  // While the slider is moving, only small previews load.
  idle = setTimeout(() => {
    image(nativePath(frame));
    for (const n of [1, -1, 2, -2, 3]) if (frame + n >= 0 && frame + n < clip.frames) image(nativePath(frame + n));
  }, settle);
  draw();
}
function stop() {
  playing++;
  $("play").textContent = "Play";
}
async function play() {
  const run = ++playing, from = seconds(frame), start = performance.now();
  $("play").textContent = "Pause";
  while (run === playing) {
    const now = from + (performance.now() - start) / 1000;
    let i = frame;
    while (i < clip.frames - 1 && seconds(i + 1) <= now) i++;
    frame = i;
    $("slider").value = i;
    image(previewPath(i));
    for (let n = 1; n < 10; n++) if (i + n * clip.step < clip.frames) image(previewPath(i + n * clip.step));
    trim();
    if (ready(images.get(previewPath(i)))) draw();
    if (i === clip.frames - 1) break;
    await new Promise(resolve => setTimeout(resolve, 15));
  }
  if (run === playing) { stop(); show(frame); }
}
function move(i, settle) { stop(); show(i, settle); }

function outline(on) {
  outlining = on; drag = null;
  $("setBall").setAttribute("aria-pressed", on);
}
function point(event, canvas) {
  const r = canvas.getBoundingClientRect();
  return {x: (event.clientX - r.left) / r.width, y: (event.clientY - r.top) / r.height};
}
function native_point(event) {
  const p = point(event, $("zoom")), r = region();
  return {x: r.x + p.x * r.w, y: r.y + p.y * r.h};
}
$("full").onclick = event => {
  const p = point(event, $("full"));
  aim = {x: p.x * 1920, y: p.y * 1080};
  draw();
};
$("zoom").onpointerdown = event => {
  if (!outlining || !native) return;
  $("zoom").setPointerCapture?.(event.pointerId);
  const p = native_point(event);
  drag = {frame, x: Math.min(1919, p.x), y: Math.min(1079, p.y), radius: 0};
};
$("zoom").onpointermove = event => {
  if (!drag) return;
  const p = native_point(event);
  drag.radius = Math.hypot(p.x - drag.x, p.y - drag.y);
  draw();
};
$("zoom").onpointerup = () => {
  if (!drag) return;
  const round = v => Math.round(v * 10) / 10, ball = drag;
  outline(false);
  if (ball.radius >= 1 && ball.radius <= 540)
    change({ball: {frame: ball.frame, pts: clip.pts[ball.frame], x: round(ball.x), y: round(ball.y), radius: round(ball.radius)}});
  draw();
};
$("zoom").onpointercancel = () => { outline(false); draw(); };

async function send(path, body) {
  const response = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const reply = await response.json();
  if (!response.ok) throw Error(reply.error);
  return reply;
}
function change(values) {
  Object.assign(clip.answer, values);
  fill();
  if (state.locked) return;
  const target = clip, answer = structuredClone(clip.answer);
  waiting++; status();
  // One request at a time, so an older answer can never land after a newer one.
  queue = queue.then(async () => {
    try {
      target.missing = (await send("/save", {clip: target.id, answer})).missing;
      target.unsaved = false;
    } catch (error) {
      target.unsaved = true;
      $("problem").textContent = `Not saved. ${error.message}`;
    }
    waiting--; status(); fill();
  });
}
function status() {
  broken = state.clips.some(c => c.unsaved);
  const done = state.clips.filter(c => !c.missing.length).length;
  $("progress").textContent = `${done} of ${state.clips.length} clips finished`;
  $("saved").textContent = state.locked ? `Locked ${new Date(state.locked).toLocaleString()}` +
    (state.corrections ? `, ${state.corrections} correction(s) saved separately` : "") :
    waiting ? "Saving" : broken ? "Not saved. Change the marked clip again to retry." : "Saved";
  $("lock").hidden = Boolean(state.locked);
  $("lock").disabled = done < state.clips.length || waiting > 0 || broken;
  for (const [n, c] of state.clips.entries()) {
    const button = $("clips").children[n];
    button.className = c.missing.length ? "" : "done";
    button.setAttribute("aria-current", c === clip);
    button.style.borderColor = c.unsaved ? "#ffb0a0" : "";
  }
}
function fill() {
  const a = clip.answer;
  for (const name of ["kind", "exposure"])
    for (const input of document.getElementsByName(name)) input.checked = input.value === a[name];
  for (const [name, id] of [["still", "Still"], ["moved", "Moved"], ["ball", "Ball"]]) {
    $(name).textContent = a[name] ? `Frame ${a[name].frame}` : "Not set";
    $("go" + id).disabled = $("clear" + id).disabled = !a[name];
  }
  $("hidden").checked = a.hidden;
  if ($("notes").value !== a.notes) $("notes").value = a.notes;
  $("missing").replaceChildren(...clip.missing.map(m => Object.assign(document.createElement("li"), {textContent: m})));
  $("correct").hidden = !state.locked;
}
function open(next) {
  stop();
  clip = next; aim = {x: 960, y: 540};
  $("slider").max = clip.frames - 1;
  fill(); status(); show(0);
}

for (const name of ["kind", "exposure"])
  for (const input of document.getElementsByName(name)) input.onchange = () => change({[name]: input.value});
for (const [name, id] of [["still", "Still"], ["moved", "Moved"]])
  $("set" + id).onclick = () => { if (native) change({[name]: {frame, pts: clip.pts[frame]}}); };
for (const [name, id] of [["still", "Still"], ["moved", "Moved"], ["ball", "Ball"]]) {
  $("go" + id).onclick = () => {
    if (name === "ball") aim = {x: clip.answer.ball.x, y: clip.answer.ball.y};
    move(clip.answer[name].frame);
  };
  $("clear" + id).onclick = () => { change({[name]: null}); draw(); };
}
$("setBall").onclick = () => outline(!outlining);
$("hidden").onchange = () => change({hidden: $("hidden").checked});
$("notes").oninput = () => change({notes: $("notes").value});
$("wide").onchange = draw;
$("slider").oninput = () => move(Number($("slider").value), 200);
$("play").onclick = () => {
  if ($("play").textContent === "Pause") return move(frame);
  if (frame === clip.frames - 1) frame = 0;
  play();
};
$("back").onclick = () => move(frame - 1); $("next").onclick = () => move(frame + 1);
$("back10").onclick = () => move(frame - 10); $("next10").onclick = () => move(frame + 10);
$("nextClip").onclick = () => {
  const n = state.clips.indexOf(clip), order = [...state.clips.slice(n + 1), ...state.clips.slice(0, n)];
  open(order.find(c => c.missing.length) || order[0]);
};
$("lock").onclick = async () => {
  if (!confirm("Lock all your answers? They cannot be edited afterwards. Later corrections are saved separately.")) return;
  try {
    Object.assign(state, await send("/freeze", {answers: Object.fromEntries(state.clips.map(c => [c.id, c.answer]))}));
    $("problem").textContent = "";
  } catch (error) { $("problem").textContent = `Not locked. ${error.message}`; }
  fill(); status();
};
$("correct").onclick = async () => {
  const reason = prompt("What are you correcting, and why? The locked answers stay as they are.");
  if (!reason) return;
  try {
    Object.assign(state, await send("/correct", {clip: clip.id, answer: clip.answer, reason}));
    $("problem").textContent = "";
  } catch (error) { $("problem").textContent = `Correction not saved. ${error.message}`; }
  status();
};
document.onkeydown = event => {
  if (!["ArrowLeft", "ArrowRight"].includes(event.key) || event.target.matches("textarea,select,input[type=radio]")) return;
  event.preventDefault();
  move(frame + (event.key === "ArrowRight" ? 1 : -1) * (event.shiftKey ? 10 : 1));
};
window.onbeforeunload = event => { if (waiting || broken) event.preventDefault(); };

(async () => {
  state = await (await fetch("/state")).json();
  for (const c of state.clips) $("clips").append(Object.assign(document.createElement("button"), {textContent: c.id, onclick: () => open(c)}));
  open(state.clips.find(c => c.missing.length) || state.clips[0]);
})().catch(error => { $("problem").textContent = `Cannot load the review. ${error.message}`; });
