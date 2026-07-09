"""
全局配置 — Phase 1 MVP
"""
import os

# 项目根目录
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# SQLite 数据库路径
DATABASE_PATH = os.path.join(BASE_DIR, "cost_manager.db")

# PingCode API 配置 — 通过环境变量注入，不要硬编码凭据
PINGCODE_BASE_URL = os.getenv("PINGCODE_BASE_URL", "https://open.pingcode.com")
PINGCODE_CLIENT_ID = os.getenv("PINGCODE_CLIENT_ID", "")
PINGCODE_CLIENT_SECRET = os.getenv("PINGCODE_CLIENT_SECRET", "")

# 费率默认值（元/小时）— 用于未配置费率的人员
DEFAULT_HOURLY_RATE = 200.0
