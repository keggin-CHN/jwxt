import React, { useState, useEffect } from 'react';
import axios from 'axios';
import './Settings.css';

function Settings({ currentUser, onUserUpdate }) {
  const [config, setConfig] = useState({
    wechat_enabled: false,
    wechat_webhook: '',
    telegram_enabled: false,
    telegram_bot_token: '',
    telegram_chat_id: '',
    email_enabled: true
  });
  const [email, setEmail] = useState(currentUser?.email || '');
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState({ text: '', type: '' });
  const [testingWechat, setTestingWechat] = useState(false);
  const [testingTelegram, setTestingTelegram] = useState(false);
  const [testingEmail, setTestingEmail] = useState(false);
  const [dailyReportToggling, setDailyReportToggling] = useState(false);
  const [systemIntervals, setSystemIntervals] = useState({
    check_interval_day: 60,
    check_interval_night: 300
  });
  const [dailyReportEnabled, setDailyReportEnabled] = useState(true);
  const [systemEmail, setSystemEmail] = useState({
    smtp_enabled: false,
    smtp_server: '',
    smtp_port: 465,
    smtp_username: 'resend',
    smtp_password: '',
    sender_email: '',
    smtp_password_set: false
  });

  useEffect(() => {
    if (currentUser) {
      setEmail(currentUser.email || '');
      fetchConfig();
      fetchSystemConfig();
    }
  }, [currentUser]);

  const fetchConfig = async () => {
    try {
      const response = await axios.get(`/api/account/config`);
      const payload = response.data;
      const next = payload && payload.config ? payload.config : payload;
      if (next && typeof next === 'object') {
        setConfig(prev => ({
          ...prev,
          ...next,
          daily_report_enabled: next.daily_report_enabled !== false,
          is_active: next.is_active !== false
        }));
      }
    } catch (error) {
      console.error('获取配置失败:', error);
      showMessage('获取配置失败', 'error');
    }
  };

  const fetchSystemConfig = async () => {
    try {
      const res = await axios.get('/api/system/config');
      const cfg = res.data || {};
      setSystemIntervals(prev => ({
        ...prev,
        check_interval_day: Number(cfg.check_interval_day ?? prev.check_interval_day),
        check_interval_night: Number(cfg.check_interval_night ?? prev.check_interval_night)
      }));
      setDailyReportEnabled(cfg.daily_report_enabled !== false);
      setSystemEmail(prev => ({
        ...prev,
        smtp_enabled: Boolean(cfg.smtp_enabled ?? prev.smtp_enabled),
        smtp_server: String(cfg.smtp_server ?? prev.smtp_server ?? ''),
        smtp_port: Number(cfg.smtp_port ?? prev.smtp_port ?? 465),
        smtp_username: String(cfg.smtp_username ?? prev.smtp_username ?? 'resend'),
        sender_email: String(cfg.sender_email ?? prev.sender_email ?? ''),
        smtp_password_set: Boolean(cfg.smtp_password_set ?? prev.smtp_password_set)
      }));
    } catch (error) {
      console.error('获取系统配置失败:', error);
    }
  };

  const showMessage = (text, type = 'info') => {
    setMessage({ text, type });
    setTimeout(() => setMessage({ text: '', type: '' }), 3000);
  };

  const handleInputChange = (e) => {
    const { name, value, type, checked } = e.target;
    setConfig(prev => ({
      ...prev,
      [name]: type === 'checkbox' ? checked : value
    }));
  };

  const handleDailyReportToggle = async (checked) => {
    setDailyReportToggling(true);
    try {
      const response = await axios.put('/api/account', { daily_report_enabled: checked });
      if (response.data.success) {
        setDailyReportEnabled(checked);
        showMessage(checked ? '每日报告已开启' : '每日报告已关闭', 'success');
      } else {
        throw new Error(response.data?.message || '更新失败');
      }
    } catch (error) {
      console.error('每日报告开关更新失败:', error);
      showMessage(error?.response?.data?.message || error?.message || '开关更新失败', 'error');
    } finally {
      setDailyReportToggling(false);
    }
  };

  const handleSave = async () => {
    const nextEmail = email.trim();
    if (config.email_enabled && !nextEmail) {
      showMessage('请先填写邮箱地址，或关闭邮件通知', 'error');
      return;
    }
    setLoading(true);
    try {
      if (nextEmail !== (currentUser.email || '').trim()) {
        await axios.put(`/api/account`, { email: nextEmail });
        if (typeof onUserUpdate === 'function') {
          onUserUpdate({ ...currentUser, email: nextEmail });
        }
      }
      const response = await axios.post(`/api/account/config`, config);
      if (response.data.success) {
        showMessage('配置保存成功！', 'success');
      } else {
        showMessage('配置保存失败', 'error');
      }
    } catch (error) {
      console.error('保存配置失败:', error);
      showMessage('保存配置失败', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleSaveSystemIntervals = async () => {
    const day = parseInt(String(systemIntervals.check_interval_day), 10);
    const night = parseInt(String(systemIntervals.check_interval_night), 10);
    const ok = (n) => Number.isFinite(n) && n > 0;
    if (![day, night].every(ok)) {
      showMessage('请输入有效的检查间隔（秒）', 'error');
      return;
    }
    setLoading(true);
    try {
      const response = await axios.post('/api/system/config', {
        check_interval_day: day,
        check_interval_night: night
      });
      if (response.data.success) {
        showMessage('检查频率已更新', 'success');
      } else {
        showMessage(response.data.message || '保存失败', 'error');
      }
    } catch (error) {
      console.error('保存检查频率失败:', error);
      showMessage('保存检查频率失败', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleSaveSystemEmail = async () => {
    const port = parseInt(String(systemEmail.smtp_port), 10);
    if (!Number.isFinite(port) || port <= 0) {
      showMessage('请输入有效的 SMTP 端口', 'error');
      return;
    }
    if (systemEmail.smtp_enabled) {
      if (!systemEmail.smtp_server) {
        showMessage('请输入 SMTP Server', 'error');
        return;
      }
      if (!systemEmail.smtp_username) {
        showMessage('请输入 SMTP Username', 'error');
        return;
      }
      if (!systemEmail.sender_email) {
        showMessage('请输入发件人邮箱（Sender Email）', 'error');
        return;
      }
      if (!systemEmail.smtp_password_set && !systemEmail.smtp_password) {
        showMessage('首次启用请填写 SMTP Password', 'error');
        return;
      }
    }
    setLoading(true);
    try {
      const patch = {
        smtp_enabled: Boolean(systemEmail.smtp_enabled),
        smtp_server: systemEmail.smtp_server,
        smtp_port: port,
        smtp_username: systemEmail.smtp_username,
        sender_email: systemEmail.sender_email
      };
      if (systemEmail.smtp_password && systemEmail.smtp_password.trim()) {
        patch.smtp_password = systemEmail.smtp_password.trim();
      }
      const response = await axios.post('/api/system/config', patch);
      if (response.data.success) {
        showMessage('系统邮件设置已保存', 'success');
        setSystemEmail(prev => ({ ...prev, smtp_password: '' }));
        await fetchSystemConfig();
      } else {
        showMessage(response.data.message || '保存失败', 'error');
      }
    } catch (error) {
      console.error('保存系统邮件设置失败:', error);
      showMessage('保存系统邮件设置失败', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleTestSystemEmail = async () => {
    try {
      const res = await axios.post('/api/system/test/email');
      if (res.data && res.data.success) {
        showMessage(`测试邮件已发送至：${res.data.to || '账号邮箱'}`, 'success');
      } else {
        showMessage(res.data?.message || '测试邮件发送失败', 'error');
      }
    } catch (error) {
      console.error('系统邮箱测试失败:', error);
      const msg = error?.response?.data?.message;
      showMessage(msg || '系统邮箱测试失败', 'error');
    }
  };

  const handleTestWechat = async () => {
    if (!config.wechat_webhook) {
      showMessage('请先填写企业微信Webhook地址', 'error');
      return;
    }
    setTestingWechat(true);
    try {
      const response = await axios.post('/api/test/wechat', {
        webhook: config.wechat_webhook
      });
      if (response.data.success) {
        showMessage('测试消息发送成功！请检查企业微信', 'success');
      } else {
        showMessage(`测试失败：${response.data.message}`, 'error');
      }
    } catch (error) {
      console.error('测试失败:', error);
      showMessage(error?.response?.data?.message || '测试消息发送失败', 'error');
    } finally {
      setTestingWechat(false);
    }
  };

  const handleTestTelegram = async () => {
    if (!config.telegram_bot_token || !config.telegram_chat_id) {
      showMessage('请先填写Telegram Bot Token和Chat ID', 'error');
      return;
    }
    setTestingTelegram(true);
    try {
      const response = await axios.post('/api/test/telegram', {
        bot_token: config.telegram_bot_token,
        chat_id: config.telegram_chat_id
      });
      if (response.data.success) {
        showMessage('测试消息发送成功！请检查Telegram', 'success');
      } else {
        showMessage(`测试失败：${response.data.message}`, 'error');
      }
    } catch (error) {
      console.error('测试失败:', error);
      showMessage(error?.response?.data?.message || '测试消息发送失败', 'error');
    } finally {
      setTestingTelegram(false);
    }
  };

  const handleTestEmail = async () => {
    const nextEmail = email.trim();
    if (!nextEmail) {
      showMessage('未设置邮箱地址，请先填写并保存邮箱', 'error');
      return;
    }
    if (nextEmail !== (currentUser.email || '').trim()) {
      showMessage('邮箱有未保存修改，请先保存配置后再发送测试邮件', 'error');
      return;
    }
    setTestingEmail(true);
    try {
      const response = await axios.post('/api/test/email');
      if (response.data.success) {
        showMessage('测试邮件已发送！请检查邮箱（包括垃圾箱）', 'success');
      } else {
        showMessage(`测试失败：${response.data.message}`, 'error');
      }
    } catch (error) {
      console.error('测试失败:', error);
      showMessage('测试邮件发送失败', 'error');
    } finally {
      setTestingEmail(false);
    }
  };

  return (
    <div className="settings">
      <h2>⚙️ 设置</h2>
      {message.text && (
        <div className={`message ${message.type}`}>
          {message.text}
        </div>
      )}

      <div className="settings-section">
        <div className="section-header">
          <h3>📧 邮件通知</h3>
          <label className="switch">
            <input
              type="checkbox"
              name="email_enabled"
              checked={config.email_enabled}
              onChange={handleInputChange}
            />
            <span className="slider"></span>
          </label>
        </div>
        <div className="setting-item">
          <label>邮箱地址</label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="your-email@example.com"
          />
          <p className="hint">
            填写接收成绩通知的邮箱，保存后立即生效。
          </p>
        </div>
        <button
          className="test-btn"
          onClick={handleTestEmail}
          disabled={!config.email_enabled || !email.trim() || testingEmail}
        >
          {testingEmail ? '发送中...' : '📤 发送测试邮件'}
        </button>
      </div>

      <div className="settings-section">
        <div className="section-header">
          <h3>📱 企业微信通知</h3>
          <label className="switch">
            <input
              type="checkbox"
              name="wechat_enabled"
              checked={config.wechat_enabled}
              onChange={handleInputChange}
            />
            <span className="slider"></span>
          </label>
        </div>
        <div className="setting-item">
          <label>Webhook URL</label>
          <input
            type="text"
            name="wechat_webhook"
            value={config.wechat_webhook}
            onChange={handleInputChange}
            placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxxxx"
            disabled={!config.wechat_enabled}
          />
          <p className="hint">在企业微信群聊中添加机器人，获取Webhook地址</p>
        </div>
        <button
          className="test-btn"
          onClick={handleTestWechat}
          disabled={!config.wechat_enabled || testingWechat}
        >
          {testingWechat ? '发送中...' : '📤 发送测试消息'}
        </button>
      </div>

      <div className="settings-section">
        <div className="section-header">
          <h3>✈️ Telegram通知</h3>
          <label className="switch">
            <input
              type="checkbox"
              name="telegram_enabled"
              checked={config.telegram_enabled}
              onChange={handleInputChange}
            />
            <span className="slider"></span>
          </label>
        </div>
        <div className="setting-item">
          <label>Bot Token</label>
          <input
            type="text"
            name="telegram_bot_token"
            value={config.telegram_bot_token}
            onChange={handleInputChange}
            placeholder="123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
            disabled={!config.telegram_enabled}
          />
          <p className="hint">通过 @BotFather 创建机器人获取Token</p>
        </div>
        <div className="setting-item">
          <label>Chat ID</label>
          <input
            type="text"
            name="telegram_chat_id"
            value={config.telegram_chat_id}
            onChange={handleInputChange}
            placeholder="123456789 或 @channel_name"
            disabled={!config.telegram_enabled}
          />
          <p className="hint">你的用户ID或频道ID，可通过 @userinfobot 获取</p>
        </div>
        <button
          className="test-btn"
          onClick={handleTestTelegram}
          disabled={!config.telegram_enabled || testingTelegram}
        >
          {testingTelegram ? '发送中...' : '📤 发送测试消息'}
        </button>
      </div>

      <div className="settings-section">
        <div className="section-header">
          <h3>📅 每日报告</h3>
          <label className="switch">
            <input
              type="checkbox"
              checked={dailyReportEnabled}
              disabled={dailyReportToggling}
              onChange={(e) => handleDailyReportToggle(e.target.checked)}
            />
            <span className="slider"></span>
          </label>
        </div>
        <p className="hint">
          每晚 22:00 汇总当日新出成绩并推送。
        </p>
      </div>

      <div className="settings-actions">
        <button
          className="save-btn"
          onClick={handleSave}
          disabled={loading}
        >
          {loading ? '保存中...' : '💾 保存配置'}
        </button>
      </div>

      <div className="settings-info">
        <h4>ℹ️ 使用说明</h4>
        <ul>
          <li>可以同时启用多种通知方式</li>
          <li>邮件通知只需要填写自己的接收邮箱</li>
          <li>保存配置后会立即生效</li>
          <li>建议先发送测试消息确认配置正确</li>
          <li>新成绩出现时会自动发送通知</li>
        </ul>
      </div>

      <div className="settings-section">
        <div className="section-header">
          <h3>⏱️ 检查成绩频率</h3>
        </div>
        <div className="setting-item">
          <label>白天 6:00-24:00（秒）</label>
          <input
            type="number"
            min="1"
            step="1"
            value={systemIntervals.check_interval_day}
            onChange={(e) => setSystemIntervals(prev => ({ ...prev, check_interval_day: e.target.value }))}
            placeholder="例如 60"
          />
        </div>
        <div className="setting-item">
          <label>夜间 0:00-6:00（秒）</label>
          <input
            type="number"
            min="1"
            step="1"
            value={systemIntervals.check_interval_night}
            onChange={(e) => setSystemIntervals(prev => ({ ...prev, check_interval_night: e.target.value }))}
            placeholder="例如 300"
          />
          <p className="hint">支持自定义秒数；频率越高越及时，但也越占资源。</p>
        </div>
        <button
          className="test-btn"
          onClick={handleSaveSystemIntervals}
          disabled={loading}
        >
          💾 保存检查频率
        </button>
      </div>

      <div className="settings-section">
        <div className="section-header">
          <h3>📮 系统邮件设置</h3>
        </div>
        <div className="setting-item">
          <label>启用系统邮件通知</label>
          <label className="switch">
            <input
              type="checkbox"
              checked={systemEmail.smtp_enabled}
              onChange={(e) => setSystemEmail(prev => ({ ...prev, smtp_enabled: e.target.checked }))}
            />
            <span className="slider"></span>
          </label>
          <p className="hint">开启后，启用“邮件通知”时将通过此邮箱发出。</p>
        </div>
        <div className="setting-item">
          <label>SMTP Server</label>
          <input
            type="text"
            value={systemEmail.smtp_server}
            onChange={(e) => setSystemEmail(prev => ({ ...prev, smtp_server: e.target.value }))}
            placeholder="例如：smtp.resend.com"
            disabled={!systemEmail.smtp_enabled}
          />
        </div>
        <div className="setting-item">
          <label>SMTP Port</label>
          <input
            type="text"
            value={String(systemEmail.smtp_port)}
            onChange={(e) => setSystemEmail(prev => ({ ...prev, smtp_port: e.target.value }))}
            placeholder="465"
            disabled={!systemEmail.smtp_enabled}
          />
        </div>
        <div className="setting-item">
          <label>SMTP Username</label>
          <input
            type="text"
            value={systemEmail.smtp_username}
            onChange={(e) => setSystemEmail(prev => ({ ...prev, smtp_username: e.target.value }))}
            placeholder="例如：resend"
            disabled={!systemEmail.smtp_enabled}
          />
        </div>
        <div className="setting-item">
          <label>SMTP Password（仅保存，不回显）</label>
          <input
            type="password"
            value={systemEmail.smtp_password}
            onChange={(e) => setSystemEmail(prev => ({ ...prev, smtp_password: e.target.value }))}
            placeholder={systemEmail.smtp_password_set ? '已设置（留空则不修改）' : '首次启用请填写'}
            disabled={!systemEmail.smtp_enabled}
            autoComplete="new-password"
          />
        </div>
        <div className="setting-item">
          <label>发件人邮箱（Sender Email）</label>
          <input
            type="text"
            value={systemEmail.sender_email}
            onChange={(e) => setSystemEmail(prev => ({ ...prev, sender_email: e.target.value }))}
            placeholder="例如：admin@yourdomain.com"
            disabled={!systemEmail.smtp_enabled}
          />
        </div>
        <button
          className="test-btn"
          onClick={handleSaveSystemEmail}
          disabled={loading}
        >
          💾 保存系统邮件设置
        </button>
        <button
          className="test-btn"
          onClick={handleTestSystemEmail}
          disabled={loading || !systemEmail.smtp_enabled}
        >
          📤 发送系统测试邮件
        </button>
      </div>

    </div>
  );
}

export default Settings;
