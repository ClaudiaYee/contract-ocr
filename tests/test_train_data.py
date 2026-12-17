"""微调数据：脱敏、样本格式与平台提示一致、按合同划分验证集、只对答案算损失。虚构数据。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'cloud'))
sys.path.insert(0, str(ROOT / 'cloud' / 'train'))

import build_dataset as bd  # noqa: E402
import sow  # noqa: E402
from finetune_lora import encode  # noqa: E402


def contract(i, client):
    return (f'甲方：{client}股份有限公司\n乙方：示例咨询服务有限公司\n'
            f'一、服务范围\n对“{client}订单平台”及 SAP 系统执行信息系统一般控制测试，覆盖访问控制与程序变更。\n'
            f'二、测试指标\n抽样 {20 + i} 个新增账号，核对审批记录。\n'
            f'三、付款\n服务费人民币 {100 + i} 万元。\n'
            f'四、交付成果\nITGC 测试报告，于2026年{i % 12 + 1}月1日前提交。\n'
            f'五、验收\n提交后 10 个工作日内确认。')


class StubTokenizer:
    """按字符编码的假分词器，模拟聊天模板“提示是完整对话的前缀”的性质。"""
    def apply_chat_template(self, messages, tokenize=True, add_generation_prompt=False):
        text = ''.join(f"<{m['role']}>{m['content']}</{m['role']}>" for m in messages) + ('<assistant>' if add_generation_prompt else '')
        return [ord(c) for c in text]


class TrainDataTests(unittest.TestCase):
    def setUp(self):
        clients = [f'示例客户{x}' for x in '甲乙丙丁戊己庚辛壬癸壹贰']
        self.records = [bd.contract_record(contract(i, c), {'partyA': c + '股份有限公司', 'partyB': '示例咨询服务有限公司'}, 'ITGC 测试')
                        for i, c in enumerate(clients)]
        self.train, self.val = bd.build(self.records)

    def test_split_by_contract(self):
        self.assertEqual((len(self.train), len(self.val)), (11, 1))

    def test_no_identifiers_in_samples(self):
        dump = json.dumps(self.train + self.val, ensure_ascii=False)
        for secret in ['示例客户甲股份', '订单平台', '万元', '2026年', '服务费']:
            self.assertNotIn(secret, dump)
        self.assertIn('【待确认】产品名称', dump)

    def test_sample_matches_platform_prompt(self):
        msgs = self.train[0]['messages']
        self.assertEqual([m['role'] for m in msgs], ['system', 'user', 'assistant'])
        self.assertEqual(msgs[0]['content'], sow.SYSTEM)
        self.assertIn('同类合同中已脱敏的条款', msgs[1]['content'])
        answer = msgs[2]['content']
        self.assertTrue(answer.startswith('## 二、服务范围'))
        self.assertIn('## 五、验收标准', answer)
        self.assertNotIn('三、付款', answer)
        parsed = sow.parse_sections(answer)  # 平台能解析模型按这个格式输出的内容
        self.assertTrue(parsed[sow.SECTIONS[2]])
        self.assertEqual(self.records[0]['sys'], ['SAP'])

    def test_loss_only_on_answer(self):
        msgs = self.train[0]['messages']
        x = encode(msgs, StubTokenizer(), 100000)
        prompt_len = len(StubTokenizer().apply_chat_template(msgs[:-1], add_generation_prompt=True))
        self.assertTrue(all(v == -100 for v in x['labels'][:prompt_len]))
        self.assertEqual(x['labels'][prompt_len:], x['input_ids'][prompt_len:])
        self.assertIsNone(encode(msgs, StubTokenizer(), 50))


if __name__ == '__main__':
    unittest.main()
