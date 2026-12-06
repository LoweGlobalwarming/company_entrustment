# -*- coding: utf-8 -*-
"""员工端路由：仪表盘/个人画像/任务/提交报告/工作日志"""
import json
import os

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

import config
from .. import ai, db, notify, utils
from ..auth import load_logged_in_user, staff_required

bp = Blueprint("staff", __name__, url_prefix="/staff")


def _company():
    user = load_logged_in_user()
    if not user or not user["company_id"]:
        return None
    return db.query_one("SELECT * FROM companies WHERE id=?", (user["company_id"],))


def _my_profile():
    row = db.query_one("SELECT * FROM employee_profiles WHERE user_id=?", (g.user["id"],))
    return (utils.parse_json_field(row["profile_json"]) if row else {}), row


@bp.route("/dashboard")
@staff_required
def dashboard():
    company = _company()
    counts = {"todo": 0, "in_progress": 0, "reviewing": 0, "done": 0}
    for row in db.query(
            "SELECT status, COUNT(*) c FROM tasks WHERE assignee_id=? AND dispatched=1 GROUP BY status",
            (g.user["id"],)):
        if row["status"] in counts:
            counts[row["status"]] = row["c"]
    recent = db.query(
        "SELECT t.*, p.name AS project_name FROM tasks t JOIN projects p ON t.project_id=p.id "
        "WHERE t.assignee_id=? AND t.dispatched=1 AND t.status NOT IN ('done','rejected') "
        "ORDER BY t.id DESC LIMIT 8", (g.user["id"],))
    today_events = db.query(
        "SELECT * FROM events WHERE user_id=? AND event_date=? ORDER BY start_time, id",
        (g.user["id"], utils.today_str()))
    return render_template("staff/dashboard.html", company=company, counts=counts,
                           recent=recent, today_events=today_events)


# ---------------- 个人画像 ----------------

@bp.route("/profile", methods=["GET", "POST"])
@staff_required
def profile():
    company = _company()
    profile_d, row = _my_profile()
    if request.method == "POST":
        raw_text = (request.form.get("raw_text") or "").strip()
        file_text = ""
        file_names = []
        for f in request.files.getlist("files"):
            name, orig = utils.save_upload(f)
            if name:
                file_names.append(orig)
                file_text += "\n【上传文件：%s】\n%s\n" % (
                    orig, utils.extract_text(os.path.join(config.UPLOAD_FOLDER, name)))
        combined = raw_text + file_text
        if combined.strip():
            result = ai.analyze_staff_profile(combined.strip(), company["id"], g.user)
            if result is None:
                flash("已保存填写内容。AI 解析暂不可用，请稍后再试", "warn")
                db.execute(
                    "INSERT INTO employee_profiles (user_id, raw_text, updated_at) VALUES (?,?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET raw_text=excluded.raw_text, updated_at=excluded.updated_at",
                    (g.user["id"], combined.strip(), utils.now_str()))
            else:
                db.execute(
                    "INSERT INTO employee_profiles (user_id, profile_json, raw_text, updated_at) VALUES (?,?,?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET profile_json=excluded.profile_json, "
                    "raw_text=excluded.raw_text, updated_at=excluded.updated_at",
                    (g.user["id"], utils.to_json_text(result), combined.strip(), utils.now_str()))
                ai.update_memory(g.user["id"], company["id"], "填写了个人画像" +
                                 ("，上传了文件：" + "、".join(file_names) if file_names else ""))
                flash("AI 已生成你的形象分析，请查看确认", "success")
        else:
            flash("请先填写一些内容或上传文件", "error")
        return redirect(url_for("staff.profile"))
    return render_template("staff/profile.html", company=company, profile=profile_d,
                           raw_text=row["raw_text"] if row else "")


# ---------------- 任务与报告 ----------------

@bp.route("/tasks")
@staff_required
def tasks():
    company = _company()
    items = db.query(
        "SELECT t.*, p.name AS project_name FROM tasks t JOIN projects p ON t.project_id=p.id "
        "WHERE t.assignee_id=? AND t.dispatched=1 ORDER BY "
        "CASE t.status WHEN 'in_progress' THEN 1 WHEN 'todo' THEN 2 WHEN 'reviewing' THEN 3 "
        "WHEN 'submitted' THEN 4 ELSE 5 END, t.id DESC", (g.user["id"],))
    return render_template("staff/tasks.html", company=company, tasks=items)


@bp.route("/tasks/<int:tid>")
@staff_required
def task_detail(tid):
    company = _company()
    task = db.query_one(
        "SELECT t.*, p.name AS project_name, p.description AS project_description FROM tasks t "
        "JOIN projects p ON t.project_id=p.id WHERE t.id=? AND t.assignee_id=?",
        (tid, g.user["id"]))
    if not task:
        flash("任务不存在", "error")
        return redirect(url_for("staff.tasks"))
    my_reports = db.query("SELECT * FROM reports WHERE task_id=? ORDER BY id DESC", (tid,))
    for r in my_reports:
        r["ai_review"] = utils.parse_json_field(r["ai_review_json"])
    return render_template("staff/task_detail.html", company=company, task=task, reports=my_reports)


@bp.route("/tasks/<int:tid>/start", methods=["POST"])
@staff_required
def task_start(tid):
    task = db.query_one("SELECT * FROM tasks WHERE id=? AND assignee_id=?", (tid, g.user["id"]))
    if not task:
        return utils.api_err("任务不存在", 404)
    if task["status"] == "todo":
        db.execute("UPDATE tasks SET status='in_progress' WHERE id=?", (tid,))
    return utils.api_ok(message="已开始任务")


@bp.route("/tasks/<int:tid>/report", methods=["POST"])
@staff_required
def task_report(tid):
    company = _company()
    task = db.query_one(
        "SELECT t.*, p.name AS project_name FROM tasks t JOIN projects p ON t.project_id=p.id "
        "WHERE t.id=? AND t.assignee_id=?", (tid, g.user["id"]))
    if not task:
        flash("任务不存在", "error")
        return redirect(url_for("staff.tasks"))
    content = (request.form.get("content") or "").strip()
    hours = request.form.get("hours") or "0"
    try:
        hours = max(0.0, min(float(hours), 24.0))
    except ValueError:
        hours = 0.0
    if not content and not request.files.getlist("files"):
        flash("请填写报告内容或上传附件", "error")
        return redirect(url_for("staff.task_detail", tid=tid))
    attachments = []
    file_text = ""
    for f in request.files.getlist("files"):
        name, orig = utils.save_upload(f)
        if name:
            attachments.append({"file": name, "name": orig})
            file_text += "\n【附件内容：%s】\n%s\n" % (
                orig, utils.extract_text(os.path.join(config.UPLOAD_FOLDER, name)))
    rid = db.execute(
        "INSERT INTO reports (task_id, author_id, content_text, attachments_json, hours, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (tid, g.user["id"], content, utils.to_json_text(attachments), hours, utils.now_str()))
    db.execute(
        "INSERT INTO work_logs (user_id, task_id, log_date, hours, note, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (g.user["id"], tid, utils.today_str(), hours, task["title"], utils.now_str()))
    # AI 初评
    project = db.query_one("SELECT * FROM projects WHERE id=?", (task["project_id"],))
    siblings = db.query(
        "SELECT title, assignee_id, status FROM tasks WHERE project_id=? AND id<>?",
        (task["project_id"], tid))
    _, prof_row = _my_profile()
    review = ai.review_report(task, project, {"content_text": content + file_text}, siblings,
                              prof_row["profile_json"] if prof_row else "", g.user)
    if review is None:
        db.execute("UPDATE reports SET ai_status='unavailable' WHERE id=?", (rid,))
        db.execute("UPDATE tasks SET status='reviewing' WHERE id=?", (tid,))
        notify.notify_boss(
            company["id"],
            "员工「%s」提交了任务「%s」的报告（AI 评价暂不可用），请你人工审核" % (
                g.user["display_name"] or g.user["username"], task["title"]),
            "/boss/reports/%d/review" % rid, "report")
        flash("报告已提交。AI 评价暂不可用，已直接转老板审核", "warn")
    elif review["pass"]:
        db.execute("UPDATE reports SET ai_status='passed', ai_review_json=? WHERE id=?",
                   (utils.to_json_text(review), rid))
        db.execute("UPDATE tasks SET status='reviewing' WHERE id=?", (tid,))
        notify.notify_boss(
            company["id"],
            "员工「%s」提交了任务「%s」的报告，AI 初评已通过，等待你终审" % (
                g.user["display_name"] or g.user["username"], task["title"]),
            "/boss/reports/%d/review" % rid, "report")
        flash("报告已提交，AI 初评通过，已送老板终审", "success")
    else:
        db.execute("UPDATE reports SET ai_status='failed', ai_review_json=? WHERE id=?",
                   (utils.to_json_text(review), rid))
        db.execute("UPDATE tasks SET status='in_progress' WHERE id=?", (tid,))
        flash("AI 初评未通过，请查看评价意见后修改重交", "error")
    ai.update_memory(g.user["id"], company["id"], "提交了任务「%s」的报告" % task["title"])
    return redirect(url_for("staff.task_detail", tid=tid))


@bp.route("/reports")
@staff_required
def reports():
    company = _company()
    items = db.query(
        "SELECT r.*, t.title AS task_title, p.name AS project_name FROM reports r "
        "JOIN tasks t ON r.task_id=t.id JOIN projects p ON t.project_id=p.id "
        "WHERE r.author_id=? ORDER BY r.id DESC", (g.user["id"],))
    for r in items:
        r["ai_review"] = utils.parse_json_field(r["ai_review_json"])
    return render_template("staff/reports.html", company=company, reports=items)


@bp.route("/worklog")
@staff_required
def worklog():
    company = _company()
    total = db.query_one(
        "SELECT COALESCE(SUM(hours),0) s, COUNT(*) c FROM work_logs WHERE user_id=?", (g.user["id"],))
    week = db.query_one(
        "SELECT COALESCE(SUM(hours),0) s FROM work_logs WHERE user_id=? AND log_date>=?",
        (g.user["id"], utils.hours_ago_str(24 * 7)[:10]))
    return render_template("staff/worklog.html", company=company,
                           total_hours=total["s"], total_logs=total["c"], week_hours=week["s"])
