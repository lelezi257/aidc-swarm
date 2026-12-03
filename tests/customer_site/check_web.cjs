const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

async function run() {
  const {site, token, endpoint, key, model, cleanOnly} = JSON.parse(fs.readFileSync(0, 'utf8'));
  assert.equal(new URL(site).hostname, '127.0.0.1');
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 950}});
    page.setDefaultTimeout(75000);
    await page.goto(site);
    await page.getByLabel('站点访问凭据').fill(token);
    await page.getByRole('button', {name: '进入', exact: true}).click();
    await page.getByText('尚未收到告警或人工委托。').waitFor();
    const headers = {Authorization: 'Bearer ' + token};
    const read = async path => {
      const response = await page.request.get(site + 'api/' + path, {headers});
      assert.equal(response.status(), 200, path);
      return response.json();
    };
    assert.deepEqual(await read('cases'), []);
    assert.deepEqual(await read('team'), []);
    assert.deepEqual(await read('connectors'), []);
    assert.deepEqual(await read('library'), []);
    assert.deepEqual(await read('site/domains'), []);
    assert.deepEqual(await read('models'), {bootstrap: null, profiles: []});
    if (cleanOnly) {
      console.log('Browser verified an empty site');
      return;
    }

    await page.getByTestId('aidc-nav-models').click();
    await page.getByRole('button', {name: '添加模型连接'}).click();
    await page.getByTestId('settings-model-provider-select-trigger').click();
    await page.getByTestId('settings-model-provider-select-option').click();
    const field = name => page.locator('[data-testid="settings-model-dialog-field-input"][data-variant="'+name+'"]');
    await field('api_base').fill(endpoint);
    await field('api_key').fill(key);
    await page.getByTestId('settings-model-name-field-input').fill(model);
    await field('alias').fill('现场演练模型');
    await page.getByRole('button', {name: '确认', exact: true}).click();
    await page.getByText('已保存模型连接。通过工具调用测试后可以启用。').waitFor();
    await page.getByRole('button', {name: '测试工具调用'}).click();
    await page.getByRole('button', {name: '设为默认'}).click();
    await page.getByText(/站点默认/).first().waitFor();

    await page.getByTestId('aidc-nav-team').click();
    await page.getByRole('button', {name: '启用 HyperAgent'}).click();
    for (const [name, specialty] of [
      ['客户现场调查员', '接告警后读取本案的 workload、request-metrics 和 probe-logs。若回执显示期望副本为 0、推理调用失败，依据现场证据提交 restore 提案并等待人工批准。'],
      ['客户业务复验员', '在已批准操作执行后读取本案 live-completion 绑定，实际发起新推理请求。记录 HTTP 状态、生成文本和请求 ID，提交 verification.md 后汇报。']
    ]) {
      await page.getByLabel('姓名').fill(name);
      await page.getByLabel('职责与证据要求').fill(specialty);
      await page.getByRole('button', {name: '发布员工'}).click();
      await page.getByText(name, {exact: true}).waitFor();
    }
    await page.getByTestId('aidc-nav-models').click();
    await page.getByTestId('settings-nav-button').filter({hasText:'站点接入'}).click();
    await page.getByText('customer-inference · 待发布', {exact: true}).click();
    await page.getByLabel('现场调查和处置提案', {exact: true}).selectOption({label:'客户现场调查员'});
    await page.getByLabel('独立业务复验', {exact: true}).selectOption({label:'客户现场调查员'});
    await page.getByRole('button', {name:'核对现场工具并发布'}).click();
    await page.getByText(/必须由不同员工担任/).waitFor();
    await page.getByLabel('独立业务复验', {exact: true}).selectOption({label:'客户业务复验员'});
    await page.getByRole('button', {name:'核对现场工具并发布'}).click();
    await page.getByText('工具发现通过，现场连接已发布').waitFor();
    await page.getByTestId('aidc-rule-operation').locator('option').filter({hasText:'customer-inference / restore'}).waitFor({state:'attached'});
    assert.equal((await read('connectors')).length, 1);
    assert.equal((await read('team')).length, 3);
    assert.deepEqual(await read('cases'), []);
    console.log('Browser configured the model, HyperAgent, two coworkers and verified MCP publication.');
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
