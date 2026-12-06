# -*- coding: utf-8 -*-
"""路由汇总注册"""
from .auth_routes import bp as auth_bp
from .boss_routes import bp as boss_bp
from .calendar_routes import bp as calendar_bp
from .chart_routes import bp as chart_bp
from .coop_routes import bp as coop_bp
from .notify_routes import bp as notify_bp
from .setup_routes import bp as setup_bp
from .staff_routes import bp as staff_bp


def register_all(app):
    for bp in (auth_bp, boss_bp, staff_bp, coop_bp, chart_bp, notify_bp, calendar_bp, setup_bp):
        app.register_blueprint(bp)
