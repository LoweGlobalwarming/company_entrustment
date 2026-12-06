# -*- coding: utf-8 -*-
"""SQLite 自动备份：每天一份，保留最近 365 天，启动时立即检查一次"""
import datetime
import glob
import os
import sqlite3
import threading
import time

import config

BACKUP_DIR = os.path.join(config.BASE_DIR, "data", "backups")
KEEP_DAYS = 365


def _backup_filename(day_str):
    return os.path.join(BACKUP_DIR, "app-%s.db" % day_str)


def do_backup():
    """做一份当天备份（当天已存在则跳过），并清理一年前的旧备份。返回备份文件路径或 None"""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    today = datetime.date.today().strftime("%Y-%m-%d")
    dest = _backup_filename(today)
    if not os.path.exists(dest):
        src = sqlite3.connect(config.DB_PATH)
        try:
            dst = sqlite3.connect(dest)
            try:
                src.backup(dst)  # 在线一致性快照，比直接复制文件更安全
            finally:
                dst.close()
        finally:
            src.close()
    # 清理超过一年的旧备份（文件名 app-YYYY-MM-DD.db 按字典序比较）
    cutoff = (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    for path in glob.glob(os.path.join(BACKUP_DIR, "app-*.db")):
        name = os.path.basename(path)[4:-3]
        if name < cutoff:
            try:
                os.remove(path)
            except OSError:
                pass
    return dest if os.path.exists(dest) else None


def last_backup_info():
    """最近一次备份时间与文件，供仪表盘展示"""
    files = glob.glob(os.path.join(BACKUP_DIR, "app-*.db"))
    if not files:
        return None
    latest = max(files, key=os.path.getmtime)
    name = os.path.basename(latest)[4:-3]
    return {"date": name, "file": os.path.basename(latest)}


def _loop():
    """每小时检查一次，跨天即备份（即每天一份）"""
    while True:
        try:
            do_backup()
        except Exception:
            pass
        time.sleep(3600)


def start_backup_thread():
    """启动后台备份线程，并立即做一次当天备份"""
    try:
        do_backup()
    except Exception:
        pass
    t = threading.Thread(target=_loop, daemon=True, name="db-backup")
    t.start()
