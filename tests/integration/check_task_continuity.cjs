const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

async function run() {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE});
  try {
    const page = await browser.newPage({viewport:{width:1360,height:920}});
    page.setDefaultTimeout(17000);
    const button = name => page.getByRole('button',{name,exact:true});
    const event = kind => page.locator('.dialog-history [data-event="'+kind+'"]');
    await page.goto(input.url+'/#case/'+input.id);
    await page.getByLabel('站点访问凭据').fill(input.token);
    await button('进入').click();
    await page.getByRole('heading',{name:'HyperAgent · 运维总控'}).waitFor();
    if(input.mode==='bind'){
      await button('调查').click();
      const binding = page.getByText(/^外部工单续办/);
      await binding.click();
      assert.equal(await page.getByLabel('外部工单编号').inputValue(),input.issue);
      await page.getByLabel('关联原委派').selectOption(input.assignment);
      await button('关联外部工单').click();
      await event('ticket.bound').waitFor();
    } else if(input.mode==='approve'){
      await button('处置与复验').click();
      const p = page.locator('#proposal-'+input.action);
      await p.getByRole('button',{name:'审阅并批准',exact:true}).click();
      const sent = page.waitForResponse(response=>response.url().endsWith('/'+input.action+'/approve'));
      await button('确认批准此动作').click();
      const response = await sent;
      const result = await response.json();
      assert.equal(response.status(),200,JSON.stringify(result));
      assert.equal(result.command_status,'RUNNING');
      await event('action.background_started').waitFor();
    } else if(input.mode==='clue'){
      await button('调查').click();
      const card = page.getByTestId('aidc-assignments').locator('.assignment-card').filter({hasText:'Continuity Specialist'});
      await card.getByRole('button',{name:'补充线索给本任务',exact:true}).click();
      await page.locator('#case-message').fill(input.clue);
      const request = page.waitForResponse(response=>response.url().endsWith('/assignments/'+input.assignment+'/messages'));
      await button('发送').click();
      const response = await request;
      const result = await response.json();
      assert.equal(response.status(),200,JSON.stringify(result));
      await event('assignment_followup.queued').filter({hasText:input.clue}).waitFor();
      console.log(JSON.stringify(result));
    } else if(input.mode==='view'){
      await event(input.event).filter({hasText:input.label}).waitFor();
      if(input.trace){
        await event('host.accepted').getByText('已受理原委派补充线索').first().waitFor();
        const result = event('host.ended').filter({hasText:input.trace}).first();
        await result.getByRole('button',{name:'查看本次调查依据',exact:true}).click();
        await page.getByTestId('aidc-worker-trace').getByText(input.request,{exact:true}).waitFor();
      }
    }
    await page.screenshot({path:path.join(input.output,input.screenshot+'.png')});
  } finally {
    await browser.close();
  }
}
run().catch(err=>{console.error(err);process.exitCode=1;});
