const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

async function main() {
  const data = JSON.parse(fs.readFileSync(0, 'utf8'));
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
  const page = await browser.newPage({ viewport: { width: 1144, height: 802 } });
  try {
    const button = (name) => page.getByRole('button', { name, exact: true });
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    page.setDefaultTimeout(65000);
    await page.goto(data.url);
    await page.getByLabel('站点访问凭据').fill(data.credential);
    await button('进入').click();
    await page.getByRole('heading', { name: '值班首页' }).waitFor();
    await page.goto(data.url + '/#case/' + data.caseId);
    await button('处置与复验').click();
    await button('记录人工核查').click();
    await page.getByLabel('外部记录编号或链接').fill(data.source);
    await page.getByLabel('人工核查依据').fill(data.reason);
    await page.screenshot({ path: path.join(data.output, 'manual-review.png') });
    await button('保存人工核查').click();
    await page.getByText(/已记录人工核查/).waitFor();
    await button('按原动作编号核查现场').click();
    await page.getByText(/独立复验 · 通过/).waitFor();
    await button('核对独立复验并结案').click();
    await button('交班与报告').click();
    await button('查看工单报告').click();
    const report = page.locator('.report-body');
    await report.getByText(/已取得执行回执/).waitFor();
    assert.match(await report.innerText(), /复验通过/);
    assert.ok((await report.innerText()).includes(data.actionId));
    await page.screenshot({ path: path.join(data.output, 'signed-report.png') });
    assert.deepEqual(errors, []);
    console.log('ordinary relief operator: Web manual note, journal reconciliation, auto-verification and archived report PASS');
  } catch (error) {
    await page.screenshot({path: path.join(data.output, 'failure.png'), fullPage: true}).catch(() => {});
    throw error;
  } finally {
    await browser.close();
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
