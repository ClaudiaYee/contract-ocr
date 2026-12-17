// 读取 stdin 的合同全文（JSON {text}），用现有规则提取标题、甲乙方、签约时间和关键词，输出 JSON。
// 复用 js/ 下桌面版的同一套规则，不含任何模型。
const fs=require('fs'),vm=require('vm'),path=require('path');
const ctx=vm.createContext({console});
for(const f of['extractor','service-content','contract-facts','contract-scope','business-intent','vault-model'])
  vm.runInContext(fs.readFileSync(path.join(__dirname,'..','js',f+'.js'),'utf8'),ctx,{filename:f+'.js'});
const CONFIG={partyAKeys:'甲方|委托方|发包方|采购方|客户|定作方',partyBKeys:'乙方|受托方|承包方|供应商|服务方|承揽方|制作方',
 amountKeys:'合同金额|总金额|签约金额|合同总价|价款|服务费|报酬',projectKeys:'项目名称|工程名称|合同名称|项目名',
 dateKeys:'签订日期|签约时间|签订时间|合同签订日期',contentKeys:'工作内容|服务范围|项目内容|服务内容|合同内容',deliverableKeys:'交付物|成果|验收标准|交付内容|应交付'};
(async()=>{
  const {text}=JSON.parse(fs.readFileSync(0,'utf8')||'{}');
  ctx.__text=String(text||'');ctx.__config=CONFIG;
  const fields=await vm.runInContext('Extractor.extract(__text,__config)',ctx);
  ctx.__fields=fields;
  const p=vm.runInContext('VaultModel.project({id:"x",rawText:__text,projectName:__fields.projectName})',ctx);
  const uniq=a=>[...new Set(a.filter(Boolean))];
  process.stdout.write(JSON.stringify({title:fields.projectName||'',partyA:fields.partyA||'',partyB:fields.partyB||'',
   signDate:fields.signDate||'',keywords:uniq([...(p.keywords||[]),...(p.specificTags||[])]).slice(0,12),services:p.services||[],systems:p.systems||[]}));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exit(1)});
