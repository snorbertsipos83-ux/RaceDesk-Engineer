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
  // Rádióeffekt: beszédszint, sávszűrés, nincs túlvezérlés vagy hibás minta
  {
    const fx=vm.runInContext("("+html.slice(html.indexOf("function radioEffekt"),html.indexOf("// Decode each MP3 separately. A"))+")",vm.createContext({}));
    const sr=48000, tone=f=>{ const y=fx(Float32Array.from({length:sr},(_,i)=>.3*Math.sin(2*Math.PI*f*i/sr)+.05*Math.sin(2*Math.PI*1000*i/sr)),sr);
      const p=g=>{ let a=0,b=0; for(let i=sr/4;i<sr*3/4;i++){ a+=y[i]*Math.cos(2*Math.PI*g*i/sr); b+=y[i]*Math.sin(2*Math.PI*g*i/sr); } return Math.hypot(a,b); };
      assert(y.length===sr&&y.every(v=>Number.isFinite(v)&&Math.abs(v)<=.9)); return p(f)/p(1000); };
    assert(tone(80)<1.5 && tone(12000)<1.5 && tone(1500)>4);
  }
  run(code+"\nTTS_ON=TTS_KULCS=true;radioSt=st;");
  push(1,"lap",3);
  await flush();
  const lap=run("hangMost");
  push(2,"spot",0);
  await flush();
  assert(has(1,"interrupted")&&!has(1,"paused")&&has(2,"playing"));
  run("hangMost.onended()");
  assert.notEqual(run("hangMost"),lap);          // a megszakított köridő nem kezdődik újra
  assert(!has(1,"resumed"));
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
  ctx.st.engineer.busy=true;
  push(6,"coach",4);
  await flush();
  assert(!has(6,"playing"));
  ctx.st.engineer.busy=false;
  run("hangKov()");
  assert(!has(6,"playing"));
  now=801;
  run("hangKov()");
  assert(has(6,"playing"));
  run("stopSpeak();TTS_ON=false");
  push(7,"spot",0);
  now=2400;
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
  ctx.st.engineer.mySector=2;
  push(15,"flag",-2,{code:"sector_yellow",sector:3,liveFlag:true});
  await flush();
  assert(!has(15,'playing'));
  now+=960;
  run('hangKov()');
  assert(!has(15,'playing')&&!has(13,'paused'));   // a köridőt végigmondja
  run('hangMost.onended()');
  assert(has(15,'playing'));
  now+=23000;
  run("hangMost.onended()");
  assert(has(13,"ended")&&!has(13,"resumed"));
  ctx.st.me.lap=3;
  run("hangKov()");
  assert(!has(13,"obsolete"));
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
  ctx.st.me={lap:11};
  Object.assign(ctx.st.engineer,{inPit:false,phase:5,plan:{box:{now:11,stops:0}}});
  const boxValid=()=>run("ervenyes({manual:true,m:{kind:'flag',code:'fuel_box',lap:11}})");
  assert.equal(boxValid(),false);
  ctx.st.engineer.plan.box={now:11,stops:1,end:11};
  assert.equal(boxValid(),true);
  ctx.st.engineer.inPit=true;
  assert.equal(boxValid(),false);
  run('stopSpeak();TTS_ON=TTS_KULCS=true');
  Object.assign(ctx.st.engineer,{inPit:false,mySector:1,yellowSectors:[],localYellow:false});
  ctx.st.cars=[{me:true,pitState:1}];
  push(20,'pb',3,{code:'pb'});
  await flush();
  push(21,'flag',0,{code:'sector_clear',sector:1});
  await flush();
  assert(has(20,'playing')&&!has(20,'paused')&&!has(21,'playing'));
  run('hangMost.onended()');
  assert(has(21,'playing'));
  run('hangMost.onended()');
  push(22,'info',3,{code:'pit_request'});
  ctx.st.cars[0].pitState=0;
  await flush();
  assert(has(22,'obsolete'));
  ctx.st.lights={en:false,dark:true};
  push(23,'rc',0,{code:'fenyszoro'});
  ctx.st.lights.en=true;
  await flush();
  assert(has(23,'obsolete'));
  run('stopSpeak()');
  ctx.st.cars[0].pitState=0;
  push(24,'info',3,{code:'pit_cancel'});
  ctx.st.cars[0].pitState=1;
  await flush();
  assert(has(24,'obsolete'));
  ctx.st.engineer.yellowSectors=[1];
  push(25,'flag',-3,{code:'sector_yellow_here',sector:1,liveFlag:true});
  await flush();
  Object.assign(run("hangMost"),{currentTime:1.9,duration:2.1});
  ctx.st.engineer.yellowSectors=[];
  run('hangKov()');
  assert(!has(25,'obsolete'));
  run('hangMost.onended()');
  assert(has(25,'ended'));
  ctx.st.me={speed:50,lapDist:100};
  ctx.st.cars.push({id:9,lapDist:160});
  push(26,'flag',-2,{code:'slow_ahead',target:9});
  await flush();
  push(27,'spot',-2,{code:'sp_slow',target:9});
  assert(has(27,'duplicate'));
  run('stopSpeak()');
  push(28,'dmg',-2,{code:'impact'});
  await flush();
  push(29,'spot',-2,{code:'sp_spin'});
  await flush();
  now+=2510;
  run('hangMost.onended()');
  assert(has(29,'playing'));
  run('stopSpeak()');
  Object.assign(ctx.st.engineer,{mySector:1,yellowSectors:[2],incident:true,localYellow:false});
  ctx.st.cars.find(c=>c.id===9).sector=2;
  push(30,'flag',-2,{code:'sector_yellow',sector:2,liveFlag:true});
  await flush();
  now+=160; run('hangKov()');
  assert(has(30,'playing'));
  push(31,'flag',-3.5,{code:'yellow_car',target:9,liveFlag:true});
  await flush();
  assert(has(31,'playing')&&has(30,'superseded'));
  run('hangMost.onended()');
  assert(!has(30,'resumed'));
  Object.assign(ctx.st.engineer,{yellowSectors:[],incident:false,busy:false});
  push(32,'rc',0,{code:'track_limits'});
  await flush();
  assert.equal(run("hangMost.volume"),1);
  run('hangMost.onended()');
  ctx.rdVol=0;
  push(33,'rc',0,{code:'track_limits'});
  await flush();
  assert.equal(run("hangMost.volume"),0);
  run('stopSpeak()');
  ctx.st.engineer.busy=true;
  push(34,'coach',4,{code:'lesson'});
  await flush();now+=4600;run('hangKov()');
  assert(has(34,'expired')&&!has(34,'playing'));
  ctx.rdVol=80;
  Object.assign(ctx.st.engineer,{busy:false,mySector:3,yellowSectors:[3]});
  push(38,'flag',-3,{code:'sector_yellow_here',sector:3,liveFlag:true});
  await flush();
  ctx.st.engineer.spotState={bal:true,jobb:false};
  push(39,'spot',-1,{code:'sp_left'});
  await flush();
  assert(has(38,'paused')&&has(39,'playing'));
  run("hangMost.onended()");
  assert(has(38,'resumed'));
  run("hangMost.onended()");
  ctx.st.engineer.spotState={bal:false,jobb:false};
  let tones=0;
  ctx.hangSip=()=>tones++;
  ctx.acGet=()=>({state:"running"});
  ctx.fetch=async()=>({ok:false});
  Object.assign(ctx.st.engineer,{busy:false,mySector:3,yellowSectors:[3]});
  push(35,'flag',-3,{code:'sector_yellow_here',sector:3,liveFlag:true});
  await flush();
  assert(has(35,'unavailable')&&!has(35,'playing'));
  assert.equal(tones,1);
  now+=1200;
  push(36,'coach',4);
  await flush();
  assert.equal(tones,1);
  ctx.hangGazda=null;
  ctx.voiceOn=()=>false;
  push(37,'rc',0,{code:'track_limits'});
  await flush();
  assert.equal(tones,1);
  ctx.voiceOn=()=>true;
  ctx.fetch=async()=>({ok:true,blob:async()=>new Blob(['test'])});
  ctx.st.me.lap=4;
  ctx.st.me.lapDist=300;ctx.st.me.speed=180;
  ctx.st.engineer.yellowSectors=[];
  push(41,'coach',4,{lesson:{apex:420,lap:3}});
  await flush();assert(has(41,'obsolete'));
  now+=750;push(42,'coach',4,{lesson:{apex:1100,lap:3}});
  await flush();assert(has(42,'playing'));
  ctx.st.engineer.yellowSectors=[3];
  push(43,'flag',-3,{code:'sector_yellow_here',sector:3,liveFlag:true});
  await flush();
  assert(has(42,'paused')&&has(43,'playing'));
  push(44,'flag',-2,{code:'sector_yellow',sector:3,liveFlag:true});
  assert(has(44,'duplicate'));
  now+=3100;run('hangMost.onended()');
  assert(has(42,'expired')&&!has(42,'resumed'));
  ctx.st.engineer.yellowSectors=[];
  ctx.st.engineer.mode='race';
  ctx.st.engineer.pitForecast=[5];
  ctx.st.engineer.plan={box:{urgent:true,now:4}};
  push(45,'strat',1.5,{code:'pit_forecast'});
  await flush();assert(has(45,'playing'));
  ctx.st.engineer.pitForecast=[6];run('hangKov()');
  assert(has(45,'obsolete'));
  push(46,'fuel',0,{code:'urgent_range'});
  await flush();assert(has(46,'playing'));
  ctx.st.engineer.plan.box.urgent=false;run('hangKov()');
  assert(has(46,'obsolete'));
  ctx.st.paused=true;push(47,'spot',-1,{code:'sp_left'});
  assert(has(47,'obsolete'));
  // Megkezdett „Autó balról” végigmondva, utána jön a „Tiszta balra”; a megszakított köridő nem indul újra.
  run('stopSpeak()');
  ctx.st.paused=false;
  Object.assign(ctx.st.engineer,{yellowSectors:[],incident:false,localYellow:false,busy:false,spotState:{bal:true,jobb:false},mode:'race'});
  push(9001,'spot',-1,{code:'sp_left'}); await flush();
  run('hangMost.duration=.9;hangMost.currentTime=.3');
  ctx.st.engineer.spotState={bal:false,jobb:false};
  push(9002,'spot',-1,{code:'sp_clear_left'}); await flush(); run('hangKov()');
  assert(has(9001,'playing')&&!has(9001,'obsolete')&&!has(9001,'superseded')&&!has(9002,'playing'));
  run('hangMost.onended()');
  assert(has(9001,'ended')&&has(9002,'playing'));
  run('stopSpeak()');
  push(9003,'lap',2,{code:'lap'}); await flush();
  assert(has(9003,'playing'));
  run('hangMost.duration=4;hangMost.currentTime=2');
  ctx.st.engineer.spotState={bal:true,jobb:false};
  push(9004,'spot',-1,{code:'sp_left'}); await flush();
  assert(has(9003,'interrupted')&&has(9004,'playing'));
  run('hangMost.onended()');
  assert(!has(9003,'resumed'));
  run('stopSpeak()');
  // Három sárga autó három másodpercen belül: egyszer mondja, és csak a szünet letelte után újra.
  Object.assign(ctx.st.engineer,{localYellow:true,yellowSectors:[2],spotState:{bal:false,jobb:false}});
  ctx.st.me.lapDist=100;ctx.st.cars.push({id:91,lapDist:300,sector:2},{id:92,lapDist:320,sector:2});
  push(9101,'flag',-3.5,{code:'yellow_car',target:91,liveFlag:true});
  push(9102,'flag',-3.5,{code:'yellow_car',target:92,liveFlag:true});
  await flush();
  assert(has(9101,'playing')&&has(9102,'duplicate'));
  run('hangMost.onended()');now+=3000;
  push(9103,'flag',-3.5,{code:'yellow_car',target:92,liveFlag:true});await flush();
  assert(has(9103,'duplicate'));
  now+=6000;
  push(9104,'flag',-3.5,{code:'yellow_car',target:92,liveFlag:true});await flush();
  assert(has(9104,'playing'));
  run('stopSpeak()');
  // Távoli szektor sárgája nem vágja félbe az időkülönbséget, a saját sárga igen.
  Object.assign(ctx.st.engineer,{localYellow:false,yellowSectors:[],mySector:1,safety:{},phase:5});
  push(9201,'gaps',3,{code:'gaps'});await flush();assert(has(9201,'playing'));
  ctx.st.engineer.yellowSectors=[3];
  push(9202,'flag',-2,{code:'sector_yellow',sector:3,liveFlag:true});await flush();now+=300;run('hangKov()');
  assert(!has(9202,'playing')&&!has(9201,'interrupted'));
  run('hangMost.onended()');assert(has(9202,'playing'));
  run('stopSpeak()');
  // 4.0.19: a megkezdett sárga jelzés akkor is végigmegy, ha a játék közben visszavonja, utána jön a „tiszta”.
  Object.assign(ctx.st.engineer,{localYellow:false,yellowSectors:[1],mySector:1,safety:{},phase:5,busy:false,spotState:{bal:false,jobb:false}});
  push(9301,'flag',-3,{code:'sector_yellow_most',sector:1,liveFlag:true});await flush();
  run('hangMost.duration=.95;hangMost.currentTime=.3');
  ctx.st.engineer.yellowSectors=[];run('hangKov()');
  assert(has(9301,'playing')&&!has(9301,'obsolete'));
  push(9302,'flag',0,{code:'sector_clear',sector:1});await flush();
  assert(!has(9302,'playing'));
  run('hangMost.onended()');assert(has(9301,'ended')&&has(9302,'playing'));
  run('stopSpeak()');
  // Ütközés-ellenőrzés alatt a mérnök tanácsa vár (nem kér hangot), és utána elhangzik.
  let kert=0;const regiFetch=ctx.fetch;ctx.fetch=async(...a)=>{kert++;return regiFetch(...a)};
  ctx.st.engineer.context=7;ctx.st.engineer.safety={hold:true,check:true};
  push(9401,'engineer',3,{context:7});await flush();
  assert(kert===0&&!has(9401,'obsolete')&&!has(9401,'playing'));
  ctx.st.engineer.safety={hold:false,check:false};run('hangKov()');await flush();
  assert(kert===1&&has(9401,'playing'));
  run('stopSpeak()');
  // Valódi sérülésnél viszont eldobjuk.
  ctx.st.engineer.safety={hold:true,check:false};
  push(9402,'engineer',3,{context:7});await flush();
  assert(has(9402,'obsolete')&&kert===1);
  ctx.st.engineer.safety={};ctx.fetch=regiFetch;
  run('stopSpeak()');
  console.log("Radio scheduler OK");
})().catch(err=>{console.error(err); process.exitCode=1;});

{
  const start = html.indexOf("function wearHtml(");
  const end = html.indexOf("return out.join(''); }", start);
  assert(start > 0 && end > start);
  const wear = vm.runInNewContext("("+html.slice(start,end+"return out.join(''); }".length)+")",{curLang:"hu"});
  for(const [damage,color] of [[0,"green"],[.005,"green"],[.01,"orange"],[.4,"red"]]){
    const result = wear({suspension:[damage,0,0,0],body:{aero:damage}});
    assert.equal(result.split("var(--"+color+")").length,3);
  }
}

{
  // 4.0.18: hiányzó sérülésadat nem „ép”; a táblázatot lenyomott gombnál nem cseréljük
  const start = html.indexOf("function wearHtml("), end = html.indexOf("return out.join(''); }", start);
  const wear = vm.runInNewContext("("+html.slice(start,end+"return out.join(''); }".length)+")",{curLang:"hu"});
  assert(wear({suspension:[null,null,null,null]}).includes('nincs adat'));
  assert(html.includes("if(!lenyomva) $('tbody').innerHTML"));
}

// Rejoin predictions require a measured service duration and green conditions.
{
  const strategy = vm.runInNewContext(html.slice(html.indexOf("function strategy(st)"), html.indexOf("function drawStrategy("))+"\nstrategy", {clsName:x=>x});
  const box={now:11,service:null};
  const st={me:{fuel:15,fuelPerLap:3},cars:[{me:true,total:50000,laps:10,last:100,cls:"GT3"},
    {total:48000,cls:"GT3"}],pitLoss:32,trackLen:5000,session:{flag:"GREEN"},engineer:{plan:{box}}};
  assert.equal(strategy(st).rejoin,null);
  box.service=20;
  assert.equal(strategy(st).pitLoss,52);
  assert.equal(strategy(st).rejoin.pos,2);
  st.session.flag="FCY";
  assert.equal(strategy(st).rejoin,null);
}
