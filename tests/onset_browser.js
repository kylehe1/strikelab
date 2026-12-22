
// Appended only to an isolated test copy, which runs on generated clips.
(async () => {
  const assert = (ok, message) => { if (!ok) throw Error(message); };
  const until = async (test, message) => {
    for (let i = 0; i < 3000; i++) {
      if (test()) return;
      await new Promise(resolve => setTimeout(resolve, 10));
    }
    throw Error("Timed out: " + message);
  };
  const drawn = i => until(() => document.body.dataset.drawn === `${clip.id}/${i}`, "frame " + i);
  const key = (name, shiftKey = false) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, shiftKey, bubbles: true, cancelable: true}));
  const pick = (name, value) => document.querySelector(`input[name=${name}][value=${value}]`).click();
  const scrub = i => { $("slider").value = i; $("slider").dispatchEvent(new Event("input")); };
  const pointer = (type, x, y) => {
    const r = $("zoom").getBoundingClientRect();
    $("zoom").dispatchEvent(new PointerEvent(type, {clientX: r.left + x * r.width, clientY: r.top + y * r.height, pointerId: 1}));
  };
  $("zoom").setPointerCapture = () => {};
  window.confirm = () => true;
  window.prompt = () => "Wrong note";
  await until(() => state && clip, "state");
  await drawn(0);
  assert(state.clips.length === 2 && $("back").disabled && $("lock").disabled, "start");
  for (let i = 1; i <= 3; i++) { $("next").click(); await drawn(i); }
  $("setBall").click(); pointer("pointerdown", .5, .5); pointer("pointermove", .6, .5); pointer("pointerup", .6, .5);
  assert(clip.answer.ball && !outlining, "outline");
  key("ArrowRight", true); await drawn(13); key("ArrowLeft"); await drawn(12);
  scrub(69); assert(!native && $("setMoved").disabled, "a preview cannot be marked");
  await drawn(69); assert($("next").disabled, "end");
  key("ArrowRight"); assert(frame === 69, "bounded");
  scrub(20); await drawn(20); $("setStill").click();
  $("next").click(); await drawn(21); $("next").click(); await drawn(22); $("setMoved").click();
  $("hidden").click(); pick("kind", "shot"); pick("exposure", "none");
  $("notes").value = "foot \"hides\" it"; $("notes").dispatchEvent(new Event("input"));
  await until(() => !waiting && !clip.missing.length, "first clip saved");
  $("goStill").click(); await drawn(20);
  $("full").onclick({clientX: 0, clientY: 0}); assert(region().x === 0 && region().y === 0, "aim");
  $("nextClip").click(); assert(clip.id === "R02" && !clip.answer.kind, "second clip"); await drawn(0);
  $("play").click(); await until(() => frame > 8, "playing"); $("play").click(); await drawn(frame);
  pick("kind", "none"); pick("exposure", "unsure");
  await until(() => !$("lock").disabled, "ready to lock");
  const saved = await (await fetch("/state")).json();
  assert(saved.clips[0].answer.still.frame === 20 && !saved.locked, "saved on the server");
  $("lock").click(); await until(() => state.locked, "locked");
  assert($("lock").hidden && !$("correct").hidden, "locked view");
  $("notes").value = "later"; $("notes").dispatchEvent(new Event("input"));
  $("correct").click(); await until(() => state.corrections === 1, "correction");
  assert(images.size < 140, "memory " + images.size);
  document.body.textContent = "REVIEW_PASS";
})().catch(error => { document.body.textContent = "REVIEW_FAIL " + error.stack + " " + $("problem")?.textContent; });
