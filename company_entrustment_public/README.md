# 企业 AI 决策助手（Enterprise AI Decision Assistant）

开源的企业经营决策 Web 程序：市场/政策/舆论洞察、股票专业分析、项目与任务管理、员工协作、合作对接、日历与数据可视化，全程由 AI 深度参与。

- 面向用户：会用手机就会用（移动端优先，全中文界面）
- 运行方式：本机/局域网，双击 `启动程序.bat` 即用
- AI 引擎：DeepSeek（**使用你自己的 API Key**，本程序不含任何密钥）

---

## 快速开始

```bash
# 方式一（推荐，Windows）：双击
启动程序.bat          # 自动检查环境、首次自动装依赖（清华镜像）、自动打开浏览器

# 方式二：命令行
pip install -r requirements.txt
python run.py         # 访问 http://127.0.0.1:5000
```

首次打开会进入 **🔑 设置 AI 密钥** 页面，粘贴你自己的 DeepSeek API Key 即可（获取方式：注册 [platform.deepseek.com](https://platform.deepseek.com) → API Keys → 创建）。

**没有 Key 也能先体验**：设置页可点"先跳过"，登录页提供 👇 一键演示账号：

| 演示账号 | 密码 | 说明 |
|---|---|---|
| 演示老板账号（demoboss） | 123456 | 含演示公司、项目、任务、洞察、日程、图表数据 |
| 演示员工账号（demostaff） | 123456 | 含个人画像、任务、报告、工作统计 |

演示数据在首次启动时自动注入，不想要可在数据库中自行删除。

## 🔒 API Key 安全性说明

- **只存在你自己的电脑**：Key 仅保存为本机文件 `data/secret.json`，已被 `.gitignore` 排除，**绝不会上传 GitHub 或任何地方**
- **只发给 DeepSeek 官方**：程序只在调用 AI 时通过 HTTPS 加密连接把 Key 直接发送给 `api.deepseek.com`，不经过任何第三方服务器
- **代码开源可审查**：全部代码公开，可自行搜索验证 Key 的处理逻辑
- **随时可清除**：设置页提供"清除已保存的 Key"按钮
- **建议**：在 DeepSeek 平台设置每月消费限额；Key 泄露时在平台删除重建即可

## 功能总览

### 老板端
- **首页仪表盘**：待审报告/待处理合作/项目任务统计/今日日程/最近备份；邀请码一键复制
- **公司画像**：填写或上传文件，AI 解析公司定位、愿景、架构与成就
- **AI 洞察**：市场/政策/舆论三类洞察（24h 缓存），每条附 📚 判断信息源
- **股票专业分析**：真实行情（东方财富/腾讯/新浪多源容灾）+ 程序精确计算技术指标（MA/MACD/RSI/BOLL）→ 研究员研报 → 首席教授级研判（评级/目标价/评分/风险）；方法论**每周自动迭代**
- **同业股票分析**：AI 按公司定位主动检索同类上市公司股票做群像分析，并自动纳入个股研判横向参考
- **项目管理**：AI 推荐项目（附依据）、老板自提项目须过 5 轮 AI 问询、AI 按员工能力+负载+日程智能分工（可调整后下发）
- **报告终审**：员工报告先经 AI 初评（含横向对接度），老板一键终审
- **合作对接**：外部企业免登录填表 + 同系统 token 自动对接（`POST /api/coop/hook`）
- **数据图表**：项目进度、员工横向对比、日/周/月/年工作量、热点图（ECharts 本地内置）
- **日历**：周/月/年三视图、滚筒日期快速跳转、日程增删改（作为 AI 分析的时间要素）
- **消息中心**：任务下发、报告待审、合作请求自动提醒（铃铛角标 + 轮询 + 可选桌面通知）
- **数据备份**：每天自动备份数据库保留一年

### 员工端
- 个人画像（AI 形象分析）、任务接收与多格式报告提交、AI 初评意见、老板终审结果、工作统计图表、个人日历

### 公共页面
- 登录/老板注册/员工邀请码加入、外部合作填表 `/coop/form/<company_id>`、对接 API `/api/coop/hook`

> 免责声明：所有 AI 分析（含股票）仅供决策参考，不构成投资建议。

## 技术架构（给开发者/Agent 看）

- **技术栈**：Python 3.8+ · Flask 3.x · SQLite（WAL）· 原生 HTML/CSS/JS · ECharts 5（本地内置）· DeepSeek API
- **目录**：`app/`（工厂/数据库/AI/行情/备份/消息/路由蓝图）、`templates/`、`static/`、`data/`（运行时生成，已 gitignore）
- **数据表（16 张）**：users / companies / employee_profiles / insights / projects / tasks / reports / inquiry_sessions / inquiry_messages / coop_requests / ai_memories / work_logs / notifications / stock_analyses / ai_strategy / peer_analyses / events
- **关键约定**：
  1. AI 调用全部同步且必须降级（失败返回 None → 标记 unavailable 或转人工，绝不阻塞主流程）
  2. JSON API 统一 `{"ok", "message", "data"}`（utils.api_ok/api_err）
  3. 权限装饰器 `@login_required` / `@boss_required` / `@staff_required`
  4. 行情必须走 `marketdata` 多源链（东财接口会限流且返回结构会变；搜索用腾讯/新浪）
  5. 未设置 API Key 时 `before_request` 引导至 `/setup`
  6. 改模板需重启（debug=False 时 Jinja 缓存模板）

## 许可证与说明

- 本项目为面向用户的开源版本，作者本地另有一份持续迭代的开发版；开源版以稳定可用为先
- 数据与备份：`data/app.db`，自动备份在 `data/backups/`（每天一份，保留一年）
