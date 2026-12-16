const assert=require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm");
const html=fs.readFileSync(__dirname+"/../pc/web/index.html","utf8");
const code=html.slice(html.indexOf("// Rádió ütemező"),html.indexOf("// Rádió ütemező vége"));
const events=[];
let now=0;
class Audio{
  play(){ this.onplaying(); return Promise.resolve(); }
  pause(){}
}
const ctx=vm.createContext({
  window:{HELYI:true}, document:{getElementById:()=>null}, performance:{now:()=>now},
  AbortController, Audio, URL, setInterval:()=>{}, voiceOn:()=>true, rdVol:80, hangGain:null,
  curLang:"hu", acGet:()=>null, hangZarJelzes:()=>{}, post:(_,e)=>events.push(e),
  fetch:async()=>({ok:true,blob:async()=>new Blob(["test"])}),
  st:{now:100,me:{lapDist:100,speed:180},cars:[{id:2,lapDist:80}],trackLen:5000,
      engineer:{phase:5,yellowSectors:[3]}}
});
const run=s=>vm.runInContext(s,ctx);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const push=(id,kind,priority,fields={})=>run("speakMsg("+JSON.stringify({id,kind,priority,text:String(id),...fields})+");hangKov()");
const has=(id,status)=>events.some(e=>e.id===id&&e.status===status);
(async()=>{
  run(code+"\nTTS_ON=TTS_KULCS=true;radioSt=st;");
  push(1,"lap",3);
  await flush();
  const lap=run("hangMost");
  push(2,"spot",0);
  await flush();
  assert(has(1,"paused")&&has(2,"playing"));
  run("hangMost.onended()");
  assert.equal(run("hangMost"),lap);
  assert(has(1,"resumed"));
  push(3,"traffic",2,{target:2,t:98.9});
  assert(has(3,"expired"));
  push(4,"flag",1,{code:"sector_yellow",sector:3});
  ctx.st.engineer.yellowSectors=[];
  await flush();
  assert(has(4,"obsolete")&&!has(4,"playing"));
  push(5,"traffic",2,{target:2});
  ctx.st.cars[0].lapDist=101;
  await flush();
  assert(has(5,"obsolete"));
  run("hangMost.onended()");
  ctx.st.engineer.busy=true;
  push(6,"coach",4);
  await flush();
  assert(!has(6,"playing"));
  ctx.st.engineer.busy=false;
  run("hangKov()");
  assert(has(6,"playing"));
  run("stopSpeak();TTS_ON=false");
  push(7,"spot",0);
  now=1600;
  run("hangKov()");
  assert(has(7,"expired"));
  run("TTS_ON=true");
  ctx.st.engineer.yellowSectors=[3];
  ctx.st.engineer.mySector=3;
  push(8,"flag",-2,{code:"sector_yellow_here",sector:3,liveFlag:true});
  await flush();
  push(9,"spot",-1,{code:"sp_left"});
  await flush();
  assert(has(8,"playing")&&!has(8,"paused"));
  ctx.st.engineer.safety={hold:true,critical:true,warning:"left_wheels"};
  push(10,"critical",-3,{code:"left_wheels"});
  await flush();
  assert(has(8,"paused")&&has(10,"playing"));
  now+=7000;
  run("hangMost.onended()");
  assert(has(8,"resumed")&&has(9,"expired"));
  push(11,"engineer",3);
  assert(has(11,"obsolete"));
  ctx.st.engineer.yellowSectors=[];
  ctx.st.engineer.safety={};
  run("hangKov()");
  assert(has(8,"obsolete"));
  ctx.st.engineer.position=60;
  push(12,"pos",3,{position:54});
  assert(has(12,"obsolete"));
  ctx.st.me.lap=2;
  push(13,"pb",3,{lap:2});
  await flush();
  push(14,"blue",-1);
  assert(has(14,"obsolete"));
  ctx.st.engineer.yellowSectors=[3];
  push(15,"flag",-2,{code:"sector_yellow",sector:3,liveFlag:true});
  await flush();
  now+=23000;
  run("hangMost.onended()");
  assert(has(13,"resumed"));
  ctx.st.me.lap=3;
  run("hangKov()");
  assert(has(13,"obsolete"));
  run('stopSpeak()');
  ctx.st.engineer.mySector=3;
  ctx.st.engineer.yellowSectors=[3];
  ctx.st.engineer.incident=true;
  ctx.st.cars[0].lapDist=230;
  push(16,'flag',-3,{code:'sector_yellow_here',sector:3,liveFlag:true});
  await flush();
  push(17,'flag',-3.5,{code:'yellow_car',target:2,liveFlag:true});
  await flush();
  assert(has(16,'superseded')&&has(17,'playing'));
  ctx.st.cars[0].lapDist=90;
  run('hangKov()');
  assert(has(17,'obsolete'));
  ctx.st.engineer.yellowSectors=[1,2];
  push(18,'flag',-2,{code:'multi_yellow',sectors:[1,2],liveFlag:true});
  await flush();
  assert(has(18,'playing'));
  ctx.st.engineer.yellowSectors=[1];
  run('hangKov()');
  assert(has(18,'obsolete'));
  console.log("Radio scheduler OK");
})().catch(err=>{console.error(err); process.exitCode=1;});
