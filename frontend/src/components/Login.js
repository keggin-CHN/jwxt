import React, { useEffect, useState } from 'react';
import axios from 'axios';
import './Login.css';

const DEFAULT_REPO_URL = 'https://github.com/keggin-CHN/jwxt';

function Login({ onLoginSuccess }) {
  const [formData, setFormData] = useState({
    stu_id: '',
    stu_pwd: ''
  });
  const [instanceInfo, setInstanceInfo] = useState({
    bound: false,
    repoUrl: DEFAULT_REPO_URL
  });
  const [stage, setStage] = useState('credentials'); // 'credentials' | '2fa' | 'device_trust'
  const [challengeId, setChallengeId] = useState('');
  const [twoFaInfo, setTwoFaInfo] = useState({
    maskedPhone: '',
    phoneNeedsInput: true,
    phonePrefilled: false,
    phoneReadonly: false
  });
  const [phone, setPhone] = useState('');
  const [smsCode, setSmsCode] = useState('');
  const [smsSending, setSmsSending] = useState(false);
  const [smsCountdown, setSmsCountdown] = useState(0);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState({ text: '', type: '', linkUrl: '' });

  useEffect(() => {
    let active = true;
    axios.get('/api/instance-info', { withCredentials: true })
      .then((res) => {
        if (!active || !res?.data) return;
        setInstanceInfo({
          bound: Boolean(res.data.bound),
          repoUrl: res.data.repo_url || DEFAULT_REPO_URL
        });
      })
      .catch(() => {});
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (smsCountdown <= 0) return undefined;
    const timer = setInterval(() => {
      setSmsCountdown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [smsCountdown]);

  const handleInputChange = (e) => {
    const { name, value } = e.target;
    setFormData((prev) => ({
      ...prev,
      [name]: value
    }));
  };

  const showMessage = (text, type = 'info', duration = 6000, linkUrl = '') => {
    setMessage({ text, type, linkUrl });
    if (duration > 0) {
      setTimeout(() => {
        setMessage((prev) => (prev.text === text ? { text: '', type: '', linkUrl: '' } : prev));
      }, duration);
    }
  };

  const applyAuthResponse = (data) => {
    if (data?.success) {
      showMessage(data.message || '登录成功', 'success');
      setTimeout(() => {
        onLoginSuccess(data.user);
      }, 600);
      return true;
    }
    if (data?.require_2fa) {
      setChallengeId(data.challenge_id || '');
      setTwoFaInfo({
        maskedPhone: data.masked_phone || '',
        phoneNeedsInput: Boolean(data.phone_needs_input),
        phonePrefilled: Boolean(data.phone_prefilled),
        phoneReadonly: Boolean(data.phone_readonly)
      });
      setStage('2fa');
      showMessage(data.message || '需要完成手机短信二次验证', 'info', 0);
      return true;
    }
    if (data?.require_device_trust) {
      setChallengeId(data.challenge_id || '');
      setStage('device_trust');
      showMessage(data.message || '检测到新的登录设备，请选择本次登录方式', 'info', 0);
      return true;
    }
    return false;
  };

  const resetToCredentials = async () => {
    if (challengeId) {
      try {
        await axios.post('/api/login/cancel', {}, { withCredentials: true });
      } catch (_) {
        // ignore cancel error
      }
    }
    setStage('credentials');
    setChallengeId('');
    setSmsCode('');
    setPhone('');
    setSmsCountdown(0);
    setMessage({ text: '', type: '', linkUrl: '' });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!formData.stu_id || !formData.stu_pwd) {
      showMessage('请输入学号和密码', 'error');
      return;
    }
    setLoading(true);
    try {
      const response = await axios.post('/api/login', formData, {
        withCredentials: true
      });
      if (!applyAuthResponse(response.data)) {
        showMessage(response.data?.message || '登录失败', 'error');
      }
    } catch (error) {
      console.error('登录失败:', error);
      const payload = error?.response?.data;
      if (payload?.already_bound) {
        const repoUrl = payload.repo_url || instanceInfo.repoUrl || DEFAULT_REPO_URL;
        setInstanceInfo({ bound: true, repoUrl });
        showMessage('该系统已被其他账号使用，无法切换或顶替。如需使用，请自行部署开源项目：', 'error', 0, repoUrl);
      } else {
        showMessage(payload?.message || '登录失败，请检查网络连接', 'error', 0);
      }
    } finally {
      setLoading(false);
    }
  };

  const handleSendSms = async () => {
    if (smsSending || smsCountdown > 0) return;
    if (twoFaInfo.phoneNeedsInput && !twoFaInfo.phonePrefilled && !phone.trim()) {
      showMessage('请先输入绑定的手机号', 'error');
      return;
    }
    setSmsSending(true);
    try {
      const response = await axios.post(
        '/api/login/2fa/send',
        { challenge_id: challengeId, phone: phone.trim() },
        { withCredentials: true }
      );
      if (response.data?.success) {
        setSmsCountdown(60);
        showMessage(response.data.message || '短信验证码已发送', 'success', 0);
      } else {
        showMessage(response.data?.message || '发送验证码失败', 'error', 0);
      }
    } catch (error) {
      const payload = error?.response?.data;
      showMessage(payload?.message || '发送验证码失败，请稍后重试', 'error', 0);
    } finally {
      setSmsSending(false);
    }
  };

  const handleVerifySms = async (e) => {
    e.preventDefault();
    if (!smsCode.trim()) {
      showMessage('请输入短信验证码', 'error');
      return;
    }
    setLoading(true);
    try {
      const response = await axios.post(
        '/api/login/2fa/verify',
        {
          challenge_id: challengeId,
          sms_code: smsCode.trim(),
          phone: phone.trim()
        },
        { withCredentials: true }
      );
      if (!applyAuthResponse(response.data)) {
        showMessage(response.data?.message || '验证失败', 'error', 0);
      }
    } catch (error) {
      const payload = error?.response?.data;
      showMessage(payload?.message || '验证失败，请重试', 'error', 0);
      if (error?.response?.status === 400 && payload?.message?.includes('过期')) {
        setStage('credentials');
        setChallengeId('');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleDeviceTrust = async (trust) => {
    setLoading(true);
    try {
      const response = await axios.post(
        '/api/login/device-trust',
        { challenge_id: challengeId, trust },
        { withCredentials: true }
      );
      if (!applyAuthResponse(response.data)) {
        showMessage(response.data?.message || '设备确认失败', 'error', 0);
      }
    } catch (error) {
      const payload = error?.response?.data;
      showMessage(payload?.message || '设备确认失败，请重试', 'error', 0);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-container">
      <div className="login-box">
        <div className="login-header">
          <h1>🎓 成绩监控系统</h1>
          <p>南京林业大学</p>
        </div>
        {instanceInfo.bound && stage === 'credentials' && (
          <div className="instance-bound-banner">
            当前系统已被使用，仅限原账号登录。如需使用，请自行部署：
            <a href={instanceInfo.repoUrl} target="_blank" rel="noopener noreferrer">
              {instanceInfo.repoUrl}
            </a>
          </div>
        )}
        {message.text && (
          <div className={`login-message ${message.type}`}>
            <span>{message.text}</span>
            {message.linkUrl && (
              <>
                {' '}
                <a href={message.linkUrl} target="_blank" rel="noopener noreferrer">
                  {message.linkUrl}
                </a>
              </>
            )}
          </div>
        )}

        {stage === 'credentials' && (
          <form onSubmit={handleSubmit} className="login-form">
            <div className="form-group">
              <label>学号</label>
              <input
                type="text"
                name="stu_id"
                value={formData.stu_id}
                onChange={handleInputChange}
                placeholder="请输入学号"
                disabled={loading}
                autoComplete="username"
              />
            </div>
            <div className="form-group">
              <label>密码</label>
              <input
                type="password"
                name="stu_pwd"
                value={formData.stu_pwd}
                onChange={handleInputChange}
                placeholder="教务系统 / 统一认证密码"
                disabled={loading}
                autoComplete="current-password"
              />
            </div>
            <button type="submit" className="login-btn" disabled={loading}>
              {loading ? '登录中...' : '登录'}
            </button>
          </form>
        )}

        {stage === '2fa' && (
          <form onSubmit={handleVerifySms} className="login-form">
            <div className="verify-step-badge">二次验证 · 短信验证码</div>
            {twoFaInfo.maskedPhone && !twoFaInfo.phoneNeedsInput ? (
              <div className="form-group">
                <label>绑定手机号</label>
                <div className="readonly-field">{twoFaInfo.maskedPhone}</div>
              </div>
            ) : (
              <div className="form-group">
                <label>
                  绑定手机号
                  {twoFaInfo.maskedPhone ? `（提示：${twoFaInfo.maskedPhone}）` : ''}
                </label>
                <input
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder={twoFaInfo.phonePrefilled ? '已预填，留空或输入完整手机号' : '请输入绑定手机号'}
                  disabled={loading || smsSending}
                  autoComplete="tel"
                />
              </div>
            )}
            <div className="form-group">
              <label>短信验证码</label>
              <div className="sms-row">
                <input
                  type="text"
                  value={smsCode}
                  onChange={(e) => setSmsCode(e.target.value)}
                  placeholder="请输入收到的验证码"
                  disabled={loading}
                  autoComplete="one-time-code"
                />
                <button
                  type="button"
                  className="sms-send-btn"
                  onClick={handleSendSms}
                  disabled={loading || smsSending || smsCountdown > 0}
                >
                  {smsSending ? '发送中...' : smsCountdown > 0 ? `${smsCountdown}s` : '获取验证码'}
                </button>
              </div>
            </div>
            <button type="submit" className="login-btn" disabled={loading}>
              {loading ? '验证中...' : '验证并登录'}
            </button>
            <button
              type="button"
              className="secondary-btn"
              onClick={resetToCredentials}
              disabled={loading}
            >
              返回账号密码登录
            </button>
          </form>
        )}

        {stage === 'device_trust' && (
          <div className="login-form">
            <div className="verify-step-badge">新设备确认</div>
            <p className="device-trust-desc">
              统一认证检测到当前服务器是首次登录的新设备。建议选择「设为可信任设备」，以便后台持续自动监控成绩而无需反复短信验证。
            </p>
            <button
              type="button"
              className="login-btn"
              onClick={() => handleDeviceTrust(true)}
              disabled={loading}
            >
              {loading ? '提交中...' : '设为可信任设备（推荐）'}
            </button>
            <button
              type="button"
              className="secondary-btn"
              onClick={() => handleDeviceTrust(false)}
              disabled={loading}
            >
              仅登录一次
            </button>
            <button
              type="button"
              className="text-link-btn"
              onClick={resetToCredentials}
              disabled={loading}
            >
              返回账号密码登录
            </button>
          </div>
        )}

        <div className="login-footer">
          <p className="hint">💡 提示</p>
          <ul>
            <li>使用统一身份认证账号密码登录</li>
            <li>如触发手机二次验证，可在当前页面直接接收并输入短信验证码</li>
            <li>登录成功后自动持久化加密会话并开始监控成绩</li>
          </ul>
        </div>
      </div>
    </div>
  );
}

export default Login;
