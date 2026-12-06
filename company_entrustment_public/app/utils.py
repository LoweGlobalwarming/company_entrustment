# -*- coding: utf-8 -*-
"""通用工具：上传校验、文本抽取、JSON 响应、时间与聚合"""
import csv
import datetime
import io
import json
import os
import random
import secrets
import string
import uuid

from flask import jsonify

import config


# ---------- 时间 ----------

def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return datetime.date.today().strftime("%Y-%m-%d")


def hours_ago_str(hours):
    return (datetime.datetime.now() - datetime.timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


# ---------- 响应 ----------

def api_ok(data=None, message="ok", status=200):
    return jsonify({"ok": True, "message": message, "data": data}), status


def api_err(message="出错了，请重试", status=400):
    return jsonify({"ok": False, "message": message}), status


# ---------- 上传 ----------

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in config.ALLOWED_EXTENSIONS


def save_upload(file_storage):
    """校验并保存上传文件，返回 (存储文件名, 原始文件名)，非法返回 (None, None)"""
    if not file_storage or not file_storage.filename:
        return None, None
    if not allowed_file(file_storage.filename):
        return None, None
    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    name = uuid.uuid4().hex + "." + ext
    os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
    file_storage.save(os.path.join(config.UPLOAD_FOLDER, name))
    return name, file_storage.filename


def extract_text(path):
    """从可读文本类文件抽取内容（限 5000 字符），失败返回空串"""
    try:
        ext = path.rsplit(".", 1)[-1].lower()
        if ext not in config.TEXT_EXTRACT_EXTENSIONS:
            return ""
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            if ext == "csv":
                rows = list(csv.reader(f))[:200]
                text = "\n".join(" | ".join(r) for r in rows)
            else:
                text = f.read()
        return text[:5000]
    except Exception:
        return ""


# ---------- 其他 ----------

def gen_invite_code():
    """6 位大写字母数字邀请码（排除易混淆字符）"""
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(random.choice(chars) for _ in range(6))


def gen_api_token():
    return secrets.token_hex(24)


def parse_json_field(text):
    """安全解析数据库里存的 JSON 文本字段"""
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        return {}


def to_json_text(obj):
    return json.dumps(obj, ensure_ascii=False)
