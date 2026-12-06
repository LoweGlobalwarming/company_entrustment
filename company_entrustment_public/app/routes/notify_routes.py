# -*- coding: utf-8 -*-
"""消息中心：通知列表页 + 未读数轮询接口"""
from flask import Blueprint, g, render_template

from .. import notify, utils
from ..auth import load_logged_in_user, login_required

bp = Blueprint("notify", __name__)


@bp.route("/notifications")
@login_required
def notifications_page():
    user = load_logged_in_user()
    items = notify.list_notifications(user["id"])
    company = None
    if user["company_id"]:
        from .. import db
        company = db.query_one("SELECT * FROM companies WHERE id=?", (user["company_id"],))
    return render_template("notifications.html", company=company, notifications=items)


@bp.route("/api/notifications/unread")
@login_required
def unread():
    user = load_logged_in_user()
    count = notify.unread_count(user["id"])
    latest = None
    if count:
        rows = notify.list_notifications(user["id"], 1)
        if rows:
            latest = {"id": rows[0]["id"], "content": rows[0]["content"], "link": rows[0]["link"]}
    return utils.api_ok({"count": count, "latest": latest})


@bp.route("/api/notifications/read", methods=["POST"])
@login_required
def mark_read():
    notify.mark_all_read(load_logged_in_user()["id"])
    return utils.api_ok(message="已全部标记为已读")
