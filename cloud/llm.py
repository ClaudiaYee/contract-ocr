"""大模型接口：任何兼容 OpenAI /v1/chat/completions 的服务都可以接。

本地：Ollama（qwen2.5:7b-instruct）或 llama.cpp 的 llama-server，加载 Qwen2.5-7B-Instruct。
云端：同一个接口，部署到哪里只改 LLM_BASE_URL / LLM_MODEL / LLM_API_KEY 三个环境变量。
没有配置 LLM_BASE_URL 时 available() 为 False，SOW 使用模板生成。
"""
import json
import os
import urllib.request

DEFAULT_MODEL = 'qwen2.5:7b-instruct'


def config():
    return {
        'base': os.environ.get('LLM_BASE_URL', '').rstrip('/'),
        'model': os.environ.get('LLM_MODEL', DEFAULT_MODEL),
        'key': os.environ.get('LLM_API_KEY', ''),
        'timeout': float(os.environ.get('LLM_TIMEOUT', '180')),
    }


def available():
    return bool(config()['base'])


def label():
    c = config()
    return c['model'] if c['base'] else ''


def chat(messages, temperature=0.2, max_tokens=1800):
    c = config()
    if not c['base']:
        raise RuntimeError('未配置大模型（LLM_BASE_URL）')
    body = json.dumps({'model': c['model'], 'messages': messages, 'temperature': temperature,
                       'max_tokens': max_tokens, 'stream': False}).encode()
    headers = {'Content-Type': 'application/json'}
    if c['key']:
        headers['Authorization'] = 'Bearer ' + c['key']
    request = urllib.request.Request(c['base'] + '/chat/completions', data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=c['timeout']) as response:
        data = json.loads(response.read())
    return data['choices'][0]['message']['content'].strip()
