const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

async function run() {
  const {site, caseId, operator, backup, observer, mode, directory} = JSON.parse(fs.readFileSync(0, 'utf8'));
  assert.equal(new URL(site).hostname, '127.0.0.1');
  assert.match(caseId, /^OPS-[a-f0-9]{32}$/);
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined});
  try {
    async function open(token, path = '#case/' + caseId) {
      const page = await browser.newPage({viewport: {width: 1460, height: 980}});
      page.setDefaultTimeout(55000);
      await page.goto(site + path);
      await page.getByLabel('站点访问凭据').fill(token);
      await page.getByRole('button', {name: '进入', exact: true}).click();
      return page;
    }
    async function read(page, path, token) {
      const response = await page.request.get(site + 'api/' + path, {headers: {Authorization: 'Bearer ' + token}});
      assert.equal(response.status(), 200, path);
      return response.json();
    }
    async function wait(check, label, seconds = 210) {
      const until = Date.now() + seconds * 1000;
      while (Date.now() < until) {
        const value = await check();
        if (value) return value;
        await new Promise(resolve => setTimeout(resolve, 1700));
      }
      throw Error('Timed out: ' + label);
    }
    const page = await open(operator, mode === 'approve' ? '#home' : undefined);
    const events = () => read(page, 'cases/' + caseId, operator);
    const find = async (kind, condition = () => true) =>
      (await events()).find(row => row.kind === kind && condition(JSON.parse(row.payload)));
    async function duty(tabPage) {
      await tabPage.getByRole('button', {name: '交班与报告', exact: true}).click();
      const panel = tabPage.locator('.duty-card');
      await panel.locator(':scope > summary').click();
      return panel;
    }
    async function openActions(tabPage) {
      const panel = tabPage.locator('.conversation-decision');
      if (!await panel.evaluate(node => node.open)) await panel.locator(':scope > summary').click();
      return panel;
    }
    async function report() {
      await page.getByTestId('case-outcome').getByText('已结案 · 独立复验通过').waitFor();
      await page.getByRole('button', {name: '查看独立复验证据'}).click();
      await page.locator('details[open][id^=event-]').waitFor();
      await page.getByRole('button', {name: '查看工单报告', exact: true}).click();
      await page.locator('.report-body').waitFor();
      if (directory) await page.screenshot({path: directory + '/' + mode + '-report.png', fullPage: false});
    }
    if (mode === 'approve' || mode === 'approve-resume') {
      if (mode === 'approve') {
      const alert = await wait(() => find('site.matched'), 'authenticated Alertmanager event');
      assert.equal(JSON.parse(alert.payload).source, 'alert');
      await wait(() => find('duty.escalated'), 'actual duty timeout and escalation', 105);
      await page.getByRole('button', {name: new RegExp('主班通知.*' + caseId.slice(0, 12))}).click();
      await page.getByTestId('case-outcome').waitFor();
      await wait(() => find('delegation.queued'), 'HyperAgent automatic delegation');
      const owned = await duty(page);
      await owned.getByRole('button', {name: '认领告警'}).click();
      await owned.getByText(/当前负责人 · operator/).first().waitFor();
      await owned.getByLabel('协作成员 ID').fill('observer');
      await owned.getByLabel('本案权限').selectOption('view');
      await owned.getByRole('button', {name: '更新成员权限'}).click();
      await owned.getByText('本案成员权限已更新。').waitFor();
      const view = await open(observer);
      await view.getByTestId('case-outcome').waitFor();
      const rights = await read(view, 'cases/' + caseId + '/access', observer);
      assert.equal(rights.edit, false);
      const blocked = await view.request.put(site + 'api/cases/' + caseId + '/scene?enabled=true',
        {headers: {Authorization: 'Bearer ' + observer}});
      assert.equal(blocked.status(), 403);
      await page.getByLabel('继续与总控对话').fill('请核对真实影响、失败类型和具体证据。请在本案能访问的多份 Skill 和知识中选择相关内容，按新鲜现场证据判断。若当前确实符合已发布的固定恢复前提，提交申请供人审阅。');
      await page.getByRole('button', {name: /发送/}).click();
      await wait(() => find('followup.queued'), 'human clarification recorded');
      await owned.getByRole('button', {name: '人工接管现场'}).click();
      await owned.getByText(/人工接管中/).first().waitFor();
      await owned.locator('select[name=member]').selectOption('backup');
      await owned.locator('textarea[name=note]').fill('请接班核对原始故障证据和提案范围。');
      await owned.getByRole('button', {name: '发起交班'}).click();
      const next = await open(backup);
      const transferred = await duty(next);
      await transferred.getByRole('button', {name: '确认接班'}).click();
      await transferred.getByRole('button', {name: '恢复审批处置'}).click();
      await transferred.getByText(/按审批处置/).first().waitFor();
      await page.getByLabel('继续与总控对话').fill('值班确认：此处是独立验收现场，期望始终为 1 副本。0 副本是本轮故障，不是计划停机。请让现场调查员重新核实，条件成立时用本案工具提交正式恢复提案，等待批准后执行。');
      await page.getByRole('button', {name: /发送/}).click();
      }
      const proposal = await wait(() => find('action.proposed'), 'agent proposed scoped recovery');
      const proposalId = JSON.parse(proposal.payload).id;
      const next = await open(backup);
      const forbidden = await next.request.post(site + 'api/cases/' + caseId + '/actions/' + proposalId + '/approve',
        {headers: {Authorization: 'Bearer ' + backup}});
      assert.equal(forbidden.status(), 403);
      await page.getByRole('button', {name: '任务与派工', exact: true}).click();
      await page.getByTestId('aidc-assignments').getByRole('button', {name: '查看本次员工轨迹'}).first().click();
      await page.getByTestId('aidc-experience-trace').getByText(/有读取记录/).first().waitFor();
      if (directory) await page.screenshot({path: directory + '/worker-trace.png', fullPage: false});
      const actions = await openActions(page);
      await actions.getByRole('button', {name: '审阅并批准'}).first().click();
      await actions.getByRole('button', {name: '确认批准此动作'}).click();
      await wait(() => find('action.executed'), 'approved MCP recovery');
      await wait(() => find('evidence.collected', r => r.binding === 'live-completion' &&
        JSON.parse(r.result.content[0].text).status === 200), 'independent live inference');
      await actions.getByRole('button', {name: '核对独立复验并结案'}).click();
      await report();
    } else if (mode === 'manual-stage') {
      await wait(() => find('evidence.collected', r => r.binding === 'probe-logs' &&
        JSON.stringify(r.result).includes('404')), 'investigated 404 from the real probe');
      const panel = await duty(page);
      await panel.getByRole('button', {name: '认领告警'}).click();
      await panel.getByRole('button', {name: '人工接管现场'}).click();
      await panel.getByText(/人工接管中/).first().waitFor();
      console.log(JSON.stringify({caseId, mode, manualTakeover: true}));
      return;
    } else if (mode === 'manual') {
      const panel = await duty(page);
      await panel.getByRole('button', {name: '恢复审批处置'}).click();
      await panel.getByText(/按审批处置/).first().waitFor();
      const actions = await openActions(page);
      await actions.getByText('现场人工处置后交回复验', {exact: true}).click();
      await actions.getByLabel('人工处置记录').fill('值班员已在独立示例集群恢复真实服务探针路径，请使用新请求复验。');
      await actions.getByRole('button', {name: '记录并请总控安排复验'}).click();
      const marker = await wait(() => find('case.manual_recovery_recorded'), 'manual intervention receipt');
      await wait(async () => (await events()).some(event => event.kind === 'evidence.collected' && event.seq > marker.seq &&
        JSON.parse(event.payload).binding === 'manual-completion' && JSON.parse(event.payload).read_started_after_seq >= marker.seq),
        'fresh verification after manual recovery');
      await actions.getByRole('button', {name: '核对独立复验并结案'}).click();
      await report();
    } else if (mode === 'auto') {
      await wait(() => find('action.auto_authorized'), 'policy authorization');
      await wait(() => find('action.executed'), 'MCP action execution');
      await wait(() => find('evidence.collected', r => r.binding === 'live-completion'), 'independent auto-recovery verification');
      const actions = await openActions(page);
      await actions.getByRole('button', {name: '核对独立复验并结案'}).click();
      await report();
    }
    const rows = await events();
    const execution = await read(page, 'cases/' + caseId + '/executions', operator);
    const assignments = await read(page, 'cases/' + caseId + '/assignments', operator);
    const closing = JSON.parse(rows.find(row => row.kind === 'case.closed').payload);
    const proof = JSON.parse(rows.find(row => row.seq === closing.receipt_seq).payload);
    const answer = JSON.parse(proof.result.content[0].text);
    const hostReads = execution.filter(r => r.kind === 'tool.completed' && r.status === 'succeeded' && r.referenced_documents?.length)
      .map(r => ({event: r.event, tool: r.tool, agent: r.agent, version: r.version, at: r.occurred_at,
        refs: r.referenced_documents}));
    const published = await read(page, 'library', operator);
    const evidence = {caseId, mode, result: {status: answer.status, completion: answer.completion_id, sample: answer.text,
      evidenceSeq: closing.receipt_seq, verifier: closing.employee, sha256: closing.digest},
    assignments: assignments.map(a => ({request: a.request_id, name: a.employee_name, version: a.version,
      chiefRequest: a.chief_request, outcome: a.outcome})), hostReads: hostReads.map(r => ({...r,
        refs: r.refs.map(ref => ({id: ref, kind: published.find(d => d.ref === ref)?.kind}))})),
    eventKinds: rows.map(e => ({seq: e.seq, at: e.at, kind: e.kind})),
    toolReceipts: rows.filter(r => r.kind === 'evidence.collected').map(r => {
      const payload = JSON.parse(r.payload);
      return {seq: r.seq, binding: payload.binding, method: payload.method, source: payload.server, scope: payload.scope};
    }), closure: closing, forbiddenApprovals: mode.startsWith('approve') ? [403, 403] : []};
    console.log(JSON.stringify(evidence));
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
