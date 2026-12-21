// Run against an isolated preview with a copy of the local driving archive.
const {chromium}=require('playwright'),assert=require('node:assert/strict');
const shot=process.env.RACEDESK_CHECK_LINE==='1'?'rc9-':'rc7-';
const url='http://127.0.0.1:'+(process.env.RACEDESK_TEST_PORT||18769);
(async()=>{
 const b=await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio']});
 try {
  const page=await b.newPage({viewport:{width:1366,height:768}});
  page.setDefaultTimeout(7500);
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.route('**/*',r=>r.request().url().startsWith(url+'/')?r.continue():r.abort());
  await page.addInitScript(()=>localStorage.setItem('rdVoice','0'));
  await page.goto(url+'/edzo');

  const hist=await (await page.request.get(url+'/edzo/history')).json();
  if(hist.length)await page.locator('#history option').nth(1).waitFor({state:'attached'});
  const live=await (await page.request.get(url+'/edzo.json')).json();
  assert.equal(live.mode,'race');
  assert.equal(live.health.demo,true);
  await page.waitForFunction(()=>state.health?.hz>0);
  await page.screenshot({path:shot+'health.png',fullPage:true});
  await page.locator('nav button').nth(3).click();
  await page.selectOption('#required','1');
  await page.click('#setStops');
  await page.waitForFunction(()=>state.requiredStops===1);
  await page.screenshot({path:shot+'strategy.png'});
  await page.selectOption('#required','');
  await page.click('#setStops');
  await page.waitForFunction(()=>state.requiredStops==null);
  for(const s of hist.filter(x=>[79,86,95].includes(x.id)||x.track.includes('Daytona')).slice(0,6)){
    const name=s.id===95?'Monza':s.track.includes('Watkins')?'Watkins':'Daytona';
    if(!s)continue;
    await page.selectOption('#history',String(s.id));
    await page.waitForFunction(id=>state.archived&&state.session===id,s.id);
    for(const i of [1,2,3,4,6]){
      await page.locator('nav button').nth(i).click();
      assert(await page.locator('main article').count());
      if(i===1){
        await page.locator('#map').waitFor();
        if(s.id===95)assert(await page.evaluate(()=>road.corners[0].phases.length===3));
        if(process.env.RACEDESK_CHECK_LINE==='1' && [95,86,79].includes(s.id)){
          assert(await page.evaluate(()=>road.aiLine.length>500&&road.current.some(x=>Number.isFinite(x[7]))));
          await page.locator('#scrub').evaluate(e=>{e.value=1000;e.dispatchEvent(new Event('input'))});
          assert((await page.locator('#sample').textContent()).includes('AI'));
        }
        if(s.id===86 && process.env.RACEDESK_CHECK_LINE==='1'){
          assert(await page.evaluate(()=>road.personal&&road.corners.some(c=>c.lossParts?.length===3)));
          await page.evaluate(()=>{corner=road.corners.find(c=>c.lossParts).n;render()});
          assert(await page.locator('.split9').count());
        }
        await page.locator('#zoom').click();
        await page.locator('#whole').click();
        await page.screenshot({path:shot+''+name+'.png'});
      }
      if(i===2&&s.id===86){
        assert(await page.evaluate(()=>Number.isFinite(state.data.profile.overlap)&&road.corners.at(-1).name==='T11'));
        assert((await page.locator('main').textContent()).includes('T11'));
      }
      if(i===2&&name==='Watkins'&&s.id===79){
        assert(await page.evaluate(()=>state.data.effects.export&&state.data.effects.corners.some(c=>c.abs>0&&c.tc>0)));
        await page.screenshot({path:shot+'Watkins-coach.png',fullPage:true});
      }
      if(i===6&&name==='Watkins'&&s.id===79){
        assert.equal(await page.evaluate(()=>road.edges.paired),95);
        await page.screenshot({path:shot+'edges.png'});
      }
      if(i===4){
        const [file]=await Promise.all([page.waitForEvent('download'),page.locator('main > button').click()]);
        assert(file.suggestedFilename().endsWith('.txt'));
      }
    }
    console.log(name,await page.evaluate(()=>[state.data.n,road.bends.length,road.corners.length]));
  }
  await page.evaluate(()=>{
    editing=true;state={session:123,health:{age:{service:1}},service:{menu:{DRIVER:'A',TIRES:'Medium'},options:{fill:15,tyres:20},breakEven:{tyres:.5},warnings:['energy']}};
    tab=3;render();
  });
  assert(await page.isVisible('#pitRefresh'));
  page.once('dialog',dlg=>dlg.accept('B'));
  await page.click('#pitDriver');
  assert((await page.locator('main').textContent()).includes('Eltérő pilóta'));
  await page.goto(url+'/');
  await page.waitForFunction(()=>!!lastSt?.engineer);
  assert(await page.evaluate(()=>{
    drawEngineer({...lastSt,engineer:{...lastSt.engineer,garageMenu:true,mode:'review',
      debrief:{busy:true},stintReview:{local:'RC7 LOCAL',valid:2,best:112.863,leader:109.239,gap:3.624}}});
    const text=document.querySelector('#engStatus').textContent; if(!document.querySelector('#debrief').textContent.includes('RC7 LOCAL'))return false;
    drawEngineer({...lastSt,engineer:{...lastSt.engineer,garageMenu:false,mode:'practice'}});
    return text.includes('1:52.863')&&text.includes('+3.624')&&!document.querySelector('#engStatus').textContent.includes('+3.624');
  }));
  assert(await page.evaluate(()=>{
    const tr=[{d:0,brk:40,thr:0},{d:12,brk:20,thr:95}];
    const p=pedalHossz(tr,0,12);
    return p.gaz===12&&p.fek===12&&pedalMarks(tr).some(x=>x.t==='G');
  }));
  if(await page.isVisible('#udvKesobb'))await page.click('#udvKesobb');
  await page.keyboard.press('p');await page.waitForSelector('#pilot[open]');
  const overlayPromise=b.contexts()[0].waitForEvent('page',{timeout:3500}).catch(()=>null);
  await page.click('#floatPilot');
  const pip=await overlayPromise;
  if(pip){await pip.locator('#content b').first().waitFor();console.log('Overlay OK');await pip.close()}
  else console.log('Overlay opened',await page.evaluate(()=>!!floatPanel&&!floatPanel.closed));
  const fs=require('node:fs'),path=require('node:path');
  const root=process.env.APPDATA,manifest=path.resolve(root,'../clip-check.json');
  if(fs.existsSync(manifest)){
    const clips=JSON.parse(fs.readFileSync(manifest,'utf8')).map(name=>
      fs.readFileSync(path.join(root,'RaceDesk-Engineer','hang',path.basename(name)),'base64'));
    const times=await page.evaluate(async data=>{
      const ctx=new AudioContext(),durations=[];
      try{
        for(const str of data){
          const audio=await ctx.decodeAudioData(Uint8Array.from(atob(str),ch=>ch.charCodeAt(0)).buffer);
          durations.push(audio.duration);
        }
      }finally{await ctx.close()}
      const wav=await radioWav(data.slice(0,5),true);
      if(wav.size<=44) throw Error('Empty lap recording');
      return durations;
    },clips);
    assert(times.length&&times.every(x=>x>0));
    console.log('Decoded without playback',times.length);
  }
  const stats=await (await page.request.get(url+'/radio/library')).json();
  assert(stats.locked&&stats.offline&&!stats.stats.ai&&!stats.stats.tts);
  assert.deepEqual(errors,[]);
  console.log('Preview OK');
 } finally {await b.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
