/* RaceDesk Engineer – forgatható 3D-s autó a sérülésekhez.
   Csak akkor rajzol, amikor forgatják vagy változik a sérülés, így versenyzés közben nem terheli a videokártyát. */
import {WebGLRenderer,Scene,PerspectiveCamera,DirectionalLight,PMREMGenerator,Color,Vector3,Mesh,CircleGeometry,MeshBasicMaterial,
  CanvasTexture,ACESFilmicToneMapping,SRGBColorSpace,Box3} from 'three';
import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js';
import {RoomEnvironment} from 'three/examples/jsm/environments/RoomEnvironment.js';

// a 8 karosszériazóna közepe és sugara a modellen (x: bal +, z: elöl +), a játék sorrendjében
const ZONA=[[0,4.7,1.5],[1.75,3.9,1.5],[2.05,.1,2],[1.75,-3.9,1.5],[0,-4.8,1.5],[-1.75,-3.9,1.5],[-2.05,.1,2],[-1.75,3.9,1.5]];
const ALAP={yaw:.62,pitch:.42,tav:15.5};

export async function indit(doboz,url,elveszett){
  const vaszon=document.createElement('canvas'); vaszon.className='auto3d';
  const r=new WebGLRenderer({canvas:vaszon,antialias:true,alpha:true,powerPreference:'low-power'});
  r.toneMapping=ACESFilmicToneMapping; r.outputColorSpace=SRGBColorSpace; r.toneMappingExposure=1.05;
  const sz=new Scene(), kam=new PerspectiveCamera(26,1.6,.5,80), pm=new PMREMGenerator(r);
  sz.environment=pm.fromScene(new RoomEnvironment(),.04).texture; pm.dispose(); sz.environmentIntensity=.75;
  const nap=new DirectionalLight(0xffffff,1.6); nap.position.set(4,9,5); sz.add(nap);
  const gltf=await new GLTFLoader().loadAsync(url), auto=gltf.scene, resz={};
  const u={rdZ:{value:ZONA.map(z=>new Vector3(...z))},rdD:{value:new Float32Array(8)}};
  const festes=m=>{ if(m.userData.rd) return; m.userData.rd=true;
    if(/car_paint/i.test(m.name)){ m.color=new Color(0x7f8b97); m.metalness=.35; m.roughness=.42; }
    m.onBeforeCompile=s=>{ Object.assign(s.uniforms,u);
      s.vertexShader='varying vec3 rdP;\n'+s.vertexShader.replace('#include <project_vertex>','#include <project_vertex>\nrdP=(modelMatrix*vec4(transformed,1.)).xyz;');
      s.fragmentShader='varying vec3 rdP;uniform vec3 rdZ[8];uniform float rdD[8];\n'+s.fragmentShader.replace('#include <opaque_fragment>',
        `for(int i=0;i<8;i++){ if(rdD[i]>0.){ float t=1.-smoothstep(.45,1.,length((rdP.xz-rdZ[i].xy)*vec2(abs(rdZ[i].x)>1.9?2.2:abs(rdZ[i].x)>1.?1.25:.75,1.))/rdZ[i].z);
          vec3 c=rdD[i]>1.5?vec3(1.,.07,.07):vec3(1.,.36,.05); outgoingLight=mix(outgoingLight,c*(.35+.9*dot(outgoingLight,vec3(.33))),t*.85); } }
        #include <opaque_fragment>`); }; };
  auto.traverse(o=>{ if(/^(kerek\d|hatul|szarny|elol|kasztni|motorhaz|ajto_.)$/.test(o.name)) resz[o.name]=o;
    if(o.isMesh) (Array.isArray(o.material)?o.material:[o.material]).forEach(festes); });
  // árnyék az autó alatt: egy elmosott folt, nincs valódi árnyékszámítás
  const f=document.createElement('canvas'); f.width=f.height=128; const g=f.getContext('2d'), gr=g.createRadialGradient(64,64,10,64,64,64);
  gr.addColorStop(0,'rgba(0,0,0,.75)'); gr.addColorStop(.6,'rgba(0,0,0,.4)'); gr.addColorStop(1,'rgba(0,0,0,0)'); g.fillStyle=gr; g.fillRect(0,0,128,128);
  const arny=new Mesh(new CircleGeometry(1,40),new MeshBasicMaterial({map:new CanvasTexture(f),transparent:true,depthWrite:false}));
  arny.rotation.x=-Math.PI/2; arny.scale.set(3,6.4,1); arny.position.y=-.01; sz.add(arny,auto);
  // a defektes kerék külön anyagot kap, hogy csak az az egy színeződjön
  for(let i=0;i<4;i++) resz['kerek'+i]?.traverse(o=>{ if(o.isMesh){ o.material=o.material.clone(); o.material.userData={}; festes(o.material); } });

  const n={...ALAP}; let ker=0, elt=false;
  const rajz=()=>{ ker=0; if(elt||!vaszon.clientWidth) return; const w=vaszon.clientWidth,h=vaszon.clientHeight,p=Math.min(2,window.devicePixelRatio||1);
    r.setPixelRatio(p); r.setSize(w,h,false); kam.aspect=w/h; const c=Math.cos(n.pitch);
    kam.position.set(Math.sin(n.yaw)*c*n.tav,1.1+Math.sin(n.pitch)*n.tav,Math.cos(n.yaw)*c*n.tav); kam.lookAt(0,1.05,0); kam.updateProjectionMatrix(); r.render(sz,kam); };
  const kerj=()=>{ if(!ker) ker=requestAnimationFrame(rajz); };
  const ujj=new Map(); let koz=0;
  const tavol=()=>{ const [a,b]=[...ujj.values()]; return Math.max(10,Math.hypot(a[0]-b[0],a[1]-b[1])); };
  const zoom=v=>{ n.tav=Math.max(6,Math.min(20,v)); kerj(); };
  vaszon.addEventListener('pointerdown',e=>{ ujj.set(e.pointerId,[e.clientX,e.clientY]); try{vaszon.setPointerCapture(e.pointerId)}catch(x){} if(ujj.size===2) koz=tavol(); });
  vaszon.addEventListener('pointermove',e=>{ const q=ujj.get(e.pointerId); if(!q) return; const dx=e.clientX-q[0],dy=e.clientY-q[1]; ujj.set(e.pointerId,[e.clientX,e.clientY]);
    if(ujj.size===2){ const d=tavol(); zoom(n.tav*koz/d); koz=d; }
    else { n.yaw-=dx*.011; n.pitch=Math.max(.03,Math.min(1.5,n.pitch+dy*.009)); kerj(); } });
  for(const t of ['pointerup','pointercancel']) vaszon.addEventListener(t,e=>ujj.delete(e.pointerId));
  vaszon.addEventListener('wheel',e=>{ e.preventDefault(); zoom(n.tav*(e.deltaY<0?.9:1.1)); },{passive:false});
  vaszon.addEventListener('dblclick',()=>{ Object.assign(n,ALAP); kerj(); });
  vaszon.addEventListener('webglcontextlost',()=>{ elt=true; elveszett?.(); });
  if(window.ResizeObserver) new ResizeObserver(kerj).observe(vaszon);
  doboz.replaceChildren(vaszon); let volt='';
  const nezet=(yaw,pitch)=>{ n.yaw=yaw; n.pitch=pitch; n.tav=ALAP.tav; kerj(); };
  kerj();
  return {vaszon,resz,n,kerj,nezet,rajzok:()=>r.info.render.frame,
    // dent: 8 zóna 0/1/2, kerek: [{flat,detached}], szarny: igaz, ha letört
    allit(dent,kerek,szarny){ const k=JSON.stringify([dent,kerek.map(w=>[!!w.flat,!!w.detached]),!!szarny]); if(k===volt) return; volt=k;
      for(let i=0;i<8;i++) u.rdD.value[i]=dent[i]||0;
      if(resz.szarny) resz.szarny.visible=!szarny;
      for(let i=0;i<4;i++){ const w=kerek[i]||{}, o=resz['kerek'+i]; if(!o) continue; o.visible=!w.detached;
        o.traverse(m=>{ if(m.isMesh){ m.material.emissive?.set(w.flat?0xff5a10:0); m.material.emissiveIntensity=.8; } }); }
      kerj(); } };
}
