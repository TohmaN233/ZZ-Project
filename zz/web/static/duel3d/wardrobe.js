// The catalog is local. A saved or remote profile can select only an installed look.
(function(root) {
  "use strict";
  // Older catalogs included Asuna only in their wardrobe table.
  const legacyAsuna = {id:"guest_asuna",nameEn:"Asuna",nameJp:"アスナ",nameZh:"亚丝娜",color:"#f8a08c",
    appearanceModel:"Asun000",portraitUrl:"/static/duel3d/Asun000.png"};
  const defaults=["codeman_09_charlotte_seems","codeman_16_rowill_devira_lewill_devira"];
  const labels={
    "000":["原装","Original","通常"],
    "001":["异色","Alternate","別カラー"],
    "100":["素颜","Unmasked","素顔"],
    "200":["冬日庆典","Winter fête","冬の祝祭"],
    "300":["花火浴衣","Summer festival","夏祭り"],
    "400":["联动战装","Crossover","コラボ"],
    Dete000:["侦探礼装","Detective","探偵服"],Dete001:["紫金夜色","Plum & gold","紫と金"],
    Dete200:["雪夜仪仗","Snow parade","雪のパレード"],Dete300:["夏夜花火","Fireworks","花火の夜"],
    Dete400:["白银剑士","Silver blade","白銀の剣士"],
    Kiri000:["黑衣剑士","Black Swordsman","黒の剣士"],
    Asun000:["血盟骑士团","Knights of the Blood","血盟騎士団"],
    Shin000:["樱色礼装","Sakura coat","桜色のコート"],
    Shin001:["紫菫学园","Violet uniform","すみれの制服"],
    Shin002:["金角白翼","Gilded wings","金角と白翼"],
    Shin003:["轻装出行","Sporty casual","スポーティー"],
    Dans000:["Brave 连帽衫","Brave hoodie","ブレイヴ・パーカー"],
    Wrec100:["雷维尔","Lewill","レヴィル"],
  };
  let sets={},people=[],byModel=new Map(),sample;
  function configure(data){
    sets=data.wardrobe || {};
    // The dressing room has no played card. Use a public catalog entry only.
    sample=data.cards?.find(c=>c.assetUrl && c.type==="minion") || data.cards?.find(c=>c.assetUrl);
    people=(data.characters || []).filter(p=>Object.hasOwn(sets,p.id) && Object.keys(sets[p.id]).length);
    if(sets[legacyAsuna.id] && !people.some(p=>p.id===legacyAsuna.id))people.push(legacyAsuna);
    byModel=new Map();
    for(const p of people)for(const [id,frame] of Object.entries(sets[p.id])){
      if(/^[A-Z][a-z]{3}\d{3}$/.test(id))byModel.set(id,{id,frame,pilot:p,art:"/static/duel3d/look/"+id+".webp"});
    }
  }
  function resolve(profile,top=false){
    const owner=profile?.codemanId || profile?.codeman?.id;
    const chosen=byModel.get(profile?.outfitId);
    if(chosen && (owner ? chosen.pilot.id===owner : defaults.includes(chosen.pilot.id) || chosen.pilot.appearanceModel===chosen.id))return chosen;
    // A peer may have the right character but only some of her local costumes.
    // Keep her portrait rather than assigning a different outfit in the duel.
    if(!chosen && owner==="battle_spirits_shinomiya_mai" && /^Shin00[0-3]$/.test(profile?.outfitId))return null;
    const key=owner || defaults[Number(top)];
    return byModel.get(Object.keys(sets[key]||{})[0]) || null;
  }
  function selection(profile,look,top){
    const fallback=defaults[Number(top)];
    const keepDefault=!profile?.codemanId && fallback===look.pilot.id;
    return {playmatId:profile?.playmatId || null, outfitId:look.id,
      codemanId:look.pilot.appearanceModel===look.id || keepDefault ? null : look.pilot.id};
  }
  const measure=id=>byModel.get(id)?.frame;
  if(typeof module!=="undefined" && module.exports){
    module.exports={configure,resolve,selection,measure};return;
  }
  const label=(...values)=>values[{zh:0,en:1,ja:2}[currentLanguage()]||0];
  const outfit=id=>label(...(labels[id]||labels[id.slice(4)]||labels["000"]));
  const photo=look=>look ? {...look.pilot,portraitUrl:look.art,assetUrl:look.art,model:look.id} : null;
  function button(key,look) {
    if(!people.length)return "";
    return `<button class="fit-open" type="button" data-fit="${key}"><span>◇　${label("3D 换装","Wardrobe","3D 着せ替え")}</span><span>${look?outfit(look.id):""} ›</span></button>`;
  }
  function open(key,profile,save){
    if(!people.length || document.querySelector("dialog.fit") || !["playerProfile","opponentProfile"].includes(key))return;
    const top=key==="opponentProfile";
    const initial=resolve(profile,top);
    let look=initial || resolve({codemanId:profile?.codemanId || profile?.codeman?.id},top)
      || resolve({},top) || byModel.values().next().value;
    let actor=null,ticket=0,view="bust",turn=-.09,drag=null;
    const dialog=document.createElement("dialog");
    dialog.className="fit";
    dialog.setAttribute("aria-labelledby","fit-title");
    const modes=[["full",label("全身","Full","全身")],["bust",label("半身","Bust","上半身")],["face",label("面部","Face","顔")]];
    const poses=[["Idle",label("待机","Idle","待機")],["Think",label("思考","Think","思考")],
      ["Play",label("出牌","Play","プレイ")],["Attack",label("攻击","Attack","攻撃")],["Hit",label("受击","Hit","被弾")]];
    dialog.innerHTML=`
      <div class="fit-head">
        <strong id="fit-title">${label("Codeman 换装","Codeman wardrobe","Codeman 着せ替え")}</strong>
        <small>${esc(t(top?"opponentCodeman":"playerCodeman"))}</small>
        <button class="fit-x" type="button" aria-label="${esc(t("close"))}">×</button>
      </div>
      <div class="fit-main">
        <section class="fit-room">
          <div class="fit-tabs">${modes.map(([v,title])=>`<button data-framing="${v}">${title}</button>`).join("")}</div>
          <div class="fit-stage" tabindex="0" aria-label="${label("拖动或用方向键旋转","Drag or use arrow keys to rotate","ドラッグまたは矢印キーで回転")}">
            <img alt=""><span class="fit-info" role="status"></span>
          </div>
          <div class="fit-orbit"><button data-turn="-1" aria-label="${label("向左","Left","左")}">‹</button>
            <button data-turn="0" title="${label("重置视角","Reset view","リセット")}">${label("拖动旋转","Drag to rotate","ドラッグで回転")} · 360°</button>
            <button data-turn="1" aria-label="${label("向右","Right","右")}">›</button></div>
        </section>
        <section class="fit-rack">
          <div class="fit-portraits">${people.map(p=>{
            const m=byModel.get(Object.keys(sets[p.id])[0]);
            return `<button data-who="${esc(p.id)}" title="${esc(characterTitle(p))}" aria-label="${esc(characterTitle(p))}"><img src="${m.art}" alt=""></button>`;
          }).join("")}</div>
          <div class="fit-id"><div><small></small><h2></h2></div><span></span></div>
          <div class="fit-looks"></div>
          <div class="fit-actions">${poses.map(([pose,title])=>`<button data-pose="${pose}" disabled>${title}</button>`).join("")}</div>
          <div class="fit-bottom"><span></span><button class="fit-save" type="button">${label("确认穿戴","Equip","決定")}</button></div>
        </section>
      </div>`;
    const one=s=>dialog.querySelector(s);
    const stage=one(".fit-stage"), hint=one(".fit-info");
    function marks(){
      for(const btn of dialog.querySelectorAll("[data-framing]"))btn.setAttribute("aria-pressed",btn.dataset.framing===view);
      for(const btn of dialog.querySelectorAll("[data-who]"))btn.setAttribute("aria-pressed",btn.dataset.who===look.pilot.id);
      for(const btn of dialog.querySelectorAll("[data-wear]"))btn.setAttribute("aria-pressed",btn.dataset.wear===look.id);
      one(".fit-id span").textContent=outfit(look.id);
      one(".fit-bottom span").textContent=initial?.id===look.id ? label("已穿戴","Equipped","着用中") :
        look.pilot.appearanceModel===look.id ? label("联动外观 · 使用默认 AI","Guest · default AI","ゲスト・標準 AI") : label("试穿中","Preview","試着中");
    }
    async function show(next){
      const serial=++ticket;
      actor?.dispose();actor=null;
      look=next;
      for(const button of dialog.querySelectorAll("[data-pose]"))button.disabled=true;
      for(const button of dialog.querySelectorAll("[data-framing],[data-turn]"))button.disabled=false;
      const p=look.pilot;
      dialog.style.setProperty("--fit-color",p.color||"#72dcff");
      one(".fit-id small").textContent=p.number && p.number!=="mina" ? "CODEMAN  /  "+p.number : "GUEST";
      one(".fit-id h2").textContent=characterTitle(p);
      if(one(".fit-looks").dataset.owner!==p.id){
        one(".fit-looks").dataset.owner=p.id;
        one(".fit-looks").innerHTML=Object.keys(sets[p.id]).map(id=>`<button data-wear="${id}"><img alt="" src="${byModel.get(id).art}"><span>${outfit(id)}</span></button>`).join("");
      }
      stage.querySelector("img").src=look.art;
      hint.textContent=label("载入模型…","Loading…","読み込み中…");
      marks();
      try{
        const {createPilot}=await import("./actors.js");
        if(ticket!==serial || !dialog.open)return;
        const pilot=await createPilot(next.id,{view,frame:next.frame,friendly:!top,previewFace:localizedCardAssetUrl(sample)});
        if(ticket!==serial || !dialog.open){pilot.dispose();return;}
        actor=pilot;
        actor.bind(stage);actor.frame(view);actor.turn(turn);
        actor.update(null,false,settings.reducedMotion||matchMedia("(prefers-reduced-motion: reduce)").matches);
        for(const button of dialog.querySelectorAll("[data-pose]"))button.disabled=false;
        hint.textContent="";
      } catch(error){
        if(ticket!==serial)return;
        for(const button of dialog.querySelectorAll("[data-framing],[data-turn]"))button.disabled=true;
        hint.textContent=label("静态预览","Still preview","静止画");
        console.warn("[Wardrobe] Still preview",error);
      }
    }
    function rotate(x){turn=x;actor?.turn(turn)}
    stage.onpointerdown=e=>{
      if(!e.isPrimary||e.button!==0)return;
      stage.setPointerCapture(e.pointerId);drag=[e.clientX,turn];
    };
    stage.onpointermove=e=>{
      if(drag && stage.hasPointerCapture(e.pointerId))rotate(drag[1]+(e.clientX-drag[0])*5/stage.clientWidth);
    };
    stage.onlostpointercapture=()=>{drag=null};
    stage.onkeydown=e=>{
      if(["ArrowRight","ArrowLeft"].includes(e.key)){
        e.preventDefault();rotate(turn+(e.key==="ArrowRight"?1:-1)*Math.PI/8);
      }
    };
    dialog.onclick=e=>{
      const b=e.target.closest("button");if(!b)return;
      const d=b.dataset;
      if(b.matches(".fit-x"))dialog.close();
      else if(b.matches(".fit-save")){dialog.close();save(selection(profile,look,top));}
      else if(d.who && d.who!==look.pilot.id){
        rotate(-.09);
        show(initial?.pilot.id===d.who?initial:byModel.get(Object.keys(sets[d.who])[0]));
      }else if(d.wear && d.wear!==look.id)show(byModel.get(d.wear));
      else if(d.pose)actor?.preview(d.pose);
      else if(d.framing){view=d.framing;actor?.frame(view);marks();}
      else if(d.turn!==undefined)rotate(Number(d.turn)?turn+Number(d.turn)*Math.PI/6:-.09);
    };
    dialog.onclose=()=>{++ticket;actor?.dispose();dialog.remove()};
    document.body.append(dialog);dialog.showModal();show(look);
  }
  root.ZZWardrobe={configure,resolve,measure,photo,button,open};
})(globalThis);
