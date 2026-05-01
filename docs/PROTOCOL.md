# Telegram ↔ Cursor CLI 桥接 — 命令协议与错误码

本文档冻结对外（Telegram）命令协议、内部 job 状态与错误码。实现须与此一致。

## 安全默认

- **仅私聊**：非私聊（`chat.type != private`）一律忽略，回复「仅支持私聊」。
- **仅 allowlist**：`from.id` 不在 `ALLOWED_TELEGRAM_USER_IDS` 则拒绝，不泄露内部信息（统一回复「未授权」）。
- **速率限制**（可配置，以下为默认）：
  - 每用户每分钟最多 `RATE_LIMIT_PER_MIN` 条入站消息（默认 20）。
  - 每用户最多 `MAX_CONCURRENT_JOBS_PER_USER` 个运行中任务（默认 1）。
  - 全局最多 `MAX_CONCURRENT_JOBS_GLOBAL` 个运行中任务（默认 2）。

## 命令一览

| 命令 | 说明 |
|------|------|
| `/help` | 安全策略与命令说明 |
| `/status` | 守护进程、`agent status` 摘要、队列统计 |
| `/ask <文本>` | 只读：`agent -p --mode=ask` |
| `/plan <文本>` | 规划：`agent -p --plan`（或 `--mode=plan`） |
| `/agent <文本>` | 仅在 worktree + sandbox 下执行；需 git 工作区干净策略通过 |
| `/jobs` | 最近任务列表 |
| `/job <id>` | 指定任务状态与日志尾部 |
| `/cancel <id>` | 取消排队中或运行中任务 |

**无命令前缀的纯文本**：视为 `/ask`（默认只读），与计划「默认 ask」一致。

## `/agent` 前置条件（服务端校验）

- `DEFAULT_WORKSPACE` 必须为 git 仓库根目录。
- `git status --porcelain` 必须为空（无未提交变更），否则拒绝并提示先提交或 stash。
- 调用形式：`agent -p ... --workspace <path> --worktree --sandbox enabled`（具体以 Cursor CLI 为准）。

## Job 状态

| 状态 | 含义 |
|------|------|
| `queued` | 已入队待运行 |
| `running` | 正在执行 `agent` |
| `needs_local_approval` | 需本机批准（见下） |
| `completed` | 成功结束 |
| `failed` | 失败（含非零退出码） |
| `cancelled` | 用户取消 |
| `rejected` | 策略拒绝（未入队） |

## 本机二次确认（高危闸门）

以下情况将 job 置为 `needs_local_approval` 且**不**自动继续执行 `agent`：

- 配置项 `REQUIRE_LOCAL_APPROVAL_FOR_AGENT=true`（默认建议生产为 true）且命令为 `/agent`。
- 或 Runner 检测到需 `--trust`、关闭 sandbox、或 workspace 外路径（由实现保守触发）。

批准方式（二选一或并存）：

1. **Loopback 管理页**：`http://127.0.0.1:<ADMIN_PORT>/?token=<ADMIN_TOKEN>` — Approve / Reject。
2. **本机 CLI**：`python -m bridge_admin approve <job_id>` / `reject <job_id>`。

手机端仅发起，**不做**最终放行。

## 错误码（机器可读，可选在日志与 `/job` 中展示）

| 代码 | 含义 |
|------|------|
| `E_UNAUTHORIZED` | 用户不在 allowlist |
| `E_NOT_PRIVATE` | 非私聊 |
| `E_RATE_LIMIT` | 触发速率限制 |
| `E_CONCURRENCY` | 超过并发限制 |
| `E_UNKNOWN_COMMAND` | 无法解析的命令 |
| `E_EMPTY_PROMPT` | 缺少提示文本 |
| `E_NOT_GIT` | workspace 非 git 仓库 |
| `E_DIRTY_WORKTREE` | `/agent` 要求干净工作区未满足 |
| `E_AGENT_NOT_FOUND` | 找不到 `agent` 可执行文件 |
| `E_AGENT_FAILED` | 子进程失败 |
| `E_JOB_NOT_FOUND` | 未知 job id |
| `E_APPROVAL_PENDING` | 等待本机批准 |
| `E_REJECTED_LOCALLY` | 本机管理台/CLI 拒绝了待批准任务 |

## Telegram 消息格式约定

- 单条消息最大 4096 字符；实现须分段发送（建议每段 ≤ 4000）。
- 失败回复包含：`状态`、`job_id`（若有）、`退出码`（若有）、日志尾部摘要。
