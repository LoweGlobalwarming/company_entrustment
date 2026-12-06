# -*- coding: utf-8 -*-
"""合作对接：外部企业公开填表页（免登录）+ 同系统 API token 自动对接"""
from flask import Blueprint, render_template, request

from .. import ai, db, notify, utils

bp = Blueprint("coop", __name__)


def _create_request(company_id, from_name, contact, content, source, from_company_id=None):
    cid = db.execute(
        "INSERT INTO coop_requests (company_id, from_name, from_company_id, contact, content, source, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (company_id, from_name, from_company_id, contact, content, source, utils.now_str()))
    req = db.query_one("SELECT * FROM coop_requests WHERE id=?", (cid,))
    # AI 汇报分析（尽力而为，失败留空，老板可稍后手动触发）
    owner = db.query_one("SELECT * FROM users WHERE role='boss' AND company_id=?", (company_id,))
    if owner:
        notify.create_notification(
            owner["id"],
            "收到新的合作请求：「%s」想与你司合作，请到合作页查看 AI 分析" % from_name,
            "/boss/coop", "coop")
        text = ai.analyze_coop_request(req, company_id, owner)
        if text:
            db.execute("UPDATE coop_requests SET ai_analysis=? WHERE id=?", (text, cid))
    return cid


@bp.route("/coop/form/<int:company_id>", methods=["GET", "POST"])
def public_form(company_id):
    """外部企业免登录填表对接"""
    company = db.query_one("SELECT id, name FROM companies WHERE id=?", (company_id,))
    if not company:
        return render_template("coop/public_form.html", company=None, done=False), 404
    if request.method == "POST":
        from_name = (request.form.get("from_name") or "").strip()
        contact = (request.form.get("contact") or "").strip()
        content = (request.form.get("content") or "").strip()
        if not from_name or not content:
            return render_template("coop/public_form.html", company=company, done=False,
                                   error="请填写企业名称和合作诉求")
        _create_request(company_id, from_name, contact, content, "form")
        return render_template("coop/public_form.html", company=company, done=True, error=None)
    return render_template("coop/public_form.html", company=company, done=False, error=None)


@bp.route("/api/coop/hook", methods=["POST"])
def api_hook():
    """同系统自动对接：Header X-Company-Token = 发起方公司 api_token"""
    token = request.headers.get("X-Company-Token", "")
    sender = db.query_one("SELECT * FROM companies WHERE api_token=?", (token,)) if token else None
    if not sender:
        return utils.api_err("对接凭证无效", 401)
    data = request.get_json(silent=True) or {}
    target_id = data.get("company_id")
    target = db.query_one("SELECT id FROM companies WHERE id=?", (target_id,)) if target_id else None
    if not target:
        return utils.api_err("接收方公司不存在")
    if target["id"] == sender["id"]:
        return utils.api_err("不能向自己公司发起合作")
    from_name = (data.get("from_name") or sender["name"]).strip()
    contact = (data.get("contact") or "").strip()
    content = (data.get("content") or "").strip()
    if not content:
        return utils.api_err("请填写合作内容 content")
    _create_request(target["id"], from_name, contact, content, "api",
                    from_company_id=sender["id"])
    return utils.api_ok(message="合作请求已送达「%s」" % db.query_one(
        "SELECT name FROM companies WHERE id=?", (target["id"],))["name"])
