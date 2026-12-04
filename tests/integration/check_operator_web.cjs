// Read-only browser acceptance on an existing site with one actionable and one archived incident.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

async function run() {
  const { AIDC_WEB_URL, AIDC_WEB_TOKEN_FILE, AIDC_WEB_OPEN_CASE, AIDC_WEB_VERIFIED_CASE } = process.env;
  assert(AIDC_WEB_URL && AIDC_WEB_TOKEN_FILE && AIDC_WEB_OPEN_CASE && AIDC_WEB_VERIFIED_CASE);
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE || undefined });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 960 } });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.goto(AIDC_WEB_URL);
    await page.getByLabel('站点访问凭据').fill(fs.readFileSync(AIDC_WEB_TOKEN_FILE, 'utf8').trim());
    await page.getByRole('button', { name: '进入', exact: true }).click();
    await page.getByTestId('aidc-nav-tasks').click();
    await page.getByRole('searchbox').fill(AIDC_WEB_OPEN_CASE);
    await page.locator('.case-row').click();
    await page.getByRole('button',{name:'现场证据',exact:true}).click();
    await page.getByText('追问这条证据', { exact: true }).first().click();
    const prompt = page.locator('.dialog textarea');
    const draft = await prompt.inputValue();
    assert(draft.includes('回执'));
    await page.getByRole('button', { name: '调查', exact: true }).click();
    await page.getByRole('button', { name: '查看本次员工轨迹' }).first().click();
    await page.getByTestId('aidc-worker-trace').waitFor();
    await page.locator(".case-switcher > summary").click();
    await page.locator('.queue-item[data-variant="' + AIDC_WEB_VERIFIED_CASE + '"]').click();
    assert.equal(await prompt.inputValue(), '');
    await page.getByRole('button', { name: '交班与报告' }).click();
    await page.getByRole('button', { name: '查看工单报告' }).click();
    const report = page.locator('.report-body');
    assert((await report.innerText()).includes('确认复验通过'));
    const link = report.getByRole('button', { name: /^记录 \d+$/ }).first();
    const seq = (await link.innerText()).match(/\d+/)[0];
    await link.click();
    assert(await page.locator('#event-' + seq).getAttribute('open') !== null);
    await page.locator('.queue-item[data-variant="' + AIDC_WEB_OPEN_CASE + '"]').click();
    await page.getByRole('button', { name: '查看本次员工轨迹' }).first().waitFor();
    assert.equal(await prompt.inputValue(), draft);
    await page.getByTestId('aidc-nav-models').click();
    await page.getByTestId('settings-nav-button').filter({hasText:'消息渠道'}).click();
    await page.getByText('连接微信和企业微信', {exact:true}).click();
    await page.getByLabel('企业微信 Bot ID').waitFor();
    if (process.env.AIDC_WEB_NATIVE_GATEWAY === '1') {
      await page.getByRole('heading', {name:'WorkSwarm 消息网关'}).waitFor();
      for (const channel of ['xiaoyi', 'feishu', 'dingtalk', 'telegram', 'discord', 'slack']) {
        const card = page.locator('[data-testid="settings-channels-panel-channel"][data-variant="' + channel + '"]');
        await card.waitFor();
      }
      await page.locator('[data-testid="settings-channels-panel-configure-btn"][data-variant="telegram"]').click();
      await page.getByRole('dialog').locator('input[type=password]').waitFor();
      if (process.env.AIDC_WEB_ISOLATED_GATEWAY === '1') {
        const rpc = async (method, data) => {
          const response = await page.request.post(AIDC_WEB_URL + '/api/site/native-channels/channel.telegram.' + method, {
            headers: {Authorization: 'Bearer ' + fs.readFileSync(AIDC_WEB_TOKEN_FILE, 'utf8').trim()}, data,
          });
          assert(response.ok(), 'Native gateway HTTP ' + response.status());
          return response.json();
        };
        const initial = await rpc('get_conf', {});
        assert(!initial.config.bot_token && !initial.config.enabled, 'Isolated empty Telegram account required');
        try {
          const field = page.getByRole('dialog').locator('input[type=password]');
          await field.fill('000000:' + require('node:crypto').randomBytes(16).toString('hex'));
          await page.getByRole('dialog').getByRole('button', {name:'保存', exact:true}).click();
          await page.getByRole('dialog').waitFor({state:'hidden'});
          const saved = await rpc('get_conf', {});
          assert.equal(saved.config.bot_token, '••••••••');
          assert.equal(saved.config.enabled, false);
          await page.locator('[data-testid="settings-channels-panel-channel"][data-variant="telegram"]')
            .getByTestId('settings-channels-panel-account-edit-btn').click();
          await field.waitFor();
          assert.equal(await field.inputValue(), '••••••••');
        } finally {
          const current = await rpc('get_conf', {});
          const restored = await rpc('set_conf', {params:initial.config, revision:current.revision});
          assert.deepEqual(restored.config, initial.config);
        }
      }
      await page.getByRole('dialog').getByRole('button', {name:'取消', exact:true}).click();
    }
    await page.getByTestId('settings-nav-button').filter({hasText:'站点接入'}).click();
    await page.getByRole('heading', {name:'值班与通知'}).waitFor();
    assert.deepEqual(errors, []);
    console.log('Verified case navigation, wire evidence, employee trace, report links, drafts and site settings.');
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
