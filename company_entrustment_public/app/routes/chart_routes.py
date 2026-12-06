# -*- coding: utf-8 -*-
"""图表 JSON 数据接口：项目进度 / 成员横向对比 / 工作量柱状图 / 热点图"""
import datetime

from flask import Blueprint, g, request

from .. import db, utils
from ..auth import load_logged_in_user, login_required

bp = Blueprint("charts", __name__, url_prefix="/api/charts")


def _resolve_user_id():
    """员工强制只能看自己；老板默认看全员（不传 user_id），也可指定单人"""
    user = load_logged_in_user()
    uid = request.args.get("user_id")
    if user["role"] == "staff":
        return user["id"]
    if uid and str(uid).isdigit():
        return int(uid)
    return None


def _company_scope(company_id):
    """按公司过滤员工 id 列表"""
    rows = db.query("SELECT id FROM users WHERE company_id=? AND role='staff'", (company_id,))
    return [r["id"] for r in rows]


@bp.route("/project-progress")
@login_required
def project_progress():
    project_id = request.args.get("project_id")
    if not project_id or not str(project_id).isdigit():
        return utils.api_err("缺少 project_id")
    user = load_logged_in_user()
    project = db.query_one("SELECT * FROM projects WHERE id=? AND company_id=?",
                           (int(project_id), user["company_id"]))
    if not project:
        return utils.api_err("项目不存在", 404)
    tasks = db.query("SELECT * FROM tasks WHERE project_id=?", (int(project_id),))
    statuses = {"todo": 0, "in_progress": 0, "submitted": 0, "reviewing": 0, "done": 0, "rejected": 0}
    for t in tasks:
        if t["status"] in statuses:
            statuses[t["status"]] += 1
    members = {}
    for t in tasks:
        if not t["assignee_id"]:
            continue
        m = members.setdefault(t["assignee_id"], {"name": "", "done": 0, "total": 0})
        m["total"] += 1
        if t["status"] == "done":
            m["done"] += 1
    for uid, m in members.items():
        u = db.query_one("SELECT display_name FROM users WHERE id=?", (uid,))
        m["name"] = (u["display_name"] if u else "") or ("员工#%s" % uid)
    return utils.api_ok({"statuses": statuses,
                         "members": [{"name": v["name"], "done": v["done"], "total": v["total"]}
                                     for v in members.values()]})


@bp.route("/member-compare")
@login_required
def member_compare():
    project_id = request.args.get("project_id")
    if not project_id or not str(project_id).isdigit():
        return utils.api_err("缺少 project_id")
    user = load_logged_in_user()
    project = db.query_one("SELECT * FROM projects WHERE id=? AND company_id=?",
                           (int(project_id), user["company_id"]))
    if not project:
        return utils.api_err("项目不存在", 404)
    tasks = db.query("SELECT * FROM tasks WHERE project_id=?", (int(project_id),))
    members = {}
    for t in tasks:
        if not t["assignee_id"]:
            continue
        m = members.setdefault(t["assignee_id"], {"name": "", "total": 0, "done": 0, "hours": 0.0})
        m["total"] += 1
        if t["status"] == "done":
            m["done"] += 1
        row = db.query_one(
            "SELECT COALESCE(SUM(hours),0) s FROM work_logs WHERE task_id=? AND user_id=?",
            (t["id"], t["assignee_id"]))
        m["hours"] += round(row["s"], 1)
    for uid, m in members.items():
        u = db.query_one("SELECT display_name FROM users WHERE id=?", (uid,))
        m["name"] = (u["display_name"] if u else "") or ("员工#%s" % uid)
    return utils.api_ok({"members": list(members.values())})


def _range_sql(range_name, uid):
    """返回 (短标签, 全标签(周/月用于匹配数据桶，其余为 None), 分组 SQL 片段, 参数)"""
    today = datetime.date.today()
    if range_name == "day":
        labels = ["%02d时" % h for h in range(24)]
        sql = ("SELECT CAST(substr(created_at,12,2) AS INTEGER) bucket, "
               "COALESCE(SUM(hours),0) v FROM work_logs WHERE log_date=? {uid} GROUP BY bucket")
        return labels, None, sql, (today.strftime("%Y-%m-%d"),)
    if range_name == "week":
        days = [today - datetime.timedelta(days=i) for i in range(6, -1, -1)]
        start = (today - datetime.timedelta(days=6)).strftime("%Y-%m-%d")
        sql = ("SELECT log_date bucket, COALESCE(SUM(hours),0) v FROM work_logs "
               "WHERE log_date>=? {uid} GROUP BY log_date")
        return ([d.strftime("%m-%d") for d in days],
                [d.strftime("%Y-%m-%d") for d in days], sql, (start,))
    if range_name == "month":
        days = [today - datetime.timedelta(days=i) for i in range(29, -1, -1)]
        start = (today - datetime.timedelta(days=29)).strftime("%Y-%m-%d")
        sql = ("SELECT log_date bucket, COALESCE(SUM(hours),0) v FROM work_logs "
               "WHERE log_date>=? {uid} GROUP BY log_date")
        return ([d.strftime("%m-%d") for d in days],
                [d.strftime("%Y-%m-%d") for d in days], sql, (start,))
    # year：近 12 个月
    labels = []
    months = []
    y, m = today.year, today.month
    for _ in range(12):
        labels.append("%04d-%02d" % (y, m))
        months.append("%04d-%02d" % (y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    labels.reverse()
    months.reverse()
    sql = ("SELECT substr(log_date,1,7) bucket, COALESCE(SUM(hours),0) v FROM work_logs "
           "WHERE substr(log_date,1,7) IN ({placeholders}) {uid} GROUP BY substr(log_date,1,7)")
    return labels, None, sql.format(placeholders=",".join("?" * len(months))), tuple(months)


@bp.route("/workload")
@login_required
def workload():
    range_name = request.args.get("range", "week")
    if range_name not in ("day", "week", "month", "year"):
        range_name = "week"
    uid = _resolve_user_id()
    user = load_logged_in_user()
    labels, full_labels, sql, args = _range_sql(range_name, uid)
    uid_clause, extra = _uid_filter(user, uid)
    sql = sql.replace("{uid}", uid_clause)
    rows = db.query(sql, args + extra)
    value_map = {r["bucket"]: r["v"] for r in rows}
    if range_name == "day":
        values = [round(value_map.get(h, 0.0), 1) for h in range(24)]
    elif full_labels:  # week/month：数据桶为完整日期，用全标签匹配
        values = [round(value_map.get(fl, 0.0), 1) for fl in full_labels]
    else:  # year：桶即 YYYY-MM
        values = [round(value_map.get(lbl, 0.0), 1) for lbl in labels]
    return utils.api_ok({"labels": labels, "values": values})


@bp.route("/heatmap")
@login_required
def heatmap():
    range_name = request.args.get("range", "month")
    if range_name not in ("month", "year"):
        range_name = "month"
    uid = _resolve_user_id()
    user = load_logged_in_user()
    days = 30 if range_name == "month" else 365
    start = (datetime.date.today() - datetime.timedelta(days=days - 1)).strftime("%Y-%m-%d")
    uid_clause, extra = _uid_filter(user, uid)
    if user["role"] == "boss" and not uid and not extra:
        return utils.api_ok({"data": []})
    rows = db.query(
        "SELECT log_date d, COALESCE(SUM(hours),0) v FROM work_logs WHERE log_date>=? %s "
        "GROUP BY log_date" % uid_clause, (start,) + extra)
    return utils.api_ok({"data": [[r["d"], round(r["v"], 1)] for r in rows if r["v"] > 0]})


def _uid_filter(user, uid):
    """返回 (SQL 过滤片段, 参数元组)；boss 未指定 user_id 时按公司全员"""
    if uid:
        return "AND user_id=?", (uid,)
    if user["role"] == "boss":
        ids = tuple(_company_scope(user["company_id"]))
        if not ids:
            return "", ()
        return "AND user_id IN (%s)" % ",".join("?" * len(ids)), ids
    return "", ()
