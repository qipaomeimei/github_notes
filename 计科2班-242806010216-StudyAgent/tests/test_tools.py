"""工具层单元测试：真实 SQLite 读写、参数校验与重复防护。"""
from __future__ import annotations

import pytest

from database.init_db import initialize
from study_agent import tools


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "test.db"
    initialize(path)
    return path


def test_seed_counts(db):
    assignments = tools.execute_tool("get_assignments", {}, db)
    tasks = tools.execute_tool("get_tasks", {}, db)
    assert assignments["ok"] and assignments["count"] == 4
    assert tasks["ok"] and tasks["count"] == 4


def test_get_assignments_filters(db):
    by_course = tools.execute_tool("get_assignments", {"course": "数据结构"}, db)
    assert by_course["count"] == 1
    assert by_course["items"][0]["title"] == "链表实验报告"

    before = tools.execute_tool("get_assignments", {"due_before": "2026-11-15"}, db)
    assert before["count"] == 3

    missing = tools.execute_tool("get_assignments", {"course": "量子编程"}, db)
    assert missing["ok"] and missing["count"] == 0


def test_get_tasks_filters(db):
    high = tools.execute_tool("get_tasks", {"course": "数据结构"}, db)
    assert high["count"] == 1

    done = tools.execute_tool("get_tasks", {"status": "已完成"}, db)
    assert done["count"] == 1
    assert done["items"][0]["title"] == "SQL综合练习第2章"

    invalid = tools.execute_tool("get_tasks", {"status": "已完成全部"}, db)
    assert invalid["ok"] is False
    assert invalid["error_code"] == "invalid_arguments"


def test_create_task_success(db):
    before = tools.execute_tool("get_tasks", {}, db)["count"]
    result = tools.execute_tool(
        "create_task",
        {
            "title": "数据结构复习",
            "course": "数据结构",
            "due_at": "2026-11-14",
            "priority": "高",
        },
        db,
    )
    assert result["ok"] is True
    assert result["task_id"] > 0
    after = tools.execute_tool("get_tasks", {}, db)["count"]
    assert after == before + 1


@pytest.mark.parametrize(
    "due_at", ["2026-13-45", "2026-02-30", "2026/11/10", "", "明天"]
)
def test_create_task_rejects_invalid_dates(db, due_at):
    before = tools.execute_tool("get_tasks", {}, db)["count"]
    result = tools.execute_tool(
        "create_task",
        {"title": "无效日期", "course": "数据结构", "due_at": due_at},
        db,
    )
    assert result["ok"] is False
    assert result["error_code"] == "invalid_arguments"
    assert tools.execute_tool("get_tasks", {}, db)["count"] == before


def test_create_task_rejects_missing_fields(db):
    result = tools.execute_tool(
        "create_task", {"title": "", "course": "数据结构", "due_at": "2026-11-14"}, db
    )
    assert result["ok"] is False
    assert "title" in result["error"]


def test_duplicate_task_prevented(db):
    payload = {
        "title": "软件工程作业",
        "course": "软件工程",
        "due_at": "2026-11-13",
        "priority": "中",
    }
    first = tools.execute_tool("create_task", payload, db)
    assert first["ok"] is True

    before = tools.execute_tool("get_tasks", {}, db)["count"]
    second = tools.execute_tool("create_task", payload, db)
    assert second["ok"] is False
    assert second["error_code"] == "duplicate_task"
    assert tools.execute_tool("get_tasks", {}, db)["count"] == before


def test_unknown_tool_is_rejected(db):
    result = tools.execute_tool("delete_task", {"id": 1}, db)
    assert result["ok"] is False
    assert result["error_code"] == "unknown_tool"
