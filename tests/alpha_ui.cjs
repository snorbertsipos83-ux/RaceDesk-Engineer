// Isolated browser smoke test, no live server or credentials.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const html = name => fs.readFileSync(__dirname+'/../pc/web/'+name+'.html','utf8');
(async()=>{
  const browser = await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio']});
  try {
    const page=await browser.newPage({viewport:{width:1366,height:768}});
    const errors=[];
    page.on('pageerror', e=>errors.push(e.message));
    const edges=JSON.parse(fs.readFileSync(0,'utf8')||'{}');
    const data={session:1,track:'Watkins Glen',mode:'practice',revision:'a',data:{n:0},
      venue:{name:'Watkins Glen',variants:['WatkinsGlen','WatkinsGlenShort']}};
    await page.route('**/*',route=>{
      const path=new URL(route.request().url()).pathname;
      if(path==='/')return route.fulfill({contentType:'text/html',body:html('edzo')});
      if(path==='/edzo.json')return route.fulfill({json:data});
      if(path==='/edzo/iv.json')return route.fulfill({json:{length:5452,edges}});
      return route.abort();
    });
    await page.goto('http://localhost/');
    await page.locator('#track').filter({hasText:'Watkins Glen'}).waitFor({timeout:4000});
    await page.locator('nav button').nth(6).click();
    assert.equal(await page.locator('main rect').count(),edges.paired||0);
    for(const width of [1366,390]){
      await page.setViewportSize({width,height:800});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    }
    assert.deepEqual(errors,[]);
    console.log('Atlas render OK',edges.paired||0);
  } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1});
