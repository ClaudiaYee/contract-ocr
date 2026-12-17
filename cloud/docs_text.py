"""合同文件 → 全文。PDF 与图片复用 native/ 的本机 OCR（PP-OCR + 去印章），Word / TXT 直接读文字。"""
import io
import os
import sys
from pathlib import Path

NATIVE = str(Path(__file__).resolve().parent.parent / 'native')
OCR_TYPES = ('.pdf', '.png', '.jpg', '.jpeg')
TEXT_TYPES = ('.docx', '.txt')
ALLOWED = OCR_TYPES + TEXT_TYPES


def needs_ocr(filename):
    return filename.lower().endswith(OCR_TYPES)


def docx_text(data):
    from docx import Document
    doc = Document(io.BytesIO(data))
    lines = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            lines.append(' '.join(cell.text.strip() for cell in row.cells))
    return '\n'.join(l for l in lines if l.strip())


def extract(path, filename, mode='balanced', progress_path=None):
    """在 OCR 进程里运行；返回全文字符串。"""
    data = Path(path).read_bytes()
    name = filename.lower()
    if name.endswith('.txt'):
        return data.decode('utf-8-sig', errors='replace')
    if name.endswith('.docx'):
        return docx_text(data)
    if NATIVE not in sys.path:
        sys.path.insert(0, NATIVE)
    from documents import recognize_document
    progress_path = progress_path or str(path) + '.progress.json'
    os.makedirs(os.path.dirname(progress_path), exist_ok=True)
    return recognize_document(str(path), filename, mode, progress_path)['rawText']
