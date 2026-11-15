@echo off
echo ========================================
echo   成绩监控系统 v3.0 - 启动脚本
echo ========================================
echo.

echo [1/2] 检查Python依赖...
python -c "import requests, bs4, flask, flask_cors" 2>nul
if errorlevel 1 (
    echo 缺少Python依赖，正在安装...
    pip install -r requirements.txt
) else (
    echo ✓ Python依赖已就绪
)
echo.

echo [2/2] 启动服务...
if not exist "frontend\build" (
    echo 未检测到前端编译文件，请先编译前端：
    echo   cd frontend ^&^& npm install ^&^& npm run build
    echo.
)

python monitor.py

pause
