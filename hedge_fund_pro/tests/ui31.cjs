const { chromium } = require('../../control_center/node_modules/playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const origin = 'http://127.0.0.1:8000';
(async () => {
 const browser = await chromium.launch({channel:'msedge'});
 try {
 const page = await browser.newPage({viewport:{width:1920,height:1080}});
 const errors=[];
 page.on('pageerror',error=>errors.push(error.message));
 page.on('response',response=>{if(response.status()>=400)errors.push(response.status()+' '+response.url());});
 await page.goto(origin);
 await page.locator('.plot svg').waitFor();
 assert.equal(await page.locator('nav a').count(),14);
 const shots={dashboard:'01-dashboard',markets:'02-markets',scanner:'03-scanner',research:'04-research',strategies:'05-strategies',backtest:'06-backtest',paper:'07-paper',portfolio:'08-portfolio',risk:'09-risk',data:'10-data',settings:'11-settings'};
 const links=await page.locator('nav a').evaluateAll(nodes=>nodes.map(a=>a.getAttribute('href')));
 fs.mkdirSync('artifacts/screenshots',{recursive:true});
 for(const path of links){
  await page.locator('nav a[href="'+path+'"]').click();
  assert.equal(new URL(page.url()).pathname,path);
  await page.reload();
  await page.locator('nav a[aria-current="page"][href="'+path+'"]').waitFor();
  if(path==='/markets'||path==='/dashboard')await page.locator('.plot svg').waitFor();
  if(path==='/backtest'){
   await page.locator('select[aria-label="交易标的"] option').first().waitFor({state:'attached'});
   await page.getByLabel('初始资金 / USDT').fill('600');
   await page.getByLabel('内置策略').selectOption('dual');
   await page.getByRole('button',{name:'开始回测'}).click();
   await page.getByText('报告已生成').waitFor();
   const download=page.waitForEvent('download');
   await page.getByRole('button',{name:'导出成交'}).click();
   assert.equal((await download).suggestedFilename(),'trades.csv');
  }
  if(shots[path.slice(1)])await page.screenshot({path:'artifacts/screenshots/'+shots[path.slice(1)]+'.png',fullPage:true});
 }
 await page.goto(origin+'/markets');
 await page.getByLabel('搜索币种').fill('BTCUSDT');
 await page.getByRole('button',{name:'BinanceSpot/BTCUSDT',exact:true}).click();
 for(const period of ['15m','1H']){
  await page.getByRole('button',{name:period,exact:true}).click();
  await page.locator('.plot svg').waitFor();
 }
 await page.getByRole('button',{name:'EMA 20'}).click();
 await page.locator('.plot polyline').waitFor();
 const zec=(await (await page.request.get(origin+'/api/markets')).json()).filter(x=>x.market_id.includes('ZEC'));
 console.log('ZEC records in market catalogue:',zec.length);
 for(const [width,height] of [[694,1174],[1366,768],[1920,1080],[2560,1440]]){
  await page.setViewportSize({width,height});
  await page.goto(origin+'/dashboard');
  await page.locator('.plot svg').waitFor();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'overflow at '+width);
  if(width===694){
   await page.getByRole('button',{name:'展开菜单'}).click();
   await page.locator('aside.open nav a').last().scrollIntoViewIfNeeded();
   assert.equal(await page.locator('aside.open nav a').count(),14);
   await page.locator('aside.open nav a').first().scrollIntoViewIfNeeded();
   await page.screenshot({path:'artifacts/screenshots/12-mobile-menu.png',fullPage:true});
   await page.locator('nav a[href="/data"]').click();
   assert.equal(new URL(page.url()).pathname,'/data');
  }
 }
 assert.deepEqual(errors,[]);
 console.log('14 routes + reload; 4 viewports; mobile drawer; BTC, 15m, 1H, EMA; dual strategy, CSV; 12 screenshots; no HTTP/page errors.');
 } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
