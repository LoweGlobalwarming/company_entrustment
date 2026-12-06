# -*- coding: utf-8 -*-
"""日历模块：周/月/年视图 + 日程增删改（个人日程，AI 分析要素之一）"""
import calendar as pycal
import datetime

from flask import Blueprint, g, redirect, render_template, request, url_for

from .. import db, utils
from ..auth import load_logged_in_user, login_required

bp = Blueprint("calendar", __name__)

WEEKDAY_NAMES = ["一", "二", "三", "四", "五", "六", "日"]


def _parse_date(s):
    try:
        return datetime.datetime.strptime((s or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return datetime.date.today()


def _events_for(user_id, start, end):
    rows = db.query(
        "SELECT * FROM events WHERE user_id=? AND event_date>=? AND event_date<=? "
        "ORDER BY event_date, start_time, id",
        (user_id, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")))
    by_date = {}
    for r in rows:
        by_date.setdefault(r["event_date"], []).append(r)
    return by_date


def _week_days(anchor):
    monday = anchor - datetime.timedelta(days=anchor.weekday())
    return [monday + datetime.timedelta(days=i) for i in range(7)]


def _month_cells(year, month):
    """周一开头的 6x7 网格，每格为 date 或 None"""
    first = datetime.date(year, month, 1)
    offset = first.weekday()
    grid_start = first - datetime.timedelta(days=offset)
    cells = []
    for i in range(42):
        cells.append(grid_start + datetime.timedelta(days=i))
    return cells


def _year_months(year):
    return [(year, m) for m in range(1, 13)]


@bp.route("/calendar")
@login_required
def calendar_page():
    user = load_logged_in_user()
    view = request.args.get("view", "week")
    if view not in ("week", "month", "year"):
        view = "week"
    anchor = _parse_date(request.args.get("date", ""))
    today = datetime.date.today()

    # 视图数据
    data = {"view": view, "anchor": anchor.strftime("%Y-%m-%d"),
            "anchor_label": "%d.%02d" % (anchor.year, anchor.month),
            "today": today.strftime("%Y-%m-%d")}
    if view == "week":
        days = _week_days(anchor)
        by_date = _events_for(user["id"], days[0], days[-1])
        data["days"] = [{"date": d.strftime("%Y-%m-%d"), "day": d.day,
                         "weekday": WEEKDAY_NAMES[d.weekday()],
                         "is_today": d == today,
                         "events": by_date.get(d.strftime("%Y-%m-%d"), [])} for d in days]
        data["range_label"] = "%d.%02d.%02d - %d.%02d.%02d" % (
            days[0].year, days[0].month, days[0].day, days[-1].year, days[-1].month, days[-1].day)
    elif view == "month":
        cells = _month_cells(anchor.year, anchor.month)
        by_date = _events_for(user["id"], cells[0], cells[-1])
        data["cells"] = [{"date": c.strftime("%Y-%m-%d"), "day": c.day,
                          "in_month": c.month == anchor.month,
                          "is_today": c == today,
                          "events": by_date.get(c.strftime("%Y-%m-%d"), [])} for c in cells]
        data["range_label"] = "%d.%02d" % (anchor.year, anchor.month)
    else:  # year
        months = []
        for (y, m) in _year_months(anchor.year):
            cells = _month_cells(y, m)
            by_date = _events_for(user["id"], cells[0], cells[-1])
            months.append({
                "label": "%d月" % m,
                "cells": [{"date": c.strftime("%Y-%m-%d"), "day": c.day,
                           "in_month": c.month == m, "is_today": c == today,
                           "has_events": c.strftime("%Y-%m-%d") in by_date} for c in cells]})
        data["months"] = months
        data["range_label"] = str(anchor.year)

    # 导航
    if view == "week":
        prev_anchor = (anchor - datetime.timedelta(days=7))
        next_anchor = (anchor + datetime.timedelta(days=7))
    elif view == "month":
        first_next = datetime.date(anchor.year + (1 if anchor.month == 12 else 0),
                                   1 if anchor.month == 12 else anchor.month + 1, 1)
        last_prev = first_next - datetime.timedelta(days=1)
        prev_anchor = last_prev.replace(day=1)
        next_anchor = first_next
    else:
        prev_anchor = anchor.replace(year=anchor.year - 1, month=1, day=1)
        next_anchor = anchor.replace(year=anchor.year + 1, month=1, day=1)
    data["prev_link"] = url_for("calendar.calendar_page", view=view, date=prev_anchor.strftime("%Y-%m-%d"))
    data["next_link"] = url_for("calendar.calendar_page", view=view, date=next_anchor.strftime("%Y-%m-%d"))
    data["week_link"] = url_for("calendar.calendar_page", view="week", date=anchor.strftime("%Y-%m-%d"))
    data["month_link"] = url_for("calendar.calendar_page", view="month", date=anchor.strftime("%Y-%m-%d"))
    data["year_link"] = url_for("calendar.calendar_page", view="year", date=anchor.strftime("%Y-%m-%d"))

    company = db.query_one("SELECT * FROM companies WHERE id=?", (user["company_id"],)) if user["company_id"] else None
    return render_template("calendar.html", company=company, data=data,
                           picker_years=list(range(today.year - 4, today.year + 6)))


# ---------------- 日程 JSON API ----------------

def _own_event(eid):
    user = load_logged_in_user()
    return db.query_one("SELECT * FROM events WHERE id=? AND user_id=?", (eid, user["id"]))


@bp.route("/api/calendar/events", methods=["POST"])
@login_required
def create_event():
    user = load_logged_in_user()
    data = request.get_json(silent=True) or request.form
    title = (data.get("title") or "").strip()
    event_date = (data.get("event_date") or "").strip()
    if not title or not event_date:
        return utils.api_err("请填写日程标题和日期")
    try:
        datetime.datetime.strptime(event_date[:10], "%Y-%m-%d")
    except ValueError:
        return utils.api_err("日期格式不正确")
    start_time = (data.get("start_time") or "").strip()
    end_time = (data.get("end_time") or "").strip()
    if start_time and not re_valid_time(start_time):
        return utils.api_err("开始时间格式不正确")
    if end_time and not re_valid_time(end_time):
        return utils.api_err("结束时间格式不正确")
    eid = db.execute(
        "INSERT INTO events (user_id, company_id, title, note, event_date, start_time, end_time, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (user["id"], user["company_id"] or 0, title, (data.get("note") or "").strip(),
         event_date[:10], start_time, end_time, utils.now_str()))
    return utils.api_ok({"id": eid}, "日程已添加")


def re_valid_time(t):
    try:
        datetime.datetime.strptime(t, "%H:%M")
        return True
    except ValueError:
        return False


@bp.route("/api/calendar/events/<int:eid>/update", methods=["POST"])
@login_required
def update_event(eid):
    ev = _own_event(eid)
    if not ev:
        return utils.api_err("日程不存在", 404)
    data = request.get_json(silent=True) or request.form
    title = (data.get("title") or ev["title"]).strip()
    event_date = (data.get("event_date") or ev["event_date"]).strip()
    if not title or not event_date:
        return utils.api_err("请填写日程标题和日期")
    start_time = (data.get("start_time") or "").strip()
    end_time = (data.get("end_time") or "").strip()
    db.execute(
        "UPDATE events SET title=?, note=?, event_date=?, start_time=?, end_time=? WHERE id=?",
        (title, (data.get("note") or ev["note"]).strip(), event_date[:10],
         start_time, end_time, eid))
    return utils.api_ok(message="日程已更新")


@bp.route("/api/calendar/events/<int:eid>/delete", methods=["POST"])
@login_required
def delete_event(eid):
    ev = _own_event(eid)
    if not ev:
        return utils.api_err("日程不存在", 404)
    db.execute("DELETE FROM events WHERE id=?", (eid,))
    return utils.api_ok(message="日程已删除")
