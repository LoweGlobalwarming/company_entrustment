# -*- coding: utf-8 -*-
"""API Key 设置页：使用者填写自己的 DeepSeek Key（只存本机，安全性说明见页面）"""
import requests

from flask import Blueprint, flash, redirect, render_template, request, url_for

import config
from .. import save_api_key, utils

bp = Blueprint("setup", __name__)


def _test_key(key):
    """用给定 key 向 DeepSeek 发一个最小请求，验证是否可用"""
    try:
        resp = requests.post(
            config.DEEPSEEK_BASE_URL.rstrip("/") + "/chat/completions",
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            json={"model": config.AI_MODEL,
                  "messages": [{"role": "user", "content": "回复：OK"}],
                  "max_tokens": 8},
            timeout=30)
        return resp.status_code == 200
    except Exception:
        return False


@bp.route("/setup", methods=["GET", "POST"])
def setup_page():
    if request.method == "POST":
        key = (request.form.get("api_key") or "").strip()
        if not key.startswith("sk-"):
            flash("Key 格式不正确：DeepSeek 的 API Key 以 sk- 开头，请检查后重新粘贴", "error")
            return render_template("setup.html", has_key=bool(config.DEEPSEEK_API_KEY))
        save_api_key(key)
        flash("API Key 已保存到你自己电脑的 data/secret.json（不会上传任何地方）", "success")
        return redirect(url_for("auth.login"))
    return render_template("setup.html", has_key=bool(config.DEEPSEEK_API_KEY))


@bp.route("/setup/test", methods=["POST"])
def setup_test():
    key = (request.form.get("api_key") or "").strip()
    if not key:
        return utils.api_err("请先粘贴 API Key")
    if _test_key(key):
        return utils.api_ok({"valid": True}, "连接成功！这个 Key 可以正常使用")
    return utils.api_err("连接失败：请检查 Key 是否正确、是否有余额、网络是否可访问 DeepSeek", 400)


@bp.route("/setup/clear", methods=["POST"])
def setup_clear():
    save_api_key("")
    flash("已清除本机保存的 API Key", "success")
    return redirect(url_for("setup.setup_page"))
