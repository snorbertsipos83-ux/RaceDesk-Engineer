const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(__dirname+'/../pc/web/edzo.html','utf8');
const code=html.slice(html.indexOf('// External references only'),html.indexOf('// End external references'));
const env={state:{venue:{}},t:(h,e)=>h,para:s=>s,card:(h,s)=>s,esc:String};
const docs=vm.runInNewContext(code+';venueDocs',env);
assert.equal(Object.keys(docs).length,20);
assert.equal(env.documentLink('__proto__'),'');
assert.equal(env.documentLink(undefined),'');
assert.equal(env.venuePanel().includes('toMeasured'),false);
for(const [name,[publisher,year,href]] of Object.entries(docs)){
 const url=new URL(href);
 assert.equal(url.protocol,'https:');
 assert.ok(['www.fia.com','www.fiawec.com','press.fiawec.com','www.imsa.com'].includes(url.hostname));
 assert.ok(url.pathname.endsWith('.pdf'));
 env.state.venue.name=name;
 const view=env.venuePanel();
 assert.ok(view.includes('target="_blank" rel="noopener noreferrer"'));
 assert.ok(view.includes('toMeasured'));
 assert.equal(view.split('href="')[1].split('"')[0],href);
 assert.ok(!view.includes('<iframe'));
}
console.log('20 external reference links OK');
