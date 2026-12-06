# -*- coding: utf-8 -*-
"""站内消息提醒：给用户发通知、查未读数、已读处理"""
from . import db, utils


def create_notification(user_id, content, link="", ntype="task"):
    """给指定用户发一条站内通知"""
    if not user_id:
        return
    db.execute(
        "INSERT INTO notifications (user_id, type, content, link, is_read, created_at) "
        "VALUES (?,?,?,?,0,?)",
        (user_id, ntype, content, link, utils.now_str()))


def notify_boss(company_id, content, link="", ntype="report"):
    """通知该公司的老板"""
    boss = db.query_one("SELECT id FROM users WHERE company_id=? AND role='boss'", (company_id,))
    if boss:
        create_notification(boss["id"], content, link, ntype)


def unread_count(user_id):
    row = db.query_one("SELECT COUNT(*) c FROM notifications WHERE user_id=? AND is_read=0",
                       (user_id,))
    return row["c"] if row else 0


def list_notifications(user_id, limit=50):
    return db.query(
        "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT ?",
        (user_id, limit))


def mark_all_read(user_id):
    db.execute("UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0", (user_id,))
