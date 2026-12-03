// Run only against the disposable loopback site created by check_settings_workflow.py.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
(async () => {
  const {site, token, endpoint} = JSON.parse(fs.readFileSync(0, 'utf8'));
  assert.equal(new URL(site).hostname,'127.0.0.1');
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:960}});
    const errors = []; page.on('pageerror', e => errors.push(e.message));
    await page.goto(site);
    await page.getByLabel('站点访问凭据').fill(token);
    await page.getByRole('button',{name:'进入',exact:true}).click();
    await page.getByTestId('aidc-nav-models').click();
    await page.getByRole('button',{name:'添加模型连接'}).click();
    await page.getByTestId('settings-model-provider-select-trigger').click();
    await page.getByTestId('settings-model-provider-select-option').click();
    const field = name => page.locator('[data-testid="settings-model-dialog-field-input"][data-variant="'+name+'"]');
    await field('api_base').fill(endpoint);
    await field('api_key').fill('disposable-key');
    await page.getByTestId('settings-model-name-field-input').fill('native-test-model');
    await field('alias').fill('交接测试连接');
    await page.getByRole('button',{name:'确认',exact:true}).click();
    await page.getByText('已保存模型连接。通过工具调用测试后可以启用。').waitFor();
    await page.getByRole('button',{name:'测试工具调用'}).click();
    await page.getByRole('button',{name:'设为默认'}).click();
    await page.getByText('· 站点默认',{exact:false}).first().waitFor();
    await page.getByTestId('settings-nav-button').filter({hasText:'消息渠道'}).click();
    await page.getByText('连接微信和企业微信').click();
    await page.getByLabel('企业微信 Bot ID').fill('loopback-bot');
    await page.getByLabel('机器人 Secret',{exact:true}).fill('disposable-secret');
    await page.getByRole('button',{name:'保存机器人配置'}).click();
    await page.getByText('机器人凭据已保存，可在渠道状态检查网关连接。').waitFor();
    await page.getByTestId('aidc-nav-team').click();await page.getByRole('button',{name:'启用 HyperAgent'}).click();
    await page.getByTestId('aidc-nav-models').click();
    await page.getByText(/HyperAgent · native-test-model/).waitFor();
    assert.deepEqual(errors,[]);
    console.log('Native settings -> model validation and activation -> HyperAgent; WeCom settings saved.');
  } finally {await browser.close();}
})().catch(e => { console.error(e);process.exitCode=1; });
