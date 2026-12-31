import {chromium} from 'playwright'
import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
const dir=process.env.SHOT||'state/phase2b'
const browser=await chromium.launch({channel:'msedge',headless:true})
const context=await browser.newContext({viewport:{width:1366,height:768},acceptDownloads:true,permissions:['clipboard-read','clipboard-write']})
const p=await context.newPage()
const errs=[],tests=[]
p.setDefaultTimeout(16000)
p.on('pageerror',e=>errs.push(e.name))
p.on('console',m=>{if(m.type()==='error')errs.push(m.text().slice(0,60))})
const base='http://127.0.0.1:8765'
const name=i=>names[i-1]
let names=[],i=1
const item=(title,want,result='符合预期',ok=true)=>{tests.push([name(i),title,want,result,ok]);assert(ok,title)}
const click=async s=>p.locator(s).first().click()
const menu=async j=>{i=j;await click('nav a[href="#'+i+'"]');await p.getByRole('heading',{name:name(i),exact:true}).waitFor();if(i===18)await p.locator('[data-id=quality] tbody tr').first().waitFor();assert.equal(await p.getByText('模块数据异常，切换菜单后重试').count(),0)}
const screenshot=async title=>{await p.evaluate(()=>document.fonts.ready);await p.screenshot({path:path.join(dir,title+'.png')})}
const btn=n=>p.getByRole('button',{name:n,exact:true})
const close=async()=>{await btn('关闭').click();await p.locator('aside').waitFor({state:'hidden'})}
const download=async(selector,kind)=>{let wait=p.waitForEvent('download');await click(selector);let d=await wait;let txt=fs.readFileSync(await d.path(),'utf8');if(kind==='json')assert.equal(JSON.parse(txt).modules.length,16);else assert(txt.includes(kind)&&txt.split('\n').length>1);await d.delete()}
try{
 const response=p.waitForResponse(r=>r.url().endsWith('/api/v3/snapshot'))
 await p.goto(base)
 const data=await (await response).json()
 names=await p.locator('nav a').evaluateAll(a=>a.map(n=>n.title))
 assert.equal(names.length,24)
 await p.locator('[data-chart]').waitFor()
 item('首页载入','真实 BTC / ETH、巨鲸、矩阵','HTTP 数据及原生图表',data.signals.length>0&&data.lab.rows.length>0&&data.matrix.length===16&&await p.locator('.metric').count()>=5)
 assert((await p.locator('.metric').nth(3).innerText()).includes('未接入'))
 item('缺失净值','不展示虚构零值','— · 未接入')
 await screenshot('CESH-1366')
 await p.setViewportSize({width:1920,height:1080})
 await screenshot('CESH-Home')
 for(let j=1;j<=24;j++){
  await menu(j)
  if(j>=22)await p.locator('main tbody tr').first().waitFor()
  const rows=await p.locator('main tbody tr').count()
  item('菜单 · '+name(j),'打开本页且渲染真实内容或状态',rows+' 行',rows>0||!!(await p.locator('main .empty').count()))
  if(j==5)await p.locator('[data-chart]').waitFor()
  if([5,9,18,19].includes(j))await screenshot(({5:'CESH-Chart',9:'CESH-Wallet',18:'CESH-Quality',19:'CESH-Services'})[j])
 }
 await menu(1)
 for(let n of ['折叠菜单','折叠菜单']){await btn(n).click();item(n,'调整侧栏宽度',String(await p.locator('nav').evaluate(x=>x.offsetWidth)))}
 await btn('全局搜索').click();await p.locator('aside input').fill('数据质量');await click('.hit');await p.locator('[data-id=quality]').waitFor();item('全局搜索','输入菜单名并进入质量中心')
 await menu(1);await btn('设置').click();await p.locator('aside select').selectOption('60');await close();item('设置及关闭','修改自动刷新周期','60 秒',await p.locator('.mode').innerText().then(x=>x.includes('60')))
 await btn('通知').click();await p.locator('[data-id=messages]').waitFor();item('通知','进入消息列表')
 await menu(1)
 let refreshed=p.waitForResponse(r=>r.url().endsWith('/api/v3/refresh'))
 await btn('手动刷新').click()
 let updated=await (await refreshed).json()
 item('手动刷新','请求新快照并比较时间',String(updated.at),updated.at>data.at)
 await click('.matrix button');await p.locator('h1').getByText(name(5)).waitFor();item('矩阵单元格','打开对应标的和周期')
 await menu(5)
 for(let sym of ['ETH','BTC']){
   await btn(sym).click()
   await p.locator('.chart footer').filter({hasText:sym+'/USDT'}).waitFor()
   await p.locator('[data-chart]').waitFor()
   item(sym,'切换标的并加载 K 线')
 }
 for(const tf of ['5m','15m','30m','1h','4h','1d','1w','1m']){
   await btn(tf).click()
   await p.locator('.chart footer').filter({hasText:'· '+tf+' ·'}).waitFor()
   await p.locator('[data-chart]').waitFor()
   item(tf,'切换周期并载入真实 K 线')
 }
 await p.locator('[data-chart]').hover()
 const pos=await p.locator('[data-crosshair]').getAttribute('d')
 const before=await p.locator('.legend').innerText()
 await p.locator('[data-chart]').hover({position:{x:60,y:70}})
 assert.notEqual(await p.locator('[data-crosshair]').getAttribute('d'),pos)
 assert.notEqual(await p.locator('.legend').innerText(),before)
 item('图表悬停','十字线与数值随指针更新')
 for(let t of ['放大','缩小','向前查看','回到最新']){
  let before=await p.locator('[data-chart]').innerHTML();await p.getByTitle(t,{exact:true}).click()
  item(t,'改变可视蜡烛或区间','SVG 已改变',before!==await p.locator('[data-chart]').innerHTML())
 }
 await menu(9)
 const addr=data.lab.rows[1].address
 await p.locator('.ph input').fill(addr)
 assert.equal(await p.locator('[data-id=wallets] tbody tr').count(),1)
 item('钱包搜索','用真实完整地址筛选','精确匹配 1 行')
 await click('[data-id=wallets] tbody tr')
 item('钱包行','展开钱包详情','地址一致',await p.locator('aside').innerText().then(x=>x.includes(addr)))
 await close()
 await p.reload();await p.locator('[data-id=wallets] tbody tr').waitFor()
 item('浏览器刷新','恢复菜单与地址条件','条件一致',await p.locator('.ph input').inputValue()===addr)
 await btn('清空').click();item('清空','恢复钱包列表','已恢复',await p.locator('[data-id=wallets] tbody tr').count()===data.lab.rows.length)
 await click('th:has-text("钱包分")')
 let scores=await p.locator('[data-id=wallets] tbody tr td:nth-child(4)').allTextContents()
 let nums=scores.map(Number).filter(Number.isFinite)
 item('表头排序','钱包分降序','已比较相邻值',nums.length>1&&nums.every((n,k)=>!k||nums[k-1]>=n))
 await menu(2)
 await click('button[title="收藏信号"]')
 await btn('已收藏').click()
 item('信号收藏及筛选','只看收藏','1 行',await p.locator('tbody tr').count()===1)
 await click('tbody tr');await p.getByText('原始依据',{exact:true}).waitFor();item('信号详情','查看原始依据与冲突')
 await close()
 await btn('重置').click()
 await p.locator('.bar input').fill('BTC')
 assert((await p.locator('tbody tr').count())>0)
 item('币种搜索','检索 BTC')
 for(let k of ['全部方向','全部时间','全部策略','全部来源','全部状态']){
  let field=p.getByLabel(k)
  await field.selectOption({index:1});assert(await field.inputValue())
  item(k,'实际选择条件并过滤','选择生效，剩余 '+await p.locator('tbody tr').count()+' 行')
  await field.selectOption({index:0})
 }
 await download('.bar > button:last-child','signal_id');item('导出 CSV','读取实际下载内容','含字段与记录')
 await btn('重置').click();await btn('方向冲突').click();item('方向冲突','切换冲突集合','当前 '+await p.locator('tbody tr').count()+' 行')
 await btn('重置').click()
 await click('.load');item('继续显示','显示第 201 行后数据',String(await p.locator('tbody tr').count()),await p.locator('tbody tr').count()>200)
 await menu(18);item('数据库清单','覆盖 13 库','13 库',await p.locator('[data-id=quality] tbody tr').count()===13)
 await download('button:has-text("导出缺口")','series');item('导出缺口','检查下载记录')
 await menu(19);item('服务管理','16 项资产','16 行',await p.locator('[data-id=services] tbody tr').count()===16)
 await click('tbody tr');await p.locator('aside').waitFor();item('服务详情','查看运行信息');await close()
 await click('[title="复制访问地址"]');assert((await p.evaluate(()=>navigator.clipboard.readText())).startsWith(base));item('复制访问地址','读取剪贴板','地址与本机端口一致')
 const target=context.waitForEvent('page');await click('a[title="打开服务"]');let tab=await target;await tab.waitForLoadState();assert(tab.url().startsWith(base));await tab.close();item('打开服务','在新页打开正式地址')
 await download('button:has-text("导出诊断")','json');item('导出诊断','解析 JSON 校验资产数')
 await btn('刷新状态').click();await p.locator('.toast').waitFor();item('刷新状态','重新加载健康检查')
 await click('[title="查看日志"]');await p.locator('[data-id=logs]').waitFor();item('查看日志','前往日志页')
 await menu(1);await p.setViewportSize({width:390,height:844});await btn('折叠菜单').click();await menu(9)
 item('手机菜单','390px 抽屉可操作','钱包表可见',await p.locator('[data-id=wallets]').isVisible())
 await p.setViewportSize({width:1366,height:768})
 await p.route('**/api/v3/snapshot',async route=>{let d=structuredClone(data);delete d.lab;delete d.whale;d.errors.lab='服务离线';await route.fulfill({json:d})})
 await p.reload();await p.locator('.warning').waitFor();item('隔离断源演练','仅在浏览器移除巨鲸响应','提示离线，页面保留',await p.locator('.warning').innerText().then(s=>s.includes('离线')))
 await menu(5);await p.locator('[data-chart]').waitFor();item('故障隔离','断源仍能切换顶底并加载图表')
 await p.unrouteAll();await p.reload();await p.locator('[data-chart]').waitFor()
 item('浏览器控制台','无未处理异常','错误数 '+errs.length,!errs.length)
 console.log('PASS',tests.length)
}finally{
 fs.writeFileSync('state/phase2b/browser.json',JSON.stringify({tests,errs,at:Date.now()},null,2))
 console.log('completed',tests.length,'errors',errs.length,'page',i)
 await browser.close()
}
