"""在本地把历史合同整理成微调数据（脱敏后的“需求 → SOW 正文”对话样本）。

    python cloud/train/build_dataset.py 合同文件夹 --out train_data [--service "ITGC 测试"] [--append]
    按服务类型分文件夹时，第一个文件夹不加 --append，后面的加 --append 追加到同一个 train_data。

每份合同生成一条样本：
- 问：委托方、服务类型、涉及系统、交付成果、验收口径，加上“其他”合同的相似条款（与平台起草时的提示格式完全一样）；
- 答：这份合同自己的服务范围、测试指标、交付成果、验收条款，整理成 SOW 小节。
模型学到的是“按需求写出完整 SOW、在参考条款基础上延伸”，而不是背某一份合同。

全部在本机运行，不联网。脱敏后客户名、人名、金额、日期、产品名都不进训练数据（金额、日期等写成【待确认】，
模型会学会把不确定的内容标出来）。生成后请先看 预览.txt，确认脱敏干净再训练。
"""
import argparse
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import docs_text  # noqa: E402
import rag  # noqa: E402
import sow  # noqa: E402

CAT_TO_SECTION = {'服务范围': sow.SECTIONS[1], '期间': sow.SECTIONS[1], '子服务机构': sow.SECTIONS[1],
                  '测试指标': sow.SECTIONS[2], '交付成果': sow.SECTIONS[3], '验收': sow.SECTIONS[4]}
PLACEHOLDER = [('【机构】', '委托方'), ('【产品】', '【待确认】产品名称'), ('【金额】', '【待确认】金额'), ('【日期】', '【待确认】日期'),
               ('【姓名】', '【待确认】人员'), ('【地址】', '【待确认】地址'), ('【电话】', '【待确认】电话'),
               ('【邮箱】', '【待确认】邮箱'), ('【编号】', '【待确认】编号')]


def body_lines(clause_text):
    lines = [l.strip() for l in clause_text.splitlines() if l.strip()]
    if lines and rag.HEADING.match(lines[0]) and len(lines) > 1:
        lines = lines[1:]  # 原合同的“一、服务内容”标题换成统一的 SOW 小节标题
    out = []
    for line in lines:
        for old, new in PLACEHOLDER:
            line = line.replace(old, new)
        out.append(line)
    return out


def contract_record(text, facts, service):
    names = [facts.get('partyA'), facts.get('partyB'), facts.get('company')]
    clauses = [{'category': c['category'], 'text': rag.desensitize(c['text'], names)} for c in rag.split_clauses(text)]
    sections = {}
    for c in clauses:
        sections.setdefault(CAT_TO_SECTION[c['category']], []).extend(body_lines(c['text']))
    first = lambda title: (sections.get(title) or [''])[0][:80]
    return {'svc': service, 'sys': sorted(sow.system_names('\n'.join(c['text'] for c in clauses))),
            'deliv': first(sow.SECTIONS[3]), 'accept': first(sow.SECTIONS[4]), 'sections': sections, 'clauses': clauses}


CLIENTS = [f'示例客户{x}有限公司' for x in '甲乙丙丁戊己庚辛壬癸']


def to_sample(record, others, rng=random):
    pool = [{'category': c['category'], 'text': c['text'][:300]} for o in others for c in o['clauses']]
    refs = rag.rank(' '.join([record['svc'], *record['sys']]), pool, top=4)
    titles = [s for s in sow.SECTIONS if record['sections'].get(s)]
    fields = {'company': rng.choice(CLIENTS), 'svc': record['svc'], 'sys': record['sys'], 'deliv': record['deliv'], 'accept': record['accept']}
    answer = '\n\n'.join(f'## {t}\n' + '\n'.join(record['sections'][t]) for t in titles)
    return {'messages': [{'role': 'system', 'content': sow.SYSTEM},
                         {'role': 'user', 'content': sow.build_prompt(fields, refs, titles)},
                         {'role': 'assistant', 'content': answer}]}


def build(records, val_ratio=0.1, seed=7):
    """records → (train, val)。样本按合同划分，验证集里的合同不出现在训练集。"""
    usable = [r for r in records if len(r['sections']) >= 2]
    order = list(range(len(usable)))
    random.Random(seed).shuffle(order)
    n_val = max(1, round(len(usable) * val_ratio)) if len(usable) >= 10 else 0
    val_ids = set(order[:n_val])
    rng = random.Random(seed)
    samples = [(i, to_sample(r, usable[:i] + usable[i + 1:], rng)) for i, r in enumerate(usable)]
    return [s for i, s in samples if i not in val_ids], [s for i, s in samples if i in val_ids]


def write_dataset(out, train, val, append=False):
    """写 train.jsonl / val.jsonl / 预览.txt，返回 train.jsonl 里的样本总数。"""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    mode = 'a' if append else 'w'
    for name, rows in (('train.jsonl', train), ('val.jsonl', val)):
        with (out / name).open(mode, encoding='utf-8') as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
    with (out / '预览.txt').open(mode, encoding='utf-8') as f:
        for row in train + val:
            f.write('【问】\n' + row['messages'][1]['content'] + '\n\n【答】\n' + row['messages'][2]['content'] + '\n\n' + '=' * 40 + '\n\n')
    total = sum(1 for _ in (out / 'train.jsonl').open(encoding='utf-8'))
    print(f'完成：本次训练 {len(train)} 条、验证 {len(val)} 条；{out} 里共有训练样本 {total} 条')
    if total < 50:
        print('提示：样本少于 50 份，模型学到的写法有限；建议按服务类型多准备一些合同。')
    print(f'请先检查 {out / "预览.txt"}，确认没有客户名称、人名、金额等残留，再运行 finetune_lora.py。')
    return total


def main():
    from server import analyze
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder')
    parser.add_argument('--out', default='train_data')
    parser.add_argument('--service', default='', help='这批合同的服务类型；不填则用自动识别的第一个关键词')
    parser.add_argument('--mode', default='balanced', choices=['fast', 'balanced', 'fine'])
    parser.add_argument('--append', action='store_true', help='追加到已有的 train_data（按服务类型分文件夹多次运行）')
    a = parser.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in Path(a.folder).rglob('*') if p.suffix.lower() in docs_text.ALLOWED)
    records = []
    for i, path in enumerate(files, 1):
        try:
            text = docs_text.extract(str(path), path.name, a.mode, str(out / 'progress.json'))
        except Exception as error:
            print(f'[{i}/{len(files)}] 跳过（识别失败：{error}）')
            continue
        facts = analyze(text)
        records.append(contract_record(text, facts, a.service or (facts.get('keywords') or ['合同服务'])[0]))
        print(f'[{i}/{len(files)}] {len(records[-1]["sections"])} 个小节')  # 不打印文件名
    (out / 'progress.json').unlink(missing_ok=True)
    train, val = build(records)
    write_dataset(out, train, val, a.append)


if __name__ == '__main__':
    main()
