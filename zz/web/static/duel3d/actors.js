import { makeCue } from "./cues.js";
import { WebGLRenderer, Scene, OrthographicCamera, AnimationMixer, MeshBasicMaterial,
  DoubleSide, Vector3, LoopOnce, LoopRepeat, GLTFLoader } from "./three-gltf.js";

const loader = new GLTFLoader();
// These FBX imports already include painted eyes and face tones.
const originalCast = new Set(["Kiri","Poli","Thie","Cost","Ente","Cart","Resc","Tail","Masc"]);

// Keep KK's two baked colour layers together. The face uses a softer
// transition so tilting the head never paints a hard line across the jaw.
function kkLight(mat, source, eyeY) {
  mat.name=source.name;
  if (!source.emissiveMap || !source.map) return mat;
  const face = source.name.includes("cf_m_face");
  const skin = source.name.includes("cf_m_body");
  const hair = /m_hair/i.test(source.name);
  const metal = /acs_m_(?:tuno|headphone|meka_a)/i.test(source.name);
  const button = /nose_tama|broochS/i.test(source.name);
  mat.customProgramCacheKey=()=>["kk-light",face,skin,hair,metal,button].join("/");
  mat.onBeforeCompile=shader=>{
    shader.uniforms.kkShade={value:source.emissiveMap};
    shader.uniforms.kkEyeY={value:eyeY};
    shader.vertexShader="varying float kkHeight; varying vec3 kkNormal;\n"+shader.vertexShader.replace("#include <begin_vertex>",`
      kkNormal=normalize(transformedNormal);
      kkHeight=position.y;
      #include <begin_vertex>`);
    shader.fragmentShader="varying float kkHeight; varying vec3 kkNormal; uniform float kkEyeY; uniform sampler2D kkShade;\n"+
      shader.fragmentShader.replace("#include <color_fragment>",`
        #include <color_fragment>
        vec3 n = normalize(kkNormal) * (gl_FrontFacing ? 1. : -1.);
        float lit=dot(n,normalize(vec3(-.145,.40,.95)));
        float edge=1.-smoothstep(.035,.27,abs(n.z));
        float shade=1.-smoothstep(${face ? "-.42,.21" : skin ? ".14,.24" : hair ? ".20,.36" : ".275,.37"},lit);
        vec3 shadow=texture2D(kkShade,vMapUv).rgb;
        diffuseColor.rgb=mix(diffuseColor.rgb,shadow,shade*${face ? ".44" : hair ? ".67" : ".91"});
        diffuseColor.rgb*=1.-edge*${face ? ".29" : hair ? ".61" : ".37"};
        ${hair ? `
          // Follow the original strand height as the head turns and bows.
          float ribbon=1.-smoothstep(.003,.023,abs(kkHeight-kkEyeY-.063+.012*n.x*n.x));
          float gloss=smoothstep(.6,.97,dot(n,normalize(vec3(-.24,.32,.91))));
          diffuseColor.rgb*=vec3(.86,.88,1.04);
          diffuseColor.rgb+=vec3(.042,.013,.036)*ribbon*gloss;` : ""}
        ${metal ? `
          float spec=max(0.,dot(n,normalize(vec3(-.27,.45,.91))));
          diffuseColor.rgb*=.71+.32*smoothstep(.12,.95,lit);
          diffuseColor.rgb+=vec3(.32,.24,.115)*pow(spec,22.)+vec3(.16,.12,.05)*smoothstep(.981,.998,spec);` : ""}
        ${button ? `
          // The jacket already has baked glints. Only light unbaked gold fittings here.
          float gold=smoothstep(.09,.27,diffuseColor.g-diffuseColor.b)*smoothstep(.28,.57,diffuseColor.r);
          float sparkle=dot(n,normalize(vec3(-.31,.36,.85)));
          diffuseColor.rgb+=gold*(vec3(.12,.115,.06)*smoothstep(.67,.99,sparkle)
            +vec3(.98,.94,.76)*smoothstep(.925,.984,sparkle));` : ""}
      `);
  };
  return mat;
}

// A narrow back-face rim follows the original weights, including eyelid
// and cheek deformation. Never draw over transparent eyes or lashes.
function kkContour(mesh, source, resources) {
  if (!mesh.isSkinnedMesh || source.transparent || !source.emissiveMap) return;
  const hair=/hair/i.test(source.name), skin=/cf_m_(?:face|body)/.test(source.name);
  const ink=new MeshBasicMaterial({map:source.map, alphaTest:.46, side:1,
    color:skin ? 0xc78487 : hair ? 0x452654 : 0x7873a1});
  ink.onBeforeCompile=shader=>{
    shader.vertexShader=shader.vertexShader.replace("#include <project_vertex>",`
      #include <project_vertex>
      // Normals have been flipped for back faces.
      gl_Position.xy -= transformedNormal.xy * vec2(projectionMatrix[0][0],projectionMatrix[1][1]) * ${skin?".00074":hair?".00083":".00066"};
      gl_Position.z += .00024 * gl_Position.w;
    `);
  };
  ink.customProgramCacheKey=()=>["kk-contour",skin,hair].join("/");
  const shell=mesh.clone(false);
  shell.name=mesh.name+"_edge";
  shell.material=ink;
  shell.morphTargetInfluences=mesh.morphTargetInfluences;
  shell.renderOrder=1;
  resources.add(ink);
  return shell;
}

// Recreate the Blender ink, stepped lighting and garnet optics on animated normals.
function cel(source, eyeY, family) {
  const mat = new MeshBasicMaterial({ map: source.map, color: source.color, side: DoubleSide,
    alphaTest:source.alphaTest, transparent:source.transparent, opacity:source.opacity, depthWrite:!source.transparent });
  const lens = source.name.includes("Garnet");
  const nurse = family==="Nurs";
  // Mai's KKBP light textures already contain her iris layers and hair colours.
  const mai = family==="Shin";
  if (mai) return kkLight(mat, source, eyeY);
  if (originalCast.has(family)) {
    mat.name=source.name;
    return mat;
  }
  const hair = /hair|Ribbon/i.test(source.name);
  const skin = /face|eye/i.test(source.name);
  const iris = /_eye$/i.test(source.name);
  const tint = ({
    Nurs:[.78,.88,1.08], Idol:[1.13,1.07,.90], Neet:[.94,.96,1.04],
    Deal:[.95,.79,1.07], Figh:[.91,1.08,1.11], Publ:[.70,1.15,1.09],
    Wrec:[.99,.96,1.06], Dete:[1.07,.91,.91], Maid:[1.06,1.08,.90],
  })[family] || [1,1,1];
  mat.name = source.name;
  mat.customProgramCacheKey = () => [lens,hair,skin,iris,nurse].join("/");
  mat.onBeforeCompile = shader => {
    shader.uniforms.eyeLine = {value:eyeY};
    shader.uniforms.hairTone = {value:new Vector3(...tint)};
    shader.vertexShader = "varying vec3 portrait; varying vec3 vInkNormal; varying vec2 lensUV;\n" +
      shader.vertexShader
        .replace("#include <begin_vertex>", `
          vInkNormal = normalize(transformedNormal);
          lensUV = uv; portrait = position;
          #include <begin_vertex>`);
    shader.fragmentShader = "varying vec3 portrait; uniform float eyeLine; uniform vec3 hairTone; varying vec3 vInkNormal; varying vec2 lensUV;\n" +
      shader.fragmentShader.replace("#include <color_fragment>", `
        #include <color_fragment>
        vec3 n = normalize(vInkNormal) * (gl_FrontFacing ? 1. : -1.);
        float l = dot(n, normalize(vec3(-.48,.76,.52)));
        ${nurse && skin && !iris ? "vec3 skinPaint=diffuseColor.rgb;" : ""}
        float rim = 1.-smoothstep(.035,.32,abs(n.z));
        vec3 halfTone = mix(vec3(.66,.53,.63), vec3(1.04,1.,1.01), smoothstep(.01,.25,l));
        diffuseColor.rgb *= ${skin ? "mix(vec3(1.),halfTone,.19)" : "halfTone"};
        ${skin ? "" : `diffuseColor.rgb += rim*max(.0,l)*vec3(.16,.145,.13);
          diffuseColor.rgb *= 1.-.52*(1.-smoothstep(.012,.089,abs(n.z)));`}
        ${hair ? `
          float gloss = smoothstep(.53,.79,l) * (1.-smoothstep(.79,.88,l));
          float fringe = smoothstep(.028,.066,portrait.y-eyeLine)*(1.-smoothstep(.085,.108,portrait.y-eyeLine));
          diffuseColor.rgb = diffuseColor.rgb * hairTone + vec3(.108,.089,.125)*gloss*(.29+.83*fringe);
        ` : ""}
        ${nurse && iris ? `
          // Nurs shares its eye atlas with the lashes. Keep the painted pupil,
          // centre dot and single reflection intact on the iris itself.
          float lash=1.-smoothstep(.12,.45,diffuseColor.r);
          float outside=smoothstep(.15,.16,length(lensUV-vec2(.5,.495)));
          diffuseColor.rgb*=mix(vec3(1.),vec3(.62,.48,.71),lash*outside);
        ` : iris ? `
          // The in-game iris atlas occupies the centre of the eye UV island.
          vec2 q=(lensUV-vec2(.5,.51))*vec2(6.85,6.5);
          float r=length(q);
          float disc=1.-smoothstep(.91,1.,r);
          float ring=smoothstep(.66,.96,r);
          float rays=pow(.5+.5*cos(atan(q.y,q.x)*26.+r*3.),4.);
          diffuseColor.rgb*=1.-disc*(.42*ring+.18*(1.-smoothstep(-.67,.0,q.y)));
          diffuseColor.rgb+=disc*smoothstep(.27,.77,q.y)*vec3(.19,.136,.084)*(.66+.78*rays);
          diffuseColor.rgb+=vec3(.98,.97,1.)*(1.-smoothstep(.103,.154,length(q-vec2(-.4,-.38))));
          diffuseColor.rgb+=vec3(.92,.93,1.)*(1.-smoothstep(.046,.078,length(q-vec2(.49,.23))));
        ` : skin ? `
          vec2 cheek=(vec2(abs(portrait.x),portrait.y-eyeLine)-vec2(.041,-.023))/vec2(.018,.0095);
          float blush=exp(-dot(cheek,cheek))*smoothstep(-.004,.02,portrait.z);
          diffuseColor.rgb=mix(diffuseColor.rgb,vec3(1.,.385,.385),.215*blush);
          float shade=smoothstep(.005,.023,portrait.y-eyeLine);
          diffuseColor.rgb*=mix(vec3(1.),vec3(.95,.80,.825),shade);
        ` : ""}
        ${nurse && hair ? `
          // Segmented cool highlights across the swept fringe.
          float u=portrait.x*1000.;
          float band=(portrait.y-eyeLine)*1000.-61.+.0042*u*u;
          float locks=.5+.5*sin(.56*u+.20*band+sin(u*.214));
          float shine=(1.-smoothstep(1.4,6.8,abs(band+3.4*locks)))*smoothstep(.39,.74,l);
          float sky=smoothstep(.12,.8,n.y);
          diffuseColor.rgb*=vec3(.79,.82,.91)+.08*sky;
          diffuseColor.rgb+=vec3(.081,.104,.193)*shine*(.26+.74*locks);
        ` : ""} 
        ${nurse && skin && !iris ? `
          vec3 f=vec3(portrait.x,eyeLine-portrait.y,portrait.z)*1000.;
          float isFace=smoothstep(12.,31.,f.z)*(1.-smoothstep(79.,88.,f.y));
          // Use one light field across Face and Mouth. Split normals on the
          // old expression islands should not put a crease through the chin.
          float jawMask=smoothstep(9.,23.,f.y)*(1.-smoothstep(84.,92.,f.y));
          float fan=smoothstep(-12.,11.,f.z);
          jawMask*=fan;
          diffuseColor.rgb=mix(diffuseColor.rgb,skinPaint,jawMask*.99);
          vec2 uv=lensUV;
          vec2 tip=(uv-vec2(.499,.542))*vec2(49.,62.);
          vec2 lips=(uv-vec2(.499,.609))*vec2(36.,105.);
          float tone=(1.-smoothstep(.44,1.28,length(tip)))*isFace;
          float under=(1.-smoothstep(.53,1.20,length(lips)))*isFace;
          vec3 vellum=vec3(.987,.838,.779);
          diffuseColor.rgb=mix(diffuseColor.rgb,vellum,.985*tone+.992*under);
          vec2 mouthUV=(uv-vec2(.499,.596))*vec2(29.,95.);
          float lipTint=isFace*exp(-dot(mouthUV,mouthUV));
          diffuseColor.rgb=mix(diffuseColor.rgb,vellum,.71*lipTint);
          float upperLine=smoothstep(.5858,.5886,uv.y)*(1.-smoothstep(.58945,.5902,uv.y));
          float lowerLine=(1.-smoothstep(.0002,.0025,abs(uv.y-.5904)))*.54;
          float seam=max(upperLine,lowerLine)*(1.-smoothstep(.024,.037,abs(uv.x-.499)));
          diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.083,.020,.042),.97*seam*isFace);
          float lid=exp(-pow(abs(abs(f.x)-31.)/26.,2.)-pow(abs(f.y+6.)/10.,2.));
          float lower=smoothstep(12.,29.,f.y);
          float fringe=smoothstep(3.,19.,-f.y+.11*f.x);
          float plane=smoothstep(.43,.55,-n.x-.32*n.y);
          float soft=smoothstep(.17,.73,-n.x-.18*n.y);
          float sideMask=(1.-smoothstep(48.,65.,abs(f.x)))*lower;
          float shadeEye=.23*lid+.14*fringe;
          float shadeFace=.18*plane+.30*soft*sideMask;
          float noseTop=smoothstep(27.5,32.5,f.y)*(1.-smoothstep(34.,39.,f.y));
          float noseWidth=1.-smoothstep(2.5,8.,abs(f.x+.42*(f.y-33.)));
          float tipShade=noseTop*noseWidth*smoothstep(.03,.54,-n.y-.35*n.x);
          // A broad cheek shadow tapers towards the chin. The small, soft
          // nose and lip accents are anchored to the moving skin UV island.
          float depth=clamp((f.y-24.)/61.,0.,1.);
          float radius=54.-34.*depth*depth;
          float side=f.x/radius;
          float penumbra = 1.-smoothstep(-.74,.01,side);
          float facet = (1.-smoothstep(-.66,-.36,side))*.45+.55*penumbra;
          float cheekColor=exp(-dot((vec2(abs(f.x),f.y)-vec2(38.,22.))/vec2(19.,12.),
                                  (vec2(abs(f.x),f.y)-vec2(38.,22.))/vec2(19.,12.)));
          float jawEdge = smoothstep(.60,.97,abs(side))*smoothstep(21.,54.,f.y);
          float bounce = exp(-dot((f.xy-vec2(5.,71.))/vec2(17.,8.),(f.xy-vec2(5.,71.))/vec2(17.,8.)));
          float grad=.43*facet+.09*depth+.14*cheekColor+.09*jawEdge-.06*bounce;
          float nosem=exp(-dot((f.xy-vec2(-1.45,34.2))/vec2(3.35,1.43),
                              (f.xy-vec2(-1.45,34.2))/vec2(3.35,1.43)));
          float lowerLip=exp(-dot((uv-vec2(.499,.606))*vec2(56.,438.),(uv-vec2(.499,.606))*vec2(56.,438.)));
          float shadeInk=mix(isFace*min(.93,shadeEye+shadeFace+tipShade*.6),
                         grad+.15*lowerLip+.58*nosem+.04*soft+.29*tipShade,jawMask);
          diffuseColor.rgb*=mix(vec3(1.),vec3(.78,.46,.61),shadeInk);
          diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.90,.66,.68),.09*under);
        ` : ""} 
        ${lens ? `
          vec2 p = (vec2(lensUV.x, 1.-lensUV.y) - vec2(.062,.785))*vec2(16.7,22.9);
          float d = length(p-vec2(.04,-.25));
          diffuseColor.rgb = mix(vec3(1.,.18,.15),vec3(.39,.012,.038),smoothstep(.08,1.12,d));
          diffuseColor.rgb += vec3(.94,.84,.78)*(1.-smoothstep(.18,.29,length(p-vec2(-.52,.47))));
          diffuseColor.rgb += vec3(.56,.42,.33)*(1.-smoothstep(.1,.21,length((p-vec2(.55,-.5))*vec2(1.,1.8))));
        ` : ""}
      `);
  };
  return mat;
}

const expressions = {
  Idle: { face: { Smail:.13 }, brow: { Happy:.12 }, mouth: {} },
  Think: { face: { Anger:.3 }, brow: { Sad:.37, Anger:.33 }, mouth: { Anger:.22 } },
  Play: { face: { Shock:.59, Smail:.28 }, brow: { Shock:.66 }, mouth: { Happy:.52 } },
  Attack: { face: { Anger:.98 }, brow: { Anger:1 }, mouth: { Anger:.7, A:.24 } },
  Hit: { face: { Damage:.86, Close:.1 }, brow: { Damage:1 }, mouth: { Sad:.68, A:.22 } },
  Guard: { face: { Anger:.73 }, brow: { Anger:.86, Sad:.1 }, mouth: { Anger:.75 } },
};

// Minor differences in resting expression use the native targets of each face.
const resting = {
  Shin: {mouth:{Smile:.13},brow:{},face:{Smail:0}},
  Dans: {face:{Smail:.32},brow:{Anger:.24}},
  Idol: {mouth:{Happy:.38},brow:{Happy:.38,Shock:.15}},
  Neet: {brow:{Anger:.48},face:{Anger:.20}},
  Deal: {mouth:{Smail:.47},brow:{Happy:.15},face:{Anger:.12}},
  Figh: {brow:{Thinking:.18},face:{Anger:.08}},
  Nurs: {face:{Happy:.09},brow:{Happy:.36},mouth:{I:.34,A:.14}},
  Maid: {mouth:{A:.12},brow:{Sad:.16}},
  Publ: {mouth:{Happy:.37}},
};
export async function createPilot(model, options={}) {
  const friendly = options.friendly ?? model.startsWith("Dete");
  const family = model.slice(0,4);
  const spiritsGuest=family==="Shin" || family==="Dans";
  const originalRig=originalCast.has(family) || family==="Asun";
  const mascot=family==="Masc", costume=family==="Cost";
  const [eyeY,crown] = options.frame || (family==="Dete" ? [1.602,1.771] : [1.387,1.554]);
  let view=options.view || "duel";
  const canvas = document.createElement("canvas");
  canvas.className = "pilot-model";
  canvas.dataset.fxOwned = "";
  canvas.dataset.model = model;
  canvas.setAttribute("aria-hidden","true");
  const context = canvas.getContext("webgl2", { alpha:true, antialias:true, powerPreference:"low-power" });
  if (!context) throw new Error("WebGL 2 unavailable");
  let gltf;
  try {
    gltf=await loader.loadAsync(new URL(model+".glb",import.meta.url).href);
  } catch (error) {
    context.getExtension("WEBGL_lose_context")?.loseContext();
    throw error;
  }
  const {scene: avatar, animations}=gltf;
  const renderer = new WebGLRenderer({ canvas, context, alpha:true, antialias:true });
  const scene = new Scene();
  const camera = new OrthographicCamera(-.5,.5,.5,-.5,.01,8);
  const mixer = new AnimationMixer(avatar);
  const clips = new Map(animations.map(clip => [clip.name, mixer.clipAction(clip)]));
  const resources = new Set();
  const morphs = [];
  const edges = [];
  avatar.traverse(mesh => {
    if (!mesh.isMesh) return;
    // Some accessories are bound to remote joints outside the rest-pose bounds.
    mesh.frustumCulled = false;
    const material = mesh.material;
    if(family==="Shin"){
      const edge=kkContour(mesh,material,resources);
      if(edge)edges.push([mesh.parent,edge]);
    }
    mesh.material = cel(material,eyeY,family);
    resources.add(mesh.geometry);
    resources.add(mesh.material);
    if (material.map) resources.add(material.map);
    if (material.emissiveMap) resources.add(material.emissiveMap);
    material.dispose();
    const dict = mesh.morphTargetDictionary;
    if (dict) {
      const group = "Close" in dict ? "face" : "A" in dict ? "mouth" : "brow";
      for (const [name,i] of Object.entries(dict)) {
        // KK exports eyes, eyebrows and lips on a single skinned mesh.
        const part = name.startsWith("Brow_") ? "brow" : name.startsWith("Lip_") ? "mouth" : null;
        morphs.push({group:part || group,name:part ? name.slice(name.indexOf("_")+1) : name,
          i,values:mesh.morphTargetInfluences});
      }
    }
  });
  for (const [parent,edge] of edges) parent.add(edge);
  scene.add(avatar);
  const cue = makeCue(scene, avatar, friendly, resources, view!=="duel", options.previewFace);
  const angle = view==="duel" ? (friendly ? .205 : .14) : .09;
  avatar.rotation.y = -angle;
  camera.position.z = 3;
  let host, current, paused, thinking, token, lost = false, disposed = false;
  let raf = 0, last = 0, time = friendly ? 0 : 1.45;

  let queuedHit = 0, guard = false, weight = 1, baseY = 0;
  const axis = new Vector3();
  const recoilJoints = family==="Shin" ? ["cf_j_spine03","cf_j_head","cf_J_hairB_top"] :
    ["b_C_Chest", "b_C_Head", "pb_R_Hair_2", "pb_L_Hair_B1", "pb_R_Hair_B1"];
  const recoilBones = recoilJoints
    .map(name => avatar.getObjectByName(name)).filter(Boolean)
    .map(bone => ({bone, original:bone.quaternion.clone(), rotation:bone.quaternion.clone()}));
  function flinch(progress) {
    // Rotate about the screen normal in each joint's parent space. Apply the
    // new offset to a fresh mixer sample, never to last frame's offset.
    const snap = Math.sin(Math.min(1,progress*3.2)*Math.PI);
    const settle = Math.sin(progress*Math.PI)**2;
    const follow = Math.sin(12.4*progress)*Math.sin(Math.PI*progress);
    const strength = guard ? .29 : weight;
    for(const {bone, original, rotation} of recoilBones){
      original.copy(bone.quaternion);
      const angle = bone.name===recoilJoints[0] ? -.055*snap+.036*settle :
        bone.name===recoilJoints[1] ? -.203*snap+.10*settle : .21*follow;
      bone.parent.getWorldQuaternion(rotation).invert();
      axis.set(0,0,1).applyQuaternion(rotation);
      bone.quaternion.premultiply(rotation.setFromAxisAngle(axis,angle*strength));
    }
    avatar.position.x = strength*(.055*snap-.013*follow+.02*settle);
    avatar.position.y = strength*(.016*snap-.055*settle);
    const punch = Math.min(1,progress*7)*(1-progress**2)**2*strength;
    camera.zoom = 1 + .47*punch;
    camera.position.y = baseY + camera.top*(1-1/camera.zoom)*.79;
    camera.updateProjectionMatrix();
  }

  function play(name, once = false) {
    const next = clips.get(name);
    if (next === current && !once && !paused) return;
    next.reset().setEffectiveWeight(1).setLoop(once ? LoopOnce : LoopRepeat, once ? 1 : Infinity);
    next.setEffectiveTimeScale(name==="Hit" ? 1.34 : 1);
    next.clampWhenFinished = once;
    next.enabled = true;
    next.play();
    if (current && current !== next && !paused) next.crossFadeFrom(current, name==="Hit" ? .05 : once ? .095 : .21, false);
    else if (paused) { mixer.stopAllAction(); next.reset().play(); }
    current = next;
    canvas.dataset.motion = name;
    if(name==="Hit")canvas.dataset.impact=guard?"force":"life";
    else delete canvas.dataset.impact;
  }
  function schedule() {
    if (!raf && !disposed && !lost && !document.hidden && host) raf=requestAnimationFrame(draw);
  }
  function resize() {
    if (!host) return;
    const w=host.clientWidth, h=host.clientHeight;
    if (!w || !h) return;
    const pixel = Math.min(2, Math.max(1.35, devicePixelRatio));
    renderer.setSize(Math.round(w*pixel),Math.round(h*pixel),false);
    // Non-human rigs need room for the ears, wings, gloves and armour.
    const width=mascot ? 1.64 : costume ? .99 : family==="Resc" ? 1.01 : .64;
    const bust=mascot ? 1.61 : costume ? 1.20 : family==="Resc" ? 1.00 : .787;
    const span = view==="full" ? Math.max(crown+.115,(mascot ? 1.79 : .95)*h/w) :
      view==="face" ? (mascot ? Math.max(1.03,1.21*h/w) : costume ? Math.max(.615,.59*h/w) : Math.max(.433,.345*h/w)) :
      view==="bust" ? Math.max(bust,width*h/w) :
      Math.max(.843,bust,crown-eyeY+.686, Math.max(.69,width)*h/w);
    camera.left=-span*w/h/2; camera.right=-camera.left;
    camera.top=span/2; camera.bottom=-camera.top;
    baseY=camera.position.y=view==="full" ? crown*.5 :
      view==="face" ? eyeY+.019 : crown+.043-span/2;
    camera.updateProjectionMatrix();
    schedule();
  }
  function draw(now) {
    raf=0;
    if (lost || disposed || !current || document.hidden) return;
    if (!paused && !queuedHit && current.loop!==LoopOnce && now-last < 1000/32) return schedule();
    const dt=paused ? 0 : Math.min(.12, (now-last)/1000);
    last=now; time+=dt;
    if (queuedHit && now>=queuedHit) {
      queuedHit=0;
      play("Hit",true);
    }
    if (current.loop === LoopOnce && current.time >= current.getClip().duration-.025)
      play(thinking ? "Think" : "Idle");
    mixer.update(dt);
    const name=current.getClip().name;
    const hit=name==="Hit";
    const progress=Math.min(1,current.time/current.getClip().duration);
    if (hit && view==="duel") flinch(progress);
    else if (camera.zoom!==1 || avatar.position.x || avatar.position.y) {
      avatar.position.set(0,0,0);
      camera.zoom=1;camera.position.y=baseY;camera.updateProjectionMatrix();
    }
    const blink = !paused && current.loop !== LoopOnce ? Math.max(0,1-Math.abs(time%4.15-3.8)/.105) : 0;
    for (const {group,name:key,i,values} of morphs) {
      let v = expressions[hit && guard ? "Guard" : name][group][key] || 0;
      if(name==="Idle")v=resting[family]?.[group]?.[key] ?? v;
      if (family==="Shin" && name==="Think" && group==="face") v=key==="Thinking" ? .62 : 0;
      if(family==="Dans" && group==="face"){
        // The PMX combines eyelids and mouth on one target mesh.
        if(key==="Open")v=hit && !guard ? .4 : name==="Attack" ? .38 : 0;
        if(key==="Focus" && name==="Think")v=.29;
        if(key==="Anger" && name==="Attack")v=.77;
      }
      if(family==="Idol" && name==="Play" && group==="face")v=key==="Wink" ? .92 : 0;
      if(family==="Maid" && name==="Attack" && key==="ScarySmile" && group==="mouth")v=.18;
      if(key.startsWith("Dimple")) v=(hit || name==="Attack") ? 0 : 1;
      if(hit && !guard){
        // Tight eyelid squeeze on contact, then a slower, pained reopening.
        const squeeze=1-Math.min(1,Math.max(0,(progress-.35)/.35));
        if(key==="Close")v=.10+.89*squeeze;
        if(group==="face" && key==="Damage")v=.87-.86*squeeze;
        if(group==="mouth" && key==="A")v=.35*squeeze;
      }
      const weight = key==="Close" ? Math.max(v,blink) : v*(1-blink);
      values[i] += (weight-values[i])*(paused || blink ? 1 : 1-Math.exp(-dt*(hit ? 55 : 24)));
    }
    const reach = view==="duel" && (name === "Attack" || name === "Play");
    // Leave room for the outer edge of the held card, even when turned around.
    // Keep the guest's raised card and outstretched glove inside narrow previews.
    const previewReach=view==="bust" && (name==="Play" || ((spiritsGuest || originalRig) && name==="Attack"));
    const amount = previewReach && spiritsGuest ?
      Math.min(1,progress*4,(1-progress)*4) : 0;
    if (amount>0){
      const need = name==="Play" ? .754 : .693;
      const fit = Math.min(1,(2*camera.right)/need);
      camera.zoom=1-(1-fit)*amount;
      camera.position.y=baseY-camera.top*(1/camera.zoom-1)*.84;
      camera.updateProjectionMatrix();
    }
    const shift = spiritsGuest ? amount*(name==="Play" ? -.178 : -.114) : -.125;
    let center = reach ? -.093 : previewReach ? shift*Math.cos(avatar.rotation.y) : 0;
    if (originalRig && cue.hand && (previewReach || reach)) {
      // Fit the actual animated grip as well as the face. Tall rigs have
      // longer forearms, and rotating a preview can put the card on either side.
      cue.hand.getWorldPosition(fingertip);
      const handX=fingertip.x-(name==="Play" ? .052*Math.cos(avatar.rotation.y) : 0);
      const margin=name==="Play" ? .122 : .096;
      const head=mascot ? .59 : costume ? .30 : .21;
      const lo=Math.min(-head,handX-margin), hi=Math.max(head,handX+margin);
      const phase=Math.min(1,progress*5,(1-progress)*5);
      center=(lo+hi)*.5*phase;
      const fit=Math.min(1,2*camera.right/(hi-lo+.04));
      camera.zoom=1-(1-fit)*phase;
      camera.position.y=baseY-camera.top*(1/camera.zoom-1)*.87;
      camera.updateProjectionMatrix();
    }
    camera.position.x += (center-camera.position.x)*(paused ? 1 : 1-Math.exp(-dt*14));
    cue.update(view==="duel" || name==="Play" ? name : "Idle",progress);
    renderer.render(scene,camera);
    if(hit && view==="duel")for(const {bone,original} of recoilBones)bone.quaternion.copy(original);
    canvas.dataset.ready="true";
    if (!paused) schedule();
  }
  function visibility() { last=performance.now();schedule(); }
  const observer=new ResizeObserver(resize);
  document.addEventListener("visibilitychange",visibility);
  canvas.addEventListener("webglcontextlost",e=>{
    e.preventDefault(); lost=true; delete canvas.dataset.ready;
  });
  canvas.addEventListener("webglcontextrestored",()=>{lost=false;resize();});
  const fingertip = new Vector3();
  return {
    grip(bounds) {
      if (!cue.hand || !canvas.dataset.ready || disposed || lost || !canvas.isConnected) return null;
      const rect=canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return null;
      camera.updateMatrixWorld();
      cue.hand.getWorldPosition(fingertip).project(camera);
      const width=.158*rect.height*camera.zoom/(camera.top-camera.bottom);
      return {x:rect.left-bounds.left+(.5+.5*fingertip.x)*rect.width,
        y:rect.top-bounds.top+(.5-.5*fingertip.y)*rect.height, w:width};
    },
    preview(name) {
      if(view==="duel" || !clips.has(name))return;
      thinking=name==="Think";
      guard=false;
      play(name,!["Idle","Think"].includes(name));
      if(paused)current.time=({Attack:.40,Play:.48,Hit:.22})[name] || 0;
      schedule();
    },
    frame(mode) { view=mode; resize(); },
    turn(radians) { avatar.rotation.y=radians; schedule(); },
    bind(node) {
      if (host===node && canvas.parentNode===node) return;
      observer.disconnect(); host=node;host.appendChild(canvas);
      observer.observe(host);resize();
    },
    update(action,focus,reduced,event,waitUntil=0) {
      thinking=focus;
      paused=reduced;
      if (paused || action!=="Hit") queuedHit=0;
      if (paused) play("Idle");
      else if (action && event!==token) {
        if(action==="Hit"){
          guard=event?.targetKind==="force";
          weight=Math.min(1.32,.85+(event?.amount||1)*.14);
          queuedHit=waitUntil>performance.now() ? waitUntil : 0;
        }
        if(!queuedHit)play(action,true);
        else if(!current)play("Idle");
      } else if (!current || (!queuedHit && (current.loop!==LoopOnce || !action))) play(thinking ? "Think" : "Idle");
      token=event;
      schedule();
    },
    dispose() {
      disposed=true;cancelAnimationFrame(raf);observer.disconnect();
      document.removeEventListener("visibilitychange",visibility);
      mixer.stopAllAction();mixer.uncacheRoot(avatar);
      for (const item of resources) {item.dispose();item.image?.close?.();}
      canvas.remove(); renderer.dispose();renderer.forceContextLoss();
    }
  };
}
