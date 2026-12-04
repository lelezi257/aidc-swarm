const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');

async function main() {
  const data = JSON.parse(fs.readFileSync(0, 'utf8'));
  assert.equal(new URL(data.url).hostname, '127.0.0.1');
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE});
  const page = await browser.newPage({viewport:{width:1144,height:802}});
  page.setDefaultTimeout(65000);
  const button = name => page.getByRole('button', {name, exact:true});
  const shot = (name, target=page) => target.screenshot({path:path.join(data.output, name+'.png')});
  async function login(target, hash, credential) {
    await target.goto(data.url + '/#' + hash);
    await target.getByText(/首次部署时/).waitFor();
    await target.getByLabel('站点访问凭据').fill(credential);
    await target.getByRole('button',{name:'进入',exact:true}).click();
  }
  async function request(target, credential, route, method='GET') {
    const r = await target.request.fetch(data.url+'/api/'+route, {
      method, headers:{Authorization:'Bearer '+credential},
    });
    return {status:r.status(), body:await r.json()};
  }
  async function connector() {
    await login(page, 'initialization', data.admin);
    await page.getByLabel('模型 API 地址').fill(data.model_endpoint);
    await page.getByLabel('模型 API Key').fill('loopback-only');
    await button('添加 MCP 连接器').click();
    const mcp = page.getByRole('region',{name:'自定义 MCP 连接器'});
    const address = mcp.getByLabel('MCP 服务地址');
    await mcp.getByText('发布只读取证绑定').click();
    await mcp.getByLabel('读取绑定 JSON').fill(JSON.stringify([{
      id:'capacity', method:'inspect_volume', scope:'edge-volume',
      workspace:{kind:'resource', title:'外部存储 · edge-volume',
        fields:{'卷':['content',0,'text','$json','volume'], '已读取字节':['content',0,'text','$json','sample_bytes']}}
    }]));
    async function apply() {
      const pending = page.waitForResponse(r=>r.url().endsWith('/api/site/initialization')&&r.request().method()==='POST');
      await button('保存并启用').click();
      const response = await pending;
      const value = await response.json();
      assert.equal(response.status(), 200, JSON.stringify(value));
      await page.getByText('配置结果已更新').waitFor();
      return value.results['mcp:custom-1'];
    }
    await address.fill(data.endpoint.replace('/mcp','/no-such-path'));
    const unreachable = await apply();
    assert.equal(unreachable.state,'failed');
    await address.fill('http://127.0.0.1:1/mcp');
    const unapproved = await apply();
    assert.match(unapproved.detail,/未获站点许可/);
    await address.fill(data.endpoint);
    const unauthenticated = await apply();
    assert.match(unauthenticated.detail,/拒绝认证/);
    await mcp.getByLabel('MCP 凭据引用').selectOption('AIDC_PACK_TOKEN_STORAGE_READ');
    const success = await apply();
    assert.equal(success.state,'enabled',JSON.stringify(success));
    const before = (await request(page,data.admin,'team')).body.map(x=>x.id);
    assert.equal((await apply()).state,'enabled');
    assert.deepEqual((await request(page,data.admin,'team')).body.map(x=>x.id),before);
    await shot('template');
    await page.getByTestId('aidc-nav-scene').click();
    const card = page.getByTestId('connector-custom-1');
    await card.getByText('外部存储 · edge-volume').waitFor();
    await shot('external-storage');
    const state = await request(page,data.admin,'site/workspace');
    assert.deepEqual(state.body.connectors.map(x=>x.name),['custom-1']);
    return {unreachable, unapproved, unauthenticated, success, connector:state.body.connectors[0]};
  }
  async function takeover() {
    await login(page, '', data.admin);
    await page.getByRole('heading',{name:'等我处理'}).waitFor();
    const positions = await page.evaluate(()=>({
      focus:document.querySelector('.duty-focus').getBoundingClientRect().top,
      notifications:[...document.querySelectorAll('h2')].find(e=>e.textContent.includes('我的值班通知')).getBoundingClientRect().top
    }));
    assert.ok(positions.focus<positions.notifications);
    await shot('duty-home');
    await page.goto(data.url + '/#case/' + data.case);
    await page.getByTestId('aidc-top-duty').click();
    await button('人工接管现场').click();
    await button('恢复审批处置').waitFor();
    const endpoint = 'cases/'+data.case+'/actions/'+data.action;
    const blocked = await request(page,data.admin,endpoint+'/approve','POST');
    assert.equal(blocked.status,403);
    const relief = await browser.newPage();
    try {
      await login(relief,'case/'+data.case,data.relief);
      await relief.getByRole('button',{name:'处置与复验',exact:true}).click();
      assert.equal(await relief.getByRole('button',{name:'审阅接管处置',exact:true}).count(),0);
      const denied = await request(relief,data.relief,endpoint+'/takeover-execute','POST');
      assert.equal(denied.status,403);
    } finally { await relief.close(); }
    await button('处置与复验').click();
    await button('审阅接管处置').click();
    await shot('takeover-confirmation');
    const pending = page.waitForResponse(r=>r.url().endsWith('/takeover-execute'));
    await button('确认执行此固定动作').click();
    const response = await pending;
    const sent = await response.json();
    assert.equal(response.status(),200,JSON.stringify(sent));
    assert.equal(sent.state,'executed');
    await page.getByTestId('aidc-top-duty').click();
    await button('恢复审批处置').click();
    await button('处置与复验').click();
    await page.getByText(/独立复验 · 通过/).waitFor();
    await button('核对独立复验并结案').click();
    await button('交班与报告').click();
    await button('查看工单报告').click();
    await page.locator('.report-body').getByText(/复验通过/).first().waitFor();
    await shot('verified-report');
    const receipt = await request(page,data.admin,'cases/'+data.case);
    const approval=receipt.body.find(e=>e.kind==='action.approved');
    assert.equal(JSON.parse(approval.payload).via,'takeover');
    return {case:data.case, positions, blocked:blocked.status, sent, approval:approval.seq};
  }
  async function investigate() {
    await login(page, 'case/'+data.case, data.admin);
    await button('调查').click();
    const worker = page.locator('.assignment-card').filter({hasText:data.employee});
    await worker.getByRole('button',{name:'补充线索给本任务'}).click();
    const clue = '补充现场线索：原任务继续，只读取同一作业最近两次检查点。';
    await page.locator('#case-message').fill(clue);
    const pending = page.waitForResponse(r=>r.url().endsWith('/assignments/'+data.assignment+'/messages'));
    await button('发送').click();
    const response = await pending;
    const body = await response.json();
    assert.equal(response.status(),200,JSON.stringify(body));
    await page.locator('.dialog-history [data-event="assignment_followup.queued"]').filter({hasText:clue}).waitFor();
    await shot('clue-queued-while-investigating');
    return {case:data.case, delivery:body.id, clue};
  }
  try {
    console.log(JSON.stringify(await ({connector,takeover,investigation:investigate}[data.mode]())));
  } catch (error) {
    await shot('failure').catch(()=>{});
    throw error;
  } finally {
    await browser.close();
  }
}

main().catch(error=>{console.error(error);process.exitCode=1;});
