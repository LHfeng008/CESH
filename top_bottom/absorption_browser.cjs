const assert = require('node:assert/strict');
const {chromium} = require('../control_center/node_modules/playwright');

(async () => {
  const browser = await chromium.launch({channel:'msedge'});
  try {
    const page = await browser.newPage({viewport:{width:1536,height:1000}});
    const failures = [];
    page.on('pageerror',error=>failures.push(error.message));
    page.on('response',r=>{if(r.status()>=500)failures.push(r.status()+' '+r.url())});
    const root = 'http://127.0.0.1:8057';
    await page.goto(root+'/absorption');
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('已核验'));
    await page.locator('#BTCUSDT canvas').first().waitFor();
    await page.locator('#ETHUSDT canvas').first().waitFor();
    assert.equal(await page.locator('#nav button').count(),9);
    for(const i of [2,1,3,4,5,6,7,0]) await page.locator('#nav button').nth(i).click();
    await page.selectOption('#pivot-policy','extreme');
    await page.locator('#load').click();
    await page.waitForFunction(()=>document.querySelector('#detail').textContent.includes('"pivot_price": 42522'));
    await page.selectOption('#pivot-policy','recent');
    await page.locator('#load').click();
    await page.waitForFunction(()=>document.querySelector('#detail').textContent.includes('"pivot_price": 42583.7'));
    const start=await page.locator('#clock').textContent();
    await page.locator('#next').click();
    assert.notEqual(await page.locator('#clock').textContent(),start);
    await page.locator('#previous').click();
    assert.equal(await page.locator('#clock').textContent(),start);
    await page.selectOption('#speed','10');
    await page.locator('#play').click();
    await page.waitForFunction(s=>document.querySelector('#clock').textContent!==s,start);
    await page.locator('#pause').click();
    await page.locator('#jump').click();
    assert.equal(await page.locator('#clock').textContent(),start);
    for(const id of ['pivot','sweep','smt','delta']){
      await page.locator('#'+id).uncheck();
      await page.locator('#'+id).check();
    }
    await page.locator('#similar').click();
    await page.waitForFunction(()=>document.querySelector('#report').textContent.length>0);
    await page.waitForSelector('#study select');
    if(process.env.CESH_VERIFY_FULL_STUDY==='1'){
      for(const id of ['scan','backtest']){
        const [submitted]=await Promise.all([
          page.waitForResponse(r=>r.url().endsWith('/absorption/run')&&r.request().method()==='POST'),
          page.locator('#'+id).click()
        ]);
        assert(submitted.ok());
        const job=await submitted.json();
        await page.waitForFunction(id=>!document.querySelector('#'+id).disabled,id,{timeout:360000});
        const response=await page.request.get(root+'/api/tb/jobs/'+job.id);
        assert.equal((await response.json()).status,'done');
      }
    }
    const download=await page.request.get(root+'/api/tb/absorption/export');
    assert(download.ok());
    assert((await download.json()).results.length===4);
    await page.screenshot({path:process.argv[2],fullPage:true});
    assert.deepEqual(failures,[]);
    console.log('Absorption browser smoke passed');
  } finally {
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
