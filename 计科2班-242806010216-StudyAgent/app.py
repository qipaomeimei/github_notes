"""StudyAgent 轻量 Web 入口：Flask + 原生前端。

启动：
    python app.py
访问：
    http://127.0.0.1:5000
"""
from __future__ import annotations

import uuid

from flask import Flask, jsonify, render_template, request

from database import init_db
from study_agent import StudyAgent
from study_agent import config, db

app = Flask(__name__)
app.json.ensure_ascii = False

_AGENT = StudyAgent()
_SESSIONS: dict[str, object] = {}
MAX_SESSIONS = 200

# 首次运行时自动建库并写入附录 C.1 样本数据
if not config.DATABASE_PATH.exists():
    init_db.initialize(config.DATABASE_PATH)


@app.get("/")
def index():
    return render_template(
        "index.html",
        base_date=config.get_base_date().isoformat(),
        llm_configured=config.llm_enabled(),
        model=config.LLM_MODEL,
    )


@app.get("/api/overview")
def overview():
    return jsonify(
        {
            "stats": db.overview(),
            "today": config.get_base_date().isoformat(),
            "mode": "llm" if config.llm_enabled() else "offline",
            "mode_label": "在线大模型" if config.llm_enabled() else "离线规划器",
            "model": config.LLM_MODEL if config.llm_enabled() else "未配置（离线规划器）",
        }
    )


def _session_id(data: dict) -> str:
    raw = str(data.get("session_id") or "").strip()
    return raw if 8 <= len(raw) <= 64 else uuid.uuid4().hex


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    message = str(data.get("message") or "")
    sid = _session_id(data)
    session = _SESSIONS.get(sid)
    if session is None:
        if len(_SESSIONS) >= MAX_SESSIONS:
            _SESSIONS.clear()
        session = _AGENT.new_session()
        session.id = sid
        _SESSIONS[sid] = session
    result = _AGENT.chat(session, message)
    result["session_id"] = sid
    return jsonify(result)


@app.post("/api/confirm")
def confirm():
    data = request.get_json(silent=True) or {}
    sid = _session_id(data)
    session = _SESSIONS.get(sid)
    if session is None:
        return jsonify({"error": "会话不存在，请刷新页面后重试。"}), 404
    action_ids = data.get("action_ids")
    if action_ids is not None and not isinstance(action_ids, list):
        action_ids = None
    result = _AGENT.confirm(
        session, approve=bool(data.get("approve", True)), action_ids=action_ids
    )
    result["session_id"] = sid
    return jsonify(result)


@app.post("/api/reset")
def reset():
    data = request.get_json(silent=True) or {}
    sid = _session_id(data)
    session = _SESSIONS.get(sid)
    if session is not None:
        _AGENT.reset_session(session)
    return jsonify(
        {
            "ok": True,
            "session_id": sid,
            "stats": db.overview(),
            "today": config.get_base_date().isoformat(),
        }
    )


@app.get("/api/health")
def health():
    stats = db.overview()
    return jsonify(
        {
            "ok": True,
            "database": str(config.DATABASE_PATH),
            "database_exists": config.DATABASE_PATH.exists(),
            "llm_configured": config.llm_enabled(),
            "base_date": config.get_base_date().isoformat(),
            "assignments": stats["assignments"]["total"],
            "tasks": stats["tasks"]["total"],
        }
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
