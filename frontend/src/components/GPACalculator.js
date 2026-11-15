import React, { useState, useMemo, useEffect } from 'react';
import axios from 'axios';
import './GPACalculator.css';
const generateSemesterOptions = () => {
  const semesters = [];
  for (let year = 2024; year <= 2030; year++) {
    semesters.push(`${year}-${year + 1}-1`);
    semesters.push(`${year}-${year + 1}-2`);
  }
  return semesters;
};
const SEMESTER_OPTIONS = generateSemesterOptions();
const getCurrentSemester = () => {
  const now = new Date();
  const year = now.getFullYear();
  const month = now.getMonth() + 1; 
  if (month >= 2 && month <= 7) {
    return `${year - 1}-${year}-2`;
  } else if (month >= 8) {
    return `${year}-${year + 1}-1`;
  } else {
    return `${year - 1}-${year}-1`;
  }
};
function GPACalculator({ currentGrades, currentGPA, currentCredits, currentAvgScore, currentUser }) {
  const safeCurrentGPA = currentGPA || 0;
  const safeCurrentCredits = currentCredits || 0;
  const safeCurrentGrades = currentGrades || [];
  const safeCurrentAvgScore = currentAvgScore || 0;
  const detectedCurrentSemester = useMemo(() => {
    if (safeCurrentGrades.length === 0) return getCurrentSemester();
    const semesters = safeCurrentGrades
      .map(g => g.开课学期)
      .filter(s => s)
      .sort();
    return semesters.length > 0 ? semesters[semesters.length - 1] : getCurrentSemester();
  }, [safeCurrentGrades]);
  const userId = currentUser?.id;
  const localStorageKey = userId ? `virtualCoursesData:${userId}` : 'virtualCoursesData';
  const [selectedSemester, setSelectedSemester] = useState(detectedCurrentSemester);
  const [virtualCourses, setVirtualCourses] = useState([]);
  const [semesterLocked, setSemesterLocked] = useState(false);
  const [courseName, setCourseName] = useState('');
  const [courseCredit, setCourseCredit] = useState('');
  const [courseScore, setCourseScore] = useState('');
  const [editingCourseId, setEditingCourseId] = useState(null);
  const [syncReady, setSyncReady] = useState(false);
  const normalizeSavedPayload = (payload) => {
    const raw = Array.isArray(payload) ? { courses: payload } : (payload || {});
    const semester = (typeof raw.semester === 'string' && raw.semester.trim())
      ? raw.semester.trim()
      : detectedCurrentSemester;
    const courses = (Array.isArray(raw.courses) ? raw.courses : [])
      .filter(course => course && typeof course === 'object')
      .map((course, index) => {
        const score = parseFloat(course.score);
        const credit = parseFloat(course.credit);
        const gpa = parseFloat(course.gpa);
        const normalizedScore = Number.isFinite(score) ? score : 0;
        const normalizedCredit = Number.isFinite(credit) ? credit : 0;
        return {
          id: course.id ?? `${Date.now()}_${index}`,
          name: String(course.name ?? '').trim(),
          credit: normalizedCredit,
          score: normalizedScore,
          gpa: Number.isFinite(gpa) ? gpa : calculateGPAFromScore(normalizedScore),
          semester: String(course.semester || semester)
        };
      })
      .filter(course => course.name && course.credit > 0 && course.score >= 0 && course.score <= 100);
    const semesterLockedValue = typeof raw.semesterLocked === 'boolean'
      ? raw.semesterLocked
      : courses.length > 0;
    return {
      semester,
      courses,
      semesterLocked: semesterLockedValue
    };
  };
  const readLocalData = () => {
    try {
      const scoped = localStorage.getItem(localStorageKey);
      if (scoped) return normalizeSavedPayload(JSON.parse(scoped));
      if (userId) {
        const legacy = localStorage.getItem('virtualCoursesData');
        if (legacy) return normalizeSavedPayload(JSON.parse(legacy));
      }
    } catch (e) {
      console.error('加载本地虚拟课程失败:', e);
    }
    return {
      semester: detectedCurrentSemester,
      courses: [],
      semesterLocked: false
    };
  };
  const writeLocalData = (payload) => {
    try {
      localStorage.setItem(localStorageKey, JSON.stringify(payload));
      if (userId) {
        localStorage.removeItem('virtualCoursesData');
      }
    } catch (e) {
      console.error('保存本地虚拟课程失败:', e);
    }
  };
  const persistData = async (semester, courses, locked = courses.length > 0) => {
    const payload = { semester, courses, semesterLocked: locked };
    writeLocalData(payload);
    if (!userId) return;
    try {
      await axios.post(`/api/account/virtual-courses`, { courses: payload });
    } catch (e) {
      console.error('同步虚拟课程到服务端失败:', e);
    }
  };
  useEffect(() => {
    let cancelled = false;
    const loadData = async () => {
      const localData = readLocalData();
      if (!cancelled) {
        setSelectedSemester(localData.semester);
        setVirtualCourses(localData.courses);
        setSemesterLocked(Boolean(localData.semesterLocked));
      }
      if (!userId) {
        if (!cancelled) setSyncReady(true);
        return;
      }
      try {
        const response = await axios.get(`/api/account/virtual-courses`);
        const serverData = normalizeSavedPayload(response?.data?.courses);
        const hasServerData = serverData.courses.length > 0 || serverData.semesterLocked;
        if (hasServerData) {
          if (!cancelled) {
            setSelectedSemester(serverData.semester);
            setVirtualCourses(serverData.courses);
            setSemesterLocked(Boolean(serverData.semesterLocked));
          }
          writeLocalData(serverData);
        } else if (localData.courses.length > 0 || localData.semesterLocked) {
          await axios.post(`/api/account/virtual-courses`, { courses: localData });
        }
      } catch (e) {
        console.error('加载服务端虚拟课程失败，将使用本地缓存:', e);
      } finally {
        if (!cancelled) setSyncReady(true);
      }
    };
    loadData();
    return () => {
      cancelled = true;
    };
  }, [userId]);
  const resetCourseForm = () => {
    setCourseName('');
    setCourseCredit('');
    setCourseScore('');
  };
  const cancelEditVirtualCourse = () => {
    setEditingCourseId(null);
    resetCourseForm();
  };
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
  const calculateGPAFromScore = (score) => {
    const numScore = parseFloat(score);
    if (numScore >= 95) return 4.5;
    if (numScore >= 90) return 4.0;
    if (numScore >= 85) return 3.5;
    if (numScore >= 80) return 3.0;
    if (numScore >= 75) return 2.5;
    if (numScore >= 70) return 2.0;
    if (numScore >= 65) return 1.5;
    if (numScore >= 60) return 1.0;
    return 0.0;
  };
  const lockSemester = () => {
    if (!selectedSemester) {
      alert('请先选择学期');
      return;
    }
    setSemesterLocked(true);
    persistData(selectedSemester, virtualCourses, true);
  };
  const changeSemester = () => {
    if (virtualCourses.length > 0) {
      if (!window.confirm('更换学期将清空当前所有虚拟课程，确定要继续吗？')) {
        return;
      }
    }
    setVirtualCourses([]);
    setSemesterLocked(false);
    setEditingCourseId(null);
    resetCourseForm();
    persistData(selectedSemester, [], false);
  };
  const addVirtualCourse = () => {
    if (!semesterLocked) {
      alert('请先锁定学期后再添加课程');
      return;
    }
    if (!courseName.trim() || !courseCredit || !courseScore) {
      alert('请填写完整的课程信息');
      return;
    }
    const credit = parseFloat(courseCredit);
    const score = parseFloat(courseScore);
    if (isNaN(credit) || credit <= 0) {
      alert('请输入有效的学分（大于0的数字）');
      return;
    }
    if (isNaN(score) || score < 0 || score > 100) {
      alert('请输入有效的成绩（0-100之间的数字）');
      return;
    }
    const gpa = calculateGPAFromScore(score);
    if (editingCourseId != null) {
      const updatedCourses = virtualCourses.map(course =>
        String(course.id) === String(editingCourseId)
          ? {
              ...course,
              name: courseName.trim(),
              credit: credit,
              score: score,
              gpa: parseFloat(gpa)
            }
          : course
      );
      setVirtualCourses(updatedCourses);
      persistData(selectedSemester, updatedCourses);
      setEditingCourseId(null);
      resetCourseForm();
      return;
    }
    const newCourse = {
      id: Date.now(),
      name: courseName.trim(),
      credit: credit,
      score: score,
      gpa: parseFloat(gpa),
      semester: selectedSemester
    };
    const updatedCourses = [...virtualCourses, newCourse];
    setVirtualCourses(updatedCourses);
    persistData(selectedSemester, updatedCourses);
    resetCourseForm();
  };
  const removeVirtualCourse = (id) => {
    const updatedCourses = virtualCourses.filter(course => String(course.id) !== String(id));
    setVirtualCourses(updatedCourses);
    persistData(selectedSemester, updatedCourses);
    if (String(editingCourseId) === String(id)) {
      setEditingCourseId(null);
      resetCourseForm();
    }
  };
  const editVirtualCourse = (course) => {
    if (!course) return;
    if (!semesterLocked) return;
    setEditingCourseId(course.id);
    setCourseName(String(course.name ?? ''));
    setCourseCredit(String(course.credit ?? ''));
    setCourseScore(String(course.score ?? ''));
  };
  const currentSemesterGrades = useMemo(() => {
    return safeCurrentGrades.filter(g => g.开课学期 === selectedSemester);
  }, [safeCurrentGrades, selectedSemester]);
  const semesterStats = useMemo(() => {
    const existingCredits = currentSemesterGrades.reduce((sum, g) => sum + (parseFloat(g.学分) || 0), 0);
    const existingGPAWeight = currentSemesterGrades.reduce((sum, g) => {
      return sum + (parseFloat(g.学分) || 0) * (parseFloat(g.绩点) || 0);
    }, 0);
    const existingScoreWeight = currentSemesterGrades.reduce((sum, g) => {
      const score = getNumericScore(g);
      return sum + (parseFloat(g.学分) || 0) * score;
    }, 0);
    const virtualCredits = virtualCourses.reduce((sum, c) => sum + c.credit, 0);
    const virtualGPAWeight = virtualCourses.reduce((sum, c) => sum + c.credit * c.gpa, 0);
    const virtualScoreWeight = virtualCourses.reduce((sum, c) => sum + c.credit * c.score, 0);
    const totalCredits = existingCredits + virtualCredits;
    const semesterGPA = totalCredits > 0 ? (existingGPAWeight + virtualGPAWeight) / totalCredits : 0;
    const semesterAvgScore = totalCredits > 0 ? (existingScoreWeight + virtualScoreWeight) / totalCredits : 0;
    return {
      existingCount: currentSemesterGrades.length,
      existingCredits: existingCredits.toFixed(1),
      virtualCount: virtualCourses.length,
      virtualCredits: virtualCredits.toFixed(1),
      totalCredits: totalCredits.toFixed(1),
      semesterGPA: semesterGPA.toFixed(2),
      semesterAvgScore: semesterAvgScore.toFixed(2)
    };
  }, [currentSemesterGrades, virtualCourses]);
  const calculateEstimatedStats = () => {
    const currentWeightedSum = safeCurrentGPA * safeCurrentCredits;
    let virtualCreditsSum = 0;
    let virtualGPAWeightedSum = 0;
    virtualCourses.forEach(course => {
      virtualCreditsSum += course.credit;
      virtualGPAWeightedSum += course.credit * course.gpa;
    });
    const estimatedCredits = safeCurrentCredits + virtualCreditsSum;
    const estimatedGPA = estimatedCredits > 0 
      ? (currentWeightedSum + virtualGPAWeightedSum) / estimatedCredits 
      : 0;
    return {
      estimatedCredits: estimatedCredits.toFixed(1),
      estimatedGPA: estimatedGPA.toFixed(2),
      virtualCreditsSum: virtualCreditsSum.toFixed(1),
      gpaChange: (estimatedGPA - safeCurrentGPA).toFixed(2)
    };
  };
  const stats = calculateEstimatedStats();
  return (
    <div className="gpa-calculator">
      <div className="calculator-header">
        <h2>🎯 绩点估算器</h2>
        <p className="description">添加未出成绩的课程，预测您的最终GPA</p>
        {userId && (
          <p className="semester-hint">
            {syncReady ? '☁️ 已与账号同步（跨设备可见）' : '☁️ 正在同步云端数据...'}
          </p>
        )}
      </div>
      <div className="current-stats">
        <div className="stat-box">
          <span className="stat-label">当前GPA</span>
          <span className="stat-value">{safeCurrentGPA.toFixed(2)}</span>
        </div>
        <div className="stat-box">
          <span className="stat-label">当前平均分</span>
          <span className="stat-value">{safeCurrentAvgScore.toFixed(2)}</span>
        </div>
        <div className="stat-box">
          <span className="stat-label">当前学分</span>
          <span className="stat-value">{safeCurrentCredits.toFixed(1)}</span>
        </div>
        <div className="stat-box">
          <span className="stat-label">已有课程</span>
          <span className="stat-value">{safeCurrentGrades.length}</span>
        </div>
      </div>
      {}
      <div className="semester-selector">
        <h3>📅 选择估算学期</h3>
        <div className="semester-row">
          <select
            value={selectedSemester}
            onChange={(e) => setSelectedSemester(e.target.value)}
            disabled={semesterLocked}
            className="semester-select"
          >
            {SEMESTER_OPTIONS.map(sem => (
              <option key={sem} value={sem}>{sem}</option>
            ))}
          </select>
          {!semesterLocked ? (
            <button onClick={lockSemester} className="lock-btn">
              🔒 锁定学期
            </button>
          ) : (
            <button onClick={changeSemester} className="change-btn">
              🔄 更换学期
            </button>
          )}
        </div>
        {semesterLocked && (
          <p className="semester-hint">
            ✅ 已锁定为 <strong>{selectedSemester}</strong> 学期，所有虚拟课程将归属此学期
          </p>
        )}
        {!semesterLocked && (
          <p className="semester-hint warning">
            ⚠️ 请先选择并锁定学期后再添加虚拟课程
          </p>
        )}
      </div>
      {}
      {semesterLocked && (
        <div className="semester-stats-section">
          <h3>📊 本学期统计 ({selectedSemester})</h3>
          <div className="semester-stats-grid">
            <div className="semester-stat-box">
              <span className="stat-label">已有成绩</span>
              <span className="stat-value">{semesterStats.existingCount} 门</span>
              <span className="stat-sub">{semesterStats.existingCredits} 学分</span>
            </div>
            <div className="semester-stat-box">
              <span className="stat-label">虚拟课程</span>
              <span className="stat-value">{semesterStats.virtualCount} 门</span>
              <span className="stat-sub">{semesterStats.virtualCredits} 学分</span>
            </div>
            <div className="semester-stat-box highlight">
              <span className="stat-label">预估本学期GPA</span>
              <span className="stat-value large">{semesterStats.semesterGPA}</span>
            </div>
            <div className="semester-stat-box highlight">
              <span className="stat-label">预估本学期平均分</span>
              <span className="stat-value large">{semesterStats.semesterAvgScore}</span>
            </div>
          </div>
        </div>
      )}
      <div className="add-course-form">
        <h3>{editingCourseId != null ? '✏️ 编辑虚拟课程' : '➕ 添加虚拟课程'}</h3>
        <div className="form-grid">
          <input
            type="text"
            placeholder="课程名称"
            value={courseName}
            onChange={(e) => setCourseName(e.target.value)}
            className="form-input"
            disabled={!semesterLocked}
          />
          <input
            type="number"
            placeholder="学分"
            value={courseCredit}
            onChange={(e) => setCourseCredit(e.target.value)}
            step="0.5"
            min="0"
            className="form-input"
            disabled={!semesterLocked}
          />
          <input
            type="number"
            placeholder="成绩 (0-100)"
            value={courseScore}
            onChange={(e) => setCourseScore(e.target.value)}
            min="0"
            max="100"
            className="form-input"
            disabled={!semesterLocked}
          />
          <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
            <button
              onClick={addVirtualCourse}
              className="add-btn"
              disabled={!semesterLocked}
              type="button"
            >
              {editingCourseId != null ? '保存修改' : '添加课程'}
            </button>
            {editingCourseId != null && (
              <button
                onClick={cancelEditVirtualCourse}
                className="change-btn"
                disabled={!semesterLocked}
                type="button"
              >
                取消
              </button>
            )}
          </div>
        </div>
        {editingCourseId != null && (
          <p className="semester-hint">
            ✏️ 当前正在编辑一门虚拟课程，修改后点击“保存修改”
          </p>
        )}
      </div>
      {virtualCourses.length > 0 && (
        <>
          <div className="virtual-courses-list">
            <h3>📝 虚拟课程列表 <span className="list-semester">({selectedSemester})</span></h3>
            <p className="list-hint">（点击课程可修改）</p>
            <div className="courses-table">
              <table>
                <thead>
                  <tr>
                    <th>课程名称</th>
                    <th>学分</th>
                    <th>成绩</th>
                    <th>绩点</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {virtualCourses.map(course => (
                    <tr
                      key={course.id}
                      className="virtual-course-row"
                      onClick={() => editVirtualCourse(course)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') editVirtualCourse(course);
                      }}
                      title="点击修改成绩"
                    >
                      <td>{course.name}</td>
                      <td>{course.credit}</td>
                      <td className="score">{course.score}</td>
                      <td className="gpa">{course.gpa}</td>
                      <td>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            removeVirtualCourse(course.id);
                          }}
                          className="remove-btn"
                        >
                          删除
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="estimation-result">
            <h3>📊 估算结果（全部学期）</h3>
            <div className="result-grid">
              <div className="result-card">
                <div className="result-icon">📚</div>
                <div className="result-content">
                  <div className="result-label">虚拟课程学分</div>
                  <div className="result-value">{stats.virtualCreditsSum}</div>
                </div>
              </div>
              <div className="result-card">
                <div className="result-icon">🎓</div>
                <div className="result-content">
                  <div className="result-label">估算总学分</div>
                  <div className="result-value">{stats.estimatedCredits}</div>
                </div>
              </div>
              <div className="result-card highlight">
                <div className="result-icon">🌟</div>
                <div className="result-content">
                  <div className="result-label">估算GPA</div>
                  <div className="result-value large">{stats.estimatedGPA}</div>
                </div>
              </div>
              <div className={`result-card ${parseFloat(stats.gpaChange) >= 0 ? 'positive' : 'negative'}`}>
                <div className="result-icon">{parseFloat(stats.gpaChange) >= 0 ? '📈' : '📉'}</div>
                <div className="result-content">
                  <div className="result-label">GPA变化</div>
                  <div className="result-value">
                    {parseFloat(stats.gpaChange) >= 0 ? '+' : ''}{stats.gpaChange}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}
      {virtualCourses.length === 0 && semesterLocked && (
        <div className="empty-state">
          <p>💡 还没有添加虚拟课程</p>
          <p className="hint">在上方表单中输入课程信息，点击"添加课程"开始估算</p>
        </div>
      )}
    </div>
  );
}
export default GPACalculator;