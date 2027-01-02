// Clicks each copy button of the page with a real mouse event in headless Chrome, once with a working clipboard and once with a refused one.
// writeText is replaced by a recorder, so the clipboard of the computer is not touched.
import {spawn} from 'node:child_process';import fs from 'node:fs';
const P=import.meta.dir;const L=JSON.parse(fs.readFileSync(P+'/lang.json','utf8'));const page=process.argv[2]||L.dir+'/license-request.html';
const ch=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new',`--user-data-dir=${P}/prof`,'--remote-debugging-port=0','--window-size=1280,1000','about:blank'],{stdio:['ignore','ignore','pipe']});
const url=await new Promise(r=>{let b='';ch.stderr.on('data',d=>{b+=d;const m=b.match(/ws:\/\/\S+/);if(m)r(m[0])})});
const port=new URL(url).port;const t=(await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x=>x.type==='page');
const ws=new WebSocket(t.webSocketDebuggerUrl);await new Promise(r=>ws.onopen=r);let n=0;const w={};
ws.onmessage=e=>{const m=JSON.parse(e.data);if(w[m.id]){w[m.id](m.result||m);delete w[m.id]}};
const c=(method,params={})=>new Promise(r=>{w[++n]=r;ws.send(JSON.stringify({id:n,method,params}))});
const ev=async x=>(await c('Runtime.evaluate',{expression:x,awaitPromise:true,returnByValue:true})).result.value;
const zz=ms=>new Promise(r=>setTimeout(r,ms));let bad=0;
for(const mode of ['works','refused']){
 await c('Page.navigate',{url:`file://${P}/site/${page}`});await zz(1200);
 await ev(`window.got=null;Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>{if('${mode}'==='refused')throw new Error('no');window.got=t}}});document.querySelectorAll('details').forEach(d=>d.open=true)`);
 const k=await ev(`document.querySelectorAll('.paste button').length`);
 for(let i=0;i<k;i++){
  const b=JSON.parse(await ev(`(()=>{const b=document.querySelectorAll('.paste button')[${i}];b.scrollIntoView({block:'center'});const r=b.getBoundingClientRect();window.got=null;getSelection().removeAllRanges();return JSON.stringify({x:r.x+r.width/2,y:r.y+r.height/2,before:b.textContent,hidden:b.hidden})})()`));
  for(const type of ['mousePressed','mouseReleased'])await c('Input.dispatchMouseEvent',{type,x:b.x,y:b.y,button:'left',clickCount:1});
  await zz(200);
  const a=JSON.parse(await ev(`(()=>{const b=document.querySelectorAll('.paste button')[${i}],p=b.nextElementSibling;return JSON.stringify({label:b.textContent,id:p.id,same:window.got===p.textContent,sel:getSelection().toString().replace(/\\s+/g,' ').trim()===p.textContent.replace(/\\s+/g,' ').trim(),len:p.textContent.length})})()`));
  await zz(2700);const back=await ev(`document.querySelectorAll('.paste button')[${i}].textContent`);
  const ok=!b.hidden&&back===b.before&&(mode==='works'?a.same:a.sel);if(!ok)bad++;
  console.log(mode,a.id,'|',b.before,'->',a.label,'->',back,'|',mode==='works'?'text copied whole: '+a.same:'text selected whole: '+a.sel,'|',a.len,'characters');
 }}
console.log(bad?bad+' FAILED':'all passed');ws.close();ch.kill();
