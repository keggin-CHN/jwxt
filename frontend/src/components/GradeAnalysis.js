import React, { useMemo, useState } from 'react';
import {
  Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
  PieChart, Pie, Cell, BarChart, Bar, Area, ComposedChart
} from 'recharts';
import './GradeAnalysis.css';
function GradeAnalysis({ grades }) {
  const safeGrades = grades || [];
  const [activeScoreSlice, setActiveScoreSlice] = useState(null);
  const isMobile = typeof window !== 'undefined' ? window.innerWidth <= 768 : false;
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
  const getNumericScore = (grade) => {
    if (!isNaN(parseFloat(grade.成绩))) {
      return parseFloat(grade.成绩);
    }
    return getScoreFromGPA(grade.绩点);
  };
  const semesterData = useMemo(() => {
    const grouped = {};
    safeGrades.forEach(grade => {
      const semester = grade.开课学期 || '未知学期';
      if (!grouped[semester]) {
        grouped[semester] = [];
      }
      grouped[semester].push(grade);
    });
    const result = Object.entries(grouped).map(([semester, courses]) => {
      const validCourses = courses.filter(c => !isNaN(parseFloat(c.学分)) && !isNaN(parseFloat(c.绩点)));
      const totalGPAWeight = validCourses.reduce((sum, c) => sum + parseFloat(c.学分) * parseFloat(c.绩点), 0);
      const totalCredits = validCourses.reduce((sum, c) => sum + parseFloat(c.学分), 0);
      const gpa = totalCredits > 0 ? totalGPAWeight / totalCredits : 0;
      const totalScoreWeight = validCourses.reduce((sum, c) => {
        const score = getNumericScore(c);
        return sum + parseFloat(c.学分) * score;
      }, 0);
      const avgScore = totalCredits > 0 ? totalScoreWeight / totalCredits : 0;
      let highest = null;
      let lowest = null;
      validCourses.forEach(c => {
        const score = getNumericScore(c);
        if (!highest || score > getNumericScore(highest)) highest = c;
        if (!lowest || score < getNumericScore(lowest)) lowest = c;
      });
      const natureStats = {};
      courses.forEach(c => {
        const nature = c.课程性质 || '其他';
        if (!natureStats[nature]) {
          natureStats[nature] = { count: 0, credits: 0 };
        }
        natureStats[nature].count++;
        natureStats[nature].credits += parseFloat(c.学分) || 0;
      });
      return {
        semester,
        courses,
        courseCount: courses.length,
        totalCredits: totalCredits.toFixed(1),
        gpa: gpa.toFixed(2),
        avgScore: avgScore.toFixed(2),
        highest,
        lowest,
        natureStats
      };
    });
    result.sort((a, b) => a.semester.localeCompare(b.semester));
    return result;
  }, [safeGrades]);
  const gpaTrendData = useMemo(() => {
    return semesterData.map(s => ({
      name: s.semester.replace(/(\d{4})-(\d{4})-(\d)/, '$1-$2学年第$3学期').replace('第1学期', '上').replace('第2学期', '下'),
      shortName: s.semester.split('-').slice(-1)[0] === '1' ? 
        s.semester.substring(0, 9) + '上' : 
        s.semester.substring(0, 9) + '下',
      GPA: parseFloat(s.gpa),
      平均分: parseFloat(s.avgScore)
    }));
  }, [semesterData]);
  const cumulativeStats = useMemo(() => {
    const validGrades = safeGrades.filter(g => !isNaN(parseFloat(g.学分)) && !isNaN(parseFloat(g.绩点)));
    const totalGPAWeight = validGrades.reduce((sum, g) => sum + parseFloat(g.学分) * parseFloat(g.绩点), 0);
    const totalCredits = validGrades.reduce((sum, g) => sum + parseFloat(g.学分), 0);
    const totalScoreWeight = validGrades.reduce((sum, g) => {
      const score = getNumericScore(g);
      return sum + parseFloat(g.学分) * score;
    }, 0);
    return {
      totalCourses: safeGrades.length,
      totalCredits: totalCredits.toFixed(1),
      cumulativeGPA: totalCredits > 0 ? (totalGPAWeight / totalCredits).toFixed(2) : '0.00',
      cumulativeAvgScore: totalCredits > 0 ? (totalScoreWeight / totalCredits).toFixed(2) : '0.00'
    };
  }, [safeGrades]);
  const scoreDistribution = useMemo(() => {
    const distribution = {
      '优秀(≥90)': 0,
      '良好(80-89)': 0,
      '中等(70-79)': 0,
      '及格(60-69)': 0,
      '不及格(<60)': 0
    };
    safeGrades.forEach(g => {
      const score = getNumericScore(g);
      if (score >= 90) distribution['优秀(≥90)']++;
      else if (score >= 80) distribution['良好(80-89)']++;
      else if (score >= 70) distribution['中等(70-79)']++;
      else if (score >= 60) distribution['及格(60-69)']++;
      else distribution['不及格(<60)']++;
    });
    return Object.entries(distribution).map(([name, value]) => ({ name, value }));
  }, [safeGrades]);
  const visibleScoreDistribution = useMemo(
    () => scoreDistribution.filter(d => d.value > 0),
    [scoreDistribution]
  );
  const courseNatureData = useMemo(() => {
    const natureStats = {};
    safeGrades.forEach(g => {
      const nature = g.课程性质 || '其他';
      if (!natureStats[nature]) {
        natureStats[nature] = { count: 0, credits: 0, gpaSum: 0 };
      }
      natureStats[nature].count++;
      natureStats[nature].credits += parseFloat(g.学分) || 0;
      natureStats[nature].gpaSum += (parseFloat(g.学分) || 0) * (parseFloat(g.绩点) || 0);
    });
    return Object.entries(natureStats).map(([name, data]) => ({
      name,
      count: data.count,
      credits: data.credits.toFixed(1),
      avgGPA: data.credits > 0 ? (data.gpaSum / data.credits).toFixed(2) : '0.00'
    }));
  }, [safeGrades]);
  const COLORS = ['#10b981', '#3b82f6', '#f59e0b', '#8b5cf6', '#ef4444', '#06b6d4', '#ec4899'];
  const DIST_COLORS = ['#10b981', '#3b82f6', '#f59e0b', '#f97316', '#ef4444'];
  if (safeGrades.length === 0) {
    return (
      <div className="grade-analysis">
        <div className="analysis-header">
          <h2>📈 成绩分析</h2>
          <p className="description">分析您的学业表现趋势和统计数据</p>
        </div>
        <div className="empty-state">
          <p>📭 暂无成绩数据</p>
          <p className="hint">成绩列表中有数据后，这里会显示详细分析</p>
        </div>
      </div>
    );
  }
  return (
    <div className="grade-analysis">
      <div className="analysis-header">
        <h2>📈 成绩分析</h2>
        <p className="description">分析您的学业表现趋势和统计数据</p>
      </div>
      {}
      <div className="cumulative-stats">
        <div className="stat-card card-gpa">
          <div className="card-glow"></div>
          <div className="stat-icon">🎓</div>
          <div className="stat-content">
            <div className="stat-label">累计GPA</div>
            <div className="stat-value">{cumulativeStats.cumulativeGPA}</div>
          </div>
          <div className="card-decoration"></div>
        </div>
        <div className="stat-card card-score">
          <div className="card-glow"></div>
          <div className="stat-icon">📊</div>
          <div className="stat-content">
            <div className="stat-label">累计平均分</div>
            <div className="stat-value">{cumulativeStats.cumulativeAvgScore}</div>
          </div>
          <div className="card-decoration"></div>
        </div>
        <div className="stat-card card-credits">
          <div className="card-glow"></div>
          <div className="stat-icon">📚</div>
          <div className="stat-content">
            <div className="stat-label">累计学分</div>
            <div className="stat-value">{cumulativeStats.totalCredits}</div>
          </div>
          <div className="card-decoration"></div>
        </div>
        <div className="stat-card card-courses">
          <div className="card-glow"></div>
          <div className="stat-icon">📖</div>
          <div className="stat-content">
            <div className="stat-label">总课程数</div>
            <div className="stat-value">{cumulativeStats.totalCourses}</div>
          </div>
          <div className="card-decoration"></div>
        </div>
      </div>
      {}
      <div className="chart-section">
        <div className="chart-card trend-chart">
          <h3>📈 GPA & 平均分趋势</h3>
          <div className="chart-container">
            <ResponsiveContainer width="100%" height={isMobile ? 260 : 320}>
              <ComposedChart data={gpaTrendData} margin={{ top: 20, right: isMobile ? 8 : 30, left: isMobile ? -24 : 0, bottom: isMobile ? 20 : 5 }}>
                <defs>
                  <linearGradient id="gpaGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#667eea" stopOpacity={0.3}/>
                    <stop offset="95%" stopColor="#667eea" stopOpacity={0}/>
                  </linearGradient>
                  <linearGradient id="scoreGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10b981" stopOpacity={0.3}/>
                    <stop offset="95%" stopColor="#10b981" stopOpacity={0}/>
                  </linearGradient>
                  <linearGradient id="gpaLineGradient" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#667eea"/>
                    <stop offset="50%" stopColor="#764ba2"/>
                    <stop offset="100%" stopColor="#f093fb"/>
                  </linearGradient>
                  <linearGradient id="scoreLineGradient" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#11998e"/>
                    <stop offset="50%" stopColor="#38ef7d"/>
                    <stop offset="100%" stopColor="#56ab2f"/>
                  </linearGradient>
                  <filter id="glow">
                    <feGaussianBlur stdDeviation="3" result="coloredBlur"/>
                    <feMerge>
                      <feMergeNode in="coloredBlur"/>
                      <feMergeNode in="SourceGraphic"/>
                    </feMerge>
                  </filter>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" vertical={false} />
                <XAxis 
                  dataKey="shortName" 
                  tick={{ fontSize: isMobile ? 10 : 12, fill: '#6b7280' }} 
                  axisLine={{ stroke: '#e5e7eb' }}
                  interval={0}
                  angle={isMobile ? -18 : 0}
                  textAnchor={isMobile ? 'end' : 'middle'}
                  height={isMobile ? 50 : 30}
                />
                <YAxis yAxisId="left" hide={isMobile} domain={[0, 5]} tick={{ fontSize: 12, fill: '#667eea' }} axisLine={{ stroke: '#667eea' }} />
                <YAxis yAxisId="right" hide={isMobile} orientation="right" domain={[0, 100]} tick={{ fontSize: 12, fill: '#10b981' }} axisLine={{ stroke: '#10b981' }} />
                <Tooltip 
                  contentStyle={{ 
                    backgroundColor: 'rgba(255,255,255,0.95)', 
                    border: 'none',
                    borderRadius: '12px',
                    boxShadow: '0 10px 40px rgba(0,0,0,0.15)',
                    padding: '12px 16px'
                  }}
                  labelStyle={{ fontWeight: 600, marginBottom: 8 }}
                />
                <Legend 
                  wrapperStyle={{ paddingTop: isMobile ? 12 : 20, fontSize: isMobile ? 12 : 14 }}
                  iconType="circle"
                />
                <Area
                  yAxisId="left"
                  type="monotone"
                  dataKey="GPA"
                  fill="url(#gpaGradient)"
                  stroke="none"
                  tooltipType="none"
                  legendType="none"
                />
                <Area
                  yAxisId="right"
                  type="monotone"
                  dataKey="平均分"
                  fill="url(#scoreGradient)"
                  stroke="none"
                  tooltipType="none"
                  legendType="none"
                />
                <Line 
                  yAxisId="left"
                  type="monotone" 
                  dataKey="GPA" 
                  stroke="url(#gpaLineGradient)" 
                  strokeWidth={4}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  filter="url(#glow)"
                  dot={{ fill: '#fff', stroke: '#667eea', strokeWidth: 3, r: 6, filter: 'url(#glow)' }}
                  activeDot={{ r: 10, fill: '#667eea', stroke: '#fff', strokeWidth: 3 }}
                />
                <Line 
                  yAxisId="right"
                  type="monotone" 
                  dataKey="平均分" 
                  stroke="url(#scoreLineGradient)" 
                  strokeWidth={4}
                  strokeDasharray="8 4"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  filter="url(#glow)"
                  dot={{ fill: '#fff', stroke: '#10b981', strokeWidth: 3, r: 6 }}
                  activeDot={{ r: 10, fill: '#10b981', stroke: '#fff', strokeWidth: 3 }}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
      {}
      <div className="distribution-section">
        <div className="chart-card half">
          <h3>📊 成绩分布</h3>
          <div className="chart-container">
            <ResponsiveContainer width="100%" height={isMobile ? 280 : 250}>
              <PieChart>
                <Pie
                  data={visibleScoreDistribution}
                  cx="50%"
                  cy="50%"
                  outerRadius={isMobile ? 62 : 80}
                  fill="#8884d8"
                  dataKey="value"
                  activeIndex={activeScoreSlice}
                  onMouseEnter={(_, index) => setActiveScoreSlice(index)}
                  onMouseLeave={() => setActiveScoreSlice(null)}
                  onClick={(_, index) => setActiveScoreSlice(index)}
                  label={isMobile ? false : ({ name, value }) => `${name}: ${value}`}
                  labelLine={{ stroke: '#6b7280' }}
                >
                  {visibleScoreDistribution.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={DIST_COLORS[index % DIST_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
            {isMobile && (
              <div className="score-distribution-legend">
                {visibleScoreDistribution.map((entry, index) => {
                  const percent = safeGrades.length ? ((entry.value / safeGrades.length) * 100).toFixed(0) : '0';
                  return (
                    <button
                      type="button"
                      key={entry.name}
                      className={`score-legend-item${activeScoreSlice === index ? ' is-active' : ''}`}
                      onClick={() => setActiveScoreSlice(activeScoreSlice === index ? null : index)}
                    >
                      <span className="score-legend-left">
                        <span
                          className="score-legend-dot"
                          style={{ backgroundColor: DIST_COLORS[index % DIST_COLORS.length] }}
                        />
                        <span className="score-legend-name">{entry.name}</span>
                      </span>
                      <span className="score-legend-right">{entry.value}门 · {percent}%</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>
        <div className="chart-card half">
          <h3>📚 课程性质分布</h3>
          <div className="chart-container">
            <ResponsiveContainer width="100%" height={isMobile ? Math.max(260, courseNatureData.length * 42) : 250}>
              <BarChart data={courseNatureData} layout="vertical" margin={{ left: isMobile ? 8 : 80, right: isMobile ? 12 : 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                <XAxis type="number" tick={{ fontSize: isMobile ? 10 : 11 }} />
                <YAxis type="category" dataKey="name" tick={{ fontSize: isMobile ? 10 : 11 }} width={isMobile ? 56 : 80} />
                <Tooltip 
                  formatter={(value, name) => {
                    if (name === 'count') return [value, '课程数'];
                    if (name === 'credits') return [value, '学分'];
                    return [value, name];
                  }}
                />
                <Bar dataKey="count" fill="#3b82f6" name="课程数" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
      {}
      <div className="semester-section">
        <h3>📅 各学期详情</h3>
        <div className="semester-cards">
          {semesterData.map((sem, index) => (
            <div key={sem.semester} className="semester-card">
              <div className="semester-header">
                <span className="semester-name">{sem.semester}</span>
                <span className="semester-badge">第{index + 1}学期</span>
              </div>
              <div className="semester-stats">
                <div className="semester-stat main">
                  <span className="label">GPA</span>
                  <span className="value gpa">{sem.gpa}</span>
                </div>
                <div className="semester-stat main">
                  <span className="label">平均分</span>
                  <span className="value score">{sem.avgScore}</span>
                </div>
                <div className="semester-stat">
                  <span className="label">学分</span>
                  <span className="value">{sem.totalCredits}</span>
                </div>
                <div className="semester-stat">
                  <span className="label">课程数</span>
                  <span className="value">{sem.courseCount}</span>
                </div>
              </div>
              {sem.highest && (
                <div className="semester-highlight">
                  <div className="highlight-item best">
                    <span className="highlight-label">🏆 最高分</span>
                    <span className="highlight-value">
                      {sem.highest.课程名称} ({getNumericScore(sem.highest)}分)
                    </span>
                  </div>
                  <div className="highlight-item worst">
                    <span className="highlight-label">⚠️ 最低分</span>
                    <span className="highlight-value">
                      {sem.lowest.课程名称} ({getNumericScore(sem.lowest)}分)
                    </span>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
export default GradeAnalysis;