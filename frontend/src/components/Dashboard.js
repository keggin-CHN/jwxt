import React from 'react';
import './Dashboard.css';
function Dashboard({ status, dailyGrades, allGrades }) {
  const safeStatus = status || {
    total_courses: 0,
    current_gpa: 0,
    total_credits: 0,
    today_new_count: 0,
    is_running: false,
    last_check_time: null,
    next_check_time: null
  };
  const safeDailyGrades = dailyGrades || [];
  const safeAllGrades = allGrades || [];
  const getScoreFromGPA = (gpa) => {
    const numGPA = parseFloat(gpa);
    if (numGPA >= 4.5) return 95;
    if (numGPA >= 4.0) return 90;
    if (numGPA >= 3.5) return 85;
    if (numGPA >= 3.0) return 80;
    if (numGPA >= 2.5) return 75;
    if (numGPA >= 2.0) return 70;
    if (numGPA >= 1.5) return 65;
    if (numGPA >= 1.0) return 60;
    return 0;
  };
  const calculateAverage = (grades) => {
    if (grades.length === 0) return 0;
    const validGrades = grades.filter(g => !isNaN(parseFloat(g.学分)));
    if (validGrades.length === 0) return 0;
    const totalWeighted = validGrades.reduce((sum, g) => {
      const credit = parseFloat(g.学分);
      let score;
      if (!isNaN(parseFloat(g.成绩))) {
        score = parseFloat(g.成绩);
      } else {
        score = getScoreFromGPA(g.绩点);
      }
      return sum + score * credit;
    }, 0);
    const totalCredits = validGrades.reduce((sum, g) => sum + parseFloat(g.学分), 0);
    return totalCredits > 0 ? (totalWeighted / totalCredits).toFixed(2) : 0;
  };
  return (
    <div className="dashboard">
      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-icon">📚</div>
          <div className="stat-content">
            <h3>总课程数</h3>
            <p className="stat-value">{safeStatus.total_courses}</p>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-icon">📈</div>
          <div className="stat-content">
            <h3>当前GPA</h3>
            <p className="stat-value">{safeStatus.current_gpa ? safeStatus.current_gpa.toFixed(2) : '0.00'}</p>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-icon">📊</div>
          <div className="stat-content">
            <h3>总学分</h3>
            <p className="stat-value">{safeStatus.total_credits ? safeStatus.total_credits.toFixed(1) : '0.0'}</p>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-icon">⭐</div>
          <div className="stat-content">
            <h3>今日新增</h3>
            <p className="stat-value">{safeStatus.today_new_count || 0}</p>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-icon">⭐</div>
          <div className="stat-content">
            <h3>平均分</h3>
            <p className="stat-value">{calculateAverage(safeAllGrades)}</p>
          </div>
        </div>
      </div>
      <div className="monitor-status">
        <h2>📡 监控状态</h2>
        <div className="status-info">
          <div className="status-item">
            <span className="label">运行状态:</span>
            <span className={safeStatus.is_running ? 'value running' : 'value stopped'}>
              {safeStatus.is_running ? '● 运行中' : '○ 已停止'}
            </span>
          </div>
          <div className="status-item">
            <span className="label">最后检查:</span>
            <span className="value">{safeStatus.last_check_time || '暂无'}</span>
          </div>
          <div className="status-item">
            <span className="label">下次检查:</span>
            <span className="value">{safeStatus.next_check_time || '暂无'}</span>
          </div>
        </div>
      </div>
      {safeDailyGrades.length > 0 && (
        <div className="today-grades">
          <h2>🎉 今日新增成绩</h2>
          <div className="today-list">
            {safeDailyGrades.map((grade, index) => (
              <div key={`${grade.课程编号 || 'course'}-${grade.开课学期 || 'term'}-${index}`} className="today-item">
                <span className="course-name">{grade.课程名称}</span>
                <span className="course-score">{grade.成绩}</span>
                <span className="course-gpa">绩点: {grade.绩点}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
export default Dashboard;