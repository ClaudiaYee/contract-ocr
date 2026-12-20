/** 云平台页面回归：--demo 示例数据（虚构公司），覆盖上传、检索、SOW、项目池、用户与角色。 */
const assert=require('assert'),path=require('path'),fs=require('fs'),os=require('os'),{spawn}=require('child_process'),{chromium}=require('playwright');
(async()=>{
 const data=fs.mkdtempSync(path.join(os.tmpdir(),'cloud-ui-')),port=25000+Math.floor(Math.random()*5000),origin='http://127.0.0.1:'+port,shots=process.env.SHOTS;
 const server=spawn(process.env.PYTHON||'python3',['cloud/server.py','--demo','--port',String(port)],{env:{...process.env,PLATFORM_DATA:data,LLM_BASE_URL:''},stdio:'inherit'});
 for(let i=0;i<50;i++){try{await fetch(origin+'/api/config');break}catch{await new Promise(r=>setTimeout(r,200))}}
 const browser=await chromium.launch(),page=await browser.newPage({viewport:{width:1360,height:900}});
 page.on('dialog',d=>d.accept());const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const shot=n=>shots&&page.screenshot({path:path.join(shots,n+'.png')});
 const login=async email=>{await page.context().clearCookies();await page.goto(origin);await page.fill('#email',email);await page.fill('#password','demo');await page.click('#loginForm button');await page.waitForSelector('#nav .nav-item');assert.equal(await page.isVisible('#login'),false,'登录框应隐藏')};
 try{
  for(const[f,t]of[['/app.js','text/javascript'],['/style.css','text/css']])assert((await fetch(origin+f)).headers.get('content-type').startsWith(t),f);
  // 王五：小秘书，上传到 47201018
  await login('wangwu@example.com');
  assert.deepEqual(await page.$$eval('#nav .nav-item span',e=>e.map(x=>x.textContent)),['上传识别','合同检索','AI 生成 SOW']);
  await page.fill('#code','47201018');await page.waitForSelector('.banner.ok');
  const file=path.join(data,'supplement.txt');fs.writeFileSync(file,'项目名称：远帆物流 ITGC 补充测试\n甲方：远帆物流股份有限公司\n乙方：示例咨询服务有限公司\n一、服务范围\n对 WMS 仓储系统执行访问控制测试。\n二、验收\n以双方签字的验收单为准。');
  await page.setInputFiles('#file',file);
  await page.waitForFunction(()=>[...document.querySelectorAll('.project-name')].some(e=>e.textContent.includes('补充'))&&!document.querySelector('.parse-progress'),null,{timeout:20000});
  await shot('1_upload');
  await page.fill('#code','47106233');await page.waitForSelector('.banner.no');assert.equal(await page.isDisabled('#uploadBtn'),true);
  // 李四：检索，他人合同只读
  await login('lisi@example.com');await page.click('[data-view=search]');await page.fill('#kw','SAP 验收');await page.click('#searchForm button');
  await page.waitForSelector('.results-summary');
  const rows=await page.$$eval('.contract-table tbody tr',r=>r.map(x=>x.textContent));assert(rows.some(t=>t.includes('远帆物流 ITGC 测试服务')),rows.join('|'));
  assert(await page.$('.list-kw.from-text'));await page.click('[data-info]');await page.waitForSelector('.readonly-banner');
  assert(!(await page.textContent('#dlgBody')).includes('逾期视为验收'));await shot('2_search_info');await page.click('#dlgClose');
  const denied=await page.evaluate(async()=>(await fetch('/api/contracts/3/text')).status);assert.equal(denied,403);
  // SOW：其他合同（未接大模型，模板起草）
  await page.click('[data-view=sow]');await page.click('[data-chip="其他服务合同"]');
  await page.click('[data-chip="远帆物流股份有限公司，ITGC 测试，涉及 SAP"]');
  await page.waitForSelector('[data-chip="全部纳入"]');assert((await page.textContent('#log')).includes('运输管理系统'));
  await page.click('[data-chip="全部纳入"]');await page.click('[data-chip="可以"]');await page.click('[data-chip="以双方签字的验收单为准"]');
  await page.waitForSelector('#doc');const doc=await page.textContent('#doc');
  assert(doc.includes('SAP、')&&doc.includes('运输管理系统')&&doc.includes('以双方签字的验收单为准')&&doc.includes('【待确认】'),doc);
  await page.click('[data-chip="这条验收标准参考了哪份合同？"]');assert((await page.textContent('#log')).includes('不显示来源'));
  const [dl]=await Promise.all([page.waitForEvent('download'),page.click('#export')]);const saved=path.join(data,'sow.docx');await dl.saveAs(saved);assert.equal(fs.readFileSync(saved).subarray(0,2).toString(),'PK');
  await shot('3_sow_other');
  // SOW：SOC 一句话
  await page.click('[data-chip="重新开始"]');await page.click('[data-chip="SOC 鉴证报告"]');
  await page.fill('#say','星河支付，产品「星河收单平台」，SOC 2 Type 2，ISAE 3000，2026-01-01 至 2026-12-31，中英文，不涉及子服务机构');await page.click('#send button');
  await page.waitForSelector('#doc');assert((await page.textContent('#doc')).includes('报告期间为 2026-01-01 至 2026-12-31'));
  // 孙八：项目池导入
  await login('sunba@example.com');await page.click('[data-view=pool]');await page.waitForSelector('#imp');
  execFile(`import openpyxl,sys;wb=openpyxl.Workbook();ws=wb.active;ws.append(['客户名称','项目名称','Eng code','EM','归档日期','小秘书']);ws.append(['海川新能源股份有限公司','内部控制测试','47210337','zhaoliu@example.com','11/20/2026','李四']);ws.append(['北辰半导体有限公司','SOC 1 Type 1 鉴证','47210412','陈晨','11/21/2026','']);wb.save(sys.argv[1])`,path.join(data,'pool.xlsx'));
  await page.setInputFiles('#impFile',path.join(data,'pool.xlsx'));await page.waitForSelector('#impOk');
  assert((await page.textContent('main')).includes('找不到平台账号'));await shot('4_pool_preview');await page.click('#impOk');
  await page.waitForFunction(()=>document.querySelector('main').textContent.includes('47210337')&&!document.querySelector('#impOk'));
  // 周九：角色管理员
  await login('zhoujiu@example.com');await page.click('[data-view=users]');await page.waitForSelector('#nrAdd');
  await page.fill('#nrName','只读查询人员');await page.click('#nrAdd');await page.waitForFunction(()=>document.querySelector('main').textContent.includes('只读查询人员'));
  assert(await page.isDisabled('[data-perm=users][data-r="角色管理员"]'));
  await page.click('#tgo');await page.waitForFunction(()=>document.querySelector('main').textContent.includes('转移上传者'));
  await page.waitForFunction(()=>[...document.querySelectorAll('.mini td')].some(t=>t.textContent==='转移上传者'));
  await shot('5_users');
  assert.deepEqual(errors,[]);
  console.log('cloud pages: upload/permission, search read-only, SOW other+SOC+export, pool import, roles/transfer/audit passed');
 }finally{await browser.close();server.kill()}
})().catch(e=>{console.error(e);process.exit(1)});
function execFile(code,arg){require('child_process').execFileSync(process.env.PYTHON||'python3',['-c',code,arg])}
