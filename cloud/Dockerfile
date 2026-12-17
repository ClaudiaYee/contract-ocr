# 合同平台镜像（与云厂商无关：任何能跑 Docker 的云服务器都可以）。在仓库根目录构建：
#   docker build -f cloud/Dockerfile -t contract-platform .
# 大模型不打进镜像，单独部署后用 LLM_BASE_URL 指过去（见 cloud/platform.env.example）。

# 第一阶段：下载并校验 PP-OCR 模型（与本地打包脚本相同的来源和校验）
FROM python:3.11-slim AS models
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir rapidocr==3.8.4 onnxruntime
COPY native/fetch_ocr_models.py /src/native/fetch_ocr_models.py
RUN python /src/native/fetch_ocr_models.py

# 第二阶段：平台服务
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends nodejs libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-native.txt cloud/requirements.txt /tmp/req/
RUN pip install --no-cache-dir -r /tmp/req/requirements-native.txt -r /tmp/req/requirements.txt
COPY native ./native
COPY js ./js
COPY cloud ./cloud
COPY --from=models /src/models ./models
RUN useradd -r -u 10001 app && mkdir -p /data && chown app /data
USER app
ENV PLATFORM_HOST=0.0.0.0 PLATFORM_PORT=8000 PLATFORM_DATA=/data PYTHONUNBUFFERED=1
EXPOSE 8000
VOLUME ["/data"]
CMD ["python", "cloud/server.py"]
