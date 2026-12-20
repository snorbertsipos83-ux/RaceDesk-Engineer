// Offline, real server, local pages only. Use a throwaway profile.
const {chromium}=require('playwright'),assert=require('node:assert/strict');
const url='http://127.0.0.1:'+process.env.RACEDESK_TEST_PORT;
(async()=>{
 const b=await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio']});
 try{
  const page=await b.newPage({viewport:{width:1440,height:900}});
  page.setDefaultTimeout(9000);
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.route('**/*',r=>r.request().url().startsWith(url+'/')?r.continue():r.abort());
  await page.addInitScript(()=>localStorage.setItem('rdVoice','0'));
  await page.goto(url+'/edzo');
  await page.waitForFunction(()=>state.health?.demo && state.health.hz>0 && state.brief);
  assert(await page.locator('.mission').count());
  await page.locator('nav button').nth(3).click();
  await page.selectOption('#required','1');
  await page.click('#setStops');
  await page.waitForFunction(()=>state.requiredStops===1);
  await page.selectOption('#required','');
  await page.click('#setStops');
  for(const id of [102,92,96,72]){
   await page.selectOption('#history',String(id));
   await page.waitForFunction(id=>state.archived&&state.session===id,id);
   for(const i of [0,1,2,3,4,6]){
     await page.locator('nav button').nth(i).click();
     assert(await page.locator('article').count());
     if(i===1){
       await page.locator('#map').waitFor();
       await page.locator('#zoom').click();
       await page.locator('#whole').click();
     }
     if(i===4 && id===102){
       assert.equal(await page.evaluate(()=>state.data.trial.choice),'wait');
       assert.match(await page.locator('main').innerText(),/Még 2 tiszta kör/);
       assert.match(await page.locator('main').innerText(),/6,1 km/);
       assert.match(await page.locator('main').innerText(),/P1.*P2/);
       assert.equal(await page.evaluate(()=>state.data.training.last.status),'unclear');
       await page.screenshot({path:'brief.png',fullPage:true});
     }
     if(i===4){
       assert.equal(await page.locator('.rdBlock').count(),1);
       if(id===72)assert.equal(await page.evaluate(()=>state.data.training.block.status),'better');
       if(id===92){
         await page.screenshot({path:'monza4.png'});
         await page.setViewportSize({width:840,height:950});
         assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
         await page.setViewportSize({width:1440,height:900});
       }
     }
     assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   }
  }
  await page.evaluate(()=>{
    state.outlook={reason:'plan',cost:52.4,options:[{laps:[8,17],delta:0,clearance:2.5}],pick:[8,17],tested:5,
      watch:[{num:'<test>',side:'ahead',gap:4.8,rate:.9,earliest:4,latest:7,splits:[.1,.4,.4]}]};
    tab=3;render()
  });
  assert.match(await page.locator('main').innerText(),/8 → 17/);
  assert.equal(await page.locator('main test').count(),0);
  await page.locator('nav button').nth(5).click();
  await page.locator('#offline').waitFor();
  assert(await page.locator('#preparePack').isHidden());
  const blocked=await page.request.post(url+'/radio/prepare',{headers:{'Sec-Fetch-Site':'same-origin'},data:{approved:['test']}});
  assert.equal(blocked.status(),403);
  await page.goto(url+'/');
  await page.waitForFunction(()=>typeof drawPilot==='function');
  await page.waitForFunction(()=>document.getElementById('hConn')?.innerText.includes('DEMÓ'));
  if(require('fs').existsSync('local-clips.json')){
    for(const sample of JSON.parse(require('fs').readFileSync('local-clips.json','utf8'))){
      const seconds=await page.evaluate(async data=>{
        const blob=await radioWav(data,true);
        const buf=await acGet().decodeAudioData(await blob.arrayBuffer());
        if(!buf.getChannelData(0).some(x=>Math.abs(x)>.01))throw Error('silent');
        return buf.duration;
      },sample);
      assert(seconds>1);console.log('offline lap audio',seconds)
    }
  }
  assert.deepEqual(errors,[]);
  console.log('Offline demo, strategy, archive, map and debrief OK');
 }finally{await b.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
