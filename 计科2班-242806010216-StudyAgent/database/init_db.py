"""数据库初始化：建表并写入附录 C.1 的固定测试数据。

用法：
    python database/init_db.py
    python database/init_db.py --db database/study.db
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SCHEMA_FILE = BASE_DIR / "schema.sql"
SEED_FILE = BASE_DIR / "seed.sql"

DEFAULT_DB = BASE_DIR / "study.db"


def initialize(db_path: str | Path = DEFAULT_DB) -> Path:
    """重建数据库并写入样本数据，返回数据库绝对路径。"""
    db_path = Path(db_path).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    schema = SCHEMA_FILE.read_text(encoding="utf-8")
    seed = SEED_FILE.read_text(encoding="utf-8")
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(schema)
        conn.executescript(seed)
        conn.commit()
    finally:
        conn.close()
    return db_path


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化 StudyAgent SQLite 数据库")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="数据库文件路径")
    args = parser.parse_args()

    path = initialize(args.db)
    conn = sqlite3.connect(str(path))
    try:
        assignments = conn.execute("SELECT COUNT(*) FROM assignments").fetchone()[0]
        tasks = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    finally:
        conn.close()
    print(f"数据库已初始化：{path}")
    print(f"作业 {assignments} 条，待办 {tasks} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())
