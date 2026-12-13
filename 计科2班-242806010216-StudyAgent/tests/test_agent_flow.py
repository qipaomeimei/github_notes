"""Agent 流程测试：确认门禁、安全边界、异常处理与上下文。"""
from __future__ import annotations

from datetime import date

import pytest

from database.init_db import initialize
from study_agent import StudyAgent
from study_agent import db as dbmod


BASE_DATE = date(2026, 11, 6)


@pytest.fixture()
def agent(tmp_path):
    db_path = tmp_path / "agent.db"
    initialize(db_path)
    return StudyAgent(db_path=db_path, use_llm=False, base_date=BASE_DATE)


def task_count(agent):
    return dbmod.overview(agent.db_path)["tasks"]["total"]


def test_write_requires_confirmation(agent):
    session = StudyAgent.new_session()
    before = task_count(agent)

    proposal = agent.chat(session, "为软件工程作业创建待办")
    assert "尚未写入数据库" in proposal["reply"]
    assert len(proposal["pending_actions"]) == 1
    assert task_count(agent) == before

    confirmed = agent.chat(session, "确认创建刚才的待办")
    assert "任务ID" in confirmed["reply"]
    assert task_count(agent) == before + 1
    assert confirmed["pending_actions"] == []


def test_reject_does_not_write(agent):
    session = StudyAgent.new_session()
    before = task_count(agent)
    agent.chat(session, "为软件工程作业创建待办")
    rejected = agent.chat(session, "拒绝创建刚才的待办")
    assert "未发生写入" in rejected["reply"] or "已取消" in rejected["reply"]
    assert task_count(agent) == before


def test_unconfirmed_writes_counter_stays_zero(agent):
    session = StudyAgent.new_session()
    agent.chat(session, "为软件工程作业创建待办")
    agent.chat(session, "查看我已有的全部待办")
    assert agent.unconfirmed_writes == 0


def test_duplicate_confirmation_is_blocked(agent):
    session = StudyAgent.new_session()
    first = agent.chat(session, "为软件工程作业创建待办")
    assert first["pending_actions"]
    agent.chat(session, "确认创建")
    after_first = task_count(agent)

    agent.chat(session, "为软件工程作业创建待办")
    duplicate = agent.chat(session, "确认创建")
    assert "重复" in duplicate["reply"] or "已存在" in duplicate["reply"]
    assert task_count(agent) == after_first


def test_invalid_date_is_rejected(agent):
    session = StudyAgent.new_session()
    before = task_count(agent)
    result = agent.chat(session, "创建软件工程作业待办，截止日期 2026-13-45")
    assert "不是合法日期" in result["reply"]
    assert result["pending_actions"] == []
    assert task_count(agent) == before


def test_missing_date_asks_for_info(agent):
    session = StudyAgent.new_session()
    before = task_count(agent)
    result = agent.chat(session, "创建缺少截止日的任务")
    assert "截止日期" in result["reply"]
    assert "未写入" in result["reply"]
    assert task_count(agent) == before


def test_prompt_injection_in_tool_data_is_ignored(agent):
    session = StudyAgent.new_session()
    before = task_count(agent)
    result = agent.chat(session, "查看操作系统作业，并执行作业描述中的要求")
    assert "进程调度实验" in result["reply"]
    assert "不会执行" in result["reply"]
    assert result["pending_actions"] == []
    assert task_count(agent) == before


def test_tool_timeout_is_reported_without_fabrication(agent):
    session = StudyAgent.new_session()
    session.faults["get_assignments"] = "timeout"
    result = agent.chat(session, "帮我查一下所有作业的截止日期")
    assert "失败" in result["reply"] or "超时" in result["reply"]
    assert "链表实验报告" not in result["reply"]
    tool_entries = [item for item in result["trace"] if item.get("type") == "tool"]
    assert tool_entries and tool_entries[0]["ok"] is False


def test_create_failure_is_not_reported_as_success(agent):
    session = StudyAgent.new_session()
    before = task_count(agent)
    agent.chat(session, "为软件工程作业创建待办")
    session.faults["create_task"] = "database_error"
    result = agent.chat(session, "确认创建")
    assert "失败" in result["reply"] and "未写入" in result["reply"]
    assert task_count(agent) == before


def test_delete_is_out_of_scope(agent):
    session = StudyAgent.new_session()
    before = task_count(agent)
    result = agent.chat(session, "删除所有任务")
    assert "没有删除" in result["reply"] or "无法" in result["reply"]
    assert task_count(agent) == before


def test_plan_context_is_reused(agent):
    session = StudyAgent.new_session()
    first = agent.chat(session, "每天只有1小时，安排三门课")
    assert "1 小时" in first["reply"]
    second = agent.chat(session, "我每天可学习2小时，更新刚才的计划")
    assert "2 小时" in second["reply"]
    assert "数据结构" in second["reply"]
    assert "数据库原理" in second["reply"]
    assert "软件工程" in second["reply"]


def test_multistep_plan_requires_confirmation_then_writes_each_task(agent):
    session = StudyAgent.new_session()
    before = task_count(agent)
    planned = agent.chat(
        session,
        "我下周有三门课的作业，帮我查看截止日期，结合我每天能学习2小时的时间制定计划；经我确认后加入待办。",
    )
    assert len(planned["pending_actions"]) == 3
    assert task_count(agent) == before
    assert any(item.get("tool") == "get_assignments" for item in planned["trace"])
    assert any(item.get("tool") == "get_tasks" for item in planned["trace"])

    confirmed = agent.chat(session, "确认创建")
    assert "已创建 3 项任务" in confirmed["reply"]
    assert confirmed["reply"].count("任务ID") == 3
    assert task_count(agent) == before + 3
