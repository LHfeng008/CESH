import {chromium} from 'playwright'
import fs from 'node:fs'
import {execFileSync} from 'node:child_process'
const b=await chromium.launch({channel:'msedge',headless:true})
const start=Date.now(),folder='state/phase2c1/',file=folder+'minute-'+start+'.jsonl'
console.log(file)
let prev=new Map(),seen=new Set()
for(let i=0;i<=60;i++){
 await new Promise(r=>setTimeout(r,Math.max(0,start+i*60000-Date.now())))
 const r={i,at:Date.now(),errors:0}
 let p=await b.newPage()
 p.setDefaultTimeout(15000)
 p.on('pageerror',()=>r.errors++)
 try{
 const request=p.waitForResponse(x=>x.url().endsWith('/api/v3/snapshot'))
 await p.goto('http://127.0.0.1:8765/#19')
 const d=await (await request).json()
 const el=p.locator('[data-snapshot="'+d.at+'"]')
 await el.waitFor({state:'attached'})
 r.parsed=Number(await el.getAttribute('data-display'))
 r.paint=await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(Date.now())))))
 r.snapshot=d.at;r.latency=d.latency;r.modules=d.modules.filter(x=>!['ARCHIVED','DISABLED'].includes(x.business)).map(x=>[x.module_id,x.business,x.processes?.[0]?.pid])
 r.ws=Object.fromEntries(Object.entries(d.tbhealth.websockets).map(([k,x])=>[k,{valid:x.valid,last:x.last,connected:x.connected,reconnects:x.reconnects,opened:x.opened}]))
 r.warm=d.warmup;r.hunters=d.hunters;r.yaobi=d.movers[0]?.at;r.wallet=d.modules.find(x=>x.module_id=='lab').coverage;r.scan=d.whale.at
 r.resources=d.resources;r.newEvents=0;r.changes=[];r.counts={};r.pending=[];let next=new Map()
 for(const x of d.signals){
  const id=x.signal_id
  if(x.strategy_id=='持仓变动'&&!seen.has(id)){seen.add(id);if(i)r.newEvents++}
  r.counts[x.status]=(r.counts[x.status]||0)+1
  if(prev.has(id)&&prev.get(id)!=x.status)r.changes.push([id,prev.get(id),x.status])
  next.set(id,x.status)
  if(x.status=='wait')r.pending.push(Object.fromEntries(Object.entries(x).filter(([k])=>!['evidence','source_event_id'].includes(k))))
 }
 r.vanished=[...prev].filter(([id,state])=>state=='wait'&&!next.has(id)).map(([id])=>id)
 r.duplicates=d.signals.length-next.size
 prev=next
 }catch(e){r.failure=e.name}
 try{r.db=JSON.parse(execFileSync('.venv/Scripts/python.exe',['-B','tests/business_minute.py'],{windowsHide:true,timeout:12000}))}catch{r.dbError=true}
 await p.close()
 fs.appendFileSync(file,JSON.stringify(r)+'\n')
 console.log(i,r.modules?.length,r.warm?.runtime?.[0]?.synchronized_bars,r.pending?.length,r.failure||'ok')
}
await b.close()
