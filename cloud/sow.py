"""SOW 起草：SOC 用固定模板；其他服务合同用检索到的脱敏条款 + 大模型起草，未配置模型时用模板。

起草结果是区块列表 [{'h': 标题} | {'p': 段落}]，段落里用【待确认】标出需要人工确认的内容。
返回给浏览器的内容不含来源合同的编号、名称或原句出处。
"""
import io
import re
from collections import Counter

import llm
import rag

PARTY_B = '示例咨询服务有限公司'
GENERAL = '保密、知识产权、责任限制、付款与争议解决等，使用统一标准文本（不由 AI 改写）。'
KNOWN_SYSTEMS = re.compile(r'SAP(?:\s*S/4HANA)?|Oracle(?:\s*EBS)?|用友|金蝶|ERP|TMS|WMS|HIS|CRM|MES')
SEGMENT = re.compile(r'[\s及和与或、，,；;。：:（）()“”"【】的]|执行|针对|对|包括|覆盖|使用|之间')
NOT_SYSTEM = re.compile(r'^(?:信息|涉及|哪些|相关|业务|财务|该|本|上述|内部|计算机|管理|第三方|云)?(?:系统|平台)$|一般控制|【')


def system_names(text):
    names = set(KNOWN_SYSTEMS.findall(text))
    for seg in SEGMENT.split(text):
        if 3 <= len(seg) <= 10 and seg.endswith(('系统', '平台')) and not NOT_SYSTEM.search(seg):
            names.add(seg)
    return names
PENDING = '【待确认】'
SECTIONS = ['一、项目背景与目标', '二、服务范围', '三、测试指标', '四、交付成果', '五、验收标准']


def tbc(what):
    return PENDING + what


def similar(store, service, extra='', top=6):
    """同类服务的脱敏条款（只在服务端使用）。"""
    rows = store.q('SELECT category, service, text FROM clauses')
    same = [r for r in rows if service and service in (r['service'] or '')] or rows
    return rag.rank(' '.join([service or '', extra]), same, top=top)


def hints(store, service, known=()):
    """同类合同里常见的系统名，供“要不要纳入范围”的确认；不返回来源。"""
    counts = Counter()
    for clause in similar(store, service, '系统 范围', top=20):
        for name in system_names(clause['text']):
            counts[name.strip()] += 1
    known = [k.lower() for k in known]
    return [n for n, _ in counts.most_common(8) if not any(k in n.lower() or n.lower() in k for k in known)][:3]


def soc_draft(d):
    t = d['t']
    period = d['dates'][0] if t == '1' else f"{d['dates'][0]} 至 {d['dates'][1]}"
    if d.get('sub') == '涉及':
        if d.get('method') == '纳入法':
            sub = f"本次鉴证对 {d.get('subName')} 采用纳入法，其相关控制纳入系统描述与测试范围。"
        else:
            sub = f"本次鉴证对 {d.get('subName')} 采用剔除法，其相关控制不纳入测试范围，系统描述中列明委托方需要的补充性子服务机构控制。"
    else:
        sub = '本次鉴证不涉及子服务机构。'
    report = (f'Type 1：就控制设计的恰当性出具报告，基准日为 {period}。' if t == '1'
              else f'Type 2：就控制设计的恰当性及运行的有效性出具报告，报告期间为 {period}。')
    return [{'h': f"{d['soc']} Type {t} 鉴证业务约定书"}, {'p': f"委托方：{d['company']}"}, {'p': f'受托方：{PARTY_B}'},
            {'h': '一、鉴证对象'}, {'p': f"委托方「{d['product']}」的系统描述及相关控制。"},
            {'h': '二、适用标准'}, {'p': '、'.join(d['std']) + '。'},
            {'h': '三、报告类型与期间'}, {'p': report},
            {'h': '四、子服务机构'}, {'p': sub},
            {'h': '五、交付成果'}, {'p': f"{d['soc']} Type {t} 鉴证报告（{d['lang']}）。"},
            {'h': '六、通用条款'}, {'p': GENERAL}]


def template_body(d):
    svc, systems = d.get('svc', ''), '、'.join(d.get('sys') or []) or tbc('涉及系统')
    if 'ITGC' in svc:
        indicators = [f"1. 访问控制：抽样检查新增账号的审批记录，样本量 {tbc('样本量')}；离职人员账号应在 {tbc('停用时限')} 内停用。",
                      '2. 程序变更：抽样检查变更的测试记录与上线审批。', '3. 计算机运行：检查批处理作业监控与异常处理记录。']
    elif '数据核查' in svc:
        indicators = [f"1. 完整性：业务系统结算记录与总账收入差异率不超过 {tbc('差异率阈值')}。",
                      '2. 准确性：按月抽样核对金额与科目。', '3. 及时性：结算数据于次日入账。']
    else:
        indicators = ['1. 控制设计：评价关键控制设计是否能防止或发现错报。', f"2. 运行有效性：按控制频率抽样测试，样本量 {tbc('样本量')}。"]
    accept = d.get('accept')
    return {SECTIONS[0]: [f'就委托方 {systems} 执行{svc}，识别控制缺陷并提出改进建议。'],
            SECTIONS[1]: [f"涉及系统：{systems}。测试期间：{tbc('测试期间')}。"],
            SECTIONS[2]: indicators,
            SECTIONS[3]: [(d.get('deliv') or '测试报告') + '。'],
            SECTIONS[4]: [tbc('验收口径') if not accept or accept == '暂不确定' else accept.rstrip('。') + '。']}


SYSTEM = '你是会计师事务所的合同起草助手，只用中文回答，严格按要求的格式输出。'
PROMPT = '''为“{svc}”服务起草工作说明书（SOW）的正文。
已确认的信息：
- 委托方：{company}
- 服务类型：{svc}
- 涉及系统：{systems}
- 交付成果：{deliv}
- 验收口径：{accept}

同类合同中已脱敏的条款（【机构】【金额】【日期】等是脱敏占位），作写法参考：
{clauses}

要求：
1. 只输出以下小节，每节用“## 小节标题”开头，标题照抄：{sections}。
2. 已确认的信息必须原样使用；可以结合同类服务的常见做法补充完善范围、程序和指标，但没有确认的数字、期间、样本量、阈值、人名一律写成“【待确认】+说明”。
3. 不要写付款、保密、知识产权、违约、争议解决等通用条款。
4. 不要提到参考条款或来源合同，不要输出【机构】【金额】【日期】等占位。
5. 每节 1–4 段，简洁、可直接放进合同。'''


def build_prompt(d, clauses, sections=SECTIONS):
    """推理和训练共用同一个提示格式，微调后的模型才能对得上。"""
    return PROMPT.format(svc=d.get('svc', ''), company=d.get('company', ''), systems='、'.join(d.get('sys') or []) or '未确认',
                         deliv=d.get('deliv') or '未确认', accept=d.get('accept') or '未确认', sections='、'.join(sections),
                         clauses='\n\n'.join(f"[{c['category']}] {c['text']}" for c in clauses) or '（检索库中暂无同类条款）')


def parse_sections(text):
    sections, current = {}, None
    for line in text.splitlines():
        line = line.strip().strip('*').strip()
        if not line:
            continue
        if line.startswith('#'):
            title = line.lstrip('#').strip()
            current = next((s for s in SECTIONS if s[2:] in title), None)
            if current:
                sections[current] = []
            continue
        if current:
            line = re.sub(r'【(?:机构|金额|日期|姓名|地址|电话|邮箱|编号)】', tbc('具体内容'), line)
            if not re.search(r'参考(?:条款|合同)|来源合同|出自', line):
                sections[current].append(line)
    return sections


def other_draft(store, d):
    body, model = template_body(d), ''
    if llm.available():
        clauses = similar(store, d.get('svc', ''), ' '.join(d.get('sys') or []))
        sections = parse_sections(llm.chat([{'role': 'system', 'content': SYSTEM},
                                            {'role': 'user', 'content': build_prompt(d, clauses)}]))
        if sum(1 for s in SECTIONS if sections.get(s)) >= 3:  # 模型缺的小节用模板补
            body, model = {s: sections.get(s) or body[s] for s in SECTIONS}, llm.label()
    blocks = [{'h': '工作说明书（SOW）'}, {'p': f"委托方：{d.get('company', '')}"}, {'p': f'受托方：{PARTY_B}'}]
    for title in SECTIONS:
        blocks.append({'h': title})
        blocks += [{'p': p} for p in body[title]]
    return blocks + [{'h': '六、通用条款'}, {'p': GENERAL}], model


def draft(store, flow, d):
    if flow == 'soc':
        return soc_draft(d), ''
    return other_draft(store, d)


def to_docx(text):
    """把草稿（浏览器里编辑后的纯文本）转成 Word：首行和“一、”开头的行作标题。"""
    from docx import Document
    doc = Document()
    lines = [l.strip() for l in str(text or '').splitlines() if l.strip()]
    for i, line in enumerate(lines):
        if i == 0:
            doc.add_heading(line, level=1)
        elif re.match(r'^[一二三四五六七八九十]+、', line):
            doc.add_heading(line, level=2)
        else:
            doc.add_paragraph(line)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
