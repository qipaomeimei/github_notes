"""StudyAgent 配置：所有密钥只从 .env / 环境变量读取。"""
from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# python-dotenv 读取项目根目录的 .env；代码中不出现任何真实密钥字符串
load_dotenv(PROJECT_ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return default if value is None else value.strip()


# 只保存变量名，不保存密钥内容
LLM_API_KEY = _env("LLM_API_KEY")
LLM_BASE_URL = _env("LLM_BASE_URL", "https://api.deepseek.com")
LLM_MODEL = _env("LLM_MODEL", "deepseek-chat")
try:
    LLM_TIMEOUT = float(_env("LLM_TIMEOUT", "60") or 60)
except ValueError:
    LLM_TIMEOUT = 60.0

DATABASE_PATH = Path(_env("DATABASE_PATH", "database/study.db"))
if not DATABASE_PATH.is_absolute():
    DATABASE_PATH = (PROJECT_ROOT / DATABASE_PATH).resolve()

BASE_DATE_STR = _env("BASE_DATE")


def get_base_date() -> date:
    """返回 Agent 眼中的“今天”。

    附录 C 使用固定基准日 2026-11-06，保证“下周”等相对时间可复现。
    若 BASE_DATE 留空，则使用系统当前日期。
    """
    if BASE_DATE_STR:
        try:
            return datetime.strptime(BASE_DATE_STR, "%Y-%m-%d").date()
        except ValueError:
            pass
    return date.today()


def llm_enabled() -> bool:
    """是否配置了可用的大模型密钥。"""
    return bool(LLM_API_KEY)
