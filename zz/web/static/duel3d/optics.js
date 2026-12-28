// Screen-space optics. One shared set of meshes per duel, in board pixels.
// DOM card art is sampled as sRGB bytes. No catalog lookup or hidden-hand read.
import {
  PlaneGeometry, Mesh, ShaderMaterial, Color, Texture, LinearFilter, DoubleSide,
  AdditiveBlending, BufferGeometry, Float32BufferAttribute,
} from "./three-gltf.js";
import { sleeve } from "./cues.js";

const vertex = `
varying vec2 st;
void main(){
  st=uv;
  gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
}`;
const common = `
varying vec2 st;
uniform vec3 tint;
uniform float phase, gain;
// Window compositors may discard RGB where the backing surface has zero
// coverage. Give the emitted light its own coverage, even beyond the shadow.
vec4 light(vec3 rgb){
  return vec4(rgb,clamp(max(rgb.r,max(rgb.g,rgb.b)),0.,1.));
}
float sat(float x){return clamp(x,0.,1.);}
float stripe(float d, float w){return 1.-smoothstep(0.,w,abs(d));}
float box(vec2 p, vec2 b, float r){
  vec2 q=abs(p)-b+r;
  return length(max(q,0.))+min(max(q.x,q.y),0.)-r;
}
`;

// The card uses a subdivided surface. The free edge flexes out of the grip
// during acceleration, then springs through flat at the table.
const stockVertex = `
varying vec2 st;
uniform float flex;
void main(){
  st=uv;
  vec3 p=position;
  p.z+=flex*(p.y*p.y-.084+.32*p.x*p.y);
  p.y-=flex*flex*.08*p.y*p.y*p.y;
  gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);
}`;
const stock = `
uniform sampler2D art, cardBack;
uniform float flex;
void main(){
  vec2 p=(st-.5)*vec2(1.,1.42);
  float edge=-box(p,vec2(.497,.707),.045);
  float coverage=smoothstep(-.004,.003,edge);
  // A yaw of pi reverses U. Correct it so the Z on the back reads upright.
  vec3 base=gl_FrontFacing ? texture2D(art,st).rgb : texture2D(cardBack,vec2(1.-st.x,st.y)).rgb;
  float arc=dot(p,vec2(.92,.52))+flex*.7*p.y*p.y-phase;
  vec3 film=.58+.35*cos(vec3(0.,2.,4.)+arc*8.+p.y*4.);
  float gloss=stripe(arc,.35)*.27+stripe(arc+.125,.04)*.21;
  vec3 ink=base*(.97+.06*p.y)+gain*gloss*(film+.54);
  float band=stripe(edge-.014,.007);
  vec3 foil=mix(tint,vec3(1.),.46+.43*sin(8.*p.x+3.*p.y-phase*4.));
  ink=mix(ink,foil,.9*band);
  ink+=tint*gain*.27*exp(-max(edge,0.)*22.);
  ink+=vec3(.3)*stripe(edge-.029,.003);
  gl_FragColor=vec4(ink,coverage);
}`;
const contactShadow = `
void main(){
  vec2 p=(st-.5)*vec2(1.8,2.25);
  float d=box(p,vec2(.5,.71),.048);
  float a=1.-smoothstep(-.05,.065+phase*.32,d);
  gl_FragColor=vec4(.005,.018,.04,gain*a);
}`;
const ribbon = `
void main(){
  vec2 p=vec2(st.x,st.y*2.-1.);
  float tail=smoothstep(0.,.88,p.x);
  float y=p.y/(.24+.76*tail);
  float blade=stripe(y,.76)*.52+stripe(y,.13);
  float streaks=stripe(abs(y)-.5,.036)+stripe(y+.3,.016)+stripe(y-.78,.013);
  float v=(blade+.8*streaks)*tail*gain;
  gl_FragColor=light((tint+vec3(.44*stripe(y,.18)))*v);
}`;

// A landing presses light out along the table plane. A guard gives a hard
// hexagonal reflection. A direct strike throws a hot, asymmetric star.
const flash = `
uniform float mode;
void main(){
  vec2 p=st*2.-1.;
  float t=sat(phase);
  float d=length(p);
  float a=atan(p.y,p.x);
  float hex=cos(mod(a+.523599,1.047198)-.523599)*d;
  float r=.078+.785*(1.-pow(1.-t,3.));
  float shock=stripe(d-r,.012+.024*(1.-t));
  float echo=stripe(d-r*.8,.008);
  float core=exp(-d*(7.+12.*t))*(1.-smoothstep(.02,.59,t));
  float rays=pow(sat(.5+.5*cos(a*13.+1.1*sin(a*9.))),16.);
  float glint=stripe(p.y,.018+.022*t)*stripe(p.x,.97);
  float v=core*.94;
  if(mode<.5){
    float glyph=step(.2,sin(24.*a-4.*t));
    v+=.9*shock+echo*glyph+stripe(d-r*.96,.055)*.48;
    v+=stripe(d-r*.68,.009)*step(.86,cos(8.*a+2.*t));
    v+=.31*stripe(d-r,.25)+glint*.64;
  }else if(mode<1.5){
    v+=stripe(hex-r*.79,.026)+.55*stripe(hex-r*.72,.013)+.67*shock;
    v+=.7*glint+.4*stripe(hex-r*.79,.18);
    v+=pow(sat(cos(6.*a)),24.)*stripe(d-r,.35);
  }else{
    float line=stripe(p.y-p.x*.33,.028)*stripe(d,.92);
    v+=.64*shock+echo*.27+glint*.83+.76*line;
    v+=rays*1.19*stripe(d,.93)*(1.-smoothstep(.06,.48,t));
    v+=.33*stripe(d-r,.18)+.4*stripe(p.x+p.y*.46,.022)*stripe(d,.6);
  }
  v*=gain*(1.-smoothstep(.08,1.,t))*(1.-smoothstep(.88,1.,d));
  gl_FragColor=light(tint*v+vec3(1.,.94,.83)*core*gain*.92);
}`;

// One draw call for needle sparks, hot chips and small drifting embers.
const sparksVertex = `
attribute vec3 seed;
uniform float phase;
varying vec2 st;
varying float heat;
void main(){
  st=uv;
  float t=clamp(phase-seed.z*.04,0.,1.);
  float a=seed.x;
  vec2 dir=vec2(cos(a),sin(a));
  float k=seed.y;
  float ember=step(.67,seed.z);
  float reach=(.17+.77*k)*(1.-pow(1.-t,3.))+.032;
  vec2 center=dir*reach;
  center.y-=t*t*(.08+ember*.35);
  float len=mix(.10*(1.-t)*(.3+k),.008+.014*k,ember);
  float wid=mix(.003+.005*k,.004+.005*k,ember);
  float ang=a+ember*t*7.;
  vec2 axis=vec2(cos(ang),sin(ang));
  vec2 pos=center+axis*position.x*len+vec2(-axis.y,axis.x)*position.y*wid;
  heat=(1.-smoothstep(.18+.2*k,.74+k*.25,t))*step(.001,t);
  gl_Position=projectionMatrix*modelViewMatrix*vec4(pos,0.,1.);
}`;
const sparks = `
varying float heat;
void main(){
  float m=1.-smoothstep(.06,1.,abs(st.y*2.-1.)+abs(st.x*2.-1.)*.8);
  gl_FragColor=light((tint+vec3(.48,.37,.17))*m*heat*gain*1.55);
}`;
function chips(){
  const positions=[],uvs=[],seeds=[];
  for(let i=0;i<94;i++){
    for(const [x,y] of [[-1,-1],[1,-1],[-1,1],[-1,1],[1,-1],[1,1]]){
      positions.push(x,y,0);
      uvs.push(.5+x*.5,.5+y*.5);
      seeds.push(i*2.39996+Math.sin(i*3.7)*.14,(i*.754878+.23)%1,(i*.43231)%1);
    }
  }
  const geo=new BufferGeometry();
  geo.setAttribute("position",new Float32BufferAttribute(positions,3));
  geo.setAttribute("uv",new Float32BufferAttribute(uvs,2));
  geo.setAttribute("seed",new Float32BufferAttribute(seeds,3));
  return geo;
}

export function optics(scene) {
  const meshes=[];
  const blank=new Texture();
  function mesh(order, fragment, additive=true, geo=new PlaneGeometry(), vs=vertex) {
    const material=new ShaderMaterial({
      vertexShader:vs, fragmentShader:common+fragment,
      uniforms:{phase:{value:0},gain:{value:0},tint:{value:new Color()},mode:{value:0},
        flex:{value:0},art:{value:blank}},
      transparent:true, depthTest:false, depthWrite:false,
      ...(additive ? {blending:AdditiveBlending,premultipliedAlpha:true} : {}),
    });
    const obj=new Mesh(geo,material);
    obj.renderOrder=order;
    obj.frustumCulled=false;
    obj.visible=false;
    meshes.push(obj);
    scene.add(obj);
    return obj;
  }
  const cards=[0,1].map(i=>({
    face:mesh(10+i,stock,false,new PlaneGeometry(1,1,12,20),stockVertex),
    shadow:mesh(1,contactShadow,false), tail:mesh(4,ribbon)
  }));
  const back=new Texture(sleeve);
  for(const {face} of cards){
    face.material.side=DoubleSide;
    face.material.forceSinglePass=true;
    face.material.uniforms.cardBack={value:back};
  }
  const halo=mesh(14,flash), motes=mesh(15,sparks,true,chips(),sparksVertex);
  const textures=new Map();
  function bind(i,image){
    const key=image.currentSrc||image.src;
    let map=textures.get(key);
    if(map) textures.delete(key);
    else {
      map=new Texture(image);
      map.minFilter=LinearFilter;
      map.generateMipmaps=false;
      map.needsUpdate=true;
    }
    textures.set(key,map);
    if(textures.size>12) {
      const oldest=textures.keys().next().value;
      textures.get(oldest).dispose();
      textures.delete(oldest);
    }
    cards[i].face.material.uniforms.art.value=map;
  }
  function paint(obj,x,y,w,h,roll,tint,phase,gain){
    obj.visible=gain>0;
    obj.position.set(x,-y,0);
    obj.scale.set(w,h,w);
    obj.rotation.set(0,0,-roll);
    const u=obj.material.uniforms;
    u.tint.value.setHex(tint).convertLinearToSRGB();
    u.gain.value=gain;
    u.phase.value=phase;
    return u;
  }
  return {
    bind,
    clear(){for(const obj of meshes)obj.visible=false;},
    card(i,p,color){
      const {face,shadow}=cards[i];
      if(!back.version && sleeve.naturalWidth)back.needsUpdate=true;
      const {x,y,w,h,roll,lift}=p;
      paint(shadow,x+lift*.09,y+4+lift*.36,w*1.8,h*1.59,roll,color,Math.min(1,lift/90),.61/(1+lift*.014));
      const u=paint(face,x,y,w,h,roll,color,p.sheen,.09+Math.min(.94,lift/85));
      face.rotation.set(p.pitch,p.yaw,-roll,"ZXY");
      u.flex.value=p.flex;
    },
    trail(i,from,to,w,color,gain){
      const x=to.x-from.x,y=to.y-from.y;
      paint(cards[i].tail,from.x+x*.5,from.y+y*.5,Math.hypot(x,y),w,Math.atan2(y,x),color,0,gain);
    },
    burst(at,t,size,mode,color,gain,angle){
      const flat=mode===0;
      const glow=paint(halo,at.x,at.y,size*2,size*(flat?.68:1.88),flat?0:angle,color,t,gain);
      glow.mode.value=mode;
      paint(motes,at.x,at.y,size*1.1,size*(flat?.55:1.02),flat?0:angle,color,t,gain);
    },
    dispose(){
      for(const obj of meshes){obj.geometry.dispose();obj.material.dispose();}
      for(const tex of textures.values())tex.dispose();
      textures.clear();blank.dispose();back.dispose();
    }
  };
}
