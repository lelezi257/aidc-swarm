// Invoked by check_cooling_workflow.py --browser against its own temporary site.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

async function run(){
  const {url, caseId, operator, relief}=JSON.parse(fs.readFileSync(0,'utf8'));
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE});
  async function login(token){
    const page=await browser.newPage({viewport:{width:1300,height:900}});
    await page.goto(url);
    await page.getByLabel('站点访问凭据').fill(token);
    await page.getByRole('button',{name:'进入',exact:true}).click();
    if(token===operator){
      await page.getByTestId('aidc-nav-models').click();
      await page.getByTestId('settings-nav-button').filter({hasText:'站点接入'}).click();
      await page.getByText(/无人排班时通知 ·/).click();
      await page.getByLabel('兜底负责人').selectOption('operator');
      await page.getByLabel('兜底升级接收人').selectOption('relief');
      await page.getByRole('button',{name:'保存兜底规则'}).click();
      await page.getByText('已保存无人排班通知规则').waitFor();
      await page.getByTestId('aidc-nav-tasks').click();
    }
    await page.locator('.case-row').filter({hasText:caseId.slice(0,12)}).first().click();
    return page;
  }
  try {
    const page=await login(operator);
    const actions=page.locator('.conversation-decision');
    await page.getByRole('button',{name:'处置与复验',exact:true}).click();
    await actions.getByRole('button',{name:'生成提案'}).click();
    await actions.getByText('退回补查',{exact:true}).click();
    await actions.getByLabel('退回理由').fill('流量基线缺少本班核实');
    await actions.getByRole('button',{name:'确认退回总控'}).click();
    await page.locator('.dialog-history [data-event="action.rejected"]').waitFor();
    await actions.getByText('重新提案',{exact:true}).click();
    await actions.getByLabel('刚核实的现场情况').fill('现场测量为 12 L/min，确认原泵仍在运行');
    await actions.getByRole('button',{name:'提交新提案'}).click();
    await actions.getByRole('button',{name:'审阅并批准'}).click();
    await actions.getByRole('button',{name:'确认批准此动作'}).click();
    await page.locator('.dialog-history [data-event="action.executed"]').waitFor();
    await page.getByRole('button',{name:'交班与报告',exact:true}).click();
    await page.locator('.duty-card > summary').click();
    await page.getByLabel('接班成员').selectOption('relief');
    await page.getByLabel('交班说明').fill('请由独立员工复测同一支路，再结案。');
    await page.getByRole('button',{name:'发起交班',exact:true}).click();
    await page.locator('.dialog-history [data-event="case.handoff_offered"]').waitFor();

    const next=await login(relief);
    await next.getByRole('button',{name:'查看交班单'}).click();
    await next.locator('#case-duty').getByRole('button',{name:'确认接班'}).click();
    await next.locator('.dialog-history [data-event="case.handed_off"]').waitFor();
    await next.locator('#case-message').fill('review-cdu 请独立测量支路流量');
    await next.getByRole('button',{name:'发送',exact:true}).click();
    // Wait for the fresh, post-action evidence via the normally authenticated site.
    const deadline=Date.now()+45000;
    while(true){
      const res=await next.waitForResponse(r=>r.url()===url+'/api/cases/'+caseId&&r.request().method()==='GET'&&r.ok());
      const events=await res.json();
      const action=events.find(e=>e.kind==='action.executed');
      if(action&&events.some(e=>e.kind==='evidence.collected'&&e.seq>action.seq))break;
      assert(Date.now()<deadline,'No post-action evidence arrived');
    }
    const drawer=next.locator('.conversation-decision');
    await next.getByRole('button',{name:'处置与复验',exact:true}).click();
    const result=next.waitForResponse(r=>r.url().endsWith('/verify')&&r.request().method()==='POST');
    await drawer.getByRole('button',{name:'核对独立复验并结案'}).click();
    const response=await result;
    assert(response.ok(),await response.text());
    await next.getByRole('button',{name:'打开验证报告'}).click();
    assert.match(await next.locator('.report-body').innerText(),/relief.*确认复验通过/s);
    console.log('Passed two-user browser drill: rejection, reassessment, approval, handoff, independent verification and report.');
  } finally {await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
