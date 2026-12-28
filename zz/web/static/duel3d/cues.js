import { Mesh, PlaneGeometry, ShaderMaterial, AdditiveBlending, Color,
  Texture, MeshBasicMaterial, SRGBColorSpace } from "./three-gltf.js";

// The public sleeve is the only card image a character ever needs.
export const sleeve = new Image();
sleeve.src = "/assets/card_back";

export function makeCue(scene, avatar, friendly, resources, preview, previewFace) {
  const hand = avatar.getObjectByName("h_R_Index_2") || avatar.getObjectByName("cf_j_index02_R");
  const geometry = new PlaneGeometry(1, 1);
  const material = new ShaderMaterial({
    transparent: true, depthWrite: false, depthTest: false, blending: AdditiveBlending,
    uniforms: { life:{value:0}, tint:{value:new Color()} },
    vertexShader: `
      varying vec2 st;
      void main(){
        st=uv-.5;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader: `
      varying vec2 st;
      uniform float life;
      uniform vec3 tint;
      float line(float d, float w){return 1.-smoothstep(0.,w,abs(d));}
      void main(){
        float fade=smoothstep(.0,.19,life)*(1.-smoothstep(.64,1.,life));
        vec2 uv=st;
        float angle=atan(uv.y,uv.x);
        float d=length(uv);
        float rad=.035+.37*life;
        float rays=pow(max(cos(11.*angle+1.8),0.),14.);
        float intensity=.86*line(d-rad,.016)+.32*line(d-rad+.03,.006);
        intensity+=rays*line(d-rad-.012,.12)+.54*line(d,.14);
        intensity+=line(uv.y-.32*uv.x,.014)*(1.-smoothstep(.04,.5,d));
        float alpha=fade*intensity*(1.-smoothstep(.41,.49,d));
        gl_FragColor=vec4(tint+vec3(.19*intensity),alpha);
        #include <colorspace_fragment>
      }`,
  });
  resources.add(material);resources.add(geometry);
  const cue = new Mesh(geometry,material);
  cue.renderOrder = 100;
  scene.add(cue);
  // In a duel the board renderer carries one two-sided card from grip to slot.
  // In the dressing room there is no board, so render the sleeve at the joint.
  let card,face;
  if(preview && hand){
    const map=new Texture(sleeve);
    map.colorSpace=SRGBColorSpace;
    const stock=new MeshBasicMaterial({map,transparent:true});
    resources.add(map);
    resources.add(stock);
    card=new Mesh(geometry,stock);
    if(previewFace){
      const sample=new Image();
      sample.src=previewFace;
      const art=new Texture(sample);
      art.colorSpace=SRGBColorSpace;
      face=new Mesh(geometry,new MeshBasicMaterial({map:art,transparent:true}));
      resources.add(art);
      resources.add(face.material);
      face.rotation.y=Math.PI;
      card.add(face);
    }
    card.visible=false;
    scene.add(card);
  }
  function update(name,t) {
    const phase=(t-.21)/.62;
    if(card){
      card.visible=name==="Play" && t>.13 && t<.82 && sleeve.naturalWidth>0;
      if(card.visible){
        if(!card.material.map.version)card.material.map.needsUpdate=true;
        if(face){
          const art=face.material.map;
          face.visible=art.image.naturalWidth>0;
          if(face.visible && !art.version)art.needsUpdate=true;
        }
        const w=.125*Math.min(1,(t-.13)*8,(.82-t)*6);
        hand.getWorldPosition(card.position);
        card.position.x-=w*.40*Math.cos(avatar.rotation.y);
        card.position.y+=w*.69;
        card.position.z+=.009+w*.40*Math.sin(avatar.rotation.y);
        card.rotation.set(.05,avatar.rotation.y+.12,.18);
        card.scale.set(w,w*1.41,1);
      }
    }
    cue.visible=!!hand && name==="Attack" && phase>0 && phase<1;
    if(!cue.visible)return;
    hand.getWorldPosition(cue.position);
    cue.scale.setScalar(.31);
    material.uniforms.life.value=phase;
    material.uniforms.tint.value.set(friendly ? 0x4edcff : 0xb265ff);
  }
  return {hand,update};
}
