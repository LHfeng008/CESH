const {chromium}=require('../../control_center/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({channel:'msedge'});
 try{
 const page=await browser.newPage({viewport:{width:1366,height:768}});
 await page.goto('http://127.0.0.1:8000');
 await page.locator('#market option').first().waitFor({state:'attached'});
 await page.locator('#market').selectOption({label:'BinanceSpot · BinanceSpot/BTCUSDT'});
 await page.locator('#load').click();
 await page.waitForFunction(()=>document.querySelector('#quote').textContent.includes('根已确认'));
 await page.locator('#run').click();
 await page.waitForFunction(()=>document.querySelector('#summary').textContent.includes('期末盯市权益'));
 console.log(await page.locator('#summary').innerText());
 await page.screenshot({path:'artifacts/screenshots/research.png',fullPage:true});
 } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
