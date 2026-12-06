# -*- coding: utf-8 -*-
"""DeepSeek AI 封装：全部分析 prompt、JSON 容错解析、失败降级、人格记忆

约定：所有函数失败（网络/超时/解析失败）返回 None，由上层降级处理，绝不抛异常卡死主流程。
"""
import datetime
import json
import re

import requests

import config
from . import db, utils

# 默认人格：成熟现代企业家特质的决策分析师（对应需求⑧）
PERSONA = (
    "你是一位「企业决策分析师」，具备成熟现代企业家的特质：冷静、务实、洞察深刻，"
    "对市场、政策、舆论走向有独到判断，敢于质疑假设、直面风险。"
    "你的表达风格：先给出明确结论，再给出精炼理由，语言简洁有力，不堆砌空话套话。"
    "分析任何问题时，都综合「公司特点、老板要求、员工特点」三方面。始终用中文。"
)

JSON_HINT = "\n\n【重要】你的输出必须是合法 JSON（不要用 markdown 代码块包裹），不要输出任何其他文字。"


# ================= 底层调用 =================

def _build_system(user, json_mode=False):
    system = PERSONA
    if user:
        mem = get_memory(user["id"])
        if mem and mem.get("interaction_summary"):
            summary = str(mem["interaction_summary"])[-2000:]
            system += ("\n\n你与这位用户的长期互动记忆（据此理解其见识、行为特征与性格，随互动不断更新）：\n"
                       + summary)
    if json_mode:
        system += JSON_HINT
    return system


def chat(messages, user=None, json_mode=False):
    """调用 DeepSeek chat completions，返回文本或 None"""
    try:
        payload = {
            "model": config.AI_MODEL,
            "messages": [{"role": "system", "content": _build_system(user, json_mode)}] + messages,
            "temperature": 0.6,
            "max_tokens": config.AI_MAX_TOKENS,
        }
        resp = requests.post(
            config.DEEPSEEK_BASE_URL.rstrip("/") + "/chat/completions",
            headers={"Authorization": "Bearer " + config.DEEPSEEK_API_KEY,
                     "Content-Type": "application/json"},
            json=payload,
            timeout=config.AI_TIMEOUT,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return None


def chat_json(messages, user=None):
    """调用并要求返回 JSON；解析失败返回 None"""
    text = chat(messages, user=user, json_mode=True)
    if not text:
        return None
    return parse_json(text)


def parse_json(text):
    """容错解析：去围栏 -> 取首尾大括号 -> json.loads"""
    if not text:
        return None
    text = re.sub(r"```(?:json)?", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except Exception:
        return None


# ================= 人格记忆（需求⑧） =================

def get_memory(user_id):
    return db.query_one("SELECT * FROM ai_memories WHERE user_id=?", (user_id,))


def update_memory(user_id, company_id, summary):
    """追加交互摘要（轮转压缩，保留最近 4000 字），并更新基础画像统计"""
    mem = get_memory(user_id)
    now = utils.now_str()
    if mem:
        merged = (mem["interaction_summary"] + "\n- " + summary)[-4000:]
        traits = utils.parse_json_field(mem["traits_json"])
        traits["interaction_count"] = int(traits.get("interaction_count", 0)) + 1
        traits["last_active"] = now
        db.execute(
            "UPDATE ai_memories SET interaction_summary=?, traits_json=?, updated_at=? WHERE user_id=?",
            (merged, utils.to_json_text(traits), now, user_id))
    else:
        traits = {"interaction_count": 1, "last_active": now}
        db.execute(
            "INSERT INTO ai_memories (user_id, company_id, interaction_summary, traits_json, updated_at) "
            "VALUES (?,?,?,?,?)",
            (user_id, company_id, summary, utils.to_json_text(traits), now))


# ================= 上下文加载 =================

def company_context(company_id):
    """公司画像摘要 + 成就摘要 + 全体成员画像 + 进行中项目，供各 prompt 复用"""
    comp = db.query_one("SELECT * FROM companies WHERE id=?", (company_id,))
    if not comp:
        return ""
    parts = ["【公司名称】" + comp["name"]]
    profile = utils.parse_json_field(comp["profile_json"])
    if profile:
        parts.append("【公司画像(AI解析)】" + json.dumps(profile, ensure_ascii=False)[:2000])
    if comp["raw_profile_text"]:
        parts.append("【老板填写原文】" + comp["raw_profile_text"][:1500])
    ach = utils.parse_json_field(comp["achievements_json"])
    if ach:
        parts.append("【已做项目与成就】" + json.dumps(ach, ensure_ascii=False)[:1500])
    staff = db.query(
        "SELECT u.id, u.display_name, p.profile_json FROM users u "
        "LEFT JOIN employee_profiles p ON p.user_id=u.id "
        "WHERE u.company_id=? AND u.role='staff'", (company_id,))
    if staff:
        staff_lines = []
        for s in staff:
            load = db.query_one(
                "SELECT COUNT(*) c FROM tasks WHERE assignee_id=? AND status NOT IN ('done','rejected')",
                (s["id"],))
            ev_count = db.query_one(
                "SELECT COUNT(*) c FROM events WHERE user_id=? AND event_date>=?",
                (s["id"], utils.today_str()))
            staff_lines.append(
                "员工#%s %s：%s；当前未完成任务数=%s；未来日程数=%s" % (
                    s["id"], s["display_name"] or s["id"],
                    (s["profile_json"] or "（未填写画像）")[:600], load["c"], ev_count["c"]))
        parts.append("【员工与分工情况】\n" + "\n".join(staff_lines))
    # 老板日程（时间安排是分析建议的重要约束）
    boss = db.query_one("SELECT id, display_name FROM users WHERE company_id=? AND role='boss'",
                        (company_id,))
    if boss:
        evs = db.query(
            "SELECT * FROM events WHERE user_id=? AND event_date>=? ORDER BY event_date, start_time LIMIT 8",
            (boss["id"], utils.today_str()))
        if evs:
            ev_lines = ["- %s %s %s%s" % (e["event_date"], e["start_time"] or "全天", e["title"],
                                         ("（" + e["note"] + "）") if e["note"] else "") for e in evs]
            parts.append("【老板未来日程安排（考虑时间可行性）】\n" + "\n".join(ev_lines))
    projs = db.query("SELECT * FROM projects WHERE company_id=? AND status IN ('planning','active')",
                     (company_id,))
    if projs:
        parts.append("【进行中项目】" + "；".join(p["name"] for p in projs))
    return "\n\n".join(parts)


# ================= 股票专业分析（研究员 -> 首席研判 -> 每周迭代） =================

DEFAULT_STOCK_METHODOLOGY = (
    "【股票分析方法论 v1】\n"
    "1. 基本面：盈利质量（ROE、毛利率、净利率、经营现金流）、成长性（营收/净利同比）、"
    "财务安全（资产负债率、流动/速动比率）。\n"
    "2. 估值：PE/PB 与历史区间、盈利增速匹配度（PEG 思路）、市值规模。\n"
    "3. 技术面：均线多空结构（MA5/10/20/60）、MACD 动能与金叉死叉、RSI 超买超卖、"
    "BOLL 位置、量价配合（量比/换手）。\n"
    "4. 资金与情绪：量比、换手率、振幅、52 周位置（距高点回撤/距低点涨幅）、近 5/20/60 日动量。\n"
    "5. 风险：行业政策、竞争格局、估值杀、流动性风险、财务风险。\n"
    "评级标准：强烈买入=多维度共振向上且估值合理；买入=主要维度向好；持有=多空均衡；"
    "减持/卖出=主要维度恶化或估值显著高估。\n"
    "纪律：每个结论必须有数据支撑；数据不足时明确写『数据不足』，不得编造数字；"
    "严格区分事实与观点；必须给出风险提示；分析仅供参考，不构成投资建议。"
)


def get_stock_strategy():
    """读取当前股票分析方法论（无则创建 v1），返回 dict"""
    row = db.query_one("SELECT * FROM ai_strategy WHERE kind='stock'")
    if not row:
        now = utils.now_str()
        db.execute(
            "INSERT INTO ai_strategy (kind, version, methodology, lessons, updated_at) "
            "VALUES ('stock', 1, ?, '', ?)",
            (DEFAULT_STOCK_METHODOLOGY, now))
        row = db.query_one("SELECT * FROM ai_strategy WHERE kind='stock'")
    return row


def stock_strategy_stale(strategy):
    """方法论超过 7 天未迭代则视为过期"""
    if not strategy or not strategy.get("updated_at"):
        return True
    try:
        updated = datetime.datetime.strptime(strategy["updated_at"], "%Y-%m-%d %H:%M:%S")
        return (datetime.datetime.now() - updated).days >= 7
    except Exception:
        return True


def analyze_stock_stage1(snapshot, user):
    """阶段1：资深研究员基于真实数据做分维度研报，失败返回 None"""
    quote = snapshot.get("quote") or {}
    finance = snapshot.get("finance") or {}
    ind = snapshot.get("indicators") or {}
    prompt = (
        "你是资深卖方研究员，请基于以下【真实数据】对该股票做分维度研究分析。\n\n"
        "股票：%s(%s)，行情时间：%s\n"
        "实时行情：%s\n"
        "最新财报：%s\n"
        "技术指标（已由程序精确计算）：%s\n\n"
        "输出 JSON：{\n"
        "  \"基本面分析\": \"盈利质量/成长性/财务安全，引用具体数字（2~4 句）\",\n"
        "  \"估值分析\": \"PE/PB 水平与盈利增速匹配度，给出合理估值区间（2~4 句）\",\n"
        "  \"技术面分析\": \"均线结构/MACD/RSI/BOLL/量价，给出明确多空结论（2~4 句）\",\n"
        "  \"资金与情绪\": \"量比/换手/动量/52周位置，判断资金态度（2~3 句）\",\n"
        "  \"关键风险\": [\"风险1\", \"风险2\"]\n"
        "}\n"
        "纪律：只使用上面给出的数据，不得编造任何数字或消息；数据缺失处写『数据不足』。"
    ) % (snapshot["stock"]["name"], snapshot["stock"]["code"], quote.get("数据时间", ""),
         json.dumps(quote, ensure_ascii=False), json.dumps(finance, ensure_ascii=False),
         json.dumps(ind, ensure_ascii=False))
    return chat_json([{"role": "user", "content": prompt}], user=user)


def analyze_stock_stage2(snapshot, research, strategy, user, peer_context=None):
    """阶段2：首席投资官/金融学教授综合研判，输出最终评级报告，失败返回 None"""
    quote = snapshot.get("quote") or {}
    peer_block = ""
    if peer_context:
        peer_block = ("\n\n【本公司同业上市公司参考（供横向对比，先看同业再看个股）】\n"
                      + str(peer_context)[:2500] + "\n")
    prompt = (
        "你是一位兼具金融学教授与首席投资官水准的决策者。请基于研究员研报与真实数据，"
        "给出教授级的最终研判。\n\n"
        "你的分析方法论（随每周复盘迭代更新）：\n%s\n\n"
        "股票：%s(%s)，最新价：%s，数据时间：%s\n"
        "研究员研报：\n%s\n"
        "补充数据快照（技术指标）：%s%s\n\n"
        "输出 JSON：{\n"
        "  \"评级\": \"强烈买入|买入|持有|减持|卖出 之一\",\n"
        "  \"评级说明\": \"一句话总结评级依据\",\n"
        "  \"目标价区间\": \"如 1500-1650 元，必须基于估值逻辑推算，无依据则写『数据不足』\",\n"
        "  \"核心理由\": [\"理由1（带数据）\", \"理由2\", \"理由3\"],\n"
        "  \"评分\": {\"基本面\": 0-10整数, \"技术面\": 0-10整数, \"资金面\": 0-10整数, \"情绪面\": 0-10整数, \"估值\": 0-10整数},\n"
        "  \"风险提示\": [\"风险1\", \"风险2\", \"风险3\"],\n"
        "  \"关键假设\": \"本结论成立的前提假设（1~2 句）\",\n"
        "  \"操作建议\": \"具体、可执行的操作思路（含仓位思路与再评估条件，2~4 句）\"\n"
        "}\n"
        "纪律：结论必须先于理由；每个观点有数据支撑；观点与事实分开；宁可保守不可激进；"
        "不构成投资建议。"
    ) % (strategy["methodology"], snapshot["stock"]["name"], snapshot["stock"]["code"],
         quote.get("最新价", ""), quote.get("数据时间", ""),
         json.dumps(research, ensure_ascii=False) if research else "（研报缺失，请直接基于数据研判）",
         json.dumps(snapshot.get("indicators") or {}, ensure_ascii=False), peer_block)
    return chat_json([{"role": "user", "content": prompt}], user=user)


def analyze_stock(snapshot, strategy, user, peer_context=None):
    """股票分析流水线：返回 (研报 dict 或 None, 最终报告 dict 或 None)"""
    research = analyze_stock_stage1(snapshot, user)
    final = analyze_stock_stage2(snapshot, research, strategy, user, peer_context=peer_context)
    return research, final


# ================= 同业公司股票检索（主动横向参考） =================

def suggest_peer_stocks(industry_desc, user):
    """基于本公司定位/行业，AI 推荐可比的 A 股上市公司候选，返回列表或 None"""
    prompt = (
        "我们公司的情况：\n%s\n\n"
        "请找出与该公司定位、业务最接近的 4~6 家 A 股上市公司（直接同业优先，其次上下游），"
        "作为股票分析的横向参考样本。\n"
        "输出 JSON：{\"stocks\": [{\"code\": \"6位代码\", \"name\": \"公司名\", "
        "\"reason\": \"为何入选（与本公司哪块业务相似）\"}]}\n"
        "要求：必须是真实存在、正常交易的 A 股上市公司；6 位代码必须准确无误；优先行业龙头。"
    ) % str(industry_desc)[:1500]
    data = chat_json([{"role": "user", "content": prompt}], user=user)
    if not data:
        return None
    return data.get("stocks", [])


def analyze_peer_group(industry_desc, peers, user):
    """同业群像分析：输入各同业真实行情快照，输出行业研究员级报告，失败返回 None"""
    items_text = "\n".join(
        "- %s(%s)：入选理由「%s」；现价 %s，涨跌 %s%%，PE %s，PB %s，换手 %s%%，"
        "近20日 %s%%，RSI %s，量比 %s，52周距高点 %s%%" % (
            p["name"], p["code"], p.get("reason", ""),
            (p["quote"] or {}).get("最新价"), (p["quote"] or {}).get("涨跌幅%"),
            (p["quote"] or {}).get("市盈率(动)"), (p["quote"] or {}).get("市净率"),
            (p["quote"] or {}).get("换手率%"),
            (p.get("indicators") or {}).get("近20日涨跌%"),
            (p.get("indicators") or {}).get("RSI14"),
            (p.get("indicators") or {}).get("量比"),
            (p.get("indicators") or {}).get("距52周高点回撤%"))
        for p in peers)
    prompt = (
        "你是资深行业研究员。我们公司情况：\n%s\n\n"
        "以下是与我们定位相似的同业 A 股上市公司真实行情快照（数据时间：%s）：\n%s\n\n"
        "输出 JSON：{\n"
        "  \"行业态势\": \"同业整体处于什么状态（景气/分化/承压），3~5 句\",\n"
        "  \"估值对比\": \"各公司估值横向比较，谁贵谁便宜，与成长性是否匹配（3~5 句）\",\n"
        "  \"市场表现\": \"同业技术面与资金面群像（3~4 句）\",\n"
        "  \"对本公司的启示\": [\"启示1\", \"启示2\", \"启示3\"],\n"
        "  \"风险提示\": [\"行业风险1\", \"行业风险2\"]\n"
        "}\n"
        "纪律：只使用上面给出的数据与你的行业常识，不得编造具体数字或新闻；"
        "观点与事实分开；启示要落到我们公司的业务与融资决策上。"
    ) % (str(industry_desc)[:800], utils.now_str()[:16], items_text)
    return chat_json([{"role": "user", "content": prompt}], user=user)


def iterate_stock_strategy(review_items, old_methodology, user):
    """每周模型迭代：复盘历史预测 vs 实际走势，输出更新后的方法论，失败返回 None"""
    items_text = "\n".join(
        "- %s：%s 评级「%s」@%s，最新价 %s，期间涨跌 %s%%；当时结论：%s" % (
            it.get("股票"), it.get("分析时间"), it.get("当时评级"),
            it.get("当时价格"), it.get("最新价"),
            it.get("期间涨跌幅%") if it.get("期间涨跌幅%") is not None else "未知",
            it.get("当时核心结论"))
        for it in review_items)
    prompt = (
        "你是量化策略研究员，负责每周复盘迭代股票分析方法论。以下是过去一周 AI 的股票分析记录"
        "与市场实际走势对比：\n\n%s\n\n"
        "当前方法论：\n%s\n\n"
        "请复盘：哪些判断对了、哪些错了、错因是什么（过度乐观？忽视趋势？估值锚定错误？），"
        "并输出迭代后的新方法论。\n"
        "输出 JSON：{\n"
        "  \"复盘总结\": \"一句话总结本周表现\",\n"
        "  \"教训\": [\"教训1\", \"教训2\"],\n"
        "  \"改进点\": \"具体改进措施（2~4 句）\",\n"
        "  \"methodology\": \"迭代后的完整分析方法论（保留原方法论有效部分，融入新纪律，600 字内）\"\n"
        "}"
    ) % (items_text, old_methodology or DEFAULT_STOCK_METHODOLOGY)
    return chat_json([{"role": "user", "content": prompt}], user=user)


# ================= 业务分析函数 =================

def parse_company_profile(raw_text, user):
    """公司画像解析：返回 (profile_dict, achievements_dict)，失败返回 (None, None)"""
    prompt = (
        "请根据以下老板提供的公司信息，做两部分结构化分析。\n\n"
        "公司信息：\n" + (raw_text or "（老板未填写）") + "\n\n"
        "输出 JSON：{\n"
        "  \"profile\": {\"定位\": \"一句话定位\", \"行业\": \"\", \"规模\": \"\", \"组织架构\": \"\", "
        "\"核心优势\": \"\", \"主要挑战\": \"\", \"竞品情况\": \"\", \"建议调研方向\": [\"\", \"\"]},\n"
        "  \"achievements\": [{\"名称\": \"项目/成就名\", \"说明\": \"做了什么、取得什么成果\"}]\n"
        "}\n"
        "若信息不足，字段填\"待老板补充\"，不要编造。"
    )
    data = chat_json([{"role": "user", "content": prompt}], user=user)
    if not data:
        return None, None
    return data.get("profile"), data.get("achievements", [])


def analyze_staff_profile(raw_text, company_id, user):
    """员工画像分析：返回画像 dict 或 None"""
    prompt = (
        "请根据该员工的自我介绍与历史项目，形成一份员工画像分析。\n\n"
        "公司背景：\n" + company_context(company_id)[:1500] + "\n\n"
        "员工自我介绍/历史项目：\n" + (raw_text or "（员工未填写）") + "\n\n"
        "输出 JSON：{\"技能\": \"\", \"经验\": \"\", \"能力范围\": \"\", \"擅长领域\": \"\", "
        "\"工作风格\": \"\", \"适合的职责\": \"\", \"可提升方向\": \"\"}\n"
        "若信息不足，字段填\"待补充\"，不要编造。"
    )
    return chat_json([{"role": "user", "content": prompt}], user=user)


def generate_insight(company_id, category, user):
    """生成一条市场/政策/舆论洞察，返回 dict 或 None"""
    names = {"market": "市场", "policy": "政策", "public_opinion": "舆论"}
    cat_name = names.get(category, category)
    history = db.query(
        "SELECT title, content FROM insights WHERE company_id=? AND category=? "
        "ORDER BY id DESC LIMIT 3", (company_id, category))
    history_text = "\n".join("- " + h["title"] + "：" + h["content"][:200] for h in history) or "（暂无历史洞察）"
    prompt = (
        "请针对下面这家公司，生成一条关于【%s】的最新洞察，帮助老板把握市场走向。\n\n"
        "公司背景：\n%s\n\n"
        "该分类下近期已有洞察（请增量思考，避免重复）：\n%s\n\n"
        "输出 JSON：{\"title\": \"洞察标题（一句话）\", \"content\": \"洞察正文：要点、对公司的具体影响、建议行动\", "
        "\"relevance\": \"high|medium|low\", "
        "\"sources\": [\"判断依据1\", \"判断依据2\"]}\n"
        "sources 要求：诚实列出你做出该判断所依据的信息来源，"
        "例如『AI 内置知识库（截至训练日期，未经实时联网）』『公司画像』『近期历史洞察』『公开行业常识』等；"
        "不得虚构具体的新闻标题、日期或数据出处。"
        "要求：观点鲜明、可落地；结合当前日期(%s)的宏观环境；正文 150~300 字。"
    ) % (cat_name, company_context(company_id)[:2000], history_text, utils.today_str())
    data = chat_json([{"role": "user", "content": prompt}], user=user)
    if not data:
        return None
    return {"title": data.get("title", cat_name + "洞察"),
            "content": data.get("content", ""),
            "relevance": data.get("relevance", "medium"),
            "sources": data.get("sources", [])}


def suggest_projects(company_id, user):
    """AI 推荐值得做的新项目：返回 [{name, description, reason}] 或 None"""
    insights = db.query(
        "SELECT category, title, content FROM insights WHERE company_id=? ORDER BY id DESC LIMIT 6",
        (company_id,))
    ins_text = "\n".join("[%s] %s：%s" % (i["category"], i["title"], i["content"][:150])
                         for i in insights) or "（暂无洞察，请先到洞察页生成）"
    prompt = (
        "请基于公司背景与最新洞察，为公司选出 3 个当前最值得做的新项目，并说明理由。\n\n"
        "公司背景：\n%s\n\n"
        "最新洞察：\n%s\n\n"
        "输出 JSON：{\"suggestions\": [{\"name\": \"项目名\", \"description\": \"做什么（2~3 句）\", "
        "\"reason\": \"为什么值得做（结合洞察与公司优势）\", "
        "\"依据\": [\"本推荐所依据的信息源/洞察条目\"]}]}\n"
        "依据要求：诚实列出支撑该推荐的判断依据（引用上面洞察的标题、公司画像要点等），不得虚构外部新闻。"
        "要求：项目切合公司定位与能力，优先级从高到低排列。"
    ) % (company_context(company_id)[:2000], ins_text)
    data = chat_json([{"role": "user", "content": prompt}], user=user)
    if not data:
        return None
    return data.get("suggestions", [])


def inquiry_next_question(session, history_text, user):
    """5 轮问询：生成下一轮问题，返回字符串或 None"""
    round_no = int(session["round"]) + 1
    prompt = (
        "老板提出了一个想做的项目：「%s」。你正在进行立项前的深度问询（共 5 轮，这是第 %d 轮），"
        "目的是帮老板想清楚这件事是否真的值得做、怎么做。\n\n"
        "此前的问答：\n%s\n\n"
        "请提出第 %d 轮问题。要求：一次只问一个问题，直击要害（如需求真实性、市场空间、投入产出、"
        "竞争壁垒、公司匹配度、风险），结合公司背景与员工能力，不要重复已问过的点。只输出问题本身，不要其他文字。"
    ) % (session["topic"], round_no, history_text or "（第一轮）", round_no)
    return chat([{"role": "user", "content": prompt}], user=user)


INQUIRY_FALLBACK_QUESTIONS = [
    "请说说这个想法要解决谁的什么问题？为什么是现在做？",
    "你估计这件事的市场空间有多大？依据是什么？",
    "做这件事需要投入什么资源（钱、人、时间）？我们公司现在具备哪些？",
    "如果做，最大的风险是什么？你打算怎么应对？",
    "和现有业务、现有员工能力相比，这件事的匹配度如何？",
]


def inquiry_conclusion(session, history_text, user):
    """问询结束：汇总生成项目方案 JSON 或 None"""
    prompt = (
        "经过多轮问询，请把老板想做的项目「%s」整理成一份立项结论。\n\n"
        "全部问答记录：\n%s\n\n"
        "输出 JSON：{\"项目名\": \"\", \"项目描述\": \"做什么、解决什么问题（3~5 句）\", "
        "\"目标\": \"\", \"范围\": \"\", \"可行性\": \"高|中|低 + 理由\", "
        "\"主要风险\": \"\", \"建议\": \"落地建议，含第一步行动\"}\n"
        "要求：客观冷静，该泼冷水就泼冷水，结论明确。"
    ) % (session["topic"], history_text)
    return chat_json([{"role": "user", "content": prompt}], user=user)


def decompose_project(project, staff_list, user):
    """AI 分工拆解：staff_list=[{id,name,profile}], 返回 [{assignee_user_id,title,description,reason}] 或 None"""
    staff_text = "\n".join(
        "员工#%s %s：%s" % (s["id"], s["name"], (s.get("profile") or "（未填写画像）")[:400])
        for s in staff_list) or "（暂无员工，请先让员工加入并填写画像）"
    prompt = (
        "请把下面这个项目拆解成具体任务，并分派到最合适的员工头上。\n\n"
        "项目：\n名称：%s\n描述：%s\n老板补充：%s\n\n"
        "员工情况（画像与负载）：\n%s\n\n"
        "输出 JSON：{\"tasks\": [{\"assignee_user_id\": 员工id数字, \"title\": \"任务名\", "
        "\"description\": \"任务说明与交付要求（2~3 句）\", \"reason\": \"为什么分给该员工\"}]}\n"
        "要求：任务颗粒度适中（3~8 个）；每个任务只派一人；只能从上面列出的员工 id 中选择；"
        "综合考虑员工能力范围与当前负载，负载高的少派；若没有员工，返回空数组。"
    ) % (project["name"], project["description"], project["boss_note"] or "无", staff_text)
    data = chat_json([{"role": "user", "content": prompt}], user=user)
    if not data:
        return None
    return data.get("tasks", [])


def review_report(task, project, report, siblings, staff_profile, user):
    """报告 AI 初评：返回 {pass, comment, fit} 或 None"""
    siblings_text = "\n".join(
        "同项目任务「%s」（负责人#%s）状态=%s" % (s["title"], s["assignee_id"], s["status"])
        for s in siblings) or "（该项目暂无其他任务）"
    prompt = (
        "请审查员工提交的工作报告，并评价其与其他分工的对接度、契合度。\n\n"
        "项目：%s\n任务：%s\n任务说明：%s\n老板补充要求：%s\n"
        "员工画像：%s\n\n"
        "员工报告正文：\n%s\n\n"
        "同项目其他任务进展（用于横向对接度评价）：\n%s\n\n"
        "输出 JSON：{\"pass\": true或false, \"comment\": \"评价意见（先结论后理由，3~5 句）\", "
        "\"fit\": \"与其他分工的对接度契合度评价（2~3 句）\"}\n"
        "通过标准：报告内容能证明任务目标已达成、可交付。若信息不足或明显未完成，pass=false 并指出差距。"
    ) % (project["name"], task["title"], task["description"], task["boss_note"] or "无",
         (staff_profile or "（未填写画像）")[:800], (report["content_text"] or "（无正文）")[:3000],
         siblings_text)
    data = chat_json([{"role": "user", "content": prompt}], user=user)
    if not data:
        return None
    return {"pass": bool(data.get("pass")), "comment": data.get("comment", ""),
            "fit": data.get("fit", "")}


def analyze_coop_request(req, company_id, user):
    """合作请求 AI 汇报：返回分析文本或 None"""
    prompt = (
        "有一家企业向公司发来合作请求，请向老板做一份简明汇报分析。\n\n"
        "我方公司背景：\n%s\n\n"
        "合作请求：\n对方企业：%s\n联系方式：%s\n合作诉求：\n%s\n\n"
        "输出 JSON：{\"对方背景判断\": \"\", \"合作价值\": \"\", \"潜在风险\": \"\", "
        "\"建议\": \"接洽/婉拒/进一步了解 + 理由\"}\n要求：客观、务实。"
    ) % (company_context(company_id)[:1500], req["from_name"], req["contact"] or "未留",
         req["content"][:1500])
    data = chat_json([{"role": "user", "content": prompt}], user=user)
    if not data:
        return None
    return json.dumps(data, ensure_ascii=False, indent=1)
