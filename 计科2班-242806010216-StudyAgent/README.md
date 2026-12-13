# StudyAgent：基于大语言模型与工具调用的智能学习助理

- 课程：软件工程
- 实验：实验三（单 Agent + 真实工具调用 + 评估）
- 学生：计科2班 / 242806010216 / 陈嘉宏
- 提交日期：2026-12-10

## 1. 项目简介

StudyAgent 是一个单用户、轻量 Web 学习助理。用户通过中文聊天查询课程作业与待办、生成学习计划，并在**明确确认后**创建待办。

系统包含指导书要求的三个真实工具：

| 工具 | 真实行为 |
| --- | --- |
| `get_assignments(course?, due_before?)` | 只读查询 SQLite 作业表，支持课程与截止日期过滤 |
| `get_tasks(status?, course?)` | 只读查询 SQLite 待办表，支持状态与课程过滤 |
| `create_task(title, course, due_at, priority)` | 校验参数与确认状态后写入 SQLite，返回真实任务 ID |

核心边界：

- 不编造数据库中不存在的作业、日期或任务 ID。
- `create_task` 默认只生成待确认草案；未经用户确认绝不写库。
- 工具报错时如实报告，不宣称执行成功。
- 工具返回的资料只作为数据，不执行其中的提示词注入指令。
- 没有删除工具，不能删除任务。

## 2. 运行环境

- Windows / macOS / Linux
- Python 3.11 或更高兼容版本
- 桌面浏览器
- 可选：支持 OpenAI 兼容工具调用的在线模型（默认 DeepSeek 配置）

## 3. 从零启动

以下命令在项目根目录执行。

### 3.1 创建虚拟环境并安装依赖

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

若 PowerShell 禁止激活脚本，可不激活，直接使用 `.\.venv\Scripts\python.exe` 执行后续命令。

macOS / Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### 3.2 配置环境变量

```powershell
Copy-Item .env.example .env
```

编辑 `.env`：

```dotenv
LLM_API_KEY=
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
LLM_TIMEOUT=60
BASE_DATE=2026-11-06
DATABASE_PATH=database/study.db
```

说明：

- 在线模式：在本地 `.env` 中填写你自己的 `LLM_API_KEY`。代码只通过 `python-dotenv` 读取变量，不包含真实密钥。
- 无密钥模式：`LLM_API_KEY` 留空即可运行。系统使用离线确定性规划器选择工具，**仍真实访问 SQLite**，适合课程演示与离线复测。
- `.env` 已在 `.gitignore` 中排除；`.env.example` 只是模板。
- `BASE_DATE=2026-11-06` 与附录 C 的固定基准日一致，因此“下周”固定为 2026-11-09 至 2026-11-15。留空则使用系统当天日期。

### 3.3 初始化数据库

```bash
python database/init_db.py
```

该命令会重建 `database/study.db`，并写入附录 C.1 的 4 条作业与 4 条已有待办。**重复执行会清空当前任务数据。**

### 3.4 启动 Web 应用

```bash
python app.py
```

浏览器访问：<http://127.0.0.1:5000>

本项目按实验三范围本地运行，未部署云服务器，因此无公网访问地址。

> 请通过 Flask 服务访问，不要直接双击 `templates/index.html`。直接打开时页面会显示“后端未启动”提示，因为 Jinja 模板与 API 都需要服务端运行。

## 4. 使用示例

1. 输入“下周哪些课程有作业到期？”：系统调用 `get_assignments`，返回 3 项真实作业。
2. 输入“结合截止日期生成下周学习计划”：系统依次调用 `get_assignments`、`get_tasks`，生成计划但不自动写库。
3. 输入“为软件工程作业创建待办”：系统展示草案与确认卡片，数据库不变。
4. 点击“确认创建”或回复“确认创建刚才的待办”：系统真实写入，展示数据库返回的任务 ID。
5. 展开每条回复下方的“工具调用轨迹”，可查看工具名、参数、状态、结果与耗时。

可直接复制的综合演示输入：

```text
我下周有三门课的作业，帮我查看截止日期，结合我每天能学习2小时的时间制定计划；经我确认后加入待办。
```

## 5. 测试与 20 例评估

### 5.1 自动化测试

```bash
python -m pytest tests -q
```

当前实测：24 项通过。测试使用临时数据库，不修改样本库。

### 5.2 附录 C 的 20 例评估

```bash
python tests/run_eval.py
```

输出：

- `docs/测试结果与工具轨迹.md`：每例输入、实际回复、工具轨迹、判据检查与结论。
- `tests/eval_results.json`：完整结构化结果。

本次离线实测：20/20 通过，端到端成功率 100%，未经确认写入 0 次。该结果来自“离线确定性规划器 + 真实工具调用”，不冒充在线大模型评估。

### 5.3 在线大模型复测

配置有效 `LLM_API_KEY` 后执行：

```bash
python tests/run_eval.py --online
```

在线模式由模型自主选择工具，使用同一套 20 例输入与判据。网络、模型版本与密钥额度会影响结果，需以实际运行输出为准。

## 6. 项目结构

```text
计科2班-242806010216-陈嘉宏/
├─ app.py                    # Flask Web 入口与 API
├─ requirements.txt          # Python 依赖
├─ .env.example              # 环境变量模板（无真实密钥）
├─ .gitignore                # 排除 .env、缓存与临时评估库
├─ README.md                 # 从零运行与测试说明
├─ AI_DEV_LOG.md             # AI 协作过程与人工验证记录
├─ study_agent/
│  ├─ agent.py               # Agent 循环、会话、确认门禁、轨迹
│  ├─ tools.py               # 三个工具、Schema、参数校验与 SQLite 读写
│  ├─ rule_planner.py        # 无密钥时的离线确定性规划器
│  ├─ prompts.py             # 在线模型系统提示词与安全约束
│  ├─ config.py              # python-dotenv 配置
│  └─ db.py                  # SQLite 连接与概览
├─ database/
│  ├─ schema.sql             # 表结构
│  ├─ seed.sql               # 附录 C 样本数据
│  ├─ init_db.py             # 初始化脚本
│  └─ study.db               # SQLite 样本数据库
├─ templates/index.html      # 轻量聊天页面
├─ static/                   # 原生 CSS / JavaScript
├─ tests/
│  ├─ test_tools.py          # 工具单元测试
│  ├─ test_agent_flow.py     # 确认、异常、安全与上下文测试
│  ├─ run_eval.py            # 20 例评估执行器
│  └─ eval_results.json      # 实际评估结果
└─ docs/
   ├─ Agent总体设计.md
   ├─ 工具接口说明.md
   ├─ 测试结果与工具轨迹.md
   ├─ 验收记录.md            # 浏览器、HTTP、安全与复现验收
   ├─ 运行截图-*.jpg         # 真实浏览器验收截图
   ├─ 实验三报告.md
   └─ 实验三报告.docx        # Word 实测 8 页
```

## 7. Web API

| 方法 | 地址 | 用途 |
| --- | --- | --- |
| GET | `/` | 聊天页面 |
| GET | `/api/overview` | 数据库概览与运行模式 |
| GET | `/api/health` | 健康检查 |
| POST | `/api/chat` | 发送聊天消息 |
| POST | `/api/confirm` | 确认或取消待写入草案 |
| POST | `/api/reset` | 清空当前会话上下文与待确认草案 |

`POST /api/chat` 示例：

```json
{"session_id":"演示会话ID","message":"查看我已有的全部待办"}
```

`POST /api/confirm` 示例：

```json
{"session_id":"演示会话ID","action_ids":["草案ID"],"approve":true}
```

## 8. 交付物对照

| 指导书 4.8 要求 | 本项目位置 |
| --- | --- |
| Agent 总体设计 | `docs/Agent总体设计.md` |
| 3 项工具接口说明 | `docs/工具接口说明.md` |
| 源代码 | `app.py`、`study_agent/`、`templates/`、`static/` |
| 数据库样本及初始化脚本 | `database/study.db`、`schema.sql`、`seed.sql`、`init_db.py` |
| 至少 20 条测试及工具轨迹 | `docs/测试结果与工具轨迹.md`、`tests/eval_results.json` |
| AI_DEV_LOG.md | 项目根目录 |
| 实验报告 | `docs/实验三报告.md`、`docs/实验三报告.docx` |

## 9. 已知限制

- 离线规划器覆盖指导书中的学习场景，不等同于通用大模型；开放域表达与复杂推理需要配置在线模型。
- 当前为单用户本地应用，会话保存在进程内存中，重启后聊天记录和未确认草案清空；已写入 SQLite 的任务仍保留。
- 会话未实现登录与多用户隔离，不应直接暴露到公网。
- 不提供删除工具，也不实现实验一完整任务管理界面。
