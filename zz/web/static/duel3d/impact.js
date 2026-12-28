import { WebGLRenderer, Scene, OrthographicCamera } from "./three-gltf.js";
import { optics } from "./optics.js";
import { sleeve } from "./cues.js";

const clamp=x=>Math.max(0,Math.min(1,x));
const mix=(a,b,t)=>a+(b-a)*t;
const smooth=x=>clamp(x)**2*(3-2*clamp(x));
const ease=x=>1-(1-clamp(x))**3;
const sin=Math.sin, pi=Math.PI;
const gold=0xffb342, ice=0x4ce4ff, hot=0xff5124;
const hitTime=218;
const point=(a,b,t)=>({x:mix(a.x,b.x,t),y:mix(a.y,b.y,t)});

function measure(el,bounds) {
  const r=el.getBoundingClientRect();
  const roll=el.classList.contains("rested")?.1396:0;
  const ratio=el.offsetHeight / Math.max(1,el.offsetWidth);
  const w=r.width/(Math.cos(roll)+ratio*Math.sin(roll));
  return {x:r.left-bounds.left+r.width/2,y:r.top-bounds.top+r.height/2,w,h:r.height-w*Math.sin(roll),roll,el};
}

function axis(a,b) {
  const length=Math.max(1,Math.hypot(b.x-a.x,b.y-a.y));
  return {x:(b.x-a.x)/length,y:(b.y-a.y)/length,length,angle:Math.atan2(b.y-a.y,b.x-a.x)};
}
function along(p,n,d) {return {x:p.x+d*n.x,y:p.y+d*n.y};}

// Reserve the flex item until the game commits the arriving card. This also
// handles center-aligned, empty and horizontally scrolling rows.
function seat(board,e,bounds,animate,cleanup) {
  const zone=board.querySelector('[data-board-anchor="'+CSS.escape(e.side+":"+e.toArea)+'"]');
  const list=zone?.querySelector(e.toArea==="resolving"?".resolving-cards":":scope > .zone-cards");
  if(!list)return null;
  const existing=Array.from(list.querySelectorAll(":scope > .card"));
  const card=existing.find(c=>c.dataset.boardCardAnchor===e.side+":card:"+e.card.iid);
  if(card) {
    animate(card,[{opacity:0},{opacity:0}],{duration:1200,fill:"both"});
    return measure(card,bounds);
  }
  const slot=document.createElement("i");
  slot.className="impact-seat"+(e.toArea==="field"?"":" small");
  slot.dataset.fxOwned="";
  slot.setAttribute("aria-hidden","true");
  const first=existing.map(el=>el.getBoundingClientRect().left);
  list.append(slot);
  cleanup.push(()=>slot.remove());
  const final=measure(slot,bounds);
  const clip=list.getBoundingClientRect();
  if(final.x+bounds.left>clip.right || final.x+bounds.left<clip.left) {
    // Leave manual scrolling alone. A clipped destination keeps standard motion.
    return null;
  }
  existing.forEach((el,i)=>{
    const dx=first[i]-el.getBoundingClientRect().left;
    if(Math.abs(dx)>1)animate(el,[{translate:dx+"px 0"},{translate:"0 0"}],
      {duration:285,delay:95,fill:"backwards",easing:"cubic-bezier(.25,.7,.3,1)"});
  });
  return final;
}

function drop(from,to,ms,contact,scale,compact) {
  const t=clamp(ms/contact);
  const travel=smooth(t);
  const lift=sin(pi*t);
  const dt=Math.max(0,ms-contact);
  const bounce=dt<126?sin(pi*dt/126):0;
  const peak=compact ? 0 : Math.max(to.w,from.w,122*scale);
  const w=mix(from.w,to.w,travel);
  const extra=compact ? 0 : (peak*1.34-w)*lift;
  const height=lift*(compact ? 18 : 110)*scale+bounce*(compact ? 2 : 5);
  const pos=point(from,to,travel);
  return {...pos,y:pos.y-height*.74,
    w:w+extra,h:mix(from.h,to.h,travel)+extra*1.42,
    roll:mix(from.roll,to.roll,travel)-.155*sin(t*2*pi)*lift+.012*bounce,
    yaw:lift*(.59-.95*t),pitch:lift*(.29-.68*t)+.052*bounce,
    flex:.42*sin(2*pi*t)*lift-.21*bounce,lift:height,sheen:t*2.65-1.16};
}

// Track the moving finger until release. Freeze the launch point once so the
// return stroke of the arm cannot pull the flying card back off its path.
function placement(a,b,grip,bounds,contact,scale,compact) {
  let hand=grip?.(bounds);
  if(!hand || !sleeve.naturalWidth)return ms=>drop(a,b,ms,contact,scale,compact);
  const release=compact ? 300 : 342;
  let launch;
  return ms=>{
    if(!launch)hand=grip(bounds) || hand;
    const size=smooth((ms-112)/111);
    const w=hand.w*size;
    const held={x:hand.x-.40*w,y:hand.y-.69*w,w,h:w*1.41,roll:-.17,
      yaw:pi-.16,pitch:.08,flex:0,lift:34*scale,sheen:ms/release-1.24};
    if(ms<release)return held;
    launch ||= held;
    const t=clamp((ms-release)/(contact-release));
    const p=drop(launch,b,ms-release,contact-release,scale,compact);
    const turn=smooth((t-.06)/.69);
    p.yaw=launch.yaw*(1-turn)+p.yaw*turn;
    p.pitch+=launch.pitch*(1-turn);
    p.lift+=launch.lift*(1-turn);
    return p;
  };
}

// Charge backwards before accelerating. Hold the collision for a few frames,
// then release the two cards independently and let their free edges rebound.
function thrust(a,b,ms,contact,release,end,power,side) {
  const axisAB=axis(a,b);
  const t=clamp(ms/contact),after=clamp((ms-release)/(end-release));
  const wind=smooth(t/.44);
  const push=clamp((t-.39)/.61)**2.32;
  const back=smooth(after);
  const lunge=(push-(1-push)*wind*Math.min(.39,a.w*.26/axisAB.length))*(1-back);
  const pos=point(a,b,lunge);
  const up=(wind*.74+.26*push)*(1-ease(after*.86))*(1-after);
  const recoil=sin(pi*after)*Math.exp(-after*3.1);
  const size=1+power*(.26*up+.30*recoil);
  const k=power*side;
  return {...pos,y:pos.y-(sin(pi*t)*.24+recoil*.65)*a.w,
    w:a.w*size,h:a.h*size,lift:a.w*up*.73,
    pitch:k*(.24*sin(pi*t)-.23*push*(1-back)+recoil*.8),
    yaw:k*(-.28*up+.52*push*(1-back)-recoil*1.3),
    roll:a.roll+k*(-.16*wind+.23*push)*(1-back)-k*.46*recoil,
    flex:k*(.31*sin(t*pi*2)+.27*recoil),sheen:t*2.23-1.14+back*.6};
}

export function createArena(board) {
  const canvas=document.createElement("canvas");
  canvas.className="impact-canvas";
  canvas.setAttribute("aria-hidden","true");
  canvas.dataset.fxOwned="";
  const context=canvas.getContext("webgl2",{alpha:true,antialias:true,powerPreference:"low-power"});
  if(!context)return null;
  const renderer=new WebGLRenderer({canvas,context,alpha:true,antialias:true});
  const scene=new Scene(),camera=new OrthographicCamera(0,1,0,-1,.1,3000);
  camera.position.z=1500;
  const fx=optics(scene);
  let frame=0, lost=false, running=false;
  const cleanup=[];
  canvas.hidden=true;
  board.append(canvas);
  const animate=(el,frames,opts)=>{
    const anim=el.animate(frames,opts);
    cleanup.push(()=>anim.cancel());
  };
  function clear(){
    cancelAnimationFrame(frame);frame=0;
    running=false;
    canvas.hidden=true;
    delete canvas.dataset.motion;
    for(const fn of cleanup.splice(0))fn();
  }
  canvas.addEventListener("webglcontextlost",ev=>{ev.preventDefault();lost=true;clear();});
  canvas.addEventListener("webglcontextrestored",()=>{lost=false;});
  const onResize=()=>{if(running)clear();};
  window.addEventListener("resize",onResize);
  renderer.compile(scene,camera);

  function begin({event:e,source,target,layer,started,duration,strike,grip}) {
    if(lost || !board.isConnected)return null;
    const play=e.type==="zone_move" && ["field","base","resolving"].includes(e.toArea) &&
      e.card?.iid!=null && !e.card.faceDown;
    const aim=e.type==="attack", clash=e.type==="block";
    const hit=e.type==="damage" && e.amount>0 && ["player","force"].includes(e.targetKind);
    if(!(play||aim||clash||hit))return null;
    const direct=hit && e.targetKind==="player";
    const bounds=board.getBoundingClientRect();
    const W=bounds.width,H=bounds.height;
    if(!W||!H)return null;
    const scale=Math.max(.62,Math.min(1.45,W/1440,H/820));
    const cards=Array.from(board.querySelectorAll(".battlefield .zone-cards > .card"));
    const find=(side,iid)=>cards.find(el=>el.dataset.boardCardAnchor===side+":card:"+iid);
    const liveCard=(side,iid)=>{
      const el=find(side,iid);
      if(!el || el.dataset.fxFace!=="up")return null;
      const img=el.querySelector(":scope > img");
      if(!img?.naturalWidth)return null;
      return {...measure(el,bounds),img};
    };
    const caster=aim||clash?e:strike;
    let a=caster && liveCard(caster.side,caster.attackerIid);
    if((aim||clash)&&!a)return null;
    let b=clash?liveCard(e.targetSide,e.blockerIid):null;
    if(clash&&!b)return null;
    const panel=target?.el?.closest(".cockpit");
    const pilot=panel?.querySelector(".pilot-codeman-stage");
    if(play) {
      const held=source?.el?.classList.contains("card") && source.el.dataset.fxFace==="up";
      const img=held?source.el.querySelector(":scope > img"):layer.querySelector(".board-zone-move-card img");
      if(!img || !source)return null;
      const w=held?source.width:65*scale;
      a={x:source.x*W,y:source.y*H,w,h:held?source.height:w*1.42,roll:(source.angle||0)*pi/180,img};
      b=seat(board,e,bounds,animate,cleanup);
      if(!b || !b.w){clear();return null;}
    } else if(!clash) {
      if(!target?.el)return null;
      if(e.targetKind==="force" && !target.el.hasAttribute("data-board-force-anchor"))return null;
      b=measure((e.targetKind==="player"&&pilot)||target.el,bounds);
      if(e.targetKind==="player" && pilot) {
        b.y-=b.h*.235;
        b.x-=b.w*.048;
      }
    }
    const mode=play?"place":clash?"block":aim?"aim":direct?"life":"force";
    const color=play?(e.toArea==="resolving"?0xd693ff:e.toArea==="base"?0xffd77c:ice):
      aim?gold:direct?hot:clash?0xffbe58:0x53ccff;
    const compact=play && e.toArea==="base";
    const contact=play?(compact?620:690):clash?412:aim?388:strike?hitTime:0;
    const place=play && placement(a,b,e.fromArea==="hand" ? grip : null,bounds,contact,scale,compact);
    // Strike the leading edge of the shield. A full-size attacker at its
    // center would cover both Force tiles, along with the target label.
    const edge=e.targetKind==="force" && !clash && !play ? {x:b.x-b.w*.48,y:b.y} : b;
    const n=a?axis(a,edge):{x:1,y:0,angle:0};
    const at=clash?point(a,b,.5):edge;
    const reach=(p)=>.54*Math.min(p.w/Math.max(.01,Math.abs(n.x)),p.h/Math.max(.01,Math.abs(n.y)));
    const dest=clash?along(at,n,-reach(a)):aim?along(a,n,Math.min(a.w*.92,n.length*.35)):
      a && mode==="force"?{x:edge.x-a.w*.62,y:edge.y}:
      a && hit?along(b,n,-reach(a)*1.05):b;
    const counter=clash?along(at,n,reach(b)):null;
    const strength=hit?Math.min(1.42,.9+.17*e.amount):clash?1.14:1;
    const radius=compact ? b.w*.92 : play?Math.max(94*scale,b.w*1.33):
      mode==="force"?Math.min(b.h*1.17,b.w*.39):(direct?164:clash?202:121)*scale*strength;
    const animation=(el,frames,ms,delay=contact)=>{
      if(el)animate(el,frames,{duration:ms,delay:Math.max(0,started+delay-performance.now())});
    };
    function shake(el,pixels){
      animation(el,[0,1,-.73,.44,-.26,.08,0].map((k,i)=>({
        translate:(k*pixels*n.x)+"px "+(k*pixels*(n.y+(i%2?.25:-.25)))+"px",
        offset:[0,.10,.25,.42,.61,.81,1][i]})),235);
    }
    // Only retire the old overlay after all necessary anchors have been found.
    layer.dataset.impact=mode;
    cleanup.push(()=>delete layer.dataset.impact);
    canvas.dataset.motion=mode;
    canvas.hidden=false;
    const ratio=Math.min(devicePixelRatio,1.6,Math.sqrt(3800000/(W*H)));
    renderer.setSize(Math.round(W*ratio),Math.round(H*ratio),false);
    camera.right=W;camera.bottom=-H;camera.updateProjectionMatrix();
    for(const [i,p] of [a,clash?b:null].entries()){
      if(!p)continue;
      if(p.img.naturalWidth)fx.bind(i,p.img);
      else {
        const load=()=>fx.bind(i,p.img);
        p.img.addEventListener("load",load,{once:true});
        cleanup.push(()=>p.img.removeEventListener("load",load));
      }
      if(p.el)animate(p.el,[{opacity:0},{opacity:0}],{duration,fill:"both"});
    }
    if(play){
      if(!compact)animation(b.el.closest(".zone-band"),[{translate:"0 0"},{translate:"0 3px",offset:.18},
        {translate:"0 -1px",offset:.5},{translate:"0 0"}],179);
    } else if(clash){
      shake(board.querySelector(".arena"),6*scale);
    } else if(hit){
      const el=direct?panel:target.el;
      shake(el,(direct?10:5)*strength*scale);
      const glow=direct?"#ff4528":"#70eaff";
      animation(el,[{boxShadow:"inset 0 0 0 transparent"},
        {boxShadow:"inset 0 0 70px "+glow+"ba,0 0 23px "+glow+"aa",offset:.09},
        {boxShadow:"inset 0 0 4px transparent"}],460);
      const badge=direct?panel?.querySelector(".pilot-status-badge"):target.el;
      animation(badge,[{filter:"brightness(2.2)"},{filter:"brightness(1)"}],335);
      const number=layer.querySelector(".board-life-float");
      if(number){
        const x=direct?b.x-Math.min(107*scale,b.w*.34):b.x+b.w*.5+18*scale;
        const y=direct?b.y+b.h*.23:b.y;
        number.style.left=x+"px";number.style.top=y+"px";
        animate(number,[
          {opacity:0,transform:"translate(-50%,-35%) scale(.5)"},
          {opacity:1,transform:"translate(-50%,-60%) scale(1.38) rotate(-8deg)",offset:.13},
          {opacity:1,transform:"translate(-50%,-76%) scale(1) rotate(-5deg)",offset:.29},
          {opacity:1,transform:"translate(-50%,-90%) scale(1.04) rotate(-5deg)",offset:.73},
          {opacity:0,transform:"translate(-50%,-136%) scale(.94) rotate(-5deg)"}
        ],{delay:Math.max(0,started+contact-performance.now()),duration:duration-contact-22,fill:"both"});
      }
    }
    function paint(ms){
      fx.clear();
      const dt=ms-contact;
      if(play){
        const p=place(ms);
        // A slow front texture may not borrow the previous play's art.
        if(!a.img.naturalWidth && sleeve.naturalWidth)p.yaw=pi;
        if(p.w>0 && (a.img.naturalWidth || sleeve.naturalWidth))fx.card(0,p,color);
        if(!compact && ms>405 && dt<0)fx.trail(0,place(ms-60),p,p.w*.74,color,.36*sin(pi*ms/contact));
      }else if(a){
        const release=contact+(clash?82:aim?34:65),end=duration-(clash?112:60);
        const motion=(s,d,t,side)=>thrust(s,d,t,contact,release,end,aim?.82:1,side);
        const p=motion(a,dest,ms,1);
        fx.card(0,p,aim?gold:hot);
        if(clash)fx.card(1,motion(b,counter,ms,-1),ice);
        const sweep=smooth((ms/contact-.4)*2.3)*(1-ease(dt/155));
        if(sweep>0){
          fx.trail(0,motion(a,dest,ms-119,1),p,a.w*.91,aim?gold:hot,sweep*1.3);
          if(clash)fx.trail(1,motion(b,counter,ms-119,-1),motion(b,counter,ms,-1),b.w*.91,ice,sweep*1.3);
        }
        if(aim)fx.trail(1,p,edge,12*scale,gold,smooth(ms/240)*.78*(1-smooth((ms-565)/285)));
      }
      if(dt>=0 && !aim){
        const life=dt/(compact?180:play?210:clash?570:482);
        if(life<1)fx.burst(at,life,radius,play?0:direct||clash?2:1,color,compact?.46:play?.85:1.18,n.angle);
      }
      renderer.render(scene,camera);
    }
    running=true;
    function draw(now){
      if(!running)return;
      try{
        paint(Math.max(0,now-started));
        if(now-started<duration)frame=requestAnimationFrame(draw);
      }catch(error){
        console.warn("[Duel] Flight interrupted",error);
        clear();
      }
    }
    paint(Math.max(0,performance.now()-started));
    frame=requestAnimationFrame(draw);
    return {contact};
  }
  return {begin,clear,hitTime,dispose(){
    clear();window.removeEventListener("resize",onResize);
    fx.dispose();canvas.remove();renderer.dispose();renderer.forceContextLoss();
  }};
}
