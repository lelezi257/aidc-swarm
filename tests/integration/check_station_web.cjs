const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

async function check() {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  const {site, token, model, endpoint, key, candidate, source, sandbox, output, mode, deadEndpoint} = input;
  assert.equal(new URL(site).hostname, '127.0.0.1');
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined});
  const page = await browser.newPage({viewport: {width: 1460, height: 1000}});
  let stage = '打开空站的初始化页';
  try {
    page.setDefaultTimeout(65000);
    await page.goto(site + '#initialization');
    await page.getByLabel('站点访问凭据').fill(token);
    await page.getByRole('button', {name: '进入', exact: true}).click();
    await page.getByRole('heading', {name: '站点初始化', exact: true}).first().waitFor();
    const headers = {Authorization: 'Bearer ' + token};
    async function read(path) {
      const response = await page.request.get(site + 'api/' + path, {headers});
      assert.equal(response.status(), 200, path);
      return response.json();
    }
    async function save(panel = page, label = '保存并启用') {
      const response = page.waitForResponse(r => r.url().includes('/api/site/initialization') && r.request().method() === 'POST');
      await panel.getByRole('button', {name: label, exact: true}).click();
      const received = await response;
      assert.equal(received.status(), 200, JSON.stringify(await received.json()));
      await panel.getByText('配置结果已更新').waitFor();
      return received.json();
    }
    if (mode === 'policy') {
      await page.getByLabel('恢复策略').selectOption('preauthorized');
      const result = await save();
      assert.equal(result.template.recovery, 'preauthorized');
      console.log(JSON.stringify({policy: result.template.recovery}));
      return;
    }
    if (mode === 'classify') {
      await page.getByTestId('aidc-nav-scene').click();
      const connector = page.getByTestId('connector-kubernetes');
      await connector.locator(':scope > details > summary').click();
      const row = connector.locator('.inventory-tool').filter({hasText: 'probe_logs'});
      await row.getByText('整理类别', {exact: true}).click();
      await row.getByRole('button', {name: '让模型建议'}).click();
      const suggestion = await row.getByText(/^模型建议 .+请确认后保存。$/).innerText();
      await row.getByLabel('probe_logs 显示类别').selectOption('observation');
      await row.getByRole('button', {name: '保存类别'}).click();
      await row.getByText('类别已保存').waitFor();
      const current = await read('site/workspace');
      const tool = current.connectors[0].tools.find(t => t.name === 'probe_logs');
      assert.equal(tool.category, 'observation'); assert.equal(tool.category_source, 'operator');
      assert.equal(tool.access, 'read');
      console.log(JSON.stringify({suggestion, tool}));
      return;
    }
    if (mode !== 'resume') {
    for (const name of ['team', 'cases', 'connectors', 'library']) assert.deepEqual(await read(name), [], name);
    assert.deepEqual((await read('site/workspace')).connectors, []);
    assert.deepEqual((await read('models')).profiles, []);
    assert.equal(await page.getByLabel('模型 ID').inputValue(), 'deepseek-chat');
    assert.equal(await page.getByLabel('模型 API Key').inputValue(), '');
    }
    const title = sandbox ? 'ADX' : 'Kubernetes';
    const name = sandbox ? 'adx' : 'kubernetes';
    const connection = page.getByRole('region', {name: title + ' 连接器', exact: true});
    await connection.getByRole('checkbox', {name: '启用 ' + title}).check();
    if (mode === 'resume') {
      assert.equal((await read('site/workspace')).connectors[0].name, name);
    } else if (sandbox) {
      await page.getByLabel('由模板设置默认模型').uncheck();
    } else {
      await page.getByLabel('模型 ID').fill(model);
      await page.getByLabel('模型 API 地址').fill(endpoint);
      await page.getByLabel('模型 API Key').fill(key);
      await page.getByLabel('启用 Alertmanager Webhook').check();
      await page.getByLabel('已登记告警来源').selectOption(source);
      await page.getByLabel('通知渠道').selectOption('site');
      await page.getByLabel('设置首个值班时段').check();
      await page.getByLabel('主班', {exact: true}).selectOption('operator');
      await page.getByLabel('升级接收人').selectOption('backup');
      await page.getByLabel('升级时限（分钟）').fill('1');
    }
    if (sandbox) {
      stage = '提交不可达的 ADX 地址';
      await connection.getByLabel('MCP 服务地址', {exact: true}).fill(deadEndpoint || 'http://127.0.0.1:18874/closed');
      const failed = await save();
      assert.equal(failed.results['mcp:adx'].state, 'failed');
      assert.equal((await read('site/workspace')).connectors.length, 0);
      assert.equal(await connection.getByText('配置失败').count(), 1);
    }
    await connection.getByLabel('预登记现场连接').selectOption(candidate);
    if (!sandbox && mode !== 'read-only') await connection.getByLabel('连接用途', {exact: false}).selectOption('recovery');
    stage = '启用模板并重复应用以验证幂等';
    const configured = await save();
    assert.equal(configured.results['mcp:' + name].state, 'enabled');
    assert.equal(configured.results.model.state, sandbox ? 'disabled' : 'enabled');
    assert.equal(configured.template.model.api_key, '');
    const first = await read('team');
    if (!sandbox) {
      assert.equal(first.length, 3);
      assert.equal(first.filter(employee => employee.chief).length, 1);
    }
    const repeat = await save();
    assert.equal(repeat.results['mcp:' + name].state, 'enabled');
    assert.deepEqual((await read('team')).map(row => row.id), first.map(row => row.id));
    if (!sandbox) assert.equal((await read('models')).profiles.length, 1);
    assert.equal((await read('library')).length, 9);
    if (!sandbox) assert.equal((await read('duty/shifts')).shifts.length, 1);
    if (output) await page.screenshot({path: output + '/template.png', fullPage: true});
    stage = '核对工具发现和现场读取';
    await page.getByTestId('aidc-nav-scene').click();
    const inventory = page.getByTestId('site-workspace');
    const published = inventory.getByTestId('connector-' + name);
    await published.getByText('工具发现 · 成功').waitFor();
    await published.getByText(sandbox ? '沙箱状态' : '工作负载', {exact: true}).waitFor();
    await published.locator(':scope > details > summary').click();
    await published.getByText(sandbox ? 'sandbox_info' : 'workload_status', {exact: true}).waitFor();
    const workspace = await read('site/workspace');
    const sources = workspace.connectors.map(c => c.name);
    assert.deepEqual(sources, [name]);
    assert.ok(workspace.connectors[0].readings.some(r => r.state === 'verified'));
    if (sandbox) {
      assert.equal(workspace.alert.enabled, false);
      assert.ok(workspace.connectors[0].readings.some(r => r.fields['沙箱 ID'] === sandbox));
      assert.equal(await inventory.getByText('工作负载', {exact: true}).count(), 0);
      stage = '单项禁用再重新启用 ADX';
      await inventory.getByRole('button', {name: '配置连接器'}).click();
      const editor = page.locator('.station-editor');
      await editor.getByLabel('选择要修改的连接').selectOption('adx');
      await editor.getByLabel('启用 ADX').uncheck();
      assert.equal((await save(editor, '保存这项连接器')).results['mcp:adx'].state, 'disabled');
      assert.deepEqual((await read('site/workspace')).connectors, []);
      await editor.getByLabel('启用 ADX').check();
      assert.equal((await save(editor, '保存这项连接器')).results['mcp:adx'].state, 'enabled');
      await page.getByTestId('aidc-nav-scene').click();
      await inventory.getByText('沙箱状态', {exact: true}).waitFor();
    }
    if (output) await page.screenshot({path: output + '/workspace.png', fullPage: true});
    console.log(JSON.stringify({station: name, startedEmpty: mode !== 'resume', connector: workspace.connectors[0],
      assetCounts: {skills: (await read('library')).filter(a => a.kind === 'skill').length,
        knowledge: (await read('library')).filter(a => a.kind === 'memory').length},
      employeeCount: first.length, reappliedWithoutDuplicates: true, singleEdit: !!sandbox, failedThenRetried: !!sandbox}));
  } catch (error) {
    console.error('Failed stage:', stage);
    if (output) await page.screenshot({path: output + '/failure.png', fullPage: true}).catch(() => {});
    throw error;
  } finally {
    await browser.close();
  }
}
check().catch(error => {console.error(error); process.exitCode = 1;});
