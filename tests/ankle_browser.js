// Appended only to an isolated test copy. No model or reference measurements.
(async () => {
  function check(valid, msg) { if (!valid) throw Error(msg); }
  async function until(fn) {
    for (let i=0; i<5000; i++) {
      if (fn()) return;
      await new Promise(resolve => setTimeout(resolve,10));
    }
    throw Error("Timeout " + fn);
  }
  function input(id,value,event="input") {
    $(id).value=value;
    $(id).dispatchEvent(new Event(event));
  }
  function clickPhoto(x,y) {
    const r=$("photo").getBoundingClientRect();
    $("photo").dispatchEvent(new MouseEvent("click",{clientX:r.left+x*r.width,clientY:r.top+y*r.height}));
  }
  function start(id) {
    input("reviewer",id);
    input("exposure","unknown","change");
    $("begin").click();
  }
  await until(() => !$("begin").disabled);
  const rect={left:30,top:60,right:990,bottom:600,width:960,height:540};
  const native=mapping(rect,1920,1080,{x:0,y:0,zoom:1});
  check(native.native(29,60)===null && native.native(990,90)===null &&
        native.native(60,600)===null && native.native(60,59)===null,"letterbox");
  check(native.native(30.25,60.25).x === 0 && native.native(989.75,599.75).y===1079,"pixel edges");
  for (const scale of [.2,.543,1.75]) {
    const r={...rect,width:1920*scale,height:1280*scale,right:30+1920*scale,bottom:60+1280*scale};
    const m=mapping(r,1920,1280,{x:900,y:320,zoom:2});
    const xy=m.native(r.left+200.5*scale,r.top+400.5*scale);
    check(xy.x===999.75 && xy.y===519.75,"crop center");
    check(m.native(...m.display(xy)).x===xy.x && m.sx===scale*2,"round trip");
  }
  if (!sessionStorage.getItem("tested")) {
    const priorKick = packet.kick==="04";
    check($("setup").textContent.includes("Kick "+packet.kick),"packet identity");
    check($("exposure").disabled===priorKick,"Kyle exposure");
    if(!priorKick) {
      check($("exposure").value==="" && packet.key.startsWith(packet.kick+"-"),"fresh packet");
      input("exposure","none","change");
    }
    $("begin").click();
    await until(() => ready);
    check(draft.reviewer==="Kyle" && draft.exposure===(priorKick?"both":"none") && !$("setup").open,"default start");
    $("identity").click();
    start("Tester");
    await until(() => ready);
    check($("photo").naturalHeight===1280 && draft.index===0,"first image");
    clickPhoto(.4,.6);
    check(active==="right","advance");
    clickPhoto(.7,.8);
    const old=JSON.stringify(current());
    clickPhoto(.2,.7);
    check(JSON.stringify(current())===old,"locked");
    $("leftEdit").click(); clickPhoto(.3,.4);
    check(JSON.stringify(current())!==old,"correct");
    $("undo").click();
    check(JSON.stringify(current())===old,"undo");
    $("rightEdit").click(); clickPhoto(.6,.7);
    $("full").click();
    await until(() => ready && $("photo").naturalHeight===1080);
    const m=transform(), left=current().left;
    check(m.native(...m.display(left)).y===left.y,"view alignment");
    const [x,y]=m.display(left), stage=$("stage").getBoundingClientRect();
    const ctx=$("marks").getContext("2d");
    const rgba=ctx.getImageData((x-stage.left+5)*devicePixelRatio,(y-stage.top)*devicePixelRatio,1,1).data;
    check(rgba[3]>0,"marker drawn");
    $("crop").click(); await until(() => ready);
    input("notes",'right, "blurred"');
    $("finish").click();
    check($("result").open && $("resultTitle").textContent.includes("incomplete"),"incomplete");
    $("return").click();
    $("next").click();
    check(!current().left.x && active==="left","fresh row");
    $("prev").click();
    check(current().right.x!=null,"previous");
    $("identity").click(); start("Another");
    check(current().left.x==null,"reviewer isolated");
    $("identity").click(); start("Tester");
    check(current().left.x!=null,"reviewer resume");
    $("incomplete").click();
    check(draft.index===1,"jump");
    sessionStorage.setItem("tested","1");
    location.reload();
    return;
  }
  check(draft.reviewer==="Tester" && draft.index===1 && draft.answers[0].right.x!=null,"reload");
  $("play").click(); await until(() => $("movie").naturalWidth===640);
  $("close").click();
  for(let i=0;i<packet.frames.length;i++) {
    $("frames").children[i].click();
    await until(() => ready);
    if(i) {clickPhoto(.27,.45);clickPhoto(.7,.8);}
    input("leftState","planted","change");
    input("rightState","raised","change");
    input("leftRadius","0"); $("rightRadii").children[1].click();
    check(current().right.radius===6,"preset");
    input("rightRadius","9");
    if(i===1) {
      $("rightSkip").click();
      check(current().right.x==null && current().right.radius==null,"clear unresolved");
    }
    input("quality","partial","change");
    check(complete(current()),"complete "+i);
  }
  $("finish").click();
  await until(() => $("result").open);
  check($("resultTitle").textContent==="CSV saved" && $("message").textContent.includes("-Tester-"),"CSV");
  document.body.textContent="REVIEW_PASS";
})().catch(error=>document.body.textContent="REVIEW_FAIL "+error.stack);
