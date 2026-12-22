"""合同平台服务：上传识别、合同检索、AI 生成 SOW、项目池、用户与角色。

本地运行：python cloud/server.py --demo          （示例数据，所有示例账号密码 demo）
新建账号：python cloud/server.py create-user 邮箱 姓名 角色 密码
导入本地准备好的脱敏条款：python cloud/server.py import-clauses clauses.jsonl
导出平台全部合同的脱敏训练数据（定期重训用）：python cloud/server.py export-train train_data
"""
import argparse
import concurrent.futures
import datetime
import http.cookies
import io
import json
import mimetypes
import multiprocessing
import os
import re
import subprocess
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import docs_text  # noqa: E402
import llm  # noqa: E402
import rag  # noqa: E402
import sow  # noqa: E402
from store import ADMIN_ROLE, MEMBER_ROLES, PERMS, Store  # noqa: E402

WEB = HERE / 'web'
MAX_BODY = 60 * 1024 * 1024
DATA = Path(os.environ.get('PLATFORM_DATA', HERE / 'data'))
WORKERS = max(1, int(os.environ.get('OCR_WORKERS', '2')))
AUTH = os.environ.get('PLATFORM_AUTH', 'password')  # password | header（由前置的统一登录网关传 X-Remote-User）
SECURE_COOKIE = os.environ.get('PLATFORM_SECURE_COOKIE') == '1'
SPLIT = re.compile(r'[\s,，;；、]+')
STATIC_TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
                '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon'}


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# ---------------- 识别任务 ----------------
class Jobs:
    def __init__(self, store):
        self.store = store
        self.threads = concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS)
        self.ocr = None

    def pool(self):
        if self.ocr is None:
            self.ocr = concurrent.futures.ProcessPoolExecutor(max_workers=WORKERS, mp_context=multiprocessing.get_context('spawn'))
        return self.ocr

    def submit(self, cid, path, filename, mode):
        self.threads.submit(self.run, cid, path, filename, mode)

    def progress_file(self, cid):
        return DATA / 'jobs' / f'{cid}.json'

    def progress(self, cid):
        try:
            p = json.loads(self.progress_file(cid).read_text(encoding='utf-8'))
            return min(99, int(100 * p['current'] / max(1, p['total'])))
        except (OSError, ValueError, KeyError):
            return 0

    def run(self, cid, path, filename, mode):
        store = self.store
        store.run("UPDATE contracts SET status='running' WHERE id=?", (cid,))
        try:
            if docs_text.needs_ocr(filename):
                text = self.pool().submit(docs_text.extract, str(path), filename, mode, str(self.progress_file(cid))).result()
            else:
                text = docs_text.extract(str(path), filename)
            if not text.strip():
                raise ValueError('没有识别到文字')
            index_contract(store, cid, text)
            store.run("UPDATE contracts SET status='done' WHERE id=?", (cid,))
        except Exception as error:  # 任何失败都记录在合同上，供上传者查看
            store.run("UPDATE contracts SET status='error', error=? WHERE id=?", (str(error)[:300], cid))
        finally:
            self.progress_file(cid).unlink(missing_ok=True)


def analyze(text):
    """调用 js/ 里的规则提取标题、甲乙方、签约时间、关键词（无模型）。"""
    try:
        out = subprocess.run(['node', str(HERE / 'analyze.cjs')], input=json.dumps({'text': text}), capture_output=True,
                             text=True, encoding='utf-8', timeout=60, check=True)
        return json.loads(out.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def index_contract(store, cid, text):
    c = store.contract(cid)
    project = store.project(c['code']) or {}
    facts = analyze(text)
    title = facts.get('title') or Path(c['filename']).stem
    store.run('UPDATE contracts SET text=?, title=?, party_a=?, party_b=?, sign_date=?, keywords=? WHERE id=?',
              (text, title, facts.get('partyA') or project.get('company', ''), facts.get('partyB', ''), facts.get('signDate', ''),
               json.dumps(facts.get('keywords') or [], ensure_ascii=False), cid))
    # 检索库只放脱敏后的业务条款
    store.run('DELETE FROM clauses WHERE contract_id=?', (cid,))
    names = [facts.get('partyA'), facts.get('partyB'), project.get('company')]
    service = project.get('service') or (facts.get('keywords') or [''])[0]
    for clause in rag.split_clauses(text):
        store.run('INSERT INTO clauses(contract_id,category,service,text) VALUES(?,?,?,?)',
                  (cid, clause['category'], service, rag.desensitize(clause['text'], names)))


# ---------------- 项目池 Excel ----------------
COLUMNS = {'company': '客户名称', 'name': '项目名称', 'code': 'eng code', 'em': 'em', 'archived': '归档日期', 'assistant': '小秘书', 'service': '服务领域'}


def read_pool_excel(store, data):
    from openpyxl import load_workbook
    sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
    rows = list(sheet.iter_rows(values_only=True))
    header_at = next((i for i, r in enumerate(rows[:20]) if r and {'客户名称', 'eng code'} <= {str(v or '').strip().lower() for v in r}), None)
    if header_at is None:
        raise ApiError(422, '没有找到表头：需要「客户名称、项目名称、Eng code、EM、归档日期」')
    header = [str(v or '').strip().lower() for v in rows[header_at]]
    col = {k: header.index(v) for k, v in COLUMNS.items() if v in header}
    out = []
    for r in rows[header_at + 1:]:
        get = lambda k: r[col[k]] if k in col and col[k] < len(r) and r[col[k]] is not None else ''
        if not any(get(k) for k in col):
            continue
        archived = get('archived')
        if isinstance(archived, (datetime.date, datetime.datetime)):
            archived = f'{archived.month}/{archived.day}/{archived.year}'
        row = {'company': str(get('company')).strip(), 'name': str(get('name')).strip(), 'code': str(get('code')).strip().removesuffix('.0'),
               'em': str(get('em')).strip(), 'archived': str(archived).strip(), 'service': str(get('service')).strip(),
               'assistant': [a for a in SPLIT.split(str(get('assistant'))) if a], 'st': 'new', 'why': ''}
        problems = []
        if not re.fullmatch(r'[0-9A-Za-z-]{4,20}', row['code']):
            problems.append('Eng code 格式不对')
        if not row['company'] or not row['name']:
            problems.append('缺客户名称或项目名称')
        if not store.find_user(row['em']):
            problems.append(f"EM「{row['em']}」找不到平台账号，请改填公司邮箱")
        missing = [a for a in row['assistant'] if not store.find_user(a)]
        if missing:
            problems.append(f"小秘书「{'、'.join(missing)}」找不到平台账号")
        old = store.project(row['code'])
        if problems:
            row.update(st='bad', why='；'.join(problems))
        elif old:
            changes = [f'{COLUMNS[k]}更新为 {row[k]}' for k in ('company', 'name', 'archived') if row[k] != old[k]]
            row.update(st='upd' if changes else 'same', why='；'.join(changes) or '没有变化')
        out.append(row)
    return out


def apply_pool(store, rows):
    counts = {'new': 0, 'upd': 0, 'bad': 0, 'same': 0}
    for row in rows:
        counts[row['st']] += 1
        if row['st'] == 'bad':
            continue
        store.run('INSERT INTO projects(code,company,name,service,archived) VALUES(?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET '
                  'company=excluded.company, name=excluded.name, archived=excluded.archived, '
                  "service=CASE WHEN excluded.service<>'' THEN excluded.service ELSE projects.service END",
                  (row['code'], row['company'], row['name'], row['service'] or row['name'], row['archived']))
        store.run("DELETE FROM members WHERE code=? AND role='EIC'", (row['code'],))
        store.run("INSERT OR IGNORE INTO members VALUES(?,?,'EIC')", (row['code'], store.find_user(row['em'])['id']))
        if row['assistant']:
            store.run("DELETE FROM members WHERE code=? AND role='小秘书'", (row['code'],))
            for a in row['assistant']:
                store.run("INSERT OR IGNORE INTO members VALUES(?,?,'小秘书')", (row['code'], store.find_user(a)['id']))
    return counts


# ---------------- 检索 ----------------
def search(store, me, query, any_term):
    terms = [t for t in SPLIT.split(query or '') if t]
    out = []
    if not terms:
        return out
    names = {u['id']: u['name'] for u in store.users()}
    for c in store.contracts("status='done'"):
        p = store.project(c['code']) or {'company': c['party_a'], 'eic': '', 'assistant': ''}
        fields = ' '.join([c['title'], p['company'], c['party_b'], ' '.join(c['keywords']), p['eic'], p['assistant'], names.get(c['uploader'], '')]).lower()
        text = c['text'].lower()
        found = ['field' if t.lower() in fields else 'text' if t.lower() in text else None for t in terms]
        if any(found) if any_term else all(found):
            out.append({'id': c['id'], 'title': c['title'], 'company': p['company'], 'signDate': c['sign_date'], 'keywords': c['keywords'],
                        'textHits': [t for t, f in zip(terms, found) if f == 'text'], 'eic': p['eic'], 'assistant': p['assistant'],
                        'uploader': names.get(c['uploader'], c['uploader']), 'own': c['uploader'] == me})
    return out


# ---------------- HTTP ----------------
class Handler(BaseHTTPRequestHandler):
    server_version = 'ContractPlatform'

    def log_message(self, *args):
        pass

    @property
    def store(self):
        return self.server.store

    def send(self, status, body=b'', kind='application/json; charset=utf-8', headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cache-Control', 'no-store')
        if kind.startswith('text/html'):
            self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        length = int(self.headers.get('Content-Length') or 0)
        if length > MAX_BODY:
            raise ApiError(413, '文件太大（上限 60MB）')
        return self.rfile.read(length)

    def json_body(self):
        try:
            return json.loads(self.body() or b'{}')
        except ValueError:
            raise ApiError(400, '请求格式不对')

    def current_user(self):
        if AUTH == 'header':
            user = self.store.find_user(self.headers.get('X-Remote-User', ''))
            return user['id'] if user else None
        cookie = http.cookies.SimpleCookie(self.headers.get('Cookie', ''))
        return self.store.session_user(cookie['sid'].value) if 'sid' in cookie else None

    def need(self, perm=None):
        uid = self.current_user()
        if not uid:
            raise ApiError(401, '请先登录')
        if perm and not self.store.can(uid, perm):
            raise ApiError(403, '当前账号没有这项功能的权限')
        return uid

    def do_GET(self):
        self.route('GET')

    def do_POST(self):
        self.route('POST')

    def do_PUT(self):
        self.route('PUT')

    def do_DELETE(self):
        self.route('DELETE')

    def route(self, method):
        url = urllib.parse.urlsplit(self.path)
        path, query = url.path, dict(urllib.parse.parse_qsl(url.query))
        try:
            if not path.startswith('/api/'):
                return self.static(path) if method == 'GET' else self.send(405, {'error': '不支持'})
            if method != 'GET' and self.headers.get('X-Platform') != '1':
                raise ApiError(403, '请求来源不对')
            for pattern, verb, handler in ROUTES:
                m = re.fullmatch(pattern, path)
                if m and verb == method:
                    return handler(self, query, *m.groups())
            raise ApiError(404, '没有这个接口')
        except ApiError as error:
            self.send(error.status, {'error': str(error)})
        except Exception as error:  # 不把内部细节返回给浏览器
            print('server error:', repr(error), file=sys.stderr)
            self.send(500, {'error': '服务出错，请稍后再试'})

    def static(self, path):
        target = (WEB / (path.lstrip('/') or 'index.html')).resolve()
        if WEB.resolve() not in target.parents or not target.is_file():
            target = WEB / 'index.html'
        # 不用系统登记的类型：Windows 常把 .js 登记成 text/plain，加上 nosniff 后浏览器会拒绝运行脚本
        kind = STATIC_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
        self.send(200, target.read_bytes(), kind)


# ---- 各接口 ----
def api_config(h, q):
    h.send(200, {'llm': llm.label(), 'auth': AUTH, 'demo': h.server.demo, 'perms': PERMS})


def api_login(h, q):
    if AUTH != 'password':
        raise ApiError(400, '当前使用统一登录')
    b = h.json_body()
    token = h.store.login(str(b.get('email', '')).strip(), str(b.get('password', '')))
    if not token:
        raise ApiError(401, '账号或密码不对')
    cookie = f'sid={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200' + ('; Secure' if SECURE_COOKIE else '')
    h.send(200, {'ok': True}, headers={'Set-Cookie': cookie})


def api_logout(h, q):
    cookie = http.cookies.SimpleCookie(h.headers.get('Cookie', ''))
    if 'sid' in cookie:
        h.store.run('DELETE FROM sessions WHERE token=?', (cookie['sid'].value,))
    h.send(200, {'ok': True}, headers={'Set-Cookie': 'sid=; Max-Age=0; Path=/'})


def api_me(h, q):
    uid = h.need()
    h.send(200, {**h.store.user(uid), 'perms': h.store.perms(uid)})


def api_project(h, q, code):
    uid = h.need()
    p = h.store.project(code.strip())
    if not p:
        raise ApiError(404, f'项目池中没有 Eng code「{code}」，请核对后重新输入。')
    h.send(200, {**p, 'myRoles': h.store.member_roles(p['code'], uid), 'canUpload': h.store.can_upload(uid, p['code'])})


def api_projects(h, q):
    h.need('pool')
    h.send(200, h.store.projects())


def api_pool_import(h, q):
    uid = h.need('pool')
    rows = read_pool_excel(h.store, h.body())
    if q.get('confirm') == '1':
        counts = apply_pool(h.store, rows)
        h.store.log(uid, '项目池 Excel 导入', f"新增 {counts['new']} · 更新 {counts['upd']} · 跳过 {counts['bad']}")
        return h.send(200, counts)
    h.send(200, rows)


def api_upload(h, q):
    uid = h.need('upload')
    code = h.headers.get('X-Code', '').strip()
    filename = os.path.basename(urllib.parse.unquote(h.headers.get('X-Filename', '')))
    if not h.store.project(code):
        raise ApiError(404, '项目池中没有这个 Eng code')
    if not h.store.can_upload(uid, code):
        raise ApiError(403, '当前账号无权向该项目 Code 上传合同')
    if not filename.lower().endswith(docs_text.ALLOWED):
        raise ApiError(415, '只支持 PDF、图片、Word（.docx）和 TXT')
    data = h.body()
    if not data:
        raise ApiError(400, '文件为空')
    cid = h.store.run('INSERT INTO contracts(code,uploader,filename,title,created) VALUES(?,?,?,?,?)',
                      (code, uid, filename, Path(filename).stem, time.time()))
    path = DATA / 'files' / f'{cid}{Path(filename).suffix.lower()}'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    h.store.log(uid, '上传', filename)
    h.server.jobs.submit(cid, path, filename, {'fast': 'fast', 'fine': 'fine'}.get(h.headers.get('X-Mode', ''), 'balanced'))
    h.send(200, {'id': cid})


def api_mine(h, q):
    uid = h.need()
    f = q.get('q', '').strip().lower()
    out = []
    for c in h.store.contracts('uploader=?', (uid,)):
        p = h.store.project(c['code']) or {'company': '', 'eic': '', 'assistant': ''}
        if f and f not in ' '.join([c['title'], p['company'], ' '.join(c['keywords']), c['text']]).lower():
            continue
        out.append({'id': c['id'], 'code': c['code'], 'title': c['title'], 'company': p['company'], 'partyB': c['party_b'],
                    'signDate': c['sign_date'], 'keywords': c['keywords'], 'eic': p['eic'], 'assistant': p['assistant'],
                    'status': c['status'], 'error': c['error'],
                    'pct': h.server.jobs.progress(c['id']) if c['status'] == 'running' else 0})
    h.send(200, out)


def owned(h, cid):
    uid = h.need()
    c = h.store.contract(int(cid))
    if not c:
        raise ApiError(404, '没有这份合同')
    return uid, c


def api_info(h, q, cid):
    uid = h.need('search')
    c = h.store.contract(int(cid))
    if not c:
        raise ApiError(404, '没有这份合同')
    p = h.store.project(c['code']) or {}
    owner = h.store.user(c['uploader']) or {}
    h.send(200, {'title': c['title'], 'uploaderEmail': owner.get('email', ''), 'company': p.get('company', c['party_a']), 'partyB': c['party_b'],
                 'signDate': c['sign_date'], 'service': p.get('service', ''), 'code': c['code'], 'eic': p.get('eic', ''),
                 'assistant': p.get('assistant', ''), 'keywords': c['keywords'], 'own': c['uploader'] == uid})


def api_text(h, q, cid):
    uid, c = owned(h, cid)
    if c['uploader'] != uid:
        raise ApiError(403, '原文只有上传者本人可以查看')
    h.store.log(uid, '查看原文', c['title'])
    h.send(200, {'title': c['title'], 'text': c['text']})


def api_delete(h, q, cid):
    uid, c = owned(h, cid)
    if c['uploader'] != uid:
        raise ApiError(403, '只有上传者可以删除')
    h.store.run('DELETE FROM clauses WHERE contract_id=?', (c['id'],))
    h.store.run('DELETE FROM contracts WHERE id=?', (c['id'],))
    for f in (DATA / 'files').glob(f"{c['id']}.*"):
        f.unlink(missing_ok=True)
    h.store.log(uid, '删除（含脱敏条款）', c['title'])
    h.send(200, {'ok': True})


def api_search(h, q):
    uid = h.need('search')
    h.send(200, search(h.store, uid, q.get('q', ''), q.get('mode') == 'any'))


def api_sow_hints(h, q):
    h.need('sow')
    b = h.json_body()
    h.send(200, {'systems': sow.hints(h.store, str(b.get('svc', '')), b.get('sys') or [])})


def api_sow_draft(h, q):
    uid = h.need('sow')
    b = h.json_body()
    try:
        blocks, model = sow.draft(h.store, b.get('flow'), b.get('fields') or {})
    except (KeyError, IndexError, TypeError):
        raise ApiError(422, '信息不完整，无法生成草稿')
    except OSError:
        raise ApiError(502, '大模型服务连接失败，请检查 LLM_BASE_URL')
    h.store.log(uid, 'AI 生成 SOW', (b.get('fields') or {}).get('company', ''))
    h.send(200, {'blocks': blocks, 'model': model})


def api_sow_export(h, q):
    h.need('sow')
    b = h.json_body()
    name = urllib.parse.quote('SOW草稿.docx')
    h.send(200, sow.to_docx(b.get('text', '')), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
           {'Content-Disposition': f"attachment; filename*=UTF-8''{name}"})


def api_users(h, q):
    h.need('users')
    h.send(200, {'users': h.store.users(), 'roles': h.store.roles()})


def api_add_user(h, q):
    uid = h.need('users')
    b = h.json_body()
    try:
        new = h.store.add_user(str(b.get('email', '')).strip(), str(b.get('name', '')).strip(), b.get('role', ''), str(b.get('password', '')))
    except ValueError as error:
        raise ApiError(422, str(error))
    h.store.log(uid, '新建账号', new)
    h.send(200, {'id': new})


def api_set_role(h, q, target):
    uid = h.need('users')
    role = h.json_body().get('role')
    user = h.store.user(target)
    if not user or target == uid:
        raise ApiError(422, '不能修改自己的角色')
    if not h.store.one('SELECT 1 FROM roles WHERE name=?', (role,)):
        raise ApiError(422, '没有这个角色')
    h.store.run('UPDATE users SET role=? WHERE id=?', (role, target))
    h.store.log(uid, '修改系统角色', f"{user['name']}：{user['role']} → {role}")
    h.send(200, {'ok': True})


def clean_perms(perms):
    perms = [p for p in PERMS if p in (perms or [])]
    if not perms:
        raise ApiError(422, '至少勾选一项功能')
    return perms


def api_add_role(h, q):
    uid = h.need('users')
    b = h.json_body()
    name = str(b.get('name', '')).strip()[:20]
    if not name:
        raise ApiError(422, '请填写角色名称')
    if h.store.one('SELECT 1 FROM roles WHERE name=?', (name,)):
        raise ApiError(422, '已有同名角色')
    perms = clean_perms(b.get('perms'))
    h.store.run('INSERT INTO roles VALUES(?,?,0)', (name, json.dumps(perms)))
    h.store.log(uid, '新建角色', name)
    h.send(200, {'ok': True})


def api_update_role(h, q, name):
    uid = h.need('users')
    name = urllib.parse.unquote(name)
    perms = clean_perms(h.json_body().get('perms'))
    if name == ADMIN_ROLE and 'users' not in perms:
        raise ApiError(422, '角色管理员必须保留「管理用户与角色」')
    h.store.run('UPDATE roles SET perms=? WHERE name=?', (json.dumps(perms), name))
    h.store.log(uid, '修改角色权限', name)
    h.send(200, {'ok': True})


def api_delete_role(h, q, name):
    uid = h.need('users')
    name = urllib.parse.unquote(name)
    role = h.store.one('SELECT * FROM roles WHERE name=?', (name,))
    if not role or role['builtin']:
        raise ApiError(422, '内置角色不能删除')
    if h.store.one('SELECT 1 FROM users WHERE role=?', (name,)):
        raise ApiError(422, '还有账号在用这个角色，不能删除')
    h.store.run('DELETE FROM roles WHERE name=?', (name,))
    h.store.log(uid, '删除角色', name)
    h.send(200, {'ok': True})


def api_transfer_options(h, q):
    h.need('users')
    names = {u['id']: u['name'] for u in h.store.users()}
    out = []
    for c in h.store.contracts():
        members = h.store.q('SELECT user_id, role FROM members WHERE code=? AND user_id<>?', (c['code'], c['uploader']))
        out.append({'id': c['id'], 'title': c['title'], 'uploader': names.get(c['uploader'], c['uploader']),
                    'to': [{'id': m['user_id'], 'name': names.get(m['user_id'], m['user_id']), 'role': m['role']} for m in members]})
    h.send(200, out)


def api_transfer(h, q):
    uid = h.need('users')
    b = h.json_body()
    c = h.store.contract(int(b.get('id') or 0))
    to = str(b.get('to', ''))
    if not c or to == c['uploader'] or not h.store.member_roles(c['code'], to):
        raise ApiError(422, '只能转给同一 Eng code 登记的 EIC / 小秘书')
    h.store.run('UPDATE contracts SET uploader=? WHERE id=?', (to, c['id']))
    h.store.log(uid, '转移上传者', f"{c['title']}：{h.store.user(c['uploader'])['name']} → {h.store.user(to)['name']}")
    h.send(200, {'ok': True})


def api_audit(h, q):
    h.need('users')
    names = {u['id']: u['name'] for u in h.store.users()}
    rows = h.store.q('SELECT * FROM audit ORDER BY id DESC LIMIT 50')
    h.send(200, [{'at': time.strftime('%m-%d %H:%M', time.localtime(r['at'])), 'who': names.get(r['user_id'], r['user_id']),
                  'act': r['act'], 'target': r['target']} for r in rows])


def import_clauses(store, lines):
    n = 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        text = rag.desensitize(item.get('text', ''))  # 服务端再脱敏一次
        if item.get('category') and len(text) >= 12:
            store.run('INSERT INTO clauses(contract_id,category,service,text) VALUES(NULL,?,?,?)',
                      (item['category'], item.get('service', ''), text[:600]))
            n += 1
    return n


def export_training(store, out):
    """把平台上所有已识别的合同（含他人上传的）整理成脱敏训练数据。每次全量重建：已删除的合同不会进入下一次训练。"""
    sys.path.insert(0, str(HERE / 'train'))
    import build_dataset
    records = []
    for c in store.contracts("status='done'"):
        p = store.project(c['code']) or {}
        service = p.get('service') or (c['keywords'] or ['合同服务'])[0]
        records.append(build_dataset.contract_record(c['text'], {'partyA': c['party_a'], 'partyB': c['party_b'], 'company': p.get('company')}, service))
    train, val = build_dataset.build(records)
    build_dataset.write_dataset(out, train, val)
    store.log(None, '导出训练数据', f'{len(records)} 份合同 → 训练 {len(train)} / 验证 {len(val)}')
    return len(train), len(val)


def api_clauses(h, q):
    uid = h.need('users')
    if h.command == 'GET':
        return h.send(200, {'platform': h.store.one('SELECT COUNT(*) n FROM clauses WHERE contract_id IS NOT NULL')['n'],
                            'local': h.store.one('SELECT COUNT(*) n FROM clauses WHERE contract_id IS NULL')['n']})
    try:
        n = import_clauses(h.store, h.body().decode('utf-8-sig').splitlines())
    except ValueError:
        raise ApiError(422, '文件不是 clauses.jsonl 格式')
    h.store.log(uid, '导入脱敏条款', f'{n} 条')
    h.send(200, {'imported': n})


ROUTES = [
    (r'/api/config', 'GET', api_config), (r'/api/login', 'POST', api_login), (r'/api/logout', 'POST', api_logout),
    (r'/api/me', 'GET', api_me), (r'/api/projects', 'GET', api_projects), (r'/api/projects/([^/]+)', 'GET', api_project),
    (r'/api/pool/import', 'POST', api_pool_import),
    (r'/api/contracts', 'POST', api_upload), (r'/api/contracts/mine', 'GET', api_mine),
    (r'/api/contracts/(\d+)', 'GET', api_info), (r'/api/contracts/(\d+)/text', 'GET', api_text), (r'/api/contracts/(\d+)', 'DELETE', api_delete),
    (r'/api/search', 'GET', api_search),
    (r'/api/sow/hints', 'POST', api_sow_hints), (r'/api/sow/draft', 'POST', api_sow_draft), (r'/api/sow/export', 'POST', api_sow_export),
    (r'/api/admin/users', 'GET', api_users), (r'/api/admin/users', 'POST', api_add_user), (r'/api/admin/users/([^/]+)', 'PUT', api_set_role),
    (r'/api/admin/roles', 'POST', api_add_role), (r'/api/admin/roles/([^/]+)', 'PUT', api_update_role), (r'/api/admin/roles/([^/]+)', 'DELETE', api_delete_role),
    (r'/api/admin/transfer', 'GET', api_transfer_options), (r'/api/admin/transfer', 'POST', api_transfer),
    (r'/api/admin/audit', 'GET', api_audit), (r'/api/admin/clauses', 'GET', api_clauses), (r'/api/admin/clauses', 'POST', api_clauses),
]


def serve(port, demo):
    DATA.mkdir(parents=True, exist_ok=True)
    store = Store(str(DATA / 'platform.db'))
    if demo:
        import demo_data
        demo_data.seed(store, index_contract)
    if not store.users():
        email, password = os.environ.get('PLATFORM_ADMIN_EMAIL'), os.environ.get('PLATFORM_ADMIN_PASSWORD')
        if email and password:
            store.add_user(email, '管理员', ADMIN_ROLE, password)
        else:
            print('还没有账号：先运行 python cloud/server.py create-user 邮箱 姓名 角色管理员 密码', file=sys.stderr)
    httpd = ThreadingHTTPServer((os.environ.get('PLATFORM_HOST', '127.0.0.1'), port), Handler)
    httpd.store, httpd.jobs, httpd.demo = store, Jobs(store), demo
    print(f'合同平台已启动：http://127.0.0.1:{port}  大模型：{llm.label() or "未配置（SOW 使用模板）"}')
    httpd.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', nargs='?', default='serve', choices=['serve', 'create-user', 'import-clauses', 'export-train'])
    parser.add_argument('args', nargs='*')
    parser.add_argument('--port', type=int, default=int(os.environ.get('PLATFORM_PORT', '8000')))
    parser.add_argument('--demo', action='store_true', help='写入示例账号、项目和合同（密码均为 demo）')
    a = parser.parse_args()
    if a.command == 'serve':
        return serve(a.port, a.demo)
    DATA.mkdir(parents=True, exist_ok=True)
    store = Store(str(DATA / 'platform.db'))
    if a.command == 'create-user':
        email, name, role, password = a.args
        print('已新建账号', store.add_user(email, name, role, password))
    elif a.command == 'export-train':
        export_training(store, a.args[0] if a.args else 'train_data')
    else:
        print('已导入条款', import_clauses(store, Path(a.args[0]).read_text(encoding='utf-8-sig').splitlines()))


if __name__ == '__main__':
    main()
