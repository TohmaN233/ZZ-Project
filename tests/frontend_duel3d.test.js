const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.resolve(__dirname, "../zz/web/static");
const {gesture, thinkingSide, resolvedStrike} = require(path.join(root, "duel3d/stage.js"));

test("hand to field, mana or resolving plays once, never while drawing or discarding", () => {
  for (const side of ["P1","P2"]) {
    const play = {side, type:"zone_move", fromArea:"hand"};
    for (const toArea of ["field","base","resolving"]) assert.equal(gesture({...play,toArea}),"Play");
    for (const toArea of ["deck","trash","removed"]) assert.equal(gesture({...play,toArea}),null);
    assert.equal(gesture({...play,fromArea:"deck",toArea:"hand"}),null);
    assert.equal(gesture({...play,fromArea:"base",toArea:"field"}),null);
    assert.equal(gesture({...play,fromArea:"resolving",toArea:"trash"}),null);
  }
});

test("attack is a declaration, only resolved life loss triggers recoil",()=>{
  const hit = {side:"P2",type:"damage",amount:1};
  assert.equal(gesture({type:"attack",side:"P1",targetSide:"P2"}),"Attack");
  for (const targetKind of ["force","player"]) assert.equal(gesture({...hit,targetKind}),"Hit");
  for (const event of [null,{type:"attack"},{...hit,targetKind:"card"},{...hit,targetKind:"force",amount:0},
    {...hit,type:"block"},{...hit,type:"heal"}]) assert.equal(gesture(event),null);
});

test("thinking follows priority and blocking even when the local side is P2", () => {
  const state = {activeSide:"P2", players:{human:{side:"P2"},opponent:{side:"P1"}}};
  assert.equal(thinkingSide(state, null), "P2");
  assert.equal(thinkingSide(state, {kind:"blocker"}), "P1");
  assert.equal(thinkingSide(state, {kind:"flash_action",playerSide:"P1"}), "P1");
  state.activeSide = "P1";
  assert.equal(thinkingSide(state, {kind:"blocker"}), "P2");
  assert.equal(thinkingSide(state, null, true), "P2");
  const decision={id:"p3",playerSide:"P2",kind:"main_action"};
  assert.equal(thinkingSide(state,decision,true),"P2");
  assert.equal(thinkingSide(state,decision,false,{promptId:"p3"}),null);
  assert.equal(thinkingSide(state,decision,false,{promptId:"p2"}),"P2");
  state.gameOver = true;
  assert.equal(thinkingSide(state, null, true), null);
});

for (const [model,bones,keys] of [["Dete000",102,21],["Wrec000",98,11]]) {
  test(model+" is a self-contained skinned GLB with five nonempty motions and facial targets",()=>{
    const data=fs.readFileSync(path.join(root,"duel3d",model+".glb"));
    assert.equal(data.toString("ascii",0,4),"glTF");
    assert.equal(data.readUInt32LE(4),2);
    assert.equal(data.readUInt32LE(8),data.length);
    const glb=JSON.parse(data.toString("utf8",20,20+data.readUInt32LE(12)));
    assert.equal(glb.skins[0].joints.length,bones);
    assert.ok(glb.images.length>=4 && glb.images.every(image=>Number.isInteger(image.bufferView)));
    assert.ok(glb.buffers.every(buffer=>!buffer.uri));
    assert.deepEqual(glb.animations.map(a=>a.name).sort(),["Attack","Hit","Idle","Play","Think"]);
    for (const clip of glb.animations) {
      const names=clip.channels.map(c=>glb.nodes[c.target.node].name);
      assert.ok(names.includes("b_C_Head") && names.includes("b_R_Hand"));
      assert.ok(clip.samplers.some(s=>glb.accessors[s.input].count>5));
    }
    const targets=glb.meshes.flatMap(mesh=>mesh.extras?.targetNames || []);
    assert.ok(targets.length>=keys);
    for(const k of ["Anger","Close","Damage","Happy","Sad","Shock"]) assert.ok(targets.includes(k));
    for(const n of ["h_R_Index_2","b_C_Chest"]) assert.ok(glb.nodes.some(node=>node.name===n));
  });
}
test("both duel entry points load the local presentation after FX and before app boot",()=>{
  for(const file of ["duel.html","index.html"]){
    const html=fs.readFileSync(path.join(root,file),"utf8");
    assert.match(html,/fx-core\.js[\s\S]*duel3d\/stage\.js[\s\S]*app\.js/);
    assert.match(html,/duel3d\/stage\.css/);
  }
});

test("only a resolved, matching, undefended attack can move a card onto a portrait", () => {
  const attack={type:"attack", side:"P2", attackerIid:9, targetSide:"P1", targetKind:"player"};
  const damage={type:"damage", targetKind:"player", side:"P1", amount:2};
  const intent={type:"attack_target",attacker:{iid:9},eventIndex:5};
  const pass={type:"block",blocked:false,eventIndex:8};
  assert.equal(resolvedStrike(attack,damage,null,[intent,pass]),attack);
  assert.equal(resolvedStrike(attack,damage,attack,[intent,pass]),null);
  assert.equal(resolvedStrike(null,damage,null,[intent,pass]),null);
  assert.equal(resolvedStrike(attack,{...damage,side:"P2"},null),null);
  assert.equal(resolvedStrike(attack,{...damage,amount:0},null),null);
  assert.equal(resolvedStrike(attack,{type:"block",side:"P1"},null),null);
  assert.equal(resolvedStrike(attack,damage,null,[intent,{...pass,blocked:true}]),null);
  assert.equal(resolvedStrike(attack,damage,null,[{...pass,eventIndex:4},intent]),null);
  assert.equal(resolvedStrike(attack,damage,null,[{...intent,attacker:{iid:8}},pass]),null);
  const force={...attack,targetKind:"force",targetForceId:"red"};
  assert.equal(resolvedStrike(force,damage,null),null);
  assert.equal(resolvedStrike(force,{...damage,targetKind:"force",forceId:"blue"},null),null);
  assert.equal(resolvedStrike(force,{...damage,targetKind:"force",forceId:"red"},null),force);
});
