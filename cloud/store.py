"""SQLite 存储：账号、角色、项目池、合同、脱敏条款、审计日志。"""
import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time

PERMS = ['search', 'upload', 'sow', 'pool', 'users']
PERM_LABELS = {'search': '合同检索', 'upload': '上传合同', 'sow': 'AI 生成 SOW', 'pool': '维护项目池', 'users': '管理用户与角色'}
ADMIN_ROLE = '角色管理员'
DEFAULT_ROLES = [
    (ADMIN_ROLE, ['search', 'upload', 'sow', 'users'], 1),
    ('项目池管理员', ['search', 'upload', 'sow', 'pool'], 0),
    ('查询上传人员', ['search', 'upload', 'sow'], 0),
]
MEMBER_ROLES = ('EIC', '小秘书')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS roles(name TEXT PRIMARY KEY, perms TEXT NOT NULL, builtin INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  role TEXT NOT NULL REFERENCES roles(name), pw TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS projects(code TEXT PRIMARY KEY, company TEXT NOT NULL, name TEXT NOT NULL,
  service TEXT DEFAULT '', archived TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS members(code TEXT NOT NULL, user_id TEXT NOT NULL, role TEXT NOT NULL,
  PRIMARY KEY(code, user_id, role));
CREATE TABLE IF NOT EXISTS contracts(id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL, uploader TEXT NOT NULL,
  filename TEXT NOT NULL, title TEXT DEFAULT '', party_a TEXT DEFAULT '', party_b TEXT DEFAULT '', sign_date TEXT DEFAULT '',
  keywords TEXT DEFAULT '[]', text TEXT DEFAULT '', status TEXT DEFAULT 'queued', error TEXT DEFAULT '', created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS clauses(id INTEGER PRIMARY KEY AUTOINCREMENT, contract_id INTEGER, category TEXT NOT NULL,
  service TEXT DEFAULT '', text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, user_id TEXT, act TEXT, target TEXT);
'''


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 200_000).hex()
    return f'pbkdf2${salt}${digest}'


def check_password(stored, password):
    try:
        _, salt, digest = stored.split('$')
    except ValueError:
        return False
    test = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 200_000).hex()
    return secrets.compare_digest(test, digest)


class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.executescript(SCHEMA)
            for name, perms, builtin in DEFAULT_ROLES:
                self.db.execute('INSERT OR IGNORE INTO roles VALUES(?,?,?)', (name, json.dumps(perms), builtin))
            self.db.commit()

    # ---------- 基础 ----------
    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def run(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur.lastrowid

    def log(self, user_id, act, target):
        self.run('INSERT INTO audit(at,user_id,act,target) VALUES(?,?,?,?)', (time.time(), user_id, act, target))

    # ---------- 账号与权限 ----------
    def roles(self):
        return [{**r, 'perms': json.loads(r['perms']), 'builtin': bool(r['builtin']),
                 'users': self.one('SELECT COUNT(*) n FROM users WHERE role=?', (r['name'],))['n']}
                for r in self.q('SELECT * FROM roles ORDER BY builtin DESC, rowid')]

    def perms(self, user_id):
        row = self.one('SELECT r.perms FROM users u JOIN roles r ON r.name=u.role WHERE u.id=?', (user_id,))
        return json.loads(row['perms']) if row else []

    def can(self, user_id, perm):
        return perm in self.perms(user_id)

    def user(self, user_id):
        return self.one('SELECT id,email,name,role FROM users WHERE id=?', (user_id,))

    def users(self):
        return self.q('SELECT id,email,name,role FROM users ORDER BY rowid')

    def add_user(self, email, name, role, password=''):
        if not self.one('SELECT 1 FROM roles WHERE name=?', (role,)):
            raise ValueError('没有这个角色')
        uid = email.split('@')[0].lower()
        if self.one('SELECT 1 FROM users WHERE id=? OR email=?', (uid, email)):
            raise ValueError('账号已存在')
        self.run('INSERT INTO users VALUES(?,?,?,?,?)', (uid, email, name, role, hash_password(password) if password else ''))
        return uid

    def find_user(self, value):
        """按邮箱、账号或姓名找人（项目池 Excel 的 EM / 小秘书列）。"""
        value = str(value or '').strip()
        return self.one('SELECT id,email,name,role FROM users WHERE email=? OR id=? OR name=?', (value, value.lower(), value))

    def login(self, email, password):
        row = self.one('SELECT * FROM users WHERE email=? OR id=?', (email, email.lower()))
        if not row or not row['pw'] or not check_password(row['pw'], password):
            return None
        token = secrets.token_urlsafe(32)
        self.run('INSERT INTO sessions VALUES(?,?,?)', (token, row['id'], time.time() + 12 * 3600))
        return token

    def session_user(self, token):
        row = self.one('SELECT user_id FROM sessions WHERE token=? AND expires>?', (token, time.time()))
        return row['user_id'] if row else None

    # ---------- 项目池 ----------
    def project(self, code):
        p = self.one('SELECT * FROM projects WHERE code=?', (code,))
        if p:
            p['eic'] = self.member_names(code, 'EIC')
            p['assistant'] = self.member_names(code, '小秘书')
        return p

    def projects(self):
        return [self.project(r['code']) for r in self.q('SELECT code FROM projects ORDER BY rowid')]

    def member_names(self, code, role):
        return '、'.join(r['name'] for r in self.q(
            'SELECT u.name FROM members m JOIN users u ON u.id=m.user_id WHERE m.code=? AND m.role=? ORDER BY u.rowid', (code, role)))

    def member_roles(self, code, user_id):
        return [r['role'] for r in self.q('SELECT role FROM members WHERE code=? AND user_id=?', (code, user_id))]

    def can_upload(self, user_id, code):
        return self.can(user_id, 'upload') and bool(self.member_roles(code, user_id))

    # ---------- 合同 ----------
    def contract(self, cid):
        c = self.one('SELECT * FROM contracts WHERE id=?', (cid,))
        if c:
            c['keywords'] = json.loads(c['keywords'] or '[]')
        return c

    def contracts(self, where='1', args=()):
        rows = self.q(f'SELECT * FROM contracts WHERE {where} ORDER BY id DESC', args)
        for c in rows:
            c['keywords'] = json.loads(c['keywords'] or '[]')
        return rows
