# -*- coding: utf-8 -*-
"""Offline integration tests for jwxt monitor.py (no network needed)."""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['JWXT_SECURE_DATA_DIR'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'secure_data_test')
os.environ['JWXT_DB_PATH'] = os.path.join(os.environ['JWXT_SECURE_DATA_DIR'], 'test.db')
os.environ['JWXT_KEY_FILE'] = os.path.join(os.environ['JWXT_SECURE_DATA_DIR'], 'master.key')

import monitor

# encrypt_rsa
enc = monitor.encrypt_rsa('testPassword')
assert len(enc) == 256 and all(c in '0123456789abcdef' for c in enc)
print('encrypt_rsa OK')

# encrypt_aes
val = monitor.encrypt_aes('password123', 'abcdefghijklmnop')
assert val != 'password123'
print('encrypt_aes OK')

# Validators
assert monitor._valid_wechat_webhook('https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc123')
assert not monitor._valid_wechat_webhook('https://evil.com/webhook')
assert not monitor._valid_wechat_webhook('http://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc')
assert monitor._valid_telegram_config('123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefg', '@mychannel')
assert not monitor._valid_telegram_config('bad', '@x')
print('validators OK')

# Virtual courses
result = monitor._normalize_virtual_courses_payload({'courses': [{'name': '测试', 'credit': 2, 'score': 90}], 'semester': '2025-2026-1'})
assert result['courses'][0]['name'] == '测试'
assert result['courses'][0]['gpa'] == 4.0
print('virtual courses OK')

# Account store
account = {'id': 1, 'stu_id': '0000000000', 'name': 'test', 'email': '', 'notifications': {}, 'stu_pwd': 'secret'}
monitor._save_account(account)
loaded = monitor._load_account()
assert loaded['stu_id'] == '0000000000'
assert loaded['stu_pwd'] == 'secret'
public = monitor._public_account(loaded)
assert 'stu_pwd' not in public
assert public['stu_pwd_set'] is True
print('account store OK')

# History / daily / virtual courses blobs
monitor.save_account_history([{'课程编号': 'C1', '课程名称': '课程A', '学分': '2.0', '绩点': '4.0', '成绩': '92', '开课学期': '2025-2026-1'}])
history = monitor.load_account_history()
assert 'C1' in history
monitor.save_account_daily_grades([{'课程编号': 'C1'}])
daily = monitor.load_account_daily_grades()
assert len(daily) == 1
monitor.save_account_virtual_courses(result)
vc = monitor.load_account_virtual_courses()
assert vc['courses'][0]['name'] == '测试'
print('blobs OK')

# GPA calculations
grades = [
    {'学分': '3.0', '绩点': '4.0', '成绩': '92', '开课学期': '2025-2026-1', '课程编号': 'A'},
    {'学分': '2.0', '绩点': '3.5', '成绩': '88', '开课学期': '2025-2026-1', '课程编号': 'B'},
    {'学分': '1.0', '绩点': '', '成绩': '95', '开课学期': '2025-2026-2', '课程编号': 'C'},
]
assert monitor.calculate_gpa(grades) == round((3.0 * 4.0 + 2.0 * 3.5 + 1.0 * 4.5) / 6.0, 2)
assert monitor.calculate_total_credits(grades) == 6.0
assert monitor.get_current_semester(grades) == '2025-2026-2'
stats = monitor.calculate_semester_stats(grades, '2025-2026-1')
assert stats['course_count'] == 2
assert stats['total_credits'] == 5.0
print('calculations OK')

# System config
cfg = monitor.load_system_config()
assert cfg['check_interval_day'] == 60
assert cfg['check_interval_night'] == 300
assert cfg['smtp_enabled'] is False
print('system config OK')

# Config patch normalization
patch = monitor._normalize_system_config_patch({'check_interval_day': '120', 'monitor_enabled': 'false'})
assert patch['check_interval_day'] == 120
assert patch['monitor_enabled'] is False
try:
    monitor._normalize_system_config_patch({'bad_key': 1})
    raise AssertionError('should reject unknown keys')
except ValueError:
    pass
print('config patch OK')

# Flask app routes
rules = {r.rule for r in monitor.app.url_map.iter_rules()}
expected = {
    '/api/login', '/api/logout', '/api/current-user', '/api/status',
    '/api/system/config', '/api/account/grades', '/api/account/daily',
    '/api/account/config', '/api/account', '/api/account/virtual-courses',
    '/api/logs', '/api/logs/clear', '/api/test/email', '/api/system/test/email',
    '/api/test/wechat', '/api/test/telegram', '/api/instance-info',
    '/api/login/2fa/send', '/api/login/2fa/verify', '/api/login/device-trust',
    '/api/login/cancel',
}
missing = expected - rules
assert not missing, f'missing routes: {missing}'
removed = {'/api/users', '/api/users/<user_id>', '/api/users/<user_id>/deactivate'}
present_removed = removed & rules
assert not present_removed, f'multi-user routes should not exist: {present_removed}'
print('routes OK')

# Test client basic flows
monitor.app.config['TESTING'] = True
with monitor.app.test_client() as client:
    # unauthenticated access should be denied
    r = client.get('/api/status')
    assert r.status_code == 401, r.status_code
    r = client.get('/api/account/grades')
    assert r.status_code == 401
    r = client.get('/api/account/config')
    assert r.status_code == 401
    r = client.get('/api/logs')
    assert r.status_code == 401
    # instance-info must expose bound status & repo_url without leaking personal info
    r = client.get('/api/instance-info')
    assert r.status_code == 200
    info = r.get_json()
    assert info['bound'] is True
    assert 'github.com/keggin-CHN/jwxt' in info['repo_url']
    assert '0000000000' not in str(info)
    # login with a DIFFERENT stu_id must be rejected immediately with 403 and self-host repo link
    r = client.post('/api/login', json={'stu_id': '9999999999', 'stu_pwd': 'y'})
    assert r.status_code == 403, r.status_code
    body = r.get_json()
    assert body['already_bound'] is True
    assert 'github.com/keggin-CHN/jwxt' in body['message']
    assert monitor._load_account()['stu_id'] == '0000000000'
    assert monitor.load_account_virtual_courses()['courses'][0]['name'] == '测试'
    # login with the OWNER stu_id and fake creds (should hit CAS and fail with 401)
    r = client.post('/api/login', json={'stu_id': '0000000000', 'stu_pwd': 'y'})
    assert r.status_code in (401, 500), r.status_code
    # login with the OWNER stu_id and CORRECT stored password while server session is alive
    # must reuse the server session directly without calling CAS / sending SMS
    s_live = monitor._new_jwxt_session()
    s_live.cookies.set('CASTGC', 'LIVE', domain='uia.njfu.edu.cn', path='/authserver')
    monitor.save_session_cookies(s_live)
    orig_check_time = monitor.monitor_status.get('last_check_time')
    orig_auth_req = monitor.monitor_status.get('auth_required', False)
    orig_cas_login = monitor.uia_login_with_result
    def _fail_if_called(*a, **kw):
        raise AssertionError('CAS login should NOT be called when reusing valid owner session')
    monitor.uia_login_with_result = _fail_if_called
    try:
        monitor.monitor_status['auth_required'] = False
        monitor.monitor_status['last_check_time'] = monitor._format_dt(monitor.datetime.now())
        r = client.post('/api/login', json={'stu_id': '0000000000', 'stu_pwd': 'secret'})
        assert r.status_code == 200, r.status_code
        body = r.get_json()
        assert body['success'] is True and body['reused_session'] is True
        assert 'stu_pwd' not in body['user']
    finally:
        monitor.uia_login_with_result = orig_cas_login
        monitor.monitor_status['last_check_time'] = orig_check_time
        monitor.monitor_status['auth_required'] = orig_auth_req
    # simulate session
    with client.session_transaction() as sess:
        sess['account'] = True
    r = client.get('/api/current-user')
    assert r.status_code == 200
    assert r.get_json()['success'] is True
    assert 'stu_pwd' not in r.get_json()['user']
    r = client.get('/api/account/grades')
    assert r.status_code == 200
    data = r.get_json()
    assert 'grades' in data and 'status' in data
    r = client.get('/api/account/config')
    assert r.status_code == 200
    r = client.get('/api/account/virtual-courses')
    assert r.status_code == 200
    r = client.get('/api/logs')
    assert r.status_code == 200
    r = client.post('/api/account/config', json={'wechat_enabled': False, 'email_enabled': True})
    assert r.status_code == 200
    assert r.get_json()['success'] is True
    r = client.get('/api/system/config')
    assert r.status_code == 200
    cfg = r.get_json()
    assert 'smtp_password' not in cfg
    assert 'smtp_password_set' in cfg
    r = client.post('/api/system/config', json={'check_interval_day': 90})
    assert r.status_code == 200
    r = client.get('/api/system/config')
    assert r.get_json()['check_interval_day'] == 90
    r = client.put('/api/account', json={'email': 'test@example.com'})
    assert r.status_code == 200
    r = client.get('/api/current-user')
    assert r.get_json()['user']['email'] == 'test@example.com'
print('HTTP flows OK')

# CSRF protection: with default CORS '*' origins are allowed (manager parity);
# a non-wildcard config must reject cross-origin POSTs
with monitor.app.test_client() as client:
    with client.session_transaction() as sess:
        sess['account'] = True
    monitor.cors_origins.clear()
    monitor.cors_origins.append('http://localhost:7861')
    try:
        r = client.post('/api/account/config', json={'email_enabled': True},
                        headers={'Origin': 'https://evil.example.com'})
        assert r.status_code == 403, r.status_code
        r = client.post('/api/account/config', json={'email_enabled': True},
                        headers={'Origin': 'http://localhost:7861'})
        assert r.status_code == 200, r.status_code
    finally:
        monitor.cors_origins.clear()
        monitor.cors_origins.append('*')
print('CSRF protection OK')

print()
print('ALL BACKEND TESTS PASSED')
