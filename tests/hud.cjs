const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const b=await chromium.launch({channel:'msedge',headless:false,args:['--mute-audio','--disable-background-timer-throttling']});
 try{
 const p=await b.newPage({viewport:null});p.setDefaultTimeout(4000);
 const errors=[];
 p.on('pageerror',e=>errors.push(e.message));p.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,120))});
 await p.addInitScript(()=>localStorage.setItem('rdVoice','0'));
 await p.goto('http://127.0.0.1:19808/');
 await p.waitForFunction(()=>window.HELYI&&lastSt);
 if(await p.isVisible('#udvKesobb'))await p.click('#udvKesobb');
 await p.click('#pilotOpen');
 const created=p.waitForEvent('popup');await p.click('#floatPilot');const h=await created;
 await h.waitForTimeout(1200);
 console.log(await h.evaluate(()=>[document.title,screenX,screenY,innerWidth,innerHeight,outerWidth,outerHeight,document.body.innerText.slice(0,100)]));
 assert.equal(await p.evaluate(()=>hudAnchor),true);
 assert.equal(await h.evaluate(()=>screenX<50 && screenY+outerHeight>screen.availHeight-55),true);
 for(let i=0;i<13;i++){
   await h.waitForTimeout(90);
   if(i===12){
    assert.equal(await p.evaluate(()=>{
      hudState={...hudState,radar:[{x:3,z:-2},{x:-9,z:4}]};paintHud();
      const cv=floatPanel.document.querySelector('canvas'),g=cv.getContext('2d'),scale=Math.min(cv.width,cv.height)/34;
      const pixel=(x,z)=>g.getImageData(cv.width/2+x*scale,cv.height/2+z*scale,1,1).data[0];
      return pixel(-3,-2)===255 && pixel(9,4)===238;
    }),true);
   }
   console.log(i,await h.locator('#label').innerText(),await h.locator('main').innerText().then(x=>x.slice(0,32)));
   if(process.env.HUD_SHOTS)await h.screenshot({path:'../hud'+i+'.png'});
   await h.click('#next',{timeout:2000});
 }
 assert.equal(await p.evaluate(()=>hudPage),0);
 await p.evaluate(()=>{hudWheel({hudSteps:0});hudWheel({hudSteps:-1});if(hudPage!==12)throw Error('wrap')});
 assert.deepEqual(errors,[]);
 await h.close();
 }finally{await b.close()}
})()
