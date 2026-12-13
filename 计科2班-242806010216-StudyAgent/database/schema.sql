-- StudyAgent 数据库结构
-- 说明：DROP 后重建，便于实验复现；初始化脚本会依次执行 schema.sql 与 seed.sql。

DROP TABLE IF EXISTS assignments;
DROP TABLE IF EXISTS tasks;

-- 课程作业表：由“教务/教师”提供，Agent 只读
CREATE TABLE assignments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    course      TEXT    NOT NULL,
    title       TEXT    NOT NULL,
    description TEXT    NOT NULL DEFAULT '',
    due_at      TEXT    NOT NULL,              -- YYYY-MM-DD
    status      TEXT    NOT NULL DEFAULT '未完成'
                CHECK (status IN ('未完成', '已提交'))
);

-- 用户待办表：Agent 可通过受控的 create_task 写入
CREATE TABLE tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT    NOT NULL,
    course      TEXT    NOT NULL,
    description TEXT    NOT NULL DEFAULT '',
    due_at      TEXT    NOT NULL,              -- YYYY-MM-DD
    priority    TEXT    NOT NULL DEFAULT '中'
                CHECK (priority IN ('高', '中', '低')),
    status      TEXT    NOT NULL DEFAULT '待完成'
                CHECK (status IN ('待完成', '进行中', '已完成')),
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);

CREATE INDEX idx_assignments_course ON assignments(course);
CREATE INDEX idx_assignments_due ON assignments(due_at);
CREATE INDEX idx_tasks_status ON tasks(status);
CREATE INDEX idx_tasks_course ON tasks(course);
