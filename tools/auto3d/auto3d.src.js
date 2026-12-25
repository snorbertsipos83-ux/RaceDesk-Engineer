/* RaceDesk Engineer – forgatható, rácsos 3D-s autó a sérülésekhez. Saját terv: a formát ez a fájl számolja ki, nincs külső modellfájl.
   Csak akkor rajzol, amikor forgatják vagy változik a sérülés, így versenyzés közben nem terheli a videokártyát.
   Méter; x: bal +, y: fel, z: elöl +. */
import {WebGLRenderer,Scene,PerspectiveCamera,OrthographicCamera,Vector2,Vector3,Mesh,Group,BufferGeometry,Float32BufferAttribute,ShaderMaterial,LineBasicMaterial,
  LineSegments,EdgesGeometry,BoxGeometry,CylinderGeometry,LatheGeometry,SphereGeometry,ExtrudeGeometry,Shape,CircleGeometry,MeshBasicMaterial,CanvasTexture,Raycaster,Color,DoubleSide} from 'three';

// ---- a 8 karosszériazóna határai: az ajtó- és sárvédőillesztéseknél ----
// 0 elöl, 1 bal elöl, 2 bal oldal, 3 bal hátul, 4 hátul, 5 jobb hátul, 6 jobb oldal, 7 jobb elöl; -1: tető és középrész, erről a játék nem ad adatot
export const HATAR={elol:1.0,hatul:-.98,sarok:.56,oldal:.62};
export function zona(x,z){ const a=Math.abs(x),H=HATAR;
  if(z>H.elol) return a<H.sarok?0:x>0?1:7; if(z<H.hatul) return a<H.sarok?4:x>0?3:5; return a<H.oldal?-1:x>0?2:6; }
const ALAP={yaw:.65,pitch:.42,tav:8.7}, KOZ=.55;
const ALAPSZIN=0x1fdccf, SARGA=0xff8a1f, PIROS=0xff2f2f;

// ---- forma ----
const gorbe=(K,z)=>{ if(z<=K[0][0]) return K[0][1]; const n=K.length; if(z>=K[n-1][0]) return K[n-1][1]; let i=0; while(z>K[i+1][0]) i++;
  const d=j=>(K[j+1][1]-K[j][1])/(K[j+1][0]-K[j][0]), m=j=>{ if(j===0) return d(0); if(j===n-1) return d(n-2); const a=d(j-1),b=d(j); return a*b<=0?0:2*a*b/(a+b); };
  const h=K[i+1][0]-K[i][0],t=(z-K[i][0])/h; return (2*t**3-3*t*t+1)*K[i][1]+(t**3-2*t*t+t)*h*m(i)+(-2*t**3+3*t*t)*K[i+1][1]+(t**3-t*t)*h*m(i+1); };
const G=(x,s)=>Math.exp(-x*x/(2*s*s));
const P={z0:-2.3,z1:2.34,zf:1.4,zr:-1.38,wr:.345,ar:.395,n:z=>4.6-1.2*G(z-2.3,.25),
  w:[[-2.3,.86],[-2.15,.95],[-1.4,1.0],[-.7,.955],[0,.94],[.7,.955],[1.4,1.0],[1.95,.95],[2.2,.84],[2.34,.66]],
  h:[[-2.3,.86],[-2.1,.93],[-1.5,.94],[-.6,.9],[.6,.86],[1.2,.8],[1.8,.7],[2.15,.59],[2.34,.46]], b:[[-2.3,.36],[-2,.2],[-1.6,.11],[2,.1],[2.34,.13]],
  k:[[-2.0,.86],[-1.5,1.0],[-.8,1.17],[-.2,1.225],[.2,1.2],[.6,1.03],[1.0,.8]], kw:[[-2,.5],[-1.4,.66],[-.5,.74],[.2,.75],[1,.72]]};
const sor=(a,b,n)=>[...Array(n+1)].map((_,i)=>a+(b-a)*i/n);
const sup=(a,n)=>[Math.pow(Math.max(0,Math.cos(a)),2/n),Math.pow(Math.max(0,Math.sin(a)),2/n)];
function burok(zs,met,M){ const p=[],I=[],R=2*M+1; zs.forEach(z=>{ for(let j=0;j<R;j++){ const th=j/M*Math.PI/2,s=j<=M?1:-1,[x,y]=met(z,j<=M?th:Math.PI-th); p.push(s*x,y,z); } });
  for(let i=0;i<zs.length-1;i++) for(let j=0;j<R-1;j++){ const a=i*R+j,b=a+1,c=a+R,d=c+1; I.push(a,b,c,b,d,c); }
  for(const e of [0,zs.length-1]){ let y=0; for(let j=0;j<R;j++) y+=p[(e*R+j)*3+1]; const c=p.length/3; p.push(0,y/R,p[e*R*3+2]); const b0=p.length/3;
    for(let j=0;j<R;j++) p.push(p[(e*R+j)*3],p[(e*R+j)*3+1],p[(e*R+j)*3+2]); for(let j=0;j<R-1;j++) e?I.push(c,b0+j,b0+j+1):I.push(c,b0+j+1,b0+j); }
  const g=new BufferGeometry(); g.setAttribute('position',new Float32BufferAttribute(p,3)); g.setIndex(I); g.computeVertexNormals(); return g; }
function kasztni(){ const zs=sor(P.z0,P.z1,150); for(const zw of [P.zf,P.zr]) for(const s of [-1,1]) for(const e of [.0005,.004,.012,.03]) zs.push(zw+s*(P.ar-e)); zs.sort((a,b)=>a-b);
  return burok(zs,(z,a)=>{ const w=gorbe(P.w,z),H=gorbe(P.h,z); let yb=gorbe(P.b,z); for(const zw of [P.zf,P.zr]){ const d=Math.abs(z-zw); if(d<P.ar) yb=Math.max(yb,P.wr+Math.sqrt(P.ar*P.ar-d*d)); }
    const [c,s]=sup(a,P.n(z)); let x=w*c,y=yb+(H-yb)*s; const u=x/w,t=Math.pow(s,6);
    y+=t*(.085*G(z-P.zf,.3)+.06*G(z-P.zr,.345))*G(u-.8,.14)+t*.02*G(z-1.2,.5)*G(u,.35); x-=.055*G(z+.05,.55)*G(y-.42,.13)*Math.pow(c,.2); return [x,y]; },40); }
const kabin=()=>burok(sor(P.k[0][0],P.k[P.k.length-1][0],80),(z,a)=>{ const [c,s]=sup(a,2.7),h=gorbe(P.k,z),b=gorbe(P.h,z)-.12; return [gorbe(P.kw,z)*c,b+(h-b)*s]; },28);

// ---- anyagok ----
const VS='varying vec3 n,v,q;void main(){vec4 w=modelMatrix*vec4(position,1.);q=w.xyz;vec4 p=viewMatrix*w;n=normalMatrix*normal;v=-p.xyz;gl_Position=projectionMatrix*p;}';
const f2=x=>`(${x.toFixed(3)})`;
const burkolat=(u,kab)=>new ShaderMaterial({uniforms:u,vertexShader:VS,side:DoubleSide,transparent:true,fragmentShader:`varying vec3 n,v,q;uniform float rdD[8];uniform float rdV;
  float vonal(float d,float t){float w=fwidth(d);return 1.-smoothstep(t,t+w*1.4,abs(d));}
  float doboz(vec2 p,vec2 c,vec2 h,float r){vec2 d=abs(p-c)-h+r;return length(max(d,0.))+min(max(d.x,d.y),0.)-r;}
  void main(){ float A=abs(q.x),f=pow(1.-abs(dot(normalize(n),normalize(v))),1.7);
    vec3 g=abs(fract(q*8.)-.5)/fwidth(q*8.); float racs=1.-min(min(g.x,min(g.y,g.z)),1.); vec3 alap=vec3(.12,.86,.81); float fel=0.,z=-1.; vec3 szin=alap;
    ${kab?`vec2 s=vec2(q.z,q.y); // ablakok
    float ab=max(doboz(vec2(q.z+.55*(q.y-1.),q.y),vec2(-.18,1.02),vec2(.62,.115),.07),.5-A); float elso=max(max(.33-q.z,A-.60+.12*(q.z-.3)),q.y-1.19);
    fel=max(vonal(ab,.004),vonal(elso,.004)*step(.2,q.z)); racs*=step(0.,min(ab,elso));`
    :`float kz=q.z>${f2(HATAR.elol)}?1.:q.z<${f2(HATAR.hatul)}?-1.:0., hx=kz==0.?${f2(HATAR.oldal)}:${f2(HATAR.sarok)};
    if(kz>.5) z=A<hx?0.:q.x>0.?1.:7.; else if(kz<-.5) z=A<hx?4.:q.x>0.?3.:5.; else z=A<hx?-1.:q.x>0.?2.:6.;
    float hat=max(max(vonal(q.z-${f2(HATAR.elol)},.007),vonal(q.z-${f2(HATAR.hatul)},.007)),kz==0.?0.:vonal(A-hx,.007));
    float oldal=step(.7,A); fel=max(hat,.7*oldal*vonal(doboz(vec2(q.z,q.y),vec2(-.05,.62),vec2(.55,.3),.09),.003));
    fel=max(fel,.8*step(.42,q.y)*step(1.6,q.z)*vonal(doboz(vec2(A-.62,q.z-2.03+.62*(A-.62)),vec2(0.),vec2(.17,.075),.05),.004));
    fel=max(fel,.8*step(q.z,-2.16)*vonal(doboz(vec2(A,q.y),vec2(0.,.73),vec2(.84,.055),.03),.004));`}
    float d=0.; for(int i=0;i<8;i++) if(abs(float(i)-z)<.5) d=rdD[i];
    float va=(z>-.5&&abs(rdV-z)<.5)?1.:0.;
    if(d>.5) szin=d>1.5?vec3(1.,.16,.16):vec3(1.,.55,.12);
    float er=clamp(f*.7+racs*.26,0.,1.); vec3 c=mix(szin*(d>.5?.42:.09)+vec3(0.,.02,.035),szin,er); c=mix(c,d>.5?vec3(1.,.93,.85):vec3(.75,1.,.97),fel*.8); c+=va*vec3(.16,.2,.2);
    gl_FragColor=vec4(c,clamp((d>.5?.86:.6)+er*.35+fel*.4+va*.1,0.,1.)); }`});
const elemAnyag=()=>new ShaderMaterial({uniforms:{k:{value:new Color(ALAPSZIN)},jel:{value:0}},vertexShader:VS,side:DoubleSide,
  fragmentShader:'varying vec3 n,v,q;uniform vec3 k;uniform float jel;void main(){float f=pow(1.-abs(dot(normalize(n),normalize(v))),1.5);gl_FragColor=vec4(mix(k*(.13+.4*jel)+vec3(0.,.012,.02),k,f*.75),1.);}'});

// egy külön jelölhető elem: tömör rész + élvonalak, saját színnel. all: 0 ép, 1 sérült, 2 súlyos, 3 hiányzik (csak piros körvonal marad)
class Elem{ constructor(nev,sz){ this.nev=nev; this.g=new Group(); this.g.name=nev; this.m=elemAnyag(); this.v=new LineBasicMaterial({color:ALAPSZIN,transparent:true,opacity:.7}); this.testek=[]; this.all=0; sz.add(this.g); }
  add(geo,x=0,y=0,z=0,r=[0,0,0],hova=this.g){ const t=new Mesh(geo,this.m); t.position.set(x,y,z); t.rotation.set(...r); t.userData.elem=this.nev; t.add(new LineSegments(new EdgesGeometry(geo,28),this.v)); hova.add(t); this.testek.push(t); return t; }
  allit(a){ this.all=a; const c=a>=2?PIROS:a===1?SARGA:ALAPSZIN; this.m.uniforms.k.value.set(c); this.m.uniforms.jel.value=a?1:0; this.v.color.set(c); this.v.opacity=a===3?.5:a?1:.7; this.m.visible=a!==3; } }
const lap=(pts,t)=>new ExtrudeGeometry(new Shape(pts.map(p=>new Vector2(...p))),{depth:t,bevelEnabled:false});
const rud=(e,a,b,r)=>{ const A=new Vector3(...a),B=new Vector3(...b),d=B.clone().sub(A),t=e.add(new CylinderGeometry(r,r,d.length(),10)); t.position.copy(A).add(B).multiplyScalar(.5); t.quaternion.setFromUnitVectors(new Vector3(0,1,0),d.normalize()); return t; };

function epit(sz,u){ const E={}, uj=n=>E[n]=new Elem(n,sz), auto=new Group(); sz.add(auto);
  // karosszéria: előbb csak mélység (a hátoldal ne látsszon át), aztán a félig átlátszó burkolat; alatta átderengenek a gépészeti elemek
  const ures=new MeshBasicMaterial({colorWrite:false,side:DoubleSide,transparent:true}), b=burkolat(u,false), kb=burkolat(u,true), test=[];
  const kul=(g,m,x=0,y=0,z=0,r=[0,0,0])=>{ for(const [a,o] of [[ures,1],[m,2]]){ const t=new Mesh(g,a); t.position.set(x,y,z); t.rotation.set(...r); t.renderOrder=o; auto.add(t); if(o===2){ t.userData.zona=m===b; test.push(t); } } };
  kul(kasztni(),b); kul(kabin(),kb);
  const sp=lap([[-.93,1.75],[-.95,2.2],[-.7,2.44],[0,2.5],[.7,2.44],[.95,2.2],[.93,1.75]],.022); kul(sp,b,0,.1,0,[Math.PI/2,0,0]);
  for(const s of [-1,1]){ kul(new BoxGeometry(.05,.05,1.75),b,s*.95,.115,0); kul(new BoxGeometry(.02,.13,.34),b,s*.965,.19,2.02,[0,s*.12,0]);
    const tk=new SphereGeometry(.09,16,10); tk.scale(1.15,.68,.75); kul(tk,kb,s*.95,.98,.55); kul(new BoxGeometry(.2,.018,.05),kb,s*.82,.945,.55,[0,0,s*.2]); }
  for(const x of [-.6,-.36,-.12,.12,.36,.6]) kul(new BoxGeometry(.014,.19,.5),b,x,.2,-2.16,[-.16,0,0]); kul(new BoxGeometry(1.5,.02,.55),b,0,.2,-2.12,[.3,0,0]);
  // hátsó szárny
  const W=uj('szarny'),ch=.34,w=1.84,p=[]; for(let i=0;i<=14;i++){ const t=i/14; p.push([-t*ch,.035*Math.sin(Math.PI*Math.pow(t,.6))+.04*t*t]); } for(let i=13;i>0;i--){ const t=i/14; p.push([-t*ch,-.03*Math.sin(Math.PI*Math.pow(t,.7))+.04*t*t]); }
  W.g.position.set(0,1.3,-2.2); const sg=lap(p,w); sg.rotateY(-Math.PI/2); W.add(sg,w/2,0,ch/2-.02);
  for(const s of [-1,1]){ const v=lap([[-.27,-.13],[-.3,.1],[.12,.1],[.22,.02],[.2,-.13]],.012); v.rotateY(-Math.PI/2); W.add(v,s*w/2+.006); const t=lap([[0,.05],[.16,.07],[.34,-.02],[.42,-.42],[.3,-.42],[.24,-.1],[.12,0]],.014); t.rotateY(-Math.PI/2); W.add(t,s*.42,0,-.05); }
  // kerekek, fékek és futómű sarkonként, a játék sorrendjében: bal első, jobb első, bal hátsó, jobb hátsó
  for(let i=0;i<4;i++){ const s=i%2?-1:1,z=i<2?P.zf:P.zr,sze=i<2?.3:.32,r=P.wr,x=s*(gorbe(P.w,z)-.175), K=uj('kerek'+i); K.g.position.set(x,r,z); K.g.rotation.z=-s*Math.PI/2;
    K.add(new LatheGeometry([[r*.66,-sze/2],[r*.93,-sze/2],[r,-sze*.38],[r,sze*.38],[r*.93,sze/2],[r*.66,sze/2],[r*.66,-sze/2]].map(q=>new Vector2(...q)),40));
    for(let j=0;j<7;j++){ const k=new Group(); k.rotation.y=j/7*Math.PI*2; K.g.add(k); for(const o of [-1,1]) K.add(new BoxGeometry(r*.61,.022,r*.07),r*.35,sze*.42,o*r*.055,[0,o*.09,.05],k); }
    K.add(new CylinderGeometry(r*.13,r*.16,.06,20),0,sze*.45,0);
    const F=uj('futomu'+i), be=s*.34, ki=x-s*.13; for(const [y0,y1] of [[.24,.24],[.47,.45]]) for(const dz of [-.2,.2]) rud(F,[be,y0,z+dz],[ki,y1,z],.016);
    rud(F,[ki,.25,z],[ki,.46,z],.03); rud(F,[s*.52,.27,z+.05],[s*.42,.72,z+.02],.03); F.add(new CylinderGeometry(.055,.055,.24,14),s*.455,.56,z+.027,[0,0,s*.22]); 
    F.add(new CylinderGeometry(r*.52,r*.52,.03,28),x-s*.03,r,z,[0,0,Math.PI/2]); }
  const M=uj('motor'); M.add(new BoxGeometry(.42,.3,.62),0,.42,1.22); for(const s of [-1,1]) M.add(new BoxGeometry(.13,.12,.58),s*.15,.62,1.22,[0,0,-s*.45]); M.add(new BoxGeometry(.8,.26,.05),0,.36,1.98,[-.25,0,0]);
  return {E,test,auto}; }

export async function indit(doboz,elveszett,valaszt){
  const vaszon=document.createElement('canvas'); vaszon.className='auto3d';
  const r=new WebGLRenderer({canvas:vaszon,antialias:true,alpha:true,powerPreference:'low-power'});
  const sz=new Scene(), kam=new PerspectiveCamera(26,1.6,.3,40), u={rdD:{value:new Float32Array(8)},rdV:{value:-1}}, {E,test,auto}=epit(sz,u);
  // halvány folt az autó alatt, nincs valódi árnyékszámítás
  const f=document.createElement('canvas'); f.width=f.height=128; const g=f.getContext('2d'), gr=g.createRadialGradient(64,64,10,64,64,64);
  gr.addColorStop(0,'rgba(20,160,150,.30)'); gr.addColorStop(1,'rgba(20,160,150,0)'); g.fillStyle=gr; g.fillRect(0,0,128,128);
  const arny=new Mesh(new CircleGeometry(1,40),new MeshBasicMaterial({map:new CanvasTexture(f),transparent:true,depthWrite:false})); arny.rotation.x=-Math.PI/2; arny.scale.set(1.35,2.8,1); arny.renderOrder=-1; sz.add(arny);
  // koppintás: melyik zóna vagy elem van az ujj alatt
  const sugar=new Raycaster(); let kiv=null;
  const mi=(nx,ny)=>{ sugar.setFromCamera(new Vector2(nx,ny),kam); const cel=[...test]; for(const k of ['szarny','kerek0','kerek1','kerek2','kerek3']) cel.push(...E[k].testek);
    const t=sugar.intersectObjects(cel,false)[0]; if(!t) return null; if(t.object.userData.elem) return t.object.userData.elem; const z=t.object.userData.zona?zona(t.point.x,t.point.z):-1; return z<0?'teto':'zona'+z; };
  const kijelol=k=>{ kiv=k; u.rdV.value=k&&k.startsWith('zona')?+k.slice(4):-1; kerj(); valaszt?.(k); };
  const bok=e=>{ const b=vaszon.getBoundingClientRect(), k=mi((e.clientX-b.left)/b.width*2-1,1-(e.clientY-b.top)/b.height*2); kijelol(k===kiv?null:k); };

  const n={...ALAP}; let ker=0, elt=false;
  const rajz=()=>{ ker=0; if(elt||!vaszon.clientWidth) return; const w=vaszon.clientWidth,h=vaszon.clientHeight,p=Math.min(2,window.devicePixelRatio||1);
    r.setPixelRatio(p); r.setSize(w,h,false); kam.aspect=w/h; const c=Math.cos(n.pitch);
    kam.position.set(Math.sin(n.yaw)*c*n.tav,KOZ+Math.sin(n.pitch)*n.tav,Math.cos(n.yaw)*c*n.tav); kam.lookAt(0,KOZ,0); kam.updateProjectionMatrix(); r.render(sz,kam); };
  const kerj=()=>{ if(!ker) ker=requestAnimationFrame(rajz); };
  const ujj=new Map(); let koz=0,mozdult=0;
  const tavol=()=>{ const [a,b]=[...ujj.values()]; return Math.max(10,Math.hypot(a[0]-b[0],a[1]-b[1])); };
  const zoom=v=>{ n.tav=Math.max(3.2,Math.min(11,v)); kerj(); };
  vaszon.addEventListener('pointerdown',e=>{ ujj.set(e.pointerId,[e.clientX,e.clientY]); mozdult=ujj.size>1?99:0; try{vaszon.setPointerCapture(e.pointerId)}catch(x){} if(ujj.size===2) koz=tavol(); });
  vaszon.addEventListener('pointermove',e=>{ const q=ujj.get(e.pointerId); if(!q) return; const dx=e.clientX-q[0],dy=e.clientY-q[1]; ujj.set(e.pointerId,[e.clientX,e.clientY]); mozdult+=Math.abs(dx)+Math.abs(dy);
    if(ujj.size===2){ const d=tavol(); zoom(n.tav*koz/d); koz=d; }
    else { n.yaw-=dx*.011; n.pitch=Math.max(.03,Math.min(1.5,n.pitch+dy*.009)); kerj(); } });
  vaszon.addEventListener('pointerup',e=>{ if(ujj.size===1&&mozdult<8) bok(e); }); // rövid koppintás: melyik részre mutat
  for(const t of ['pointerup','pointercancel']) vaszon.addEventListener(t,e=>ujj.delete(e.pointerId));
  vaszon.addEventListener('wheel',e=>{ e.preventDefault(); zoom(n.tav*(e.deltaY<0?.9:1.1)); },{passive:false});
  vaszon.addEventListener('dblclick',()=>{ Object.assign(n,ALAP); kerj(); });
  vaszon.addEventListener('webglcontextlost',()=>{ elt=true; elveszett?.(); });
  if(window.ResizeObserver) new ResizeObserver(kerj).observe(vaszon);
  doboz.replaceChildren(vaszon); let volt='';
  const nezet=(yaw,pitch)=>{ n.yaw=yaw; n.pitch=pitch; n.tav=ALAP.tav; kerj(); };
  kerj();
  return {vaszon,elemek:E,n,kerj,nezet,mi,kijelol,rajzok:()=>r.info.render.frame,haromszog:()=>r.info.render.triangles,
    // felülnézeti állókép a WebGL nélküli eszközökhöz: 2,2 × 5,1 méter, elöl felül
    allokep(w,h){ const k=new OrthographicCamera(-1.1,1.1,2.55,-2.55,.1,20); k.position.set(0,8,0); k.up.set(0,0,1); k.lookAt(0,0,0); arny.visible=false; r.setPixelRatio(1); r.setSize(w,h,false); r.render(sz,k); arny.visible=true; return vaszon.toDataURL('image/png'); },
    // dent: 8 zóna 0/1/2, kerek: [{flat,detached}], szarny: igaz, ha letört, futomu: 4 érték 0..1, motor: igaz, ha túlmelegszik
    allit(dent,kerek,szarny,futomu,motor){ const F=[0,1,2,3].map(i=>{ const x=Array.isArray(futomu)?+futomu[i]||0:0; return x>=.4?2:x>.02?1:0; });
      const k=JSON.stringify([dent,kerek.map(w=>[!!w.flat,!!w.detached]),!!szarny,F,!!motor]); if(k===volt) return; volt=k;
      for(let i=0;i<8;i++) u.rdD.value[i]=dent[i]||0;
      E.szarny.allit(szarny?3:0); E.motor.allit(motor?2:0); for(let i=0;i<4;i++){ const w=kerek[i]||{}; E['kerek'+i].allit(w.detached?3:w.flat?1:0); E['futomu'+i].allit(F[i]); }
      kerj(); valaszt?.(kiv); } };
}
