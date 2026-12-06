# -*- coding: utf-8 -*-
"""Flask 应用工厂"""
import json
import os

from flask import Flask, g, jsonify, redirect, request, url_for

import config
from . import db
from .auth import load_logged_in_user


def load_api_key():
    """加载 API 密钥：环境变量优先，其次本机 data/secret.json；均无则为空"""
    key = (os.environ.get("DEEPSEEK_API_KEY") or "").strip()
    if not key and os.path.exists(config.SECRET_FILE):
        try:
            with open(config.SECRET_FILE, encoding="utf-8") as f:
                key = (json.load(f).get("api_key") or "").strip()
        except Exception:
            key = ""
    config.DEEPSEEK_API_KEY = key


def save_api_key(key):
    """把用户填写的密钥只保存到本机 data/secret.json（已被 .gitignore 忽略）"""
    os.makedirs(os.path.dirname(config.SECRET_FILE), exist_ok=True)
    with open(config.SECRET_FILE, "w", encoding="utf-8") as f:
        json.dump({"api_key": key}, f)
    config.DEEPSEEK_API_KEY = key


def create_app():
    app = Flask(__name__, template_folder="../templates", static_folder="../static")
    app.config["SECRET_KEY"] = config.SECRET_KEY
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
    app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 24 * 7
    app.config["JSON_AS_ASCII"] = False

    os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)

    load_api_key()
    db.init_db(app)
    app.teardown_appcontext(db.close_db)

    from .routes import register_all
    register_all(app)

    # 未设置 API Key 时：未登录用户引导去 /setup 填写；已登录用户放行（AI 功能降级，顶部横幅提示）
    @app.before_request
    def require_api_key():
        if config.DEEPSEEK_API_KEY:
            return None
        if request.path.startswith("/static") or request.path.startswith("/setup") \
                or request.path.startswith("/auth"):
            return None
        if not load_logged_in_user():
            return redirect(url_for("setup.setup_page"))
        return None

    # 模板全局变量
    @app.context_processor
    def inject_user():
        return {"current_user": load_logged_in_user(),
                "has_api_key": bool(config.DEEPSEEK_API_KEY)}

    # 统一错误处理
    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "message": "接口不存在"}), 404
        return redirect(url_for("auth.index"))

    @app.errorhandler(413)
    def too_large(e):
        return jsonify({"ok": False, "message": "文件太大，单个上传不超过 20MB"}), 413

    @app.errorhandler(Exception)
    def server_error(e):
        app.logger.exception("unhandled error")
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "message": "服务器出错了，请重试"}), 500
        return "服务器出错了，请返回重试", 500

    return app
