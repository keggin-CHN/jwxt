import React, { useState, useEffect } from 'react';
import axios from 'axios';
import { Routes, Route, Navigate, useLocation, useNavigate } from 'react-router-dom';
import './App.css';
import Login from './components/Login';
import Dashboard from './components/Dashboard';
import GradesList from './components/GradesList';
import LogsPanel from './components/LogsPanel';
import GPACalculator from './components/GPACalculator';
import GradeAnalysis from './components/GradeAnalysis';
import Settings from './components/Settings';
import NotificationGuide from './components/NotificationGuide';
axios.defaults.withCredentials = true;
function App() {
  const location = useLocation();
  const navigate = useNavigate();
  const [isLoggedIn, setIsLoggedIn] = useState(false);
  const [currentUser, setCurrentUser] = useState(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [showGuide, setShowGuide] = useState(false);
  const guideSeenKey = (userId) => `jwxt_has_seen_guide:${userId}`;
  const hasSeenGuideLocal = (userId) => {
    try {
      return localStorage.getItem(guideSeenKey(userId)) === '1';
    } catch {
      return false;
    }
  };
  const markSeenGuideLocal = (userId) => {
    try {
      localStorage.setItem(guideSeenKey(userId), '1');
    } catch {
    }
  };
  const [status, setStatus] = useState({
    is_running: false,
    last_check_time: null,
    next_check_time: null,
    total_courses: 0,
    current_gpa: 0.0,
    today_new_count: 0
  });
  const [grades, setGrades] = useState([]);
  const [dailyGrades, setDailyGrades] = useState([]);
  const [logs, setLogs] = useState([]);
  const getActiveTabFromPath = () => {
    const pathname = (location.pathname || '').toLowerCase();
    if (pathname.startsWith('/grades')) return 'grades';
    if (pathname.startsWith('/calculator')) return 'calculator';
    if (pathname.startsWith('/analysis')) return 'analysis';
    if (pathname.startsWith('/settings')) return 'settings';
    if (pathname.startsWith('/logs')) return 'logs';
    return 'dashboard';
  };
  const activeTab = getActiveTabFromPath();
  const changeTab = (tab) => {
    switch (tab) {
      case 'dashboard':
        navigate('/dashboard');
        break;
      case 'grades':
        navigate('/grades');
        break;
      case 'calculator':
        navigate('/calculator');
        break;
      case 'analysis':
        navigate('/analysis');
        break;
      case 'settings':
        navigate('/settings');
        break;
      case 'logs':
        navigate('/logs');
        break;
      default:
        navigate('/dashboard');
    }
  };
  useEffect(() => {
    checkAuth();
  }, []);
  useEffect(() => {
    if (isLoggedIn && currentUser) {
      fetchData();
      const interval = setInterval(fetchData, 5000);
      return () => clearInterval(interval);
    }
  }, [isLoggedIn, currentUser]);
  const checkAuth = async () => {
    try {
      const response = await axios.get('/api/current-user');
      if (response.data.success) {
        setCurrentUser(response.data.user);
        setIsLoggedIn(true);
      }
    } catch (error) {
      setIsLoggedIn(false);
    } finally {
      setCheckingAuth(false);
    }
  };
  const fetchData = async () => {
    try {
      const [statusRes, gradesRes, dailyRes, logsRes] = await Promise.all([
        axios.get('/api/status').catch(() => ({ data: null })),
        axios.get('/api/account/grades').catch(() => ({ data: null })),
        axios.get('/api/account/daily').catch(() => ({ data: null })),
        axios.get('/api/logs').catch(() => ({ data: null }))
      ]);
      const isJsonEqual = (a, b) => {
        try {
          return JSON.stringify(a) === JSON.stringify(b);
        } catch {
          return false;
        }
      };
      const statusPatch = statusRes?.data && typeof statusRes.data === 'object' ? statusRes.data : {};
      const gradesPayload = gradesRes?.data;
      const gradesList = Array.isArray(gradesPayload?.grades)
        ? gradesPayload.grades
        : (Array.isArray(gradesPayload) ? gradesPayload : null);
      const userStatusPatch = gradesPayload?.status && typeof gradesPayload.status === 'object' ? gradesPayload.status : {};
      setStatus(prev => {
        const merged = { ...prev, ...statusPatch, ...userStatusPatch };
        return isJsonEqual(prev, merged) ? prev : merged;
      });
      if (gradesList) {
        setGrades(prev => (isJsonEqual(prev, gradesList) ? prev : gradesList));
      }
      const dailyPayload = dailyRes?.data;
      const nextDaily = Array.isArray(dailyPayload) ? dailyPayload : (dailyPayload?.daily_grades || dailyPayload?.grades || []);
      setDailyGrades(prev => (isJsonEqual(prev, nextDaily) ? prev : nextDaily));
      const nextLogs = logsRes?.data;
      if (Array.isArray(nextLogs)) {
        setLogs(prev => (isJsonEqual(prev, nextLogs) ? prev : nextLogs));
      }
    } catch (error) {
      if (error.response && error.response.data && error.response.data.require_login) {
        setIsLoggedIn(false);
        setCurrentUser(null);
      }
    }
  };
  const handleLoginSuccess = (user) => {
    setCurrentUser(user);
    setIsLoggedIn(true);
    if (!user.has_seen_guide && !hasSeenGuideLocal(user.id)) {
      setShowGuide(true);
    }
  };
  const handleGuideComplete = async () => {
    try {
      if (currentUser && currentUser.id) {
        await axios.put(
          `/api/account`,
          { has_seen_guide: true },
          { withCredentials: true }
        );
        markSeenGuideLocal(currentUser.id);
      }
    } catch (error) {
      console.error('更新失败:', error);
      if (currentUser && currentUser.id) {
        markSeenGuideLocal(currentUser.id);
      }
    } finally {
      setShowGuide(false);
      await checkAuth();
    }
  };
  const handleGuideSkip = async () => {
    try {
      await axios.put(
        `/api/account`,
        { has_seen_guide: true },
        { withCredentials: true }
      );
      markSeenGuideLocal(currentUser.id);
      setShowGuide(false);
      await checkAuth();
    } catch (error) {
      console.error('更新失败:', error);
      if (currentUser && currentUser.id) {
        markSeenGuideLocal(currentUser.id);
      }
      setShowGuide(false);
    }
  };
  const handleLogout = async () => {
    try {
      await axios.post('/api/logout');
      setIsLoggedIn(false);
      setCurrentUser(null);
      navigate('/');
    } catch (error) {
      console.error('退出失败:', error);
    }
  };
  if (checkingAuth) {
    return (
      <div className="loading-container">
        <div className="loading-spinner"></div>
        <p>加载中...</p>
      </div>
    );
  }
  if (!isLoggedIn) {
    return (
      <div className="app-shell">
        <div className="app-bg" aria-hidden="true" />
        <div className="App App--login">
          <Login onLoginSuccess={handleLoginSuccess} />
        </div>
      </div>
    );
  }
  return (
    <div className="app-shell">
      <div className="app-bg" aria-hidden="true" />
      <div className="App">
      <header className="header">
        <div className="header-left">
          <h1>🎓 成绩监控系统</h1>
          <p>南京林业大学 - Grade Monitor</p>
        </div>
        <div className="header-right">
          <span className="user-info">
            👤 {currentUser.name || currentUser.stu_id}
          </span>
          <button className="logout-btn" onClick={handleLogout}>
            🚪 退出登录
          </button>
        </div>
      </header>
      <nav className="nav-tabs">
        <button
          className={activeTab === 'dashboard' ? 'active' : ''}
          onClick={() => changeTab('dashboard')}
        >
          📊 仪表盘
        </button>
        <button
          className={activeTab === 'grades' ? 'active' : ''}
          onClick={() => changeTab('grades')}
        >
          📚 成绩列表
        </button>
        <button
          className={activeTab === 'calculator' ? 'active' : ''}
          onClick={() => changeTab('calculator')}
        >
          🎯 绩点估算
        </button>
        <button
          className={activeTab === 'analysis' ? 'active' : ''}
          onClick={() => changeTab('analysis')}
        >
          📈 成绩分析
        </button>
        <button
          className={activeTab === 'settings' ? 'active' : ''}
          onClick={() => changeTab('settings')}
        >
          ⚙️ 设置
        </button>
        <button
          className={activeTab === 'logs' ? 'active' : ''}
          onClick={() => changeTab('logs')}
        >
          📝 运行日志
        </button>
      </nav>
      <main className="main-content">
        <Routes>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route
            path="/dashboard"
            element={
              <Dashboard
                status={status}
                dailyGrades={dailyGrades}
                allGrades={grades}
                currentUser={currentUser}
              />
            }
          />
          <Route
            path="/grades"
            element={<GradesList grades={grades} dailyGrades={dailyGrades} />}
          />
          <Route
            path="/calculator"
            element={
              <GPACalculator
                currentGrades={grades}
                currentGPA={status.current_gpa || 0}
                currentCredits={status.total_credits || 0}
                currentAvgScore={status.current_avg_score || 0}
                currentUser={currentUser}
              />
            }
          />
          <Route
            path="/analysis"
            element={<GradeAnalysis grades={grades} />}
          />
          <Route
            path="/settings"
            element={
              <Settings
                currentUser={currentUser}
                onUserUpdate={setCurrentUser}
              />
            }
          />
          <Route path="/logs" element={<LogsPanel logs={logs} onRefresh={fetchData} />} />
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </main>
      <footer className="footer">
        <p>系统状态: <span className={status.is_running ? 'status-running' : 'status-stopped'}>
          {status.is_running ? '● 运行中' : '○ 已停止'}
        </span></p>
        <p>最后更新: {new Date().toLocaleString('zh-CN')}</p>
      </footer>
      {}
      {showGuide && (
        <NotificationGuide
          user={currentUser}
          onComplete={handleGuideComplete}
          onSkip={handleGuideSkip}
        />
      )}
      </div>
    </div>
  );
}

export default App;
