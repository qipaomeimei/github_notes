"""SQLite 访问层：连接、概览统计。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from . import config


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or config.DATABASE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def overview(db_path: str | Path | None = None) -> dict:
    """给 Web 侧边栏用的数据库概览。"""
    conn = connect(db_path)
    try:
        a_total = conn.execute("SELECT COUNT(*) FROM assignments").fetchone()[0]
        a_unfinished = conn.execute(
            "SELECT COUNT(*) FROM assignments WHERE status = '未完成'"
        ).fetchone()[0]
        t_total = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        by_status = {
            row["status"]: row["n"]
            for row in conn.execute(
                "SELECT status, COUNT(*) AS n FROM tasks GROUP BY status"
            ).fetchall()
        }
        assignments = [
            dict(row)
            for row in conn.execute(
                "SELECT id, course, title, due_at, status FROM assignments ORDER BY due_at"
            ).fetchall()
        ]
        tasks = [
            dict(row)
            for row in conn.execute(
                "SELECT id, title, course, due_at, priority, status FROM tasks ORDER BY due_at, id"
            ).fetchall()
        ]
    finally:
        conn.close()
    return {
        "assignments": {"total": a_total, "unfinished": a_unfinished},
        "tasks": {
            "total": t_total,
            "completed": by_status.get("已完成", 0),
            "doing": by_status.get("进行中", 0),
            "pending": by_status.get("待完成", 0),
        },
        "assignment_list": assignments,
        "task_list": tasks,
    }
