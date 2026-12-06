# -*- coding: utf-8 -*-
"""老板端路由：仪表盘/公司画像/洞察/项目/问询/分工/终审/合作/图表页"""
import json
import re

from flask import (Blueprint, flash, g, redirect, render_template, request, url_for)

from .. import ai, backup, db, marketdata, notify, utils
from ..auth import boss_company, boss_required, load_logged_in_user

bp = Blueprint("boss", __name__, url_prefix="/boss")

CATEGORY_NAMES = {"market": "市场", "policy": "政策", "public_opinion": "舆论"}


def _company():
    return boss_company(g.user)


def _project_progress(project_id):
    tasks = db.query("SELECT * FROM tasks WHERE project_id=?", (project_id,))
    total = len(tasks)
    done = sum(1 for t in tasks if t["status"] == "done")
    return {"total": total, "done": done,
            "pct": round(done * 100.0 / total, 1) if total else 0}


@bp.route("/dashboard")
@boss_required
def dashboard():
    company = _company()
    pending_reports = db.query_one(
        "SELECT COUNT(*) c FROM reports r JOIN tasks t ON r.task_id=t.id "
        "JOIN projects p ON t.project_id=p.id WHERE p.company_id=? "
        "AND r.ai_status IN ('passed','unavailable') AND r.boss_status='pending'",
        (company["id"],))
    pending_coops = db.query_one(
        "SELECT COUNT(*) c FROM coop_requests WHERE company_id=? AND status='pending'",
        (company["id"],))
    active_projects = db.query_one(
        "SELECT COUNT(*) c FROM projects WHERE company_id=? AND status IN ('planning','active')",
        (company["id"],))
    staff_count = db.query_one(
        "SELECT COUNT(*) c FROM users WHERE company_id=? AND role='staff'", (company["id"],))
    running_tasks = db.query_one(
        "SELECT COUNT(*) c FROM tasks t JOIN projects p ON t.project_id=p.id "
        "WHERE p.company_id=? AND t.dispatched=1 AND t.status IN ('todo','in_progress','submitted','reviewing')",
        (company["id"],))
    recent_projects = db.query(
        "SELECT * FROM projects WHERE company_id=? ORDER BY id DESC LIMIT 5", (company["id"],))
    for p in recent_projects:
        p["progress"] = _project_progress(p["id"])
    today_events = db.query(
        "SELECT * FROM events WHERE user_id=? AND event_date=? ORDER BY start_time, id",
        (g.user["id"], utils.today_str()))
    return render_template("boss/dashboard.html", company=company,
                           pending_reports=pending_reports["c"], pending_coops=pending_coops["c"],
                           active_projects=active_projects["c"], staff_count=staff_count["c"],
                           running_tasks=running_tasks["c"], recent_projects=recent_projects,
                           last_backup=backup.last_backup_info(), today_events=today_events)


# ---------------- 公司画像 ----------------

@bp.route("/company", methods=["GET", "POST"])
@boss_required
def company_profile():
    company = _company()
    profile = utils.parse_json_field(company["profile_json"])
    achievements = utils.parse_json_field(company["achievements_json"])
    if isinstance(achievements, dict):
        achievements = []
    if request.method == "POST":
        raw_text = (request.form.get("raw_text") or "").strip()
        file_text = ""
        file_names = []
        files = request.files.getlist("files")
        for f in files:
            name, orig = utils.save_upload(f)
            if name:
                file_names.append(orig)
                import os
                import config
                file_text += "\n【上传文件：%s】\n%s\n" % (
                    orig, utils.extract_text(os.path.join(config.UPLOAD_FOLDER, name)))
        combined = raw_text + file_text
        if combined.strip():
            db.execute("UPDATE companies SET raw_profile_text=? WHERE id=?",
                       (combined.strip(), company["id"]))
        profile_d, ach_d = ai.parse_company_profile(combined.strip(), g.user) if combined.strip() else (None, None)
        if profile_d is None:
            flash("已保存填写内容。AI 解析暂不可用，请稍后再点“AI 解析”重试", "warn")
        else:
            db.execute("UPDATE companies SET profile_json=?, achievements_json=? WHERE id=?",
                       (utils.to_json_text(profile_d), utils.to_json_text(ach_d or []), company["id"]))
            ai.update_memory(g.user["id"], company["id"], "更新了公司画像信息" +
                             ("，并上传了文件：" + "、".join(file_names) if file_names else ""))
            flash("AI 已解析公司画像，请查看确认", "success")
        return redirect(url_for("boss.company_profile"))
    return render_template("boss/company.html", company=company, profile=profile,
                           achievements=achievements)


@bp.route("/company/members")
@boss_required
def members():
    company = _company()
    staff = db.query(
        "SELECT u.id, u.display_name, u.created_at, p.profile_json, p.raw_text FROM users u "
        "LEFT JOIN employee_profiles p ON p.user_id=u.id "
        "WHERE u.company_id=? AND u.role='staff' ORDER BY u.id", (company["id"],))
    for s in staff:
        s["profile"] = utils.parse_json_field(s["profile_json"])
        load = db.query_one(
            "SELECT COUNT(*) c FROM tasks WHERE assignee_id=? AND status NOT IN ('done','rejected')",
            (s["id"],))
        s["load"] = load["c"]
    return render_template("boss/members.html", company=company, staff=staff)


# ---------------- AI 洞察 ----------------

@bp.route("/insights")
@boss_required
def insights():
    company = _company()
    groups = {}
    for cat, name in CATEGORY_NAMES.items():
        items = db.query(
            "SELECT * FROM insights WHERE company_id=? AND category=? ORDER BY id DESC LIMIT 10",
            (company["id"], cat))
        for it in items:
            it["sources"] = utils.parse_json_field(it["sources"]) if it["sources"] else []
            if isinstance(it["sources"], str):
                it["sources"] = [it["sources"]]
            if not it["sources"]:
                it["sources"] = ["本条为信息源功能上线前的历史洞察：依据 AI 内置知识库 + 公司画像"]
        groups[cat] = {"name": name, "items": items}
    strategy = ai.get_stock_strategy()
    stock_history = db.query(
        "SELECT * FROM stock_analyses WHERE company_id=? ORDER BY id DESC LIMIT 10",
        (company["id"],))
    latest_peer = db.query_one(
        "SELECT * FROM peer_analyses WHERE company_id=? ORDER BY id DESC LIMIT 1",
        (company["id"],))
    peer_report = None
    peer_snapshot = None
    if latest_peer:
        peer_report = utils.parse_json_field(latest_peer["report_json"])
        peer_snapshot = utils.parse_json_field(latest_peer["snapshot_json"])
    return render_template("boss/insights.html", company=company, groups=groups,
                           strategy=strategy, stock_history=stock_history,
                           peer_report=peer_report, peer_snapshot=peer_snapshot,
                           peer_created_at=latest_peer["created_at"] if latest_peer else None)


@bp.route("/insights/trigger", methods=["POST"])
@boss_required
def insights_trigger():
    company = _company()
    category = request.form.get("category") or request.json.get("category")
    if category not in CATEGORY_NAMES:
        return utils.api_err("分类无效")
    latest = db.query_one(
        "SELECT * FROM insights WHERE company_id=? AND category=? ORDER BY id DESC LIMIT 1",
        (company["id"], category))
    if latest and latest["created_at"] >= utils.hours_ago_str(24):
        return utils.api_ok({"status": "fresh", "insight": latest}, "洞察仍是最新的（24 小时内）")
    data = ai.generate_insight(company["id"], category, g.user)
    if not data:
        return utils.api_err("AI 暂时不可用，请稍后重试", 503)
    db.execute(
        "INSERT INTO insights (company_id, category, title, content, relevance, source_type, sources, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (company["id"], category, data["title"], data["content"], data["relevance"], "manual",
         utils.to_json_text(data.get("sources", [])), utils.now_str()))
    ai.update_memory(g.user["id"], company["id"], "生成了一条%s洞察：%s" % (CATEGORY_NAMES[category], data["title"]))
    latest = db.query_one(
        "SELECT * FROM insights WHERE company_id=? AND category=? ORDER BY id DESC LIMIT 1",
        (company["id"], category))
    return utils.api_ok({"status": "generated", "insight": latest})


# ---------------- 项目 ----------------

@bp.route("/projects")
@boss_required
def projects():
    company = _company()
    items = db.query("SELECT * FROM projects WHERE company_id=? ORDER BY id DESC", (company["id"],))
    for p in items:
        p["progress"] = _project_progress(p["id"])
    return render_template("boss/projects.html", company=company, projects=items)


@bp.route("/projects/ai-suggest", methods=["POST"])
@boss_required
def projects_ai_suggest():
    company = _company()
    suggestions = ai.suggest_projects(company["id"], g.user)
    if suggestions is None:
        return utils.api_err("AI 暂时不可用，请稍后重试", 503)
    return utils.api_ok({"suggestions": suggestions})


@bp.route("/projects/adopt", methods=["POST"])
@boss_required
def projects_adopt():
    company = _company()
    data = request.get_json(silent=True) or request.form
    name = (data.get("name") or "").strip()
    description = (data.get("description") or "").strip()
    reason = (data.get("reason") or "").strip()
    basis = data.get("basis") or []
    if isinstance(basis, str):
        basis = [basis]
    if basis:
        reason = reason + ("\n判断依据：" + "；".join(str(b) for b in basis if b))
    if not name:
        return utils.api_err("项目名称不能为空")
    pid = db.execute(
        "INSERT INTO projects (company_id, name, description, type, status, ai_reason, created_by, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (company["id"], name, description, "ai_suggested", "planning", reason, g.user["id"], utils.now_str()))
    ai.update_memory(g.user["id"], company["id"], "采纳了 AI 推荐项目：" + name)
    return utils.api_ok({"id": pid}, "项目已创建")


@bp.route("/projects/<int:pid>")
@boss_required
def project_detail(pid):
    company = _company()
    project = db.query_one("SELECT * FROM projects WHERE id=? AND company_id=?", (pid, company["id"]))
    if not project:
        flash("项目不存在", "error")
        return redirect(url_for("boss.projects"))
    tasks = db.query(
        "SELECT t.*, u.display_name AS assignee_name FROM tasks t "
        "LEFT JOIN users u ON t.assignee_id=u.id WHERE t.project_id=? ORDER BY t.id", (pid,))
    staff = db.query("SELECT id, display_name FROM users WHERE company_id=? AND role='staff' ORDER BY id",
                     (company["id"],))
    progress = _project_progress(pid)
    member_stats = []
    for t in tasks:
        if t["assignee_id"]:
            found = next((m for m in member_stats if m["user_id"] == t["assignee_id"]), None)
            if not found:
                found = {"user_id": t["assignee_id"], "name": t["assignee_name"], "total": 0, "done": 0}
                member_stats.append(found)
            found["total"] += 1
            if t["status"] == "done":
                found["done"] += 1
    return render_template("boss/project_detail.html", company=company, project=project,
                           tasks=tasks, staff=staff, progress=progress, member_stats=member_stats)


@bp.route("/projects/<int:pid>/decompose", methods=["POST"])
@boss_required
def project_decompose(pid):
    company = _company()
    project = db.query_one("SELECT * FROM projects WHERE id=? AND company_id=?", (pid, company["id"]))
    if not project:
        return utils.api_err("项目不存在", 404)
    note = (request.form.get("boss_note") or "").strip()
    if note:
        db.execute("UPDATE projects SET boss_note=? WHERE id=?", (note, pid))
        project["boss_note"] = note
    staff = db.query(
        "SELECT u.id, u.display_name AS name, p.profile_json AS profile FROM users u "
        "LEFT JOIN employee_profiles p ON p.user_id=u.id "
        "WHERE u.company_id=? AND u.role='staff'", (company["id"],))
    if not staff:
        return utils.api_err("还没有员工加入公司，先请员工凭邀请码加入并填写画像")
    tasks = ai.decompose_project(project, staff, g.user)
    if tasks is None:
        return utils.api_err("AI 暂时不可用，可稍后重试或使用“手动添加任务”", 503)
    valid_ids = {s["id"] for s in staff}
    created = []
    for t in tasks:
        assignee = t.get("assignee_user_id")
        try:
            assignee = int(assignee)
        except (TypeError, ValueError):
            continue
        if assignee not in valid_ids:
            continue
        title = (t.get("title") or "").strip()
        if not title:
            continue
        tid = db.execute(
            "INSERT INTO tasks (project_id, assignee_id, title, description, ai_assign_reason, status, dispatched, created_at) "
            "VALUES (?,?,?,?,?,?,0,?)",
            (pid, assignee, title, t.get("description", ""), t.get("reason", ""), "todo", utils.now_str()))
        created.append({"id": tid, "assignee_id": assignee, "title": title,
                        "description": t.get("description", ""), "reason": t.get("reason", "")})
    if not created:
        return utils.api_err("AI 未能生成有效分工（可能员工画像信息不足），请手动添加任务")
    return utils.api_ok({"tasks": created}, "AI 分工方案已生成，请确认或调整后下发")


@bp.route("/projects/<int:pid>/task-add", methods=["POST"])
@boss_required
def project_task_add(pid):
    company = _company()
    project = db.query_one("SELECT * FROM projects WHERE id=? AND company_id=?", (pid, company["id"]))
    if not project:
        return utils.api_err("项目不存在", 404)
    data = request.get_json(silent=True) or request.form
    title = (data.get("title") or "").strip()
    assignee = data.get("assignee_id")
    if not title:
        return utils.api_err("请填写任务名称")
    assignee = int(assignee) if str(assignee).isdigit() else None
    tid = db.execute(
        "INSERT INTO tasks (project_id, assignee_id, title, description, boss_note, status, dispatched, deadline, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (pid, assignee, title, (data.get("description") or "").strip(),
         (data.get("boss_note") or "").strip(), "todo",
         (data.get("deadline") or "").strip() or None, utils.now_str()))
    return utils.api_ok({"id": tid}, "任务已添加")


@bp.route("/projects/<int:pid>/dispatch", methods=["POST"])
@boss_required
def project_dispatch(pid):
    company = _company()
    project = db.query_one("SELECT * FROM projects WHERE id=? AND company_id=?", (pid, company["id"]))
    if not project:
        return utils.api_err("项目不存在", 404)
    data = request.get_json(silent=True) or request.form
    task_ids = data.get("task_ids") or []
    if isinstance(task_ids, str):
        task_ids = [task_ids]
    n = 0
    for tid in task_ids:
        task = db.query_one("SELECT * FROM tasks WHERE id=? AND project_id=?", (tid, pid))
        if not task:
            continue
        if task["assignee_id"] is None:
            continue
        db.execute("UPDATE tasks SET dispatched=1, status='todo' WHERE id=?", (tid,))
        notify.create_notification(
            task["assignee_id"],
            "老板给你下发了新任务「%s」（项目：%s），请到任务页查看" % (task["title"], project["name"]),
            "/staff/tasks/%d" % tid, "task")
        n += 1
    if n == 0:
        return utils.api_err("没有可下发的任务（请先为任务指定员工）")
    if project["status"] == "planning":
        db.execute("UPDATE projects SET status='active' WHERE id=?", (pid,))
    ai.update_memory(g.user["id"], company["id"], "下发了 %d 个任务（项目：%s）" % (n, project["name"]))
    return utils.api_ok({"count": n}, "已下发 %d 个任务" % n)


@bp.route("/tasks/<int:tid>/adjust", methods=["POST"])
@boss_required
def task_adjust(tid):
    company = _company()
    task = db.query_one(
        "SELECT t.* FROM tasks t JOIN projects p ON t.project_id=p.id "
        "WHERE t.id=? AND p.company_id=?", (tid, company["id"]))
    if not task:
        return utils.api_err("任务不存在", 404)
    data = request.get_json(silent=True) or request.form
    assignee = data.get("assignee_id")
    assignee = int(assignee) if str(assignee).isdigit() else task["assignee_id"]
    db.execute(
        "UPDATE tasks SET assignee_id=?, title=?, description=?, boss_note=?, deadline=? WHERE id=?",
        (assignee, (data.get("title") or task["title"]).strip(),
         (data.get("description") or task["description"]).strip(),
         (data.get("boss_note") or task["boss_note"]).strip(),
         (data.get("deadline") or task["deadline"]).strip() or None, tid))
    return utils.api_ok(message="任务已更新")


@bp.route("/tasks/<int:tid>/delete", methods=["POST"])
@boss_required
def task_delete(tid):
    company = _company()
    task = db.query_one(
        "SELECT t.* FROM tasks t JOIN projects p ON t.project_id=p.id "
        "WHERE t.id=? AND p.company_id=?", (tid, company["id"]))
    if not task:
        return utils.api_err("任务不存在", 404)
    has_reports = db.query_one("SELECT COUNT(*) c FROM reports WHERE task_id=?", (tid,))
    if has_reports["c"]:
        return utils.api_err("该任务已有报告，不能删除")
    db.execute("DELETE FROM tasks WHERE id=?", (tid,))
    return utils.api_ok(message="任务已删除")


# ---------------- 5 轮问询 ----------------

def _inquiry_history(session_id):
    msgs = db.query("SELECT * FROM inquiry_messages WHERE session_id=? ORDER BY id", (session_id,))
    history_text = "\n".join(("老板" if m["role"] == "boss" else "AI") + "：" + m["content"] for m in msgs)
    return msgs, history_text


@bp.route("/inquiry/new", methods=["GET", "POST"])
@boss_required
def inquiry_new():
    company = _company()
    if request.method == "POST":
        topic = (request.form.get("topic") or "").strip()
        if not topic:
            flash("请先写一句话描述你想做的项目", "error")
            return redirect(url_for("boss.inquiry_new"))
        sid = db.execute(
            "INSERT INTO inquiry_sessions (company_id, initiator_id, topic, round, status, created_at) "
            "VALUES (?,?,?,0,'active',?)",
            (company["id"], g.user["id"], topic, utils.now_str()))
        q = ai.inquiry_next_question(db.query_one("SELECT * FROM inquiry_sessions WHERE id=?", (sid,)),
                                     "", g.user) or ai.INQUIRY_FALLBACK_QUESTIONS[0]
        db.execute("INSERT INTO inquiry_messages (session_id, round, role, content, created_at) "
                   "VALUES (?,?,?,?,?)", (sid, 1, "ai", q, utils.now_str()))
        return redirect(url_for("boss.inquiry", sid=sid))
    return render_template("boss/inquiry_new.html", company=company)


@bp.route("/inquiry/<int:sid>", methods=["GET", "POST"])
@boss_required
def inquiry(sid):
    company = _company()
    session_row = db.query_one("SELECT * FROM inquiry_sessions WHERE id=? AND company_id=?",
                               (sid, company["id"]))
    if not session_row:
        flash("问询不存在", "error")
        return redirect(url_for("boss.inquiry_new"))
    if request.method == "POST":
        if session_row["status"] != "active":
            return redirect(url_for("boss.inquiry", sid=sid))
        answer = (request.form.get("answer") or "").strip()
        if not answer:
            flash("请先回答 AI 的问题", "error")
            return redirect(url_for("boss.inquiry", sid=sid))
        new_round = session_row["round"] + 1
        db.execute("INSERT INTO inquiry_messages (session_id, round, role, content, created_at) "
                   "VALUES (?,?,?,?,?)", (sid, new_round, "boss", answer, utils.now_str()))
        _, history = _inquiry_history(sid)
        if new_round >= 5:
            conclusion = ai.inquiry_conclusion(session_row, history, g.user)
            if conclusion is None:
                conclusion = {"项目名": session_row["topic"], "项目描述": "老板原始想法：" + session_row["topic"],
                              "目标": "", "范围": "", "可行性": "待评估（AI 暂不可用）", "主要风险": "", "建议": ""}
            db.execute("UPDATE inquiry_sessions SET round=?, status='done', conclusion_json=? WHERE id=?",
                       (new_round, utils.to_json_text(conclusion), sid))
            db.execute("INSERT INTO inquiry_messages (session_id, round, role, content, created_at) "
                       "VALUES (?,?,?,?,?)",
                       (sid, new_round, "ai",
                        "问询完成。结论：\n" + json.dumps(conclusion, ensure_ascii=False, indent=1),
                        utils.now_str()))
            ai.update_memory(g.user["id"], company["id"], "完成 5 轮问询：%s" % session_row["topic"])
            flash("5 轮问询已完成，请看下方 AI 结论", "success")
        else:
            db.execute("UPDATE inquiry_sessions SET round=? WHERE id=?", (new_round, sid))
            q = ai.inquiry_next_question(session_row, history, g.user) or \
                ai.INQUIRY_FALLBACK_QUESTIONS[min(new_round, len(ai.INQUIRY_FALLBACK_QUESTIONS) - 1)]
            db.execute("INSERT INTO inquiry_messages (session_id, round, role, content, created_at) "
                       "VALUES (?,?,?,?,?)", (sid, new_round + 1, "ai", q, utils.now_str()))
        return redirect(url_for("boss.inquiry", sid=sid))
    session_row = db.query_one("SELECT * FROM inquiry_sessions WHERE id=?", (sid,))
    msgs, _ = _inquiry_history(sid)
    conclusion = utils.parse_json_field(session_row["conclusion_json"]) if session_row["status"] == "done" else None
    return render_template("boss/inquiry.html", company=company, session=session_row,
                           messages=msgs, conclusion=conclusion)


@bp.route("/inquiry/<int:sid>/finish", methods=["POST"])
@boss_required
def inquiry_finish(sid):
    company = _company()
    session_row = db.query_one("SELECT * FROM inquiry_sessions WHERE id=? AND company_id=?",
                               (sid, company["id"]))
    if not session_row or session_row["status"] != "active":
        return redirect(url_for("boss.inquiry", sid=sid))
    _, history = _inquiry_history(sid)
    conclusion = ai.inquiry_conclusion(session_row, history, g.user)
    if conclusion is None:
        conclusion = {"项目名": session_row["topic"], "项目描述": "老板原始想法：" + session_row["topic"],
                      "目标": "", "范围": "", "可行性": "待评估（AI 暂不可用）", "主要风险": "", "建议": ""}
    db.execute("UPDATE inquiry_sessions SET status='done', conclusion_json=? WHERE id=?",
               (utils.to_json_text(conclusion), sid))
    flash("问询已提前结束，AI 结论已生成", "success")
    return redirect(url_for("boss.inquiry", sid=sid))


@bp.route("/inquiry/<int:sid>/abandon", methods=["POST"])
@boss_required
def inquiry_abandon(sid):
    company = _company()
    session_row = db.query_one("SELECT * FROM inquiry_sessions WHERE id=? AND company_id=?",
                               (sid, company["id"]))
    if session_row:
        db.execute("UPDATE inquiry_sessions SET status='abandoned' WHERE id=?", (sid,))
    flash("已放弃该问询", "success")
    return redirect(url_for("boss.projects"))


@bp.route("/inquiry/<int:sid>/project", methods=["POST"])
@boss_required
def inquiry_create_project(sid):
    company = _company()
    session_row = db.query_one("SELECT * FROM inquiry_sessions WHERE id=? AND company_id=?",
                               (sid, company["id"]))
    if not session_row or session_row["status"] != "done":
        flash("问询尚未完成", "error")
        return redirect(url_for("boss.inquiry", sid=sid))
    conclusion = utils.parse_json_field(session_row["conclusion_json"])
    name = (conclusion.get("项目名") or session_row["topic"]).strip()
    description = "\n".join(
        "%s：%s" % (k, v) for k, v in conclusion.items()
        if k not in ("项目名", "建议") and v)
    pid = db.execute(
        "INSERT INTO projects (company_id, name, description, type, status, ai_reason, created_by, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (company["id"], name, description, "boss_proposed", "planning",
         utils.to_json_text(conclusion), g.user["id"], utils.now_str()))
    flash("已立项「%s」，接下来可以 AI 智能分工" % name, "success")
    return redirect(url_for("boss.project_detail", pid=pid))


# ---------------- 报告终审 ----------------

@bp.route("/reports")
@boss_required
def reports():
    company = _company()
    items = db.query(
        "SELECT r.*, t.title AS task_title, t.assignee_id, u.display_name AS author_name, "
        "p.name AS project_name FROM reports r "
        "JOIN tasks t ON r.task_id=t.id JOIN projects p ON t.project_id=p.id "
        "LEFT JOIN users u ON r.author_id=u.id "
        "WHERE p.company_id=? AND r.ai_status IN ('passed','unavailable') AND r.boss_status='pending' "
        "ORDER BY r.id DESC", (company["id"],))
    return render_template("boss/reports.html", company=company, reports=items)


@bp.route("/reports/<int:rid>/review", methods=["GET", "POST"])
@boss_required
def report_review(rid):
    company = _company()
    item = db.query_one(
        "SELECT r.*, t.title AS task_title, t.id AS task_id, t.project_id, "
        "u.display_name AS author_name, p.name AS project_name FROM reports r "
        "JOIN tasks t ON r.task_id=t.id JOIN projects p ON t.project_id=p.id "
        "LEFT JOIN users u ON r.author_id=u.id "
        "WHERE r.id=? AND p.company_id=?", (rid, company["id"]))
    if not item:
        flash("报告不存在", "error")
        return redirect(url_for("boss.reports"))
    if request.method == "POST":
        action = request.form.get("action")
        comment = (request.form.get("comment") or "").strip()
        if action == "approve":
            db.execute("UPDATE reports SET boss_status='approved', boss_comment=? WHERE id=?", (comment, rid))
            db.execute("UPDATE tasks SET status='done' WHERE id=?", (item["task_id"],))
            _maybe_finish_project(item["project_id"])
            notify.create_notification(
                item["author_id"],
                "老板通过了你在任务「%s」上提交的报告，任务完成！" % item["task_title"],
                "/staff/tasks/%d" % item["task_id"], "report")
            ai.update_memory(g.user["id"], company["id"],
                             "终审通过了任务「%s」的报告" % item["task_title"])
            flash("已通过，任务完成", "success")
        elif action == "reject":
            db.execute("UPDATE reports SET boss_status='rejected', boss_comment=? WHERE id=?", (comment, rid))
            db.execute("UPDATE tasks SET status='in_progress' WHERE id=?", (item["task_id"],))
            notify.create_notification(
                item["author_id"],
                "老板驳回了你在任务「%s」上提交的报告，请修改后重交。老板意见：%s" % (
                    item["task_title"], comment or "（无）"),
                "/staff/tasks/%d" % item["task_id"], "report")
            ai.update_memory(g.user["id"], company["id"],
                             "驳回了任务「%s」的报告：%s" % (item["task_title"], comment[:80]))
            flash("已驳回，员工将看到你的意见并修改重交", "success")
        else:
            flash("请选择通过或驳回", "error")
        return redirect(url_for("boss.reports"))
    item["ai_review"] = utils.parse_json_field(item["ai_review_json"])
    item["attachments"] = utils.parse_json_field(item["attachments_json"])
    return render_template("boss/report_review.html", company=company, report=item)


def _maybe_finish_project(project_id):
    tasks = db.query("SELECT * FROM tasks WHERE project_id=?", (project_id,))
    if tasks and all(t["status"] == "done" for t in tasks):
        db.execute("UPDATE projects SET status='done' WHERE id=?", (project_id,))


# ---------------- 合作对接 ----------------

@bp.route("/coop")
@boss_required
def coop():
    company = _company()
    items = db.query("SELECT * FROM coop_requests WHERE company_id=? ORDER BY id DESC", (company["id"],))
    for it in items:
        it["analysis"] = utils.parse_json_field(it["ai_analysis"])
    return render_template("boss/coop.html", company=company, requests=items)


@bp.route("/coop/<int:cid>/analyze", methods=["POST"])
@boss_required
def coop_analyze(cid):
    company = _company()
    req = db.query_one("SELECT * FROM coop_requests WHERE id=? AND company_id=?", (cid, company["id"]))
    if not req:
        return utils.api_err("请求不存在", 404)
    text = ai.analyze_coop_request(req, company["id"], g.user)
    if text is None:
        return utils.api_err("AI 暂时不可用，请稍后重试", 503)
    db.execute("UPDATE coop_requests SET ai_analysis=? WHERE id=?", (text, cid))
    return utils.api_ok(message="AI 分析已生成")


@bp.route("/coop/<int:cid>/approve", methods=["POST"])
@boss_required
def coop_approve(cid):
    company = _company()
    req = db.query_one("SELECT * FROM coop_requests WHERE id=? AND company_id=?", (cid, company["id"]))
    if not req:
        return utils.api_err("请求不存在", 404)
    name = "合作项目：%s" % (req["from_name"] or "外部企业")
    pid = db.execute(
        "INSERT INTO projects (company_id, name, description, type, status, ai_reason, coop_request_id, created_by, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (company["id"], name, req["content"], "coop", "planning",
         req["ai_analysis"] or "合作请求已批准", cid, g.user["id"], utils.now_str()))
    db.execute("UPDATE coop_requests SET status='approved' WHERE id=?", (cid,))
    ai.update_memory(g.user["id"], company["id"], "批准了合作请求（%s）并立项" % name)
    return utils.api_ok({"project_id": pid}, "已批准并立项，可进入项目详情进行分工")


@bp.route("/coop/<int:cid>/reject", methods=["POST"])
@boss_required
def coop_reject(cid):
    company = _company()
    req = db.query_one("SELECT * FROM coop_requests WHERE id=? AND company_id=?", (cid, company["id"]))
    if req:
        db.execute("UPDATE coop_requests SET status='rejected' WHERE id=?", (cid,))
    return utils.api_ok(message="已婉拒该合作请求")


# ---------------- 图表页 ----------------

@bp.route("/charts")
@boss_required
def charts():
    company = _company()
    staff = db.query("SELECT id, display_name FROM users WHERE company_id=? AND role='staff' ORDER BY id",
                     (company["id"],))
    projects = db.query("SELECT id, name FROM projects WHERE company_id=? ORDER BY id DESC", (company["id"],))
    return render_template("boss/charts.html", company=company, staff=staff, projects=projects)


# ---------------- 股票专业分析（每周模型迭代） ----------------

def _run_stock_iteration():
    """复盘过去未复盘的分析 vs 实际走势，产出方法论新版本；无历史分析返回 None"""
    past = db.query("SELECT * FROM stock_analyses WHERE reviewed=0 ORDER BY id DESC LIMIT 10")
    if not past:
        return None
    items = []
    for p in past:
        rep = utils.parse_json_field(p["report_json"])
        snap = utils.parse_json_field(p["snapshot_json"])
        old_price = ((snap.get("quote") or {}).get("最新价"))
        quote = marketdata.get_quote(p["secid"])
        pct = None
        if quote and old_price:
            pct = round((quote["最新价"] / old_price - 1) * 100, 2)
        items.append({
            "股票": "%s(%s)" % (p["stock_name"], p["stock_code"]),
            "分析时间": p["created_at"][:10],
            "当时评级": rep.get("评级", "?"),
            "当时价格": old_price,
            "最新价": quote["最新价"] if quote else "未知",
            "期间涨跌幅%": pct,
            "当时核心结论": "；".join((rep.get("核心理由") or [])[:2]),
        })
    old = ai.get_stock_strategy()
    result = ai.iterate_stock_strategy(items, old["methodology"], g.user)
    if not result:
        return None
    db.execute(
        "UPDATE ai_strategy SET version=version+1, methodology=?, lessons=?, updated_at=? WHERE kind='stock'",
        (result.get("methodology") or old["methodology"],
         utils.to_json_text(result.get("教训", [])), utils.now_str()))
    ids = [p["id"] for p in past]
    db.execute("UPDATE stock_analyses SET reviewed=1 WHERE id IN (%s)"
               % ",".join("?" * len(ids)), tuple(ids))
    return ai.get_stock_strategy()


@bp.route("/stocks")
@boss_required
def stocks():
    company = _company()
    strategy = ai.get_stock_strategy()
    strategy["lessons"] = utils.parse_json_field(strategy["lessons"])
    history = db.query(
        "SELECT * FROM stock_analyses WHERE company_id=? ORDER BY id DESC LIMIT 20",
        (company["id"],))
    for h in history:
        rep = utils.parse_json_field(h["report_json"])
        h["rating"] = rep.get("rating") or rep.get("评级") or h["rating"]
        h["summary"] = rep.get("评级说明") or (rep.get("核心理由") or [""])[0]
    return render_template("boss/stocks.html", company=company, strategy=strategy,
                           analyses=history)


@bp.route("/stocks/analyze", methods=["POST"])
@boss_required
def stocks_analyze():
    company = _company()
    keyword = (request.form.get("keyword") or (request.get_json(silent=True) or {}).get("keyword") or "").strip()
    if not keyword:
        return utils.api_err("请输入股票名称或 6 位代码")
    candidates = marketdata.search_stock(keyword)
    if not candidates:
        return utils.api_err("没有找到这只股票，试试输入全称或 6 位代码")
    stock = candidates[0]
    # 方法论超过 7 天 → 自动迭代
    strategy = ai.get_stock_strategy()
    iterated = False
    iterated_msg = ""
    if ai.stock_strategy_stale(strategy):
        new_strategy = _run_stock_iteration()
        if new_strategy:
            strategy = new_strategy
            iterated = True
            iterated_msg = "本周模型已自动迭代至 v%d" % strategy["version"]
    quote = marketdata.get_quote(stock["secid"])
    bars = marketdata.get_kline(stock["secid"], 120)
    finance = marketdata.get_finance(stock["code"], stock["market"])
    if not quote or not bars:
        return utils.api_err("行情数据获取失败，请稍后重试", 503)
    indicators = marketdata.compute_indicators(bars)
    snapshot = {"stock": stock, "quote": quote, "finance": finance, "indicators": indicators}
    peer_context = _latest_peer_context(company["id"])
    research, final = ai.analyze_stock(snapshot, strategy, g.user, peer_context=peer_context)
    if not final:
        return utils.api_err("AI 分析暂时不可用，请稍后重试", 503)
    rating = final.get("评级", "")
    sid = db.execute(
        "INSERT INTO stock_analyses (company_id, stock_code, stock_name, secid, snapshot_json, "
        "research_json, report_json, rating, reviewed, created_at) VALUES (?,?,?,?,?,?,?,?,0,?)",
        (company["id"], stock["code"], stock["name"], stock["secid"],
         utils.to_json_text(snapshot), utils.to_json_text(research or {}),
         utils.to_json_text(final), rating, utils.now_str()))
    ai.update_memory(g.user["id"], company["id"],
                     "分析了股票 %s(%s)，评级：%s" % (stock["name"], stock["code"], rating))
    return utils.api_ok({"id": sid, "report": final, "research": research,
                         "snapshot": snapshot, "iterated": iterated,
                         "strategy_version": strategy["version"], "iterated_msg": iterated_msg})


@bp.route("/stocks/<int:sid>")
@boss_required
def stock_detail(sid):
    company = _company()
    item = db.query_one("SELECT * FROM stock_analyses WHERE id=? AND company_id=?", (sid, company["id"]))
    if not item:
        flash("分析记录不存在", "error")
        return redirect(url_for("boss.stocks"))
    item["report"] = utils.parse_json_field(item["report_json"])
    item["research"] = utils.parse_json_field(item["research_json"])
    item["snapshot"] = utils.parse_json_field(item["snapshot_json"])
    return render_template("boss/stock_detail.html", company=company, item=item)


@bp.route("/stocks/iterate", methods=["POST"])
@boss_required
def stocks_iterate():
    new_strategy = _run_stock_iteration()
    if not new_strategy:
        return utils.api_err("暂时没有可复盘的历史分析记录，先做几次股票分析再迭代")
    return utils.api_ok({"version": new_strategy["version"],
                         "lessons": utils.parse_json_field(new_strategy["lessons"]),
                         "updated_at": new_strategy["updated_at"]},
                        "模型已迭代至 v%d" % new_strategy["version"])


# ---------------- 同业公司股票检索（主动横向参考） ----------------

def _latest_peer_context(company_id):
    """最新一份同业群像分析，转为注入个股研判的参考文本；无则返回 None"""
    row = db.query_one(
        "SELECT * FROM peer_analyses WHERE company_id=? ORDER BY id DESC LIMIT 1", (company_id,))
    if not row:
        return None
    rep = utils.parse_json_field(row["report_json"])
    snap = utils.parse_json_field(row["snapshot_json"])
    lines = ["行业定位：%s" % (row["industry_desc"] or "")[:200]]
    if rep.get("行业态势"):
        lines.append("行业态势：" + rep["行业态势"])
    if rep.get("估值对比"):
        lines.append("同业估值：" + rep["估值对比"])
    peers = (snap.get("peers") or [])[:4]
    if peers:
        lines.append("同业快照：" + "；".join(
            "%s(%s) PE%s PB%s" % (p.get("name"), p.get("code"),
                                  (p.get("quote") or {}).get("市盈率(动)"),
                                  (p.get("quote") or {}).get("市净率")) for p in peers))
    if rep.get("对本公司的启示"):
        lines.append("启示：" + "；".join(rep["对本公司的启示"]))
    return "\n".join(lines)


@bp.route("/stocks/peers/analyze", methods=["POST"])
@boss_required
def stocks_peers_analyze():
    """主动检索与公司定位类似的上司公司股票并做群像分析"""
    company = _company()
    profile = utils.parse_json_field(company["profile_json"])
    parts = [str(profile.get(k)) for k in ("定位", "行业", "主营业务", "核心优势") if profile.get(k)]
    industry_desc = "；".join(parts) or (company["raw_profile_text"] or "")[:300]
    if not industry_desc.strip():
        return utils.api_err("请先在「公司画像」填写公司定位与行业，AI 才能检索同类公司")
    candidates = ai.suggest_peer_stocks(industry_desc, g.user)
    if not candidates:
        return utils.api_err("AI 暂时不可用，请稍后重试", 503)
    peers, seen = [], set()
    for cand in candidates[:6]:
        code = str(cand.get("code") or "").strip()
        if not re.fullmatch(r"\d{6}", code) or code in seen:
            continue
        found = marketdata.search_stock(code)
        if not found:
            continue
        stk = found[0]
        q = marketdata.get_quote(stk["secid"])
        bars = marketdata.get_kline(stk["secid"], 120)
        if not q or len(bars) < 20:
            continue
        seen.add(code)
        peers.append({"code": code, "name": q["名称"], "secid": stk["secid"],
                      "reason": str(cand.get("reason") or "").strip(),
                      "quote": q, "indicators": marketdata.compute_indicators(bars)})
        if len(peers) >= 4:
            break
    if len(peers) < 2:
        return utils.api_err("未找到足够的同业上市公司行情数据，请稍后重试", 503)
    report = ai.analyze_peer_group(industry_desc, peers, g.user)
    if not report:
        return utils.api_err("AI 分析暂时不可用，请稍后重试", 503)
    snapshot = {"industry": industry_desc, "peers": peers}
    pid = db.execute(
        "INSERT INTO peer_analyses (company_id, industry_desc, snapshot_json, report_json, created_at) "
        "VALUES (?,?,?,?,?)",
        (company["id"], industry_desc, utils.to_json_text(snapshot),
         utils.to_json_text(report), utils.now_str()))
    ai.update_memory(g.user["id"], company["id"],
                     "检索了同业上市公司股票：%s" % "、".join(p["name"] for p in peers))
    return utils.api_ok({"id": pid, "report": report,
                         "peers": [{"code": p["code"], "name": p["name"],
                                    "price": (p["quote"] or {}).get("最新价"),
                                    "pe": (p["quote"] or {}).get("市盈率(动)"),
                                    "pb": (p["quote"] or {}).get("市净率"),
                                    "reason": p["reason"]} for p in peers]},
                        "同业股票分析完成")
