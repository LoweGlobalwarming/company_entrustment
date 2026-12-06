# -*- coding: utf-8 -*-
"""认证路由：注册(老板建公司)/登录/登出/员工凭邀请码加入"""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from .. import db
from ..auth import check_password, hash_password, load_logged_in_user
from ..utils import gen_api_token, gen_invite_code, now_str

bp = Blueprint("auth", __name__)


@bp.route("/")
def index():
    user = load_logged_in_user()
    if not user:
        return redirect(url_for("auth.login"))
    return redirect(url_for("boss.dashboard") if user["role"] == "boss" else url_for("staff.dashboard"))


@bp.route("/auth/register", methods=["GET", "POST"])
def register():
    """老板注册：同时创建公司，生成邀请码与对接 token"""
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        display_name = (request.form.get("display_name") or "").strip()
        company_name = (request.form.get("company_name") or "").strip()
        if not username or len(password) < 4 or not company_name:
            flash("请填写完整：登录账号、密码至少 4 位、公司名称", "error")
            return render_template("auth/register.html")
        if db.query_one("SELECT id FROM users WHERE username=?", (username,)):
            flash("该账号已被注册，请直接登录", "error")
            return render_template("auth/register.html")
        uid = db.execute(
            "INSERT INTO users (username, password_hash, role, display_name, created_at) "
            "VALUES (?,?,?,?,?)",
            (username, hash_password(password), "boss", display_name, now_str()))
        cid = db.execute(
            "INSERT INTO companies (name, owner_id, invite_code, api_token, created_at) "
            "VALUES (?,?,?,?,?)",
            (company_name, uid, gen_invite_code(), gen_api_token(), now_str()))
        db.execute("UPDATE users SET company_id=? WHERE id=?", (cid, uid))
        session["user_id"] = uid
        flash("公司注册成功！", "success")
        return redirect(url_for("boss.dashboard"))
    return render_template("auth/register.html")


@bp.route("/auth/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = db.query_one("SELECT * FROM users WHERE username=?", (username,))
        if not user or not check_password(user["password_hash"], password):
            flash("账号或密码不正确", "error")
            return render_template("auth/login.html")
        session["user_id"] = user["id"]
        if user["role"] == "staff" and not user["company_id"]:
            return redirect(url_for("auth.join"))
        return redirect(url_for("boss.dashboard") if user["role"] == "boss"
                        else url_for("staff.dashboard"))
    return render_template("auth/login.html")


@bp.route("/auth/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.route("/auth/demo-login/<role>")
def demo_login(role):
    """一键体验演示账号（首次启动自动注入的演示数据）"""
    username = "demoboss" if role == "boss" else "demostaff"
    user = db.query_one("SELECT * FROM users WHERE username=?", (username,))
    if not user:
        flash("演示账号不存在，请先重新启动程序生成演示数据", "error")
        return redirect(url_for("auth.login"))
    session["user_id"] = user["id"]
    if role == "boss":
        return redirect(url_for("boss.dashboard"))
    return redirect(url_for("staff.dashboard"))


@bp.route("/auth/join", methods=["GET", "POST"])
def join():
    """员工加入：可未登录直接注册并凭码加入，或已登录员工补码加入"""
    user = load_logged_in_user()
    if user and user["role"] == "boss":
        return redirect(url_for("boss.dashboard"))
    if user and user["company_id"] and user["role"] == "staff":
        return redirect(url_for("staff.dashboard"))
    if request.method == "POST":
        code = (request.form.get("invite_code") or "").strip().upper()
        company = db.query_one("SELECT * FROM companies WHERE invite_code=?", (code,))
        if not company:
            flash("邀请码无效，请向老板确认", "error")
            return render_template("auth/join.html")
        if user:  # 已登录员工
            db.execute("UPDATE users SET company_id=? WHERE id=?", (company["id"], user["id"]))
            session["user_id"] = user["id"]
        else:  # 未登录：注册新员工账号
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            display_name = (request.form.get("display_name") or "").strip()
            if not username or len(password) < 4:
                flash("请填写账号、密码（至少 4 位）", "error")
                return render_template("auth/join.html", invite_code=code)
            if db.query_one("SELECT id FROM users WHERE username=?", (username,)):
                flash("该账号已被注册，请直接登录后在“加入公司”页输入邀请码", "error")
                return render_template("auth/join.html")
            uid = db.execute(
                "INSERT INTO users (username, password_hash, role, display_name, company_id, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (username, hash_password(password), "staff", display_name, company["id"], now_str()))
            session["user_id"] = uid
        flash("已加入「%s」" % company["name"], "success")
        return redirect(url_for("staff.dashboard"))
    return render_template("auth/join.html")
