# 合同平台（云端版）

对应《合同助手演示》的五个页面：上传识别、合同检索、AI 生成 SOW、项目池、用户与角色。识别和关键词沿用桌面版（`native/` 的 PP-OCR、`js/` 的规则），新增多账号、权限、审计，以及接入开源大模型的 SOW 起草。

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

## 3. 本地“投喂”合同：检索增强，不训练模型

模型权重不改动，合同也不进模型。平台把合同切成**脱敏后的业务条款**放进检索库；起草 SOW 时，先找出同类合同的相似条款，再交给模型参考写法。这样做有三个好处：

- 新合同上传后，相关条款马上可以参考。
- 删除合同时，它的条款随之删除。
- 云上的模型里不带任何合同内容。

平台上传的合同会自动进检索库。已有的历史合同在本地整理好再导入：

```powershell
python cloud\ingest_local.py D:\历史合同 --out clauses.jsonl --service "ITGC 测试"
```

1. 这个脚本只在本机运行，只写本地文件，不联网。
2. 它同时生成 `clauses_预览.txt`。请逐条检查，确认没有残留的客户名称、人名、金额。
3. 检查通过后，以角色管理员身份登录，在「用户与角色 → SOW 检索库」导入 `clauses.jsonl`。

**脱敏规则：**

- 替换成占位：公司名及其简称、引号里的产品名、人名、金额、日期、电话、邮箱、证件号、地址，分别换成【机构】【产品】【金额】等。
- 只收录这几类条款：服务范围、测试指标、交付成果、验收、期间、子服务机构。
- 付款、保密、知识产权等通用条款不收录。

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
cloud/ingest_local.py  本地整理脱敏条款
cloud/demo_data.py     --demo 示例数据（虚构公司）
cloud/web/             页面
```

测试：`python -m pytest tests/test_cloud.py`、`node tests/cloud_pages.cjs`。
