# -*- coding: utf-8 -*-
"""SQLite 数据库访问：连接复用、初始化、查询辅助"""
import datetime
import json
import os
import sqlite3

from flask import g
from werkzeug.security import generate_password_hash

import config


def get_db():
    """按请求复用连接，开启 WAL 与行字典模式"""
    if "db" not in g:
        os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
        conn = sqlite3.connect(config.DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        g.db = conn
    return g.db


def close_db(_e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(_app=None):
    """执行 schema.sql 建表（幂等）+ 存量表迁移 + 首次启动注入演示数据"""
    conn = sqlite3.connect(config.DB_PATH)
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql"),
                  encoding="utf-8") as f:
            conn.executescript(f.read())
        # 存量表迁移：为老库补充新列
        cols = [r[1] for r in conn.execute("PRAGMA table_info(insights)").fetchall()]
        if "sources" not in cols:
            conn.execute("ALTER TABLE insights ADD COLUMN sources TEXT DEFAULT ''")
        if config.DEMO_DATA:
            _seed_demo_data(conn)
        conn.commit()
    finally:
        conn.close()


def _seed_demo_data(conn):
    """首次启动（users 表为空）时注入一套演示公司数据，方便用户体验（可自行删除）"""
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        return
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    today = datetime.date.today()

    def d(offset):
        return (today + datetime.timedelta(days=offset)).strftime("%Y-%m-%d")

    # 演示老板 + 演示员工
    conn.execute(
        "INSERT INTO users (username, password_hash, role, display_name, company_id, created_at) "
        "VALUES (?,?,?,?,?,?)",
        ("demoboss", generate_password_hash("123456"), "boss", "演示老板", 1, now))
    conn.execute(
        "INSERT INTO users (username, password_hash, role, display_name, company_id, created_at) "
        "VALUES (?,?,?,?,?,?)",
        ("demostaff", generate_password_hash("123456"), "staff", "演示员工", 1, now))
    profile = {"定位": "面向工业园区的废水处理环保科技服务商", "行业": "环保科技—工业园区废水处理",
               "规模": "30人", "组织架构": "研发、工程、市场三个部门",
               "核心优势": "小型团队灵活、园区贴身服务", "主要挑战": "融资与规模化",
               "建议调研方向": ["工业园区废水处理细分市场容量", "排污许可收紧带来的需求变化"]}
    achievements = [{"名称": "某电子园区污水处理站改造", "说明": "完成日处理 2000 吨改造，出水达一级 A"},
                    {"名称": "三家工厂排污许可证合规辅导", "说明": "协助客户通过环保验收"}]
    conn.execute(
        "INSERT INTO companies (name, owner_id, invite_code, api_token, profile_json, achievements_json, raw_profile_text, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("演示科技公司", 1, "DEMO66", "demo-api-token-please-change", json.dumps(profile, ensure_ascii=False),
         json.dumps(achievements, ensure_ascii=False),
         "我们是一家环保科技公司，定位工业园区废水处理，30人，设研发、工程、市场三个部门。", now))
    staff_profile = {"技能": "污水处理工艺设计、MBR 设备调试", "经验": "5年环保工程经验，3个中型项目交付",
                     "能力范围": "工艺方案、现场实施、客户沟通", "擅长领域": "工业废水达标改造",
                     "工作风格": "执行力强、注重现场细节", "适合的职责": "项目实施与交付", "可提升方向": "方案汇报能力"}
    conn.execute(
        "INSERT INTO employee_profiles (user_id, profile_json, raw_text, updated_at) VALUES (?,?,?,?)",
        (2, json.dumps(staff_profile, ensure_ascii=False),
         "我做了5年污水处理工程，熟悉MBR工艺和设备调试，负责过3个中型项目交付。", now))
    # 演示项目与任务
    conn.execute(
        "INSERT INTO projects (company_id, name, description, type, status, ai_reason, created_by, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (1, "园区废水处理试点项目", "为本地工业园区提供废水处理整体方案，先做 2 个试点。",
         "ai_suggested", "active", "示例项目：契合公司定位的试点机会", 1, now))
    tasks = [
        ("试点现场勘查与水质基线数据采集", "完成两家试点企业的水质、水量摸底", "todo", 1),
        ("试点废水处理工艺方案编制", "输出工艺路线与预算方案", "in_progress", 1),
        ("试点设备安装与调试", "按方案完成设备安装调试", "done", 1),
    ]
    for i, (title, desc, status, _) in enumerate(tasks):
        conn.execute(
            "INSERT INTO tasks (project_id, assignee_id, title, description, status, dispatched, created_at) "
            "VALUES (?,?,?,?,?,?,?)", (1, 2, title, desc, status, 1, now))
        if status == "done":
            conn.execute(
                "INSERT INTO reports (task_id, author_id, content_text, attachments_json, hours, "
                "ai_review_json, ai_status, boss_status, boss_comment, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (i + 1, 2, "设备已全部安装完成，出水水质连续 7 天达标，已提交验收资料。",
                 "[]", 12.0, json.dumps({"pass": True, "comment": "示例：报告内容与任务一致，验收资料齐全", "fit": "与其他任务衔接良好"},
                                        ensure_ascii=False),
                 "passed", "approved", "示例：做得不错，通过", now))
    # 演示洞察（示例数据，标注信息源）
    sample_insights = [
        ("market", "环保行业分化：运营型受青睐", "行业整体承压，但运营型、特许经营型公司估值与表现更稳。示例数据。", "high"),
        ("policy", "排污许可收紧窗口期", "排污许可制度趋严带来合规改造需求。示例数据。", "medium"),
    ]
    for cat, title, content, rel in sample_insights:
        conn.execute(
            "INSERT INTO insights (company_id, category, title, content, relevance, source_type, sources, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (1, cat, title, content, rel, "manual",
             json.dumps(["示例数据：安装后生成的真实洞察将标注实际判断依据"], ensure_ascii=False), now))
    # 演示工作日志（供图表展示）
    for i in range(14):
        conn.execute(
            "INSERT INTO work_logs (user_id, task_id, log_date, hours, note, created_at) VALUES (?,?,?,?,?,?)",
            (2, 2, d(-i), round(2 + (i * 7) % 6, 1), "示例工作记录", now))
    # 演示日程
    for off, title, st in ((0, "园区管委会项目对接会", "10:00"), (1, "试点方案内部评审", "14:00")):
        conn.execute(
            "INSERT INTO events (user_id, company_id, title, note, event_date, start_time, end_time, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (1, 1, title, "示例日程", d(off), st, "", now))
    # 欢迎消息
    conn.execute(
        "INSERT INTO notifications (user_id, type, content, link, is_read, created_at) VALUES (?,?,?,?,?,?)",
        (1, "system", "欢迎体验企业 AI 决策助手！已为你准备演示数据，可在登录页用演示账号登录。", "/boss/dashboard", 0, now))


def query(sql, args=()):
    """查询多行，返回 dict 列表"""
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return [dict(r) for r in rows]


def query_one(sql, args=()):
    """查询单行，无结果返回 None"""
    rows = query(sql, args)
    return rows[0] if rows else None


def execute(sql, args=()):
    """写操作，返回 lastrowid；自动提交"""
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    last = cur.lastrowid
    cur.close()
    return last
