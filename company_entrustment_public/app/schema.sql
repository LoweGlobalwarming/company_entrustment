-- 企业 AI 决策助手 数据库结构（SQLite，幂等建表）

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'staff',          -- boss | staff
  display_name TEXT NOT NULL DEFAULT '',
  company_id INTEGER,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS companies (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  owner_id INTEGER NOT NULL,
  invite_code TEXT UNIQUE NOT NULL,
  api_token TEXT UNIQUE NOT NULL,
  profile_json TEXT DEFAULT '',                 -- AI 解析后的公司画像
  achievements_json TEXT DEFAULT '',            -- 已做项目/成就
  raw_profile_text TEXT DEFAULT '',             -- 老板手动填写原文
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS employee_profiles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER UNIQUE NOT NULL,
  profile_json TEXT DEFAULT '',                 -- AI 解析的员工画像
  raw_text TEXT DEFAULT '',
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS insights (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  category TEXT NOT NULL,                       -- market | policy | public_opinion
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  relevance TEXT DEFAULT 'medium',              -- high | medium | low
  source_type TEXT DEFAULT 'manual',            -- manual | scheduled
  sources TEXT DEFAULT '',                      -- 判断信息源说明（JSON 数组文本）
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  description TEXT DEFAULT '',
  type TEXT DEFAULT 'boss_proposed',            -- ai_suggested | boss_proposed | coop
  status TEXT DEFAULT 'planning',               -- planning | active | done | archived
  ai_reason TEXT DEFAULT '',                    -- AI 推荐原因 / 问询结论
  boss_note TEXT DEFAULT '',                    -- 老板对项目的补充要求
  coop_request_id INTEGER,
  created_by INTEGER,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL,
  assignee_id INTEGER,                          -- 负责员工 users.id
  title TEXT NOT NULL,
  description TEXT DEFAULT '',
  boss_note TEXT DEFAULT '',                    -- 老板补充说明
  ai_assign_reason TEXT DEFAULT '',             -- AI 分配该员工的原因
  status TEXT DEFAULT 'todo',                   -- todo | in_progress | submitted | reviewing | done | rejected
  dispatched INTEGER DEFAULT 0,                 -- 0=草稿待老板确认 1=已下发员工
  deadline TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER NOT NULL,
  author_id INTEGER NOT NULL,
  content_text TEXT DEFAULT '',
  attachments_json TEXT DEFAULT '[]',
  hours REAL DEFAULT 0,
  ai_review_json TEXT DEFAULT '',               -- AI 初评结果
  ai_status TEXT DEFAULT 'pending',             -- pending | passed | failed | unavailable
  boss_status TEXT DEFAULT 'pending',           -- pending | approved | rejected
  boss_comment TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inquiry_sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  initiator_id INTEGER NOT NULL,
  topic TEXT NOT NULL,
  round INTEGER DEFAULT 0,                      -- 已完成问答轮数 0~5
  status TEXT DEFAULT 'active',                 -- active | done | abandoned
  conclusion_json TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inquiry_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL,
  round INTEGER DEFAULT 0,
  role TEXT NOT NULL,                           -- boss | ai
  content TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS coop_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,                  -- 接收方公司
  from_name TEXT DEFAULT '',
  from_company_id INTEGER,                      -- 同系统自动对接时的来源公司
  contact TEXT DEFAULT '',
  content TEXT NOT NULL,
  source TEXT DEFAULT 'form',                   -- form | api
  ai_analysis TEXT DEFAULT '',
  status TEXT DEFAULT 'pending',                -- pending | approved | rejected
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_memories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER UNIQUE NOT NULL,
  company_id INTEGER,
  interaction_summary TEXT DEFAULT '',          -- 累计交互摘要（轮转压缩）
  traits_json TEXT DEFAULT '{}',                -- {见识/行为特征/性格/偏好}
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS work_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  task_id INTEGER,
  log_date TEXT NOT NULL,                       -- YYYY-MM-DD
  hours REAL DEFAULT 0,
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  type TEXT DEFAULT 'task',                      -- task | report | coop | system
  content TEXT NOT NULL,
  link TEXT DEFAULT '',
  is_read INTEGER DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_strategy (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT UNIQUE NOT NULL,                    -- 'stock' 股票分析方法论
  version INTEGER DEFAULT 1,
  methodology TEXT DEFAULT '',                  -- 最新方法论（注入分析 prompt）
  lessons TEXT DEFAULT '',                      -- 迭代复盘沉淀的经验教训
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS stock_analyses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  stock_code TEXT NOT NULL,
  stock_name TEXT NOT NULL,
  secid TEXT NOT NULL,
  snapshot_json TEXT DEFAULT '',                -- 行情/财务/技术指标快照
  research_json TEXT DEFAULT '',                -- 研究员分维度研报
  report_json TEXT DEFAULT '',                  -- 首席研判最终报告
  rating TEXT DEFAULT '',
  reviewed INTEGER DEFAULT 0,                   -- 是否已被每周迭代复盘
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  company_id INTEGER NOT NULL,
  title TEXT NOT NULL,
  note TEXT DEFAULT '',
  event_date TEXT NOT NULL,                     -- YYYY-MM-DD
  start_time TEXT DEFAULT '',                   -- HH:MM，空 = 全天
  end_time TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS peer_analyses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  industry_desc TEXT DEFAULT '',                 -- 本公司行业/定位描述
  snapshot_json TEXT DEFAULT '',                 -- 各同业股票行情/指标快照
  report_json TEXT DEFAULT '',                   -- AI 群像分析报告
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_tasks_assignee ON tasks(assignee_id);
CREATE INDEX IF NOT EXISTS idx_reports_task ON reports(task_id);
CREATE INDEX IF NOT EXISTS idx_insights_company ON insights(company_id, category);
CREATE INDEX IF NOT EXISTS idx_worklogs_user ON work_logs(user_id, log_date);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id, event_date);
