"""
数据库初始化 & 基础操作 — SQLite
Phase 1 MVP: 角色费率模型

表：
  data_source_config   — 通用数据源配置
  dim_pingcode_project — PingCode 项目
  fact_worklog         — 工时记录
  dim_role_rate        — 角色费率（架构师 600, 高级 450...）
  dim_user_rate        — 人员角色映射（user_id → role）
"""
import sqlite3
import json
import os
from datetime import datetime
from config import DATABASE_PATH, PINGCODE_BASE_URL, PINGCODE_CLIENT_ID, PINGCODE_CLIENT_SECRET

# 预设角色费率
DEFAULT_ROLE_RATES = [
    ("架构师", 600, "架构师/高级专家"),
    ("高级工程师", 450, "高级工程师"),
    ("中级工程师", 300, "中级工程师"),
    ("初级工程师", 180, "初级工程师"),
    ("测试工程师", 200, "测试/运维"),
]

DDL = """
-- 通用数据源配置表
CREATE TABLE IF NOT EXISTS data_source_config (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type     TEXT    NOT NULL DEFAULT 'pingcode',
    name            TEXT    NOT NULL,
    base_url        TEXT,
    auth_type       TEXT    DEFAULT 'client_credentials',
    auth_config     TEXT    DEFAULT '{}',
    extra_config    TEXT    DEFAULT '{}',
    is_enabled      INTEGER DEFAULT 1,
    last_synced_at  TEXT,
    created_at      TEXT,
    updated_at      TEXT
);

-- PingCode 项目表
CREATE TABLE IF NOT EXISTS dim_pingcode_project (
    pingcode_project_id  TEXT PRIMARY KEY,
    project_name         TEXT NOT NULL,
    status               TEXT DEFAULT 'active',
    source_id            INTEGER DEFAULT 1,
    budget               REAL,                       -- 项目预算（手动填写）
    synced_at            TEXT
);

-- 工时记录表
CREATE TABLE IF NOT EXISTS fact_worklog (
    id             INTEGER PRIMARY KEY,
    project_id     TEXT    NOT NULL,
    user_id        TEXT    NOT NULL,
    user_name      TEXT,
    work_hours     REAL    NOT NULL DEFAULT 0,
    work_date      TEXT    NOT NULL,
    description    TEXT,
    synced_at      TEXT,
    UNIQUE(project_id, user_id, work_date)
);

-- 角色费率表（新增）
CREATE TABLE IF NOT EXISTS dim_role_rate (
    role        TEXT PRIMARY KEY,
    hourly_rate REAL NOT NULL DEFAULT 200.0,
    description TEXT
);

-- 人员角色映射表（去掉了 hourly_rate，费率从角色查）
CREATE TABLE IF NOT EXISTS dim_user_rate (
    user_id     TEXT PRIMARY KEY,
    user_name   TEXT NOT NULL,
    role        TEXT DEFAULT '中级工程师',
    FOREIGN KEY (role) REFERENCES dim_role_rate(role)
);

-- 项目-成员汇总视图（通过 role 关联费率）
CREATE VIEW IF NOT EXISTS v_project_cost AS
SELECT
    p.pingcode_project_id,
    p.project_name,
    p.status,
    p.source_id,
    p.budget,
    COUNT(DISTINCT w.user_id)                              AS member_count,
    COALESCE(SUM(w.work_hours), 0)                         AS total_hours,
    COALESCE(SUM(w.work_hours * COALESCE(rr.hourly_rate, 200)), 0) AS total_labor_cost,
    COALESCE(ROUND(AVG(COALESCE(rr.hourly_rate, 200)), 2), 200)   AS avg_hourly_rate,
    p.budget - COALESCE(SUM(w.work_hours * COALESCE(rr.hourly_rate, 200)), 0) AS profit
FROM dim_pingcode_project p
LEFT JOIN fact_worklog w  ON w.project_id = p.pingcode_project_id
LEFT JOIN dim_user_rate ur ON ur.user_id = w.user_id
LEFT JOIN dim_role_rate rr ON rr.role = ur.role
GROUP BY p.pingcode_project_id;
"""


# ============================================================
# 连接
# ============================================================
def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


# ============================================================
# 初始化 + 迁移 + bootstrap
# ============================================================
def _migrate_add_source_id(conn: sqlite3.Connection):
    """给 dim_pingcode_project 加 source_id 列（幂等）"""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(dim_pingcode_project)").fetchall()]
    if "source_id" not in cols:
        conn.execute("ALTER TABLE dim_pingcode_project ADD COLUMN source_id INTEGER DEFAULT 1")
        print("[DB] 迁移: dim_pingcode_project.source_id 列已添加")
    if "budget" not in cols:
        conn.execute("ALTER TABLE dim_pingcode_project ADD COLUMN budget REAL")
        print("[DB] 迁移: dim_pingcode_project.budget 列已添加")


def _migrate_role_model(conn: sqlite3.Connection):
    """处理旧版 dim_user_rate（含 hourly_rate）→ 新版（纯角色映射）"""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(dim_user_rate)").fetchall()]
    if "hourly_rate" in cols:
        # 旧表含 hourly_rate → 把 role+rate 迁到 dim_role_rate，然后删列
        print("[DB] 检测到旧版 dim_user_rate（含 hourly_rate），执行迁移...")
        # SQLite 不支持 DROP COLUMN 旧版本，用重建方式
        conn.execute("""
            CREATE TABLE IF NOT EXISTS dim_user_rate_new (
                user_id   TEXT PRIMARY KEY,
                user_name TEXT NOT NULL,
                role      TEXT DEFAULT '中级工程师'
            )
        """)
        # 迁移数据，同时把 role+rate 写入 dim_role_rate
        old_rows = conn.execute("SELECT user_id, user_name, role, hourly_rate FROM dim_user_rate").fetchall()
        for r in old_rows:
            conn.execute(
                "INSERT OR REPLACE INTO dim_user_rate_new(user_id, user_name, role) VALUES (?, ?, ?)",
                (r["user_id"], r["user_name"], r["role"] or "中级工程师"),
            )
            if r["role"] and r["hourly_rate"]:
                conn.execute(
                    "INSERT OR REPLACE INTO dim_role_rate(role, hourly_rate, description) VALUES (?, ?, ?)",
                    (r["role"], r["hourly_rate"], ""),
                )
        conn.execute("DROP TABLE dim_user_rate")
        conn.execute("ALTER TABLE dim_user_rate_new RENAME TO dim_user_rate")
        conn.commit()
        print("[DB] 迁移完成: dim_user_rate 已转为角色映射模型")


def bootstrap_role_rates(conn: sqlite3.Connection):
    """首次启动时写入预设角色费率（幂等）"""
    existing = conn.execute("SELECT COUNT(*) FROM dim_role_rate").fetchone()[0]
    if existing > 0:
        return
    for role, rate, desc in DEFAULT_ROLE_RATES:
        conn.execute(
            "INSERT OR REPLACE INTO dim_role_rate(role, hourly_rate, description) VALUES (?, ?, ?)",
            (role, rate, desc),
        )
    conn.commit()
    print("[DB] bootstrap: 已写入预设角色费率")


def bootstrap_source_configs(conn: sqlite3.Connection):
    """首次启动时自动创建数据源配置"""
    existing = conn.execute("SELECT COUNT(*) FROM data_source_config").fetchone()[0]
    if existing > 0:
        return
    now = datetime.now().isoformat()
    if PINGCODE_CLIENT_ID and PINGCODE_CLIENT_SECRET:
        auth = json.dumps({"client_id": PINGCODE_CLIENT_ID, "client_secret": PINGCODE_CLIENT_SECRET}, ensure_ascii=False)
        conn.execute(
            """INSERT INTO data_source_config (source_type, name, base_url, auth_type, auth_config, is_enabled, created_at, updated_at)
               VALUES ('pingcode', 'PingCode (环境变量)', ?, 'client_credentials', ?, 1, ?, ?)""",
            (PINGCODE_BASE_URL, auth, now, now),
        )
        conn.commit()
        print("[DB] bootstrap: 已从环境变量创建 PingCode 数据源")
    else:
        print("[DB] 未配置 PingCode 凭据，请在系统配置中添加数据源")


def init_db():
    """建表 + 迁移 + bootstrap（幂等，可反复调用）"""
    conn = get_connection()
    conn.executescript(DDL)
    _migrate_add_source_id(conn)
    _migrate_role_model(conn)
    conn.commit()
    bootstrap_role_rates(conn)
    bootstrap_source_configs(conn)
    conn.close()
    print(f"[DB] 数据库就绪: {DATABASE_PATH}")


# ============================================================
# 数据源配置查询
# ============================================================
def mask_auth_config(auth_json_str: str) -> str:
    try:
        d = json.loads(auth_json_str)
        masked = {}
        for k, v in d.items():
            s = str(v)
            masked[k] = s[:2] + "****" + s[-2:] if len(s) > 4 else "****"
        return json.dumps(masked, ensure_ascii=False)
    except (json.JSONDecodeError, TypeError):
        return "{}"


def get_all_sources() -> list[dict]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM data_source_config ORDER BY created_at DESC").fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        d["auth_config"] = mask_auth_config(d.get("auth_config", "{}"))
        result.append(d)
    return result


def get_source_by_id(source_id: int) -> dict | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM data_source_config WHERE id = ?", (source_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def save_source(data: dict) -> int:
    conn = get_connection()
    now = datetime.now().isoformat()
    sid = data.get("id")
    if sid:
        # 如果编辑时没填新凭据，保留旧的
        auth_config_new = data.get("auth_config", {})
        if isinstance(auth_config_new, str):
            try:
                auth_config_new = json.loads(auth_config_new)
            except Exception:
                auth_config_new = {}
        if not auth_config_new or auth_config_new == {}:
            old = conn.execute("SELECT auth_config FROM data_source_config WHERE id = ?", (sid,)).fetchone()
            if old:
                try:
                    auth_config_new = json.loads(old["auth_config"])
                except Exception:
                    auth_config_new = {}

        conn.execute(
            """UPDATE data_source_config SET source_type=?, name=?, base_url=?, auth_type=?, auth_config=?,
               extra_config=?, is_enabled=?, updated_at=? WHERE id=?""",
            (data["source_type"], data["name"], data.get("base_url", ""),
             data.get("auth_type", "client_credentials"),
             json.dumps(auth_config_new, ensure_ascii=False),
             json.dumps(data.get("extra_config", {}), ensure_ascii=False),
             int(data.get("is_enabled", 1)), now, sid),
        )
        conn.commit()
        conn.close()
        return sid
    else:
        cur = conn.execute(
            """INSERT INTO data_source_config (source_type, name, base_url, auth_type, auth_config, extra_config, is_enabled, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (data["source_type"], data["name"], data.get("base_url", ""),
             data.get("auth_type", "client_credentials"),
             json.dumps(data.get("auth_config", {}), ensure_ascii=False),
             json.dumps(data.get("extra_config", {}), ensure_ascii=False),
             int(data.get("is_enabled", 1)), now, now),
        )
        conn.commit()
        new_id = cur.lastrowid
        conn.close()
        return new_id


def delete_source(source_id: int) -> dict:
    conn = get_connection()
    pids = [r[0] for r in conn.execute(
        "SELECT pingcode_project_id FROM dim_pingcode_project WHERE source_id = ?", (source_id,)).fetchall()]
    wl_deleted = 0
    for pid in pids:
        cur = conn.execute("DELETE FROM fact_worklog WHERE project_id = ?", (pid,))
        wl_deleted += cur.rowcount
    cur = conn.execute("DELETE FROM dim_pingcode_project WHERE source_id = ?", (source_id,))
    proj_deleted = cur.rowcount
    conn.execute("DELETE FROM data_source_config WHERE id = ?", (source_id,))
    conn.commit()
    conn.close()
    return {"projects_deleted": proj_deleted, "worklogs_deleted": wl_deleted}


def update_source_sync_status(source_id: int, status: str):
    conn = get_connection()
    conn.execute("UPDATE data_source_config SET last_synced_at = ? WHERE id = ?",
                 (datetime.now().isoformat(), source_id))
    conn.commit()
    conn.close()


# ============================================================
# 角色费率 CRUD
# ============================================================
def get_role_rates() -> list[dict]:
    conn = get_connection()
    rows = conn.execute("SELECT role, hourly_rate, description FROM dim_role_rate ORDER BY hourly_rate DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def save_role_rate(role: str, hourly_rate: float, description: str = ""):
    conn = get_connection()
    conn.execute(
        "INSERT OR REPLACE INTO dim_role_rate(role, hourly_rate, description) VALUES (?, ?, ?)",
        (role, hourly_rate, description),
    )
    conn.commit()
    conn.close()


def delete_role_rate(role: str) -> bool:
    conn = get_connection()
    # 检查是否有人员引用
    refs = conn.execute("SELECT COUNT(*) FROM dim_user_rate WHERE role = ?", (role,)).fetchone()[0]
    if refs > 0:
        conn.close()
        return False  # 有人员在使用此角色，不能删
    conn.execute("DELETE FROM dim_role_rate WHERE role = ?", (role,))
    conn.commit()
    conn.close()
    return True


# ============================================================
# 人员角色管理
# ============================================================
def get_user_roles() -> list[dict]:
    """查询所有人员及其角色（附带对应费率）"""
    conn = get_connection()
    rows = conn.execute("""
        SELECT ur.user_id, ur.user_name, ur.role,
               COALESCE(rr.hourly_rate, 200) AS hourly_rate
        FROM dim_user_rate ur
        LEFT JOIN dim_role_rate rr ON rr.role = ur.role
        ORDER BY rr.hourly_rate DESC, ur.user_name
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def save_user_role(user_id: str, user_name: str, role: str):
    """分配/更新人员角色"""
    conn = get_connection()
    conn.execute(
        "INSERT OR REPLACE INTO dim_user_rate(user_id, user_name, role) VALUES (?, ?, ?)",
        (user_id, user_name, role),
    )
    conn.commit()
    conn.close()


def update_project_budget(project_id: str, budget: float):
    """更新项目预算"""
    conn = get_connection()
    conn.execute(
        "UPDATE dim_pingcode_project SET budget = ? WHERE pingcode_project_id = ?",
        (budget, project_id),
    )
    conn.commit()
    conn.close()


def clear_demo_data():
    """清空所有模拟/演示数据"""
    conn = get_connection()
    conn.execute("DELETE FROM fact_worklog")
    conn.execute("DELETE FROM dim_pingcode_project")
    conn.execute("DELETE FROM dim_user_rate")
    conn.execute("DELETE FROM data_source_config WHERE auth_config LIKE '%demo%'")
    conn.commit()
    conn.close()
    print("[DB] 演示数据已清空")


if __name__ == "__main__":
    init_db()
