"""
同步引擎 — 从 data_source_config 表读取配置，按 source_type 路由到对应连接器
Phase 1 MVP: 支持 PingCode + 演示模式
"""
import json
import sys
from datetime import datetime, timedelta
from database import get_connection, init_db, get_all_sources, get_source_by_id, update_source_sync_status
from connectors import get_connector


# ============================================================
# 演示数据（无真实数据源时使用）
# ============================================================
def seed_demo_data():
    """灌入演示数据方便看效果"""
    conn = get_connection()
    now = datetime.now().isoformat()

    demo_projects = [
        ("P001", "某银行核心系统升级", "active"),
        ("P002", "数据中台建设项目", "active"),
        ("P003", "移动App改版", "active"),
        ("P004", "运维监控平台", "closed"),
    ]
    for pid, name, status in demo_projects:
        conn.execute(
            "INSERT OR REPLACE INTO dim_pingcode_project(pingcode_project_id, project_name, status, source_id, synced_at) VALUES (?,?,?,1,?)",
            (pid, name, status, now),
        )

    demo_users = [
        ("U001", "张伟", "架构师"),
        ("U002", "李娜", "高级工程师"),
        ("U003", "王强", "中级工程师"),
        ("U004", "赵敏", "初级工程师"),
        ("U005", "孙磊", "测试工程师"),
        ("U006", "周杰", "中级工程师"),
    ]
    for uid, name, role in demo_users:
        conn.execute(
            "INSERT OR REPLACE INTO dim_user_rate(user_id, user_name, role) VALUES (?,?,?)",
            (uid, name, role),
        )

    import random
    random.seed(42)
    user_name_map = {r[0]: r[1] for r in demo_users}
    log_id = 1
    for day_offset in range(30, 0, -1):
        d = (datetime.now() - timedelta(days=day_offset)).strftime("%Y-%m-%d")
        if d.split("-")[2] in ("06", "07", "13", "14", "20", "21", "27", "28"):
            continue
        for proj_id in ["P001", "P002", "P003"]:
            for uid in ["U001", "U002", "U003", "U004", "U005", "U006"]:
                if random.random() < 0.55:
                    hours = round(random.uniform(4, 8.5), 1)
                    conn.execute(
                        "INSERT OR REPLACE INTO fact_worklog(id, project_id, user_id, user_name, work_hours, work_date, synced_at) VALUES (?,?,?,?,?,?,?)",
                        (log_id, proj_id, uid, user_name_map.get(uid, "?"), hours, d, now),
                    )
                    log_id += 1

    conn.commit()
    conn.close()
    print(f"[SYNC] 演示数据灌入: {len(demo_projects)} 项目, {len(demo_users)} 人, {log_id - 1} 条工时")


# ============================================================
# 配置驱动的同步引擎
# ============================================================
def run_sync_for_source(source_config: dict) -> dict:
    """
    为单个数据源执行完整同步。
    返回: {source_id, source_name, status, projects, worklogs, error}
    """
    sid = source_config["id"]
    sname = source_config.get("name", f"source_{sid}")
    stype = source_config.get("source_type", "")

    # 解析 auth_config
    auth = source_config.get("auth_config", "{}")
    if isinstance(auth, str):
        try:
            auth = json.loads(auth)
        except (json.JSONDecodeError, TypeError):
            auth = {}
    source_config = dict(source_config)
    source_config["auth_config"] = auth

    # 演示模式检测（仅当显式指定 --demo 时才启用）
    if auth.get("api_key") == "demo" or (auth.get("client_id") == "demo"):
        print(f"[SYNC] 跳过演示数据源: {sname}")
        return {"source_id": sid, "source_name": sname, "status": "skipped", "projects": 0, "worklogs": 0, "error": None}

    # 获取连接器
    connector = get_connector(stype)
    if not connector:
        update_source_sync_status(sid, "error")
        return {"source_id": sid, "source_name": sname, "status": "error",
                "projects": 0, "worklogs": 0, "error": f"未注册的类型: {stype}"}

    # 1. 认证
    token = connector.get_token(source_config)
    if not token:
        # 不是 demo 也没有 token → 可能是凭据问题
        update_source_sync_status(sid, "error")
        return {"source_id": sid, "source_name": sname, "status": "auth_failed",
                "projects": 0, "worklogs": 0, "error": "认证失败，请检查凭据"}

    # 2. 拉取 + 写入项目
    try:
        projects = connector.fetch_projects(source_config, token)
        connector.save_projects(sid, projects)
    except Exception as e:
        update_source_sync_status(sid, "error")
        return {"source_id": sid, "source_name": sname, "status": "error",
                "projects": 0, "worklogs": 0, "error": f"拉取项目失败: {e}"}

    # 3. 拉取 + 写入工时（最近3个月）
    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
    total_logs = 0
    for p in projects:
        pid = str(p.get("id", ""))
        try:
            logs = connector.fetch_worklogs(source_config, token, pid, start_date, end_date)
            n = connector.save_worklogs(sid, pid, logs)
            total_logs += n
            if n:
                print(f"  [{pid}] {n} 条工时")
        except Exception as e:
            print(f"  [{pid}] 工时拉取失败: {e}")

    update_source_sync_status(sid, "ok")
    print(f"[SYNC] {sname}: {len(projects)} 项目, {total_logs} 条工时")
    return {"source_id": sid, "source_name": sname, "status": "ok",
            "projects": len(projects), "worklogs": total_logs, "error": None}


def run_sync_all() -> list[dict]:
    """同步所有已启用的数据源"""
    init_db()
    sources = get_all_sources()
    # 重新查询完整 auth_config（掩码版不包含真实凭据）
    results = []
    has_real_source = False

    conn = get_connection()
    all_enabled = conn.execute(
        "SELECT * FROM data_source_config WHERE is_enabled = 1 ORDER BY id"
    ).fetchall()
    conn.close()

    if not all_enabled:
        # 没有任何配置 → 演示模式
        print("[SYNC] 无数据源配置 → 使用演示数据")
        seed_demo_data()
        return [{"source_id": 0, "status": "demo", "error": None}]

    for row in all_enabled:
        sc = dict(row)
        # 检查是否有真实凭据
        auth = sc.get("auth_config", "{}")
        if isinstance(auth, str):
            try:
                auth = json.loads(auth)
            except Exception:
                auth = {}
        if auth.get("client_id") not in ("", "demo"):
            has_real_source = True

        result = run_sync_for_source(sc)
        results.append(result)

    # 如果所有配置都是 demo 凭据，也灌演示数据
    return results


# ============================================================
# CLI 入口
# ============================================================
if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--demo":
        from database import init_db
        init_db()
        seed_demo_data()
        # 设置预算
        conn = get_connection()
        conn.execute("UPDATE dim_pingcode_project SET budget = 600000 WHERE pingcode_project_id = 'P001'")
        conn.execute("UPDATE dim_pingcode_project SET budget = 400000 WHERE pingcode_project_id = 'P002'")
        conn.execute("UPDATE dim_pingcode_project SET budget = 300000 WHERE pingcode_project_id = 'P003'")
        conn.commit()
        conn.close()
        print("[DEMO] 演示数据就绪（含预算），启动: python app.py")
    else:
        print("[SYNC] ======== 开始同步 ========")
        results = run_sync_all()
        for r in results:
            status = r.get("status", "?")
            if status == "ok":
                print(f"  [{r['source_name']}] OK — {r['projects']} 项目, {r['worklogs']} 条工时")
            elif status == "demo":
                print(f"  [{r.get('source_name', 'demo')}] 演示模式")
            else:
                print(f"  [{r.get('source_name', '?')}] {status}: {r.get('error', '')}")
        print("[SYNC] ======== 同步完成 ========")
