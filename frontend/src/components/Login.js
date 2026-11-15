import React, { useState } from 'react';
import axios from 'axios';
import './Login.css';
function Login({ onLoginSuccess }) {
  const [formData, setFormData] = useState({
    stu_id: '',
    stu_pwd: ''
  });
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState({ text: '', type: '' });
  const handleInputChange = (e) => {
    const { name, value } = e.target;
    setFormData(prev => ({
      ...prev,
      [name]: value
    }));
  };
  const showMessage = (text, type = 'info') => {
    setMessage({ text, type });
    setTimeout(() => setMessage({ text: '', type: '' }), 5000);
  };
  const submitLogin = async (payload = formData) => {
    const response = await axios.post('/api/login', payload, {
      withCredentials: true
    });
    return response.data;
  };
  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!formData.stu_id || !formData.stu_pwd) {
      showMessage('请输入学号和密码', 'error');
      return;
    }
    setLoading(true);
    try {
      const data = await submitLogin(formData);
      if (data.success) {
        showMessage(data.message, 'success');
        setTimeout(() => {
          onLoginSuccess(data.user);
        }, 1000);
      } else {
        showMessage(data.message || '登录失败', 'error');
      }
    } catch (error) {
      console.error('登录失败:', error);
      const payload = error?.response?.data;
      if (payload?.require_reactivation) {
        const ok = window.confirm(payload.message || '检测到该账号曾注销，是否重新注册？');
        if (!ok) {
          showMessage('已取消重新注册', 'info');
          return;
        }
        try {
          const data = await submitLogin({
            ...formData,
            confirm_reactivate: true
          });
          if (data.success) {
            showMessage(data.message || '重新注册成功', 'success');
            setTimeout(() => {
              onLoginSuccess(data.user);
            }, 1000);
          } else {
            showMessage(data.message || '重新注册失败', 'error');
          }
        } catch (retryError) {
          console.error('重新注册失败:', retryError);
          const retryPayload = retryError?.response?.data;
          showMessage(retryPayload?.message || '重新注册失败，请检查网络连接', 'error');
        }
      } else if (payload?.message) {
        showMessage(payload.message, 'error');
      } else {
        showMessage('登录失败，请检查网络连接', 'error');
      }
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
        {message.text && (
          <div className={`login-message ${message.type}`}>
            {message.text}
          </div>
        )}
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
              placeholder="教务系统密码"
              disabled={loading}
              autoComplete="current-password"
            />
          </div>
          <button type="submit" className="login-btn" disabled={loading}>
            {loading ? '登录中...' : '登录'}
          </button>
        </form>
        <div className="login-footer">
          <p className="hint">💡 提示</p>
          <ul>
            <li>使用教务系统账号密码登录</li>
            <li>登录成功后自动开始监控成绩</li>
          </ul>
        </div>
      </div>
    </div>
  );
}
export default Login;
