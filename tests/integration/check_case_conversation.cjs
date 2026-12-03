// Use a restored case with an intake, delegations, employee replies and independent verification.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

async function run(){
  const {AIDC_WEB_URL, AIDC_WEB_TOKEN_FILE, AIDC_WEB_VERIFIED_CASE, CHROMIUM_EXECUTABLE} = process.env;
  assert(AIDC_WEB_URL && AIDC_WEB_TOKEN_FILE && AIDC_WEB_VERIFIED_CASE);
  const browser = await chromium.launch({executablePath:CHROMIUM_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage({viewport:{width:1144,height:802}});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    if (process.env.AIDC_WEB_LOCAL_ASSETS) {
      for (const ext of ['js','css']){
        await page.route('**/assets/console.'+ext,route=>route.fulfill({
          path:'aidc_swarm/api/assets/console.'+ext,contentType:ext==='js'?'application/javascript':'text/css',
        }));
      }
    }
    let interrupt=false;
    await page.route('**/api/overview',r=>interrupt?r.abort('failed'):r.continue());
    await page.goto(AIDC_WEB_URL);
    await page.getByLabel('站点访问凭据').fill(fs.readFileSync(AIDC_WEB_TOKEN_FILE,'utf8').trim());
    await page.getByRole('button',{name:'进入',exact:true}).click();
    await page.getByText('当前可派团队').waitFor();
    interrupt=true;
    const banner=page.locator('#root > aside[role=alert]');
    await banner.waitFor();
    assert.match(await banner.innerText(),/任务列表.*正在自动重试/);
    interrupt=false;
    await banner.waitFor({state:'detached'});

    await page.getByTestId('aidc-nav-tasks').click();
    await page.getByRole('searchbox').fill(AIDC_WEB_VERIFIED_CASE);
    await page.locator('.case-row').click();
    const thread=page.locator('.dialog-history');
    const first=thread.locator('[data-event="intake.queued"]');
    await first.waitFor();
    const assertVisibleInThread=async el=>{
      const box=await el.boundingBox(),viewport=await thread.boundingBox();
      assert(box.y>=viewport.y-1 && box.y<viewport.y+viewport.height, 'turn outside initial view');
    };
    await assertVisibleInThread(first);
    await assertVisibleInThread(thread.locator('[data-event="delegation.queued"]').first());
    assert((await thread.boundingBox()).width >= (await page.locator('.case-work').boundingBox()).width);
    assert.equal(await thread.locator('.decision-box').count(),0);
    assert.match(await thread.locator('[data-event="delegation.queued"]').first().innerText(),/HyperAgent.*派给/s);
    assert((await thread.locator('.turn-reply').count())>0);
    assert.equal(await thread.locator(':scope > :last-child').getAttribute('data-testid'),'case-conversation-outcome');
    if(process.env.AIDC_WEB_CAPTURE) await page.screenshot({path:process.env.AIDC_WEB_CAPTURE});
    await thread.getByRole('button',{name:'查看这次派工轨迹'}).first().click();
    await page.getByTestId('aidc-worker-trace').waitFor();
    await thread.getByRole('button',{name:'打开验证报告'}).click();
    await page.locator('.report-body').waitFor();

    // A failed write must keep its own feedback and its draft, even after the next successful poll.
    let attempted=0;
    await page.route('**/api/cases/*/messages',r=>{attempted++;return r.abort('failed');});
    await page.locator('.dialog textarea').fill('请解释复验结果');
    await page.getByRole('button',{name:'发送',exact:true}).click();
    await banner.waitFor();
    await page.waitForResponse(r=>r.url().endsWith('/api/overview')&&r.ok());
    assert.match(await banner.innerText(),/未收到此次操作的回执/);
    assert.equal(await page.locator('.dialog textarea').inputValue(),'请解释复验结果');
    assert.equal(attempted,1);
    await banner.getByRole('button',{name:'关闭'}).click();
    await page.setViewportSize({width:390,height:844});
    assert((await page.locator('.dialog').boundingBox()).y<(await page.locator('.case-work').boundingBox()).y);
    assert.deepEqual(errors,[]);
    console.log('Passed transient read failure, successful refresh, failed-write draft, first-view dispatch, employee trace, final report and mobile layout.');
  } finally {await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
