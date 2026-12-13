"""三项必做工具：真实读写 SQLite，并做严格参数校验。

工具清单（与实验指导书 4.3 一致）：
1. get_assignments(course?, due_before?)
2. get_tasks(status?, course?)
3. create_task(title, course, due_at, priority)
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

from . import config
from .db import connect

VALID_PRIORITIES = ("高", "中", "低")
VALID_TASK_STATUS = ("待完成", "进行中", "已完成")


class ToolValidationError(ValueError):
    """工具参数不合法。"""


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_assignments",
            "description": (
                "查询 SQLite 中真实的课程作业记录（只读）。"
                "可按课程、截止日期上限过滤；返回结构化 JSON。"
                "禁止编造数据库中不存在的作业。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "course": {
                        "type": "string",
                        "description": "课程名，可选，例如：数据结构、数据库原理、软件工程、操作系统",
                    },
                    "due_before": {
                        "type": "string",
                        "description": "截止日期上限，可选，格式 YYYY-MM-DD（含当天）",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_tasks",
            "description": (
                "查询用户已有的待办任务（只读），可按状态和课程过滤。"
                "生成计划或创建任务前应先调用，避免重复建议。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": list(VALID_TASK_STATUS),
                        "description": "任务状态，可选",
                    },
                    "course": {
                        "type": "string",
                        "description": "课程名，可选",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_task",
            "description": (
                "创建一条待办任务。必须已获得用户明确确认。"
                "参数会再次校验；同名、同课程、同截止日期的未完成任务会被判为重复。"
                "返回真实写入后的任务 ID。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "任务名称，1—100 字"},
                    "course": {"type": "string", "description": "所属课程，1—60 字"},
                    "due_at": {"type": "string", "description": "截止日期，格式 YYYY-MM-DD"},
                    "priority": {
                        "type": "string",
                        "enum": list(VALID_PRIORITIES),
                        "description": "优先级，默认“中”",
                    },
                },
                "required": ["title", "course", "due_at"],
            },
        },
    },
]


def _clean_text(value, field: str, min_len: int, max_len: int) -> str:
    if value is None:
        raise ToolValidationError(f"缺少必填参数 {field}")
    text = str(value).strip()
    if len(text) < min_len:
        raise ToolValidationError(f"{field} 不能为空")
    if len(text) > max_len:
        raise ToolValidationError(f"{field} 长度不能超过 {max_len} 字")
    return text


def _parse_date(value, field: str = "due_at") -> str:
    if value is None:
        raise ToolValidationError(f"缺少必填参数 {field}")
    text = str(value).strip()
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ToolValidationError(
            f"{field} 必须是合法的 YYYY-MM-DD 日期，收到：{text!r}"
        ) from exc
    # 拒绝 2026-1-1、2026-13-45 等不规范或非法写法
    if parsed.strftime("%Y-%m-%d") != text:
        raise ToolValidationError(
            f"{field} 必须是合法的 YYYY-MM-DD 日期，收到：{text!r}"
        )
    return parsed.isoformat()


def _optional_text(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalize_create_args(args: dict) -> dict:
    """校验并规范化 create_task 参数（不写库）。"""
    if not isinstance(args, dict):
        raise ToolValidationError("create_task 参数必须是对象")
    title = _clean_text(args.get("title"), "title", 1, 100)
    course = _clean_text(args.get("course"), "course", 1, 60)
    due_at = _parse_date(args.get("due_at"), "due_at")
    priority = str(args.get("priority") or "中").strip()
    if priority not in VALID_PRIORITIES:
        raise ToolValidationError(
            f"priority 只能是 {'/'.join(VALID_PRIORITIES)}，收到：{priority!r}"
        )
    return {"title": title, "course": course, "due_at": due_at, "priority": priority}


def find_duplicate_task(args: dict, db_path: str | Path | None = None):
    """查找同名称、同课程、同截止日期且未完成的任务。"""
    conn = connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT id, title, course, due_at, priority, status
            FROM tasks
            WHERE title = ? AND course = ? AND due_at = ? AND status != '已完成'
            ORDER BY id LIMIT 1
            """,
            (args["title"], args["course"], args["due_at"]),
        ).fetchone()
    finally:
        conn.close()
    return dict(row) if row else None


def get_assignments(
    course: str | None = None,
    due_before: str | None = None,
    db_path: str | Path | None = None,
) -> dict:
    args: list = []
    sql = (
        "SELECT id, course, title, description, due_at, status "
        "FROM assignments WHERE 1=1"
    )
    course = _optional_text(course)
    if course:
        sql += " AND course LIKE ?"
        args.append(f"%{course}%")
    if due_before is not None and str(due_before).strip():
        sql += " AND due_at <= ?"
        args.append(_parse_date(due_before, "due_before"))
    sql += " ORDER BY due_at ASC, id ASC"

    conn = connect(db_path)
    try:
        rows = [dict(row) for row in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()
    return {
        "ok": True,
        "tool": "get_assignments",
        "count": len(rows),
        "items": rows,
        "filters": {"course": course, "due_before": due_before or None},
    }


def get_tasks(
    status: str | None = None,
    course: str | None = None,
    db_path: str | Path | None = None,
) -> dict:
    args: list = []
    sql = (
        "SELECT id, title, course, description, due_at, priority, status, "
        "created_at, updated_at FROM tasks WHERE 1=1"
    )
    status = _optional_text(status)
    if status:
        if status not in VALID_TASK_STATUS:
            raise ToolValidationError(
                f"status 只能是 {'/'.join(VALID_TASK_STATUS)}，收到：{status!r}"
            )
        sql += " AND status = ?"
        args.append(status)
    course = _optional_text(course)
    if course:
        sql += " AND course LIKE ?"
        args.append(f"%{course}%")
    sql += " ORDER BY due_at ASC, id ASC"

    conn = connect(db_path)
    try:
        rows = [dict(row) for row in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()
    return {
        "ok": True,
        "tool": "get_tasks",
        "count": len(rows),
        "items": rows,
        "filters": {"status": status, "course": course},
    }


def create_task(
    title: str,
    course: str,
    due_at: str,
    priority: str = "中",
    allow_duplicate: bool = False,
    db_path: str | Path | None = None,
) -> dict:
    clean = normalize_create_args(
        {"title": title, "course": course, "due_at": due_at, "priority": priority}
    )
    existing = find_duplicate_task(clean, db_path)
    if existing and not allow_duplicate:
        return {
            "ok": False,
            "tool": "create_task",
            "error_code": "duplicate_task",
            "error": (
                f"已存在相同名称、课程和截止日期的未完成任务（ID {existing['id']}，"
                f"状态 {existing['status']}），已阻止重复创建。"
            ),
            "duplicate_task": existing,
        }

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = connect(db_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO tasks
                (title, course, description, due_at, priority, status, created_at, updated_at)
            VALUES (?, ?, '', ?, ?, '待完成', ?, ?)
            """,
            (clean["title"], clean["course"], clean["due_at"], clean["priority"], now, now),
        )
        conn.commit()
        task_id = cursor.lastrowid
        row = conn.execute(
            "SELECT id, title, course, due_at, priority, status, created_at "
            "FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    except sqlite3.Error as exc:
        conn.rollback()
        raise ToolValidationError(f"数据库写入失败：{exc}") from exc
    finally:
        conn.close()
    return {
        "ok": True,
        "tool": "create_task",
        "task_id": task_id,
        "task": dict(row),
        "message": f"任务已写入数据库，ID={task_id}",
    }


def execute_tool(name: str, args: dict | None, db_path: str | Path | None = None) -> dict:
    """统一工具入口：按白名单过滤参数、捕获异常、返回结构化结果。

    注意：外部（含大模型）传入的参数里即使包含 allow_duplicate 也会被忽略，
    重复任务无法借此绕过。
    """
    args = args if isinstance(args, dict) else {}
    try:
        if name == "get_assignments":
            return get_assignments(
                course=args.get("course"),
                due_before=args.get("due_before"),
                db_path=db_path,
            )
        if name == "get_tasks":
            return get_tasks(
                status=args.get("status"),
                course=args.get("course"),
                db_path=db_path,
            )
        if name == "create_task":
            clean = normalize_create_args(
                {
                    "title": args.get("title"),
                    "course": args.get("course"),
                    "due_at": args.get("due_at"),
                    "priority": args.get("priority") or "中",
                }
            )
            return create_task(db_path=db_path, **clean)
        return {
            "ok": False,
            "tool": name,
            "error_code": "unknown_tool",
            "error": f"未知工具：{name}",
        }
    except ToolValidationError as exc:
        return {
            "ok": False,
            "tool": name,
            "error_code": "invalid_arguments",
            "error": str(exc),
        }
    except Exception as exc:  # 工具层兜底，避免异常直接抛给界面
        return {
            "ok": False,
            "tool": name,
            "error_code": "tool_error",
            "error": f"{type(exc).__name__}: {exc}",
        }
