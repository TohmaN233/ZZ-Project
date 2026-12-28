const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const dir = path.resolve(__dirname, "../zz/web/static/duel3d");
const { create, reaction, suggestion, pilotKey, idleMs } = require(path.join(dir, "voices.js"));
require(path.join(dir, "voice-bank.js"));
const bank = globalThis.ZZVoiceBank;
const charlotte = "codeman_09_charlotte_seems";
const nurse = "codeman_02_eilietta_lash";

function rig() {
  const clips = [], jobs = new Map(), values = new Map();
  let now = 0, serial = 0;
  const env = {
    document: {hidden:false}, performance: {now:()=>now}, Math: {random:()=>.4},
    localStorage: {getItem:key=>values.get(key) ?? null, setItem:(k,v)=>values.set(k,v)},
    setTimeout(fn,ms) { jobs.set(++serial,{at:now+ms,fn}); return serial; },
    clearTimeout(key) { jobs.delete(key); },
    Audio: class {
      constructor(src) { this.name = path.basename(src, ".mp3"); }
      play() { clips.push(this); return Promise.resolve(); }
      pause() { this.paused = true; }
    }
  };
  function tick(ms) {
    now += ms;
    for (const [key,job] of jobs) if (job.at <= now) { jobs.delete(key); job.fn(); }
  }
  return {voice:create(bank,env),tick,clips,env};
}

test("all installed reactions have alternate local takes, both entry points load the bank",()=>{
  const referenced = new Set();
  for (const cues of Object.values(bank)) {
    for (const key of ["attack","hit","play","think","advice","guard"]) {
      assert.ok(new Set(cues[key]).size >= 2, key);
    }
    for (const name of Object.values(cues).flat()) {
      assert.match(name,/^[A-Z0-9_]+$/);
      referenced.add(name + ".mp3");
    }
  }
  assert.equal(Object.keys(bank).length,21);
  assert.ok(Object.values(bank.guest_kirito).flat().every(name=>name.startsWith("KIRITO_")));
  assert.equal(bank.guest_asuna,undefined);
  assert.deepEqual(new Set(fs.readdirSync(path.join(dir,"voices")).filter(f=>f.endsWith(".mp3"))), referenced);
  for (const page of ["duel","index"]) {
    const markup = fs.readFileSync(path.resolve(dir,"..",page+".html"),"utf8");
    assert.match(markup,/voice-bank\.js[\s\S]*voices\.js[\s\S]*app\.js/);
  }
});

test("only Wrec100 uses the boy's takes, including advice and result lines",()=>{
  const id = "codeman_16_rowill_devira_lewill_devira";
  const male = new Set(Object.values(bank.Wrec100).flat());
  assert.equal(pilotKey({id,model:"Wrec100"}),"Wrec100");
  for (const model of ["Wrec000","Wrec001","Wrec200","Wrec300","Wrec400",undefined]) {
    assert.equal(pilotKey({id,model}),id);
  }
  for (const name of Object.values(bank[id]).flat()) assert.ok(!male.has(name),name);
  for (const name of ["WREC_100","WREC_101","WREC_105","WREC_110"]) assert.ok(male.has(name));
});

test("play once at cast start, not on a pass, hidden move, or cast cleanup",()=>{
  const cast={type:"zone_move",side:"P2",fromArea:"hand",toArea:"resolving",cause:"cast_start",card:{type:"magic"}};
  assert.deepEqual(reaction(cast),["P2","magic"]);
  assert.equal(reaction({...cast,card:{faceDown:true}}),null);
  assert.equal(reaction({...cast,fromArea:"resolving",toArea:"trash"}),null);
  assert.equal(reaction({type:"phase",phase:"flash",side:"P2"}),null);
  const base={type:"zone_move",side:"P1",fromArea:"hand",toArea:"base",card:{type:"b_minion"}};
  assert.deepEqual(reaction(base),["P1","base"]);
  assert.deepEqual(reaction({...base,fromArea:"removed",card:{type:"mana_token"}}),["P1","base"]);
  assert.equal(reaction({...base,fromArea:"field"}),null);
  const main={type:"phase",phase:"main",side:"P2"};
  const mana={type:"action",actorSide:"P2",actionKind:"place_colorless_mana"};
  assert.deepEqual(reaction(main,"P1",[mana]),["P2","base"]);
  for(const actionKind of ["skip_mana","play_to_base"]) {
    assert.equal(reaction(main,"P1",[mana,{...mana,actionKind}]),null);
  }
});

test("result belongs to the local side and interrupts the last battle line",()=>{
  const result={type:"game_result",winnerSide:"P2"};
  assert.deepEqual(reaction(result,"P2"),["P2","win"]);
  assert.deepEqual(reaction(result,"P1"),["P1","lose"]);
  assert.equal(reaction({...result,winnerSide:null},"P1"),null);
  for(const [id,group] of Object.entries(bank)) {
    const {voice,clips}=rig();
    for (const cue of ["magic","base","win","lose"]) {
      voice.speak(id,cue);
      assert.ok(group[cue].includes(clips.at(-1).name),id+" "+cue);
    }
    assert.notEqual(clips.at(-1).name,clips.at(-2).name);
  }
});

test("attacker speaks on declaration, defender on block or damage, never on hidden moves",()=>{
  const attack = {type:"attack",side:"P2",targetSide:"P1"};
  assert.deepEqual(reaction(attack),["P2","attack"]);
  assert.deepEqual(reaction({...attack,type:"block"}),["P1","guard"]);
  const hit = {type:"damage",side:"P1",targetKind:"player",amount:1};
  assert.deepEqual(reaction(hit),["P1","hit"]);
  assert.deepEqual(reaction({...hit,targetKind:"force"}),["P1","force"]);
  assert.equal(reaction({...hit,targetKind:"card"}),null);
  assert.equal(reaction({...hit,amount:0}),null);
  const move = {type:"zone_move",fromArea:"hand",toArea:"field",side:"P2"};
  assert.deepEqual(reaction(move),["P2","play"]);
  assert.equal(reaction({...move,toArea:"base"}),null);
  assert.equal(reaction({...move,card:{faceDown:true}}),null);
});

test("AI recommendations match the live prompt, side, target and card",()=>{
  const advice={available:true,playerSide:"P1",promptId:"q",optionId:"c"};
  const prompt={id:"q",playerSide:"P1",kind:"attack_target",options:[{id:"c",kind:"force"}]};
  assert.equal(suggestion(prompt,advice),"suggestForce");
  for(const bad of [{available:false},{promptId:"old"},{optionId:"unknown"},{playerSide:"P2"}]) {
    assert.equal(suggestion(prompt,{...advice,...bad}),null);
  }
  prompt.kind = "effect_target";
  assert.equal(suggestion(prompt,advice),"advice");
  prompt.options=[{id:"c",kind:"play_card",iid:21}];
  assert.equal(suggestion(prompt,advice,i=>i===21?"magic":null),"suggestMagic");
  assert.equal(suggestion(prompt,advice,()=>"f_minion"),"suggestSummon");
  const {voice,clips}=rig();
  voice.speak(nurse,"suggestForce");
  assert.ok(bank[nurse].suggestForce.includes(clips.at(-1).name));
  voice.speak(nurse,"suggestForce");
  assert.ok(bank[nurse].suggestForce.includes(clips.at(-1).name));
  voice.speak(charlotte,"suggestForce");
  assert.ok(bank[charlotte].advice.includes(clips.at(-1).name));
});

test("twenty idle seconds, once per pause, independent of redraws, cancelled by input or a new turn",()=>{
  const {voice,tick,clips}=rig();
  assert.equal(idleMs,20000);
  voice.waitForPlayer("p",charlotte);
  tick(15000); voice.input(); tick(12000);
  voice.waitForPlayer("p",charlotte); tick(7999); assert.equal(clips.length,0);
  tick(1); assert.ok(bank[charlotte].think.includes(clips[0].name));
  clips[0].onended(); tick(30000); assert.equal(clips.length,1);
  voice.input(); tick(idleMs); assert.equal(clips.length,2);
  voice.input(); assert.equal(clips[1].paused,true);
  voice.waitForPlayer(null,null); tick(idleMs); assert.equal(clips.length,2);
  voice.waitForPlayer("new",nurse,true); tick(idleMs); assert.equal(clips.length,2);
  voice.speak(nurse,"advice"); voice.waitForPlayer("new",nurse,false);
  assert.ok(!clips[2].paused); voice.waitForPlayer("next",nurse); assert.ok(clips[2].paused);
});

test("one voice channel, randomized without immediate repeats, persistent mute and cleanup",()=>{
  const {voice,tick,clips,env}=rig();
  for (let k=0;k<12;k++) voice.speak(charlotte,"attack");
  assert.equal(new Set(clips.slice(0,4).map(c=>c.name)).size,4);
  clips.slice(1).forEach((clip,i)=>assert.notEqual(clip.name,clips[i].name));
  assert.ok(clips.slice(0,-1).every(c=>c.paused));
  voice.speak(nurse,"play"); assert.equal(clips.length,12);
  voice.speak(nurse,"hit"); assert.equal(clips.length,13);
  clips[0].onended(); voice.setVolume(0); assert.ok(clips[12].paused);
  assert.equal(create(bank,env).volume,0);
  voice.speak(nurse,"attack"); voice.setVolume(67); voice.speak("guest_asuna","hit");
  env.document.hidden=true; voice.speak(charlotte,"hit"); assert.equal(clips.length,13);
  env.document.hidden=false; voice.waitForPlayer("q",nurse); voice.reset();
  tick(idleMs); assert.equal(clips.length,13);
});

test("main advice speaks the selected attack, retreat or end for the current pilot",()=>{
  const {voice,clips}=rig();
  const prompt={id:"p3",playerSide:"P2",kind:"main_action",options:[
    {id:"a0",kind:"move_card",direction:"field_to_base"},
    {id:"a1",kind:"attack"},{id:"a2",kind:"end_turn"},
    {id:"a3",kind:"move_card",direction:"base_to_field"}
  ]};
  for(const [optionId,category] of [["a0","suggestBase"],["a1","attack"],["a2","suggestEnd"],["a3","advice"]]){
    const cue=suggestion(prompt,{available:true,promptId:"p3",playerSide:"P2",optionId});
    voice.speak(charlotte,cue);
    assert.ok(bank[charlotte][category].includes(clips.at(-1).name),optionId);
  }
});
