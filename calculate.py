"""
成本计算模块 — Phase 1 MVP（角色费率模型）
核心逻辑：项目人力成本 = Σ(工时 × 角色费率)
数据链路：fact_worklog → dim_user_rate(role) → dim_role_rate(hourly_rate)
"""
from database import get_connection


def project_cost_summary(project_id: str = None, status: str = None) -> list[dict]:
    """
    项目人力成本汇总。
    project_id: 单个项目
    status: 'active' | 'closed' | None(全部)
    """
    conn = get_connection()
    conditions = []
    params = ()
    if project_id:
        conditions.append("p.pingcode_project_id = ?")
        params = (project_id,)
    if status:
        conditions.append("p.status = ?")
        params = params + (status,)

    where = "WHERE " + " AND ".join(conditions) if conditions else ""

    sql = f"""
        SELECT
            p.pingcode_project_id,
            p.project_name,
            p.status,
            p.budget,
            COUNT(DISTINCT w.user_id)                AS member_count,
            ROUND(COALESCE(SUM(w.work_hours), 0), 1) AS total_hours,
            ROUND(COALESCE(SUM(w.work_hours * COALESCE(rr.hourly_rate, 200)), 0), 2) AS total_labor_cost,
            ROUND(COALESCE(AVG(COALESCE(rr.hourly_rate, 200)), 200), 2) AS avg_hourly_rate,
            ROUND(p.budget - COALESCE(SUM(w.work_hours * COALESCE(rr.hourly_rate, 200)), 0), 2) AS profit
        FROM dim_pingcode_project p
        LEFT JOIN fact_worklog w  ON w.project_id = p.pingcode_project_id
        LEFT JOIN dim_user_rate ur ON ur.user_id = w.user_id
        LEFT JOIN dim_role_rate rr ON rr.role    = ur.role
        {where}
        GROUP BY p.pingcode_project_id
        ORDER BY total_labor_cost DESC
    """
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def member_cost_detail(project_id: str) -> list[dict]:
    """单个项目按人员拆分的人力成本明细"""
    conn = get_connection()
    sql = """
        SELECT
            w.user_id,
            w.user_name,
            COALESCE(ur.role, '未配置')              AS role,
            COALESCE(rr.hourly_rate, 200)             AS hourly_rate,
            ROUND(SUM(w.work_hours), 1)              AS total_hours,
            ROUND(SUM(w.work_hours * COALESCE(rr.hourly_rate, 200)), 2) AS labor_cost
        FROM fact_worklog w
        LEFT JOIN dim_user_rate ur ON ur.user_id = w.user_id
        LEFT JOIN dim_role_rate rr ON rr.role    = ur.role
        WHERE w.project_id = ?
        GROUP BY w.user_id
        ORDER BY labor_cost DESC
    """
    rows = conn.execute(sql, (project_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def daily_cost_trend(project_id: str, days: int = 30) -> list[dict]:
    """项目每日人力成本趋势"""
    conn = get_connection()
    sql = """
        SELECT
            w.work_date,
            ROUND(SUM(w.work_hours), 1)              AS daily_hours,
            ROUND(SUM(w.work_hours * COALESCE(rr.hourly_rate, 200)), 2) AS daily_cost
        FROM fact_worklog w
        LEFT JOIN dim_user_rate ur ON ur.user_id = w.user_id
        LEFT JOIN dim_role_rate rr ON rr.role    = ur.role
        WHERE w.project_id = ?
          AND w.work_date >= date('now', ? || ' days')
        GROUP BY w.work_date
        ORDER BY w.work_date
    """
    rows = conn.execute(sql, (project_id, f"-{days}")).fetchall()
    conn.close()
    return [dict(r) for r in rows]


if __name__ == "__main__":
    from database import init_db
    init_db()
    for s in project_cost_summary():
        print(s)
