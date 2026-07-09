"""
PingCode 数据源连接器
从 PingCode Open API 拉取项目 + 工时数据
"""
import json
import requests
from datetime import datetime
from database import get_connection


def get_token(config: dict) -> str:
    """
    获取 PingCode 访问令牌。
    支持两种模式：
      - api_key: 直接使用用户提供的 token（跳过 OAuth）
      - client_credentials: OAuth2 获取企业令牌
    成功返回 token 字符串，失败返回空字符串。
    """
    auth = config.get("auth_config", {})
    if isinstance(auth, str):
        try:
            auth = json.loads(auth)
        except (json.JSONDecodeError, TypeError):
            auth = {}

    auth_type = config.get("auth_type", "client_credentials")
    base_url = config.get("base_url", "https://open.pingcode.com").rstrip("/")

    # --- API Key 模式（直接使用 token） ---
    if auth_type == "api_key":
        api_key = auth.get("api_key", "")
        if not api_key:
            print("[PingCode] WARN: api_key 未配置")
            return ""
        if api_key == "demo":
            print("[PingCode] Demo mode — skipping real auth")
            return ""
        print("[PingCode] Using API Key directly")
        return api_key

    # --- OAuth2 client_credentials 模式 ---
    client_id = auth.get("client_id", "")
    client_secret = auth.get("client_secret", "")

    if not client_id or not client_secret:
        if client_id == "demo" and client_secret == "demo":
            print("[PingCode] Demo mode — skipping real auth")
            return ""
        print("[PingCode] WARN: client_id / client_secret 未配置")
        return ""

    url = f"{base_url}/v1/auth/token"
    params = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "all",
    }
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        token = resp.json()["access_token"]
        print(f"[PingCode] Auth OK via OAuth2")
        return token
    except requests.HTTPError as e:
        detail = ""
        try:
            detail = resp.text[:500]
        except Exception:
            pass
        msg = f"HTTP {resp.status_code}: {detail}" if detail else str(e)
        print(f"[PingCode] Auth HTTP error: {msg}")
        return ""
    except Exception as e:
        print(f"[PingCode] Auth failed: {e}")
        return ""


def test_connection(config: dict) -> tuple[bool, str]:
    """
    测试连接 — 返回 (成功?, 详细消息)
    """
    auth = config.get("auth_config", {})
    if isinstance(auth, str):
        try:
            auth = json.loads(auth)
        except (json.JSONDecodeError, TypeError):
            auth = {}

    auth_type = config.get("auth_type", "client_credentials")
    base_url = config.get("base_url", "https://open.pingcode.com").rstrip("/")

    # API Key 模式 — 直接验证 token
    if auth_type == "api_key":
        api_key = auth.get("api_key", "")
        if not api_key:
            if auth.get("client_id") == "demo":
                return True, "演示模式"
            return False, "未配置 API Key"
        if api_key == "demo":
            return True, "演示模式"
        # 用 API Key 直接调一个简单接口验证
        try:
            resp = requests.get(f"{base_url}/v1/pjm/projects?page_size=1",
                                headers={"Authorization": f"Bearer {api_key}"},
                                timeout=15)
            if resp.status_code == 200:
                return True, "连接成功（API Key 有效）"
            elif resp.status_code == 401:
                return False, "API Key 无效（401 Unauthorized）"
            else:
                return False, f"HTTP {resp.status_code}: {resp.text[:300]}"
        except requests.ConnectionError as e:
            return False, f"无法连接到 {base_url}: {e}"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    # OAuth2 模式
    client_id = auth.get("client_id", "")
    client_secret = auth.get("client_secret", "")

    if not client_id or not client_secret:
        if client_id == "demo":
            return True, "演示模式"
        return False, "未配置 client_id / client_secret"

    url = f"{base_url}/v1/auth/token"
    params = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "all",
    }
    try:
        resp = requests.get(url, params=params, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            if "access_token" in data:
                return True, f"连接成功，token 有效期 {data.get('expires_in', '?')} 秒"
            return False, f"返回 200 但无 access_token: {json.dumps(data, ensure_ascii=False)[:300]}"
        else:
            return False, f"HTTP {resp.status_code}: {resp.text[:500]}"
    except requests.ConnectionError as e:
        return False, f"无法连接到 {base_url}: {e}"
    except requests.Timeout:
        return False, f"连接超时 ({base_url})"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def fetch_projects(config: dict, token: str) -> list[dict]:
    """拉取全部项目（自动翻页）"""
    base_url = config.get("base_url", "https://open.pingcode.com").rstrip("/")
    headers = {"Authorization": f"Bearer {token}"}
    all_projects = []
    page = 0

    while True:
        url = f"{base_url}/v1/pjm/projects"
        resp = requests.get(url, headers=headers,
                            params={"page_size": 100, "page_index": page},
                            timeout=20)
        resp.raise_for_status()
        data = resp.json()
        items = data if isinstance(data, list) else data.get("values", [])
        if not items:
            break
        all_projects.extend(items)
        if isinstance(data, dict) and len(all_projects) >= data.get("total", 0):
            break
        if len(items) < 100:
            break
        page += 1

    print(f"[PingCode] 拉取到 {len(all_projects)} 个项目")
    return all_projects


def fetch_worklogs(config: dict, token: str, project_id: str,
                   start_date: str, end_date: str) -> list[dict]:
    """拉取某个项目在时间范围内的工时记录"""
    base_url = config.get("base_url", "https://open.pingcode.com").rstrip("/")
    headers = {"Authorization": f"Bearer {token}"}
    all_logs = []
    page = 0

    while True:
        url = f"{base_url}/v1/workloads"
        params = {
            "project_id": project_id,
            "start_date": start_date,
            "end_date": end_date,
            "page_size": 100,
            "page_index": page,
        }
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=20)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"  [PingCode] Worklog fetch failed project={project_id}: {e}")
            break

        items = data if isinstance(data, list) else data.get("values", [])
        if not items:
            break
        all_logs.extend(items)
        if isinstance(data, dict) and len(all_logs) >= data.get("total", 0):
            break
        if len(items) < 100:
            break
        page += 1

    return all_logs


def save_projects(source_id: int, projects: list[dict]):
    """写入 / 更新项目表，关联到指定数据源"""
    conn = get_connection()
    now = datetime.now().isoformat()
    inserted = 0
    for p in projects:
        pid = str(p.get("id", ""))
        name = p.get("name", "") or p.get("title", "") or pid
        status = p.get("status", "active")
        conn.execute(
            """INSERT INTO dim_pingcode_project (pingcode_project_id, project_name, status, source_id, synced_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(pingcode_project_id) DO UPDATE SET
                 project_name = excluded.project_name,
                 status       = excluded.status,
                 source_id    = excluded.source_id,
                 synced_at    = excluded.synced_at""",
            (pid, name, status, source_id, now),
        )
        inserted += 1
    conn.commit()
    conn.close()
    print(f"[PingCode] 项目写入/更新: {inserted} 条")


def save_worklogs(source_id: int, project_id: str, logs: list[dict]):
    """写入工时记录（按 project_id + user_id + work_date 去重）"""
    if not logs:
        return 0

    conn = get_connection()
    now = datetime.now().isoformat()
    inserted = 0
    for w in logs:
        uid = str(w.get("id", ""))
        user_id = str(w.get("user_id", "") or w.get("owner_id", ""))
        user_name = w.get("user_name", "") or w.get("owner_name", "")
        hours = float(w.get("hours", 0) or w.get("work_hours", 0) or w.get("duration", 0))
        work_date = w.get("work_date", "") or w.get("date", "")
        desc = w.get("description", "") or w.get("comment", "")

        if not user_id or not work_date or hours == 0:
            continue

        try:
            conn.execute(
                """INSERT INTO fact_worklog (id, project_id, user_id, user_name, work_hours, work_date, description, synced_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(project_id, user_id, work_date) DO UPDATE SET
                     work_hours  = excluded.work_hours,
                     description = excluded.description,
                     synced_at   = excluded.synced_at""",
                (uid, project_id, user_id, user_name, hours, work_date, desc, now),
            )
            inserted += 1
        except Exception:
            pass

    conn.commit()
    conn.close()
    return inserted
