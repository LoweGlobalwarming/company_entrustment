# -*- coding: utf-8 -*-
"""全局配置（开源公开版）。

说明：本文件不含任何 API 密钥。DeepSeek API Key 由使用者首次打开程序时
在 /setup 页面自行填写，只保存在本机 data/secret.json（已被 .gitignore 忽略），
绝不会上传到 GitHub 或任何第三方。
"""
import os
import secrets

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 会话安全
SECRET_KEY = os.environ.get("APP_SECRET_KEY") or "company-entrustment-local-secret"

# DeepSeek API（OpenAI 兼容）
# 运行时加载顺序：环境变量 DEEPSEEK_API_KEY > data/secret.json > 空（未设置时引导用户去 /setup 填写）
DEEPSEEK_API_KEY = ""
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
AI_MODEL = "deepseek-chat"
AI_TIMEOUT = 120          # 秒
AI_MAX_TOKENS = 2000

# 数据库与上传
DB_PATH = os.path.join(BASE_DIR, "data", "app.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
MAX_CONTENT_LENGTH = 20 * 1024 * 1024   # 20MB
ALLOWED_EXTENSIONS = {"txt", "md", "csv", "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx",
                      "png", "jpg", "jpeg", "gif", "webp", "zip"}
TEXT_EXTRACT_EXTENSIONS = {"txt", "md", "csv"}   # 可直接抽取文本的格式

# 密钥本地存储
SECRET_FILE = os.path.join(BASE_DIR, "data", "secret.json")

# AI 洞察缓存
INSIGHT_TTL_HOURS = 24

# 演示数据（首次启动注入演示公司/账号，方便用户体验）
DEMO_DATA = True
