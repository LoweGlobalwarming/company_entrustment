# -*- coding: utf-8 -*-
"""启动入口：python run.py 后，老板在电脑浏览器访问，员工手机连同一 WiFi 访问本机 IP:5000"""
import socket

from app import create_app
from app.backup import start_backup_thread

app = create_app()
start_backup_thread()  # 每日自动备份（保留一年），启动时先做当天备份


def get_lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


if __name__ == "__main__":
    lan_ip = get_lan_ip()
    print("=" * 56)
    print("  Enterprise AI Decision Assistant  (v1.0)")
    print("  老板在本机浏览器访问:  http://127.0.0.1:5000")
    print("  员工手机(同一网络)访问: http://%s:5000" % lan_ip)
    print("  注意: 若手机无法访问, 请在 Windows 防火墙放行 5000 端口")
    print("=" * 56)
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
