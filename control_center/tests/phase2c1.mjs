import {chromium} from 'playwright'
import assert from 'node:assert/strict'
const b=await chromium.launch({channel:'msedge',headless:true})
try{
const p=await b.newPage({viewport:{width:1920,height:1080}})
let errors=0
p.on('pageerror',()=>errors++)
await p.goto('http://127.0.0.1:8765/#19')
const rows=k=>p.locator('[data-id="'+k+'"] tbody tr')
await rows('pids').first().waitFor()
assert.equal(await rows('services').count(),16)
assert.equal(await rows('pids').count(),6)
await p.getByRole('button',{name:'降级原因',exact:true}).first().click()
await p.locator('aside').waitFor()
assert((await p.locator('aside').innerText()).includes('建议'))
await p.getByRole('button',{name:'关闭',exact:true}).click()
await rows('latency').first().scrollIntoViewIfNeeded()
await p.screenshot({path:process.env.SHOT+'/CESH-C1-latency.png'})
for(const [i,key,n] of [[6,'warmup',4],[4,'hunters',6],[2,'signals',0]]){
 await p.locator('nav a[href="#'+i+'"]').click()
 await rows(key).first().waitFor()
 if(n)assert.equal(await rows(key).count(),n)
 else{
  await p.getByLabel('全部状态').selectOption('wait')
  await p.screenshot({path:process.env.SHOT+'/CESH-C1-wait.png'})
  if(await rows(key).count()>0){
   await rows(key).first().click()
   await p.locator('aside').waitFor()
   assert((await p.locator('aside').innerText()).includes('waiting_reason'))
  }
 }
}
assert.equal(errors,0)
console.log('PASS')
}finally{await b.close()}
