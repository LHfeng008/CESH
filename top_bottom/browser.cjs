const {chromium}=require('../control_center/node_modules/playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'msedge'});
 try{
  const page=await browser.newPage({viewport:{width:1366,height:768}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('response',r=>{if(r.status()>=500){console.error(r.status(),r.url());errors.push(r.url())}});
  const root='http://127.0.0.1:8057';
  await page.goto(root);
  await page.locator('#chart canvas').first().waitFor();
  for(const symbol of ['ETHUSDT','BTCUSDT']){
   await page.selectOption('#symbol',symbol);
   for(const interval of ['1m','5m','15m','30m','1h','4h','1d','1w']){
    await Promise.all([page.waitForResponse(r=>r.url().includes('/klines?')&&r.url().includes('interval='+interval)),page.selectOption('#interval',interval)]);
    await page.waitForFunction(()=>document.querySelector('#ohlc').textContent.includes('開')||document.querySelector('#ohlc').textContent.includes('开 '));
   }
  }
  await page.selectOption('#interval','15m');
  await page.selectOption('#market','perp');
  await page.selectOption('#market','spot');
  await page.selectOption('#exchange','binance');
  await page.waitForFunction(()=>document.querySelector('#ohlc').textContent.includes('开 '));
  await page.locator('#ema').uncheck();
  await page.locator('#ema').check();
  await page.locator('#chart').hover();
  await page.mouse.wheel(0,-500);
  await page.locator('#theme').click();
  await page.locator('#theme').click();
  await page.locator('#pause').click();
  await page.waitForFunction(()=>document.querySelector('#health').textContent.includes('paused'));
  await page.locator('#resume').click();
  await page.waitForFunction(()=>document.querySelector('#health').textContent.includes('running'));
  await page.locator('#refresh').click();
  await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('成功'));
  const downloaded=await page.request.get(await page.locator('#export').getAttribute('href').then(x=>root+x));
  assert(downloaded.ok());
  const span=await page.evaluate(()=>({from:document.querySelector('#from').value,until:document.querySelector('#until').value}));
  assert(span.from<span.until);
  await page.locator('#target').fill('999999');
  await page.locator('#alert').click();
  await page.waitForFunction(()=>document.querySelector('#alert-list').textContent.includes('999999'));
  await page.locator('#ai-test').click();
  await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('CESH_TB_AI'));
  await page.locator('#replay').click();
  await page.waitForFunction(()=>document.querySelector('#result').textContent.includes('8640 根'),{},{timeout:60000});
  const tradePath=await page.locator('#trades').getAttribute('href');
  assert((await page.request.get(root+tradePath)).ok());
  await page.locator('#from').fill(new Date(Date.parse(span.until)-86400000).toISOString().slice(0,10));
  await page.locator('#download').click();
  await page.waitForFunction(()=>document.querySelector('#result').textContent.includes('confirmed_in_requested_range'),{},{timeout:120000});
  await page.screenshot({path:process.argv[2],fullPage:true});
  assert.deepEqual(errors,[]);
  console.log('Browser acceptance passed: 16 interval selections, exchange and market, chart zoom, EMA, themes, pause/resume, refresh, alerts, AI unconfigured, replay, history download, CSV, screenshot');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
