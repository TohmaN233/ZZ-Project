"""Exercise the real Force layout, including duplicate Force IDs on opposite sides."""
import pytest

from test_frontend_fx import BROWSER, _run_fx_test_page, duel_fx_fixture


@pytest.mark.skipif(BROWSER is None, reason="Chrome required for layout checks")
def test_force_target_switch_and_clear(duel_fx_fixture, tmp_path):
    page = r"""<!doctype html><html><head><meta charset="utf-8"><base href="ORIGIN/">
<link rel="stylesheet" href="/static/styles.css"><link rel="stylesheet" href="/static/fx.css">
<link rel="stylesheet" href="/static/duel3d/stage.css"></head>
<body><main id="app" class="app duel-app"></main>
<script>window.ZZ_DEFER_BOOT=true;</script>
<script src="/static/api-client.js"></script><script src="/static/multiplayer-card-policy.js"></script>
<script src="/static/duel-layout.js"></script><script src="/static/duel-dom.js"></script>
<script src="/static/duel3d/stage.js"></script><script src="/static/app.js"></script>
<script>
const send=value=>parent.postMessage({fxPayload:btoa(unescape(encodeURIComponent(JSON.stringify(value))))},"*");
(async()=>{
  const fixture=FIXTURE, check=(b,msg)=>{if(!b)throw Error(msg)};
  catalog=fixture.catalog;state=fixture.main;appView="duel";settings.reducedMotion=true;
  const {human,opponent}=state.players;
  opponent.forces=human.forces.map(f=>({...f, ownerSide:opponent.side}));
  const attack={...state.pendingAttack,type:"attack",targetKind:"force"};
  function paint() {
    setAppHtml(renderDuelView());
    refreshBoardAnimationAnchors();
    return Array.from(app.querySelectorAll("[data-force-threat]"));
  }
  for (const [i,force] of opponent.forces.entries()) {
    state.pendingAttack={...attack,targetForceId:force.id};
    const locks=paint();
    check(locks.length===1 && locks[0].dataset.forceThreat==="aim","duplicate or missing lock");
    const tiles=app.querySelectorAll(".cockpit.top .force");
    check(locks[0]===tiles[i],"wrong side or slot");
    const [one,two]=Array.from(tiles,t=>t.getBoundingClientRect());
    check(one.height>=36 && two.top-one.bottom>=10,"Force tiles too small or too close");
    const ring=app.querySelector(".board-attack-target-ring");
    check(!ring||getComputedStyle(ring).display==="none","ring spans both slots");
    state.pendingAttack=null;
    check(paint().length===0,"stale marker");
    activeAnimationEvent={type:"damage",targetKind:"force",amount:1,side:opponent.side,forceId:force.id};
    const hit=paint();
    check(hit.length===1 && hit[0].dataset.forceThreat==="hit" &&
      hit[0].dataset.boardForceAnchor===opponent.side+":force:"+force.id,"damage marked wrong Force");
    activeAnimationEvent=null;
  }
  state.pendingAttack={...attack,targetKind:"player"};
  check(paint().length===0,"life damage was marked as Force damage");
  send({ok:true});
})().catch(e=>send({error:e.stack||String(e)}));
</script></body></html>"""
    _run_fx_test_page(duel_fx_fixture, tmp_path, page)


@pytest.mark.skipif(BROWSER is None, reason="Chrome required for effect timing checks")
def test_force_hit_stays_on_event_clock(duel_fx_fixture, tmp_path):
    """A frame timestamp ahead of the event clock must not discard a fresh hit."""
    page = r"""<!doctype html><html><head><meta charset="utf-8"><base href="ORIGIN/">
<link rel="stylesheet" href="/static/styles.css"><link rel="stylesheet" href="/static/fx.css"></head>
<body><main id="app" class="app duel-app"></main>
<script>
window.ZZ_DEFER_BOOT=true;
window.requestAnimationFrame=fn=>setTimeout(()=>fn(performance.now()+2100),16);
window.cancelAnimationFrame=clearTimeout;
</script>
<script src="/static/api-client.js"></script><script src="/static/multiplayer-card-policy.js"></script>
<script src="/static/duel-layout.js"></script><script src="/static/duel-dom.js"></script>
<script src="/static/fx-core.js"></script><script src="/static/app.js"></script>
<script>
const send=value=>parent.postMessage({fxPayload:btoa(unescape(encodeURIComponent(JSON.stringify(value))))},"*");
(async()=>{
  const fixture=FIXTURE, wait=ms=>new Promise(ok=>setTimeout(ok,ms));
  catalog=fixture.catalog;state=fixture.main;state.pendingAttack=null;appView="duel";
  settings.reducedMotion=false;setAppHtml(renderDuelView());
  const loaded=await ZZFx.prepare();
  if(!loaded.ready)throw Error("FX load failed: "+JSON.stringify(loaded));
  const victim=state.players.human;
  const event={type:"damage",targetKind:"force",forceId:victim.forces[1].id,side:victim.side,amount:1};
  ZZFx.onEventStart(event,1000);activeAnimationEvent=event;setAppHtml(renderDuelView());
  await wait(90);
  const hit=ZZFx.inspect();
  if(hit.renderedEvents!==1 || hit.activeEffects.join(",")!=="force-hit")throw Error("fresh hit discarded");
  await wait(350);
  if(ZZFx.inspect().activeHandles)throw Error("expired hit still active");
  ZZFx.onEventEnd(event);
  send({ok:true});
})().catch(e=>send({error:e.stack||String(e)}));
</script></body></html>"""
    _run_fx_test_page(duel_fx_fixture, tmp_path, page)
