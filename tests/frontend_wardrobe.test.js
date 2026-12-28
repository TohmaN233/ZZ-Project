const test = require("node:test");
const assert = require("node:assert/strict");
const wardrobe = require("../zz/web/static/duel3d/wardrobe.js");
const c = "codeman_09_charlotte_seems", w = "codeman_16_rowill_devira_lewill_devira";
const data = {
  characters: [{id:c},{id:w}],
  wardrobe: {[c]:{Dete000:[1.6,1.7],Dete300:[1.6,1.8]},[w]:{Wrec000:[1.38,1.55]},guest_asuna:{Asun000:[1.48,1.64]}},
};
wardrobe.configure(data);

test("empty and legacy profiles retain default pilots and unmodeled characters keep their portrait",()=>{
  assert.equal(wardrobe.resolve({}).id,"Dete000");
  assert.equal(wardrobe.resolve(null,true).id,"Wrec000");
  assert.equal(wardrobe.resolve({codemanId:"other"}),null);
  assert.equal(wardrobe.resolve({codemanId:w,outfitId:"Dete300"}).id,"Wrec000");
  assert.equal(wardrobe.resolve({codemanId:c,outfitId:"../other"}).id,"Dete000");
  assert.equal(wardrobe.measure("other"),undefined);
});
test("outfits follow profiles, with no playmat or AI change for dressing the demonstration pilot",()=>{
  const old = {codemanId:null,playmatId:"mat"};
  const fitted=wardrobe.selection(old,wardrobe.resolve({codemanId:c,outfitId:"Dete300"}),false);
  assert.deepEqual(fitted,{...old,outfitId:"Dete300"});
  assert.equal(wardrobe.resolve(fitted,true).id,"Dete300");
  assert.equal(wardrobe.selection(old,wardrobe.resolve({codemanId:w}),false).codemanId,w);
  assert.equal(wardrobe.resolve({outfitId:"Asun000"}).pilot.id,"guest_asuna");
});

test("Battle Spirits outfits retain their pilot and fall back to a portrait without local models",()=>{
  const mai="battle_spirits_shinomiya_mai",dan="battle_spirits_bashin_dan";
  try {
    const profile={codemanId:mai,outfitId:"Shin001",playmatId:"mat"};
    const roster={...data,characters:[...data.characters,{id:mai},{id:dan}]};
    wardrobe.configure(roster);
    assert.equal(wardrobe.resolve(profile),null);
    wardrobe.configure({...roster,wardrobe:{...data.wardrobe,[mai]:{Shin000:[1.39,1.54]}}});
    for (const top of [false, true]) {
      assert.equal(wardrobe.resolve(profile,top),null);
      assert.equal(wardrobe.resolve({codeman:{id:mai},outfitId:"Shin003"},top),null);
      assert.equal(wardrobe.resolve({codemanId:mai},top).id,"Shin000");
    }
    const looks=["Shin000","Shin001","Shin002","Shin003"];
    wardrobe.configure({...roster,wardrobe:{...data.wardrobe,
      [mai]:Object.fromEntries(looks.map(id=>[id,[1.48,1.62]])),[dan]:{Dans000:[1.5832,1.8118]}}});
    for(const outfitId of looks)for(const top of [true,false]){
      const chosen={...profile,outfitId};
      const result=wardrobe.resolve(chosen,top);
      assert.equal(result.id,outfitId);
      assert.deepEqual(wardrobe.selection(chosen,result,top),chosen);
      assert.equal(wardrobe.resolve({...chosen,codemanId:dan},top).id,"Dans000");
    }
    assert.equal(wardrobe.resolve({codemanId:mai}).id,"Shin000");
    assert.equal(wardrobe.resolve(profile,true).id,"Shin001");
    assert.deepEqual(wardrobe.selection(profile,wardrobe.resolve(profile),false),profile);
    assert.equal(wardrobe.resolve({...profile,codemanId:dan}).id,"Dans000");
    assert.equal(wardrobe.resolve({outfitId:"Shin000"}).id,"Dete000");
  } finally { wardrobe.configure(data); }
});

test("the two SAO lobby options share the normal difficulty and retain the right outfit on either side",()=>{
  const sao=[{id:"guest_kirito",appearanceModel:"Kiri000"},{id:"guest_asuna",appearanceModel:"Asun000"}];
  try {
    wardrobe.configure({...data,characters:[...data.characters,...sao],
      wardrobe:{...data.wardrobe,guest_kirito:{Kiri000:[1.49,1.65]}}});
    for (const pilot of sao) for (const top of [false,true]) {
      const saved={codemanId:null,playmatId:"mat",outfitId:pilot.appearanceModel};
      const chosen=wardrobe.resolve({codemanId:pilot.id},top);
      assert.deepEqual(wardrobe.selection(saved,chosen,top),saved);
      assert.equal(wardrobe.resolve(saved,top).pilot.id,pilot.id);
      assert.equal(wardrobe.resolve({...saved,codemanId:w},top).pilot.id,w);
    }
  } finally {wardrobe.configure(data);}
});
