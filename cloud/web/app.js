/* 合同平台前端：页面与交互沿用演示稿，数据全部来自服务端接口；权限以服务端校验为准。 */
'use strict';
{
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const I={
 upload:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>',
 search:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
 sow:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><line x1="8" y1="9" x2="16" y2="9"/><line x1="8" y1="13" x2="13" y2="13"/></svg>',
 pool:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><line x1="3" y1="13" x2="21" y2="13"/></svg>',
 users:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="9" cy="8" r="4"/><path d="M1 21v-1a7 7 0 0 1 14 0v1"/><circle cx="18" cy="9" r="3"/><path d="M17 15a5 5 0 0 1 6 5v1"/></svg>',
 eye:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>',
 trash:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>'};
const NAV=[['upload','上传识别',I.upload],['search','合同检索',I.search],['sow','AI 生成 SOW',I.sow],['pool','项目池',I.pool],['users','用户与角色',I.users]];
const PERM_LABEL={search:'合同检索',upload:'上传合同',sow:'AI 生成 SOW',pool:'维护项目池',users:'管理用户与角色'};

let cfg={},me=null,view='upload';
let tt;const toast=t=>{const e=$('toast');e.textContent=t;e.classList.add('on');clearTimeout(tt);tt=setTimeout(()=>e.classList.remove('on'),2600)};

async function api(method,path,body,opts={}){
 const headers={'X-Platform':'1',...(opts.headers||{})};
 if(body!==undefined&&!(body instanceof Blob||body instanceof ArrayBuffer))headers['Content-Type']='application/json';
 const r=await fetch(path,{method,headers,body:body===undefined?undefined:(body instanceof Blob||body instanceof ArrayBuffer)?body:JSON.stringify(body),credentials:'same-origin'});
 if(r.status===401&&!opts.quiet){showLogin();throw Error('请先登录')}
 if(opts.blob&&r.ok)return r.blob();
 const data=await r.json().catch(()=>({}));
 if(!r.ok)throw Error(data.error||'请求失败');
 return data;
}
const fail=e=>toast(e.message||String(e));
const can=p=>!!me?.perms.includes(p);
const kws=(list,hit=[])=>`<div class="list-kws">${hit.map(k=>`<span class="list-kw from-text" title="正文中出现（全文命中）">${esc(k)}</span>`).join('')}${(list||[]).map(k=>`<span class="list-kw">${esc(k)}</span>`).join('')}</div>`;
function openDlg(title,html){$('dlgTitle').textContent=title;$('dlgBody').innerHTML=html;$('dlg').showModal()}

/* ---------- 登录 ---------- */
function showLogin(){$('app').hidden=true;$('login').hidden=false;$('demoHint').hidden=!cfg.demo}
async function start(){
 cfg=await api('GET','/api/config').catch(()=>({}));
 try{me=await api('GET','/api/me',undefined,{quiet:true})}catch{me=null}
 if(!me)return showLogin();
 $('login').hidden=true;$('app').hidden=false;
 $('modelTag').textContent=(cfg.demo?'演示 · 示例数据 · ':'')+(cfg.llm?'大模型 '+cfg.llm:'未接大模型（模板起草）');
 render();
}
function chrome(){
 if(!can(view))view=(NAV.find(([k])=>can(k))||['search'])[0];
 $('nav').innerHTML=NAV.filter(([k])=>can(k)).map(([k,t,ic])=>`<button class="nav-item${k===view?' active':''}" data-view="${k}">${ic}<span>${t}</span></button>`).join('');
 $('who').textContent=me.name;$('roleLine').textContent=`${me.email} · ${me.role}`;
}
function render(){chrome();({upload,search,sow,pool,users:usersView})[view]?.();}

/* ---------- 上传识别 / 我的合同 ---------- */
let codeText='',project=null,codeError='',filter='',mine=[],poll=null,mode='balanced';
async function lookup(){
 const v=codeText.trim();project=null;codeError='';
 if(v){try{project=await api('GET','/api/projects/'+encodeURIComponent(v))}catch(e){codeError=e.message}}
 if(view==='upload')drawUpload();
}
async function loadMine(){
 try{mine=await api('GET','/api/contracts/mine?q='+encodeURIComponent(filter))}catch(e){return fail(e)}
 if(view==='upload')drawUpload();
 clearTimeout(poll);if(mine.some(c=>c.status==='queued'||c.status==='running'))poll=setTimeout(loadMine,2000);
}
function upload(){drawUpload();loadMine()}
function statusCell(c){
 if(c.status==='done')return '';
 if(c.status==='error')return `<div><span class="st bad">识别失败</span> <span class="hint">${esc(c.error)}</span></div>`;
 return `<div><span class="st run">${c.status==='running'?'识别中 '+c.pct+'%':'排队中'}</span></div>`;
}
function drawUpload(){
 const ok=!!project?.canUpload,busy=mine.filter(c=>c.status==='queued'||c.status==='running');
 const keep=document.activeElement?.id,pos=document.activeElement?.selectionStart;
 $('main').innerHTML=`<div class="view-header"><div><h2>我的合同</h2><p>输入 Eng code，系统显示该项目的 EIC 和小秘书；只有该 Eng code 登记的 EIC / 小秘书可以上传。</p></div>
  <div class="view-actions"><input type="search" id="filter" class="search-input" placeholder="筛选项目/甲方/关键词/全文..." value="${esc(filter)}">
  <input type="text" id="code" class="ctl" style="width:170px" placeholder="输入 Eng code" aria-label="Eng code" inputmode="numeric" value="${esc(codeText)}" autocomplete="off" spellcheck="false">
  <select class="ctl" id="mode" aria-label="识别模式"><option value="fast"${mode==='fast'?' selected':''}>快速识别</option><option value="balanced"${mode==='balanced'?' selected':''}>均衡识别（推荐）</option><option value="fine"${mode==='fine'?' selected':''}>精细识别（手写日期 / 签字页，较慢）</option></select>
  <button class="btn btn-primary" id="uploadBtn" ${ok?'':'disabled'}>上传合同</button></div></div>
 ${!codeText.trim()?'<div class="banner info">请输入 Eng code。</div>':codeError?`<div class="banner no">${esc(codeError)}</div>`:!project?'':
  `<div class="code-bar"><span>Eng code <b>${esc(project.code)}</b></span><span>客户名称 <b>${esc(project.company)}</b></span><span>项目名称 <b>${esc(project.name)}</b></span><span>EIC <b>${esc(project.eic||'—')}</b></span><span>小秘书 <b>${esc(project.assistant||'—')}</b></span></div>
  ${ok?`<div class="banner ok">当前账号是该 Eng code 登记的 ${esc(project.myRoles.join(' / '))}，可以上传。</div>`:'<div class="banner no">当前账号无权向该项目 Code 上传合同，请核对所选 Code。</div>'}`}
 ${busy.length?`<div class="parse-progress"><div class="progress-header"><span>云端识别中 · 排队 ${busy.filter(c=>c.status==='queued').length} 份</span><span>${busy.length} 份未完成</span></div>${busy.map(c=>`<div class="task"><span>${esc(c.title)}</span><span class="hint">${c.status==='running'?'识别中 '+c.pct+'%':'排队中'}</span><div class="progress-bar"><div class="progress-fill" style="width:${c.status==='running'?c.pct:0}%"></div></div></div>`).join('')}</div>`:''}
 <div class="contract-table-wrap" role="region" aria-label="我的合同表格" tabindex="0"><table class="contract-table"><thead><tr><th>项目名称</th><th>甲方</th><th>乙方</th><th>签约时间</th><th>原始关键词</th><th>EIC</th><th>小秘书</th><th>操作</th></tr></thead><tbody>
 ${mine.length?mine.map(c=>`<tr><td><div class="project-name">${esc(c.title)}</div><div class="hint">${esc(c.code)}</div>${statusCell(c)}</td><td>${esc(c.company)}</td><td>${esc(c.partyB)}</td><td class="nowrap">${esc(c.signDate)}</td><td>${kws(c.keywords)}</td><td class="nowrap">${esc(c.eic)}</td><td class="nowrap">${esc(c.assistant)}</td><td><div class="row-actions">${c.status==='done'?`<button class="row-action-btn" data-orig="${c.id}" title="查看原文" aria-label="查看原文">${I.eye}</button>`:''}<button class="row-action-btn danger" data-del="${c.id}" title="删除" aria-label="删除">${I.trash}</button></div></td></tr>`).join(''):`<tr class="empty-row"><td colspan="8">${filter?'没有符合筛选条件的合同':'暂无合同数据，请先输入 Eng code 并上传'}</td></tr>`}
 </tbody></table></div><p class="hint" style="margin-top:10px">只列出你本人上传的合同，原文只有上传者本人能看。EIC / 小秘书从项目池带出，不能手工修改。上传的合同会去掉客户名称、人名、金额等信息后，用于 SOW 起草参考和定期训练模型；删除合同后，下一次训练不再使用。</p>`;
 if(keep==='code'||keep==='filter'){const k=$(keep);k.focus();if(pos!=null)k.setSelectionRange(pos,pos)}
}
async function sendFiles(files){
 for(const f of files){
  try{await api('POST','/api/contracts',f,{headers:{'X-Code':project.code,'X-Filename':encodeURIComponent(f.name),'X-Mode':mode}})}
  catch(e){fail(e);continue}
 }
 loadMine();
}

/* ---------- 合同检索 ---------- */
let query='',any=false,results=null;
async function runSearch(){
 if(!query.trim()){results=null;return drawSearch()}
 try{results=await api('GET',`/api/search?q=${encodeURIComponent(query)}&mode=${any?'any':'all'}`)}catch(e){return fail(e)}
 drawSearch();
}
function search(){drawSearch();if(query)runSearch()}
function drawSearch(){
 const res=results||[],mineN=res.filter(x=>x.own).length;
 $('main').innerHTML=`<section id="searchPage"><div class="view-header"><div><h2>合同检索</h2><p>检索平台上的全部合同。他人上传的合同只能查看基本信息，原文只有上传者本人可见。</p></div></div>
 <div class="panel search-panel"><div class="panel-title"><h2>搜索合同与业务经验</h2></div>
  <form id="searchForm"><div class="search-row"><input id="kw" maxlength="200" value="${esc(query)}" placeholder="搜索关键词、项目名称、服务领域，多个词用空格 / 逗号 / 分号分隔" aria-label="搜索关键词"><button class="btn btn-primary" type="submit">搜索</button></div></form>
  <div class="match-mode"><label for="matchMode">多个关键词</label><select id="matchMode" class="ctl"><option value="all"${any?'':' selected'}>全部包含</option><option value="any"${any?' selected':''}>包含任一</option></select></div>
  <div class="suggestions"><span>试试搜索</span>${['SAP 验收','抽样','SOC 2','剔除法'].map(k=>`<button type="button" data-key="${k}">${k}</button>`).join('')}</div></div>
 ${results?`<p class="results-summary">共 ${res.length} 份：我上传 ${mineN} 份，他人上传 ${res.length-mineN} 份。虚线标签表示该词出现在正文中（全文命中），不显示原句。</p>
 <div class="contract-table-wrap"><table class="contract-table"><thead><tr><th>项目名称</th><th>甲方</th><th>签约时间</th><th>原始关键词</th><th>EIC</th><th>小秘书</th><th>上传者</th><th>操作</th></tr></thead><tbody>
 ${res.length?res.map(c=>`<tr><td><div class="project-name">${esc(c.title)}</div></td><td>${esc(c.company)}</td><td class="nowrap">${esc(c.signDate)}</td><td>${kws(c.keywords,c.textHits)}</td><td class="nowrap">${esc(c.eic)}</td><td class="nowrap">${esc(c.assistant)}</td><td><span class="owner-tag ${c.own?'mine':'others'}">${c.own?'我上传':esc(c.uploader)}</span></td><td><div class="row-actions">${c.own?`<button class="row-action-btn" data-orig="${c.id}" title="查看原文" aria-label="查看原文">${I.eye}</button>`:`<button class="row-action-btn" data-info="${c.id}" title="查看（他人上传，只读）" aria-label="查看基本信息">${I.eye}</button><span class="readonly-note">只读</span>`}</div></td></tr>`).join(''):'<tr class="empty-row"><td colspan="8">没有匹配的合同</td></tr>'}
 </tbody></table></div>`:''}</section>`;
}
async function showOriginal(id){
 try{const c=await api('GET',`/api/contracts/${id}/text`);
  let t=esc(c.text);query.split(/[\s,，;；、]+/).filter(Boolean).forEach(w=>{t=t.split(esc(w)).join(`<mark>${esc(w)}</mark>`)});
  openDlg(c.title,`<div class="banner ok">你是上传者，可以查看原文。</div><div class="full">${t}</div>`)}catch(e){fail(e)}
}
async function showInfo(id){
 try{const c=await api('GET',`/api/contracts/${id}`);
  const f=[['项目名称',c.title],['上传者ID',c.uploaderEmail],['客户名称（甲方）',c.company],['乙方',c.partyB],['签约时间',c.signDate],['服务领域',c.service],['Eng code',c.code],['EIC',c.eic],['小秘书',c.assistant]];
  openDlg(c.title,`<p class="readonly-banner">他人上传的合同，仅可查看基本信息。原文、原件下载与定位到识别全文均不可用。</p><dl class="facts">${f.map(([k,v])=>`<dt>${k}</dt><dd>${esc(v||'—')}</dd>`).join('')}<dt>原始关键词</dt><dd>${kws(c.keywords)}</dd></dl>`)}catch(e){fail(e)}
}

/* ---------- AI 生成 SOW（对话收集信息；起草在服务端：检索脱敏条款 + 大模型） ---------- */
const STDOK={'SOC 1':['SSAE 18','ISAE 3402'],'SOC 2':['SSAE 18','ISAE 3000','AICPA TSC']};
const SVC=[['ITGC 测试',/ITGC|一般控制/i],['业财数据核查',/业财|数据核查/],['内部控制测试',/内控|内部控制/],['数据安全评估',/数据安全/]];
const SOC_EXAMPLE='星河支付，产品「星河收单平台」，SOC 2 Type 2，ISAE 3000';
const NUM={'1':'1','2':'2','I':'1','II':'2','一':'1','二':'2'};
let chat,draft,draftModel='';
function resetChat(){
 chat={msgs:[{ai:1,t:'你好，我来帮你起草 SOW。这次要起草哪类合同？\n\n· SOC 鉴证报告（SOC 1 / SOC 2）\n· 其他服务合同（如 ITGC 测试、业财数据核查、内控测试）\n\n也可以直接描述需求，例如「给远帆物流起草一份 ITGC 测试合同」。'}],
  chips:['SOC 鉴证报告','其他服务合同','给远帆物流起草一份 ITGC 测试合同'],flow:null,step:'start',d:{},busy:false,asking:null,queue:[]};draft=null;draftModel=''}
resetChat();
const say=(t,chips=[])=>{chat.msgs.push({ai:1,t});chat.chips=chips};
async function busy(fn){chat.busy=true;sow();try{await fn()}catch(e){say('出错了：'+e.message,['重新开始'])}chat.busy=false;if(view==='sow')sow()}
function findCompany(t){
 const m=t.match(/公司(?:名称)?\s*[:：是为]\s*([^\s，,；;。]+)/)||t.match(/([一-龥]{2,16}(?:股份有限公司|有限责任公司|有限公司|集团))/)||t.match(/给([一-龥]{2,10}?)起草/)||t.match(/^([一-龥]{2,8})[，,]/);
 return m?m[1]:null;
}
const dates=t=>[...t.matchAll(/(\d{4})\s*[-\/.年]\s*(\d{1,2})\s*[-\/.月]\s*(\d{1,2})\s*日?/g)].map(m=>`${m[1]}-${m[2].padStart(2,'0')}-${m[3].padStart(2,'0')}`);
function parseSOC(t,d){
 const before=JSON.stringify(d),t2=t.replace(/子服务机构[^，,；;。]*/g,'');
 const c=findCompany(t2);if(c)d.company=c;
 const pm=t2.match(/(?:产品|系统)(?:名称)?\s*[:：是为]?\s*[「“"]?([^\s，,；;。」”"]{2,30})/);if(pm&&!/^名称/.test(pm[1]))d.product=pm[1];
 const sm=t.match(/SOC\s*([12])/i);if(sm)d.soc='SOC '+sm[1];
 const tm=t.match(/(?:Type|类型)\s*(II|I|[12一二])/i);if(tm)d.t=NUM[tm[1].toUpperCase()]||NUM[tm[1]];
 const std=[];if(/SSAE\s*-?\s*18/i.test(t))std.push('SSAE 18');if(/3402/.test(t))std.push('ISAE 3402');if(/ISAE\s*3000|\b3000\b/i.test(t))std.push('ISAE 3000');if(/TSC|信任服务/i.test(t))std.push('AICPA TSC');if(std.length)d.std=std;
 const ds=dates(t);if(ds.length)d.dates=ds;
 if(/中英/.test(t))d.lang='中英文';else if(/英文/.test(t))d.lang='英文';else if(/中文/.test(t))d.lang='中文';
 if(/(不涉及|没有|无|不包括)\s*子服务/.test(t))d.sub='不涉及';
 else if(/子服务/.test(t)){d.sub='涉及';const n=t.match(/子服务机构\s*(?:为|是|[:：])?\s*([^\s，,；;。]+?(?:公司|机构|中心))/);if(n)d.subName=n[1]}
 if(/剔除|carve/i.test(t)){d.method='剔除法';d.sub=d.sub||'涉及'}else if(/纳入|inclusive/i.test(t)){d.method='纳入法';d.sub=d.sub||'涉及'}
 if(/^涉及$/.test(t.trim()))d.sub='涉及';
 if(JSON.stringify(d)===before&&t.trim().length<=40){const v=t.trim();if(chat.asking==='product')d.product=v;else if(chat.asking==='company')d.company=v;else if(chat.asking==='subName')d.subName=v}
}
function socCheck(d){
 const miss=[],warn=[];
 if(!d.company)miss.push(['company','公司名称']);
 if(!d.product)miss.push(['product','产品或系统名称']);
 if(!d.soc||!d.t)miss.push(['type','报告类型（SOC 1 / SOC 2，Type 1 / Type 2）']);
 if(d.std&&d.soc){const ok=STDOK[d.soc],bad=d.std.filter(s=>!ok.includes(s));if(bad.length){warn.push(`${bad.join('、')} 一般不用于 ${d.soc}，${d.soc} 可选 ${ok.join('、')}。`);d.std=d.std.filter(s=>ok.includes(s))}}
 if(!d.std||!d.std.length)miss.push(['std',d.soc?`适用标准（${d.soc} 可选 ${STDOK[d.soc].join('、')}）`:'适用标准（如 SSAE 18、ISAE 3402、ISAE 3000、AICPA TSC）']);
 if(d.dates&&d.t==='1'&&d.dates.length!==1){warn.push('Type 1 是时点报告，只需要一个基准日。');d.dates=null}
 if(d.dates&&d.t==='2'&&(d.dates.length!==2||d.dates[1]<=d.dates[0])){warn.push('Type 2 需要起止两个日期，且结束日期要晚于开始日期。');d.dates=null}
 if(!d.dates)miss.push(['period',d.t==='1'?'基准日':d.t==='2'?'报告期间（起止日期）':'报告期间（Type 1 填基准日，Type 2 填起止日期）']);
 if(!d.lang)miss.push(['lang','报告语言']);
 if(!d.sub)miss.push(['sub','是否涉及子服务机构']);
 else if(d.sub==='涉及'){if(!d.subName)miss.push(['subName','子服务机构名称']);if(!d.method)miss.push(['method','子服务机构采用纳入法还是剔除法'])}
 return{miss,warn};
}
function socChips(k,d){
 return {type:['SOC 1 Type 1','SOC 1 Type 2','SOC 2 Type 1','SOC 2 Type 2'],
  std:d.soc==='SOC 1'?['SSAE 18','ISAE 3402','SSAE 18 和 ISAE 3402']:['SSAE 18 和 AICPA TSC','ISAE 3000 和 AICPA TSC'],
  period:d.t==='1'?['基准日 2026-06-30']:['2026-01-01 至 2026-12-31'],
  lang:['中文','英文','中英文'],sub:['不涉及子服务机构','涉及，子服务机构为示例云计算有限公司，剔除法'],
  subName:['示例云计算有限公司'],method:['纳入法','剔除法']}[k]||[];
}
function socReply(){
 const d=chat.d,{miss,warn}=socCheck(d);
 if(!miss.length){chat.asking=null;return finish()}
 chat.asking=miss[0][0];
 const got=[d.company,d.product,d.soc&&d.t,d.std?.length,d.dates,d.lang,d.sub].some(Boolean);
 say(`${warn.length?warn.join('\n')+'\n\n':''}${got?'收到。':''}${miss.length===1?'还需要：'+miss[0][1]+'。':'还需要以下信息：\n'+miss.map(m=>'· '+m[1]).join('\n')}`,socChips(miss[0][0],d));
}
function parseOther(t,d){
 const c=findCompany(t);if(c)d.company=c;
 for(const[n,re]of SVC)if(re.test(t))d.svc=n;
 const sys=new Set(d.sys||[]);(t.match(/SAP(?:\s*S\/4HANA)?|Oracle|用友|金蝶|ERP|TMS|HIS|WMS|CRM/gi)||[]).forEach(x=>sys.add(x.toUpperCase()==='SAP'?'SAP':x));
 (t.match(/[一-龥A-Za-z]{2,8}系统/g)||[]).filter(x=>!/涉及系统|信息系统|哪些系统/.test(x)).forEach(x=>sys.add(x));if(sys.size)d.sys=[...sys];
 if(/建议书/.test(t)&&/报告/.test(t))d.deliv='测试报告 + 管理建议书';else if(/仅.*报告|只.*报告/.test(t))d.deliv='测试报告';
 const am=t.match(/[^，,；;。]*验收[^，,；;。]*/);if(am)d.accept=am[0].trim();
}
function otherReply(){
 const d=chat.d,miss=[];
 if(!d.company)miss.push('公司名称');if(!d.svc)miss.push('服务类型或关键词（如 ITGC 测试、业财数据核查、内控测试）');
 if(miss.length){say(`还需要：${miss.join('、')}。`,miss.length===2?['远帆物流股份有限公司，ITGC 测试']:d.company?['ITGC 测试','业财数据核查','内部控制测试']:[]);return}
 chat.step='o_search';
 busy(async()=>{
  const {systems}=await api('POST','/api/sow/hints',{svc:d.svc,sys:d.sys||[]}),q=[];
  if(systems.length)q.push({k:'sys',t:`同类合同里常见的系统还有 ${systems.join('、')}。这些系统要纳入本次测试范围吗？`,c:['全部纳入',`只纳入 ${systems[0]}`,'都不纳入'],pub:systems});
  else if(!d.sys?.length)q.push({k:'sys',t:'本次涉及哪些系统？不确定的话我会在草稿里标为待确认。',c:['ERP 系统','暂不确定']});
  if(!d.deliv)q.push({k:'deliv',t:'交付成果方面，同类项目通常是「测试报告 + 管理建议书」，这次也这样写吗？',c:['可以','仅测试报告']});
  if(!d.accept)q.push({k:'accept',t:'验收口径还没确定。同类合同常见两种写法：提交后若干工作日内确认、逾期视为验收；或以双方签字的验收单为准。这次用哪种？',c:['提交后 10 个工作日内确认，逾期视为验收','以双方签字的验收单为准','暂不确定']});
  chat.queue=q;if(q.length>1)say(`有 ${q.length} 处需要你确认。`);
  nextConfirm();
 });
}
function nextConfirm(){
 const q=chat.queue.shift();
 if(!q){chat.asking=null;return finish()}
 chat.step='o_confirm';chat.asking=q.k;chat.pub=q.pub||[];say(q.t,q.c);
}
function confirmAnswer(t){
 const d=chat.d,k=chat.asking;
 if(k==='sys'){const base=d.sys||[];d.sys=t.startsWith('全部')?[...base,...chat.pub]:t.startsWith('只纳入')?[...base,t.slice(4)]:/都不|暂不/.test(t)?base:[...base,t]}
 else if(k==='deliv')d.deliv=t==='可以'?'测试报告 + 管理建议书':t;
 else if(k==='accept')d.accept=t;
 nextConfirm();
}
function finish(){
 chat.step='drafting';
 busy(async()=>{
  const r=await api('POST','/api/sow/draft',{flow:chat.flow,fields:chat.d});
  draft=r.blocks.map(b=>b.h?`<h4>${mark(b.h)}</h4>`:`<p>${mark(b.p)}</p>`).join('');draftModel=r.model;chat.step='done';
  const n=(draft.match(/【待确认】/g)||[]).length;
  say(`${chat.flow==='soc'?'信息齐了，':''}草稿已生成${r.model?`（${r.model} 起草）`:chat.flow==='soc'?'':'（未接大模型，按模板起草）'}。${n?`有 ${n} 处标黄的待确认项，`:''}右侧可以直接修改并导出 Word。`,['这条验收标准参考了哪份合同？','重新开始']);
 });
}
const mark=s=>esc(s).replace(/【待确认】([^。；，,\s]*)/g,(m,w)=>`<span class="tbc">【待确认】${w}</span>`);
function onSay(text){
 if(chat.busy)return;
 const d=chat.d;chat.msgs.push({ai:0,t:text});chat.chips=[];
 if(/哪份合同|来源|出自/.test(text)){say('这个我没法提供：起草时参考的合同不显示来源，也不说明某条内容来自哪份合同。如果需要查合同，可以到「合同检索」按关键词搜索。',draft?['重新开始']:[]);return sow()}
 if(text==='重新开始'){resetChat();return sow()}
 if(chat.step==='start'){
  if(/SOC/i.test(text)){chat.flow='soc';chat.step='soc';parseSOC(text,d);
   if(Object.keys(d).length)socReply();
   else{chat.asking='company';say('好的，请提供以下信息，可以写在一条消息里：\n\n1. 公司名称\n2. 产品或系统名称\n3. 报告类型：SOC 1 / SOC 2，Type 1 / Type 2\n4. 适用标准：如 SSAE 18、ISAE 3402、ISAE 3000、AICPA TSC\n5. 报告期间：Type 2 填起止日期，Type 1 填基准日\n6. 报告语言\n7. 是否涉及子服务机构；涉及的话写名称，以及采用纳入法还是剔除法\n\n缺什么我再问你。',[SOC_EXAMPLE])}}
  else{parseOther(text,d);
   if(d.company||d.svc){chat.flow='other';chat.step='o_collect';otherReply()}
   else if(/其他|服务合同/.test(text)){chat.flow='other';chat.step='o_collect';say('好的，请尽量提供：\n\n1. 公司名称\n2. 服务类型或关键词（如 ITGC 测试、业财数据核查、内控测试）\n3. 已知涉及的系统（不确定可以不写）\n4. 交付要求、验收口径（有就写）',['远帆物流股份有限公司，ITGC 测试，涉及 SAP','华澜医疗，业财数据核查','公司：海川新能源，内控测试'])}
   else say('明白。这次是 SOC 鉴证报告，还是其他服务合同？',['SOC 鉴证报告','其他服务合同'])}
 }
 else if(chat.step==='soc'){parseSOC(text,d);socReply()}
 else if(chat.step==='o_collect'){parseOther(text,d);otherReply()}
 else if(chat.step==='o_confirm')confirmAnswer(text);
 else if(chat.step==='done')say('草稿已经生成了。可以在右侧直接修改，或者点「重新开始」起草新的一份。',['这条验收标准参考了哪份合同？','重新开始']);
 sow();
}
function collected(){
 const d=chat.d,v=x=>x?`<dd>${esc(x)}</dd>`:'<dd class="hint">待补充</dd>';
 if(chat.flow==='soc')return `<dl class="facts">${[['公司名称',d.company],['产品或系统',d.product],['报告类型',d.soc&&d.t?`${d.soc} Type ${d.t}`:''],['适用标准',(d.std||[]).join('、')],['报告期间',d.dates?(d.t==='1'?d.dates[0]:d.dates.join(' 至 ')):''],['报告语言',d.lang],['子服务机构',d.sub==='不涉及'?'不涉及':d.sub?[d.subName,d.method].filter(Boolean).join('，')||'涉及':'']].map(([k,x])=>`<dt>${k}</dt>${v(x)}`).join('')}</dl>`;
 if(chat.flow==='other')return `<dl class="facts">${[['公司名称',d.company],['服务类型',d.svc],['涉及系统',(d.sys||[]).join('、')],['交付成果',d.deliv],['验收口径',d.accept]].map(([k,x])=>`<dt>${k}</dt>${v(x)}`).join('')}</dl>`;
 return '<p class="hint">选择合同类型后，这里显示已收集的信息；信息齐全后生成草稿。</p>';
}
function sow(){
 const n=draft?(draft.match(/【待确认】/g)||[]).length:0;
 $('main').innerHTML=`<div class="view-header"><div><h2>AI 生成 SOW</h2><p>描述要起草的合同，AI 会追问缺少的信息，再参考平台上同类合同的脱敏条款生成草稿。</p></div></div>
 <div class="two"><section class="panel chat"><div class="panel-title"><span class="step">01</span><h2>AI 对话</h2></div><div class="log" id="log">${chat.msgs.map(m=>`<div class="m ${m.ai?'ai':'me'}">${esc(m.t)}</div>`).join('')}${chat.busy?`<div class="m ai hint">${chat.step==='drafting'?'正在起草，大模型可能需要几十秒……':'正在输入……'}</div>`:''}</div>
  <div class="chips">${chat.busy?'':chat.chips.map(c=>`<button data-chip="${esc(c)}">${esc(c)}</button>`).join('')}</div>
  <form class="send" id="send"><input type="text" id="say" class="ctl" placeholder="输入消息，可以一次写多项信息" aria-label="输入消息" ${chat.busy?'disabled':''}><button class="btn btn-primary" ${chat.busy?'disabled':''}>发送</button></form></section>
 <section class="panel"><div class="panel-title"><span class="step">02</span><h2>${draft?'草稿预览':'已收集信息'}</h2><span class="hint" style="margin-left:auto">${draft?`可直接修改 · 待确认 ${n} 项`:''}</span></div>
  ${draft?`<div class="doc" id="doc" contenteditable="true">${draft}</div><div class="btn-row"><button class="btn btn-primary" id="export">导出 Word</button><button class="btn btn-ghost" id="copy">复制全文</button></div>`:collected()}</section></div>`;
 const l=$('log');l.scrollTop=l.scrollHeight;
}
async function exportWord(){
 const doc=$('doc'),text=[...doc.children].map(e=>e.innerText.trim()).filter(Boolean).join('\n');
 try{const blob=await api('POST','/api/sow/export',{text},{blob:true});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='SOW草稿.docx';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}catch(e){fail(e)}
}

/* ---------- 项目池 ---------- */
let projects=[],importRows=null,importFile=null;
async function pool(){try{projects=await api('GET','/api/projects')}catch(e){return fail(e)}drawPool()}
function drawPool(){
 const ST={new:'新增',upd:'更新',same:'无变化',bad:'问题'};
 $('main').innerHTML=`<div class="view-header"><div><h2>项目池</h2><p>上传 Excel 后按表头识别「客户名称、项目名称、Eng code、EM、归档日期」（可选「小秘书」「服务领域」），预览确认后写入。EM 登记为该 Eng code 的 EIC。</p></div><div class="view-actions"><button class="btn btn-primary" id="imp">导入 Excel</button></div></div>
 ${importRows?`<section class="panel" style="margin-bottom:18px"><div class="panel-title"><span class="step">01</span><h2>导入预览</h2></div><div class="scroll"><table class="mini"><thead><tr><th>客户名称</th><th>项目名称</th><th>Eng code</th><th>EM</th><th>小秘书</th><th>归档日期</th><th>结果</th></tr></thead><tbody>${importRows.map(r=>`<tr><td>${esc(r.company)}</td><td>${esc(r.name)}</td><td class="nowrap">${esc(r.code)}</td><td class="nowrap">${esc(r.em)}</td><td class="nowrap">${esc(r.assistant.join('、'))}</td><td class="nowrap">${esc(r.archived)}</td><td><span class="st ${r.st==='bad'?'bad':r.st==='new'?'new':'upd'}">${ST[r.st]}</span>${r.why?`<div class="hint">${esc(r.why)}</div>`:''}</td></tr>`).join('')}</tbody></table></div><div class="btn-row"><button class="btn btn-primary" id="impOk">确认导入（跳过问题行）</button><button class="btn btn-ghost" id="impNo">取消</button></div></section>`:''}
 <div class="contract-table-wrap"><table class="contract-table" style="min-width:760px"><thead><tr><th>客户名称</th><th>项目名称</th><th>Eng code</th><th>EM</th><th>小秘书</th><th>归档日期</th></tr></thead><tbody>${projects.length?projects.map(p=>`<tr><td>${esc(p.company)}</td><td>${esc(p.name)}</td><td class="nowrap">${esc(p.code)}</td><td class="nowrap">${esc(p.eic||'—')}</td><td class="nowrap">${esc(p.assistant||'—')}</td><td class="nowrap">${esc(p.archived)}</td></tr>`).join(''):'<tr class="empty-row"><td colspan="6">项目池为空，请导入 Excel</td></tr>'}</tbody></table></div>`;
}

/* ---------- 用户与角色 ---------- */
let admin={users:[],roles:[]},transfer=[],auditRows=[],clauseStats={},tSel=null,newRole={name:'',perms:['search']},pendingDel=null;
async function usersView(){
 try{[admin,transfer,auditRows,clauseStats]=await Promise.all([api('GET','/api/admin/users'),api('GET','/api/admin/transfer'),api('GET','/api/admin/audit'),api('GET','/api/admin/clauses')])}catch(e){return fail(e)}
 drawUsers();
}
function drawUsers(){
 const c=transfer.find(x=>x.id===tSel)||transfer[0];if(c)tSel=c.id;
 const box=(id,k,on,dis)=>`<label class="pchk"><input type="checkbox" data-perm="${k}" data-r="${esc(id)}"${on?' checked':''}${dis?' disabled':''}> ${PERM_LABEL[k]}</label>`;
 const ADMIN='角色管理员';
 $('main').innerHTML=`<div class="view-header"><div><h2>用户与角色</h2><p>角色决定能用哪些功能；能否向某个 Eng code 上传，还要看项目池登记。任何角色都不能查看他人上传的合同原文。</p></div></div>
 <div class="two"><div style="display:grid;gap:18px"><section class="panel"><div class="panel-title"><span class="step">01</span><h2>系统角色</h2><span class="hint" style="margin-left:auto">${admin.roles.length} 个角色</span></div>
  ${admin.roles.map(r=>`<div class="role-card"><div class="role-head"><b>${esc(r.name)}</b>${r.builtin?'<span class="st upd">内置</span>':''}<span class="hint">${r.users} 个账号</span>
   ${r.builtin?'':r.users?'<span class="hint" style="margin-left:auto">账号改为其他角色后才能删除</span>':pendingDel===r.name?`<span style="margin-left:auto;display:flex;gap:6px"><button class="btn btn-ghost" data-delrole-cancel="1">取消</button><button class="btn btn-danger" data-delrole-ok="${esc(r.name)}">确认删除</button></span>`:`<button class="btn btn-ghost" style="margin-left:auto" data-delrole="${esc(r.name)}">删除</button>`}</div>
   <div class="perms">${cfg.perms.map(k=>box(r.name,k,r.perms.includes(k),r.name===ADMIN&&k==='users')).join('')}</div></div>`).join('')}
  <div class="role-card new"><div class="role-head"><b>新建角色</b></div>
   <input type="text" id="nrName" class="ctl wide" placeholder="角色名称，例如：只读查询人员" value="${esc(newRole.name)}" maxlength="20" aria-label="新角色名称">
   <div class="perms">${cfg.perms.map(k=>box('__new',k,newRole.perms.includes(k),false)).join('')}</div>
   <div class="btn-row"><button class="btn btn-primary" id="nrAdd">新建角色</button></div></div></section>
  <section class="panel"><div class="panel-title"><span class="step">02</span><h2>SOW 检索库</h2></div><p class="hint">平台合同自动切成脱敏条款：${clauseStats.platform??0} 条；本地导入：${clauseStats.local??0} 条。本地用 cloud/ingest_local.py 生成 clauses.jsonl，检查后在这里导入。</p>
   <div class="btn-row"><button class="btn btn-ghost" id="clauseImp">导入 clauses.jsonl</button></div></section></div>
 <div style="display:grid;gap:18px">
 <section class="panel"><div class="panel-title"><span class="step">03</span><h2>账号与角色</h2></div><div class="scroll"><table class="mini"><thead><tr><th>姓名</th><th>账号</th><th>系统角色</th></tr></thead><tbody>${admin.users.map(u=>`<tr><td class="nowrap">${esc(u.name)}</td><td>${esc(u.email)}</td><td><select class="ctl" data-role="${esc(u.id)}" aria-label="${esc(u.name)} 的系统角色" ${u.id===me.id?'disabled':''}>${admin.roles.map(r=>`<option${r.name===u.role?' selected':''}>${esc(r.name)}</option>`).join('')}</select></td></tr>`).join('')}</tbody></table></div>
  <form id="addUser" style="margin-top:12px"><div class="form-grid"><input class="ctl" id="nuEmail" placeholder="公司邮箱" required><input class="ctl" id="nuName" placeholder="姓名" required><select class="ctl" id="nuRole">${admin.roles.map(r=>`<option>${esc(r.name)}</option>`).join('')}</select><input class="ctl" id="nuPw" type="password" placeholder="初始密码（统一登录可留空）" autocomplete="new-password"></div><div class="btn-row"><button class="btn btn-ghost">新建账号</button></div></form></section>
 <section class="panel"><div class="panel-title"><span class="step">04</span><h2>转移上传者</h2></div><p class="hint">上传者离职或调岗时使用，只能转给同一 Eng code 登记的 EIC / 小秘书。</p>
  <label class="f" for="tc">合同</label><select id="tc" class="ctl wide">${transfer.map(x=>`<option value="${x.id}"${x.id===tSel?' selected':''}>${esc(x.title)}（${esc(x.uploader)}）</option>`).join('')}</select>
  <label class="f" for="tu">转给</label><select id="tu" class="ctl wide">${(c?.to||[]).map(m=>`<option value="${esc(m.id)}">${esc(m.name)} · ${esc(m.role)}</option>`).join('')}</select>
  <div class="btn-row"><button class="btn btn-primary" id="tgo" ${c?.to.length?'':'disabled'}>转移</button></div></section>
 <section class="panel"><div class="panel-title"><span class="step">05</span><h2>审计日志</h2></div><div class="scroll"><table class="mini"><tbody>${auditRows.slice(0,10).map(a=>`<tr><td class="nowrap hint">${esc(a.at)}</td><td class="nowrap">${esc(a.who)}</td><td class="nowrap">${esc(a.act)}</td><td>${esc(a.target)}</td></tr>`).join('')}</tbody></table></div></section>
 </div></div>`;
}

/* ---------- 事件 ---------- */
const act=async(fn,ok)=>{try{await fn();if(ok)toast(ok)}catch(e){fail(e)}};
document.addEventListener('click',e=>{
 const t=e.target.closest('button');if(!t)return;
 if(t.dataset.pal){document.documentElement.dataset.palette=t.dataset.pal;document.querySelectorAll('[data-pal]').forEach(b=>b.setAttribute('aria-pressed',b===t))}
 else if(t.dataset.view){view=t.dataset.view;render()}
 else if(t.dataset.orig)showOriginal(+t.dataset.orig);
 else if(t.dataset.info)showInfo(+t.dataset.info);
 else if(t.dataset.key){query=t.dataset.key;runSearch()}
 else if(t.dataset.del){if(confirm('删除后原件、识别结果和脱敏条款一起删除，不能恢复。确定删除？'))act(()=>api('DELETE','/api/contracts/'+t.dataset.del),'已删除原件、识别结果与脱敏条款').then(loadMine)}
 else if(t.dataset.chip)onSay(t.dataset.chip);
 else if(t.id==='uploadBtn')$('file').click();
 else if(t.id==='dlgClose')$('dlg').close();
 else if(t.id==='logout')api('POST','/api/logout').finally(()=>{me=null;showLogin()});
 else if(t.id==='export')exportWord();
 else if(t.id==='copy'){navigator.clipboard?.writeText($('doc').innerText).then(()=>toast('已复制草稿全文'),()=>toast('浏览器不允许复制，请手动选择文本'))}
 else if(t.id==='imp')$('impFile').click();
 else if(t.id==='impNo'){importRows=null;importFile=null;drawPool()}
 else if(t.id==='impOk')act(async()=>{const r=await api('POST','/api/pool/import?confirm=1',importFile);importRows=null;importFile=null;toast(`已导入：新增 ${r.new}，更新 ${r.upd}，跳过问题行 ${r.bad}`);await pool()});
 else if(t.id==='clauseImp')$('clauseFile').click();
 else if(t.dataset.delrole){pendingDel=t.dataset.delrole;drawUsers()}
 else if(t.dataset.delroleCancel){pendingDel=null;drawUsers()}
 else if(t.dataset.delroleOk){const n=t.dataset.delroleOk;pendingDel=null;act(()=>api('DELETE','/api/admin/roles/'+encodeURIComponent(n)),`已删除角色「${n}」`).then(usersView)}
 else if(t.id==='nrAdd')act(async()=>{await api('POST','/api/admin/roles',{name:newRole.name,perms:newRole.perms});toast(`已新建角色「${newRole.name.trim()}」`);newRole={name:'',perms:['search']};await usersView()});
 else if(t.id==='tgo')act(()=>api('POST','/api/admin/transfer',{id:tSel,to:$('tu').value}),'已转移，原文现在只对新上传者可见').then(usersView);
});
document.addEventListener('change',e=>{
 const t=e.target;
 if(t.id==='file'){sendFiles([...t.files]);t.value=''}
 else if(t.id==='mode')mode=t.value;
 else if(t.id==='matchMode'){any=t.value==='any';runSearch()}
 else if(t.id==='impFile'&&t.files[0]){importFile=t.files[0];t.value='';act(async()=>{importRows=await api('POST','/api/pool/import',importFile);drawPool()})}
 else if(t.id==='clauseFile'&&t.files[0]){const f=t.files[0];t.value='';act(async()=>{const r=await api('POST','/api/admin/clauses',f);toast(`已导入 ${r.imported} 条脱敏条款`);await usersView()})}
 else if(t.id==='tc'){tSel=+t.value;drawUsers()}
 else if(t.dataset.perm){const k=t.dataset.perm,id=t.dataset.r;
  if(id==='__new'){newRole.perms=t.checked?[...newRole.perms,k]:newRole.perms.filter(x=>x!==k);return}
  const r=admin.roles.find(x=>x.name===id),next=t.checked?[...r.perms,k]:r.perms.filter(x=>x!==k);
  act(async()=>{await api('PUT','/api/admin/roles/'+encodeURIComponent(id),{perms:next});me=await api('GET','/api/me');chrome()},'已修改角色权限').finally(usersView)}
 else if(t.dataset.role){act(()=>api('PUT','/api/admin/users/'+encodeURIComponent(t.dataset.role),{role:t.value}),'已修改系统角色').finally(usersView)}
});
let codeTimer,filterTimer;
document.addEventListener('input',e=>{
 if(e.target.id==='doc'){draft=e.target.innerHTML;return}
 if(e.target.id==='nrName'){newRole.name=e.target.value;return}
 if(e.target.id==='code'){codeText=e.target.value;clearTimeout(codeTimer);codeTimer=setTimeout(lookup,300);return}
 if(e.target.id==='filter'){filter=e.target.value;clearTimeout(filterTimer);filterTimer=setTimeout(loadMine,300)}
});
document.addEventListener('submit',e=>{
 e.preventDefault();
 if(e.target.id==='loginForm'){$('loginErr').textContent='';api('POST','/api/login',{email:$('email').value,password:$('password').value},{quiet:true}).then(start,err=>{$('loginErr').textContent=err.message})}
 else if(e.target.id==='send'){const v=$('say').value.trim();if(v)onSay(v)}
 else if(e.target.id==='searchForm'){query=$('kw').value;runSearch()}
 else if(e.target.id==='addUser')act(async()=>{await api('POST','/api/admin/users',{email:$('nuEmail').value,name:$('nuName').value,role:$('nuRole').value,password:$('nuPw').value});await usersView()},'已新建账号');
});
start();
}
