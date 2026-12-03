const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

async function run() {
  const {site, token, endpoint, key, model, candidate, name, writes, retry, expectDocs=3} = JSON.parse(fs.readFileSync(0, 'utf8'));
  assert.equal(new URL(site).hostname, '127.0.0.1');
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:950}});
    page.setDefaultTimeout(75000);
    const started=performance.now();
    await page.goto(site);
    await page.getByLabel('站点访问凭据').fill(token);
    await page.getByRole('button',{name:'进入',exact:true}).click();
    const headers = {Authorization:'Bearer '+token};
    async function read(path){
      const result=await page.request.get(site+'api/'+path,{headers});
      assert.equal(result.status(),200,path);
      return result.json();
    }
    if(!retry){
      for(const path of ['team','cases','connectors','library'])assert.deepEqual(await read(path),[],path);
      await page.getByTestId('aidc-nav-models').click();
      await page.getByRole('button',{name:'添加模型连接'}).click();
      await page.getByTestId('settings-model-provider-select-trigger').click();
      await page.getByTestId('settings-model-provider-select-option').click();
      const field=name=>page.locator('[data-testid="settings-model-dialog-field-input"][data-variant="'+name+'"]');
      await field('api_base').fill(endpoint);
      await field('api_key').fill(key);
      await page.getByTestId('settings-model-name-field-input').fill(model);
      await field('alias').fill('运维模型');
      const posted=page.waitForResponse(r=>r.url().endsWith('/api/models')&&r.request().method()==='POST');
      await page.getByRole('button',{name:'确认',exact:true}).click();
      assert.equal((await posted).status(),200,'Save model');
      await page.getByRole('button',{name:'测试工具调用'}).waitFor();
      await page.getByRole('button',{name:'测试工具调用'}).click();
      await page.getByRole('button',{name:'设为默认'}).click();
    }else{
      await page.getByTestId('aidc-nav-models').click();
    }
    await page.getByTestId('settings-nav-button').filter({hasText:'站点接入'}).click();
    const pack=page.locator('section').filter({has:page.locator('h2#site-packs-title')}).last();
    await pack.getByLabel('接入名称').fill(name);
    await pack.getByLabel('现场连接',{exact:true}).selectOption(candidate);
    if(writes)await pack.getByRole('checkbox',{name:/发布候选连接/}).check();
    await pack.getByRole('button',{name:'检查现场与安装内容'}).click();
    await pack.getByRole('heading',{name:/已读取/}).waitFor();
    const firstEvidence=Math.round(performance.now()-started);
    await pack.getByRole('button',{name:'发布能力包'}).click();
    await pack.getByText('员工、经验和现场连接已发布').waitFor();
    const team=await read('team'),library=await read('library'),connectors=await read('connectors');
    assert.equal(team.length,3);
    assert.equal(library.length,expectDocs);
    assert.deepEqual(connectors.map(x=>x.name),[name]);
    console.log(JSON.stringify({name,team:team.length,skills:library.filter(d=>d.kind==='skill').length,
      knowledge:library.filter(d=>d.kind==='memory').length,connectors:connectors.length,firstEvidenceMs:firstEvidence,
      setupCompleteMs:Math.round(performance.now()-started)}));
  } finally { await browser.close(); }
}

run().catch(error=>{console.error(error);process.exitCode=1;});
