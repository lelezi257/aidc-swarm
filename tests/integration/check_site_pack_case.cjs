const assert = require('node:assert/strict');
const fs = require('node:fs');
const {createHash} = require('node:crypto');
const {chromium} = require('playwright');

(async()=>{
  const {site,caseId,operator,backup,mode,attachment,sha256}=JSON.parse(fs.readFileSync(0,'utf8'));
  assert.equal(new URL(site).hostname,'127.0.0.1');
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined});
  try{
    async function open(token){
      const page=await browser.newPage({viewport:{width:1450,height:1000}});
      await page.goto(site+'#case/'+caseId);
      await page.getByLabel('站点访问凭据').fill(token);
      await page.getByRole('button',{name:'进入',exact:true}).click();
      await page.getByTestId('case-outcome').waitFor();
      return page;
    }
    const page=await open(operator);
    if(mode==='intervene'){
      await page.getByLabel('继续与总控对话').fill('值班补充：请用独立回执核对当前副本和探针结果，报告已证实的影响以及仍未知的触发原因。发现符合站点标准处置条件时提交提案。');
      await page.getByRole('button',{name:/发送/}).click();
      await page.getByText(/总控已受理补充|总控已完成处理|补充已提交/).last().waitFor();
      await page.getByRole('button',{name:'交班与报告',exact:true}).click();
      const duty=page.locator('.duty-card');
      await duty.locator('summary').click();
      const claim=duty.getByRole('button',{name:'认领告警'});
      if(await claim.count())await claim.click();
      await duty.getByRole('button',{name:'人工接管现场'}).click();
      await duty.getByText(/人工接管中/).waitFor();
      await duty.locator('select[name=member]').selectOption(backup?'backup':'operator');
      await duty.locator('textarea[name=note]').fill('当前保留证据，核对已有提案和原编号。');
      await duty.getByRole('button',{name:'发起交班'}).click();
      await duty.getByText(/等待接班人确认/).waitFor();
      const next=await open(backup);
      await next.getByRole('button',{name:'交班与报告',exact:true}).click();
      const transferred=next.locator('.duty-card');
      await transferred.locator('summary').click();
      await transferred.getByRole('button',{name:'确认接班'}).click();
      await transferred.getByRole('button',{name:'恢复审批处置'}).click();
      await transferred.getByText(/按审批处置/).waitFor();
    }else if(mode==='verify'){
      await page.getByTestId('case-outcome').getByText('已结案 · 独立复验通过').waitFor();
      await page.getByRole('button',{name:'查看独立复验证据'}).click();
      await page.locator('details[open][id^=event-]').waitFor();
      await page.getByRole('button',{name:'查看工单报告',exact:true}).click();
      await page.locator('.report-body').waitFor();
      if(attachment){
        const pending=page.waitForEvent('download');
        await page.getByRole('button',{name:'下载 '+attachment,exact:true}).first().click();
        const file=await pending;
        assert.equal(file.suggestedFilename(),attachment);
        const hash=createHash('sha256');
        for await(const data of await file.createReadStream())hash.update(data);
        assert.equal(hash.digest('hex'),sha256);
      }
    }
    console.log(JSON.stringify({caseId,mode,passed:true}));
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
