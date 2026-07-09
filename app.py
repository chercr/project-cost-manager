"""
Phase 1 MVP — 项目人力成本看板（数据源可配置版）
启动: python app.py → 浏览器打开 http://127.0.0.1:5000
"""
import json
from flask import Flask, jsonify, request
from flask_cors import CORS
from database import (
    init_db, get_all_sources, get_source_by_id,
    save_source, delete_source, update_source_sync_status,
    get_role_rates, save_role_rate, delete_role_rate,
    get_user_roles, save_user_role,
    update_project_budget, clear_demo_data,
)
from connectors import available_types, get_connector
from calculate import (
    project_cost_summary, member_cost_detail,
    daily_cost_trend,
)
from sync_data import run_sync_for_source, run_sync_all

app = Flask(__name__)
CORS(app)

# ============================================================
# 数据源管理 API
# ============================================================
@app.route("/api/sources/types")
def api_source_types():
    """可用连接器类型"""
    return jsonify(available_types())


@app.route("/api/sources")
def api_list_sources():
    """数据源列表（auth_config 已掩码）"""
    return jsonify(get_all_sources())


@app.route("/api/sources", methods=["POST"])
def api_save_source():
    """新增或更新数据源"""
    data = request.json
    if not data.get("name") or not data.get("source_type"):
        return jsonify({"ok": False, "error": "名称和类型不能为空"}), 400
    sid = save_source(data)
    return jsonify({"ok": True, "id": sid})


@app.route("/api/sources/<int:sid>", methods=["DELETE"])
def api_delete_source(sid):
    """删除数据源"""
    result = delete_source(sid)
    return jsonify({"ok": True, **result})


@app.route("/api/sources/<int:sid>/test", methods=["POST"])
def api_test_source(sid):
    """测试连接（只认证，不拉数据）"""
    sc = get_source_by_id(sid)
    if not sc:
        return jsonify({"ok": False, "error": "数据源不存在"}), 404

    auth = sc.get("auth_config", "{}")
    if isinstance(auth, str):
        try:
            auth = json.loads(auth)
        except Exception:
            auth = {}
    sc = dict(sc)
    sc["auth_config"] = auth

    connector = get_connector(sc.get("source_type", ""))
    if not connector:
        return jsonify({"ok": False, "error": f"未注册的类型: {sc.get('source_type')}"}), 400

    # 优先使用 test_connection（返回详细错误）
    if hasattr(connector, "test_connection"):
        ok, msg = connector.test_connection(sc)
        return jsonify({"ok": ok, "message": msg, "error": None if ok else msg})
    else:
        token = connector.get_token(sc)
        if token:
            return jsonify({"ok": True, "message": "连接成功", "error": None})
        elif auth.get("api_key") == "demo" or auth.get("client_id") == "demo":
            return jsonify({"ok": True, "message": "演示模式（无需真实凭据）", "error": None})
        else:
            return jsonify({"ok": False, "message": "认证失败", "error": "认证失败，请检查凭据"})


@app.route("/api/sources/<int:sid>/sync", methods=["POST"])
def api_sync_source(sid):
    """手动触发单个数据源同步"""
    sc = get_source_by_id(sid)
    if not sc:
        return jsonify({"ok": False, "error": "数据源不存在"}), 404

    result = run_sync_for_source(sc)
    return jsonify({"ok": result["status"] in ("ok", "demo"), **result})


@app.route("/api/sources/sync-all", methods=["POST"])
def api_sync_all():
    """手动触发全量同步"""
    results = run_sync_all()
    return jsonify({"ok": True, "results": results})


# ============================================================
# 成本分析 API（不变）
# ============================================================
@app.route("/api/projects")
def api_projects():
    status = request.args.get("status", None)
    return jsonify(project_cost_summary(status=status))


@app.route("/api/projects/summary")
def api_projects_summary():
    """项目状态汇总：active / closed / total 三项统计"""
    all_data = project_cost_summary()
    active = [p for p in all_data if p["status"] == "active"]
    closed = [p for p in all_data if p["status"] != "active"]
    return jsonify({
        "active": {
            "count": len(active),
            "hours": round(sum(p["total_hours"] for p in active), 1),
            "cost": round(sum(p["total_labor_cost"] for p in active), 2),
        },
        "closed": {
            "count": len(closed),
            "hours": round(sum(p["total_hours"] for p in closed), 1),
            "cost": round(sum(p["total_labor_cost"] for p in closed), 2),
        },
        "total": {
            "count": len(all_data),
            "hours": round(sum(p["total_hours"] for p in all_data), 1),
            "cost": round(sum(p["total_labor_cost"] for p in all_data), 2),
        },
    })


@app.route("/api/projects/<project_id>/members")
def api_members(project_id):
    return jsonify(member_cost_detail(project_id))


@app.route("/api/projects/<project_id>/budget", methods=["PUT"])
def api_update_budget(project_id):
    """手动设置项目预算"""
    data = request.json
    update_project_budget(project_id, float(data.get("budget", 0)))
    return jsonify({"ok": True})


@app.route("/api/projects/<project_id>/trend")
def api_trend(project_id):
    days = request.args.get("days", 30, type=int)
    return jsonify(daily_cost_trend(project_id, days))


# ============================================================
# 角色费率 + 人员角色 API
# ============================================================
@app.route("/api/role-rates")
def api_role_rates():
    """角色费率列表"""
    return jsonify(get_role_rates())


@app.route("/api/role-rates", methods=["POST"])
def api_save_role_rate():
    """新增/更新角色费率"""
    data = request.json
    save_role_rate(
        role=data["role"],
        hourly_rate=float(data["hourly_rate"]),
        description=data.get("description", ""),
    )
    return jsonify({"ok": True})


@app.route("/api/role-rates/<role>", methods=["DELETE"])
def api_delete_role_rate(role):
    """删除角色费率"""
    ok = delete_role_rate(role)
    if not ok:
        return jsonify({"ok": False, "error": "该角色下仍有人员，无法删除"}), 400
    return jsonify({"ok": True})


@app.route("/api/user-roles")
def api_user_roles():
    """人员角色列表"""
    return jsonify(get_user_roles())


@app.route("/api/user-roles", methods=["POST"])
def api_save_user_role():
    """分配/更新人员角色"""
    data = request.json
    save_user_role(
        user_id=data["user_id"],
        user_name=data["user_name"],
        role=data["role"],
    )
    return jsonify({"ok": True})


# ============================================================
# 看板页面（三 Tab 结构）
# ============================================================
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>项目人力成本看板 — Phase 1 MVP</title>
<style>
  :root {
    --bg: #f5f6fa; --card-bg: #fff; --text: #2d3436; --muted: #636e72;
    --border: #dfe6e9; --accent: #0984e3; --green: #00b894; --orange: #e17055;
    --red: #d63031; --shadow: 0 2px 8px rgba(0,0,0,0.06);
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { font-family: -apple-system, "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); }
  .header { background: var(--card-bg); padding: 16px 24px; box-shadow: var(--shadow); display: flex; justify-content: space-between; align-items: center; }
  .header h1 { font-size: 20px; }
  .header .badge { font-size: 12px; background: var(--accent); color: #fff; padding: 4px 10px; border-radius: 12px; }
  .container { max-width: 1200px; margin: 0 auto; padding: 20px; }

  /* Tab 导航 */
  .tab-nav { display: flex; gap: 0; margin-bottom: 20px; background: var(--card-bg); border-radius: 10px; box-shadow: var(--shadow); overflow: hidden; }
  .tab-item { flex: 1; text-align: center; padding: 14px 0; font-size: 15px; font-weight: 500; cursor: pointer; color: var(--muted); border-bottom: 3px solid transparent; transition: all 0.15s; user-select: none; }
  .tab-item:hover { color: var(--text); background: #f8f9ff; }
  .tab-item.active { color: var(--accent); border-bottom-color: var(--accent); background: #f0f4ff; }
  .tab-panel { display: none; }
  .tab-panel.active { display: block; }

  /* KPI */
  .kpi-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 20px; }
  .kpi-card { background: var(--card-bg); border-radius: 10px; padding: 20px; box-shadow: var(--shadow); }
  .kpi-card .label { font-size: 13px; color: var(--muted); margin-bottom: 6px; }
  .kpi-card .value { font-size: 28px; font-weight: 700; }
  .kpi-card .value.green { color: var(--green); }
  .kpi-card .value.orange { color: var(--orange); }

  /* Panel */
  .panel { background: var(--card-bg); border-radius: 10px; box-shadow: var(--shadow); margin-bottom: 20px; overflow: hidden; }
  .panel-header { padding: 14px 20px; font-weight: 600; border-bottom: 1px solid var(--border); font-size: 15px; display: flex; justify-content: space-between; align-items: center; }
  table { width: 100%; border-collapse: collapse; }
  th { text-align: left; padding: 10px 20px; font-size: 12px; color: var(--muted); text-transform: uppercase; border-bottom: 1px solid var(--border); background: #fafbfc; }
  td { padding: 10px 20px; font-size: 14px; border-bottom: 1px solid #f1f2f6; }
  tr:hover { background: #f8f9ff; cursor: pointer; }
  tr.selected { background: #eef2ff; }
  .num { text-align: right; font-variant-numeric: tabular-nums; }
  .two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }

  /* 趋势 */
  .chart-placeholder { height: 250px; display: flex; align-items: flex-end; gap: 4px; padding: 10px 20px 20px; }
  .bar { flex: 1; background: var(--accent); border-radius: 3px 3px 0 0; min-width: 6px; position: relative; opacity: 0.75; }
  .bar:hover { opacity: 1; }
  .bar .tip { display: none; position: absolute; bottom: 100%; left: 50%; transform: translateX(-50%); background: #2d3436; color: #fff; font-size: 11px; padding: 3px 7px; border-radius: 4px; white-space: nowrap; }
  .bar:hover .tip { display: block; }

  /* 按钮 */
  .btn { padding: 5px 12px; border: none; border-radius: 5px; cursor: pointer; font-size: 12px; margin-right: 4px; }
  .btn-primary { background: var(--accent); color: #fff; }
  .btn-success { background: var(--green); color: #fff; }
  .btn-danger { background: var(--red); color: #fff; }
  .btn-outline { background: #fff; color: var(--accent); border: 1px solid var(--accent); }
  .btn-sm { padding: 3px 8px; font-size: 11px; }

  /* 标签 */
  .tag { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px; font-weight: 500; }
  .tag-ok { background: #e6f9f0; color: #00b894; }
  .tag-err { background: #ffeaea; color: #d63031; }

  /* Toast */
  .toast { position: fixed; top: 20px; right: 20px; padding: 12px 20px; border-radius: 8px; color: #fff; font-size: 14px; z-index: 999; animation: fadeIn 0.3s; box-shadow: 0 4px 12px rgba(0,0,0,0.2); }
  .toast-ok { background: #00b894; }
  .toast-err { background: #d63031; }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(-10px); } to { opacity: 1; transform: translateY(0); } }

  /* Modal */
  .modal-overlay { display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.4); z-index: 998; justify-content: center; align-items: center; }
  .modal-overlay.show { display: flex; }
  .modal { background: #fff; border-radius: 12px; padding: 24px; width: 480px; max-width: 90vw; box-shadow: 0 8px 30px rgba(0,0,0,0.15); }
  .modal h2 { font-size: 18px; margin-bottom: 16px; }
  .modal .field { margin-bottom: 14px; }
  .modal label { display: block; font-size: 13px; color: var(--muted); margin-bottom: 4px; }
  .modal input, .modal select { width: 100%; padding: 8px 12px; border: 1px solid var(--border); border-radius: 6px; font-size: 14px; }
  .modal .actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; }
  .modal .actions button { padding: 8px 18px; border-radius: 6px; border: none; cursor: pointer; font-size: 14px; }
  .toggle-row { display: flex; align-items: center; gap: 10px; }
  .toggle { width: 40px; height: 22px; background: #ccc; border-radius: 11px; position: relative; cursor: pointer; transition: background 0.2s; }
  .toggle.on { background: var(--green); }
  .toggle::after { content: ''; position: absolute; width: 18px; height: 18px; background: #fff; border-radius: 50%; top: 2px; left: 2px; transition: left 0.2s; }
  .toggle.on::after { left: 20px; }

  .empty { text-align: center; padding: 40px; color: var(--muted); }
  .loading { text-align: center; padding: 20px; color: var(--muted); }
  .rate-form { display: flex; gap: 8px; padding: 16px 20px; align-items: center; flex-wrap: wrap; }
  .rate-form input, .rate-form select { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
  .rate-form button { padding: 6px 16px; background: var(--accent); color: #fff; border: none; border-radius: 6px; cursor: pointer; font-size: 13px; }
</style>
</head>
<body>

<div class="header">
  <h1>📊 项目人力成本看板</h1>
  <span class="badge">Phase 1 MVP</span>
</div>

<div class="container">

  <!-- ====== Tab 导航 ====== -->
  <div class="tab-nav">
    <div class="tab-item active" data-tab="dashboard" onclick="switchTab('dashboard')">📊 成本看板</div>
    <div class="tab-item" data-tab="rates" onclick="switchTab('rates')">👥 人员费率</div>
    <div class="tab-item" data-tab="settings" onclick="switchTab('settings')">⚙️ 系统配置</div>
  </div>

  <!-- ====== Tab 1: 成本看板 ====== -->
  <div class="tab-panel active" id="tab-dashboard">

    <!-- 状态筛选条 -->
    <div style="display:flex;align-items:center;gap:12px;margin-bottom:16px;">
      <div style="display:flex;background:var(--card-bg);border-radius:8px;box-shadow:var(--shadow);overflow:hidden;">
        <div class="filter-btn active" data-filter="active" onclick="setFilter('active')" style="padding:8px 20px;cursor:pointer;font-size:14px;font-weight:500;border-bottom:3px solid transparent;transition:all 0.15s;user-select:none;">🟢 进行中</div>
        <div class="filter-btn" data-filter="closed" onclick="setFilter('closed')" style="padding:8px 20px;cursor:pointer;font-size:14px;font-weight:500;border-bottom:3px solid transparent;transition:all 0.15s;user-select:none;">⚫ 已结束</div>
        <div class="filter-btn" data-filter="all" onclick="setFilter('all')" style="padding:8px 20px;cursor:pointer;font-size:14px;font-weight:500;border-bottom:3px solid transparent;transition:all 0.15s;user-select:none;">📋 全部</div>
      </div>
      <span id="filter-summary" style="font-size:13px;color:var(--muted);"></span>
    </div>

    <!-- 筛选条激活样式 -->
    <style>
      .filter-btn.active { color: var(--accent); border-bottom-color: var(--accent); background: #f0f4ff; }
      .filter-btn:hover:not(.active) { color: var(--text); background: #f8f9ff; }
    </style>

    <div class="kpi-row">
      <div class="kpi-card"><div class="label">项目数</div><div class="value" id="kpi-projects">-</div></div>
      <div class="kpi-card"><div class="label">总人力成本 (元)</div><div class="value orange" id="kpi-cost">-</div></div>
      <div class="kpi-card"><div class="label">总利润 (元)</div><div class="value green" id="kpi-profit">-</div></div>
      <div class="kpi-card"><div class="label">总投入工时 (h)</div><div class="value" id="kpi-hours">-</div></div>
    </div>

    <div class="panel">
      <div class="panel-header">📋 项目人力成本总览（点击行查看明细）</div>
      <div id="project-table-loading" class="loading">加载中...</div>
      <table id="project-table" style="display:none;">
        <thead><tr><th>项目名称</th><th class="num">预算 (元)</th><th>状态</th><th class="num">人数</th><th class="num">总工时</th><th class="num">人力成本</th><th class="num">利润</th></tr></thead>
        <tbody id="project-tbody"></tbody>
      </table>
    </div>

    <div class="two-col">
      <div class="panel">
        <div class="panel-header">👤 成员成本明细 <span id="member-title"></span></div>
        <div id="member-empty" class="empty">← 点击上方项目行查看成员明细</div>
        <table id="member-table" style="display:none;">
          <thead><tr><th>姓名</th><th>角色</th><th class="num">费率</th><th class="num">工时</th><th class="num">成本</th></tr></thead>
          <tbody id="member-tbody"></tbody>
        </table>
      </div>
      <div class="panel">
        <div class="panel-header">📈 近30天成本趋势 <span id="trend-title"></span></div>
        <div id="trend-empty" class="empty">← 点击上方项目行查看趋势</div>
        <div id="trend-chart" class="chart-placeholder" style="display:none;"></div>
      </div>
    </div>
  </div>

  <!-- ====== Tab 2: 人员费率 ====== -->
  <div class="tab-panel" id="tab-rates">

    <!-- 角色费率卡片 -->
    <div class="panel">
      <div class="panel-header">
        <span>💳 角色费率（改一次，全局生效）</span>
        <button class="btn btn-primary btn-sm" onclick="showRoleForm()">+ 新增角色</button>
      </div>
      <div id="role-cards" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px;padding:16px 20px;">
        <div class="loading">加载中...</div>
      </div>
      <!-- 新增/编辑角色行 -->
      <div id="role-add-row" style="display:none;padding:0 20px 16px;display:flex;gap:8px;align-items:center;">
        <input type="text" id="new-role-name" placeholder="角色名" style="padding:6px 10px;border:1px solid var(--border);border-radius:6px;width:120px;">
        <input type="number" id="new-role-rate" placeholder="小时费率" style="padding:6px 10px;border:1px solid var(--border);border-radius:6px;width:100px;">
        <button class="btn btn-success btn-sm" onclick="saveRoleRate()">保存</button>
        <button class="btn btn-outline btn-sm" onclick="hideRoleForm()">取消</button>
      </div>
    </div>

    <!-- 人员角色分配 -->
    <div class="panel">
      <div class="panel-header">👤 人员角色分配</div>
      <div class="rate-form">
        <input type="text" id="user-uid" placeholder="用户ID">
        <input type="text" id="user-name" placeholder="姓名">
        <select id="user-role-select"><option value="">选择角色</option></select>
        <button onclick="saveUserRole()">分配角色</button>
      </div>
      <div id="user-role-loading" class="loading">加载中...</div>
      <table id="user-role-table" style="display:none;">
        <thead><tr><th>用户ID</th><th>姓名</th><th>角色</th><th class="num">对应费率 (元/h)</th></tr></thead>
        <tbody id="user-role-tbody"></tbody>
      </table>
    </div>
  </div>

  <!-- ====== Tab 3: 系统配置 ====== -->
  <div class="tab-panel" id="tab-settings">
    <div class="panel">
      <div class="panel-header">
        <span>🔌 数据源管理 <span id="source-count" style="font-weight:400;color:var(--muted);font-size:13px;"></span></span>
        <div style="display:flex;align-items:center;gap:8px;">
          <button class="btn btn-success btn-sm" onclick="syncAllSources()">同步全部</button>
          <button class="btn btn-primary btn-sm" onclick="showModal()">+ 添加数据源</button>
        </div>
      </div>
      <table id="source-table">
        <thead><tr><th>名称</th><th>类型</th><th>地址</th><th>状态</th><th>上次同步</th><th style="width:200px;">操作</th></tr></thead>
        <tbody id="source-tbody"></tbody>
      </table>
      <div id="source-empty" class="empty" style="display:none;">暂无数据源配置，点击"+ 添加数据源"开始</div>
    </div>
  </div>

  <!-- ====== Modal（三个 Tab 共用） ====== -->
  <div class="modal-overlay" id="modal-overlay">
    <div class="modal">
      <h2 id="modal-title">添加数据源</h2>
      <input type="hidden" id="edit-id">
      <div class="field"><label>数据源类型 *</label><select id="form-type" onchange="onTypeChange()"><option value="">加载中...</option></select></div>
      <div class="field"><label>名称 *</label><input type="text" id="form-name" placeholder="如：PingCode 生产环境"></div>
      <div class="field"><label>API 地址</label><input type="text" id="form-url" placeholder="https://open.pingcode.com"></div>
      <div class="field"><label>认证方式</label><select id="form-auth-type" onchange="onTypeChange()"><option value="client_credentials">OAuth2 (Client ID + Secret)</option><option value="api_key">API Key (Bearer Token)</option></select></div>
      <div id="form-auth-fields"></div>
      <div class="field toggle-row"><label style="margin:0;">启用</label><div class="toggle on" id="form-enabled" onclick="this.classList.toggle('on')"></div></div>
      <div class="actions">
        <button onclick="hideModal()" style="background:#eee;color:var(--text);">取消</button>
        <button onclick="saveSourceForm()" style="background:var(--accent);color:#fff;">保存</button>
      </div>
    </div>
  </div>

</div>

<script>
const $ = s => document.querySelector(s);
const fmt = (n, d = 0) => Number(n || 0).toLocaleString("zh-CN", {minFractionDigits: d, maxFractionDigits: d});
const fmtMoney = n => fmt(n, 2);

// ============== Tab 切换 ==============
const loaded = {};

function switchTab(name) {
  document.querySelectorAll('.tab-item').forEach(el => el.classList.remove('active'));
  document.querySelectorAll('.tab-panel').forEach(el => el.classList.remove('active'));
  document.querySelector(`.tab-item[data-tab="${name}"]`).classList.add('active');
  document.getElementById(`tab-${name}`).classList.add('active');

  if (!loaded[name]) {
    loaded[name] = true;
    if (name === 'dashboard') loadDashboard();
    else if (name === 'rates') loadRatesTab();
    else if (name === 'settings') loadSources();
  }
}

// ============== Toast ==============
function toast(msg, ok) {
  ok = ok !== false;
  const el = document.createElement('div');
  el.className = 'toast ' + (ok ? 'toast-ok' : 'toast-err');
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(function() { el.remove(); }, 3000);
}

function escHtml(s) { const d = document.createElement('div'); d.textContent = s; return d.innerHTML; }

// ============== Tab 1: 成本看板 ==============
var currentFilter = 'active';

function setFilter(f) {
  currentFilter = f;
  document.querySelectorAll('.filter-btn').forEach(function(el) { el.classList.remove('active'); });
  document.querySelector('.filter-btn[data-filter="' + f + '"]').classList.add('active');
  loadDashboard();
}

async function loadDashboard() {
  var summary = await fetch('/api/projects/summary').then(function(r) { return r.json(); });
  if (currentFilter === 'active') {
    $('#filter-summary').textContent = '已结束: ' + summary.closed.count + '个项目, ' + fmtMoney(summary.closed.cost) + '元';
  } else if (currentFilter === 'closed') {
    $('#filter-summary').textContent = '进行中: ' + summary.active.count + '个项目, ' + fmtMoney(summary.active.cost) + '元';
  } else {
    $('#filter-summary').textContent = '进行中 ' + summary.active.count + ' + 已结束 ' + summary.closed.count;
  }
  var statusParam = currentFilter === 'all' ? '' : '?status=' + currentFilter;
  var projects = await fetch('/api/projects' + statusParam).then(function(r) { return r.json(); });
  renderKPIs(projects);
  renderProjectTable(projects);
}

function renderKPIs(projects) {
  $('#kpi-projects').textContent = projects.length;
  var totalHours = projects.reduce(function(s, p) { return s + p.total_hours; }, 0);
  $('#kpi-hours').textContent = fmt(totalHours, 1);
  var totalCost = projects.reduce(function(s, p) { return s + p.total_labor_cost; }, 0);
  $('#kpi-cost').textContent = fmtMoney(totalCost);
  // 只统计有预算的项目利润
  var totalProfit = projects.reduce(function(s, p) { return s + (p.budget ? (p.budget - p.total_labor_cost) : 0); }, 0);
  var el = $('#kpi-profit');
  el.textContent = fmtMoney(totalProfit);
  el.className = 'value ' + (totalProfit >= 0 ? 'green' : 'orange');
}

function renderProjectTable(projects) {
  $('#project-table-loading').style.display = 'none';
  $('#project-table').style.display = '';
  $('#project-tbody').innerHTML = projects.map(function(p) {
    var profit = p.budget ? (p.budget - p.total_labor_cost) : null;
    var profitCls = profit !== null ? (profit >= 0 ? 'color:var(--green);' : 'color:var(--red);') : 'color:var(--muted);';
    var profitText = profit !== null ? fmtMoney(profit) : '-';
    return '<tr data-pid="' + p.pingcode_project_id + '">' +
      '<td onclick="selectProject(\'' + p.pingcode_project_id + '\')">' + escHtml(p.project_name) + '</td>' +
      '<td class="num" onclick="editBudget(event, \'' + p.pingcode_project_id + '\', ' + (p.budget || 0) + ')" style="cursor:pointer;" title="点击编辑预算">' + (p.budget ? fmtMoney(p.budget) : '<span style="color:var(--muted);">设置</span>') + '</td>' +
      '<td onclick="selectProject(\'' + p.pingcode_project_id + '\')">' + (p.status === 'active' ? '🟢 进行中' : '⚫ 已结束') + '</td>' +
      '<td class="num" onclick="selectProject(\'' + p.pingcode_project_id + '\')">' + p.member_count + '</td>' +
      '<td class="num" onclick="selectProject(\'' + p.pingcode_project_id + '\')">' + fmt(p.total_hours, 1) + '</td>' +
      '<td class="num" onclick="selectProject(\'' + p.pingcode_project_id + '\')"><strong>' + fmtMoney(p.total_labor_cost) + '</strong></td>' +
      '<td class="num" onclick="selectProject(\'' + p.pingcode_project_id + '\')"><strong style="' + profitCls + '">' + profitText + '</strong></td></tr>';
  }).join("");
}

function editBudget(e, pid, currentBudget) {
  e.stopPropagation();
  var newBudget = prompt('输入项目预算（元）:', currentBudget || '');
  if (newBudget === null) return;
  var val = parseFloat(newBudget);
  if (isNaN(val) || val < 0) { toast('请输入有效的预算金额', false); return; }
  fetch('/api/projects/' + pid + '/budget', {
    method: 'PUT',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({budget: val})
  }).then(function(r) { return r.json(); }).then(function(resp) {
    if (resp.ok) { toast('预算已更新'); loadDashboard(); }
    else { toast('更新失败', false); }
  });
}

async function selectProject(pid) {
  document.querySelectorAll('#project-tbody tr').forEach(function(tr) { tr.classList.remove('selected'); });
  var row = document.querySelector('tr[data-pid="' + pid + '"]');
  if (row) row.classList.add('selected');
  var members = await fetch('/api/projects/' + pid + '/members').then(function(r) { return r.json(); });
  renderMembers(members, pid);
  var trend = await fetch('/api/projects/' + pid + '/trend?days=30').then(function(r) { return r.json(); });
  renderTrend(trend, pid);
}

function renderMembers(members, pid) {
  if (!members.length) { $('#member-empty').style.display = ''; $('#member-table').style.display = 'none'; return; }
  $('#member-empty').style.display = 'none'; $('#member-table').style.display = '';
  $('#member-title').textContent = ' — ' + pid;
  $('#member-tbody').innerHTML = members.map(function(m) {
    return '<tr><td>' + escHtml(m.user_name) + '</td><td>' + escHtml(m.role) + '</td>' +
      '<td class="num">' + fmt(m.hourly_rate, 0) + '</td><td class="num">' + fmt(m.total_hours, 1) + '</td>' +
      '<td class="num"><strong>' + fmtMoney(m.labor_cost) + '</strong></td></tr>';
  }).join("");
}

function renderTrend(trend, pid) {
  if (!trend.length) { $('#trend-empty').style.display = ''; $('#trend-chart').style.display = 'none'; return; }
  $('#trend-empty').style.display = 'none'; $('#trend-chart').style.display = 'flex';
  $('#trend-title').textContent = ' — ' + pid;
  var maxCost = Math.max.apply(null, trend.map(function(t) { return t.daily_cost; })) || 1;
  $('#trend-chart').innerHTML = trend.map(function(t) {
    var pct = (t.daily_cost / maxCost * 100).toFixed(1);
    return '<div class="bar" style="height:' + pct + '%"><span class="tip">' + t.work_date + '<br>' + fmtMoney(t.daily_cost) + ' 元 / ' + fmt(t.daily_hours, 1) + 'h</span></div>';
  }).join("");
}

// ============== Tab 2: 人员费率（角色模型） ==============
async function loadRatesTab() {
  // 加载角色费率
  var roleRates = await fetch('/api/role-rates').then(function(r) { return r.json(); });
  renderRoleCards(roleRates);
  // 加载人员角色
  var userRoles = await fetch('/api/user-roles').then(function(r) { return r.json(); });
  renderUserRoleTable(userRoles);
  // 更新下拉选项
  updateRoleSelect(roleRates);
}

function renderRoleCards(roles) {
  var container = $('#role-cards');
  if (!roles.length) {
    container.innerHTML = '<div class="empty" style="grid-column:1/-1;">暂无角色，点击"+ 新增角色"</div>';
    return;
  }
  container.innerHTML = roles.map(function(r) {
    return '<div style="background:#f8f9ff;border:1px solid var(--border);border-radius:8px;padding:14px;text-align:center;">' +
      '<div style="font-size:13px;color:var(--muted);margin-bottom:4px;">' + escHtml(r.role) + '</div>' +
      '<div style="font-size:24px;font-weight:700;color:var(--accent);margin-bottom:6px;">' + fmt(r.hourly_rate) + '</div>' +
      '<div style="font-size:11px;color:var(--muted);">元/小时</div>' +
      '<div style="margin-top:8px;">' +
        '<button class="btn btn-outline btn-sm" onclick="editRoleRate(\'' + escHtml(r.role).replace(/'/g,"\\'") + '\',' + r.hourly_rate + ')">编辑</button>' +
        '<button class="btn btn-danger btn-sm" onclick="deleteRoleRate(\'' + escHtml(r.role).replace(/'/g,"\\'") + '\')">删除</button>' +
      '</div></div>';
  }).join("");
}

function updateRoleSelect(roles) {
  var sel = $('#user-role-select');
  var current = sel.value;
  sel.innerHTML = '<option value="">选择角色</option>' +
    roles.map(function(r) { return '<option value="' + escHtml(r.role) + '">' + escHtml(r.role) + ' (' + fmt(r.hourly_rate) + '元/h)</option>'; }).join("");
  sel.value = current;
}

function showRoleForm(roleName, roleRate) {
  $('#new-role-name').value = roleName || '';
  $('#new-role-rate').value = roleRate || '';
  $('#role-add-row').style.display = 'flex';
  $('#new-role-name').focus();
}

function hideRoleForm() {
  $('#role-add-row').style.display = 'none';
  $('#new-role-name').value = '';
  $('#new-role-rate').value = '';
}

function editRoleRate(role, rate) { showRoleForm(role, rate); }

async function saveRoleRate() {
  var role = $('#new-role-name').value.trim(), rate = parseFloat($('#new-role-rate').value);
  if (!role || isNaN(rate)) { toast('请填写角色名和费率', false); return; }
  await fetch('/api/role-rates', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ role: role, hourly_rate: rate }) });
  hideRoleForm();
  loadRatesTab();
  toast('角色费率已保存');
}

async function deleteRoleRate(role) {
  if (!confirm('确定删除角色 "' + role + '"？（仅当无人员使用此角色时才能删除）')) return;
  var resp = await fetch('/api/role-rates/' + encodeURIComponent(role), { method: 'DELETE' }).then(function(r) { return r.json(); });
  if (resp.ok) { toast('已删除'); loadRatesTab(); }
  else { toast(resp.error || '删除失败', false); }
}

function renderUserRoleTable(users) {
  $('#user-role-loading').style.display = 'none';
  $('#user-role-table').style.display = '';
  $('#user-role-tbody').innerHTML = users.map(function(u) {
    return '<tr><td>' + u.user_id + '</td><td>' + escHtml(u.user_name) + '</td>' +
      '<td>' + escHtml(u.role) + '</td><td class="num">' + fmt(u.hourly_rate) + '</td></tr>';
  }).join("");
}

async function saveUserRole() {
  var uid = $('#user-uid').value.trim(), name = $('#user-name').value.trim(), role = $('#user-role-select').value;
  if (!uid || !name || !role) { toast('请填写用户ID、姓名并选择角色', false); return; }
  await fetch('/api/user-roles', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ user_id: uid, user_name: name, role: role }) });
  loadRatesTab();
  $('#user-uid').value = ''; $('#user-name').value = '';
  toast('角色已分配');
}

// ============== Tab 3: 系统配置 ==============
var sourceTypes = [];

async function loadSourceTypes() {
  try {
    sourceTypes = await fetch('/api/sources/types').then(function(r) { return r.json(); });
    $('#form-type').innerHTML = sourceTypes.map(function(t) { return '<option value="' + t.type + '">' + t.label + ' - ' + t.description + '</option>'; }).join('');
    onTypeChange();
  } catch(e) { toast('加载连接器类型失败', false); }
}

function onTypeChange() {
  var authType = $('#form-auth-type').value;
  if (authType === 'api_key') {
    $('#form-auth-fields').innerHTML = '<div class="field"><label>API Key (Bearer Token)</label><input type="password" id="form-api-key" placeholder="直接粘贴访问令牌"></div>';
  } else {
    $('#form-auth-fields').innerHTML = '<div class="field"><label>Client ID</label><input type="text" id="form-client-id" placeholder="从 PingCode 后台 → 应用 → 凭据管理"></div><div class="field"><label>Client Secret</label><input type="password" id="form-client-secret" placeholder="从 PingCode 后台 → 应用 → 凭据管理"></div>';
  }
}

function showModal(sourceData) {
  loadSourceTypes();
  if (sourceData) {
    $('#modal-title').textContent = '编辑数据源';
    $('#edit-id').value = sourceData.id;
    $('#form-name').value = sourceData.name || '';
    $('#form-url').value = sourceData.base_url || '';
    $('#form-type').value = sourceData.source_type || 'pingcode';
    $('#form-auth-type').value = sourceData.auth_type || 'client_credentials';
    if (sourceData.is_enabled) $('#form-enabled').classList.add('on'); else $('#form-enabled').classList.remove('on');
    onTypeChange();
    setTimeout(function() {
      var ak = $('#form-api-key'); if (ak) ak.placeholder = '留空则不修改';
      var cid = $('#form-client-id'); if (cid) cid.placeholder = '留空则不修改';
      var cid = $('#form-client-id'); if (cid) cid.placeholder = '留空则不修改';
    }, 50);
  } else {
    $('#modal-title').textContent = '添加数据源';
    $('#edit-id').value = '';
    $('#form-name').value = '';
    $('#form-url').value = 'https://open.pingcode.com';
    $('#form-type').value = 'pingcode';
    $('#form-auth-type').value = 'client_credentials';
    $('#form-enabled').classList.add('on');
    onTypeChange();
  }
  $('#modal-overlay').classList.add('show');
}

function hideModal() { $('#modal-overlay').classList.remove('show'); }

async function saveSourceForm() {
  var id = $('#edit-id').value;
  var type = $('#form-type').value, name = $('#form-name').value.trim(), url = $('#form-url').value.trim();
  var authType = $('#form-auth-type').value, enabled = $('#form-enabled').classList.contains('on');
  if (!name || !type) { toast('请填写名称和类型', false); return; }
  var authConfig = {};
  if (authType === 'api_key') {
    var akEl = $('#form-api-key');
    if (akEl && akEl.value) authConfig.api_key = akEl.value.trim();
  } else {
    var cidEl = $('#form-client-id'), csEl = $('#form-client-secret');
    if (cidEl && cidEl.value) authConfig.client_id = cidEl.value.trim();
    if (csEl && csEl.value) authConfig.client_secret = csEl.value.trim();
  }
  var body = { id: id ? parseInt(id) : null, source_type: type, name: name, base_url: url, auth_type: authType, auth_config: authConfig, is_enabled: enabled };
  var resp = await fetch('/api/sources', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) }).then(function(r) { return r.json(); });
  if (resp.ok) { toast(id ? '数据源已更新' : '数据源已添加'); hideModal(); loadSources(); }
  else { toast(resp.error || '保存失败', false); }
}

// 数据源缓存（避免 inline JSON 导致的 HTML 属性断裂）
var sourcesCache = {};

async function loadSources() {
  var sources = await fetch('/api/sources').then(function(r) { return r.json(); });
  sourcesCache = {};
  sources.forEach(function(s) { sourcesCache[s.id] = s; });
  renderSourceTable(sources);
}

function renderSourceTable(sources) {
  var tbody = $('#source-tbody'), empty = $('#source-empty');
  $('#source-count').textContent = '(' + sources.length + ')';
  if (!sources.length) { tbody.innerHTML = ''; empty.style.display = ''; return; }
  empty.style.display = 'none';
  tbody.innerHTML = sources.map(function(s) {
    var statusTag = s.is_enabled ? '<span class="tag tag-ok">已启用</span>' : '<span class="tag tag-err">已停用</span>';
    var lastSync = s.last_synced_at ? s.last_synced_at.substring(0, 16).replace('T', ' ') : '-';
    return '<tr><td><strong>' + escHtml(s.name) + '</strong></td><td>' + escHtml(s.source_type) + '</td>' +
      '<td style="font-size:12px;color:var(--muted);">' + escHtml(s.base_url || '-') + '</td><td>' + statusTag + '</td>' +
      '<td style="font-size:12px;">' + lastSync + '</td>' +
      '<td><button class="btn btn-success btn-sm" onclick="syncSource(' + s.id + ')">同步</button> ' +
      '<button class="btn btn-outline btn-sm" onclick="editSourceById(' + s.id + ')">编辑</button> ' +
      '<button class="btn btn-danger btn-sm" onclick="deleteSource(' + s.id + ')">删除</button></td></tr>';
  }).join("");
}

function editSourceById(id) {
  var s = sourcesCache[id];
  if (s) showModal(s);
  else toast('数据源数据丢失，请刷新页面', false);
}

async function syncSource(id) {
  toast('正在同步...');
  var resp = await fetch('/api/sources/' + id + '/sync', { method: 'POST' }).then(function(r) { return r.json(); });
  if (resp.ok) { toast('同步完成: ' + (resp.projects || 0) + ' 项目, ' + (resp.worklogs || 0) + ' 条工时'); loadSources(); loadDashboard(); }
  else { toast(resp.error || '同步失败', false); }
}

async function syncAllSources() {
  toast('正在同步全部数据源...');
  var resp = await fetch('/api/sources/sync-all', { method: 'POST' }).then(function(r) { return r.json(); });
  if (resp.ok) {
    var ok = resp.results.filter(function(r) { return r.status === 'ok' || r.status === 'demo'; }).length;
    toast('同步完成: ' + ok + '/' + resp.results.length + ' 个成功');
    loadSources(); loadDashboard();
  } else { toast('同步失败', false); }
}

async function deleteSource(id) {
  if (!confirm('确定要删除此数据源？关联的项目和工时数据也会被清除。')) return;
  var resp = await fetch('/api/sources/' + id, { method: 'DELETE' }).then(function(r) { return r.json(); });
  if (resp.ok) { toast('已删除 (' + resp.projects_deleted + ' 项目, ' + resp.worklogs_deleted + ' 条工时)'); loadSources(); loadDashboard(); }
  else { toast('删除失败', false); }
}

// ============== 启动 ==============
switchTab('dashboard');
$('#modal-overlay').addEventListener('click', function(e) { if (e.target === this) hideModal(); });
</script>
</body>
</html>"""


@app.route("/")
def index():
    return DASHBOARD_HTML


if __name__ == "__main__":
    init_db()
    print("[APP] 启动看板 → http://127.0.0.1:5000")
    app.run(host="0.0.0.0", port=5000, debug=False)
