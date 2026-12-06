# -*- coding: utf-8 -*-
"""行情数据模块：多数据源容灾（东方财富主源 -> 腾讯 -> 新浪兜底）+ 自研技术指标计算

数据仅供内部分析与展示，来源标注为公开行情数据。
"""
import datetime
import json
import re
import time

import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

MARKET_SUFFIX = {"1": "SH", "0": "SZ", "2": "BJ"}


def _get_json(url, tries=2, timeout=15, encoding=None, headers=None):
    """GET 并解析 JSON，失败自动重试"""
    last_err = None
    for i in range(tries):
        try:
            resp = requests.get(url, headers=headers or HEADERS, timeout=timeout)
            if resp.status_code != 200:
                last_err = "HTTP %s" % resp.status_code
                continue
            if encoding:
                resp.encoding = encoding
            text = resp.text.strip()
            if text.startswith("jQuery") or text.startswith("("):
                m = re.search(r"\((\{.*\})\)$", text, re.S) or re.search(r"(\{.*\})", text, re.S)
                if m:
                    text = m.group(1)
            return json.loads(text)
        except Exception as e:
            last_err = str(e)
            if i < tries - 1:
                time.sleep(1)
    return None


def _get_text(url, tries=2, timeout=10, encoding="gbk", headers=None):
    """GET 返回文本，失败自动重试"""
    for i in range(tries):
        try:
            resp = requests.get(url, headers=headers or HEADERS, timeout=timeout)
            if resp.status_code != 200:
                continue
            if encoding:
                resp.encoding = encoding
            return resp.text
        except Exception:
            if i < tries - 1:
                time.sleep(1)
    return ""


def _sym(secid):
    """'1.600519' -> 'sh600519'"""
    market, code = str(secid).split(".", 1)
    return ("sh" if market == "1" else "sz") + code


# ---------------- 搜索 ----------------

def _market_guesses(code):
    if code[0] in "69":
        return ["1"]                     # 沪市
    if code[0] in "03":
        return ["0"]                     # 深市
    return ["0", "1"]                    # 北交所/其他，逐个验证


def _u(s):
    """解码 JSON 里的 \\uXXXX 转义"""
    try:
        return json.loads('"%s"' % s)
    except Exception:
        return s


def _search_tencent(kw):
    out = []
    text = _get_text("https://smartbox.gtimg.cn/s3/?v=2&q=%s&t=all" % requests.utils.quote(kw),
                     encoding="utf-8")
    m = re.search(r'v_hint="(.*)"', text)
    if not m:
        return out
    for entry in m.group(1).split("^"):
        parts = entry.split("~")
        # 格式：sh~600519~\u8d35\u5dde\u8305\u53f0~gzmt~GP-A
        if len(parts) < 5 or parts[4] != "GP-A":
            continue
        market, code, name = parts[0], parts[1], _u(parts[2])
        if market == "sh":
            secid, mkt = "1." + code, "1"
        elif market == "sz":
            secid, mkt = "0." + code, "0"
        else:
            continue
        out.append({"code": code, "name": name, "secid": secid, "market": mkt, "type": "A股"})
    return out


def _search_sina(kw):
    out = []
    text = _get_text("https://suggest3.sinajs.cn/suggest/type=11,12,15&key=%s"
                     % requests.utils.quote(kw), encoding="gbk")
    m = re.search(r'suggestvalue="(.*)"', text)
    if not m:
        return out
    for entry in m.group(1).split(";"):
        parts = entry.split(",")
        # 格式：贵州茅台,11,600519,sh600519,...
        if len(parts) < 4 or parts[1] != "11":
            continue
        market, code, name = parts[3][:2], parts[3][2:], parts[0]
        if market == "sh":
            secid, mkt = "1." + code, "1"
        elif market == "sz":
            secid, mkt = "0." + code, "0"
        else:
            continue
        out.append({"code": code, "name": name, "secid": secid, "market": mkt, "type": "A股"})
    return out


def search_stock(keyword):
    """按名称/拼音/6位代码搜索 A 股，返回候选列表（失败返回空列表）"""
    kw = (keyword or "").strip()
    if not kw:
        return []
    if re.fullmatch(r"\d{6}", kw):
        for mkt in _market_guesses(kw):
            q = get_quote("%s.%s" % (mkt, kw))
            if q and q.get("名称"):
                return [{"code": kw, "name": q["名称"], "secid": "%s.%s" % (mkt, kw),
                         "market": mkt, "type": "A股"}]
        return []
    out, seen = [], set()
    for cand in _search_tencent(kw) + _search_sina(kw):
        key = cand["secid"]
        if key not in seen:
            seen.add(key)
            out.append(cand)
    return out[:6]


# ---------------- 实时行情（多源容灾） ----------------

def _quote_eastmoney(secid):
    d = _get_json("https://push2.eastmoney.com/api/qt/stock/get?secid=%s&fields="
                  "f43,f44,f45,f46,f47,f48,f57,f58,f59,f60,f116,f117,f162,f167,f168,f169,f170,f171"
                  % secid)
    d = (d or {}).get("data") or {}
    if not d:
        return None
    dec = int(d.get("f59") or 2)

    def p(v):
        return round(v / (10 ** dec), dec) if isinstance(v, (int, float)) else None

    def pct(v):
        return round(v / 100, 2) if isinstance(v, (int, float)) else None

    return {"代码": d.get("f57"), "名称": d.get("f58"), "最新价": p(d.get("f43")),
            "最高": p(d.get("f44")), "最低": p(d.get("f45")), "今开": p(d.get("f46")),
            "昨收": p(d.get("f60")), "成交量(手)": d.get("f47"), "成交额(元)": d.get("f48"),
            "总市值(元)": d.get("f116"), "流通市值(元)": d.get("f117"),
            "市盈率(动)": pct(d.get("f162")), "市净率": pct(d.get("f167")),
            "换手率%": pct(d.get("f168")), "涨跌额": p(d.get("f169")),
            "涨跌幅%": pct(d.get("f170")), "振幅%": pct(d.get("f171"))}


def _quote_tencent(secid):
    sym = _sym(secid)
    text = _get_text("https://qt.gtimg.cn/q=%s" % sym, encoding="gbk")
    m = re.search(r'v_%s="(.*)"' % sym, text)
    if not m:
        return None
    parts = m.group(1).split("~")
    if len(parts) < 47:
        return None

    def f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    def pct(v):
        x = f(v)
        return round(x, 2) if x is not None else None

    price, prev, open_ = f(parts[3]), f(parts[4]), f(parts[5])
    time_str = parts[30]
    data_time = ("%s-%s-%s %s:%s" % (time_str[:4], time_str[4:6], time_str[6:8],
                                     time_str[8:10], time_str[10:12])) if len(time_str) >= 12 else ""
    cap_float = f(parts[45])   # 总市值(亿)
    cap_circ = f(parts[44])    # 流通市值(亿)
    amount_wan = f(parts[37])  # 成交额(万)
    return {"代码": parts[2], "名称": parts[1], "最新价": price, "最高": f(parts[33]),
            "最低": f(parts[34]), "今开": open_, "昨收": prev,
            "成交量(手)": f(parts[6]),
            "成交额(元)": round(amount_wan * 1e4, 2) if amount_wan is not None else None,
            "总市值(元)": round(cap_float * 1e8, 2) if cap_float is not None else None,
            "流通市值(元)": round(cap_circ * 1e8, 2) if cap_circ is not None else None,
            "市盈率(动)": pct(parts[39]), "市净率": pct(parts[46]),
            "换手率%": pct(parts[38]), "涨跌额": f(parts[31]),
            "涨跌幅%": pct(parts[32]), "振幅%": pct(parts[43]), "数据时间": data_time}


def _quote_sina(secid):
    sym = _sym(secid)
    text = _get_text("https://hq.sinajs.cn/list=%s" % sym, encoding="gbk",
                     headers={"User-Agent": HEADERS["User-Agent"],
                              "Referer": "https://finance.sina.com.cn"})
    m = re.search(r'hq_str_%s="(.*)"' % sym, text)
    if not m:
        return None
    parts = m.group(1).split(",")
    if len(parts) < 32 or not parts[0]:
        return None

    def f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    vol_gu = f(parts[8])  # 成交量(股)
    amount = f(parts[9])  # 成交额(元)
    return {"代码": sym[2:], "名称": parts[0], "最新价": f(parts[3]), "最高": f(parts[4]),
            "最低": f(parts[5]), "今开": f(parts[1]), "昨收": f(parts[2]),
            "成交量(手)": round(vol_gu / 100, 0) if vol_gu is not None else None,
            "成交额(元)": amount,
            "市盈率(动)": None, "市净率": None, "换手率%": None,
            "涨跌额": round((f(parts[3]) or 0) - (f(parts[2]) or 0), 3) if f(parts[3]) and f(parts[2]) else None,
            "涨跌幅%": round(((f(parts[3]) or 0) / (f(parts[2]) or 1) - 1) * 100, 2) if f(parts[3]) and f(parts[2]) else None,
            "振幅%": None, "数据时间": "%s %s" % (parts[30], parts[31])}


def get_quote(secid):
    """实时行情快照：东方财富 -> 腾讯 -> 新浪，全部失败返回 None"""
    for fn in (_quote_eastmoney, _quote_tencent, _quote_sina):
        try:
            q = fn(secid)
            if q and q.get("最新价"):
                q["数据时间"] = q.get("数据时间") or datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                return q
        except Exception:
            continue
    return None


# ---------------- 日 K 线（多源容灾） ----------------

def _kline_eastmoney(secid, days):
    end = datetime.date.today().strftime("%Y%m%d")
    beg = (datetime.date.today() - datetime.timedelta(days=int(days * 2.2) + 60)).strftime("%Y%m%d")
    data = _get_json("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=%s&klt=101&fqt=1"
                     "&beg=%s&end=%s&fields1=f1,f2,f3&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
                     % (secid, beg, end))
    d = (data or {}).get("data") or {}
    bars = []
    for line in d.get("klines", []):
        parts = line.split(",")
        if len(parts) < 11:
            continue
        try:
            bars.append({"date": parts[0], "open": float(parts[1]), "close": float(parts[2]),
                         "high": float(parts[3]), "low": float(parts[4]),
                         "volume": float(parts[5]), "amount": float(parts[6]),
                         "amplitude": float(parts[7]), "change_pct": float(parts[8]),
                         "change": float(parts[9]), "turnover": float(parts[10])})
        except ValueError:
            continue
    return bars[-days:] if bars else []


def _kline_tencent(secid, days):
    sym = _sym(secid)
    data = _get_json("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=%s,day,,,%d,qfq"
                     % (sym, days + 10))
    d = (data or {}).get("data") or {}
    node = d.get(sym) or {}
    rows = node.get("qfqday") or node.get("day") or []
    bars = []
    prev_close = None
    for row in rows:
        try:
            o, c, h, l = float(row[1]), float(row[2]), float(row[3]), float(row[4])
            vol = float(row[5]) if len(row) > 5 else 0.0
            pct = round((c / prev_close - 1) * 100, 2) if prev_close else 0.0
            bars.append({"date": row[0], "open": o, "close": c, "high": h, "low": l,
                         "volume": vol, "amount": 0.0, "amplitude": round((h - l) / prev_close * 100, 2) if prev_close else 0.0,
                         "change_pct": pct, "change": round(c - prev_close, 3) if prev_close else 0.0,
                         "turnover": 0.0})
            prev_close = c
        except (ValueError, IndexError):
            continue
    return bars[-days:]


def _kline_sina(secid, days):
    sym = _sym(secid)
    data = _get_json("https://quotes.sina.cn/cn/api/jsonp_v2.php/var/CN_MarketDataService.getKLineData"
                     "?symbol=%s&scale=240&ma=no&datalen=%d" % (sym, days + 10))
    if isinstance(data, str):
        m = re.search(r"\((\[.*\])\)", data, re.S)
        if not m:
            return []
        try:
            data = json.loads(m.group(1))
        except Exception:
            return []
    if not isinstance(data, list):
        return []
    bars = []
    for row in data:
        try:
            bars.append({"date": (row.get("day") or "")[:10],
                         "open": float(row["open"]), "close": float(row["close"]),
                         "high": float(row["high"]), "low": float(row["low"]),
                         "volume": float(row["volume"]), "amount": 0.0,
                         "amplitude": 0.0, "change_pct": 0.0, "change": 0.0, "turnover": 0.0})
        except (TypeError, ValueError, KeyError):
            continue
    return bars[-days:]


def get_kline(secid, days=120):
    """日 K 线（前复权）：东方财富 -> 腾讯 -> 新浪，返回最近 N 个交易日"""
    for fn in (_kline_eastmoney, _kline_tencent, _kline_sina):
        try:
            bars = fn(secid, days)
            if len(bars) >= 20:
                return bars
        except Exception:
            continue
    return []


# ---------------- 财务指标 ----------------

def get_finance(code, market):
    """最新一期主要财务指标（东方财富 F10），失败返回 None"""
    suffix = MARKET_SUFFIX.get(str(market), "SH")
    secucode = "%s.%s" % (code, suffix)
    data = _get_json("https://datacenter.eastmoney.com/securities/api/data/get"
                     "?type=RPT_F10_FINANCE_MAINFINADATA&sty=APP_F10_MAINFINADATA"
                     "&filter=(SECUCODE%%3D%%22%s%%22)&p=1&ps=1&sr=-1&st=REPORT_DATE"
                     % requests.utils.quote(secucode, safe=""))
    rows = ((data or {}).get("result") or {}).get("data") or []
    if not rows:
        return None
    r = rows[0]

    def r2(v):
        return round(v, 2) if isinstance(v, (int, float)) else None

    return {
        "报告期": (r.get("REPORT_DATE") or "")[:10],
        "报告类型": r.get("REPORT_TYPE") or "",
        "营业总收入(亿)": r2(r.get("TOTALOPERATEREVE") / 1e8) if r.get("TOTALOPERATEREVE") else None,
        "归母净利润(亿)": r2(r.get("PARENTNETPROFIT") / 1e8) if r.get("PARENTNETPROFIT") else None,
        "营收同比%": r2(r.get("TOTALOPERATEREVETZ")),
        "净利润同比%": r2(r.get("PARENTNETPROFITTZ")),
        "每股收益": r2(r.get("EPSJB")),
        "每股净资产": r2(r.get("BPS")),
        "加权ROE%": r2(r.get("ROEJQ")),
        "销售毛利率%": r2(r.get("XSMLL")),
        "销售净利率%": r2(r.get("XSJLL")),
        "资产负债率%": r2(r.get("ZCFZL")),
        "流动比率": r2(r.get("LD")),
        "速动比率": r2(r.get("SD")),
        "每股经营现金流": r2(r.get("MGJYXJJE")),
    }


# ---------------- 技术指标计算（确定性算法，不依赖 AI） ----------------

def compute_indicators(bars):
    """基于日 K 线计算常用技术指标，返回 dict"""
    if not bars:
        return {}
    closes = [b["close"] for b in bars]
    n = len(closes)
    last = closes[-1]

    def ma(k):
        return round(sum(closes[-k:]) / k, 2) if n >= k else None

    def ema(vals, k):
        if not vals:
            return []
        kk = 2.0 / (k + 1)
        out = [vals[0]]
        for v in vals[1:]:
            out.append(out[-1] + kk * (v - out[-1]))
        return out

    ema12, ema26 = ema(closes, 12), ema(closes, 26)
    dif = [a - b for a, b in zip(ema12, ema26)]
    dea = ema(dif, 9)
    hist = [2 * (a - b) for a, b in zip(dif, dea)]

    rsi = None
    if n > 15:
        gains, losses = [], []
        for i in range(1, n):
            ch = closes[i] - closes[i - 1]
            gains.append(max(ch, 0.0))
            losses.append(max(-ch, 0.0))
        ag, al = sum(gains[:14]) / 14, sum(losses[:14]) / 14
        for i in range(14, len(gains)):
            ag = (ag * 13 + gains[i]) / 14
            al = (al * 13 + losses[i]) / 14
        rsi = round(100 - 100 / (1 + (ag / al if al else 999.0)), 2)

    boll = None
    if n >= 20:
        mid = sum(closes[-20:]) / 20
        std = (sum((c - mid) ** 2 for c in closes[-20:]) / 20) ** 0.5
        boll = {"mid": round(mid, 2), "up": round(mid + 2 * std, 2),
                "low": round(mid - 2 * std, 2)}

    def chg(k):
        if n <= k or closes[-1 - k] == 0:
            return None
        return round((closes[-1] / closes[-1 - k] - 1) * 100, 2)

    rets = [closes[i] / closes[i - 1] - 1 for i in range(max(1, n - 20), n)]
    vol_annual = None
    if len(rets) > 2:
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / len(rets)
        vol_annual = round((var ** 0.5) * (252 ** 0.5) * 100, 2)

    win = bars[-250:]
    hi52 = max(b["high"] for b in win)
    lo52 = min(b["low"] for b in win)
    vol_today = bars[-1]["volume"]
    vol5 = sum(b["volume"] for b in bars[-5:]) / 5 if n >= 5 else vol_today

    ma5, ma10, ma20, ma60 = ma(5), ma(10), ma(20), ma(60)
    return {
        "最新收盘": last,
        "MA5": ma5, "MA10": ma10, "MA20": ma20, "MA60": ma60,
        "均线多头排列": bool(ma5 and ma10 and ma20 and ma5 > ma10 > ma20),
        "站上MA60": bool(ma60 and last > ma60),
        "MACD_DIF": round(dif[-1], 3), "MACD_DEA": round(dea[-1], 3),
        "MACD_HIST": round(hist[-1], 3),
        "MACD金叉": bool(hist[-1] > 0 > hist[-2]) if len(hist) > 1 else None,
        "RSI14": rsi,
        "RSI状态": "超买" if rsi and rsi > 70 else ("超卖" if rsi and rsi < 30 else "中性"),
        "BOLL上轨": boll["up"] if boll else None,
        "BOLL中轨": boll["mid"] if boll else None,
        "BOLL下轨": boll["low"] if boll else None,
        "近5日涨跌%": chg(5), "近20日涨跌%": chg(20), "近60日涨跌%": chg(60),
        "年化波动率%": vol_annual,
        "52周最高": hi52, "52周最低": lo52,
        "距52周高点回撤%": round((last / hi52 - 1) * 100, 2) if hi52 else None,
        "距52周低点涨幅%": round((last / lo52 - 1) * 100, 2) if lo52 else None,
        "量比": round(vol_today / vol5, 2) if vol5 else None,
        "近5日K线": [{"date": b["date"], "close": b["close"], "change_pct": b["change_pct"]}
                     for b in bars[-5:]],
    }
