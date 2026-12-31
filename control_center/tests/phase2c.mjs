import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import fs from 'node:fs'
const b=await chromium.launch({channel:'msedge',headless:true})
try{
const p=await b.newPage({viewport:{width:1920,height:1080}})
let errors=0
p.on('pageerror',()=>errors++)
p.setDefaultTimeout(15000)
await p.goto('http://127.0.0.1:8765/')
for(let [id,table,key] of [[22,'matrix2','BTCUSDT'],[23,'stages','BTCUSDT'],[24,'queue','BTCUSDT']]){
 await p.locator('nav a[href="#'+id+'"]').click()
 const row=p.locator('[data-id='+table+'] tbody tr').first()
 await row.waitFor()
 if(id===24)await p.locator('[data-id=rank] tbody tr').first().waitFor()
 if(id===23){
  await p.locator('[data-id=flow] button').first().click()
  await p.locator('[data-id=drill] tbody tr').first().waitFor()
  await p.getByText('收起明细').click()
 }
 await p.screenshot({path:process.env.SHOT+'/CESH-2C-'+id+'.png'})
 await p.getByLabel('全部分组').selectOption(table)
 await p.getByPlaceholder('搜索当前板块').fill(key)
 await row.waitFor()
 await row.click()
 await p.locator('aside').waitFor()
 await p.getByRole('button',{name:'关闭',exact:true}).click()
 let dl=p.waitForEvent('download')
 await p.getByText('导出筛选').click()
 const file=await dl
 assert(fs.readFileSync(await file.path(),'utf8').includes(key))
 const r=p.waitForResponse(r=>r.url().endsWith('/api/v3/hub'))
 await p.getByText('更新数据').click()
 assert((await r).ok())
 console.log(id,'PASS')
}
assert.equal(errors,0)
}finally{await b.close()}
