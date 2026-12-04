// Exercise the same report and download controls an on-call engineer uses.
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {chromium} = require('playwright');

(async () => {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const args = JSON.parse(Buffer.concat(chunks));
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage();
    await page.goto(args.url);
    await page.getByLabel('站点访问凭据').fill(args.token);
    await page.getByRole('button', {name: '进入', exact: true}).click();
    await page.getByTestId('aidc-nav-tasks').click();
    await page.getByRole('searchbox').fill(args.case);
    await page.locator('.case-row').click();
    if (args.command || args.scope || args.close || args.diagnosis) {
      const panel = page.locator('.conversation-decision');
      await page.getByRole('button',{name:'处置与复验',exact:true}).click();
      if (args.diagnosis) {
        await panel.getByText('按无现场动作结案').click();
        await panel.getByLabel('诊断结论与依据').fill(args.diagnosis);
        const closed = page.waitForResponse(r => r.url().endsWith('/close-diagnosis') && r.request().method() === 'POST');
        await panel.getByRole('button', {name:'确认诊断结案'}).click();
        assert.equal((await (await closed).json()).mode, 'diagnosis');
        await page.getByRole('button', {name:'打开验证报告'}).click();
        await page.locator('.report-body').getByText(/无现场动作/).first().waitFor();
        return;
      }
      if (args.close) {
        const closed = page.waitForResponse(r => r.url().endsWith('/verify') && r.request().method() === 'POST');
        await panel.getByRole('button', {name: '核对独立复验并结案'}).click();
        assert.equal((await (await closed).json()).state, 'closed');
        return;
      }
      const form = args.action ? panel.locator("#proposal-"+args.action) : panel;
      if (args.command) assert.equal(await form.getByLabel('待审批的沙箱命令').innerText(), args.command);
      if (args.scope) await form.getByText('对象 '+args.scope, {exact:false}).waitFor();
      if (args.expected) await form.getByText('预期复验结果 · '+args.expected).waitFor();
      await form.getByRole('button', {name: '审阅并批准'}).click();
      const approved = page.waitForResponse(r => r.url().endsWith('/approve') && r.request().method() === 'POST');
      await form.getByRole('button', {name: '确认批准此动作'}).click();
      const response = await approved;
      const receipt = await response.json();
      assert.equal(response.status(), 200, JSON.stringify(receipt));
      assert.equal(receipt.state, args.state || 'executed', JSON.stringify(receipt));
      await page.locator('.dialog-history [data-event="action.'+(args.state||'executed')+'"]').last().waitFor();
      return;
    }
    await page.getByRole('button', {name: '打开验证报告'}).click();
    await page.locator('.report-body').waitFor();
    const pending = page.waitForEvent('download');
    await page.getByRole('button', {name: '下载 verification.md'}).click();
    const file = await pending;
    assert.equal(file.suggestedFilename(), 'verification.md');
    const hash = createHash('sha256');
    for await (const data of await file.createReadStream()) hash.update(data);
    assert.equal(hash.digest('hex'), args.sha256);
  } finally {
    await browser.close();
  }
})().catch(err => {console.error(err); process.exitCode = 1;});
