"""在本地显卡上用 LoRA 微调 Qwen2.5-7B-Instruct，学习本所 SOW 的写法。

    python cloud/train/finetune_lora.py --base models/Qwen2.5-7B-Instruct --data train_data --out lora-sow

- 默认 QLoRA（4bit 加载底座，只训练约 0.5% 的参数）：7B 需要 NVIDIA 显卡约 12GB 以上显存；
  8GB 显卡改用 --base models/Qwen2.5-3B-Instruct。
- 只读本地模型目录和本地数据，运行时强制离线（HF_HUB_OFFLINE=1），不上传任何内容。
- 输出的 lora-sow/ 是一个几十 MB 的“适配器”，部署时叠加在原版 Qwen2.5-7B-Instruct 上使用，见 cloud/README.md。
"""
import argparse
import datetime
import json
import os
import sys
from pathlib import Path

TARGET_MODULES = ['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj']


def load_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]


def encode(messages, tokenizer, max_len):
    """只对“答”的部分计算损失：提示部分的标签设为 -100。提示太长放不下时跳过该样本。"""
    prompt = list(tokenizer.apply_chat_template(messages[:-1], tokenize=True, add_generation_prompt=True))
    full = list(tokenizer.apply_chat_template(messages, tokenize=True))
    if full[:len(prompt)] != prompt or len(prompt) >= max_len - 32:
        return None
    full = full[:max_len]
    return {'input_ids': full, 'labels': [-100] * len(prompt) + full[len(prompt):]}


def collate(batch, pad_id):
    import torch
    width = max(len(x['input_ids']) for x in batch)
    pad = lambda seq, value: seq + [value] * (width - len(seq))
    return {'input_ids': torch.tensor([pad(x['input_ids'], pad_id) for x in batch]),
            'attention_mask': torch.tensor([pad([1] * len(x['input_ids']), 0) for x in batch]),
            'labels': torch.tensor([pad(x['labels'], -100) for x in batch])}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base', required=True, help='本地底座模型目录，例如 models/Qwen2.5-7B-Instruct')
    parser.add_argument('--data', default='train_data', help='build_dataset.py 的输出目录')
    parser.add_argument('--out', default='lora-sow')
    parser.add_argument('--epochs', type=float, default=3)
    parser.add_argument('--lr', type=float, default=2e-4)
    parser.add_argument('--rank', type=int, default=16)
    parser.add_argument('--max-len', type=int, default=2048)
    parser.add_argument('--grad-accum', type=int, default=8)
    parser.add_argument('--no-qlora', action='store_true', help='不用 4bit 量化（显存 40GB 以上时可用）')
    parser.add_argument('--allow-cpu', action='store_true', help='没有显卡时强行用 CPU（只适合 0.5B 小模型试流程）')
    a = parser.parse_args()

    if not Path(a.base).is_dir():
        sys.exit(f'找不到底座模型目录 {a.base}，请先按 cloud/README.md 下载 Qwen2.5-7B-Instruct。')
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, Trainer, TrainingArguments

    cuda = torch.cuda.is_available()
    if not cuda and not a.allow_cpu:
        sys.exit('没有检测到 NVIDIA 显卡（或 PyTorch 不是 CUDA 版）。7B 模型无法在 CPU 上训练；'
                 '请确认安装了 CUDA 版 PyTorch，或加 --allow-cpu 用 0.5B 小模型先试流程。')
    qlora = cuda and not a.no_qlora
    bf16 = cuda and torch.cuda.is_bf16_supported()
    dtype = torch.bfloat16 if bf16 else torch.float16 if cuda else torch.float32

    tokenizer = AutoTokenizer.from_pretrained(a.base)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    train = [x for x in (encode(r['messages'], tokenizer, a.max_len) for r in load_jsonl(Path(a.data) / 'train.jsonl')) if x]
    val = [x for x in (encode(r['messages'], tokenizer, a.max_len) for r in load_jsonl(Path(a.data) / 'val.jsonl')) if x]
    if not train:
        sys.exit('训练数据为空，请先运行 build_dataset.py。')
    print(f'训练样本 {len(train)} 条，验证样本 {len(val)} 条；{"QLoRA 4bit" if qlora else "LoRA"}，{"bf16" if bf16 else dtype}')

    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4', bnb_4bit_compute_dtype=dtype,
                               bnb_4bit_use_double_quant=True) if qlora else None
    model = AutoModelForCausalLM.from_pretrained(a.base, quantization_config=quant, torch_dtype=dtype,
                                                 device_map='auto' if cuda else None)
    model.config.use_cache = False
    if qlora:
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    else:
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, bias='none',
                                             task_type='CAUSAL_LM', target_modules=TARGET_MODULES))
    model.print_trainable_parameters()

    out = Path(a.out)
    args = TrainingArguments(output_dir=str(out / 'checkpoints'), per_device_train_batch_size=1, per_device_eval_batch_size=1,
                             gradient_accumulation_steps=a.grad_accum, num_train_epochs=a.epochs, learning_rate=a.lr,
                             lr_scheduler_type='cosine', warmup_ratio=0.03, logging_steps=5, save_strategy='epoch',
                             eval_strategy='epoch' if val else 'no', save_total_limit=2, bf16=bf16, fp16=cuda and not bf16,
                             optim='paged_adamw_8bit' if qlora else 'adamw_torch', report_to='none',
                             remove_unused_columns=False, dataloader_pin_memory=cuda)
    trainer = Trainer(model=model, args=args, train_dataset=train, eval_dataset=val or None,
                      data_collator=lambda batch: collate(batch, tokenizer.pad_token_id))
    trainer.train()
    model.save_pretrained(out)
    tokenizer.save_pretrained(out)
    info = {'base': Path(a.base).name, 'train': len(train), 'val': len(val), 'epochs': a.epochs, 'rank': a.rank,
            'qlora': qlora, 'finished': datetime.datetime.now().isoformat(timespec='seconds'),
            'eval_loss': trainer.evaluate().get('eval_loss') if val else None}
    (out / '训练信息.json').write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'完成：适配器已保存到 {out}。先用 try_sow.py 看效果，再按 cloud/README.md 部署。')


if __name__ == '__main__':
    main()
