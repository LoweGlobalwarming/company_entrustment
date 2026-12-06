# -*- coding: utf-8 -*-
"""登录态、密码哈希与权限装饰器"""
from functools import wraps

from flask import g, redirect, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import db


def hash_password(pwd):
    return generate_password_hash(pwd)


def check_password(pwd_hash, pwd):
    return check_password_hash(pwd_hash, pwd)


def load_logged_in_user():
    """按 session 中的 user_id 现查用户；每次调用都刷新 g.user，未登录返回 None"""
    uid = session.get("user_id")
    user = db.query_one("SELECT * FROM users WHERE id=?", (uid,)) if uid else None
    g.user = user
    return user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not load_logged_in_user():
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


def boss_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = load_logged_in_user()
        if not user:
            return redirect(url_for("auth.login"))
        if user["role"] != "boss":
            return redirect(url_for("staff.dashboard"))
        return view(*args, **kwargs)
    return wrapped


def staff_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = load_logged_in_user()
        if not user:
            return redirect(url_for("auth.login"))
        if user["role"] != "staff" or not user["company_id"]:
            return redirect(url_for("auth.join"))
        return view(*args, **kwargs)
    return wrapped


def boss_company(user):
    """老板所属公司，无则 None"""
    return db.query_one("SELECT * FROM companies WHERE owner_id=?", (user["id"],))
