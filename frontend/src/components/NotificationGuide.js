import React, { useEffect, useState } from 'react';
import axios from 'axios';
import './NotificationGuide.css';
function NotificationGuide({ user, onComplete, onSkip }) {
  const [step, setStep] = useState(1);
  const [config, setConfig] = useState({
    email_enabled: true,
    email: user.email || '',
    wechat_enabled: false,
    wechat_webhook: '',
    telegram_enabled: false,
    telegram_bot_token: '',
    telegram_chat_id: ''
  });
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState({ text: '', type: '' });
  useEffect(() => {
    let cancelled = false;
    const fetchExistingConfig = async () => {
      if (!user || !user.id) return;
      setConfig({
        email_enabled: true,
        email: user.email || '',
        wechat_enabled: false,
        wechat_webhook: '',
        telegram_enabled: false,
        telegram_bot_token: '',
        telegram_chat_id: ''
      });
      setStep(1);
      setMessage({ text: '', type: '' });
      try {
        const response = await axios.get(`/api/account/config`, { withCredentials: true });
        const payload = response.data;
        const next = payload && payload.config ? payload.config : payload;
        if (!cancelled && next && typeof next === 'object') {
          setConfig(prev => ({
            ...prev,
            ...next,
            email: ((user.email || prev.email || '')).trim()
          }));
        }
      } catch (error) {
        console.error('获取通知配置失败:', error);
      }
    };
    fetchExistingConfig();
    return () => {
      cancelled = true;
    };
  }, [user]);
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
  const handleSave = async () => {
    const hasNotification = config.email_enabled || config.wechat_enabled || config.telegram_enabled;
    if (!hasNotification && step === 3) {
      if (!window.confirm('您未启用任何通知方式，将无法及时收到成绩通知。\n\n确定要跳过配置吗？')) {
        return;
      }
    }
    setSaving(true);
    try {
      const email = (config.email || '').trim();
      const currentEmail = (user.email || '').trim();
      if (email && email !== currentEmail) {
        await axios.put(
          `/api/account`,
          { email },
          { withCredentials: true }
        );
      }
      const notifConfig = {
        email_enabled: Boolean(config.email_enabled),
        wechat_enabled: Boolean(config.wechat_enabled),
        wechat_webhook: config.wechat_webhook,
        telegram_enabled: Boolean(config.telegram_enabled),
        telegram_bot_token: config.telegram_bot_token,
        telegram_chat_id: config.telegram_chat_id
      };
      const response = await axios.post(`/api/account/config`, notifConfig, {
        withCredentials: true
      });
      if (response.data && response.data.success) {
        showMessage('配置保存成功！', 'success');
        setTimeout(() => {
          onComplete();
        }, 1000);
      } else {
        showMessage(response.data.message || '保存失败', 'error');
      }
    } catch (error) {
      console.error('保存失败:', error);
      showMessage('保存失败，请稍后重试', 'error');
    } finally {
      setSaving(false);
    }
  };
  const handleNext = () => {
    if (step < 3) {
      setStep(step + 1);
    } else {
      handleSave();
    }
  };
  const handleBack = () => {
    if (step > 1) {
      setStep(step - 1);
    }
  };
  return (
    <div className="guide-overlay">
      <div className="guide-container">
        <div className="guide-header">
          <h2>🎉 欢迎使用成绩监控系统</h2>
          <p>首次登录，让我们快速配置消息通知</p>
          <div className="guide-progress">
            <div className={`progress-dot ${step >= 1 ? 'active' : ''}`}>1</div>
            <div className={`progress-line ${step >= 2 ? 'active' : ''}`}></div>
            <div className={`progress-dot ${step >= 2 ? 'active' : ''}`}>2</div>
            <div className={`progress-line ${step >= 3 ? 'active' : ''}`}></div>
            <div className={`progress-dot ${step >= 3 ? 'active' : ''}`}>3</div>
          </div>
        </div>
        {message.text && (
          <div className={`guide-message ${message.type}`}>
            {message.text}
          </div>
        )}
        <div className="guide-body">
          {step === 1 && (
            <div className="guide-step">
              <div className="step-icon">📧</div>
              <h3>邮件通知</h3>
              <p className="step-desc">最简单的方式，只需填写邮箱即可接收成绩通知</p>
              <div className="guide-option">
                <label className="switch-label">
                  <input
                    type="checkbox"
                    name="email_enabled"
                    checked={config.email_enabled}
                    onChange={handleInputChange}
                  />
                  <span className="switch-slider"></span>
                  <span className="switch-text">启用邮件通知</span>
                </label>
              </div>
              {config.email_enabled && (
                <div className="guide-input-group">
                  <label>接收邮箱 *</label>
                  <input
                    type="email"
                    name="email"
                    value={config.email}
                    onChange={handleInputChange}
                    placeholder="your-email@example.com"
                  />
                  <p className="input-hint">新成绩将发送到此邮箱</p>
                </div>
              )}
            </div>
          )}
          {step === 2 && (
            <div className="guide-step">
              <div className="step-icon">💬</div>
              <h3>企业微信通知</h3>
              <p className="step-desc">通过企业微信机器人接收通知</p>
              <div className="guide-option">
                <label className="switch-label">
                  <input
                    type="checkbox"
                    name="wechat_enabled"
                    checked={config.wechat_enabled}
                    onChange={handleInputChange}
                  />
                  <span className="switch-slider"></span>
                  <span className="switch-text">启用企业微信通知</span>
                </label>
              </div>
              {config.wechat_enabled && (
                <div className="guide-input-group">
                  <label>Webhook URL *</label>
                  <input
                    type="text"
                    name="wechat_webhook"
                    value={config.wechat_webhook}
                    onChange={handleInputChange}
                    placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxxxx"
                  />
                  <p className="input-hint">
                    在企业微信群聊中添加机器人获取
                  </p>
                </div>
              )}
            </div>
          )}
          {step === 3 && (
            <div className="guide-step">
              <div className="step-icon">✈️</div>
              <h3>Telegram通知</h3>
              <p className="step-desc">通过Telegram机器人接收通知</p>
              <div className="guide-option">
                <label className="switch-label">
                  <input
                    type="checkbox"
                    name="telegram_enabled"
                    checked={config.telegram_enabled}
                    onChange={handleInputChange}
                  />
                  <span className="switch-slider"></span>
                  <span className="switch-text">启用Telegram通知</span>
                </label>
              </div>
              {config.telegram_enabled && (
                <>
                  <div className="guide-input-group">
                    <label>Bot Token *</label>
                    <input
                      type="text"
                      name="telegram_bot_token"
                      value={config.telegram_bot_token}
                      onChange={handleInputChange}
                      placeholder="123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
                    />
                  </div>
                  <div className="guide-input-group">
                    <label>Chat ID *</label>
                    <input
                      type="text"
                      name="telegram_chat_id"
                      value={config.telegram_chat_id}
                      onChange={handleInputChange}
                      placeholder="123456789"
                    />
                  </div>
                  <p className="input-hint">
                    与 @BotFather 创建机器人，与 @userinfobot 获取Chat ID
                  </p>
                </>
              )}
              {!config.email_enabled && !config.wechat_enabled && !config.telegram_enabled && (
                <div className="warning-box">
                  <strong>⚠️ 重要提示</strong>
                  <p>您还未启用任何通知方式！</p>
                  <p>不配置通知将无法及时收到成绩更新。</p>
                  <p>建议至少启用一种通知方式。</p>
                </div>
              )}
            </div>
          )}
        </div>
        <div className="guide-footer">
          <button 
            className="guide-btn guide-btn-skip" 
            onClick={onSkip}
            disabled={saving}
          >
            跳过
          </button>
          <div className="guide-btn-group">
            {step > 1 && (
              <button 
                className="guide-btn guide-btn-back" 
                onClick={handleBack}
                disabled={saving}
              >
                上一步
              </button>
            )}
            <button 
              className="guide-btn guide-btn-next" 
              onClick={handleNext}
              disabled={saving}
            >
              {step === 3 ? (saving ? '保存中...' : '完成') : '下一步'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
export default NotificationGuide;