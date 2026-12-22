# 合同平台（云端版）

对应《合同助手演示》的五个页面：上传识别、合同检索、AI 生成 SOW、项目池、用户与角色。识别和关键词沿用桌面版（`native/` 的 PP-OCR、`js/` 的规则），新增多账号、权限、审计，以及接入开源大模型（可用本所合同在本地微调）的 SOW 起草。

## 1. 本地运行

Windows（在仓库根目录）：

```powershell
pip install -r requirements-native.txt -r cloud\requirements.txt
python native\fetch_ocr_models.py            # 已经下载过 OCR 模型可跳过
python cloud\server.py --demo                # 带示例数据，打开 http://127.0.0.1:8000
```

示例账号的密码都是 `demo`：

| 账号 | 角色 | 用途 |
|---|---|---|
| lisi@example.com | 查询上传人员 | 检索 |
| wangwu@example.com | 查询上传人员 | 小秘书，可上传 |
| sunba@example.com | 项目池管理员 | 项目池 |
| zhoujiu@example.com | 角色管理员 | 用户与角色 |

正式使用时不加 `--demo`，先建一个角色管理员：

```powershell
python cloud\server.py create-user 邮箱 姓名 角色管理员 密码
```

还需要装 Node.js：关键词提取复用 `js/` 的规则，要用 Node 运行。

## 2. 接入大模型（Qwen2.5-7B-Instruct）

- **模型：** 通义千问 Qwen2.5-7B-Instruct，Apache 2.0 许可，可商用，完全在自己的机器上运行，不调用任何外部 API。
- **平台怎么调用：** 只调用标准的 OpenAI 兼容接口（`/v1/chat/completions`），本地和云上切换时只改环境变量。

本地最简单的跑法是用 Ollama（Windows 安装包，MIT 许可）：

```powershell
ollama pull qwen2.5:7b-instruct              # 约 4.7GB，4bit 量化；16GB 内存可跑，有 NVIDIA 显卡更快
$env:LLM_BASE_URL = "http://127.0.0.1:11434/v1"
$env:LLM_MODEL = "qwen2.5:7b-instruct"
python cloud\server.py --demo
```

- 右上角会显示「大模型 qwen2.5:7b-instruct」。
- 不设 `LLM_BASE_URL` 时，「其他服务合同」的 SOW 按模板起草。SOC 约定书本来就是固定模板，用不用大模型都一样。

## 3. 本地“投喂”合同：训练模型 + 检索参考

两部分配合使用：

- **训练（LoRA 微调）：** 用历史合同教模型本所 SOW 的写法。给它一个简短需求，就能写出完整的服务范围、测试指标、交付和验收，也能在参考条款之外延伸补充。
- **检索：** 起草时把同类合同的相似条款一起给模型参考。新合同上传后马上生效，删除合同后它的条款随之删除。

训练和检索都只使用**脱敏后的条款**：

- 公司名及其简称、引号里的产品名、人名、金额、日期、电话、邮箱、证件号、地址都会被替换。在训练数据里，金额、日期等写成【待确认】，模型因此会学会把不确定的内容标出来。
- 只用服务范围、测试指标、交付成果、验收、期间、子服务机构这几类条款。付款、保密等通用条款不进训练，也不进检索库。

### 3.1 准备训练数据（任何电脑，不联网）

```powershell
python cloud\train\build_dataset.py D:\历史合同 --out train_data --service "ITGC 测试"
```

- 每份合同生成一条“需求 → SOW 正文”样本，格式和平台起草时完全一样。
- 约 10% 的合同留作验证集，用来检查模型有没有只背答案。
- 请先逐条看 `train_data\预览.txt`，确认脱敏干净再训练。
- 建议每种服务类型准备 50 份以上合同。按服务类型分文件夹，第一个文件夹正常运行，后面的加 `--append` 追加到同一个 `train_data`：
  ```powershell
  python cloud\train\build_dataset.py D:\合同\SOC --out train_data --service "SOC 鉴证"
  python cloud\train\build_dataset.py D:\合同\ITGC --out train_data --service "ITGC 测试" --append
  ```

### 3.2 训练（需要 NVIDIA 显卡）

| 底座模型 | 显存 | 说明 |
|---|---|---|
| Qwen2.5-7B-Instruct | 12GB 以上（如 RTX 3060 12G / 4070 Ti / 4090） | 推荐 |
| Qwen2.5-3B-Instruct | 8GB | 显卡较小时用 |

```powershell
pip install torch --index-url https://download.pytorch.org/whl/cu121
pip install -r cloud\train\requirements-train.txt
pip install modelscope
modelscope download --model Qwen/Qwen2.5-7B-Instruct --local_dir models\Qwen2.5-7B-Instruct
python cloud\train\finetune_lora.py --base models\Qwen2.5-7B-Instruct --data train_data --out lora-sow
```

- **安装：** 第一行是 CUDA 版 PyTorch，按显卡驱动选版本。模型从魔搭社区下载，约 15GB。
- **训练过程：** 训练时强制离线，只读本地文件，不上传任何内容。只训练约 0.5% 的参数（QLoRA）。
- **时间：** 几百份合同在一张 4090 上大约几十分钟到一两个小时。
- **结果：** 输出 `lora-sow\`，是一个几十 MB 的“适配器”，叠加在原版模型上使用。`训练信息.json` 里记录样本数和验证损失。

看效果：同一个需求分别用原版模型和训练后的模型各跑一次，对比输出。

```powershell
python cloud\train\try_sow.py --base models\Qwen2.5-7B-Instruct --svc "ITGC 测试" --sys SAP
python cloud\train\try_sow.py --base models\Qwen2.5-7B-Instruct --adapter lora-sow --svc "ITGC 测试" --sys SAP
```

### 3.3 让平台用上训练后的模型

本地用 Ollama：

```powershell
git clone https://github.com/ggml-org/llama.cpp
pip install -r llama.cpp\requirements.txt
python llama.cpp\convert_lora_to_gguf.py lora-sow --base models\Qwen2.5-7B-Instruct --outfile sow-lora.gguf
ollama create contract-sow -f cloud\train\Modelfile
$env:LLM_MODEL = "contract-sow"
```

云上用 vLLM：

```bash
vllm serve Qwen/Qwen2.5-7B-Instruct --enable-lora --lora-modules contract-sow=/models/lora-sow
```

然后设 `LLM_MODEL=contract-sow`。

注意：适配器是从合同里学出来的。虽然训练数据已经脱敏，把它部署上云之前仍应纳入公司审批。

### 3.4 用平台上的合同定期重新训练

平台上所有人上传的合同都可以用于训练。

**两种“学习”的区别：**
- **检索：** 合同识别完成后立刻进入参考库。
- **训练：** 需要定期重新做。建议每月一次，或者新增合同较多时做一次。

**一轮重训的步骤：**
1. 在平台服务器上导出训练数据：
   ```powershell
   python cloud\server.py export-train train_data
   ```
   这一步把平台上全部已识别的合同整理成脱敏训练数据。
2. 检查 `train_data\预览.txt`。
3. 把 `train_data` 拷到有显卡的电脑，按 3.2 训练。
4. 按 3.3 把新的 `lora-sow` 部署上去，替换旧的。

**为什么每次全量重训：** 每次都从原版模型开始训练，不在上一版的基础上叠加。这样已经删除的合同不会出现在下一版模型里。

**上传者知情：** 「我的合同」页已注明，上传的合同脱敏后会用于 SOW 参考和定期训练。

### 3.5 只补检索库，不训练

平台上传的合同会自动进检索库。历史合同也可以只整理成检索条款：

```powershell
python cloud\ingest_local.py D:\历史合同 --out clauses.jsonl --service "ITGC 测试"
```

检查生成的 `clauses_预览.txt` 后，在「用户与角色 → SOW 检索库」导入。

## 4. 上云（部署目标确定后再执行）

平台和模型分开部署，两者之间只靠 `LLM_BASE_URL` 连接：

```bash
docker build -f cloud/Dockerfile -t contract-platform .
docker run -d -p 8000:8000 -v /data/contract:/data --env-file cloud/platform.env contract-platform
```

- **配置：** 全部在 `cloud/platform.env.example`，包括端口、数据目录、登录方式、大模型地址。
- **模型服务：** 云上用 vLLM、Ollama 或云厂商的推理服务部署 Qwen2.5-7B-Instruct，只开内网地址给平台。
- **登录：** 公司有统一登录（SSO）时，设 `PLATFORM_AUTH=header`，由前置网关传 `X-Remote-User`。
- **前置条件：** 需要 HTTPS、数据盘加密和备份，并通过公司的 AI 使用与数据出境审批。

## 5. 权限与安全

- **上传：** 只有该 Eng code 登记的 EIC / 小秘书能上传，服务端会校验。
- **查看：** 原文只有上传者本人能看。他人只能看到基本信息，以及哪些词在正文中出现过，看不到原句。
- **SOW 起草：** 不显示参考了哪份合同。送给模型的只有脱敏条款，模型输出中提到来源的句子会被去掉。
- **审计：** 上传、查看原文、删除、转移、改角色、导入，全部写进审计日志。
- **防护：** 登录会话使用 HttpOnly + SameSite=Strict Cookie，写操作要带专用请求头，页面设置 CSP。

## 6. 目录

```
cloud/server.py        接口与识别任务
cloud/store.py         SQLite：账号、角色、项目池、合同、条款、审计
cloud/rag.py           脱敏、条款切分、BM25 检索
cloud/sow.py           SOW 模板与大模型起草、导出 Word
cloud/llm.py           大模型接口（OpenAI 兼容）
cloud/analyze.cjs      调用 js/ 规则提取标题、甲乙方、关键词
cloud/docs_text.py     PDF/图片 OCR，Word/TXT 读文字
cloud/ingest_local.py  本地整理脱敏条款（检索库）
cloud/train/           本地微调：build_dataset.py、finetune_lora.py、try_sow.py、Modelfile
cloud/demo_data.py     --demo 示例数据（虚构公司）
cloud/web/             页面
```

测试：`python -m pytest tests/test_cloud.py tests/test_train_data.py`、`node tests/cloud_pages.cjs`。
