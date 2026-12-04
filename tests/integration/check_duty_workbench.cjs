// Invoked by check_duty_workbench.py against a fresh loopback workbench.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

async function run() {
  const { url, operator, relief, observer, cases, artifacts, mode, model_endpoint, takeover_drill } = JSON.parse(fs.readFileSync(0, 'utf8'));
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
  const errors = [];

  const button = (page, name) => page.getByRole('button', { name, exact: true });
  const timeline = (page, kind) => page.locator('.dialog-history [data-event="' + kind + '"]');
  const recommend = (page, name) => button(page.getByTestId('aidc-next-step'), name);
  const screenshot = (page, name) => page.screenshot({ path: path.join(artifacts, name + '.png') });
  const nav = (page, section) => page.getByTestId('aidc-nav-' + section);
  const header = (page, title) => page.getByRole('heading', { name: title });
  const notify = (stage) => console.log(stage);
  async function login(credential, width = 1360) {
    const page = await browser.newPage({ viewport: { width, height: 896 }, acceptDownloads: true });
    page.on('pageerror', error => errors.push(error.message));
    page.setDefaultTimeout(95000);
    await page.goto(url);
    await page.getByLabel('站点访问凭据').fill(credential);
    await button(page, '进入').click();
    await header(page, '值班首页').waitFor();
    return page;
  }

  async function open(page, caseId, next) {
    await nav(page, 'home').click();
    const priority = page.locator('.duty-focus-row').filter({ hasText: caseId.slice(0, 12) });
    await button(priority, next).click();
    await page.waitForURL('**/#case/' + caseId);
  }

  async function ask(page, text) {
    if (text) await page.locator('#case-message').fill(text);
    await button(page, '发送').click();
  }

  async function handoff(page, note) {
    await button(page, '交班与报告').click();
    const details = page.locator('.duty-card');
    if ((await details.getAttribute('open')) === null) await details.locator('summary').click();
    await page.getByLabel('接班成员').selectOption('relief');
    await page.getByLabel('交班说明').fill(note);
    await button(page, '发起交班').click();
    await timeline(page, 'case.handoff_offered').last().waitFor();
  }

  async function restartSite(page, name) {
    fs.writeFileSync(path.join(artifacts, name + '.restart'), '');
    await page.waitForFunction(async () => {
      // The test controller restarts the process outside the browser. Wait until the replacement is healthy.
      try { return (await fetch('/api/me', {cache:'no-store'})).status === 401; }
      catch { return false; }
    }, null, {timeout:30000, polling:500});
    for (let i = 0; i < 120 && !fs.existsSync(path.join(artifacts, name + '.restarted')); i++) {
      await new Promise(resolve => setTimeout(resolve, 250));
    }
    assert.ok(fs.existsSync(path.join(artifacts, name + '.restarted')), 'Expected a new Swarm process');
    await page.reload();
    await page.getByLabel('站点访问凭据').fill(operator);
    await button(page, '进入').click();
    await header(page, 'HyperAgent · 运维总控').waitFor();
  }

  async function configure(page, activate) {
    await page.goto(url + '#initialization');
    const save = button(page, '保存并启用');
    await save.waitFor();
    if (!activate) {
      assert.equal(await page.getByLabel('模型 ID').inputValue(), 'deepseek-chat');
      await page.getByLabel('模型 ID').fill('wiretest');
      await page.getByLabel('模型 API 地址').fill(model_endpoint);
      await page.getByLabel('模型 API Key').fill('fixture-only');
      const connector = page.getByRole('region', {name:'Kubernetes 连接器',exact:true});
      await connector.getByRole('checkbox', {name:'启用 Kubernetes'}).check();
      await connector.getByLabel('预登记现场连接').selectOption('workload-observation');
      await page.getByLabel('启用 Alertmanager Webhook').check();
      await page.getByLabel('已登记告警来源').selectOption('duty-monitor');
      assert.equal(await page.getByLabel('告警接单方式').inputValue(), 'observe');
      await button(page,'添加接单规则').click();
      await page.getByLabel('接单规则名称').fill('检查点停滞');
      await page.getByLabel('匹配值').fill('TrainingCheckpointStalled');
      await button(page,'添加接单规则').click();
      await page.getByLabel('接单规则名称').last().fill('推理请求失败');
      await page.getByLabel('匹配值').last().fill('InferenceRequestFailed');
      await page.getByLabel('配置兜底与超时升级').check();
      await page.getByLabel('主班', {exact:true}).selectOption('operator');
      await page.getByLabel('升级接收人').selectOption('relief');
    } else {
      await page.getByLabel('告警接单方式').selectOption('auto');
    }
    const saved = page.waitForResponse(response=>response.url().endsWith('/api/site/initialization') &&
      response.request().method()==='POST');
    await save.click();
    const response = await saved;
    const result = await response.json();
    assert.equal(result.results.ingress.state, 'enabled');
    assert.equal(result.results.team.state, 'enabled');
    assert.equal(result.results['mcp:kubernetes'].state, 'enabled');
    assert.equal(result.template.ingress.admission, activate?'auto':'observe');
    assert.equal(result.template.recovery, 'approval');
    await screenshot(page, activate?'auto-config':'observe-config');
  }

  async function assertArchive(page, service) {
    await button(page, '打开验证报告').click();
    const report = page.locator('.report-body');
    await report.waitFor();
    const sourceRecord = report.getByRole('button', { name: /^记录 \d+$/ }).first();
    const recordSeq = (await sourceRecord.innerText()).match(/\d+/)[0];
    await sourceRecord.click();
    await page.locator('#event-' + recordSeq + '[open]').waitFor();
    assert.match(await report.innerText(), /relief.*确认复验通过/s);
    const reportDownload = page.waitForEvent('download');
    await button(page, '下载工单报告').click();
    assert.equal((await reportDownload).suggestedFilename(), cases[service] + '.md');
    const attached = page.waitForEvent('download');
    await button(page, '下载 verification.md').click();
    const file = await attached;
    assert.match(fs.readFileSync(await file.path(), 'utf8'), /独立复验/);
    await screenshot(page, service + '-archive');
    await ask(page, '请解释归档证据从哪里来。');
    await page.locator('.dialog-history .agent-message').getByText('归档证据解释：已读取签收时保存的独立复验回执。').last().waitFor();
  }

  try {
    const oncall = await login(operator);
    if (mode === 'configure' || mode === 'enable-auto') {
      await configure(oncall, mode === 'enable-auto');
      return;
    }
    if (mode === 'promote') {
      const pending = oncall.getByRole('region', {name:'告警接单记录'});
      await pending.getByText(/监控告警 · InferenceRequestFailed/).waitFor();
      await screenshot(oncall, 'observed-before-case');
      await button(pending,'交给 HyperAgent').click();
      await oncall.waitForURL('**/#case/OPS-*');
      return;
    }
    const next = await login(relief);
    const readOnly = await login(observer, 1144);
    await screenshot(oncall, 'duty-home');
    for (const service of ['inference', 'training']) {
      const caseId = cases[service];
      await open(oncall, caseId, '认领告警');
      await oncall.locator('.page-head').getByText(/负责人 operator/).waitFor();
      await oncall.getByLabel('协作成员 ID').fill('observer');
      await oncall.getByLabel('本案权限').selectOption('view');
      const sharing = oncall.waitForResponse(response => response.url().includes('/members/observer')
          && response.request().method() === 'PUT');
      await button(oncall, '更新成员权限').click();
      assert.equal((await sharing).status(), 200);
      assert.equal((await readOnly.request.post(url + '/api/cases/' + caseId + '/verify',
        { headers: { Authorization: 'Bearer ' + observer } })).status(), 403);
      await timeline(oncall, 'delegation.queued').first().waitFor();
      await timeline(oncall, 'evidence.collected').first().waitFor();
      if (service === 'inference') {
        const attention = timeline(oncall, 'attention.requested');
        await attention.getByText('请确认当前是否有计划停机。').waitFor();
        await restartSite(oncall, 'inference-pending-clue');
        await attention.getByText('请确认当前是否有计划停机。').waitFor();
        await screenshot(oncall, 'inference-attention-after-restart');
        const assignment = (await (await oncall.request.get(url+'/api/cases/'+caseId+'/assignments',
          {headers:{Authorization:'Bearer '+operator}})).json())[0];
        const denied = await readOnly.request.post(url+'/api/cases/'+caseId+'/assignments/'+assignment.id+'/messages',
          {headers:{Authorization:'Bearer '+observer},data:{key:'cannot-edit',text:'不得修改原任务'}});
        assert.equal(denied.status(),403);
        await button(attention, '回复这项待办').click();
        await ask(oncall, '值班线索：确认没有计划停机。');
        await timeline(oncall,'assignment_followup.queued').getByText('值班线索：确认没有计划停机。').waitFor();
        await attention.getByText('已收到答复').waitFor();
      }
      await timeline(oncall, 'action.proposed').first().waitFor();
      const dialog = oncall.locator('.dialog-history');
      await button(dialog, '查看这次派工轨迹').first().click();
      await oncall.getByTestId('aidc-worker-trace').waitFor();
      assert.match(await oncall.getByTestId('aidc-worker-trace').innerText(), service === 'training' ? /Slurm 调查员/ : /推理调查员/);
      const experience = oncall.getByTestId('aidc-experience-trace');
      for (const asset of ['read-the-case', 'verify-business-recovery']) {
        const record = experience.locator('summary').filter({ hasText: new RegExp(asset + '.*有读取记录') });
        await record.waitFor();
        await record.click();
        await experience.locator('details[open]').getByText(/read_case_experience/).last().waitFor();
      }
      const evidence = timeline(oncall, 'evidence.collected').first();
      const sequence = await evidence.getAttribute('data-seq');
      await button(evidence, '查看证据 #' + sequence).click();
      const card = oncall.locator('#evidence-' + sequence);
      assert.equal(await card.evaluate(node => node === document.activeElement), true);
      await button(card, '追问这条证据').click();
      assert.match(await oncall.locator('#case-message').inputValue(), new RegExp('第 ' + sequence + ' 条回执'));
      await ask(oncall);
      await dialog.getByText(new RegExp('证据解释：已读取回执 #' + sequence)).waitFor();
      assert.match(await dialog.getByText(/证据解释/).last().innerText(),
        service === 'training' ? /slurm\/job\// : /aidc-duty-[a-z0-9-]+\/inference/);
      await screenshot(oncall, service + '-evidence');
      notify(service + ': HyperAgent dispatched, worker and evidence links work, follow-up returned.');

      await nav(readOnly, 'tasks').click();
      await readOnly.getByRole('searchbox').fill(caseId);
      await readOnly.locator('.case-row').click();
      await recommend(readOnly, '查看待批方案').click();
      assert.equal(await button(readOnly, '审阅并批准').count(), 0);
      assert.equal(await button(readOnly, '发送').isDisabled(), true);
      await recommend(oncall, '审阅待批处置').click();
      let proposal = oncall.locator('.conversation-decision .option[id^="proposal-"]');
      if (takeover_drill && service === 'training') {
        const old = (await proposal.getAttribute('id')).slice('proposal-'.length);
        await oncall.getByText('调整调查目标', { exact: true }).first().click();
        await oncall.getByLabel('新的调查目标').fill('保持原 Slurm 作业，重新确认停滞检查点和本次续训目标。');
        await button(oncall, '提交新调查目标').click();
        await timeline(oncall, 'case.replanned').waitFor();
        const stale = await oncall.request.post(url+'/api/cases/'+caseId+'/actions/'+old+'/approve',
          {headers:{Authorization:'Bearer '+operator}});
        assert.equal(stale.status(),200);
        assert.equal((await stale.json()).state,'expired');
        assert.equal(await button(proposal, '审阅并批准').count(), 0);
        assert.match(await proposal.innerText(), /已过期/);
        await proposal.getByText('重新提案', { exact: true }).click();
        await proposal.getByLabel('刚核实的现场情况').fill('再次核对同一停滞作业与检查点，本次只安排原作业续训。');
        await button(proposal, '提交新提案').click();
        proposal=oncall.locator('.conversation-decision .option[id^="proposal-"]').last();
        await button(proposal, '审阅并批准').waitFor();
        assert.notEqual((await proposal.getAttribute('id')).slice('proposal-'.length),old);
        await screenshot(oncall, 'training-replanned');
      }
      const actionId = (await proposal.getAttribute('id')).slice('proposal-'.length);
      await proposal.getByText('查看独立复验条件', { exact: true }).click();
      assert.match(await proposal.locator('.verification-contract').innerText(),
        service === 'training' ? /observed_recovery.*true/ : /status.*200/);
      await button(proposal, '审阅并批准').click();
      const unknown = service === 'training';
      if (unknown) {
        await button(oncall, '确认批准此动作').click();
        await timeline(oncall, 'action.proposed').first().waitFor();
        if(takeover_drill){
          const journal=path.join(artifacts,'training-written.ready');
          for(let i=0;i<80&&!fs.existsSync(journal);i++)await new Promise(resolve=>setTimeout(resolve,250));
          assert.ok(fs.existsSync(journal),'Slurm must write its receipt before takeover');
          await button(oncall,'人工接管').click();
          await button(oncall.locator('#case-duty'),'人工接管现场').click();
          await timeline(oncall,'site.takeover').last().waitFor();
          const blocked = await oncall.request.post(url+'/api/cases/'+caseId+'/actions/'+actionId+'/approve',
            {headers:{Authorization:'Bearer '+operator}});
          assert.equal(blocked.status(),403);
          assert.match((await blocked.json()).detail,/接管/);
          await screenshot(oncall,'training-takeover-before-receipt');
        }
        await restartSite(oncall, 'training-unknown-action');
        await timeline(oncall, 'action.unknown').waitFor();
        await screenshot(oncall, 'training-unknown-after-restart');
      } else {
        const approve = oncall.waitForResponse(response => response.url().endsWith('/' + actionId + '/approve')
            && response.request().method() === 'POST');
        await button(oncall, '确认批准此动作').click();
        const approval = await approve;
        assert.equal(approval.status(), 200, await approval.text());
        assert.equal((await approval.json()).state, 'executed');
        await timeline(oncall, 'action.executed').waitFor();
      }
      await handoff(oncall, unknown ? '执行回执未知，接班后按记录的原编号核查，不要重发。' : '副本已经恢复。请再用独立请求验收。');
      await open(next, caseId, '确认接班');
      if (unknown) {
        await next.getByText('待核查原动作，不得重发 · ACT-' + actionId.slice(0, 10).toUpperCase(), { exact: true }).waitFor();
        await screenshot(next, 'training-handoff-unknown');
      }
      await button(next.locator('#case-duty'), '确认接班').click();
      await timeline(next, 'case.handed_off').waitFor();
      if (unknown) {
        if(takeover_drill){
          await button(next, '人工接管').click();
          await button(next.locator('#case-duty'), '恢复审批处置').waitFor();
          await screenshot(next,'training-takeover-after-handoff');
        }
        await recommend(next, '按原动作编号核查').click();
        const approval = button(next, '审阅并批准');
        assert.equal(await approval.count(), 0);
        const reconcile = next.waitForResponse(response => response.url().endsWith('/' + actionId + '/reconcile')
            && response.request().method() === 'POST');
        await button(next, '按原动作编号核查现场').click();
        const result = await reconcile;
        assert.equal(result.status(), 200, await result.text());
        assert.equal((await result.json()).state, 'executed');
        await timeline(next, 'action.executed').waitFor();
        if(takeover_drill){
          await screenshot(next,'training-reconciled-during-takeover');
          await button(next, '人工接管').click();
          await button(next.locator('#case-duty'), '恢复审批处置').click();
          await timeline(next,'site.takeover').nth(1).waitFor();
        }
      }
      notify(service + ': approval and handoff through two actual logins.');
      await recommend(next, '核对独立复验').waitFor();
      await recommend(next, '核对独立复验').click();
      const verification = next.getByRole('button', { name: /核对复验回执 #/ });
      await verification.click();
      await next.locator('.receipt-card:focus').waitFor();
      await screenshot(next, service + '-verification');
      await button(next, '处置与复验').click();
      const signed = next.waitForResponse(response => response.url().endsWith('/verify')
          && response.request().method() === 'POST');
      await button(next, '核对独立复验并结案').click();
      const result = await signed;
      assert.equal(result.status(), 200, await result.text());
      assert.equal((await result.json()).accepted_by, 'relief');
      await assertArchive(next, service);
      notify(service + ': independent verification, signed archive and attachment downloads passed.');
    }
    const thread = next.locator('.dialog');
    for (const [width, height] of [[1144, 802], [390, 844]]) {
      await next.setViewportSize({ width, height });
      await next.evaluate(() => window.scrollTo(0, 0));
      const region = await thread.boundingBox();
      const viewport = await next.evaluate(() => {
        const scrollWidth = document.documentElement.scrollWidth;
        const overflowing = [...document.querySelectorAll('#root *')].filter(node => {
          const bounds = node.getBoundingClientRect();
          return bounds.width && bounds.right > innerWidth + 1 && getComputedStyle(node).position !== 'absolute';
        }).slice(0, 12).map(node => [node.tagName, node.getAttribute('class'), Math.round(node.getBoundingClientRect().right)]);
        return { scrollWidth, overflowing };
      });
      assert.ok(viewport.scrollWidth <= width, 'horizontal overflow at ' + width + 'px: ' + JSON.stringify(viewport));
      assert.ok(Math.abs(region.y + region.height - height) <= 2, 'chat and composer should fill the viewport');
    }
    await next.setViewportSize({ width: 1360, height: 896 });
    await next.locator('#case-message').fill('训练工单待发草稿');
    await next.locator('.case-switcher > summary').click();
    await next.locator('.queue-item[data-variant="' + cases.inference + '"]').click();
    assert.equal(await next.locator('#case-message').inputValue(), '');
    await next.locator('.queue-item[data-variant="' + cases.training + '"]').click();
    assert.equal(await next.locator('#case-message').inputValue(), '训练工单待发草稿');
    assert.deepEqual(errors, []);
    notify('Mobile layout, report links and per-case chat drafts passed.');
  } catch (error) {
    await Promise.all(browser.contexts().flatMap(context => context.pages()).map(async (page, i) => {
      await screenshot(page, 'failure-' + i);
      fs.writeFileSync(path.join(artifacts, 'browser-' + i + '.txt'), await page.locator('body').innerText());
    }));
    throw error;
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
