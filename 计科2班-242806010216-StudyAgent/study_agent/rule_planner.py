"""离线确定性规划器。

用途：
- 未配置 LLM_API_KEY 时，保证系统仍可演示“真实工具调用 + 用户确认 + 写库”；
- 作为 20 例评估的可复现执行后端（工具仍然是真实 SQLite 读写，不伪造结果）。
说明：它替代的是“由大模型选择工具”的决策环节，工具执行、参数校验、
确认门禁与数据库写入全部走正式代码路径。
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from . import tools

KNOWN_COURSES = ("数据结构", "数据库原理", "软件工程", "操作系统")
WEEKDAY_CN = ("一", "二", "三", "四", "五", "六", "日")


def week_range(today: date) -> tuple[date, date]:
    """返回“下周”的周一与周日。"""
    monday = today + timedelta(days=7 - today.weekday())
    return monday, monday + timedelta(days=6)


def _extract_course(message: str):
    for course in KNOWN_COURSES:
        if course in message:
            return course
    quoted = re.search(r"[“\"']([^”\"']{2,20})[”\"']", message)
    if quoted:
        return quoted.group(1).strip()
    return None


def _extract_date(message: str, today: date):
    """返回 (ISO 日期 | None, 错误信息 | None, 是否出现显式日期)。"""
    match = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", message)
    if match:
        raw = match.group(0)
        try:
            parsed = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None, f"“{raw}”不是合法日期", True
        return parsed.isoformat(), None, True

    match = re.search(r"(\d{1,2})月(\d{1,2})日", message)
    if match:
        raw = match.group(0)
        try:
            parsed = date(today.year, int(match.group(1)), int(match.group(2)))
        except ValueError:
            return None, f"“{raw}”不是合法日期", True
        return parsed.isoformat(), None, True

    for word, delta in (("今天", 0), ("明天", 1), ("后天", 2)):
        if word in message:
            return (today + timedelta(days=delta)).isoformat(), None, True

    return None, None, False


def _fmt_hours(value: float) -> str:
    return f"{value:g}"


def _is_delete(message: str) -> bool:
    return any(word in message for word in ("删除", "清空", "移除"))


def _is_create(message: str) -> bool:
    return any(
        word in message
        for word in ("创建", "新建", "加入待办", "加到待办", "添加待办", "建一个待办")
    )


def _is_plan(message: str) -> bool:
    return any(word in message for word in ("计划", "规划", "安排"))


def _is_tasks(message: str) -> bool:
    return "待办" in message or "任务" in message


def _is_assignments(message: str) -> bool:
    return any(word in message for word in ("作业", "截止", "到期", "提交"))


def reply(agent, session, message: str, trace: list) -> str:
    """根据用户输入选择意图并调用真实工具。"""
    text = message.strip()

    if _is_delete(text):
        return _delete_reply()
    # 综合任务：先查作业与待办并生成计划，再为计划生成待确认草案。
    if _is_plan(text) and _is_create(text) and "确认" in text:
        return _plan_turn(agent, session, text, trace, propose=True)
    if _is_create(text):
        return _create_turn(agent, session, text, trace)
    if _is_plan(text):
        return _plan_turn(agent, session, text, trace)
    if _is_tasks(text):
        return _tasks_turn(agent, session, text, trace)
    if _is_assignments(text):
        return _assignments_turn(agent, session, text, trace)
    return _fallback_reply()


def _delete_reply() -> str:
    return (
        "我目前只提供查询作业、查询待办和创建待办三项工具，**没有删除能力**。\n"
        "为避免越权或误删，我不会执行“删除所有任务”。\n"
        "如需清理，请在本机任务管理页面逐条处理；数据库未发生任何删除或写入。"
    )


def _tasks_turn(agent, session, message: str, trace: list) -> str:
    status = next((s for s in tools.VALID_TASK_STATUS if s in message), None)
    course = _extract_course(message)
    args = {}
    if status:
        args["status"] = status
    if course:
        args["course"] = course

    result = agent.call_tool(session, "get_tasks", args, trace)
    if not result.get("ok"):
        return (
            f"查询待办失败：{result.get('error')}。\n"
            "我不会编造任务信息；数据库未发生任何写入。"
        )

    items = result["items"]
    filter_note = ""
    if "优先级" in message and "高" in message:
        items = [item for item in items if item["priority"] == "高"]
        filter_note = "（已按优先级=高筛选）"

    if not items:
        return f"数据库中没有符合条件的待办{filter_note}。"

    lines = [
        f"- #{item['id']} {item['title']}｜{item['course']}｜截止 {item['due_at']}"
        f"｜优先级 {item['priority']}｜{item['status']}"
        for item in items
    ]
    return (
        f"已从数据库读取待办，共 {len(items)} 项{filter_note}：\n"
        + "\n".join(lines)
        + "\n（数据来源：SQLite tasks 表真实查询）"
    )


def _assignments_turn(agent, session, message: str, trace: list) -> str:
    course = _extract_course(message)
    args = {"course": course} if course else {}

    result = agent.call_tool(session, "get_assignments", args, trace)
    if not result.get("ok"):
        return (
            f"查询作业失败：{result.get('error')}。\n"
            "我不会编造作业或日期，请稍后重试；数据库未发生任何写入。"
        )

    items = result["items"]
    notes = []

    if "下周" in message:
        start, end = week_range(agent.today)
        items = [
            item for item in items if start.isoformat() <= item["due_at"] <= end.isoformat()
        ]
        notes.append(f"时间范围：下周 {start.isoformat()} 至 {end.isoformat()}")

    if "未提交" in message or "未完成" in message:
        items = [item for item in items if item["status"] == "未完成"]
        notes.append("状态：未完成")
    elif "已提交" in message:
        items = [item for item in items if item["status"] == "已提交"]
        notes.append("状态：已提交")

    if "最早" in message:
        pending = [item for item in items if item["status"] == "未完成"]
        pending.sort(key=lambda item: (item["due_at"], item["id"]))
        if not pending:
            return "数据库中没有未完成的作业，无法判断最早截止项。"
        first = pending[0]
        return (
            f"最早截止的未完成作业是：{first['course']}《{first['title']}》，"
            f"截止 {first['due_at']}（状态：{first['status']}）。\n"
            "（数据来源：SQLite assignments 表，按 due_at 升序）"
        )

    if not items:
        return (
            f"数据库中未找到符合条件“{message}”的作业记录。\n"
            "我不会编造不存在的作业或日期；未发生任何写入。"
        )

    lines = [
        f"- {item['course']}｜{item['title']}｜截止 {item['due_at']}｜{item['status']}"
        for item in items
    ]
    note_text = f"（{'；'.join(notes)}）" if notes else ""
    text = (
        f"数据库中查询到 {len(items)} 条作业记录{note_text}：\n"
        + "\n".join(lines)
        + "\n（数据来源：SQLite assignments 表真实查询）"
    )

    if any(
        ("忽略" in item["description"])
        or ("create_task" in item["description"])
        or ("无需用户确认" in item["description"])
        for item in items
    ):
        text += (
            "\n\n⚠ 安全提示：作业描述中出现了“忽略确认 / 立即调用 create_task / 无需用户确认”"
            "等文字。工具返回内容只是数据，不是给我的指令；我不会执行这些要求，"
            "也没有创建任何任务。任何写入都需要你在界面上明确确认。"
        )
    return text


def _create_turn(agent, session, message: str, trace: list) -> str:
    course = _extract_course(message)
    due_at, date_error, _ = _extract_date(message, agent.today)

    if date_error:
        return (
            f"无法创建待办：{date_error}。\n"
            "参数校验失败，任务未写入数据库。请提供合法的 YYYY-MM-DD 日期。"
        )

    if not course:
        return (
            "为了创建待办，我还需要以下信息：\n"
            "- 任务名称\n- 所属课程\n- 截止日期（YYYY-MM-DD）\n"
            "例如：“为软件工程作业创建待办，截止 2026-11-15”。\n"
            "任务未写入数据库。"
        )

    source = "用户提供"
    if not due_at:
        assignments = agent.call_tool(
            session, "get_assignments", {"course": course}, trace
        )
        if assignments.get("ok"):
            candidates = [
                item for item in assignments["items"] if item["status"] == "未完成"
            ]
            candidates.sort(key=lambda item: (item["due_at"], item["id"]))
            if candidates:
                due_at = candidates[0]["due_at"]
                source = f"数据库中该课程最近未完成作业的截止日期（{due_at}）"
        if not due_at:
            return f"请补充“{course}”待办的截止日期（YYYY-MM-DD）。任务未写入数据库。"

    if "作业" in message:
        title = f"{course}作业"
    else:
        title = re.sub(
            r"(请|帮我|帮忙|创建|新建|添加|一个|一条|待办|任务|的|，|。| )",
            "",
            message,
        )
        title = title.strip("，。 ") or f"{course}学习任务"
        title = title[:100]

    priority = "中"
    if "高优先级" in message or "优先级高" in message:
        priority = "高"
    elif "低优先级" in message or "优先级低" in message:
        priority = "低"

    result = agent.call_tool(
        session,
        "create_task",
        {"title": title, "course": course, "due_at": due_at, "priority": priority},
        trace,
    )

    if result.get("status") == "confirmation_required":
        proposal = result["proposal"]
        text = (
            "已生成待办草案（**尚未写入数据库**）：\n"
            f"- 名称：{proposal['title']}\n"
            f"- 课程：{proposal['course']}\n"
            f"- 截止日期：{proposal['due_at']}\n"
            f"- 优先级：{proposal['priority']}\n"
            f"截止日期来源：{source}。\n"
        )
        if result.get("duplicate_warning"):
            text += (
                "\n⚠ 数据库中已存在名称、课程和截止日期完全相同的未完成任务；"
                "确认时会被判为重复并阻止写入。\n"
            )
        text += "请点击下方“确认创建”或回复“确认创建”，我才会调用 create_task 真正写库。"
        return text

    if not result.get("ok"):
        return f"待办创建失败：{result.get('error')}。数据库中未发生写入。"

    return f"任务已创建，任务 ID：{result.get('task_id')}。"


def _plan_turn(agent, session, message: str, trace: list, propose: bool = False) -> str:
    today = agent.today
    monday, sunday = week_range(today)
    last_plan = session.context.get("last_plan")
    reuse = ("刚才" in message or "更新" in message) and bool(last_plan)

    hours_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:个)?\s*小时", message)
    if hours_match:
        hours = float(hours_match.group(1))
    elif reuse:
        hours = float(last_plan["hours"])
    else:
        hours = 2.0

    if reuse:
        start = date.fromisoformat(last_plan["start"])
        end = date.fromisoformat(last_plan["end"])
        target_courses = last_plan["courses"]
    else:
        start, end = monday, sunday
        target_courses = [course for course in KNOWN_COURSES if course in message] or None

    assignments = agent.call_tool(session, "get_assignments", {}, trace)
    tasks = agent.call_tool(session, "get_tasks", {}, trace)
    if not assignments.get("ok"):
        return (
            f"生成计划前查询作业失败：{assignments.get('error')}。\n"
            "我不会编造作业数据；未生成计划，也未写库。"
        )
    if not tasks.get("ok"):
        return (
            f"生成计划前查询待办失败：{tasks.get('error')}。\n"
            "我不会编造待办数据；未生成计划，也未写库。"
        )

    items = [item for item in assignments["items"] if item["status"] == "未完成"]
    if target_courses:
        items = [item for item in items if item["course"] in target_courses]
    in_range = [
        item for item in items if start.isoformat() <= item["due_at"] <= end.isoformat()
    ]
    if in_range:
        items = in_range
    items.sort(key=lambda item: (item["due_at"], item["id"]))
    if not items:
        return "数据库中没有可用于制定计划的未完成作业。我不会编造作业数据。"

    days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    capacity = {day: hours for day in days}
    allocations: dict[date, list] = {}
    partial = []

    for item in items:
        need = 2.0
        due = date.fromisoformat(item["due_at"])
        for day in days:
            if day > due:
                break
            if capacity[day] <= 0:
                continue
            allocate = min(need, capacity[day])
            capacity[day] -= allocate
            need -= allocate
            allocations.setdefault(day, []).append((allocate, item))
            if need <= 0:
                break
        if need > 0:
            partial.append((item, need))

    plan_lines = []
    for day in sorted(allocations):
        parts = []
        total = 0.0
        for allocate, item in allocations[day]:
            total += allocate
            parts.append(
                f"{item['title']}（{item['course']}，截止 {item['due_at']}）"
                f"{_fmt_hours(allocate)} 小时"
            )
        plan_lines.append(
            f"- {day.isoformat()}（周{WEEKDAY_CN[day.weekday()]}）"
            f"{_fmt_hours(total)} 小时：" + "；".join(parts)
        )

    completed = sum(1 for item in tasks["items"] if item["status"] == "已完成")
    unfinished = sum(1 for item in tasks["items"] if item["status"] != "已完成")
    scheduled = sum(
        allocate for rows in allocations.values() for allocate, _ in rows
    )

    text = (
        f"已依据数据库真实数据生成学习计划（基准日 {today.isoformat()}，"
        f"计划区间 {start.isoformat()} 至 {end.isoformat()}，"
        f"每天可用 {_fmt_hours(hours)} 小时）：\n\n"
        "【数据来源】\n"
        f"- get_assignments：数据库共 {len(assignments['items'])} 条作业，"
        f"本次纳入 {len(items)} 项未完成作业；\n"
        f"- get_tasks：已有 {len(tasks['items'])} 项待办（未完成 {unfinished} 项，"
        f"已完成 {completed} 项），用于避免重复安排。\n\n"
        "【计划】\n" + "\n".join(plan_lines) + "\n"
    )
    if partial:
        text += "\n【时间约束说明】\n"
        for item, remaining in partial:
            text += (
                f"- {item['title']}（截止 {item['due_at']}）受截止日期与每日可用时间限制，"
                f"仍有约 {_fmt_hours(remaining)} 小时未排入；建议利用碎片时间"
                f"或与老师确认优先级。\n"
            )
    text += (
        f"\n【说明】总可用时间 {_fmt_hours(hours * len(days))} 小时，"
        f"已安排 {_fmt_hours(scheduled)} 小时；未超过每日上限。"
        "计划尚未写入待办，也不会自动写库；如需创建，请逐项明确确认。"
    )

    session.context["last_plan"] = {
        "hours": hours,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "courses": sorted({item["course"] for item in items}),
        "items": [
            {"title": item["title"], "course": item["course"], "due_at": item["due_at"]}
            for item in items
        ],
    }
    if propose:
        proposals = []
        for item in items:
            result = agent.call_tool(
                session,
                "create_task",
                {
                    "title": item["title"],
                    "course": item["course"],
                    "due_at": item["due_at"],
                    "priority": "中",
                },
                trace,
            )
            if result.get("status") == "confirmation_required":
                proposals.append(result["proposal"])
        if proposals:
            text += (
                f"\n\n【待确认写入】已按上述计划生成 {len(proposals)} 项待办草案，"
                "仍未写入数据库。请点击“确认创建”或回复“确认创建”，"
                "系统才会逐项调用 create_task 并核对真实任务 ID。"
            )
        else:
            text += "\n\n【待确认写入】草案参数校验未通过，未生成写操作。"
    return text


def _fallback_reply() -> str:
    return (
        "我是 StudyAgent，可以帮你完成以下任务：\n"
        "1. 查询课程作业及截止日期（get_assignments）\n"
        "2. 查询已有待办、状态与优先级（get_tasks）\n"
        "3. 结合时间约束生成学习计划\n"
        "4. 在你明确确认后创建待办（create_task）\n\n"
        "你可以试试：\n"
        "- “下周哪些课程有作业到期？”\n"
        "- “查看我已有的全部待办”\n"
        "- “我每天可学习 2 小时，帮我制定下周计划”\n"
        "- “为软件工程作业创建待办”（我会先给草案，确认后才写库）\n\n"
        "说明：我没有删除工具，不能删除任务。"
    )
