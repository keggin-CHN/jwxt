# 成绩监控系统

再也不用心惊胆战地每天打开 800 次教务系统查成绩了 ✨(★ᴗ★)

**在线 Demo：** [https://gpa.keggin.tech](https://gpa.keggin.tech)

[![Version](https://img.shields.io/badge/version-3.0.0-blue)](https://github.com/keggin-CHN/jwxt/releases)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey)](https://github.com/keggin-CHN/jwxt/releases/latest)
[![License](https://img.shields.io/badge/license-MIT-orange)](LICENSE)

## 功能

- 🚀 **一键登录**：使用教务系统账号密码登录，自动开始监控
- 📊 **成绩监控**：自动轮询教务系统，新成绩秒级推送
- 📈 **成绩分析**：GPA 趋势、学期统计、成绩分布图表
- 🎯 **绩点估算**：预估课程成绩，试算 GPA 变化
- 📬 **多渠道通知**：邮件（HTML 模板）、企业微信、Telegram
- 📅 **每日报告**：每晚 22:00 汇总当日新出成绩
- 🔒 **数据安全**：SQLite + AES-GCM 加密存储，密码不明文落盘
- 🌙 **智能频率**：白天/夜间独立检查频率，可自定义

## 使用声明

本项目仅供学习交流使用，请勿用于非法用途。使用本项目产生的任何后果由使用者自行承担。

## 快速开始（推荐：下载 Release）

1. 打开 [Releases](https://github.com/keggin-CHN/jwxt/releases/latest)
2. 按系统下载对应压缩包，解压后运行 `start.bat`（Windows）或 `./start.sh`（Linux）
3. 浏览器访问 [http://localhost:7861](http://localhost:7861)
4. 使用教务系统账号密码登录，按引导配置通知渠道

## 从源码运行

```bash
# 1. 安装后端依赖
pip install -r requirements.txt

# 2. 编译前端
cd frontend
npm install
npm run build
cd ..

# 3. 启动
python monitor.py
```

## 环境变量（可选）

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `API_PORT` | Web 服务端口 | `7861` |
| `JWXT_VERIFY_TLS` | 是否校验教务系统 TLS 证书（`false` 关闭） | `true` |
| `JWXT_PROXY` | 访问教务系统使用的代理 | 无 |
| `JWXT_MASTER_KEY` | 数据加密主密钥（hex/base64，不设置则自动生成） | 自动生成 |
| `SMTP_ENABLED` / `SMTP_SERVER` / `SMTP_PORT` / `SMTP_USERNAME` / `SMTP_PASSWORD` / `SENDER_EMAIL` | SMTP 邮件配置（也可在设置页配置） | 无 |

## 开源协议

本项目采用 MIT 协议开源，详见 [LICENSE](LICENSE)。欢迎 Issue / PR。

---

**下载地址：** [https://github.com/keggin-CHN/jwxt/releases/latest](https://github.com/keggin-CHN/jwxt/releases/latest)
