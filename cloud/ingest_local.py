"""在本地电脑上把一批合同整理成脱敏条款文件 clauses.jsonl（SOW 检索库的“投喂”数据）。

    python cloud/ingest_local.py 合同文件夹 --out clauses.jsonl [--service "ITGC 测试"]

- 只在本机运行、只写本地文件，不联网、不上传。PDF/图片用 native/ 的本机 OCR，Word/TXT 直接读。
- 只保留服务范围、测试指标、交付成果、验收、期间、子服务机构条款；付款、保密等通用条款不收录。
- 公司名、人名、金额、日期、电话、邮箱、地址、引号里的产品名都替换成【机构】【金额】等占位。
- 同时生成 clauses_预览.txt，请逐条检查脱敏是否干净，再到平台「用户与角色 → SOW 检索库」导入。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import docs_text  # noqa: E402
import rag  # noqa: E402
from server import analyze  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder')
    parser.add_argument('--out', default='clauses.jsonl')
    parser.add_argument('--service', default='', help='这批合同的服务类型；不填则用自动识别的第一个关键词')
    parser.add_argument('--mode', default='balanced', choices=['fast', 'balanced', 'fine'])
    a = parser.parse_args()
    files = sorted(p for p in Path(a.folder).rglob('*') if p.suffix.lower() in docs_text.ALLOWED)
    out, preview = Path(a.out), Path(a.out).with_name(Path(a.out).stem + '_预览.txt')
    total = 0
    with out.open('w', encoding='utf-8') as jsonl, preview.open('w', encoding='utf-8') as txt:
        for i, path in enumerate(files, 1):
            try:
                text = docs_text.extract(str(path), path.name, a.mode, str(out.with_suffix('.progress.json')))
            except Exception as error:
                print(f'[{i}/{len(files)}] 跳过（识别失败：{error}）')
                continue
            facts = analyze(text)
            service = a.service or (facts.get('keywords') or [''])[0]
            names = [facts.get('partyA'), facts.get('partyB')]
            clauses = rag.split_clauses(text)
            for c in clauses:
                item = {'category': c['category'], 'service': service, 'text': rag.desensitize(c['text'], names)}
                jsonl.write(json.dumps(item, ensure_ascii=False) + '\n')
                txt.write(f"[{item['category']} · {service}]\n{item['text']}\n\n")
            total += len(clauses)
            print(f'[{i}/{len(files)}] {len(clauses)} 条')  # 不打印文件名，避免日志带出客户信息
    out.with_suffix('.progress.json').unlink(missing_ok=True)
    print(f'完成：{len(files)} 份文件，{total} 条脱敏条款 → {out}\n请先检查 {preview}，确认没有残留的客户名称、人名或金额后再导入平台。')


if __name__ == '__main__':
    main()
