"""
连接器注册表
每个 source_type 对应一个模块，实现统一接口：
  get_token(config: dict) -> str
  fetch_projects(config: dict, token: str) -> list[dict]
  fetch_worklogs(config: dict, token: str, project_id: str, start_date: str, end_date: str) -> list[dict]
  save_projects(source_id: int, projects: list[dict])
  save_worklogs(source_id: int, project_id: str, logs: list[dict])
"""
from . import pingcode

REGISTRY = {
    "pingcode": pingcode,
    # 未来扩展: "crm": crm, "jira": jira, ...
}

TYPE_META = [
    {"type": "pingcode", "label": "PingCode", "description": "PingCode 项目管理系统"},
    # 未来扩展点 — 新增系统只需在这里加一行
]


def get_connector(source_type: str):
    """根据类型获取连接器模块，未注册则返回 None"""
    return REGISTRY.get(source_type)


def available_types() -> list[dict]:
    """返回可用连接器类型列表（供前端下拉）"""
    return TYPE_META
