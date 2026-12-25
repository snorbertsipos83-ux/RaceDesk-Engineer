import {NodeIO,PropertyType} from '@gltf-transform/core';
import {ALL_EXTENSIONS} from '@gltf-transform/extensions';
import {dedup,prune,weld,flatten,join,quantize,textureCompress,simplify,unweld} from '@gltf-transform/functions';
import sharp from 'sharp';
const io=new NodeIO().registerExtensions(ALL_EXTENSIONS);
const doc=await io.read(process.argv[2]);
const root=doc.getRoot(), buf=root.listBuffers()[0];
// world-space scale like the measured pieces
const out={}; const scene=root.listScenes()[0]; const M=[];
const mul=(m,p)=>[m[0]*p[0]+m[4]*p[1]+m[8]*p[2]+m[12],m[1]*p[0]+m[5]*p[1]+m[9]*p[2]+m[13],m[2]*p[0]+m[6]*p[1]+m[10]*p[2]+m[14]].map(v=>v*200);
for(const node of root.listNodes()){ const mesh=node.getMesh(); if(!mesh) continue; const name=node.getName(), m=node.getWorldMatrix();
 for(const pr of mesh.listPrimitives()){
  const P=pr.getAttribute('POSITION'), idx=pr.getIndices().getArray(), n=P.getCount(), W=[]; for(let i=0;i<n;i++) W.push(mul(m,P.getElement(i,[])));
  const bb=W.reduce((b,p)=>[b[0].map((v,k)=>Math.min(v,p[k])),b[1].map((v,k)=>Math.max(v,p[k]))],[[9,9,9],[-9,-9,-9]]);
  // components welded by position
  let part;
  const set=(tri,part)=>{ (out[part]??=[]).push({pr,W,m,tri,name}); };
  if(/RearKit/.test(name)){
   const key=new Map(), id=W.map(p=>{const k=p.map(v=>Math.round(v*2000)).join();if(!key.has(k))key.set(k,key.size);return key.get(k)}), par=[...Array(key.size).keys()];
   const f=x=>{while(par[x]!==x){par[x]=par[par[x]];x=par[x]}return x}; for(let i=0;i<idx.length;i+=3){par[f(id[idx[i]])]=f(id[idx[i+1]]);par[f(id[idx[i+1]])]=f(id[idx[i+2]])}
   const box={}; for(let i=0;i<n;i++){const r=f(id[i]),b=box[r]??=[9,9,9,-9,-9,-9];for(let k=0;k<3;k++){b[k]=Math.min(b[k],W[i][k]);b[k+3]=Math.max(b[k+3],W[i][k])}}
   const wing=[],body=[]; for(let i=0;i<idx.length;i+=3){const b=box[f(id[idx[i]])];(b[1]>1.7&&b[5]<-3.6?wing:body).push(idx[i],idx[i+1],idx[i+2])}
   if(wing.length)set(wing,'szarny'); if(body.length)set(body,'hatul');
  } else {
   const cx=(bb[0][0]+bb[1][0])/2, cz=(bb[0][2]+bb[1][2])/2;
   part=/wheel|tire|TireBMW/i.test(name)&&Math.abs(cx)>1?`kerek${cz>0?(cx>0?0:1):(cx>0?2:3)}`:/Door_L/.test(name)?'ajto_b':/Door_R/.test(name)?'ajto_j':/FrontKit/.test(name)?'elol':/Hood|Bonnet/i.test(name)?'motorhaz':'kasztni';
   set([...idx],part); M.push([name.slice(0,60),part,bb.map(q=>q.map(v=>+v.toFixed(1)))]);
  } } }
if(process.argv[4]){ const seen=new Set(); for(const x of M){const k=x[0].replace(/\d+/g,'#').slice(0,24)+x[1]; if(!seen.has(k)){seen.add(k);console.log(JSON.stringify(x))}} }
// rebuild
for(const node of root.listNodes()) node.dispose(); 
for(const [part,L] of Object.entries(out)){ const mesh=doc.createMesh(part), node=doc.createNode(part).setMesh(mesh); scene.addChild(node); const by=new Map();
 for(const e of L){const mt=e.pr.getMaterial(); if(!by.has(mt))by.set(mt,[]); by.get(mt).push(e);} let T=0;
 for(const [mt,es] of by){ const pos=[],nor=[],uv0=[],uv1=[],ind=[]; let base=0; const u1=es.some(e=>e.pr.getAttribute('TEXCOORD_1'));
  for(const e of es){ const N=e.pr.getAttribute('NORMAL'),U=e.pr.getAttribute('TEXCOORD_0'),V=e.pr.getAttribute('TEXCOORD_1'); const map=new Map();
   for(const i of e.tri){ if(!map.has(i)){ map.set(i,base++); pos.push(...e.W[i]); const q=N.getElement(i,[]),m=e.m; const r=[m[0]*q[0]+m[4]*q[1]+m[8]*q[2],m[1]*q[0]+m[5]*q[1]+m[9]*q[2],m[2]*q[0]+m[6]*q[1]+m[10]*q[2]],l=Math.hypot(...r)||1; nor.push(...r.map(v=>v/l)); uv0.push(...(U?U.getElement(i,[]):[0,0])); if(u1)uv1.push(...(V?V.getElement(i,[]):[0,0])); } ind.push(map.get(i)); } }
  const A=(a,t)=>doc.createAccessor().setType(t).setArray(a).setBuffer(buf);
  const pr=doc.createPrimitive().setMaterial(mt).setAttribute('POSITION',A(new Float32Array(pos),'VEC3')).setAttribute('NORMAL',A(new Float32Array(nor),'VEC3')).setAttribute('TEXCOORD_0',A(new Float32Array(uv0),'VEC2')).setIndices(A(base<65535?new Uint16Array(ind):new Uint32Array(ind),'SCALAR')); if(u1)pr.setAttribute('TEXCOORD_1',A(new Float32Array(uv1),'VEC2')); mesh.addPrimitive(pr); T+=ind.length/3; }
 console.log(part,T,by.size); }
await doc.transform(dedup(),prune(),weld(),quantize({quantizePosition:14,quantizeNormal:10,quantizeTexcoord:12}),textureCompress({encoder:sharp,targetFormat:'webp',quality:82,resize:[1024,1024]}),prune());
root.getAsset().extras={...root.getAsset().extras,valtozas:'RaceDesk Engineer: parts regrouped, rear wing separated, geometry quantized, textures recompressed'};
await io.write(process.argv[3],doc);
