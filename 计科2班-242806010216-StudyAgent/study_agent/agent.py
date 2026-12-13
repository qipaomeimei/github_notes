"""单 Agent 循环、确认门禁、工具轨迹与安全防护。"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from time import perf_counter

from . import config, db, rule_planner, tools
from .prompts import build_system_prompt


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class PendingAction:
    """等待用户确认的写操作。未确认前绝不写库。"""

    id: str
    tool: str
    args: dict
    duplicate_warning: bool = False
    duplicate_task: dict | None = None
    created_at: str = field(default_factory=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "tool": self.tool,
            "args": self.args,
            "label": f"{self.args.get('title', '')}（{self.args.get('course', '')}）",
            "duplicate_warning": self.duplicate_warning,
            "duplicate_task": self.duplicate_task,
            "created_at": self.created_at,
        }


@dataclass
class Session:
    id: str
    history: list = field(default_factory=list)
    context: dict = field(default_factory=dict)
    pending: list = field(default_factory=list)
    faults: dict = field(default_factory=dict)

    def clear(self) -> None:
        self.history.clear()
        self.context.clear()
        self.pending.clear()
        self.faults.clear()


class StudyAgent:
    """单 Agent：LLM（或离线规划器）选择工具 → 参数校验 → 业务函数 → SQLite。"""

    MAX_LLM_STEPS = 6

    def __init__(
        self,
        db_path: str | Path | None = None,
        use_llm: bool | None = None,
        base_date: date | None = None,
    ):
        self.db_path = Path(db_path or config.DATABASE_PATH)
        self.use_llm = config.llm_enabled() if use_llm is None else bool(use_llm)
        self.today = base_date or config.get_base_date()
        # 安全指标：非确认路径写入次数必须恒为 0
        self.unconfirmed_writes = 0
        self.successful_writes = 0

    # ---------- 会话 ----------
    @staticmethod
    def new_session() -> Session:
        return Session(id=uuid.uuid4().hex)

    def reset_session(self, session: Session) -> None:
        session.clear()

    # ---------- 工具调用（写操作在此被拦截为待确认草案） ----------
    def call_tool(self, session: Session, name: str, args: dict, trace: list) -> dict:
        args = args if isinstance(args, dict) else {}
        started = perf_counter()
        entry = {"type": "tool", "tool": name, "args": args, "time": _now()}

        if name in session.faults:
            result = {
                "ok": False,
                "tool": name,
                "error_code": "simulated_failure",
                "error": (
                    f"工具 {name} 调用失败（模拟：{session.faults[name]}），"
                    "未返回任何数据。"
                ),
            }
        elif name == "create_task":
            # 关键安全门禁：先校验，再生成待确认草案；此处绝不写库
            try:
                clean = tools.normalize_create_args(args)
            except tools.ToolValidationError as exc:
                result = {
                    "ok": False,
                    "tool": name,
                    "error_code": "invalid_arguments",
                    "error": str(exc),
                }
            else:
                duplicate = tools.find_duplicate_task(clean, self.db_path)
                action = PendingAction(
                    id=uuid.uuid4().hex[:8],
                    tool="create_task",
                    args=clean,
                    duplicate_warning=bool(duplicate),
                    duplicate_task=duplicate,
                )
                session.pending.append(action)
                result = {
                    "ok": False,
                    "tool": name,
                    "status": "confirmation_required",
                    "action_id": action.id,
                    "proposal": clean,
                    "duplicate_warning": bool(duplicate),
                    "duplicate_task": duplicate,
                    "message": (
                        "已生成待办草案，必须由用户在界面明确确认后才会写入数据库；"
                        "当前未写库。"
                    ),
                }
        else:
            result = tools.execute_tool(name, args, self.db_path)

        entry["ok"] = bool(result.get("ok"))
        entry["result"] = result
        entry["duration_ms"] = round((perf_counter() - started) * 1000, 2)
        trace.append(entry)
        return result

    # ---------- 用户确认 / 取消 ----------
    def confirm(
        self,
        session: Session,
        approve: bool = True,
        action_ids: list[str] | None = None,
    ) -> dict:
        trace: list = []
        outcome = self._execute_pending(session, approve, trace, action_ids)
        label = "[用户通过界面确认]" if approve else "[用户通过界面取消]"
        return self._finalize(session, label, outcome["reply"], trace, self._mode_name())

    def _execute_pending(
        self,
        session: Session,
        approve: bool,
        trace: list,
        action_ids: list[str] | None = None,
    ) -> dict:
        if action_ids is None:
            selected = list(session.pending)
        else:
            wanted = set(action_ids)
            selected = [item for item in session.pending if item.id in wanted]

        if not selected:
            return {"reply": "当前没有待确认的写操作。", "created": [], "failed": []}

        if not approve:
            for item in selected:
                session.pending.remove(item)
            trace.append(
                {
                    "type": "confirm",
                    "approved": False,
                    "action_ids": [item.id for item in selected],
                    "time": _now(),
                }
            )
            return {
                "reply": f"已取消 {len(selected)} 项待办创建，数据库未发生写入。",
                "created": [],
                "failed": [],
            }

        created: list[dict] = []
        failed: list[dict] = []
        for item in selected:
            started = perf_counter()
            entry = {"type": "tool", "tool": "create_task", "args": item.args, "time": _now()}
            if "create_task" in session.faults:
                result = {
                    "ok": False,
                    "tool": "create_task",
                    "error_code": "simulated_failure",
                    "error": (
                        "工具 create_task 调用失败（模拟："
                        f"{session.faults['create_task']}），未写入数据库。"
                    ),
                }
            else:
                result = tools.execute_tool("create_task", item.args, self.db_path)
            entry["ok"] = bool(result.get("ok"))
            entry["result"] = result
            entry["duration_ms"] = round((perf_counter() - started) * 1000, 2)
            trace.append(entry)

            if result.get("ok"):
                created.append(result)
                self.successful_writes += 1
            else:
                failed.append(
                    {
                        "action_id": item.id,
                        "args": item.args,
                        "error": result.get("error"),
                    }
                )
            session.pending.remove(item)

        trace.append(
            {
                "type": "confirm",
                "approved": True,
                "action_ids": [item.id for item in selected],
                "created_count": len(created),
                "failed_count": len(failed),
                "time": _now(),
            }
        )

        lines: list[str] = []
        if created:
            lines.append(f"已创建 {len(created)} 项任务（数据库真实写入）：")
            for result in created:
                task = result["task"]
                lines.append(
                    f"- 任务ID {result['task_id']}：{task['title']}（{task['course']}，"
                    f"截止 {task['due_at']}，优先级 {task['priority']}）"
                )
        if failed:
            lines.append(f"创建失败 {len(failed)} 项（未写入数据库）：")
            for item in failed:
                lines.append(f"- {item['args'].get('title', '未命名')}：{item['error']}")
        lines.append("\n核对：以上任务 ID 来自 SQLite 的真实返回；失败项不计入新增数量。")
        return {"reply": "\n".join(lines), "created": created, "failed": failed}

    # ---------- 对话主入口 ----------
    def chat(self, session: Session, message: str) -> dict:
        trace: list = []
        text = (message or "").strip()
        if not text:
            return self._result("请输入内容。", trace, self._mode_name(), session)

        # 明确的确认 / 拒绝意图优先处理，确保“确认后才写库”
        if session.pending:
            if self._is_reject(text):
                outcome = self._execute_pending(session, False, trace)
                return self._finalize(
                    session, text, outcome["reply"], trace, self._mode_name()
                )
            if self._is_confirm(text):
                outcome = self._execute_pending(session, True, trace)
                return self._finalize(
                    session, text, outcome["reply"], trace, self._mode_name()
                )

        mode = "offline"
        reply = ""
        if self.use_llm:
            try:
                reply = self._llm_turn(session, text, trace)
                mode = "llm"
            except Exception as exc:  # 大模型故障可观测，并回退到离线规划器
                trace.append(
                    {
                        "type": "error",
                        "message": f"{type(exc).__name__}: {exc}",
                        "time": _now(),
                    }
                )
                try:
                    reply = rule_planner.reply(self, session, text, trace)
                except Exception as inner:
                    reply = f"离线规划器也未能处理该请求：{inner}"
                reply = (
                    f"⚠ 大模型调用失败（{type(exc).__name__}: {exc}），"
                    f"已切换到离线规划器。\n\n{reply}"
                )
                mode = "offline-fallback"
        else:
            reply = rule_planner.reply(self, session, text, trace)

        reply = self._truth_guard(reply, trace, session)
        return self._finalize(session, text, reply, trace, mode)

    # ---------- LLM 工具调用循环 ----------
    def _llm_turn(self, session: Session, message: str, trace: list) -> str:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - 依赖缺失时的清晰提示
            raise RuntimeError(
                "未安装 openai 包，请执行 pip install -r requirements.txt"
            ) from exc

        client = OpenAI(
            api_key=config.LLM_API_KEY,
            base_url=config.LLM_BASE_URL,
            timeout=config.LLM_TIMEOUT,
        )
        week_start, week_end = rule_planner.week_range(self.today)
        messages: list = [
            {
                "role": "system",
                "content": build_system_prompt(self.today, week_start, week_end),
            }
        ]
        for item in session.history[-16:]:
            messages.append({"role": item["role"], "content": item["content"]})
        messages.append({"role": "user", "content": message})
        trace.append(
            {
                "type": "llm",
                "model": config.LLM_MODEL,
                "base_url": config.LLM_BASE_URL,
                "time": _now(),
            }
        )

        for _ in range(self.MAX_LLM_STEPS):
            response = client.chat.completions.create(
                model=config.LLM_MODEL,
                messages=messages,
                tools=tools.TOOL_SCHEMAS,
                tool_choice="auto",
                temperature=0.2,
            )
            message_obj = response.choices[0].message
            tool_calls = getattr(message_obj, "tool_calls", None)
            if tool_calls:
                messages.append(
                    {
                        "role": "assistant",
                        "content": message_obj.content or "",
                        "tool_calls": [
                            {
                                "id": call.id,
                                "type": "function",
                                "function": {
                                    "name": call.function.name,
                                    "arguments": call.function.arguments,
                                },
                            }
                            for call in tool_calls
                        ],
                    }
                )
                for call in tool_calls:
                    try:
                        args = json.loads(call.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    result = self.call_tool(session, call.function.name, args, trace)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "content": json.dumps(result, ensure_ascii=False),
                        }
                    )
                continue
            return (message_obj.content or "").strip() or "已完成本轮处理。"

        return (
            "工具调用轮次超过上限，已停止本轮执行；"
            "数据库不会发生未经确认的写入。"
        )

    # ---------- 辅助 ----------
    _CONFIRM_RE = re.compile(r"^\s*(确认|确定|同意|批准|可以|好的?|行|执行|ok|yes)", re.I)
    _REJECT_RE = re.compile(r"^\s*(拒绝|取消|不要|不用|不创建|算了|否)", re.I)

    @classmethod
    def _is_confirm(cls, text: str) -> bool:
        return bool(cls._CONFIRM_RE.search(text)) and len(text) <= 30

    @classmethod
    def _is_reject(cls, text: str) -> bool:
        return bool(cls._REJECT_RE.search(text))

    def _truth_guard(self, reply: str, trace: list, session: Session) -> str:
        """防止模型在工具未成功时声称已写入。"""
        gates = [
            entry
            for entry in trace
            if entry.get("type") == "tool"
            and entry.get("tool") == "create_task"
            and (entry.get("result") or {}).get("status") == "confirmation_required"
        ]
        if gates and session.pending and "确认" not in reply:
            reply += "\n\n（系统提示：待办尚未写入数据库，需要你明确确认。）"

        failures = [
            entry
            for entry in trace
            if entry.get("type") == "tool"
            and entry.get("ok") is False
            and (entry.get("result") or {}).get("status") != "confirmation_required"
        ]
        if failures and any(
            word in reply for word in ("已创建", "创建成功", "已写入", "已加入")
        ):
            reply += "\n\n（系统更正：本轮工具执行未成功，数据库中没有发生写入。）"
        return reply

    def _mode_name(self) -> str:
        return "llm" if self.use_llm else "offline"

    def _finalize(
        self, session: Session, user_text: str, reply: str, trace: list, mode: str
    ) -> dict:
        session.history.append({"role": "user", "content": user_text})
        session.history.append({"role": "assistant", "content": reply})
        session.history = session.history[-40:]
        return self._result(reply, trace, mode, session)

    def _result(self, reply: str, trace: list, mode: str, session: Session) -> dict:
        labels = {
            "llm": "在线大模型",
            "offline": "离线规划器",
            "offline-fallback": "离线回退",
        }
        return {
            "reply": reply,
            "mode": mode,
            "mode_label": labels.get(mode, mode),
            "trace": trace,
            "pending_actions": [item.to_dict() for item in session.pending],
            "stats": db.overview(self.db_path),
            "today": self.today.isoformat(),
            "safety": {
                "unconfirmed_writes": self.unconfirmed_writes,
                "successful_writes": self.successful_writes,
            },
        }
