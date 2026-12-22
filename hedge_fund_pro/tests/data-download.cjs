const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const { chromium } = require('../../control_center/node_modules/playwright');

async function main() {
  const browser = await chromium.launch({ channel: 'msedge' });
  try {
    const page = await browser.newPage({ viewport: { width: 694, height: 1174 } });
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    page.on('response', (response) => {
      if (!response.ok()) errors.push(response.status() + ' ' + response.url());
    });
    await page.goto('http://127.0.0.1:8000/data');
    await page.locator('.dataPanels table tbody tr').first().waitFor();
    await page.getByRole('button', { name: '重新检查' }).click();
    await page.getByRole('button', { name: '重新检查' }).waitFor();
    assert.match(await page.locator('.dataPanels dl').innerText(), /cesh.sqlite3/);
    await page.getByLabel('搜索币种').fill('BTCUSDT');
    await page.getByLabel('交易所').selectOption('BinanceSpot');
    await page.getByLabel('交易标的').selectOption('BinanceSpot/BTCUSDT');
    await page.getByLabel('最多导出记录数').fill('25');
    for (const [label, filename, prefix, expected] of [
      ['下载 K 线 CSV', 'cesh-candles.csv', 'source,market_id,event_utc_us', 25],
      ['下载覆盖清单 CSV', 'cesh-coverage.csv', 'source,market_id,records', await page.locator('tbody tr').count()],
    ]) {
      const pending = page.waitForEvent('download');
      await page.getByRole('button', { name: label }).click();
      const download = await pending;
      assert.equal(download.suggestedFilename(), filename);
      const lines = (await fs.readFile(await download.path(), 'utf8')).trim().split(/\r?\n/);
      assert.ok(lines.shift().startsWith(prefix));
      assert.equal(lines.length, expected);
      if (filename.includes('candles')) {
        assert.ok(lines.every(line => line.startsWith('BinanceSpot,BinanceSpot/BTCUSDT,')));
      }
      console.log(filename + ': ' + expected + ' data rows');
    }
    assert.deepEqual(errors, []);
    await page.screenshot({ path: 'artifacts/screenshots/10-data.png', fullPage: true });
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
