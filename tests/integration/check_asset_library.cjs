const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');

(async () => {
  const config = JSON.parse(fs.readFileSync(0, 'utf8'));
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:920}});
    const issues = [];
    page.on('pageerror', error => issues.push(error.message));
    const button = (name, parent=page) => parent.getByRole('button',{name,exact:true});
    page.setDefaultTimeout(9500);
    const home = config.site + '#library';
    const dialog = page.getByRole('dialog');
    const detail = page.getByRole('region',{name:'资产详情'});
    await page.goto(home);
    await page.getByLabel('站点访问凭据').fill(config.token);
    await button('进入').click();
    await page.getByTestId('aidc-local-library').waitFor();
    if (config.case) {
      await page.goto(config.site+'#case/'+config.case);
      await page.getByRole('button',{name:/查看这次派工轨迹|查看本次员工轨迹/}).first().click();
      const trace=page.getByTestId('aidc-experience-trace');
      await trace.getByRole('list',{name:'读取与现场取证顺序'}).getByText(/Lab volume free space/).first().waitFor();
      await trace.getByRole('list',{name:'读取与现场取证顺序'}).getByText(/查询现场证据 · 完成/).first().waitFor();
      const receipt = trace.getByRole('button',{name:/打开现场回执 #/}).first();
      await receipt.waitFor();
      await receipt.click();
      await page.getByRole('heading',{name:'现场组件'}).waitFor();
      if (config.screenshot) await page.screenshot({path:config.screenshot,fullPage:true});
      return;
    }
    const titles = page.getByRole('region',{name:'资产目录'}).getByRole('button');
    await page.getByText('9 项',{exact:true}).waitFor();
    assert.equal(await titles.count(),9);
    await button('安装到本站',detail).click();
    await button('分配给员工',detail).waitFor();
    await button('复制为本站资产',detail).click();
    await dialog.getByLabel('短标识').fill('builtin-local-edition');
    await dialog.getByLabel('显示名称').fill('本站通用方案');
    await button('保存草稿',dialog).click();
    await detail.getByRole('heading',{name:'本站通用方案',exact:true}).waitFor();
    await button('删除草稿',detail).click();
    await button('确认删除',dialog).click();
    await page.getByText('9 项',{exact:true}).waitFor();
    await button('新建').click();
    await dialog.getByLabel('类型').selectOption('memory');
    await dialog.getByLabel('显示名称').fill('现场变更窗口');
    await dialog.getByLabel('短标识').fill('change-window');
    await dialog.getByLabel('摘要').fill('核对值班公告');
    await dialog.getByLabel('正文').fill('# 变更窗口\n\n详见当班公告。');
    await button('预览正文',dialog).click();
    await dialog.getByRole('heading',{name:'变更窗口'}).waitFor();
    await button('保存草稿',dialog).click();
    await detail.getByRole('heading',{name:'现场变更窗口',exact:true}).waitFor();
    await button('发布版本',detail).click();
    await button('分配给员工',detail).waitFor();

    const skill = {
      name:'SKILL.md',mimeType:'text/markdown',buffer:Buffer.from('---\nname: site-volume-triage\ndescription: 低容量和满盘告警。\n---\n\n# 共享卷排查\n\n检查当前容量。'),
    };
    const knowledge = {name:'site-constraints.md',mimeType:'text/markdown',buffer:Buffer.from('# 文件系统限制\n\n按值班站点实际配置执行。')};
    await button('导入资产').click();
    await dialog.getByLabel('选择 Markdown 或 ZIP 资产包').setInputFiles([skill,knowledge]);
    await dialog.getByText('共享卷排查',{exact:true}).first().waitFor();
    await button('导入为草稿',dialog).click();
    await detail.getByRole('heading',{name:'共享卷排查',exact:true,level:2}).waitFor();
    await button('发布版本',detail).click();
    await button('分配给员工',detail).click();
    await dialog.getByLabel('员工').selectOption({label:'Browser investigator'});
    await button('确认并发布员工',dialog).click();
    await detail.getByRole('button',{name:/使用情况/}).click();
    await detail.getByText('Browser investigator',{exact:true}).waitFor();
    await button('归档',detail).click();
    assert(await button('确认归档',dialog).isDisabled());
    await button('关闭',dialog).click();

    await button('导入资产').click();
    await dialog.getByLabel('选择 Markdown 或 ZIP 资产包').setInputFiles(skill);
    await dialog.getByText(/内容已存在/).waitFor();
    assert(await button('导入为草稿',dialog).isDisabled());
    const changed={...skill,buffer:Buffer.from(skill.buffer.toString()+'\n记录当前百分比。')};
    await dialog.getByLabel('选择 Markdown 或 ZIP 资产包').setInputFiles(changed);
    await dialog.getByLabel('共享卷排查 导入方式').selectOption('version');
    await button('导入为草稿',dialog).click();
    await button('发布版本',detail).click();
    await detail.getByText('本站 v2',{exact:true}).waitFor();
    await button('版本',detail).click();
    await detail.getByLabel('比较版本').selectOption({label:'v1'});
    await detail.getByLabel('版本差异').getByText(/\+记录当前百分比/).waitFor();
    await detail.getByRole('button',{name:/使用情况/}).click();
    await detail.getByText('资产 v1 · 可更新',{exact:true}).waitFor();
    await button('分配给员工',detail).click();
    await dialog.getByLabel('员工').selectOption({label:'Browser investigator'});
    await dialog.getByLabel('使用版本').selectOption({label:'解除引用'});
    await button('确认并发布员工',dialog).click();
    await button('归档',detail).click();
    await button('确认归档',dialog).click();
    await page.getByLabel('资产状态').selectOption('archived');
    await button('恢复资产',detail).click();
    await detail.getByRole('heading',{name:'共享卷排查',exact:true,level:2}).waitFor();

    await page.getByLabel('搜索资产').fill('共享卷');
    assert.equal(await titles.count(),1);
    await button('批量导出').click();
    await page.getByLabel('导出 共享卷排查').check();
    const download=page.waitForEvent('download');
    await button('导出所选资产').click();
    const file=await download;
    assert.equal(file.suggestedFilename(),'aidc-assets.zip');
    if(config.export)await file.saveAs(config.export);
    await button('取消选择').click();
    await page.getByLabel('搜索资产').clear();
    await page.getByLabel('资产来源').selectOption('import');
    assert.equal(await titles.count(),2);
    for(const width of [1280,390]){
      await page.setViewportSize({width,height:940});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1));
    }
    if(config.screenshot)await page.screenshot({path:config.screenshot,fullPage:true});
    assert.deepEqual(issues,[]);
    console.log('Browser: built-in install/copy, new/edit, batch ingest, duplicate, keeping v1 after v2 publish, archive guard, restore, ZIP download and responsive layout passed.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
