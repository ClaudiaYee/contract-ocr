"""检索增强：合同 → 脱敏条款 → BM25 检索。

只有脱敏后的条款进入检索库，大模型起草时只看到脱敏条款，也不会拿到来源合同的编号或名称。
"""
import math
import re
from collections import Counter

COMPANY = re.compile(r'[\u4e00-\u9fa5A-Za-z0-9（）()]{2,30}?(?:股份有限公司|有限责任公司|有限公司|集团公司|集团|银行|事务所|研究院|医院)')
AMOUNT = re.compile(r'(?:人民币|RMB|￥|¥)?\s*[0-9][0-9,，.]*\s*(?:万元|元|万|美元|USD)|[零一二三四五六七八九十百千万亿壹贰叁肆伍陆柒捌玖拾佰仟]+元整?')
DATE = re.compile(r'\d{4}\s*[年./-]\s*\d{1,2}\s*[月./-]\s*\d{1,2}\s*日?|\d{4}\s*年\s*\d{1,2}\s*月')
PHONE = re.compile(r'(?<!\d)(?:1[3-9]\d{9}|0\d{2,3}-?\d{7,8})(?!\d)')
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
IDNO = re.compile(r'(?<![0-9A-Za-z])[0-9A-Z]{15,20}(?![0-9A-Za-z])')
PERSON = re.compile(r'((?:联系人|代表人|授权代表|负责人|经办人|EIC|PIC|EM|项目经理)\s*[：:]?\s*)[\u4e00-\u9fa5]{2,4}')
ADDRESS = re.compile(r'((?:地址|住所|注册地)\s*[：:]\s*)[^\n，。；]{4,60}')
QUOTED = re.compile(r'[“「"『]([^”」"』\n]{2,24})[”」"』]')
PARTY = re.compile(r'((?:甲方|乙方|委托方|受托方|客户)(?:（[^）]*）)?\s*[：:]\s*)[^\n]{2,60}')

SUFFIX = (r'(?:股份有限公司|有限责任公司|有限公司|股份|集团|控股|科技|技术|信息|网络|电子|物流|医疗|医药|健康|生物|支付|金融|证券|保险|'
          r'能源|新能源|半导体|实业|投资|贸易|制造|汽车|电力|通信|软件|数据|智能|云计算|服务|咨询|管理|发展)$')
HEADING = re.compile(r'^\s*(?:第[一二三四五六七八九十百]+[条章]|[一二三四五六七八九十]+[、.．]|[（(][一二三四五六七八九十]+[）)])')
CATEGORIES = [
    ('子服务机构', r'子服务'),
    ('验收', r'验收'),
    ('期间', r'期间|基准日|期限'),
    ('测试指标', r'指标|抽样|样本|测试程序'),
    ('交付成果', r'交付|成果|报告'),
    ('服务范围', r'服务内容|服务范围|工作范围|范围|内容'),
]
SKIP = re.compile(r'付款|价款|费用|报酬|保密|知识产权|违约|争议|管辖|责任限制|不可抗力|通知|签署|盖章')


def desensitize(text, names=()):
    """去掉公司名、人名、金额、日期、联系方式、地址；names 为本合同已识别的甲乙方等名称。"""
    out = str(text or '')
    variants = set()
    for name in (n for n in names if n and len(n) >= 2):
        variants.add(name)
        core = name
        while True:  # 去掉公司类型和行业后缀，得到简称：示例甲物流股份有限公司 → 示例甲物流 → 示例甲
            shorter = re.sub(SUFFIX, '', core)
            if shorter == core or len(shorter) < 2:
                break
            core = shorter
            variants.add(core)
    for name in sorted(variants, key=len, reverse=True):
        out = out.replace(name, '【机构】')
    out = QUOTED.sub('“【产品】”', out)
    out = PARTY.sub(lambda m: m.group(1) + '【机构】', out)
    out = COMPANY.sub('【机构】', out)
    out = EMAIL.sub('【邮箱】', out)
    out = PHONE.sub('【电话】', out)
    out = AMOUNT.sub('【金额】', out)
    out = DATE.sub('【日期】', out)
    out = IDNO.sub('【编号】', out)
    out = PERSON.sub(lambda m: m.group(1) + '【姓名】', out)
    out = ADDRESS.sub(lambda m: m.group(1) + '【地址】', out)
    return re.sub(r'(【机构】)+', '【机构】', out)


def split_clauses(text, limit=600):
    """按“一、/第X条/1.”等标题切成条款，丢掉付款、保密等通用条款（通用条款用标准文本）。"""
    sections, current = [], []
    for line in str(text or '').splitlines():
        line = line.strip()
        if not line:
            continue
        if HEADING.match(line) and current:
            sections.append(current)
            current = []
        current.append(line)
    if current:
        sections.append(current)
    clauses = []
    for lines in sections:
        head, body = lines[0], '\n'.join(lines)
        if SKIP.search(head) or len(body) < 12:
            continue
        category = next((c for c, pattern in CATEGORIES if re.search(pattern, head)), '')
        if not category:
            continue
        clauses.append({'category': category, 'text': body[:limit]})
    return clauses


def grams(text):
    text = re.sub(r'\s+', '', str(text or '').lower())
    return [text[i:i + 2] for i in range(len(text) - 1)]


def rank(query, docs, top=5, k1=1.5, b=0.75):
    """docs: [{'text':..., ...}] → 按 BM25 相关度返回前 top 条。"""
    if not docs:
        return []
    tokens = [Counter(grams(d['text'])) for d in docs]
    avg = sum(sum(t.values()) for t in tokens) / len(tokens) or 1
    df = Counter(g for t in tokens for g in t)
    n = len(docs)
    scores = []
    for doc, tf in zip(docs, tokens):
        length = sum(tf.values()) or 1
        score = 0.0
        for g in set(grams(query)):
            if g in tf:
                idf = math.log(1 + (n - df[g] + .5) / (df[g] + .5))
                score += idf * tf[g] * (k1 + 1) / (tf[g] + k1 * (1 - b + b * length / avg))
        scores.append((score, doc))
    return [d for s, d in sorted(scores, key=lambda x: -x[0]) if s > 0][:top]
