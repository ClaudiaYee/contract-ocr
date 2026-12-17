"""对比微调前后的起草效果（本地运行，不联网）。

    python cloud/train/try_sow.py --base models/Qwen2.5-7B-Instruct --adapter lora-sow --svc "ITGC 测试" --sys SAP 运输管理系统
    不加 --adapter 就是原版模型，可以先后各跑一次对比。
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sow  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base', required=True)
    parser.add_argument('--adapter', default='')
    parser.add_argument('--company', default='示例客户有限公司')
    parser.add_argument('--svc', default='ITGC 测试')
    parser.add_argument('--sys', nargs='*', default=[])
    parser.add_argument('--deliv', default='')
    parser.add_argument('--accept', default='')
    a = parser.parse_args()
    os.environ['HF_HUB_OFFLINE'] = '1'
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    cuda = torch.cuda.is_available()
    tokenizer = AutoTokenizer.from_pretrained(a.base)
    model = AutoModelForCausalLM.from_pretrained(a.base, torch_dtype=torch.float16 if cuda else torch.float32,
                                                 device_map='auto' if cuda else None)
    if a.adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, a.adapter)
    fields = {'company': a.company, 'svc': a.svc, 'sys': a.sys, 'deliv': a.deliv, 'accept': a.accept}
    messages = [{'role': 'system', 'content': sow.SYSTEM}, {'role': 'user', 'content': sow.build_prompt(fields, [])}]
    ids = tokenizer.apply_chat_template(messages, add_generation_prompt=True, return_tensors='pt').to(model.device)
    out = model.generate(ids, max_new_tokens=1200, do_sample=False)
    print(tokenizer.decode(out[0][ids.shape[1]:], skip_special_tokens=True))


if __name__ == '__main__':
    main()
