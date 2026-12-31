import {chromium} from 'playwright'
import fs from 'node:fs'
import net from 'node:net'
const b=await chromium.launch({channel:'msedge',headless:true})
const start=Date.now(),dir='state/phase2c/',base='http://127.0.0.1:',f=dir+'samples-'+start+'.jsonl'
console.log(f)
for(let i=0;i<=30;i++){
 await new Promise(r=>setTimeout(r,Math.max(0,start+i*60000-Date.now())))
 const rec={at:Date.now(),i,api:{},pages:[],errors:0}
 const p=await b.newPage()
 p.setDefaultTimeout(3500)
 p.on('pageerror',()=>rec.errors++)
 p.on('console',m=>{if(m.type()==='error')rec.errors++})
 await Promise.all(['8765/','8766/health','8766/registry','8057/','8057/wci','8057/absorption','8794/','8794/wallet','8794/signals','8794/lab','8000/','8765/api/v3/hub','8765/api/v3/snapshot','8057/api/tb/health'].map(async a=>{
 try{
 const r=await fetch(base+a,{signal:AbortSignal.timeout(14000)})
 rec.api[a]=r.status
 if(a.endsWith('/hub')){
 const h=await r.json()
 rec.ws=h.ws;rec.hubErrors=h.errors;rec.metrics=h.analysis?.metrics;rec.runtime=h.analysis?.runtime
 rec.fresh=h.events.filter(e=>e.kind=='kline'&&e.data_quality=='HEALTHY').length
 rec.count=h.events.filter(e=>e.kind=='kline').length
 rec.recent=h.events.filter(e=>e.kind=='kline'&&e.received_time>=rec.at-60000&&e.received_time<=Date.now()+5000).length
 }else if(a.endsWith('/snapshot')){
 const d=await r.json()
 rec.sources=d.errors;rec.whale=d.whale?.at;rec.yaobi=d.movers?.[0]?.at;rec.markets=d.movers?.length
 rec.signals=d.signals.reduce((x,v)=>(x[v.status]=(x[v.status]||0)+1,x),{})
 rec.modules=d.modules.map(x=>[x.module_id,x.status,x.processes?.map(y=>y.pid)])
 }else await r.arrayBuffer()
 }catch{rec.api[a]=0}
 }))
 rec.old=await new Promise(r=>{let s=net.connect(8793,'127.0.0.1',()=>{s.destroy();r(true)});s.on('error',()=>r(false))})
 try{
 await p.goto(base+'8765/',{timeout:12000})
 await p.locator('[data-chart]').first().waitFor({timeout:12000})
 const names=await p.locator('nav a').evaluateAll(a=>a.map(n=>n.title))
 for(let j=1;j<=24;j++)try{
 await p.locator('nav a[href="#'+j+'"]').click()
 await p.getByRole('heading',{name:names[j-1],exact:true}).waitFor()
 if(j==18||j>=22)await p.locator('main tbody tr').first().waitFor({timeout:12000})
 const text=await p.locator('main').innerText()
 if(text.length>25&&!text.includes('模块数据异常'))rec.pages.push(j)
 }catch{}
 }catch(e){rec.failure=e.name}
 await p.close()
 fs.appendFileSync(f,JSON.stringify(rec)+'\n')
 console.log(i,new Date().toISOString(),rec.pages.length,rec.errors,rec.fresh,rec.recent)
}
await b.close()
