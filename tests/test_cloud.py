"""云平台：脱敏、条款切分、检索、权限、SOW 起草（用本地假模型服务验证大模型接口）。全部为虚构数据。"""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'cloud'))

import llm  # noqa: E402
import rag  # noqa: E402
import sow  # noqa: E402
from store import Store  # noqa: E402

TEXT = '''项目名称：示例甲 ITGC 测试服务
甲方：示例甲物流股份有限公司
乙方：示例咨询服务有限公司
联系人：张某某 电话 13812345678
一、服务范围
对“示例甲运单平台”及 SAP 系统执行信息系统一般控制测试。
二、测试指标
1. 访问控制：抽样 25 个新增账号。
2. 变更管理：抽样 25 项变更。
三、费用
服务费人民币 180,000 元。
四、交付成果
ITGC 测试报告，于2026年3月31日前提交。
五、验收
提交后 10 个工作日内确认。'''


class FakeModel(BaseHTTPRequestHandler):
    prompts = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        FakeModel.prompts.append(body)
        answer = '\n'.join(f'## {s}\n{s[2:]}内容，样本量【待确认】样本量，对象为【机构】。\n本节参考来源合同第三条。' for s in sow.SECTIONS)
        data = json.dumps({'choices': [{'message': {'content': answer}}]}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, 'p.db'))

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def test_desensitize_removes_identifiers(self):
        out = rag.desensitize(TEXT, ['示例甲物流股份有限公司'])
        for secret in ['示例甲', '张某某', '13812345678', '180,000', '2026年3月31日', '运单平台']:
            self.assertNotIn(secret, out)
        self.assertIn('SAP', out)
        self.assertIn('10 个工作日', out)

    def test_split_keeps_business_clauses_only(self):
        clauses = rag.split_clauses(TEXT)
        self.assertEqual([c['category'] for c in clauses], ['服务范围', '测试指标', '交付成果', '验收'])
        self.assertIn('2. 变更管理', clauses[1]['text'])  # 编号小点不拆开
        self.assertFalse(any('服务费' in c['text'] for c in clauses))

    def test_rank_prefers_relevant(self):
        docs = [{'text': '对 HIS 系统进行业财一致性核查'}, {'text': '对 SAP 执行 ITGC 访问控制测试'}]
        self.assertEqual(rag.rank('ITGC 访问控制', docs)[0]['text'], docs[1]['text'])

    def test_upload_permission_needs_membership(self):
        s = self.store
        a = s.add_user('a@example.com', '甲某', '查询上传人员', 'pw')
        b = s.add_user('b@example.com', '乙某', '查询上传人员', 'pw')
        s.run("INSERT INTO projects VALUES('10000001','示例乙有限公司','测试','ITGC 测试','')")
        s.run("INSERT INTO members VALUES('10000001',?,'小秘书')", (a,))
        self.assertTrue(s.can_upload(a, '10000001'))
        self.assertFalse(s.can_upload(b, '10000001'))
        self.assertIsNone(s.login('a@example.com', 'wrong'))
        self.assertTrue(s.login('a@example.com', 'pw'))

    def test_sow_template_without_model(self):
        os.environ.pop('LLM_BASE_URL', None)
        blocks, model = sow.draft(self.store, 'other', {'company': '示例丙有限公司', 'svc': 'ITGC 测试', 'sys': ['SAP']})
        text = json.dumps(blocks, ensure_ascii=False)
        self.assertEqual(model, '')
        self.assertIn('【待确认】样本量', text)
        self.assertIn('通用条款', text)

    def test_sow_with_model_uses_desensitized_clauses_and_hides_sources(self):
        self.store.run("INSERT INTO clauses(contract_id,category,service,text) VALUES(1,'测试指标','ITGC 测试',?)",
                       (rag.desensitize('二、测试指标\n抽样 25 个新增账号，甲方：示例丁有限公司'),))
        server = HTTPServer(('127.0.0.1', 0), FakeModel)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        os.environ['LLM_BASE_URL'] = f'http://127.0.0.1:{server.server_port}/v1'
        try:
            blocks, model = sow.draft(self.store, 'other', {'company': '示例丙有限公司', 'svc': 'ITGC 测试', 'sys': ['SAP']})
        finally:
            os.environ.pop('LLM_BASE_URL')
            server.shutdown()
        prompt = FakeModel.prompts[-1]['messages'][-1]['content']
        self.assertEqual(model, llm.DEFAULT_MODEL)
        self.assertIn('抽样 25 个新增账号', prompt)
        self.assertNotIn('示例丁', prompt)
        text = json.dumps(blocks, ensure_ascii=False)
        self.assertNotIn('来源合同', text)
        self.assertNotIn('【机构】', text)
        self.assertIn('通用条款', text)

    def test_soc_template(self):
        blocks, _ = sow.draft(self.store, 'soc', {'company': '示例戊有限公司', 'product': '示例平台', 'soc': 'SOC 2', 't': '1',
                                                  'std': ['ISAE 3000'], 'dates': ['2026-06-30'], 'lang': '中文', 'sub': '不涉及'})
        self.assertIn('基准日为 2026-06-30', json.dumps(blocks, ensure_ascii=False))

    def test_export_training_uses_all_uploads_desensitized(self):
        import demo_data
        import server
        demo_data.seed(self.store, server.index_contract)
        out = os.path.join(self.tmp.name, 'train')
        self.assertEqual(server.export_training(self.store, out), (4, 0))
        dump = Path(out, 'train.jsonl').read_text(encoding='utf-8')
        for secret in ['星河', '华澜', '远帆', '收单平台']:
            self.assertNotIn(secret, dump)
        # 删除合同后重新导出，不再包含
        self.store.run('DELETE FROM contracts WHERE id=1')
        self.assertEqual(server.export_training(self.store, out), (3, 0))

    def test_docx_export(self):
        self.assertEqual(sow.to_docx('工作说明书\n一、范围\n内容')[:2], b'PK')


if __name__ == '__main__':
    unittest.main()
