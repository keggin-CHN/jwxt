import requests
from bs4 import BeautifulSoup
import urllib3
from datetime import datetime, time as dt_time, timedelta
import random
import re
import traceback
import base64
import time
import json
import os
import sys
import threading
import sqlite3
import hashlib
import hmac
from contextlib import contextmanager
from flask import Flask, jsonify, send_from_directory, request, session
from werkzeug.exceptions import HTTPException
from flask_cors import CORS
import smtplib
import ssl
from email.message import EmailMessage
from html import escape as html_escape, unescape as html_unescape
from functools import wraps
import secrets
from urllib.parse import urlparse, parse_qs, urljoin, urlencode, urlsplit, urlunsplit, parse_qsl
urllib3.disable_warnings()
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

DEFAULT_SMTP_SERVER = "smtp.resend.com"
DEFAULT_SMTP_PORT = 465
DEFAULT_SMTP_USERNAME = "resend"
OPEN_SOURCE_REPO_URL = "https://github.com/keggin-CHN/jwxt"
ALREADY_BOUND_MESSAGE = f"该系统已被其他账号使用，无法切换或顶替。如需使用，请自行部署开源项目：{OPEN_SOURCE_REPO_URL}"
DEVICE_TRUST_COOKIE_NAMES = {'CAS_DEVICE', 'casvfy', 'sudy_doubleLogin', 'CAS_FP'}
_last_bg_login_attempt = 0.0
BG_REAUTH_RETRY_SECONDS = 1800
CAS_RSA_MODULUS_HEX = "008aed7e057fe8f14c73550b0e6467b023616ddc8fa91846d2613cdb7f7621e3cada4cd5d812d627af6b87727ade4e26d26208b7326815941492b2204c3167ab2d53df1e3a2c9153bdb7c8c2e968df97a5e7e01cc410f92c4c2c2fba529b3ee988ebc1fca99ff5119e036d732c368acf8beba01aa2fdafa45b21e4de4928d0d403"
CAS_RSA_EXPONENT_HEX = "010001"

# CAS 中登记的 service 仍是 HTTP（改成 HTTPS 会返回"应用未注册"），但访问入口用 HTTPS。
app_url = 'https://jwxt.njfu.edu.cn/sso.jsp'
cas_service_url = 'http://jwxt.njfu.edu.cn/sso.jsp'
uia_url = f'https://uia.njfu.edu.cn/authserver/login?{urlencode({"service": cas_service_url})}'
headers = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36'
}


def _jwxt_verify_tls():
    """Return whether TLS certificates should be verified for JWXT requests."""
    value = os.environ.get('JWXT_VERIFY_TLS', 'true').strip().lower()
    return value not in {'0', 'false', 'no', 'off'}


def _new_jwxt_session():
    """Create a session that does not inherit stale host proxy settings."""
    session = requests.Session()
    session.trust_env = False
    proxy = os.environ.get('JWXT_PROXY', '').strip()
    if proxy:
        session.proxies.update({'http': proxy, 'https': proxy})
    session.headers.update(headers)
    return session


def _safe_print(message):
    """Print diagnostics without letting console encoding hide the error."""
    try:
        print(message)
    except UnicodeEncodeError:
        try:
            print(str(message).encode('ascii', errors='backslashreplace').decode('ascii'))
        except Exception:
            pass

BASE_DIR = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))
ASSET_DIR = getattr(sys, '_MEIPASS', BASE_DIR)
FRONTEND_BUILD_DIR = os.path.join(ASSET_DIR, 'frontend', 'build')
FRONTEND_STATIC_DIR = os.path.join(FRONTEND_BUILD_DIR, 'static')
SECURE_DATA_DIR = os.environ.get('JWXT_SECURE_DATA_DIR', os.path.join(BASE_DIR, 'secure_data'))
SECURE_DB_FILE = os.environ.get('JWXT_DB_PATH', os.path.join(SECURE_DATA_DIR, 'grade_monitor.db'))
SECURE_KEY_FILE = os.environ.get('JWXT_KEY_FILE', os.path.join(SECURE_DATA_DIR, 'master.key'))
app = Flask(__name__, static_folder=FRONTEND_STATIC_DIR, static_url_path='/static')
app.secret_key = os.urandom(24)
cors_origins = [
    origin.strip()
    for origin in os.environ.get('CORS_ORIGINS', '*').split(',')
    if origin.strip()
]
CORS(app, supports_credentials=True, origins=cors_origins)

monitor_status = {
    'is_running': False,
    'last_check_time': None,
    'next_check_time': None,
    'total_courses': 0,
    'current_gpa': 0.0,
    'total_credits': 0.0,
    'today_new_count': 0,
    'last_daily_push_date': None,
    'auth_required': False,
    'auth_message': ''
}
status_lock = threading.RLock()
log_lock = threading.Lock()
account_lock = threading.RLock()
rate_limit_lock = threading.Lock()
rate_limit_buckets = {}
pending_auth_lock = threading.Lock()
pending_auth_store = {}
PENDING_AUTH_TTL_SECONDS = 600
# 配置变更时置位，唤醒监控线程使其立即生效（无需等待当前周期结束）
config_wakeup_event = threading.Event()
ALLOWED_WECHAT_WEBHOOK_HOSTS = {'qyapi.weixin.qq.com'}
SYSTEM_CONFIG_BOOL_KEYS = {'smtp_enabled', 'monitor_enabled', 'daily_report_enabled'}
SYSTEM_CONFIG_INTERVAL_KEYS = {
    'check_interval_day',
    'check_interval_night'
}
SYSTEM_CONFIG_TEXT_KEYS = {'smtp_server', 'smtp_username', 'sender_email'}
SYSTEM_CONFIG_SECRET_KEYS = {'smtp_password'}
SYSTEM_CONFIG_ALLOWED_KEYS = (
    SYSTEM_CONFIG_BOOL_KEYS |
    SYSTEM_CONFIG_INTERVAL_KEYS |
    SYSTEM_CONFIG_TEXT_KEYS |
    SYSTEM_CONFIG_SECRET_KEYS |
    {'grade_fetch_enabled', 'smtp_port'}
)


def _default_system_config():
    return {
        'check_interval_day': 60,
        'check_interval_night': 300,
        'session_secret': os.urandom(24).hex(),
        'smtp_enabled': False,
        'smtp_server': DEFAULT_SMTP_SERVER,
        'smtp_port': DEFAULT_SMTP_PORT,
        'smtp_username': DEFAULT_SMTP_USERNAME,
        'sender_email': '',
        'monitor_enabled': True,
        'daily_report_enabled': True
    }


def _decode_master_key(value):
    raw = (value or '').strip()
    if not raw:
        return None
    try:
        if len(raw) == 64 and all(c in '0123456789abcdefABCDEF' for c in raw):
            key = bytes.fromhex(raw)
        else:
            key = base64.b64decode(raw)
        if len(key) >= 32:
            return key[:32]
    except Exception:
        pass
    return hashlib.sha256(raw.encode('utf-8')).digest()


def _master_key():
    env_key = _decode_master_key(os.environ.get('JWXT_MASTER_KEY', ''))
    if env_key:
        return env_key
    os.makedirs(SECURE_DATA_DIR, exist_ok=True)
    if os.path.exists(SECURE_KEY_FILE):
        with open(SECURE_KEY_FILE, 'r', encoding='utf-8') as f:
            stored = f.read().strip()
        key = _decode_master_key(stored)
        if key:
            return key
    key = secrets.token_bytes(32)
    with open(SECURE_KEY_FILE, 'w', encoding='utf-8') as f:
        f.write(base64.b64encode(key).decode('ascii'))
    try:
        os.chmod(SECURE_KEY_FILE, 0o600)
    except Exception:
        pass
    return key


def _derive_key(label):
    return hmac.new(_master_key(), label.encode('utf-8'), hashlib.sha256).digest()


def _encrypt_json(payload):
    from Crypto.Cipher import AES
    body = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    nonce = secrets.token_bytes(12)
    cipher = AES.new(_derive_key('data-v1'), AES.MODE_GCM, nonce=nonce)
    ciphertext, tag = cipher.encrypt_and_digest(body)
    return base64.b64encode(b'JWX1' + nonce + tag + ciphertext).decode('ascii')


def _decrypt_json(value, default=None):
    if value in (None, ''):
        return default
    try:
        raw = base64.b64decode(value)
        if not raw.startswith(b'JWX1'):
            return default
        nonce = raw[4:16]
        tag = raw[16:32]
        ciphertext = raw[32:]
        from Crypto.Cipher import AES
        cipher = AES.new(_derive_key('data-v1'), AES.MODE_GCM, nonce=nonce)
        body = cipher.decrypt_and_verify(ciphertext, tag)
        return json.loads(body.decode('utf-8'))
    except Exception:
        return default


def _db_connect():
    os.makedirs(SECURE_DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(SECURE_DB_FILE, timeout=30)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA synchronous=NORMAL')
    conn.execute('CREATE TABLE IF NOT EXISTS kv_store (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
    conn.execute('CREATE TABLE IF NOT EXISTS account (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)')
    conn.execute('CREATE TABLE IF NOT EXISTS account_blobs (account_id INTEGER NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (account_id, kind))')
    conn.execute('CREATE TABLE IF NOT EXISTS logs (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, value TEXT NOT NULL)')
    return conn


@contextmanager
def _db_session():
    conn = _db_connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _secure_get_kv(name, default=None):
    with _db_session() as conn:
        row = conn.execute('SELECT value FROM kv_store WHERE name = ?', (name,)).fetchone()
    return _decrypt_json(row[0], default) if row else default


def _secure_set_kv(name, payload):
    with _db_session() as conn:
        conn.execute(
            'INSERT INTO kv_store(name, value) VALUES(?, ?) ON CONFLICT(name) DO UPDATE SET value = excluded.value',
            (name, _encrypt_json(payload))
        )


def _load_account():
    """单用户账号（id 恒为 1）。未注册时返回 None。"""
    with _db_session() as conn:
        row = conn.execute('SELECT value FROM account WHERE id = 1').fetchone()
    return _decrypt_json(row[0], None) if row else None


def _save_account(account):
    with _db_session() as conn:
        conn.execute(
            'INSERT INTO account(id, value) VALUES(1, ?) ON CONFLICT(id) DO UPDATE SET value = excluded.value',
            (_encrypt_json(account),)
        )


def _load_account_blob(kind, default):
    with _db_session() as conn:
        row = conn.execute('SELECT value FROM account_blobs WHERE account_id = 1 AND kind = ?', (kind,)).fetchone()
    return _decrypt_json(row[0], default) if row else default


def _save_account_blob(kind, payload):
    with _db_session() as conn:
        conn.execute(
            'INSERT INTO account_blobs(account_id, kind, value) VALUES(1, ?, ?) ON CONFLICT(account_id, kind) DO UPDATE SET value = excluded.value',
            (kind, _encrypt_json(payload))
        )


def load_account_history():
    return _load_account_blob('history', {})


def save_account_history(grades):
    history = {_safe_course_key(grade, i): grade for i, grade in enumerate(grades or [])}
    _save_account_blob('history', history)


def load_account_daily_grades():
    data = _load_account_blob('daily', {})
    if isinstance(data, dict):
        today = datetime.now().strftime('%Y-%m-%d')
        if data.get('date') == today:
            return data.get('grades', [])
    return []


def save_account_daily_grades(new_grades):
    today = datetime.now().strftime('%Y-%m-%d')
    data = {'date': today, 'grades': new_grades}
    _save_account_blob('daily', data)


def load_account_virtual_courses():
    return _load_account_blob('virtual_courses', [])


def save_account_virtual_courses(courses):
    _save_account_blob('virtual_courses', courses or [])


def save_session_cookies(sess):
    """Merge and persist JWXT/CAS cookies (including trusted-device cookies) in encrypted SQLite.

    Merging prevents a jwxt-only session refresh from wiping out previously issued
    uia.njfu.edu.cn device-trust cookies (CAS_DEVICE / sudy_doubleLogin / casvfy / CASTGC).
    """
    if not sess:
        return
    now = int(time.time())
    merged = {}
    existing = _load_account_blob('session_cookies', [])
    if isinstance(existing, list):
        for item in existing:
            if not isinstance(item, dict) or not item.get('name'):
                continue
            exp = item.get('expires')
            if isinstance(exp, (int, float)) and exp < now:
                continue
            key = (item.get('domain') or '', item.get('path') or '/', item['name'])
            merged[key] = item
    for c in sess.cookies:
        if c.expires and isinstance(c.expires, (int, float)) and c.expires < now:
            continue
        if not c.value:
            continue
        key = (c.domain or '', c.path or '/', c.name)
        merged[key] = {
            'name': c.name,
            'value': c.value,
            'domain': c.domain,
            'path': c.path or '/',
            'secure': bool(c.secure),
            'expires': int(c.expires) if isinstance(c.expires, (int, float)) else None,
        }
    _save_account_blob('session_cookies', list(merged.values()))


def _restore_cookies(sess, allowed_names=None):
    target = sess if sess is not None else _new_jwxt_session()
    stored = _load_account_blob('session_cookies', [])
    now = int(time.time())
    if isinstance(stored, list):
        for item in stored:
            if not isinstance(item, dict) or not item.get('name'):
                continue
            if allowed_names is not None and item['name'] not in allowed_names:
                continue
            exp = item.get('expires')
            if isinstance(exp, (int, float)) and exp < now:
                continue
            try:
                target.cookies.set(
                    item['name'],
                    item.get('value', ''),
                    domain=item.get('domain') or '',
                    path=item.get('path') or '/',
                    secure=bool(item.get('secure', False)),
                )
            except Exception:
                continue
    return target


def load_session_cookies(sess=None):
    """Restore all persisted JWXT/CAS cookies into a requests.Session."""
    return _restore_cookies(sess, allowed_names=None)


def load_device_trust_cookies(sess=None):
    """Restore only device-trust cookies (no CASTGC) for interactive password login.

    Keeping CASTGC out ensures homepage login always verifies the user's password
    while still presenting CAS_DEVICE / sudy_doubleLogin so CAS skips redundant 2FA.
    """
    return _restore_cookies(sess, allowed_names=DEVICE_TRUST_COOKIE_NAMES)


def _already_bound_response():
    return jsonify({
        'success': False,
        'already_bound': True,
        'repo_url': OPEN_SOURCE_REPO_URL,
        'message': ALREADY_BOUND_MESSAGE,
    }), 403


def load_system_config():
    defaults = _default_system_config()
    cfg = _secure_get_kv('system_config', {}) or {}
    merged = {**defaults, **cfg}
    if 'grade_fetch_enabled' in cfg and 'monitor_enabled' not in cfg:
        merged['monitor_enabled'] = cfg.get('grade_fetch_enabled', True)
    return merged


def save_system_config(config):
    normalized = dict(config or {})
    if 'monitor_enabled' in normalized:
        normalized['grade_fetch_enabled'] = normalized['monitor_enabled']
    _secure_set_kv('system_config', normalized)


def _ensure_session_secret():
    cfg = load_system_config() or {}
    secret = cfg.get('session_secret')
    if not secret:
        secret = os.urandom(24).hex()
        cfg['session_secret'] = secret
        save_system_config(cfg)
    return secret

app.secret_key = _ensure_session_secret()
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
app.config['SESSION_COOKIE_SAMESITE'] = 'Strict'
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['MAX_CONTENT_LENGTH'] = 1024 * 1024


def _get_smtp_config():
    """获取SMTP配置（优先加密数据库，其次环境变量）。"""
    cfg = load_system_config() or {}

    def _env(name, default=None):
        val = os.environ.get(name)
        return val if val is not None and val != '' else default

    def _safe_port(value, default):
        try:
            port = int(value)
            return port if 1 <= port <= 65535 else default
        except Exception:
            return default

    smtp_enabled = cfg.get('smtp_enabled', False)
    env_enabled = _env('SMTP_ENABLED')
    if env_enabled is not None:
        smtp_enabled = str(env_enabled).lower() in ('1', 'true', 'yes', 'on')
    smtp_server = _env('SMTP_SERVER', cfg.get('smtp_server', DEFAULT_SMTP_SERVER))
    smtp_port = _safe_port(_env('SMTP_PORT', cfg.get('smtp_port', DEFAULT_SMTP_PORT)), DEFAULT_SMTP_PORT)
    smtp_username = _env('SMTP_USERNAME', cfg.get('smtp_username', DEFAULT_SMTP_USERNAME))
    smtp_password = _env('SMTP_PASSWORD', cfg.get('smtp_password', ''))
    sender_email = _env('SENDER_EMAIL', cfg.get('sender_email', ''))
    return {
        'smtp_enabled': bool(smtp_enabled),
        'smtp_server': smtp_server,
        'smtp_port': smtp_port,
        'smtp_username': smtp_username,
        'smtp_password': smtp_password,
        'sender_email': sender_email
    }


def login_required(f):
    """登录验证装饰器"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'account' not in session:
            return jsonify({'success': False, 'message': '未登录', 'require_login': True}), 401
        return f(*args, **kwargs)
    return decorated_function


def check_rate_limit(key, limit, window_seconds):
    now = time.time()
    cutoff = now - window_seconds
    with rate_limit_lock:
        bucket = [ts for ts in rate_limit_buckets.get(key, []) if ts >= cutoff]
        if len(bucket) >= limit:
            rate_limit_buckets[key] = bucket
            return False
        bucket.append(now)
        rate_limit_buckets[key] = bucket
        return True


def clear_rate_limit(key):
    with rate_limit_lock:
        rate_limit_buckets.pop(key, None)


def _client_ip():
    cf_ip = request.headers.get('CF-Connecting-IP', '').strip()
    if cf_ip:
        return cf_ip
    forwarded = request.headers.get('X-Forwarded-For', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.remote_addr or 'unknown'


def _origin_base(value):
    try:
        parsed = urlparse(value or '')
        if not parsed.scheme or not parsed.netloc:
            return ''
        return f'{parsed.scheme}://{parsed.netloc}'.lower()
    except Exception:
        return ''


def _request_origin_allowed(value):
    origin = _origin_base(value)
    if not origin:
        return True
    request_origin = _origin_base(request.host_url)
    allowed = {request_origin}
    allowed.update(o.lower().rstrip('/') for o in cors_origins)
    if '*' in cors_origins:
        return True
    return origin.rstrip('/') in allowed


@app.before_request
def protect_state_changing_requests():
    if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        return None
    origin = request.headers.get('Origin')
    referer = request.headers.get('Referer')
    if origin and not _request_origin_allowed(origin):
        return jsonify({'success': False, 'message': '跨站请求已被拒绝'}), 403
    if not origin and referer and not _request_origin_allowed(referer):
        return jsonify({'success': False, 'message': '跨站请求已被拒绝'}), 403
    return None


def _valid_wechat_webhook(webhook_url):
    try:
        parsed = urlparse((webhook_url or '').strip())
        if parsed.scheme != 'https':
            return False
        host = (parsed.hostname or '').lower()
        if host not in ALLOWED_WECHAT_WEBHOOK_HOSTS:
            return False
        if parsed.path != '/cgi-bin/webhook/send':
            return False
        query = parse_qs(parsed.query or '')
        return bool(query.get('key', [''])[0])
    except Exception:
        return False


def _valid_telegram_config(bot_token, chat_id):
    bot_token = (bot_token or '').strip()
    chat_id = (chat_id or '').strip()
    token_ok = re.match(r'^\d{5,20}:[A-Za-z0-9_-]{20,}$', bot_token) is not None
    chat_ok = (
        re.match(r'^-?\d{1,20}$', chat_id) is not None or
        re.match(r'^@[A-Za-z0-9_]{5,32}$', chat_id) is not None
    )
    return token_ok and chat_ok


def _notification_validation_error(notifications):
    notifications = notifications or {}
    webhook = (notifications.get('wechat_webhook') or '').strip()
    if webhook:
        notifications['wechat_webhook'] = webhook
    if notifications.get('wechat_enabled') and not _valid_wechat_webhook(webhook):
        return '企业微信 Webhook 必须是 https://qyapi.weixin.qq.com/cgi-bin/webhook/send... 官方机器人地址'
    bot_token = (notifications.get('telegram_bot_token') or '').strip()
    chat_id = (notifications.get('telegram_chat_id') or '').strip()
    if bot_token:
        notifications['telegram_bot_token'] = bot_token
    if chat_id:
        notifications['telegram_chat_id'] = chat_id
    if notifications.get('telegram_enabled') and not _valid_telegram_config(bot_token, chat_id):
        return 'Telegram Bot Token 或 Chat ID 格式不正确'
    return None


def _coerce_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {'1', 'true', 'yes', 'on'}:
            return True
        if lowered in {'0', 'false', 'no', 'off'}:
            return False
    raise ValueError('必须是布尔值')


def _coerce_int(value, *, minimum, maximum):
    if isinstance(value, bool):
        raise ValueError('必须是整数')
    try:
        parsed = int(str(value).strip())
    except Exception:
        raise ValueError('必须是整数')
    if parsed < minimum or parsed > maximum:
        raise ValueError(f'必须在 {minimum}-{maximum} 之间')
    return parsed


def _normalize_system_config_patch(patch):
    if not isinstance(patch, dict):
        raise ValueError('配置格式不正确')
    normalized = {}
    unknown_keys = set(patch.keys()) - SYSTEM_CONFIG_ALLOWED_KEYS
    if unknown_keys:
        raise ValueError(f'不支持的配置项: {", ".join(sorted(unknown_keys))}')
    for key, value in patch.items():
        if key == 'grade_fetch_enabled':
            normalized['monitor_enabled'] = _coerce_bool(value)
        elif key in SYSTEM_CONFIG_BOOL_KEYS:
            normalized[key] = _coerce_bool(value)
        elif key in SYSTEM_CONFIG_INTERVAL_KEYS:
            normalized[key] = _coerce_int(value, minimum=1, maximum=86400)
        elif key == 'smtp_port':
            normalized[key] = _coerce_int(value, minimum=1, maximum=65535)
        elif key in SYSTEM_CONFIG_TEXT_KEYS:
            normalized[key] = str(value or '').strip()
        elif key == 'smtp_password':
            value = str(value or '').strip()
            if value:
                normalized[key] = value
    return normalized


def _normalize_virtual_courses_payload(value):
    raw = value if isinstance(value, dict) else {'courses': value}
    courses = raw.get('courses', [])
    if not isinstance(courses, list):
        raise ValueError('预估课程必须是列表')
    if len(courses) > 200:
        raise ValueError('预估课程数量不能超过 200 门')
    semester = str(raw.get('semester') or '').strip()[:40]
    normalized_courses = []
    for item in courses:
        if not isinstance(item, dict):
            raise ValueError('预估课程格式不正确')
        name = str(item.get('name') or '').strip()
        if not name or len(name) > 120:
            raise ValueError('课程名称不能为空且不能超过 120 个字符')
        try:
            credit = float(item.get('credit'))
            score = float(item.get('score'))
            gpa = float(item.get('gpa', _gpa_from_score(score)))
        except Exception:
            raise ValueError('课程学分、成绩和绩点必须是数字')
        if credit <= 0 or credit > 20:
            raise ValueError('课程学分必须在 0-20 之间')
        if score < 0 or score > 100:
            raise ValueError('课程成绩必须在 0-100 之间')
        if gpa < 0 or gpa > 5:
            raise ValueError('课程绩点必须在 0-5 之间')
        raw_id = item.get('id')
        course_id = raw_id if (raw_id is not None and raw_id != '') else f'vc_{len(normalized_courses)}'
        normalized_courses.append({
            'id': course_id,
            'name': name,
            'credit': credit,
            'score': score,
            'gpa': gpa,
            'semester': str(item.get('semester') or semester)[:40]
        })
    return {
        'semester': semester,
        'courses': normalized_courses,
        'semesterLocked': bool(raw.get('semesterLocked', len(normalized_courses) > 0))
    }


def _safe_course_key(grade, fallback):
    if not isinstance(grade, dict):
        return str(fallback)
    for key in ('课程编号', 'course_id', 'kch', 'id'):
        value = grade.get(key)
        if value:
            return str(value)
    return str(fallback)


def _public_account(account):
    safe = dict(account or {})
    safe.pop('stu_pwd', None)
    safe['stu_pwd_set'] = bool((account or {}).get('stu_pwd'))
    return safe


def _format_dt(dt: datetime) -> str:
    return dt.strftime('%Y-%m-%d %H:%M:%S')


def _parse_dt(s: str):
    try:
        return datetime.strptime(str(s), '%Y-%m-%d %H:%M:%S')
    except Exception:
        return None


def random_string(length):
    chars = 'ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678'
    return ''.join(random.choice(chars) for _ in range(length))


def encrypt_aes(data, key):
    """CAS AES-CBC 加密 (pwdDefaultEncryptSalt)"""
    if not key:
        return data
    try:
        from Crypto.Cipher import AES
        from Crypto.Util.Padding import pad
        key = key.strip()
        random_prefix = random_string(64)
        iv = random_string(16)
        plaintext = random_prefix + data
        key_bytes = key.encode('utf-8')
        iv_bytes = iv.encode('utf-8')
        plaintext_bytes = plaintext.encode('utf-8')
        cipher = AES.new(key_bytes, AES.MODE_CBC, iv_bytes)
        ciphertext = cipher.encrypt(pad(plaintext_bytes, AES.block_size))
        return base64.b64encode(ciphertext).decode('utf-8')
    except Exception as e:
        print(f'加密错误: {e}')
        return data


def encrypt_rsa(data):
    """CAS 新版 RSA 加密 (textbook RSA，与前端 security.js RSAUtils 一致)"""
    try:
        n = int(CAS_RSA_MODULUS_HEX, 16)
        e = int(CAS_RSA_EXPONENT_HEX, 16)
        cs = 126
        cc = [ord(c) for c in data]
        while len(cc) % cs:
            cc.append(0)
        m = 0
        for i in range(0, cs, 2):
            m += (cc[i] + cc[i + 1] * 256) * (65536 ** (i // 2))
        return format(pow(m, e, n), '0256x')
    except Exception as e:
        print(f'加密错误: {e}')
        return data


def _safe_cas_url(url):
    """Strip query strings and fragments before logging CAS/JWXT URLs."""
    parts = urlsplit(url or '')
    return f'{parts.scheme}://{parts.hostname or ""}{parts.path.split(";", 1)[0]}'


def _follow_cas_page_redirects(session, response, verify_tls=True, max_hops=5):
    """Follow inline JS and meta-refresh redirects returned by CAS/JWXT pages."""
    allowed_hosts = {'uia.njfu.edu.cn', 'jwxt.njfu.edu.cn'}
    for _ in range(max_hops):
        if response is None or response.status_code != 200:
            return response
        soup = BeautifulSoup(response.content, 'html.parser')
        if soup.find('input', {'name': 'execution'}):
            return response
        target = None
        script = '\n'.join(tag.get_text() for tag in soup.find_all('script', src=False))
        match = re.search(
            r"(?:window\.)?location(?:\.href)?\s*=\s*['\"]([^'\"]+)['\"]"
            r"|(?:window\.)?location\.(?:replace|assign)\(\s*['\"]([^'\"]+)['\"]",
            script
        )
        if match:
            target = match.group(1) or match.group(2)
        else:
            meta = soup.find('meta', attrs={'http-equiv': re.compile(r'^refresh$', re.I)})
            if meta and meta.get('content'):
                meta_match = re.search(r'url\s*=\s*([^;]+)$', meta['content'], re.I)
                if meta_match:
                    target = meta_match.group(1).strip().strip('\'"')
        if not target:
            return response
        target = urljoin(response.url, html_unescape(target).strip())
        parts = urlsplit(target)
        if parts.scheme not in ('http', 'https') or (parts.hostname or '').lower() not in allowed_hosts:
            return response
        if parts.scheme == 'http' and (parts.hostname or '').lower() == 'jwxt.njfu.edu.cn':
            target = urlunsplit(('https', parts.netloc, parts.path, parts.query, parts.fragment))
        _safe_print(f'[CAS] Following JS redirect to {_safe_cas_url(target)}')
        response = session.get(
            target,
            headers={
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Referer': response.url,
            },
            verify=verify_tls,
            allow_redirects=True,
            timeout=15,
        )
    return response


def _extract_cas_error(soup):
    """Extract error message across legacy and upgraded Sudy/NJFU CAS views."""
    msg_tag = (
        soup.find(id=re.compile(r'^(?:msg\d*|otpmsg\d*|showErrorTip)$'))
        or soup.find('div', {'class': 'form-error'})
        or soup.find('div', {'class': 'auth_error'})
        or soup.find('span', {'class': 'form-error'})
        or soup.find(id='msg')
    )
    if msg_tag:
        text = msg_tag.get_text(' ', strip=True)
        if text:
            return text
    return None


def _is_device_trust_page(soup):
    """Detect upgraded CAS post-auth new-device trust confirmation page."""
    if soup.find(id='deviceTrustModal') or soup.find('input', {'name': 'trustDevice'}):
        return True
    if soup.find('form', id=re.compile(r'trust', re.I)):
        return True
    for tag in soup.find_all('script', src=True):
        if re.search(r'deviceTrust\.js\?v=', tag.get('src') or '', re.I):
            return True
    text = soup.get_text(' ', strip=True)
    if '检测到新的登录设备' in text or '设为可信任设备' in text:
        return True
    for inp in soup.find_all('input', {'name': '_eventId'}):
        if (inp.get('value') or '').strip() in {'trustDevice', 'trustOnce'}:
            return True
    scripts = '\n'.join(tag.get_text() for tag in soup.find_all('script', src=False))
    if any(tok in scripts for tok in ('openDeviceTrustModal', 'deviceTrustRemember', 'deviceTrustOnce', 'trustDevice', 'trustOnce')):
        return True
    return False


def _summarize_cas_page(soup, page_url):
    """Summarize CAS page structure without exposing secrets, cookies, or tokens."""
    title = soup.title.get_text(' ', strip=True)[:80] if soup.title else '无标题'
    forms = []
    for f in soup.find_all('form')[:8]:
        inputs = []
        for inp in f.find_all('input')[:20]:
            name = inp.get('name') or inp.get('id')
            if not name:
                continue
            item = {'name': name, 'type': inp.get('type', 'text')}
            if name in {'_eventId', 'loginType', 'encrypted'}:
                item['value'] = (inp.get('value') or '')[:40]
            inputs.append(item)
        forms.append({
            'id': f.get('id'),
            'action': _safe_cas_url(urljoin(page_url, f.get('action') or '')),
            'inputs': inputs,
        })
    headings = [
        h.get_text(' ', strip=True)[:80]
        for h in soup.find_all(['h1', 'h2', 'h3', 'h4'])
        if h.get_text(' ', strip=True)
    ][:6]
    msg_hints = {}
    for el in soup.find_all(id=re.compile(r'msg|err|tip|error', re.I)):
        txt = el.get_text(' ', strip=True)
        if txt:
            msg_hints[el.get('id')] = txt[:100]
            if len(msg_hints) >= 8:
                break
    scripts = '\n'.join(tag.get_text() for tag in soup.find_all('script', src=False))
    keywords = (
        'openDeviceTrustModal', 'deviceTrustRemember', 'deviceTrustOnce',
        'trustDevice', 'trustOnce', 'sendSms', 'getDynamicCode',
        'casDynamicLoginForm', 'dynamicCode', 'smscode', 'otpauthcode',
        'sliderCaptcha', 'openModal', 'reAuth', 'mfa', 'secondFactor',
        'mobileCode', 'verifyCode', 'chooseAccount', 'passwordExpired',
    )
    script_hints = [kw for kw in keywords if kw.lower() in scripts.lower()]
    return {
        'url': _safe_cas_url(page_url),
        'title': title,
        'headings': headings,
        'forms': forms,
        'msg_hints': msg_hints,
        'script_hints': script_hints,
    }


def _mask_phone(value):
    s = str(value or '').strip()
    if not s:
        return ''
    if '*' in s:
        return s
    if re.fullmatch(r'1[3-9]\d{9}', s):
        return f'{s[:3]}****{s[-4:]}'
    if len(s) >= 6:
        return f'{s[:2]}****{s[-2:]}'
    return '****'


def _cleanup_pending_auth():
    cutoff = time.time() - PENDING_AUTH_TTL_SECONDS
    with pending_auth_lock:
        expired = [k for k, v in pending_auth_store.items() if v.get('created_at', 0) < cutoff]
        for k in expired:
            pending_auth_store.pop(k, None)


def _store_pending_auth(entry):
    _cleanup_pending_auth()
    challenge_id = secrets.token_urlsafe(24)
    entry['created_at'] = time.time()
    with pending_auth_lock:
        pending_auth_store[challenge_id] = entry
    return challenge_id


def _get_pending_auth(challenge_id):
    _cleanup_pending_auth()
    if not challenge_id:
        return None
    with pending_auth_lock:
        return pending_auth_store.get(challenge_id)


def _remove_pending_auth(challenge_id):
    if not challenge_id:
        return
    with pending_auth_lock:
        pending_auth_store.pop(challenge_id, None)


def _is_2fa_page(soup):
    """Detect Sudy CAS doubleSubmit / SMS dynamic-code verification view.

    Must NOT match the regular login page's secondary SMS tab (fm2 with lowercase
    `smscode` and `_eventId="submit"`).
    """
    for inp in soup.find_all('input', {'name': '_eventId'}):
        if (inp.get('value') or '').strip() in {'doubleSubmit', 'checkDynamicCode'}:
            return True
    if soup.find('form', {'id': 'casDynamicLoginForm'}):
        return True
    if soup.find('input', {'name': 'dynamicCode'}):
        return True
    # Case-sensitive check: the doubleSubmit 2FA page uses camelCase `smsCode`,
    # whereas the regular login page's unused SMS tab uses lowercase `smscode`.
    sms_input = soup.find('input', {'name': 'smsCode'})
    if sms_input:
        form = sms_input.find_parent('form')
        if not (form and form.find('input', {'name': 'password'})):
            return True
    return False


_GENERIC_CAS_SCRIPTS = (
    'jquery', 'bootstrap', 'swiper', 'head.min', 'security.js',
    'captcha.js', 'devicefingerprint', 'devicetrust', 'multipleaccount',
    'common_scan', 'language.js', 'cas.js', '/sudy_njfu/js/login.js',
)


def _discover_sms_endpoints(soup, page_url, http_session, verify_tls):
    """Discover SMS-send AJAX endpoint(s) declared on the CAS 2FA page."""
    inline_scripts = [tag.get_text() for tag in soup.find_all('script', src=False)]
    script_srcs = []
    extra_scripts = []
    for tag in soup.find_all('script', src=True):
        src = (tag.get('src') or '').strip()
        if not src:
            continue
        script_srcs.append(src)
        low = src.lower()
        if any(g in low for g in _GENERIC_CAS_SCRIPTS):
            continue
        abs_src = urljoin(page_url, src)
        sp = urlsplit(abs_src)
        if sp.scheme == 'https' and (sp.hostname or '').lower() == 'uia.njfu.edu.cn':
            try:
                r = http_session.get(abs_src, verify=verify_tls, timeout=10)
                if r.status_code == 200 and len(r.text) < 200_000:
                    extra_scripts.append(r.text)
            except Exception:
                pass

    discovered = []
    kw_pat = r'(?:sendsms|smslogin|smsvalid|sendcode|getdynamiccode|dynamiccode|double(?:submit|factor|valid)?|reauth|twofactor|mfa|sms)'
    url_patterns = [
        re.compile(rf"""url\s*:\s*(?:contextPath\s*\+\s*)?['"]([^'"]*{kw_pat}[^'"]*)['"]""", re.I),
        re.compile(rf"""\$\.(?:post|get)\(\s*(?:contextPath\s*\+\s*)?['"]([^'"]*{kw_pat}[^'"]*)['"]""", re.I),
        re.compile(rf"""['"](/authserver/[^'"]*{kw_pat}[^'"]*)['"]""", re.I),
    ]
    exclude_tokens = ('qr', 'face', 'captcha', 'slider', 'logout', 'maccount', 'accountvalid', 'generateqrcode')
    data_key_pat = re.compile(r"""data\s*:\s*\{([^}]{1,400})\}""", re.S)
    for blob in inline_scripts + extra_scripts:
        for pat in url_patterns:
            for m in pat.finditer(blob):
                raw_url = m.group(1).strip()
                if any(ex in raw_url.lower() for ex in exclude_tokens):
                    continue
                if raw_url.startswith('/'):
                    full_url = urljoin('https://uia.njfu.edu.cn', raw_url if raw_url.startswith('/authserver') else '/authserver' + raw_url)
                elif raw_url.startswith('http'):
                    full_url = raw_url
                else:
                    full_url = urljoin(page_url, raw_url)
                fp = urlsplit(full_url)
                if fp.scheme != 'https' or (fp.hostname or '').lower() != 'uia.njfu.edu.cn':
                    continue
                if any(fp.path.endswith(ext) for ext in ('.js', '.css', '.png', '.jpg', '.svg', '.ico', '.html')):
                    continue
                tail = blob[m.end():m.end() + 500]
                dm = data_key_pat.search(tail)
                keys = re.findall(r"""['"]?([A-Za-z_][A-Za-z0-9_]*)['"]?\s*:""", dm.group(1)) if dm else []
                item = {'url': urlunsplit(('https', fp.netloc, fp.path, fp.query, '')), 'keys': keys}
                if all(d['url'] != item['url'] for d in discovered):
                    discovered.append(item)

    for el in soup.find_all(attrs={'data-url': True}):
        raw_url = (el.get('data-url') or '').strip()
        if raw_url:
            full_url = urljoin(page_url, raw_url)
            fp = urlsplit(full_url)
            if fp.scheme == 'https' and (fp.hostname or '').lower() == 'uia.njfu.edu.cn':
                if all(d['url'] != full_url for d in discovered):
                    discovered.append({'url': full_url, 'keys': []})

    return discovered, script_srcs


def _parse_2fa_page(soup, page_url, http_session, verify_tls, fallback_username=''):
    """Parse Sudy CAS doubleSubmit / dynamic-code 2FA form and SMS endpoints."""
    code_input = soup.find('input', {'name': re.compile(r'^(?:smsCode|dynamicCode)$', re.I)})
    form = code_input.find_parent('form') if code_input else None
    if form is None:
        form = soup.find('form', {'id': 'casDynamicLoginForm'}) or soup.find('form', {'id': 'fm1'}) or soup.find('form')
    if form is None:
        return None
    action = urljoin(page_url, form.get('action') or page_url)
    hidden_fields = {}
    for inp in form.find_all('input', {'type': 'hidden'}):
        n = inp.get('name')
        if n:
            hidden_fields[n] = inp.get('value', '')

    phone_input = form.find('input', {'name': re.compile(r'^(?:phone|mobile|telephone)$', re.I)})
    phone_name = phone_input.get('name') if phone_input else 'phone'
    phone_value = (phone_input.get('value') or '').strip() if phone_input else ''
    phone_placeholder = (phone_input.get('placeholder') or '').strip() if phone_input else ''
    phone_disabled = bool(phone_input and phone_input.has_attr('disabled'))
    phone_readonly = bool(phone_input and (phone_input.has_attr('readonly') or phone_disabled))
    phone_masked = _mask_phone(phone_value) or (_mask_phone(phone_placeholder) if '*' in phone_placeholder else '')

    username_input = form.find('input', {'name': re.compile(r'^(?:username|userName)$')})
    username_name = username_input.get('name') if username_input else 'username'
    username_value = (username_input.get('value') or '').strip() if username_input else ''
    username_disabled = bool(username_input and username_input.has_attr('disabled'))

    req_user_el = form.find(id='request_username') or soup.find(id='request_username')
    req_user_value = (req_user_el.get('value') or '').strip() if req_user_el else ''
    type_el = form.find(id='type') or soup.find(id='type')
    type_value = (type_el.get('value') or '') if type_el else hidden_fields.get('type', '')

    code_name = code_input.get('name') if code_input else 'smsCode'
    submit_input = form.find('input', {'type': 'submit'})
    submit_name = (submit_input.get('name') or 'submit') if submit_input else 'submit'
    submit_value = (submit_input.get('value') or '登 录') if submit_input else '登 录'

    input_meta = [
        {
            'id': inp.get('id') or '',
            'name': inp.get('name') or '',
            'type': inp.get('type') or 'text',
            'has_value': bool((inp.get('value') or '').strip()),
            'readonly': inp.has_attr('readonly'),
            'disabled': inp.has_attr('disabled'),
        }
        for inp in form.find_all('input')[:15]
    ]

    discovered, script_srcs = _discover_sms_endpoints(soup, page_url, http_session, verify_tls)
    # Log strictly non-secret template details so we can troubleshoot endpoint mismatches cleanly.
    _safe_print(
        '[CAS-2FA] Parsed challenge: '
        + json.dumps({
            'action': _safe_cas_url(action),
            'hidden_names': sorted(hidden_fields.keys()),
            'event_id': hidden_fields.get('_eventId', ''),
            'login_type': hidden_fields.get('loginType', ''),
            'type_val': type_value,
            'request_username_info': {
                'found': bool(req_user_el),
                'name': req_user_el.get('name', '') if req_user_el else '',
                'has_value': bool(req_user_value),
                'masked': bool('*' in req_user_value),
                'matches_phone': bool(req_user_value and req_user_value == phone_value),
                'matches_username': bool(req_user_value and req_user_value == username_value),
            },
            'inputs_meta': input_meta,
            'discovered_sms': [{'url': _safe_cas_url(d['url']), 'keys': d['keys']} for d in discovered],
            'script_srcs': script_srcs[:12],
        }, ensure_ascii=False)
    )
    return {
        'page_url': page_url,
        'form_action': action,
        'hidden_fields': hidden_fields,
        'phone_name': phone_name,
        'phone_value': phone_value,
        'phone_masked': phone_masked,
        'phone_prefilled': bool(phone_value),
        'phone_readonly': phone_readonly,
        'phone_disabled': phone_disabled,
        'username_name': username_name,
        'username_value': username_value or fallback_username,
        'username_disabled': username_disabled,
        'request_username_value': req_user_value or username_value or fallback_username,
        'type_value': type_value,
        'code_name': code_name,
        'submit_name': submit_name,
        'submit_value': submit_value,
        'discovered_sms': discovered,
    }


def _parse_device_trust_page(soup, page_url):
    """Parse Sudy CAS new-device trust confirmation form.

    casTrustDeviceView.jsp may render either its own trust form or inject the
    modal on top of the previous login/doubleSubmit form. Prefer a dedicated
    trust form; otherwise keep only execution (+ any trust fields) so we don't
    accidentally submit stale loginType/doubleSubmit fields.
    """
    trust_form = soup.find('form', id=re.compile(r'trust', re.I))
    if trust_form is None:
        for f in soup.find_all('form'):
            if any((inp.get('value') or '').strip() in {'trustDevice', 'trustOnce'} for inp in f.find_all('input', {'name': '_eventId'})):
                trust_form = f
                break
    if trust_form is not None:
        action = urljoin(page_url, trust_form.get('action') or page_url)
        hidden_fields = {
            inp['name']: inp.get('value', '')
            for inp in trust_form.find_all('input', {'type': 'hidden'})
            if inp.get('name')
        }
        mode = 'dedicated_form'
    else:
        base_form = None
        for f in soup.find_all('form'):
            if f.find('input', {'name': 'execution'}):
                base_form = f
                break
        action = urljoin(page_url, (base_form.get('action') if base_form else '') or page_url)
        hidden_fields = {}
        exec_inp = (base_form or soup).find('input', {'name': 'execution'})
        if exec_inp and exec_inp.get('value'):
            hidden_fields['execution'] = exec_inp['value']
        mode = 'overlay_minimal'
    # Also inspect inline script snippets referencing deviceTrustRemember/Once (no secrets).
    inline_scripts = '\n'.join(tag.get_text() for tag in soup.find_all('script', src=False))
    trust_script_lines = [
        line.strip()[:140]
        for line in inline_scripts.splitlines()
        if any(k in line for k in ('deviceTrustRemember', 'deviceTrustOnce', 'trustDevice', 'trustOnce', 'openDeviceTrustModal'))
    ][:12]
    _safe_print(
        '[CAS-TRUST] Parsed view: '
        + json.dumps({
            'mode': mode,
            'action': _safe_cas_url(action),
            'hidden_names': sorted(hidden_fields.keys()),
            'script_lines': trust_script_lines,
        }, ensure_ascii=False)
    )
    return {
        'page_url': page_url,
        'form_action': action,
        'hidden_fields': hidden_fields,
    }


def _classify_cas_response(http_session, response, stu_id, stu_pwd, verify_tls=True):
    """Classify a CAS POST response as success, device_trust, 2fa challenge, or error."""
    result_page = BeautifulSoup(response.content, 'html.parser')
    final_host = (urlparse(response.url).hostname or '').lower()
    if (
        response.status_code == 200
        and final_host != 'uia.njfu.edu.cn'
        and not result_page.find('input', {'name': 'execution'})
        and not _is_2fa_page(result_page)
        and not _is_device_trust_page(result_page)
    ):
        return {'status': 'success', 'session': http_session, 'error': None}

    err_text = _extract_cas_error(result_page)
    # Check device_trust BEFORE 2fa: casTrustDeviceView.jsp renders the trust modal
    # on top of the previous doubleSubmit view (so smsCode/_eventId=doubleSubmit remain in DOM).
    if _is_device_trust_page(result_page):
        trust_info = _parse_device_trust_page(result_page, response.url)
        summary = _summarize_cas_page(result_page, response.url)
        _safe_print(f'[CAS] Device trust view: summary={json.dumps(summary, ensure_ascii=False)}')
        msg = f'统一认证提示: {err_text}' if err_text else '检测到新的登录设备，请选择本次登录方式'
        return {'status': 'device_trust', 'session': http_session, 'trust_info': trust_info, 'error': msg}
    if _is_2fa_page(result_page):
        two_fa = _parse_2fa_page(result_page, response.url, http_session, verify_tls, fallback_username=stu_id)
        if two_fa:
            msg = f'统一认证提示: {err_text}' if err_text else '需要完成手机短信二次验证'
            return {'status': '2fa', 'session': http_session, 'two_fa': two_fa, 'error': msg}
    if err_text:
        msg = f'统一认证提示: {err_text}'
        _safe_print(f'[CAS] {msg}')
        return {'status': 'error', 'session': None, 'error': msg}
    if response.status_code != 200:
        msg = f'统一认证返回异常状态码 (HTTP {response.status_code})'
        _safe_print(f'[CAS] {msg} url={_safe_cas_url(response.url)}')
        return {'status': 'error', 'session': None, 'error': msg}
    summary = _summarize_cas_page(result_page, response.url)
    _safe_print(f'[CAS] Login failed without explicit message: summary={json.dumps(summary, ensure_ascii=False)}')
    return {'status': 'error', 'session': None, 'error': f'统一认证停留在中间验证页（{summary["title"]}），未返回账号或密码错误，请查看服务器日志'}


def _send_cas_sms_code(entry, phone_override=''):
    """Trigger CAS SMS verification code sending using the pending 2FA session."""
    http_session = entry['session']
    two_fa = entry['two_fa']
    verify_tls = _jwxt_verify_tls()
    phone = (phone_override or '').strip() or two_fa.get('phone_value', '')
    username = two_fa.get('username_value') or entry.get('stu_id', '')
    hidden = two_fa.get('hidden_fields') or {}

    def _build_payload(keys, default_mode):
        req_username = two_fa.get('request_username_value') or username
        type_val = two_fa.get('type_value', hidden.get('type', ''))
        if keys:
            payload = {}
            for k in keys:
                kl = k.lower()
                if kl == 'request_username':
                    # Match login_double.js: `$("#request_username").val()`.
                    # On doubleSubmit this is the student/account identifier (NOT masked phone).
                    payload[k] = req_username if 'double' in (cand.get('url') or '').lower() else (phone or req_username)
                elif kl in {'phone', 'mobile', 'telephone', 'phonenum', 'tel'}:
                    payload[k] = phone
                elif kl in {'username', 'user', 'stuid', 'account'}:
                    payload[k] = username
                elif kl == 'isen':
                    payload[k] = 'false'
                elif kl == 'authcodetypename':
                    payload[k] = 'reAuthDynamicCodeType'
                elif kl == 'type':
                    payload[k] = type_val
                elif k in hidden:
                    payload[k] = hidden[k]
            return payload
        if default_mode == 'dynamic':
            return {
                'userName': username,
                'authCodeTypeName': 'reAuthDynamicCodeType',
            }
        return {
            'request_username': phone,
            'isEn': 'false',
        }

    candidates = list(two_fa.get('discovered_sms') or [])
    if not candidates:
        candidates = [
            {'url': 'https://uia.njfu.edu.cn/authserver/smsLogin/sendSms', 'keys': [], 'mode': 'smsLogin'},
            {'url': 'https://uia.njfu.edu.cn/authserver/getDynamicCode.do', 'keys': [], 'mode': 'dynamic'},
        ]

    last_error = '发送验证码失败，请查看服务器日志'
    for idx, cand in enumerate(candidates):
        url = cand['url']
        mode = cand.get('mode') or ('dynamic' if 'dynamic' in url.lower() else 'smsLogin')
        if mode == 'smsLogin' and not phone:
            return False, '请输入绑定的手机号后再获取验证码'
        payload = _build_payload(cand.get('keys') or [], mode)
        req_headers = {
            'X-Requested-With': 'XMLHttpRequest',
            'Origin': 'https://uia.njfu.edu.cn',
            'Referer': two_fa.get('page_url') or uia_url,
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json, text/javascript, */*; q=0.01',
        }
        try:
            resp = http_session.post(url, data=payload, headers=req_headers, verify=verify_tls, timeout=15)
        except Exception as e:
            _safe_print(f'[CAS-2FA] SMS send exception at {_safe_cas_url(url)}: {e}')
            last_error = f'发送验证码请求失败: {type(e).__name__}'
            continue

        _safe_print(f'[CAS-2FA] SMS send {_safe_cas_url(url)} keys={sorted(payload.keys())} -> HTTP {resp.status_code}')
        if resp.status_code in (404, 405) and idx < len(candidates) - 1:
            continue
        if resp.status_code != 200:
            last_error = f'发送验证码失败（HTTP {resp.status_code}）'
            break
        try:
            res_json = resp.json()
        except ValueError:
            body_preview = (resp.text or '').strip()[:100]
            _safe_print(f'[CAS-2FA] SMS send non-JSON response: {body_preview!r}')
            return False, '学校接口返回异常格式，请查看服务器日志'

        if isinstance(res_json, dict):
            _safe_print(
                '[CAS-2FA] SMS send JSON: '
                + json.dumps({
                    'success': res_json.get('success'),
                    'res': res_json.get('res'),
                    'errorcode': res_json.get('errorcode') or res_json.get('code'),
                    'has_msg': bool(res_json.get('errormsg') or res_json.get('errorMsg') or res_json.get('msg') or res_json.get('message') or res_json.get('returnMessage')),
                }, ensure_ascii=False)
            )
            if res_json.get('success') is True:
                return True, res_json.get('msg') or res_json.get('message') or '短信验证码已发送，请注意查收'
            if res_json.get('res') in ('success', 'wechat_success', 'cpdaily_success'):
                return True, res_json.get('returnMessage') or '短信验证码已发送，请注意查收'
            err_msg = (
                res_json.get('errormsg')
                or res_json.get('errorMsg')
                or res_json.get('returnMessage')
                or res_json.get('message')
                or res_json.get('msg')
                or f'发送失败（code={res_json.get("errorcode") or res_json.get("code") or "unknown"}）'
            )
            _safe_print(f'[CAS-2FA] SMS send business failure: {err_msg}')
            return False, str(err_msg)
        return False, '发送验证码返回格式异常'
    return False, last_error


def uia_login_with_result(stu_id, stu_pwd, base_session=None, allow_sso_reuse=False):
    """Log in through NJFU CAS and return a structured result dict."""
    session = base_session if base_session is not None else _new_jwxt_session()
    verify_tls = _jwxt_verify_tls()
    try:
        session.get(app_url, verify=verify_tls, allow_redirects=True, timeout=10)
        login_url = uia_url
        login_page = None
        soup = None
        form = None
        for attempt in range(2):
            login_page = session.get(
                login_url,
                verify=verify_tls,
                allow_redirects=True,
                timeout=10,
            )
            login_page = _follow_cas_page_redirects(session, login_page, verify_tls=verify_tls)
            soup = BeautifulSoup(login_page.content, 'html.parser')
            final_host = (urlparse(login_page.url).hostname or '').lower()
            if (
                allow_sso_reuse
                and login_page.status_code == 200
                and final_host != 'uia.njfu.edu.cn'
                and not soup.find('input', {'name': 'execution'})
                and not _is_2fa_page(soup)
                and not _is_device_trust_page(soup)
            ):
                _safe_print(f'[CAS] Silent SSO reuse succeeded -> {_safe_cas_url(login_page.url)}')
                return {'status': 'success', 'session': session, 'error': None}
            form = soup.find('form', id='fm1') or soup.find('form', id='casLoginForm')
            if form is None:
                for candidate in soup.find_all('form'):
                    if candidate.find('input', {'name': 'username'}) and (
                        candidate.find('input', {'type': 'password'})
                        or candidate.find('input', {'name': 'password'})
                    ):
                        form = candidate
                        break
            if form is not None:
                break
            if attempt == 0:
                if allow_sso_reuse:
                    # Do NOT wipe valid CASTGC / CAS_DEVICE cookies on unexpected responses.
                    break
                session.cookies.clear()
                parts = urlsplit(login_url)
                query = [(k, v) for k, v in parse_qsl(parts.query) if k != 'renew']
                query.append(('renew', 'true'))
                login_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ''))
        if not form:
            title = soup.title.get_text(' ', strip=True)[:80] if soup and soup.title else '无标题'
            msg = f'未找到统一认证登录表单（HTTP {login_page.status_code if login_page else "N/A"}，页面：{title}）'
            _safe_print(f'[CAS] {msg} url={_safe_cas_url(login_page.url if login_page else login_url)}')
            add_log(msg, 'warning')
            return {'status': 'error', 'session': None, 'error': msg}

        # Only copy hidden fields supplied by the form (avoid sending unrelated
        # submit buttons like submitTips alongside submit).
        data = {}
        for field in form.find_all('input', {'type': 'hidden'}):
            name = field.get('name')
            if name:
                data[name] = field.get('value', '')
        salt_field = soup.find('input', id='pwdDefaultEncryptSalt')
        salt = salt_field.get('value', '').strip() if salt_field else ''
        if salt:
            data['password'] = encrypt_aes(stu_pwd, salt)
            data.setdefault('lt', '')
            data.setdefault('dllt', 'userNamePasswordLogin')
        else:
            data['password'] = encrypt_rsa(stu_pwd)
            data['encrypted'] = 'true'
            data.setdefault('loginType', '1')
        data['username'] = stu_id
        data.setdefault('_eventId', 'submit')
        data['rememberMe'] = 'true'
        data['submit'] = '登 录'

        action = form.get('action') or login_page.url
        post_url = urljoin(login_page.url, action)
        post_parts = urlsplit(post_url)
        if post_parts.scheme != 'https' or (post_parts.hostname or '').lower() != 'uia.njfu.edu.cn':
            msg = '统一认证表单提交地址异常'
            _safe_print(f'[CAS] {msg}: {_safe_cas_url(post_url)}')
            return {'status': 'error', 'session': None, 'error': msg}

        response = session.post(
            post_url,
            data=data,
            headers={
                'Origin': 'https://uia.njfu.edu.cn',
                'Referer': login_page.url,
                'Content-Type': 'application/x-www-form-urlencoded',
            },
            verify=verify_tls,
            allow_redirects=True,
            timeout=15,
        )
        response = _follow_cas_page_redirects(session, response, verify_tls=verify_tls)
        return _classify_cas_response(session, response, stu_id, stu_pwd, verify_tls=verify_tls)
    except requests.exceptions.SSLError as e:
        error_msg = f'SSL connection error: {str(e)}'
        _safe_print(f'[ERROR] {error_msg}')
        add_log(error_msg, 'warning')
        _safe_print(f'Traceback:\n{traceback.format_exc()}')
        return {'status': 'error', 'session': None, 'error': '统一认证 SSL 连接失败，请检查服务器日志'}
    except requests.exceptions.Timeout as e:
        error_msg = f'Connection timeout: {str(e)}'
        _safe_print(f'[ERROR] {error_msg}')
        add_log(error_msg, 'warning')
        _safe_print(f'Details: {repr(e)}')
        return {'status': 'error', 'session': None, 'error': '连接统一认证超时，请稍后重试'}
    except requests.exceptions.ConnectionError as e:
        error_msg = f'Network connection error: {str(e)}'
        _safe_print(f'[ERROR] {error_msg}')
        add_log(error_msg, 'warning')
        _safe_print(f'Details: {repr(e)}')
        return {'status': 'error', 'session': None, 'error': '无法连接到学校统一认证服务器'}
    except Exception as e:
        error_msg = f'Unknown login error: {str(e)}'
        _safe_print(f'[ERROR] {error_msg}')
        add_log(f'Login failed: {str(e)}', 'error')
        _safe_print(f'Traceback:\n{traceback.format_exc()}')
        return {'status': 'error', 'session': None, 'error': f'登录异常: {str(e)}'}


def uia_login_with_error(stu_id, stu_pwd):
    """Log in through the current NJFU CAS form and return (session, error_message)."""
    result = uia_login_with_result(stu_id, stu_pwd)
    if result.get('status') == 'success':
        return result.get('session'), None
    return None, result.get('error')


def uia_login(stu_id, stu_pwd):
    """Log in through the current NJFU CAS form and return the authenticated session."""
    session, _ = uia_login_with_error(stu_id, stu_pwd)
    return session


def query_grades(session):
    list_url = 'https://jwxt.njfu.edu.cn/jsxsd/kscj/cjcx_list'
    query_data = {'kksj': '', 'kcxz': '', 'kcsx': '', 'kcmc': '', 'xsfs': 'all'}
    try:
        response = session.post(list_url, data=query_data, headers=headers, verify=_jwxt_verify_tls(), timeout=30)
        if response.status_code != 200:
            return []
        soup = BeautifulSoup(response.text, 'html.parser')
        table = soup.find('table', {'id': 'dataList'})
        if not table:
            return []
        grades = []
        rows = table.find_all('tr')[1:]
        for row in rows:
            cols = row.find_all('td')
            if len(cols) < 10:
                continue
            grade_info = {
                '课程编号': cols[2].text.strip(),
                '课程名称': cols[3].text.strip(),
                '成绩': cols[4].text.strip(),
                '学分': cols[6].text.strip() if len(cols) > 6 else '',
                '绩点': cols[8].text.strip() if len(cols) > 8 else '',
                '开课学期': cols[1].text.strip(),
                '课程性质': cols[13].text.strip() if len(cols) > 13 else '',
            }
            grades.append(grade_info)
        return grades
    except Exception as e:
        print(f'查询失败: {e}')
        return []


def get_student_name(session):
    """从个人信息页面获取学生真实姓名"""
    info_url = 'https://jwxt.njfu.edu.cn/jsxsd/grxx/xsxx'
    try:
        res = session.get(info_url, headers=headers, verify=_jwxt_verify_tls(), timeout=10)
        res.encoding = res.apparent_encoding or 'utf-8'
        soup = BeautifulSoup(res.text, 'html.parser')
        table = soup.find('table', {'id': 'xjkpTable'})
        if table:
            for td in table.find_all('td'):
                if '姓名' == td.text.strip():
                    name_td = td.find_next_sibling('td')
                    if name_td:
                        raw_name = name_td.text.strip()
                        clean_name = raw_name.replace('\xa0', '').strip()
                        if clean_name:
                            return clean_name
        return None
    except Exception as e:
        print(f'获取姓名失败: {e}')
        return None


def add_log(message, level='info'):
    """添加日志"""
    with log_lock:
        log_entry = {
            'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'message': message,
            'level': level
        }
        try:
            with _db_session() as conn:
                conn.execute(
                    'INSERT INTO logs(created_at, value) VALUES(?, ?)',
                    (log_entry['time'], _encrypt_json(log_entry))
                )
                conn.execute(
                    'DELETE FROM logs WHERE id NOT IN (SELECT id FROM logs ORDER BY id DESC LIMIT 500)'
                )
        except Exception as e:
            print(f"写入日志失败: {e}")


def update_status():
    """更新监控状态"""
    try:
        with status_lock:
            snapshot = json.loads(json.dumps(monitor_status, ensure_ascii=False))
        _secure_set_kv('monitor_status', snapshot)
    except Exception as e:
        print(f"写入状态失败: {e}")


def _parse_number(value):
    """从字符串中提取数字（支持 '2.0'/'2.0(必修)'/'\n2.0' 等）"""
    if value is None:
        return 0.0
    s = str(value).strip()
    if not s:
        return 0.0
    m = re.search(r'(\d+(?:\.\d+)?)', s)
    if not m:
        return 0.0
    try:
        return float(m.group(1))
    except Exception:
        return 0.0


def _gpa_from_score(score):
    """当绩点字段缺失/为空时，按分数换算绩点（与前端估算器一致）"""
    s = _parse_number(score)
    if s >= 95:
        return 4.5
    if s >= 90:
        return 4.0
    if s >= 85:
        return 3.5
    if s >= 80:
        return 3.0
    if s >= 75:
        return 2.5
    if s >= 70:
        return 2.0
    if s >= 65:
        return 1.5
    if s >= 60:
        return 1.0
    return 0.0


def calculate_total_credits(grades):
    """计算总学分"""
    total_credits = 0.0
    for grade in grades:
        try:
            credit = _parse_number(grade.get('学分'))
            if credit > 0:
                total_credits += credit
        except Exception:
            continue
    return round(total_credits, 1)


def calculate_gpa(grades):
    """计算GPA"""
    total_credits = 0.0
    total_grade_points = 0.0
    for grade in grades:
        try:
            credit = _parse_number(grade.get('学分'))
            if credit <= 0:
                continue
            raw_gpa = _parse_number(grade.get('绩点'))
            gpa = raw_gpa if raw_gpa > 0 else _gpa_from_score(grade.get('成绩'))
            if gpa <= 0:
                continue
            total_credits += credit
            total_grade_points += credit * gpa
        except Exception:
            continue
    if total_credits > 0:
        return round(total_grade_points / total_credits, 2)
    return 0.0


def calculate_avg_score(grades):
    """计算加权平均分"""
    total_credits = 0.0
    total_score_weight = 0.0
    for grade in grades:
        try:
            credit = _parse_number(grade.get('学分'))
            if credit <= 0:
                continue
            score = _parse_number(grade.get('成绩'))
            if score <= 0:
                gpa = _parse_number(grade.get('绩点'))
                if gpa >= 4.5:
                    score = 95
                elif gpa >= 4.0:
                    score = 90
                elif gpa >= 3.5:
                    score = 85
                elif gpa >= 3.0:
                    score = 80
                elif gpa >= 2.5:
                    score = 75
                elif gpa >= 2.0:
                    score = 70
                elif gpa >= 1.5:
                    score = 65
                elif gpa >= 1.0:
                    score = 60
                else:
                    continue
            total_credits += credit
            total_score_weight += credit * score
        except Exception:
            continue
    if total_credits > 0:
        return round(total_score_weight / total_credits, 2)
    return 0.0


def get_current_semester(grades):
    """从成绩列表中获取当前学期（最新的学期）"""
    semesters = set()
    for grade in grades:
        semester = grade.get('开课学期')
        if semester:
            semesters.add(semester)
    if not semesters:
        now = datetime.now()
        year = now.year
        month = now.month
        if 2 <= month <= 7:
            return f"{year - 1}-{year}-2"
        elif month >= 8:
            return f"{year}-{year + 1}-1"
        else:
            return f"{year - 1}-{year}-1"
    return sorted(semesters)[-1]


def calculate_semester_stats(grades, semester):
    """计算指定学期的统计数据"""
    semester_grades = [g for g in grades if g.get('开课学期') == semester]
    if not semester_grades:
        return {
            'semester': semester,
            'course_count': 0,
            'total_credits': 0,
            'gpa': 0,
            'avg_score': 0
        }
    return {
        'semester': semester,
        'course_count': len(semester_grades),
        'total_credits': calculate_total_credits(semester_grades),
        'gpa': calculate_gpa(semester_grades),
        'avg_score': calculate_avg_score(semester_grades)
    }


def _render_email_html(title, paragraphs=None, *, preheader=None, highlight=None, footer=None):
    """渲染 HTML 邮件内容（尽量兼容大多数邮箱客户端）。"""
    paragraphs = paragraphs or []
    safe_title = html_escape(str(title or '').strip())
    safe_preheader = html_escape(str(preheader or '').strip())
    safe_footer = html_escape(str(footer or '南京林业大学成绩监控系统').strip())

    parts = []
    for p in paragraphs:
        if p is None:
            continue
        text = str(p).strip()
        if not text:
            continue
        safe = html_escape(text).replace('\n', '<br>')
        parts.append(f'<p style="margin:0 0 12px 0; font-size:14px; line-height:1.7; color:#111827;">{safe}</p>')

    highlight_html = ''
    if highlight is not None and str(highlight).strip() != '':
        safe_hl = html_escape(str(highlight).strip())
        highlight_html = f"""
<div style="margin:14px 0 16px 0; padding:14px 16px; border:1px solid #e5e7eb; border-radius:12px; background:#f9fafb;">
    <div style="font-size:12px; color:#6b7280; margin-bottom:6px;">随机码</div>
    <div style="font-size:22px; letter-spacing:1px; font-weight:700; color:#111827; font-family:ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, Liberation Mono, Courier New, monospace;">{safe_hl}</div>
</div>
""".strip()

    content_html = ''.join(parts) if parts else '<p style="margin:0; font-size:14px; line-height:1.7; color:#111827;">通知内容</p>'
    return f"""<!doctype html>
<html lang="zh-CN">
    <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>{safe_title}</title>
    </head>
    <body style="margin:0; padding:0; background:#f3f4f6;">
        <div style="display:none; max-height:0; overflow:hidden; opacity:0; color:#f3f4f6;">{safe_preheader}</div>
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f3f4f6;">
            <tr>
                <td align="center" style="padding:28px 12px;">
                    <table role="presentation" width="600" cellspacing="0" cellpadding="0" style="width:600px; max-width:600px; background:#ffffff; border:1px solid #e5e7eb; border-radius:14px; overflow:hidden;">
                        <tr>
                            <td style="padding:16px 22px; background:#111827; color:#ffffff;">
                                <div style="font-size:12px; line-height:1.4; opacity:0.9;">南京林业大学成绩监控系统</div>
                                <div style="font-size:18px; line-height:1.4; font-weight:700; margin-top:2px;">{safe_title}</div>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding:18px 22px;">
                                {highlight_html}
                                {content_html}
                            </td>
                        </tr>
                        <tr>
                            <td style="padding:14px 22px; border-top:1px solid #f0f2f5; font-size:12px; line-height:1.6; color:#6b7280;">
                                {safe_footer}
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
</html>"""


def _render_grade_email_html(*, student_name, course, old_gpa, new_gpa, total_courses, current_semester=None, semester_stats=None, notify_time=None):
    """渲染“新成绩通知”的美观 HTML 邮件（结构化信息，避免正文重复签名）。"""
    notify_time = notify_time or datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    course_name = str(course.get('课程名称', '') or '').strip()
    course_code = str(course.get('课程编号', '') or '').strip()
    semester = str(course.get('开课学期', '') or '').strip()
    score = str(course.get('成绩', '') or '').strip()
    credit = str(course.get('学分', '') or '').strip()
    course_gpa = str(course.get('绩点', '') or '').strip()
    delta = float(new_gpa) - float(old_gpa)
    if delta > 0:
        delta_text = f"+{delta:.2f}"
        delta_color = '#16a34a'
        trend = '上升'
    elif delta < 0:
        delta_text = f"{delta:.2f}"
        delta_color = '#dc2626'
        trend = '下降'
    else:
        delta_text = f"{delta:.2f}"
        delta_color = '#111827'
        trend = '持平'
    safe_student = html_escape(str(student_name or '').strip())
    safe_title = html_escape(f"新成绩通知 - {course_name}" if course_name else "新成绩通知")
    preheader = html_escape(f"{course_name}：{score}" if course_name and score else "您有新的成绩已出")
    semester_stats = semester_stats or {}
    sem_label = str(current_semester or '').strip() or '—'
    semester_course_count = int(semester_stats.get('course_count') or 0)
    semester_total_credits = semester_stats.get('total_credits', 0) or 0
    semester_gpa = float(semester_stats.get('gpa') or 0)
    semester_avg_score = float(semester_stats.get('avg_score') or 0)

    def _row(label, value):
        return f"""<tr>
    <td style=\"padding:10px 0; color:#6b7280; font-size:13px; width:120px; vertical-align:top;\">{html_escape(label)}</td>
    <td style=\"padding:10px 0; color:#111827; font-size:14px; font-weight:600;\">{html_escape(value or '—')}</td>
</tr>"""

    info_rows = "".join([
        _row('课程名称', course_name),
        _row('课程编号', course_code),
        _row('开课学期', semester),
        _row('成绩', score),
        _row('学分', credit),
        _row('绩点', course_gpa),
    ])
    return f"""<!doctype html>
<html lang=\"zh-CN\">
    <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>{safe_title}</title>
    </head>
    <body style="margin:0; padding:0; background:#f3f4f6;">
        <div style="display:none; max-height:0; overflow:hidden; opacity:0; color:#f3f4f6;">{preheader}</div>
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f3f4f6;">
            <tr>
                <td align="center" style="padding:28px 12px;">
                    <table role="presentation" width="600" cellspacing="0" cellpadding="0" style="width:600px; max-width:600px; background:#ffffff; border:1px solid #e5e7eb; border-radius:14px; overflow:hidden;">
                        <tr>
                            <td style="padding:16px 22px; background:#0f172a; color:#ffffff;">
                                <div style="font-size:12px; line-height:1.4; opacity:0.9;">南京林业大学成绩监控系统</div>
                                <div style="font-size:18px; line-height:1.4; font-weight:700; margin-top:2px;">{safe_title}</div>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding:18px 22px;">
                                <p style="margin:0 0 14px 0; font-size:14px; line-height:1.7; color:#111827;">您好，{safe_student}：</p>

                                <div style="margin:0 0 14px 0; padding:14px 16px; border:1px solid #e5e7eb; border-radius:12px; background:#ffffff;">
                                    <div style="font-size:12px; color:#6b7280; margin-bottom:6px;">课程信息</div>
                                    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;">
                                        {info_rows}
                                    </table>
                                </div>

                                <div style="margin:0 0 14px 0; padding:14px 16px; border:1px solid #e5e7eb; border-radius:12px; background:#f9fafb;">
                                    <div style="font-size:12px; color:#6b7280; margin-bottom:8px;">GPA 变化</div>
                                    <div style="font-size:14px; line-height:1.7; color:#111827;">
                                        <div>出分前：<b>{old_gpa:.2f}</b></div>
                                        <div>出分后：<b>{new_gpa:.2f}</b></div>
                                        <div>变化：<b style="color:{delta_color};">{html_escape(delta_text)}</b>（{html_escape(trend)}）</div>
                                    </div>
                                </div>

                                <div style="margin:0 0 14px 0; padding:14px 16px; border:1px solid #667eea; border-radius:12px; background:#eff6ff;">
                                    <div style="font-size:12px; color:#3b82f6; margin-bottom:8px;"> 本学期统计（{html_escape(str(sem_label))}）</div>
                                    <div style="font-size:14px; line-height:1.7; color:#111827;">
                                        <div>本学期课程：<b>{int(semester_course_count)}</b> 门</div>
                                        <div>本学期学分：<b>{html_escape(str(semester_total_credits))}</b></div>
                                        <div>本学期GPA：<b style="color:#667eea;">{semester_gpa:.2f}</b></div>
                                        <div>本学期平均分：<b style="color:#667eea;">{semester_avg_score:.2f}</b></div>
                                    </div>
                                </div>

                                <div style="margin:0 0 14px 0; padding:14px 16px; border:1px solid #e5e7eb; border-radius:12px; background:#ffffff;">
                                    <div style="font-size:12px; color:#6b7280; margin-bottom:8px;">统计</div>
                                    <div style="font-size:14px; line-height:1.7; color:#111827;">已出成绩课程数：<b>{int(total_courses)}</b></div>
                                </div>

                                <p style="margin:0; font-size:12px; line-height:1.6; color:#6b7280;">通知时间：{html_escape(str(notify_time))}</p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding:14px 22px; border-top:1px solid #f0f2f5; font-size:12px; line-height:1.6; color:#6b7280;">
                                南京林业大学成绩监控系统
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
</html>"""


def _text_to_paragraphs(text):
    text = (text or '').strip()
    if not text:
        return []
    return [p.strip() for p in text.split('\n\n') if p.strip()]


def send_email_notification(to_email, subject, body, html_body=None):
    """发送邮件通知（SMTP可配置）"""
    try:
        smtp_cfg = _get_smtp_config()
        if not smtp_cfg.get('smtp_enabled', False):
            print(' 邮件通知未启用（smtp_enabled=false）')
            return False
        if not smtp_cfg.get('smtp_server') or not smtp_cfg.get('smtp_port'):
            print(' 邮件通知配置不完整：缺少 smtp_server/smtp_port')
            return False
        if not smtp_cfg.get('smtp_password'):
            print(' 邮件通知配置不完整：缺少 smtp_password')
            return False
        if not smtp_cfg.get('sender_email'):
            print(' 邮件通知配置不完整：缺少 sender_email')
            return False
        msg = EmailMessage()
        msg["From"] = smtp_cfg['sender_email']
        msg["To"] = to_email
        msg["Subject"] = subject
        plain_text = body or ''
        msg.set_content(plain_text)
        if html_body is None:
            html_body = _render_email_html(
                subject,
                _text_to_paragraphs(plain_text),
                preheader='成绩监控系统通知',
            )
        msg.add_alternative(html_body, subtype='html')
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(smtp_cfg['smtp_server'], smtp_cfg['smtp_port'], timeout=15, context=context) as smtp:
            smtp.login(smtp_cfg.get('smtp_username', ''), smtp_cfg['smtp_password'])
            smtp.send_message(msg)
        print(f' 邮件通知发送成功: {to_email}')
        return True
    except Exception as e:
        print(f' 邮件通知发送失败: {e}')
        return False


def send_wechat_notification(webhook_url, new_grade, old_gpa, new_gpa, total_courses, current_semester=None, semester_stats=None):
    """发送企业微信通知"""
    if not webhook_url:
        return False
    if not _valid_wechat_webhook(webhook_url):
        print(' 企业微信通知跳过: webhook_url不是企业微信官方机器人地址')
        return False
    grade_value = new_grade['成绩']
    credit = new_grade['学分']
    gpa = new_grade['绩点']
    course_name = new_grade['课程名称']
    course_code = new_grade['课程编号']
    semester = new_grade['开课学期']
    semester_stats = semester_stats or {}
    sem_label = str(current_semester or '').strip() or '—'
    semester_course_count = int(semester_stats.get('course_count') or 0)
    semester_total_credits = semester_stats.get('total_credits', 0) or 0
    semester_gpa = float(semester_stats.get('gpa') or 0)
    semester_avg_score = float(semester_stats.get('avg_score') or 0)
    gpa_change = new_gpa - old_gpa
    gpa_change_text = f"+{gpa_change:.2f}" if gpa_change > 0 else f"{gpa_change:.2f}"
    if gpa_change > 0:
        trend = "上升"
    elif gpa_change < 0:
        trend = "下降"
    else:
        trend = "持平"
    content = f""" **新成绩通知**

 **课程信息**
课程名称：{course_name}
课程编号：{course_code}
开课学期：{semester}

 **成绩详情**
成绩：{grade_value}
学分：{credit}
绩点：{gpa}

 **GPA变化**
出分前：{old_gpa:.2f}
出分后：{new_gpa:.2f}
变化：{gpa_change_text} ({trend})

 **本学期统计（{sem_label}）**
本学期课程：{semester_course_count}门
本学期学分：{semester_total_credits}
本学期GPA：{semester_gpa:.2f}
本学期平均分：{semester_avg_score:.2f}

 **统计信息**
已出成绩课程数：{total_courses}

 通知时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
    data = {
        "msgtype": "markdown",
        "markdown": {
            "content": content
        }
    }
    try:
        response = requests.post(webhook_url, json=data, timeout=10)
        if response.status_code == 200:
            print(' 企业微信通知发送成功')
            return True
        else:
            print(f' 企业微信通知发送失败: {response.status_code}')
            return False
    except Exception as e:
        print(f' 发送企业微信通知失败: {e}')
        return False


def send_telegram_notification(bot_token, chat_id, new_grade, old_gpa, new_gpa, total_courses, current_semester=None, semester_stats=None, student_name=None):
    """发送Telegram通知"""
    if not bot_token or not chat_id:
        print(' Telegram通知跳过: bot_token或chat_id为空')
        return False
    if not _valid_telegram_config(bot_token, chat_id):
        print(' Telegram通知跳过: bot_token或chat_id格式不正确')
        return False
    grade_value = new_grade['成绩']
    credit = new_grade['学分']
    gpa = new_grade['绩点']
    course_name = new_grade['课程名称']
    course_code = new_grade['课程编号']
    semester = new_grade['开课学期']
    semester_stats = semester_stats or {}
    sem_label = str(current_semester or '').strip() or '—'
    semester_course_count = int(semester_stats.get('course_count') or 0)
    semester_total_credits = semester_stats.get('total_credits', 0) or 0
    semester_gpa = float(semester_stats.get('gpa') or 0)
    semester_avg_score = float(semester_stats.get('avg_score') or 0)
    gpa_change = new_gpa - old_gpa
    gpa_change_text = f"+{gpa_change:.2f}" if gpa_change > 0 else f"{gpa_change:.2f}"
    if gpa_change > 0:
        trend = "上升"
    elif gpa_change < 0:
        trend = "下降"
    else:
        trend = "持平"
    student_line = f"{student_name}\n\n" if student_name else ""
    message = f"""🎓 新成绩通知

{student_line}\
📚 课程信息
课程名称：{course_name}
课程编号：{course_code}
开课学期：{semester}

📊 成绩详情
成绩：{grade_value}
学分：{credit}
绩点：{gpa}

 GPA变化
出分前：{old_gpa:.2f}
出分后：{new_gpa:.2f}
变化：{gpa_change_text} ({trend})

📈 本学期统计（{sem_label}）
本学期课程：{semester_course_count}门
本学期学分：{semester_total_credits}
本学期GPA：{semester_gpa:.2f}
本学期平均分：{semester_avg_score:.2f}

📝 统计信息
已出成绩课程数：{total_courses}

⏰ 通知时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"""
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    data = {
        "chat_id": chat_id,
        "text": message
    }
    try:
        response = requests.post(url, json=data, timeout=10)
        if response.status_code == 200:
            print(' Telegram通知发送成功')
            return True
        else:
            print(f' Telegram通知发送失败: {response.status_code} - {response.text}')
            return False
    except Exception as e:
        print(f' 发送Telegram通知失败: {e}')
        return False


def check_account_grades():
    """检查账号成绩"""
    global _last_bg_login_attempt
    account = _load_account()
    if not account:
        return
    name = account.get('name', account.get('stu_id', ''))
    try:
        print(f'\n[{name}] 开始检查成绩...')
        saved_session = load_session_cookies()
        current_grades = query_grades(saved_session) if saved_session.cookies else []
        if current_grades:
            save_session_cookies(saved_session)
            with status_lock:
                monitor_status['auth_required'] = False
                monitor_status['auth_message'] = ''
        else:
            # Step 1: try silent SSO ticket renewal via persisted CASTGC/CAS_DEVICE (no password, no SMS).
            sso_session = load_session_cookies()
            try:
                verify_tls = _jwxt_verify_tls()
                sso_resp = sso_session.get(uia_url, verify=verify_tls, allow_redirects=True, timeout=15)
                sso_resp = _follow_cas_page_redirects(sso_session, sso_resp, verify_tls=verify_tls)
                sso_host = (urlparse(sso_resp.url).hostname or '').lower()
                if sso_resp.status_code == 200 and sso_host != 'uia.njfu.edu.cn':
                    current_grades = query_grades(sso_session)
                    if current_grades:
                        save_session_cookies(sso_session)
                        with status_lock:
                            monitor_status['auth_required'] = False
                            monitor_status['auth_message'] = ''
                        print(f' [{name}] 静默 SSO 续期成功')
            except Exception as sso_err:
                _safe_print(f'[CAS] Silent SSO refresh failed: {type(sso_err).__name__}')

        if not current_grades:
            # Step 2: avoid spamming password+2FA logins every cycle when auth_required is already set.
            with status_lock:
                already_required = monitor_status.get('auth_required', False)
            now_ts = time.time()
            if already_required and (now_ts - _last_bg_login_attempt) < BG_REAUTH_RETRY_SECONDS:
                return
            _last_bg_login_attempt = now_ts
            reauth_session = load_session_cookies()
            res = uia_login_with_result(
                account['stu_id'],
                account['stu_pwd'],
                base_session=reauth_session,
                allow_sso_reuse=True,
            )
            if res.get('status') in ('2fa', 'device_trust'):
                msg = res.get('error') or '需要重新登录并完成二次验证'
                with status_lock:
                    was_required = monitor_status.get('auth_required', False)
                    monitor_status['auth_required'] = True
                    monitor_status['auth_message'] = msg
                if not was_required:
                    print(f' [{name}] {msg}，请前往 Web 登录页重新验证')
                    add_log(f'{name} 会话已失效，{msg}，请重新登录完成验证', 'warning')
                update_status()
                return
            if res.get('status') != 'success' or not res.get('session'):
                login_error = res.get('error') or ''
                detail = f'（{login_error}）' if login_error else ''
                print(f' [{name}] 登录失败{detail}')
                add_log(f'{name} 登录失败{detail}', 'warning')
                return
            jwxt_session = res['session']
            current_grades = query_grades(jwxt_session)
            if not current_grades:
                print(f' [{name}] 获取成绩失败')
                add_log(f'{name} 获取成绩失败', 'warning')
                return
            save_session_cookies(jwxt_session)
            with status_lock:
                monitor_status['auth_required'] = False
                monitor_status['auth_message'] = ''
        print(f' [{name}] 成功获取成绩，共 {len(current_grades)} 门课程')
        existing_daily_grades = load_account_daily_grades()
        current_semester = get_current_semester(current_grades)
        semester_stats = calculate_semester_stats(current_grades, current_semester)
        with status_lock:
            monitor_status['total_courses'] = len(current_grades)
            monitor_status['current_gpa'] = calculate_gpa(current_grades)
            monitor_status['total_credits'] = calculate_total_credits(current_grades)
            monitor_status['today_new_count'] = len(existing_daily_grades)
            monitor_status['last_check_time'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            monitor_status['current_semester'] = current_semester
            monitor_status['semester_gpa'] = semester_stats['gpa']
            monitor_status['semester_avg_score'] = semester_stats['avg_score']
        history = load_account_history()
        if not history:
            save_account_history(current_grades)
            print(f' [{name}] 初始化历史记录完成（首次抓取不推送通知）')
            add_log(f'{name} 首次抓取完成，已初始化历史记录（不推送旧成绩）', 'info')
            update_status()
            return
        new_courses = []
        for grade in current_grades:
            course_code = _safe_course_key(grade, len(new_courses))
            if course_code not in history:
                new_courses.append(grade)
                print(f'[{name}] 发现新成绩: {grade["课程名称"]} - {grade["成绩"]}')
                add_log(f'{name} 发现新成绩: {grade["课程名称"]} - {grade["成绩"]}', 'success')
        if new_courses:
            old_history_grades = list(history.values())
            old_gpa = calculate_gpa(old_history_grades)
            new_gpa = calculate_gpa(current_grades)
            print(f'[{name}] GPA变化: {old_gpa:.2f} 到 {new_gpa:.2f}')
            daily_grades = load_account_daily_grades()
            daily_grades.extend(new_courses)
            save_account_daily_grades(daily_grades)
            monitor_status['today_new_count'] = len(daily_grades)
            notifications = account.get('notifications', {})
            for new_grade in new_courses:
                notify_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                if notifications.get('email_enabled', False) and account.get('email'):
                    grade_score = str(new_grade.get('成绩', '')).strip()
                    course_name = str(new_grade.get('课程名称', '')).strip()
                    subject = f"{grade_score}-新成绩通知 - {course_name}"
                    body = (
                        f"您好，{name}：\n\n"
                        f"您有新的成绩已出：\n\n"
                        f"课程名称：{new_grade.get('课程名称','')}\n"
                        f"课程编号：{new_grade.get('课程编号','')}\n"
                        f"开课学期：{new_grade.get('开课学期','')}\n"
                        f"成绩：{new_grade.get('成绩','')}\n"
                        f"学分：{new_grade.get('学分','')}\n"
                        f"绩点：{new_grade.get('绩点','')}\n\n"
                        f"GPA变化：{old_gpa:.2f} 到 {new_gpa:.2f}\n\n"
                        f"本学期统计（{current_semester}）\n"
                        f"本学期课程：{semester_stats.get('course_count', 0)}门\n"
                        f"本学期学分：{semester_stats.get('total_credits', 0)}\n"
                        f"本学期GPA：{float(semester_stats.get('gpa', 0) or 0):.2f}\n"
                        f"本学期平均分：{float(semester_stats.get('avg_score', 0) or 0):.2f}\n\n"
                        f"已出成绩课程数：{len(current_grades)}\n\n"
                        f"通知时间：{notify_time}\n\n"
                        f"---\n南京林业大学成绩监控系统"
                    )
                    html_body = _render_grade_email_html(
                        student_name=name,
                        course=new_grade,
                        old_gpa=old_gpa,
                        new_gpa=new_gpa,
                        total_courses=len(current_grades),
                        current_semester=current_semester,
                        semester_stats=semester_stats,
                        notify_time=notify_time,
                    )
                    send_email_notification(account['email'], subject, body, html_body=html_body)
                if notifications.get('wechat_enabled', False) and notifications.get('wechat_webhook'):
                    send_wechat_notification(
                        notifications['wechat_webhook'],
                        new_grade, old_gpa, new_gpa, len(current_grades),
                        current_semester=current_semester,
                        semester_stats=semester_stats
                    )
                if notifications.get('telegram_enabled', False) and notifications.get('telegram_bot_token'):
                    send_telegram_notification(
                        notifications['telegram_bot_token'],
                        notifications.get('telegram_chat_id', ''),
                        new_grade, old_gpa, new_gpa, len(current_grades),
                        current_semester=current_semester,
                        semester_stats=semester_stats,
                        student_name=name
                    )
            save_account_history(current_grades)
            print(f' [{name}] 已更新历史记录')
        else:
            print(f'[{name}] 无新成绩')
            add_log(f'{name} 检查完成，共{len(current_grades)}门课程，无新成绩', 'info')
        update_status()
    except Exception as e:
        error_msg = f'[{name}] 检查成绩时发生错误: {str(e)}'
        print(f' {error_msg}')
        add_log(f'{name} 检查成绩失败: {str(e)}', 'error')
        print(f'详细错误堆栈:\n{traceback.format_exc()}')


def is_daily_report_enabled():
    system_config = load_system_config() or {}
    system_daily_enabled = system_config.get('daily_report_enabled', True) is not False
    account = _load_account() or {}
    account_daily_enabled = account.get('daily_report_enabled', True) is not False
    return bool(system_daily_enabled and account_daily_enabled)


def send_daily_summary():
    """发送每日成绩汇总"""
    account = _load_account()
    if not account:
        return
    name = account.get('name', account['stu_id'])
    daily_grades = load_account_daily_grades()
    history = load_account_history()
    all_grades = list(history.values())
    current_gpa = calculate_gpa(all_grades)
    current_avg_score = calculate_avg_score(all_grades)
    total_courses = len(all_grades)
    new_count = len(daily_grades)
    current_semester = get_current_semester(all_grades)
    semester_stats = calculate_semester_stats(all_grades, current_semester)
    gpa_change = 0.0
    if new_count > 0:
        grades_without_new = [g for g in all_grades if g['课程编号'] not in [dg['课程编号'] for dg in daily_grades]]
        old_gpa = calculate_gpa(grades_without_new) if grades_without_new else 0.0
        gpa_change = current_gpa - old_gpa
    today = datetime.now().strftime('%Y年%m月%d日')
    if new_count > 0:
        course_list = '、'.join([f"{g['课程名称']}({g['成绩']})" for g in daily_grades])
    else:
        course_list = '无'
    if gpa_change > 0:
        gpa_text = f"{current_gpa:.2f} (↑{gpa_change:.2f})"
    elif gpa_change < 0:
        gpa_text = f"{current_gpa:.2f} (↓{abs(gpa_change):.2f})"
    else:
        gpa_text = f"{current_gpa:.2f}"
    notifications = account.get('notifications', {})
    if notifications.get('email_enabled', False) and account.get('email'):
        subject = f" {today}成绩日报"
        body = f"""您好，{name}：

今日成绩汇总：

 整体统计
今日新增：{new_count}门
总计课程：{total_courses}门
累计GPA：{gpa_text}
累计平均分：{current_avg_score:.2f}

 本学期统计（{current_semester}）
本学期课程：{semester_stats['course_count']}门
本学期学分：{semester_stats['total_credits']}
本学期GPA：{semester_stats['gpa']:.2f}
本学期平均分：{semester_stats['avg_score']:.2f}

 今日新增课程
{course_list}

---
南京林业大学成绩监控系统
{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"""
        course_rows = ''
        if new_count > 0:
            for grade in daily_grades:
                course_rows += f"""<tr>
    <td style="padding:10px 0; color:#111827; font-size:14px;">{html_escape(grade['课程名称'])}</td>
    <td style="padding:10px 0; color:#111827; font-size:14px; font-weight:600;">{html_escape(str(grade['成绩']))}</td>
    <td style="padding:10px 0; color:#6b7280; font-size:13px;">{html_escape(str(grade['学分']))}</td>
</tr>"""
        else:
            course_rows = '<tr><td colspan="3" style="padding:10px 0; color:#6b7280; font-size:13px;">今日无新增课程</td></tr>'
        html_body = f"""<!doctype html>
<html lang="zh-CN">
    <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>{html_escape(subject)}</title>
    </head>
    <body style="margin:0; padding:0; background:#f3f4f6;">
        <div style="display:none; max-height:0; overflow:hidden; opacity:0; color:#f3f4f6;">今日新增{new_count}门，总计{total_courses}门</div>
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f3f4f6;">
            <tr>
                <td align="center" style="padding:28px 12px;">
                    <table role="presentation" width="600" cellspacing="0" cellpadding="0" style="width:600px; max-width:600px; background:#ffffff; border:1px solid #e5e7eb; border-radius:14px; overflow:hidden;">
                        <tr>
                            <td style="padding:16px 22px; background:#0f172a; color:#ffffff;">
                                <div style="font-size:12px; line-height:1.4; opacity:0.9;">南京林业大学成绩监控系统</div>
                                <div style="font-size:18px; line-height:1.4; font-weight:700; margin-top:2px;"> {html_escape(today)}成绩日报</div>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding:18px 22px;">
                                <p style="margin:0 0 14px 0; font-size:14px; line-height:1.7; color:#111827;">您好，{html_escape(name)}：</p>

                                <div style="margin:0 0 14px 0; padding:14px 16px; border:1px solid #e5e7eb; border-radius:12px; background:#f9fafb;">
                                    <div style="font-size:12px; color:#6b7280; margin-bottom:8px;"> 整体统计</div>
                                    <div style="font-size:14px; line-height:1.7; color:#111827;">
                                        <div>今日新增：<b style="color:#3b82f6;">{new_count}</b> 门</div>
                                        <div>总计课程：<b>{total_courses}</b> 门</div>
                                        <div>累计GPA：<b>{html_escape(gpa_text)}</b></div>
                                        <div>累计平均分：<b>{current_avg_score:.2f}</b></div>
                                    </div>
                                </div>

                                <div style="margin:0 0 14px 0; padding:14px 16px; border:1px solid #667eea; border-radius:12px; background:#eff6ff;">
                                    <div style="font-size:12px; color:#3b82f6; margin-bottom:8px;"> 本学期统计（{html_escape(current_semester)}）</div>
                                    <div style="font-size:14px; line-height:1.7; color:#111827;">
                                        <div>本学期课程：<b>{semester_stats['course_count']}</b> 门</div>
                                        <div>本学期学分：<b>{semester_stats['total_credits']}</b></div>
                                        <div>本学期GPA：<b style="color:#667eea;">{semester_stats['gpa']:.2f}</b></div>
                                        <div>本学期平均分：<b style="color:#667eea;">{semester_stats['avg_score']:.2f}</b></div>
                                    </div>
                                </div>

                                <div style="margin:0 0 14px 0; padding:14px 16px; border:1px solid #e5e7eb; border-radius:12px; background:#ffffff;">
                                    <div style="font-size:12px; color:#6b7280; margin-bottom:8px;"> 今日新增课程</div>
                                    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;">
                                        {course_rows}
                                    </table>
                                </div>

                                <p style="margin:0; font-size:12px; line-height:1.6; color:#6b7280;">日报时间：{html_escape(datetime.now().strftime('%Y-%m-%d %H:%M:%S'))}</p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding:14px 22px; border-top:1px solid #f0f2f5; font-size:12px; line-height:1.6; color:#6b7280;">
                                南京林业大学成绩监控系统
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
</html>"""
        send_email_notification(account['email'], subject, body, html_body=html_body)
        print(f' [{name}] 每日汇总邮件已发送')
        add_log(f'{name} 每日汇总已发送：今日+{new_count}门', 'success')
    if notifications.get('wechat_enabled', False) and notifications.get('wechat_webhook') and _valid_wechat_webhook(notifications.get('wechat_webhook')):
        content = (
            f"📅 **{today}成绩日报**\n\n"
            f"📊 **整体统计**\n"
            f"今日新增：+{new_count}门 | 总计：{total_courses}门\n"
            f"累计GPA：**{gpa_text}**\n"
            f"累计平均分：{current_avg_score:.2f}\n\n"
            f"📅 **本学期统计（{current_semester}）**\n"
            f"课程：{semester_stats['course_count']}门 | 学分：{semester_stats['total_credits']}\n"
            f"GPA：**{semester_stats['gpa']:.2f}** | 平均分：**{semester_stats['avg_score']:.2f}**\n\n"
            f"📚 今日新增：{course_list}"
        )
        data = {
            "msgtype": "markdown",
            "markdown": {
                "content": content
            }
        }
        try:
            response = requests.post(notifications['wechat_webhook'], json=data, timeout=10)
            if response.status_code == 200:
                print(f' [{name}] 企业微信每日汇总发送成功')
                add_log(f'{name} 企业微信每日汇总已发送：今日+{new_count}门', 'success')
        except Exception as e:
            print(f' [{name}] 企业微信每日汇总发送失败: {e}')
    if notifications.get('telegram_enabled', False) and notifications.get('telegram_bot_token') and _valid_telegram_config(notifications.get('telegram_bot_token', ''), notifications.get('telegram_chat_id', '')):
        tg_token = notifications['telegram_bot_token']
        tg_chat_id = notifications.get('telegram_chat_id', '')
        tg_message = f"""📅 {today}成绩日报

📊 整体统计
今日新增：+{new_count}门 | 总计：{total_courses}门
累计GPA：{gpa_text}
累计平均分：{current_avg_score:.2f}

📈 本学期统计（{current_semester}）
课程：{semester_stats['course_count']}门 | 学分：{semester_stats['total_credits']}
GPA：{semester_stats['gpa']:.2f} | 平均分：{semester_stats['avg_score']:.2f}

📚 今日新增：{course_list}

⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"""
        try:
            resp = requests.post(
                f'https://api.telegram.org/bot{tg_token}/sendMessage',
                json={'chat_id': tg_chat_id, 'text': tg_message},
                timeout=10
            )
            if resp.status_code == 200:
                print(f' [{name}] Telegram每日汇总发送成功')
                add_log(f'{name} Telegram每日汇总已发送：今日+{new_count}门', 'success')
            else:
                print(f' [{name}] Telegram每日汇总发送失败: {resp.status_code} - {resp.text}')
        except Exception as e:
            print(f' [{name}] Telegram每日汇总发送失败: {e}')


def check_daily_push():
    """检查并发送每日推送（22:00）"""
    now = datetime.now()
    today = now.strftime('%Y-%m-%d')
    current_time = now.time()
    if (current_time.hour == 22 and current_time.minute <= 1 and
            monitor_status.get('last_daily_push_date') != today):
        print(f'\n[{now.strftime("%Y-%m-%d %H:%M:%S")}] 开始发送每日汇总...')
        if not is_daily_report_enabled():
            print(' 每日报告未启用，跳过发送')
        elif not _load_account():
            print(' 尚未注册监控账号，跳过每日报告')
        else:
            try:
                send_daily_summary()
            except Exception as e:
                print(f' 每日汇总发送失败: {e}')
                add_log(f'每日汇总发送失败: {str(e)}', 'error')
        with status_lock:
            monitor_status['last_daily_push_date'] = today
        update_status()
        print(' 每日汇总发送完成')


def get_check_interval():
    system_config = load_system_config()
    now = datetime.now().time()
    day_start = dt_time(6, 0)
    day_end = dt_time(23, 59)
    is_day = day_start <= now <= day_end
    day_interval = system_config.get('check_interval_day', 60)
    night_interval = system_config.get('check_interval_night', 300)
    return int(day_interval if is_day else night_interval)


def _set_next_check_time(interval_seconds):
    if not interval_seconds or interval_seconds <= 0:
        return
    next_dt = datetime.now() + timedelta(seconds=int(interval_seconds))
    with status_lock:
        monitor_status['next_check_time'] = _format_dt(next_dt)


def monitor_thread():
    """监控线程"""
    global monitor_status
    system_config = load_system_config() or {}
    monitor_status['is_running'] = system_config.get('monitor_enabled', True) is not False
    print('=' * 60)
    print(' 南京林业大学成绩监控系统 v3.0 ')
    print(' 单用户监控 + Web前端 + 多渠道通知 ')
    print('=' * 60)
    account = _load_account()
    if not account:
        print('\n⚠️  等待用户登录...')
        print('访问: http://localhost:7861\n')
    else:
        print(f'\n监控账号: {account.get("name", account.get("stu_id"))}')
        print(f'监控频率: 白天 6:00-24:00 每{get_check_interval()}秒一次')
        if not monitor_status['is_running']:
            print('\n⏸️ 全局监控开关已关闭，监控处于暂停状态')
    if account and not load_account_history():
        print('\n初始化历史记录...')
        check_account_grades()
    print('\n✓ 监控系统启动成功！')
    add_log('监控系统启动', 'success')

    error_count = 0
    max_errors = 5

    def sleep_with_monitor_check(seconds):
        remaining = max(0, int(seconds))
        while remaining > 0:
            cfg = load_system_config() or {}
            if cfg.get('monitor_enabled', True) is False:
                return False
            # 期间配置有变更则立即醒来，使新间隔/开关即刻生效
            if config_wakeup_event.is_set():
                config_wakeup_event.clear()
                return True
            config_wakeup_event.wait(1)
            remaining -= 1
        return True

    while True:
        try:
            cfg = load_system_config() or {}
            monitor_status['is_running'] = cfg.get('monitor_enabled', True) is not False
            account = _load_account()
            if not account:
                time.sleep(5)
                continue
            if not monitor_status['is_running']:
                with status_lock:
                    monitor_status['next_check_time'] = None
                update_status()
                time.sleep(5)
                continue
            check_account_grades()
            error_count = 0
            interval = get_check_interval()
            _set_next_check_time(interval)
            update_status()
            if not sleep_with_monitor_check(interval):
                continue
            check_daily_push()
        except KeyboardInterrupt:
            print('\n\n✓ 监控系统已停止')
            monitor_status['is_running'] = False
            break
        except Exception as e:
            error_count += 1
            print(f'\n监控循环异常 ({error_count}/{max_errors}): {e}')
            add_log(f'监控循环异常: {str(e)}', 'error')
            if error_count >= max_errors:
                print(f'\n连续错误次数过多，监控系统停止')
                add_log(f'连续错误{max_errors}次，监控系统停止', 'error')
                monitor_status['is_running'] = False
                break
            _set_next_check_time(30)
            update_status()
            time.sleep(30)


@app.route('/')
def serve_frontend():
    return send_from_directory(FRONTEND_BUILD_DIR, 'index.html')


@app.route('/<path:path>')
def serve_frontend_paths(path):
    """SPA 路由回退：/dashboard、/settings 等都返回 index.html（静态资源仍正常访问）"""
    if path.startswith('api/'):
        return jsonify({'success': False, 'message': 'Not Found'}), 404
    full_path = os.path.join(FRONTEND_BUILD_DIR, path)
    if os.path.exists(full_path) and os.path.isfile(full_path):
        return send_from_directory(FRONTEND_BUILD_DIR, path)
    return send_from_directory(FRONTEND_BUILD_DIR, 'index.html')


@app.errorhandler(Exception)
def handle_unexpected_error(e):
    """把 Flask 未捕获异常打印到终端（journalctl 可见）"""
    if isinstance(e, HTTPException):
        return e
    print('✗ Flask未捕获异常:')
    _safe_print(traceback.format_exc())
    return jsonify({'success': False, 'message': '服务器内部错误'}), 500


def _complete_login_response(session_obj, stu_id, stu_pwd, challenge_id=None):
    """Finalize login after CAS authentication succeeds, persisting encrypted cookies."""
    global _last_bg_login_attempt
    with account_lock:
        existing_account = _load_account()
        if existing_account is not None and existing_account.get('stu_id') != stu_id:
            if challenge_id:
                _remove_pending_auth(challenge_id)
            session.pop('pending_challenge_id', None)
            add_log('已拦截非绑定账号的登录尝试', 'warning')
            return _already_bound_response()
    grades = query_grades(session_obj)
    if not grades:
        return jsonify({'success': False, 'message': '登录成功但无法获取成绩，请稍后重试'}), 401
    real_name = get_student_name(session_obj)
    with account_lock:
        account = _load_account()
        if account is None:
            account = {
                'id': 1,
                'stu_id': stu_id,
                'stu_pwd': stu_pwd,
                'name': real_name if real_name else stu_id,
                'email': '',
                'notifications': {
                    'email_enabled': True,
                    'wechat_enabled': False,
                    'wechat_webhook': '',
                    'telegram_enabled': False,
                    'telegram_bot_token': '',
                    'telegram_chat_id': ''
                },
                'has_seen_guide': False
            }
            save_account_history(grades)
            add_log(f'监控账号注册成功：{account["name"]}', 'success')
        else:
            if account.get('stu_id') != stu_id:
                if challenge_id:
                    _remove_pending_auth(challenge_id)
                session.pop('pending_challenge_id', None)
                add_log('已拦截非绑定账号的登录尝试', 'warning')
                return _already_bound_response()
            account['stu_pwd'] = stu_pwd
            if real_name:
                account['name'] = real_name
        _save_account(account)
        save_session_cookies(session_obj)
    _last_bg_login_attempt = 0.0
    with status_lock:
        monitor_status['auth_required'] = False
        monitor_status['auth_message'] = ''
    update_status()
    config_wakeup_event.set()
    if challenge_id:
        _remove_pending_auth(challenge_id)
    session.pop('pending_challenge_id', None)
    session['account'] = True
    session['stu_id'] = stu_id
    session.permanent = True
    add_log(f'{account.get("name", stu_id)} 登录成功', 'success')
    return jsonify({
        'success': True,
        'message': '登录成功',
        'user': _public_account(account)
    })


def _handle_cas_result_response(res, stu_id, stu_pwd, existing_challenge_id=None):
    status = res.get('status')
    if status == 'success' and res.get('session'):
        return _complete_login_response(res['session'], stu_id, stu_pwd, challenge_id=existing_challenge_id)
    if status == '2fa':
        two_fa = res['two_fa']
        if existing_challenge_id:
            entry = _get_pending_auth(existing_challenge_id)
            if entry:
                entry.update({'session': res['session'], 'stage': '2fa', 'two_fa': two_fa, 'created_at': time.time()})
                challenge_id = existing_challenge_id
            else:
                challenge_id = _store_pending_auth({'session': res['session'], 'stu_id': stu_id, 'stu_pwd': stu_pwd, 'stage': '2fa', 'two_fa': two_fa})
        else:
            challenge_id = _store_pending_auth({'session': res['session'], 'stu_id': stu_id, 'stu_pwd': stu_pwd, 'stage': '2fa', 'two_fa': two_fa})
        session['pending_challenge_id'] = challenge_id
        return jsonify({
            'success': False,
            'require_2fa': True,
            'challenge_id': challenge_id,
            'message': res.get('error') or '需要完成手机短信二次验证',
            'masked_phone': two_fa.get('phone_masked', ''),
            'phone_prefilled': bool(two_fa.get('phone_prefilled')),
            'phone_readonly': bool(two_fa.get('phone_readonly')),
            'phone_needs_input': not (two_fa.get('phone_prefilled') and two_fa.get('phone_readonly')),
        })
    if status == 'device_trust':
        trust_info = res['trust_info']
        if existing_challenge_id:
            entry = _get_pending_auth(existing_challenge_id)
            if entry:
                entry.update({'session': res['session'], 'stage': 'device_trust', 'trust_info': trust_info, 'created_at': time.time()})
                challenge_id = existing_challenge_id
            else:
                challenge_id = _store_pending_auth({'session': res['session'], 'stu_id': stu_id, 'stu_pwd': stu_pwd, 'stage': 'device_trust', 'trust_info': trust_info})
        else:
            challenge_id = _store_pending_auth({'session': res['session'], 'stu_id': stu_id, 'stu_pwd': stu_pwd, 'stage': 'device_trust', 'trust_info': trust_info})
        session['pending_challenge_id'] = challenge_id
        return jsonify({
            'success': False,
            'require_device_trust': True,
            'challenge_id': challenge_id,
            'message': res.get('error') or '检测到新的登录设备，请选择本次登录方式',
        })
    if existing_challenge_id:
        _remove_pending_auth(existing_challenge_id)
    session.pop('pending_challenge_id', None)
    return jsonify({'success': False, 'message': res.get('error') or '学号或密码错误'}), 401


@app.route('/api/instance-info', methods=['GET'])
def get_instance_info():
    """Public instance status (no personal information exposed)."""
    return jsonify({
        'bound': _load_account() is not None,
        'repo_url': OPEN_SOURCE_REPO_URL,
    })


def _saved_owner_session_alive():
    """Return True if the persisted JWXT/CAS session can still fetch grades (or renew silently)."""
    with status_lock:
        if monitor_status.get('auth_required'):
            return False
    saved = load_session_cookies()
    if not saved.cookies:
        return False
    # Fast path: if the monitor thread fetched grades cleanly within the last 60s, trust it.
    with status_lock:
        last_dt = _parse_dt(monitor_status.get('last_check_time') or '')
    if last_dt and (datetime.now() - last_dt).total_seconds() < 60:
        return True
    try:
        if query_grades(saved):
            save_session_cookies(saved)
            return True
        verify_tls = _jwxt_verify_tls()
        sso_resp = saved.get(uia_url, verify=verify_tls, allow_redirects=True, timeout=15)
        sso_resp = _follow_cas_page_redirects(saved, sso_resp, verify_tls=verify_tls)
        if sso_resp.status_code == 200 and (urlparse(sso_resp.url).hostname or '').lower() != 'uia.njfu.edu.cn':
            if query_grades(saved):
                save_session_cookies(saved)
                return True
    except Exception as e:
        _safe_print(f'[CAS] Saved owner session check failed: {type(e).__name__}')
    return False


@app.route('/api/login', methods=['POST'])
def login():
    """登录（单用户专属：禁止异号顶替；原账号密码匹配且服务端会话有效时免二次验证码）"""
    try:
        data = request.json or {}
        stu_id = (data.get('stu_id') or '').strip()
        stu_pwd = data.get('stu_pwd', '')
        if not stu_id or not stu_pwd:
            return jsonify({'success': False, 'message': '请输入学号和密码'}), 400
        login_key = f"login:{_client_ip()}"
        if not check_rate_limit(login_key, 8, 300):
            return jsonify({'success': False, 'message': '登录尝试过于频繁，请稍后再试'}), 429
        with account_lock:
            existing_account = _load_account()
        if existing_account is not None and existing_account.get('stu_id') != stu_id:
            add_log('已拦截非绑定账号的登录尝试', 'warning')
            return _already_bound_response()
        old_cid = session.pop('pending_challenge_id', None)
        if old_cid:
            _remove_pending_auth(old_cid)
        # If the owner signs in from another browser/phone while the server already holds
        # a live CAS-verified session, verify the stored password in constant time and
        # issue a browser session directly instead of re-triggering SMS 2FA.
        if existing_account is not None:
            stored_pwd = existing_account.get('stu_pwd') or ''
            pwd_matches = bool(stored_pwd) and hmac.compare_digest(
                stu_pwd.encode('utf-8'), stored_pwd.encode('utf-8')
            )
            if pwd_matches and _saved_owner_session_alive():
                session['account'] = True
                session['stu_id'] = stu_id
                session.permanent = True
                add_log(f'{existing_account.get("name", stu_id)} 复用服务端有效会话登录成功', 'success')
                return jsonify({
                    'success': True,
                    'reused_session': True,
                    'message': '登录成功（已复用有效会话）',
                    'user': _public_account(existing_account),
                })
        # Only attach device-trust cookies (not CASTGC) when re-authenticating against CAS,
        # so password verification is always enforced if stored password changed or session expired.
        base_session = load_device_trust_cookies() if existing_account is not None else None
        res = uia_login_with_result(stu_id, stu_pwd, base_session=base_session, allow_sso_reuse=False)
        return _handle_cas_result_response(res, stu_id, stu_pwd)
    except Exception as e:
        add_log(f'登录失败: {str(e)}', 'error')
        return jsonify({'success': False, 'message': f'登录失败: {str(e)}'}), 500


@app.route('/api/login/2fa/send', methods=['POST'])
def login_2fa_send():
    """在交互式二次验证流程中触发学校发送短信验证码"""
    try:
        data = request.json or {}
        challenge_id = (data.get('challenge_id') or '').strip()
        phone = (data.get('phone') or '').strip()
        if not challenge_id or session.get('pending_challenge_id') != challenge_id:
            return jsonify({'success': False, 'message': '验证会话无效或已过期，请重新登录'}), 400
        entry = _get_pending_auth(challenge_id)
        if not entry or entry.get('stage') != '2fa':
            return jsonify({'success': False, 'message': '验证会话已过期，请重新登录'}), 400
        if not check_rate_limit(f"2fa_send:{_client_ip()}", 6, 300):
            return jsonify({'success': False, 'message': '发送过于频繁，请稍后再试'}), 429
        if phone and not re.fullmatch(r'1[3-9]\d{9}', phone):
            return jsonify({'success': False, 'message': '手机号格式不正确'}), 400
        ok, message = _send_cas_sms_code(entry, phone_override=phone)
        if ok:
            return jsonify({'success': True, 'message': message})
        return jsonify({'success': False, 'message': message}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'发送验证码失败: {str(e)}'}), 500


@app.route('/api/login/2fa/verify', methods=['POST'])
def login_2fa_verify():
    """提交短信验证码完成统一认证二次验证"""
    try:
        data = request.json or {}
        challenge_id = (data.get('challenge_id') or '').strip()
        sms_code = (data.get('sms_code') or '').strip()
        phone = (data.get('phone') or '').strip()
        if not challenge_id or session.get('pending_challenge_id') != challenge_id:
            return jsonify({'success': False, 'message': '验证会话无效或已过期，请重新登录'}), 400
        entry = _get_pending_auth(challenge_id)
        if not entry or entry.get('stage') != '2fa':
            return jsonify({'success': False, 'message': '验证会话已过期，请重新登录'}), 400
        if not sms_code:
            return jsonify({'success': False, 'message': '请输入短信验证码'}), 400
        if not check_rate_limit(f"2fa_verify:{_client_ip()}", 12, 300):
            return jsonify({'success': False, 'message': '验证尝试过于频繁，请稍后再试'}), 429

        two_fa = entry['two_fa']
        http_session = entry['session']
        post_url = two_fa['form_action']
        post_parts = urlsplit(post_url)
        if post_parts.scheme != 'https' or (post_parts.hostname or '').lower() != 'uia.njfu.edu.cn':
            _remove_pending_auth(challenge_id)
            return jsonify({'success': False, 'message': '统一认证验证提交地址异常'}), 400

        form_data = dict(two_fa.get('hidden_fields') or {})
        if not two_fa.get('username_disabled'):
            form_data[two_fa['username_name']] = two_fa.get('username_value') or entry['stu_id']
        if not two_fa.get('phone_disabled'):
            form_data[two_fa['phone_name']] = phone or two_fa.get('phone_value', '')
        form_data[two_fa['code_name']] = sms_code
        form_data[two_fa['submit_name']] = two_fa.get('submit_value') or '登 录'
        _safe_print(
            '[CAS-2FA] Verify submit: '
            + json.dumps({
                'keys': sorted(form_data.keys()),
                'event_id': form_data.get('_eventId', ''),
                'login_type': form_data.get('loginType', ''),
                'type_val': form_data.get('type', ''),
                'phone_disabled': bool(two_fa.get('phone_disabled')),
                'username_disabled': bool(two_fa.get('username_disabled')),
                'code_len': len(sms_code),
            }, ensure_ascii=False)
        )

        verify_tls = _jwxt_verify_tls()
        resp = http_session.post(
            post_url,
            data=form_data,
            headers={
                'Origin': 'https://uia.njfu.edu.cn',
                'Referer': two_fa.get('page_url') or uia_url,
                'Content-Type': 'application/x-www-form-urlencoded',
            },
            verify=verify_tls,
            allow_redirects=True,
            timeout=15,
        )
        resp = _follow_cas_page_redirects(http_session, resp, verify_tls=verify_tls)
        res = _classify_cas_response(http_session, resp, entry['stu_id'], entry['stu_pwd'], verify_tls=verify_tls)
        return _handle_cas_result_response(res, entry['stu_id'], entry['stu_pwd'], existing_challenge_id=challenge_id)
    except Exception as e:
        add_log(f'二次验证失败: {str(e)}', 'error')
        return jsonify({'success': False, 'message': f'验证失败: {str(e)}'}), 500


@app.route('/api/login/device-trust', methods=['POST'])
def login_device_trust():
    """响应统一认证的新设备确认弹窗（设为可信任设备 / 仅登录一次）"""
    try:
        data = request.json or {}
        challenge_id = (data.get('challenge_id') or '').strip()
        trust = bool(data.get('trust', False))
        if not challenge_id or session.get('pending_challenge_id') != challenge_id:
            return jsonify({'success': False, 'message': '验证会话无效或已过期，请重新登录'}), 400
        entry = _get_pending_auth(challenge_id)
        if not entry or entry.get('stage') != 'device_trust':
            return jsonify({'success': False, 'message': '验证会话已过期，请重新登录'}), 400

        trust_info = entry['trust_info']
        http_session = entry['session']
        post_url = trust_info['form_action']
        post_parts = urlsplit(post_url)
        if post_parts.scheme != 'https' or (post_parts.hostname or '').lower() != 'uia.njfu.edu.cn':
            _remove_pending_auth(challenge_id)
            return jsonify({'success': False, 'message': '统一认证设备确认提交地址异常'}), 400

        form_data = dict(trust_info.get('hidden_fields') or {})
        form_data['_eventId'] = 'trustDevice' if trust else 'trustOnce'
        _safe_print(
            '[CAS-TRUST] Submit: '
            + json.dumps({
                'keys': sorted(form_data.keys()),
                'event_id': form_data['_eventId'],
                'trust': trust,
            }, ensure_ascii=False)
        )
        verify_tls = _jwxt_verify_tls()
        resp = http_session.post(
            post_url,
            data=form_data,
            headers={
                'Origin': 'https://uia.njfu.edu.cn',
                'Referer': trust_info.get('page_url') or uia_url,
                'Content-Type': 'application/x-www-form-urlencoded',
            },
            verify=verify_tls,
            allow_redirects=True,
            timeout=15,
        )
        resp = _follow_cas_page_redirects(http_session, resp, verify_tls=verify_tls)
        res = _classify_cas_response(http_session, resp, entry['stu_id'], entry['stu_pwd'], verify_tls=verify_tls)
        return _handle_cas_result_response(res, entry['stu_id'], entry['stu_pwd'], existing_challenge_id=challenge_id)
    except Exception as e:
        add_log(f'设备确认失败: {str(e)}', 'error')
        return jsonify({'success': False, 'message': f'设备确认失败: {str(e)}'}), 500


@app.route('/api/login/cancel', methods=['POST'])
def login_cancel():
    """取消当前的二次验证或设备确认会话"""
    cid = session.pop('pending_challenge_id', None)
    if cid:
        _remove_pending_auth(cid)
    return jsonify({'success': True})


@app.route('/api/logout', methods=['POST'])
def logout():
    """退出登录"""
    session.clear()
    return jsonify({'success': True, 'message': '已退出登录'})


@app.route('/api/current-user')
def get_current_user():
    """获取当前登录信息（已注册则以登录会话为准）"""
    if 'account' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401
    account = _load_account()
    if not account:
        session.clear()
        return jsonify({'success': False, 'message': '未登录'}), 401
    return jsonify({'success': True, 'user': _public_account(account)})


@app.route('/api/status')
@login_required
def get_status():
    return jsonify(monitor_status)


@app.route('/api/system/config', methods=['GET'])
@login_required
def get_system_config():
    """获取系统配置"""
    config = load_system_config() or {}
    safe = dict(config)
    if 'smtp_password' in safe:
        safe.pop('smtp_password', None)
    safe['smtp_password_set'] = bool(config.get('smtp_password'))
    return jsonify(safe)


@app.route('/api/system/config', methods=['POST'])
@login_required
def update_system_config():
    """更新系统配置"""
    try:
        patch = _normalize_system_config_patch(request.json or {})
        with account_lock:
            existing = load_system_config()
            merged = {**existing, **patch}
            save_system_config(merged)
        # 监控相关配置有变化时唤醒监控线程，使新间隔/开关立即生效
        monitor_keys = SYSTEM_CONFIG_INTERVAL_KEYS | {'monitor_enabled'}
        if any(merged.get(k) != existing.get(k) for k in monitor_keys):
            config_wakeup_event.set()
        old_monitor = existing.get('monitor_enabled', True) is not False
        new_monitor = merged.get('monitor_enabled', True) is not False
        if old_monitor != new_monitor:
            add_log(f'全局监控开关{("开启" if new_monitor else "关闭")}（monitor_enabled={str(new_monitor).lower()}）', 'info')
        old_daily = existing.get('daily_report_enabled', True) is not False
        new_daily = merged.get('daily_report_enabled', True) is not False
        if old_daily != new_daily:
            add_log(f'全局每日报告开关{("开启" if new_daily else "关闭")}（daily_report_enabled={str(new_daily).lower()}）', 'info')
        add_log('系统配置已更新', 'success')
        return jsonify({'success': True, 'message': '配置保存成功'})
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        add_log(f'配置更新失败: {str(e)}', 'error')
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/account/grades')
@login_required
def get_account_grades():
    """获取成绩"""
    history = load_account_history()
    grades = list(history.values())
    daily_grades = load_account_daily_grades()
    current_semester = get_current_semester(grades)
    semester_stats = calculate_semester_stats(grades, current_semester)
    user_status = {
        'total_courses': len(grades),
        'current_gpa': calculate_gpa(grades),
        'current_avg_score': calculate_avg_score(grades),
        'total_credits': calculate_total_credits(grades),
        'today_new_count': len(daily_grades),
        'is_running': monitor_status.get('is_running', True),
        'last_check_time': monitor_status.get('last_check_time'),
        'next_check_time': monitor_status.get('next_check_time'),
        'current_semester': current_semester,
        'semester_gpa': semester_stats['gpa'],
        'semester_avg_score': semester_stats['avg_score']
    }
    return jsonify({
        'grades': grades,
        'status': user_status
    })


@app.route('/api/account/daily')
@login_required
def get_account_daily_grades():
    """获取今日新增成绩"""
    return jsonify(load_account_daily_grades())


@app.route('/api/account/config', methods=['GET'])
@login_required
def get_account_notification_config():
    """获取通知配置"""
    account = _load_account()
    notifications = account.get('notifications') or {}
    normalized = {
        'email_enabled': bool(notifications.get('email_enabled', True)),
        'wechat_enabled': bool(notifications.get('wechat_enabled', False)),
        'wechat_webhook': notifications.get('wechat_webhook', ''),
        'telegram_enabled': bool(notifications.get('telegram_enabled', False)),
        'telegram_bot_token': notifications.get('telegram_bot_token', ''),
        'telegram_chat_id': notifications.get('telegram_chat_id', '')
    }
    return jsonify(normalized)


@app.route('/api/account/config', methods=['POST'])
@login_required
def update_account_notification_config():
    """更新通知配置"""
    try:
        payload = request.json or {}
        allowed_keys = {
            'email_enabled',
            'wechat_enabled',
            'wechat_webhook',
            'telegram_enabled',
            'telegram_bot_token',
            'telegram_chat_id'
        }
        next_notifications = {k: payload.get(k) for k in allowed_keys if k in payload}
        for k in ['email_enabled', 'wechat_enabled', 'telegram_enabled']:
            if k in next_notifications:
                next_notifications[k] = bool(next_notifications[k])
        with account_lock:
            account = _load_account()
            if not account:
                return jsonify({'success': False, 'message': '账号未注册'}), 404
            existing = account.get('notifications') or {}
            merged_notifications = {**existing, **next_notifications}
            notif_error = _notification_validation_error(merged_notifications)
            if notif_error:
                return jsonify({'success': False, 'message': notif_error}), 400
            account['notifications'] = merged_notifications
            account['has_seen_guide'] = True
            _save_account(account)
            add_log('更新通知配置', 'success')
            return jsonify({'success': True, 'message': '配置保存成功'})
    except Exception as e:
        add_log(f'更新通知配置失败: {str(e)}', 'error')
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/account', methods=['PUT'])
@login_required
def update_account():
    """更新账号信息（邮箱、通知引导等）"""
    try:
        payload = request.json or {}
        allowed_keys = {'email', 'has_seen_guide', 'daily_report_enabled'}
        with account_lock:
            account = _load_account()
            if not account:
                return jsonify({'success': False, 'message': '账号未注册'}), 404
            for key in allowed_keys:
                if key in payload:
                    account[key] = payload[key]
            _save_account(account)
        add_log('更新账号信息', 'success')
        return jsonify({'success': True, 'message': '更新成功'})
    except Exception as e:
        add_log(f'更新账号失败: {str(e)}', 'error')
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/account/virtual-courses', methods=['GET'])
@login_required
def get_virtual_courses():
    """获取预估课程"""
    return jsonify({'success': True, 'courses': load_account_virtual_courses()})


@app.route('/api/account/virtual-courses', methods=['POST'])
@login_required
def save_virtual_courses():
    """保存预估课程"""
    try:
        payload = request.json or {}
        courses = _normalize_virtual_courses_payload(payload.get('courses', []))
        save_account_virtual_courses(courses)
        return jsonify({'success': True, 'message': '保存成功'})
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/logs')
@login_required
def get_logs():
    """获取日志"""
    logs = []
    try:
        with _db_session() as conn:
            rows = conn.execute('SELECT value FROM logs ORDER BY id DESC LIMIT 500').fetchall()
        for row in rows:
            entry = _decrypt_json(row[0], None)
            if isinstance(entry, dict):
                logs.append(entry)
    except Exception as e:
        print(f'读取日志失败: {e}')
    return jsonify(logs)


@app.route('/api/logs/clear', methods=['POST'])
@login_required
def clear_logs():
    """清空日志"""
    try:
        with _db_session() as conn:
            conn.execute('DELETE FROM logs')
        add_log('日志已清空', 'info')
        return jsonify({'success': True, 'message': '日志已清空'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


def _send_test_email(to_email):
    if not to_email:
        return False, '未提供邮箱地址'
    try:
        subject = "🔔 测试通知 - 成绩监控系统"
        send_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        body = (
            "这是一条来自成绩监控系统的测试邮件。\n\n"
            "如果您收到此邮件，说明邮件通知配置成功！\n\n"
            f"发送时间：{send_time}\n\n"
            "---\n"
            "南京林业大学成绩监控系统"
        )
        html_body = _render_email_html(
            subject,
            [
                "这是一条来自成绩监控系统的测试邮件。",
                "如果您收到此邮件，说明邮件通知配置成功！",
                f"发送时间：{send_time}",
            ],
            preheader='邮件通知测试',
        )
        if send_email_notification(to_email, subject, body, html_body=html_body):
            add_log(f'邮件测试通知发送成功: {to_email}', 'success')
            return True, '测试邮件发送成功'
        return False, '测试邮件发送失败'
    except Exception as e:
        msg = str(e)
        add_log(f'邮件测试通知失败: {msg}', 'error')
        return False, msg


@app.route('/api/test/email', methods=['POST'])
@login_required
def test_email():
    """测试当前登录用户的自己的邮件通知"""
    account = _load_account()
    if not account:
        return jsonify({'success': False, 'message': '账号未注册'}), 404
    to_email = (account.get('email') or '').strip()
    if not to_email:
        return jsonify({'success': False, 'message': '当前账号未配置邮箱地址'}), 400
    ok, message = _send_test_email(to_email)
    return (jsonify({'success': True, 'message': message}) if ok
            else (jsonify({'success': False, 'message': message}), 500))


@app.route('/api/system/test/email', methods=['POST'])
@login_required
def test_system_email():
    """测试系统邮件配置（发送到当前账号邮箱）"""
    try:
        account = _load_account()
        if not account:
            return jsonify({'success': False, 'message': '账号未注册'}), 404
        to_email = (account.get('email') or '').strip()
        if not to_email:
            return jsonify({'success': False, 'message': '当前账号未配置邮箱地址，请先在设置中填写'}), 400
        token = secrets.token_hex(4)
        subject = f"🔔 系统邮箱测试 - {token}"
        send_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        body = (
            "这是一封系统邮箱配置测试邮件。\n\n"
            f"随机码：{token}\n"
            f"发送时间：{send_time}\n\n"
            "如果您收到此邮件，说明系统邮件（SMTP）配置正确。\n"
        )
        html_body = _render_email_html(
            "系统邮箱配置测试",
            [
                "这是一封系统邮箱配置测试邮件。",
                f"发送时间：{send_time}",
                "如果您收到此邮件，说明系统邮件（SMTP）配置正确。",
            ],
            preheader='系统 SMTP 测试',
            highlight=token,
            footer='南京林业大学成绩监控系统 · 系统邮件测试'
        )
        if send_email_notification(to_email, subject, body, html_body=html_body):
            add_log(f'系统邮箱测试邮件发送成功: {to_email}', 'success')
            return jsonify({'success': True, 'message': '测试邮件发送成功', 'to': to_email})
        return jsonify({'success': False, 'message': '测试邮件发送失败，请检查SMTP配置/日志'}), 500
    except Exception as e:
        msg = str(e)
        add_log(f'系统邮箱测试邮件发送失败: {msg}', 'error')
        return jsonify({'success': False, 'message': msg}), 500


@app.route('/api/test/wechat', methods=['POST'])
@login_required
def test_wechat():
    """测试企业微信通知"""
    try:
        if not check_rate_limit(f"test_wechat:{session.get('stu_id')}", 5, 300):
            return jsonify({'success': False, 'message': '测试通知发送过于频繁，请稍后再试'}), 429
        account = _load_account()
        if not account:
            return jsonify({'success': False, 'message': '账号未注册'}), 404
        notifications = account.get('notifications') or {}
        webhook = (notifications.get('wechat_webhook') or '').strip()
        requested_webhook = ((request.json or {}).get('webhook') or '').strip()
        if requested_webhook and requested_webhook != webhook:
            return jsonify({'success': False, 'message': '企业微信 Webhook 有未保存修改，请先保存配置后再测试'}), 400
        if not webhook:
            return jsonify({'success': False, 'message': '未提供Webhook地址'}), 400
        if not _valid_wechat_webhook(webhook):
            return jsonify({'success': False, 'message': '企业微信 Webhook 必须是官方机器人地址'}), 400
        data = {
            'msgtype': 'markdown',
            'markdown': {
                'content': f"✅ **测试消息**\n\n这是一条来自成绩监控系统的测试通知。\n\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            }
        }
        response = requests.post(webhook, json=data, timeout=10)
        if response.status_code != 200:
            return jsonify({'success': False, 'message': f'发送失败: HTTP {response.status_code}'}), 500
        try:
            res_json = response.json()
            if isinstance(res_json, dict) and res_json.get('errcode') not in (0, None):
                return jsonify({'success': False, 'message': f"发送失败: {res_json}"}), 500
        except Exception:
            pass
        return jsonify({'success': True, 'message': '测试消息发送成功'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/test/telegram', methods=['POST'])
@login_required
def test_telegram():
    """测试Telegram通知"""
    try:
        if not check_rate_limit(f"test_telegram:{session.get('stu_id')}", 5, 300):
            return jsonify({'success': False, 'message': '测试通知发送过于频繁，请稍后再试'}), 429
        account = _load_account()
        if not account:
            return jsonify({'success': False, 'message': '账号未注册'}), 404
        notifications = account.get('notifications') or {}
        payload = request.json or {}
        bot_token = (notifications.get('telegram_bot_token') or '').strip()
        chat_id = (notifications.get('telegram_chat_id') or '').strip()
        requested_bot_token = (payload.get('bot_token') or '').strip()
        requested_chat_id = (payload.get('chat_id') or '').strip()
        if ((requested_bot_token and requested_bot_token != bot_token) or
                (requested_chat_id and requested_chat_id != chat_id)):
            return jsonify({'success': False, 'message': 'Telegram 配置有未保存修改，请先保存配置后再测试'}), 400
        if not bot_token or not chat_id:
            return jsonify({'success': False, 'message': '未提供bot_token或chat_id'}), 400
        if not _valid_telegram_config(bot_token, chat_id):
            return jsonify({'success': False, 'message': 'Telegram Bot Token 或 Chat ID 格式不正确'}), 400
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        data = {
            'chat_id': chat_id,
            'text': f"✅ 测试消息：成绩监控系统\n\n{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            'parse_mode': 'Markdown'
        }
        response = requests.post(url, json=data, timeout=10)
        if response.status_code != 200:
            return jsonify({'success': False, 'message': f'发送失败: HTTP {response.status_code}'}), 500
        try:
            res_json = response.json()
            if isinstance(res_json, dict) and not res_json.get('ok', True):
                return jsonify({'success': False, 'message': f"发送失败: {res_json}"}), 500
        except Exception:
            pass
        return jsonify({'success': True, 'message': '测试消息发送成功'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


def main():
    port = int(os.environ.get('API_PORT', 7861))
    thread = threading.Thread(target=monitor_thread, daemon=True)
    thread.start()
    print('\n🌐 启动Web服务器...')
    print(f'API地址: http://localhost:{port}')
    print('\n按 Ctrl+C 停止所有服务\n')
    try:
        app.run(host='0.0.0.0', port=port, debug=False)
    except KeyboardInterrupt:
        print('\n\n✓ 系统已停止')
        monitor_status['is_running'] = False


if __name__ == '__main__':
    missing_libs = []
    try:
        import requests
    except ImportError:
        missing_libs.append('requests')
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        missing_libs.append('beautifulsoup4')
    try:
        from Crypto.Cipher import AES  # noqa: unused import kept for compat
    except ImportError:
        missing_libs.append('pycryptodome')
    try:
        from flask import Flask
    except ImportError:
        missing_libs.append('flask')
    try:
        from flask_cors import CORS
    except ImportError:
        missing_libs.append('flask-cors')
    if missing_libs:
        print(f'\n✗ 缺少必要的库: {", ".join(missing_libs)}')
        print(f'\n请先安装：pip install {" ".join(missing_libs)}')
        exit(1)
    main()
