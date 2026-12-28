"""Exercise the live 3D presenter with the real DOM patcher and animation queue."""
import pytest

from test_frontend_fx import BROWSER, _run_fx_test_page, duel_fx_fixture


@pytest.mark.skipif(BROWSER is None, reason="Chrome required for WebGL checks")
def test_duel3d_arrival_and_cleanup(duel_fx_fixture, tmp_path):
    page = r"""<!doctype html><html><head><meta charset="utf-8"><base href="ORIGIN/">
<link rel="stylesheet" href="/static/styles.css"><link rel="stylesheet" href="/static/fx.css">
<link rel="stylesheet" href="/static/duel3d/stage.css"></head>
<body><main id="app" class="app duel-app"></main>
<script>window.ZZ_DEFER_BOOT=true;</script>
<script src="/static/api-client.js"></script><script src="/static/multiplayer-card-policy.js"></script>
<script src="/static/duel-layout.js"></script><script src="/static/duel-dom.js"></script>
<script src="/static/fx-core.js"></script><script src="/static/duel3d/stage.js"></script>
<script src="/static/app.js"></script><script>
const send=value=>parent.postMessage({fxPayload:btoa(unescape(encodeURIComponent(JSON.stringify(value))))},"*");
(async()=>{
  const fixture=FIXTURE, check=(b,msg)=>{if(!b)throw Error(msg)};
  const wait=ms=>new Promise(ok=>setTimeout(ok,ms));
  const query=s=>document.querySelector(s);
  catalog=fixture.catalog;state=fixture.main;state.pendingAttack=null;appView="duel";
  settings.reducedMotion=false;settings.duelScale=100;
  const player=state.players.human, card=player.hand[0];
  const key='[data-board-card-anchor="'+player.side+':card:'+card.iid+'"]';
  // A public procedural test face also works with an uninstalled media pack.
  card.assetUrl=card.assetUrlEn="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='70' height='100'%3E%3Crect width='70' height='100' fill='red'/%3E%3C/svg%3E";
  setAppHtml(renderDuelView());
  await query(key+" img").decode();
  for(let n=0;n<400&&!query(".impact-canvas");n++)await wait(25);
  const canvas=query(".impact-canvas");
  check(canvas&&canvas.hidden,"no 3D layer at rest");
  const next=structuredClone(state);
  const dest=next.players.human;
  const transit=dest.hand.shift();transit.area="field";transit.rested=false;
  dest.field.push(transit);dest.handCount--;dest.fieldCount=dest.field.length;
  next.animationEvents=[{type:"zone_move",fromArea:"hand",toArea:"field",side:player.side,card:transit}];
  stageDuelState(next);setAppHtml(renderDuelView());
  check(canvas.dataset.motion==="place"&&!canvas.hidden,"flight is missing");
  check(getComputedStyle(canvas).pointerEvents==="none","overlay intercepts input");
  check(!query(key),"source is still present during flight");
  const seat=query(".impact-seat"), landing=seat.getBoundingClientRect();
  check(landing.width>30,"slot has no width");
  check(getComputedStyle(query(".board-zone-move")).display==="none","second flight visible");
  setAppHtml(renderDuelView());
  check(query(".impact-seat")===seat&&query(".impact-canvas")===canvas,"rerender restarted flight");
  clearTimeout(animationOverlayTimer);showNextAnimationEvent(false);setAppHtml(renderDuelView());
  const actual=query(key).getBoundingClientRect();
  check(Math.abs(actual.x-landing.x)<1.1&&Math.abs(actual.y-landing.y)<1.1,"landing jumps");
  check(canvas.hidden&&!query(".impact-seat"),"seat or motion survived event");
  // A mana drop reserves the next slot without shifting earlier cards.
  const manaList=()=>query('[data-board-anchor="'+player.side+':base"] > .zone-cards');
  const pos=el=>el.getBoundingClientRect().x;
  const first=()=>manaList().querySelector(":scope > .card");
  const left=pos(first());
  check(left-pos(manaList())<first().getBoundingClientRect().width/2,"mana row is centered");
  const place=structuredClone(state), owner=place.players.human;
  const mana=owner.hand.shift();
  mana.area="base";mana.rested=false;mana.assetUrl=mana.assetUrlEn=card.assetUrl;
  owner.handCount--;owner.base.push(mana);owner.baseCount=owner.base.length;
  place.animationEvents=[{type:"zone_move",fromArea:"hand",toArea:"base",side:player.side,card:mana}];
  stageDuelState(place);setAppHtml(renderDuelView());
  const slot=manaList().querySelector(".impact-seat");
  check(slot && pos(slot)>left,"mana did not reserve the next slot");
  const finalX=pos(slot);
  check(Math.abs(pos(first())-left)<1,"existing mana shifted during placement");
  clearTimeout(animationOverlayTimer);showNextAnimationEvent(false);setAppHtml(renderDuelView());
  const landed=query('[data-board-card-anchor="'+player.side+':card:'+mana.iid+'"]');
  check(Math.abs(pos(first())-left)<1 && Math.abs(pos(landed)-finalX)<1,"mana jumped after placement");
  check(canvas.hidden&&!query(".impact-seat"),"mana placement survived its event");
  settings.reducedMotion=true;
  enqueueAnimationEvents([{type:"damage",targetKind:"player",side:player.side,amount:1}]);
  setAppHtml(renderDuelView());
  check(canvas.hidden&&!query(".board-animation-layer[data-impact]"),"reduced motion ignored");
  clearTimeout(animationOverlayTimer);
  setAppHtml("<div>exit</div>");
  check(!query(".impact-canvas"),"canvas survived exit");
  send({ok:true});
})().catch(e=>send({error:e.stack||String(e)}));
</script></body></html>"""
    _run_fx_test_page(duel_fx_fixture, tmp_path, page)
