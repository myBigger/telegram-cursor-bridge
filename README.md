# telegram-cursor-bridge

[English](#english) | 中文说明见下

在本机常驻运行一个 **Telegram Bot → [Cursor Agent CLI](https://cursor.com/docs/cli/overview)（`agent`）** 的薄网关：用手机私聊发任务，由本机非交互执行 `agent -p …`，结果回推到 Telegram。设计上偏向 **严格安全模型**（白名单、仅私聊、默认只读、`/agent` 走 worktree + sandbox，并支持本机二次批准）。

**协议与错误码**：[docs/PROTOCOL.md](docs/PROTOCOL.md)

---

## English

**What it does**

- Long-polls Telegram `getUpdates`, dispatches commands, persists jobs in **SQLite**.
- Invokes `agent -p` with `--workspace`, `--mode ask` / `--plan`, or for writes `--worktree` + `--sandbox enabled`.
- Optional **`REQUIRE_LOCAL_APPROVAL_FOR_AGENT`**: `/agent` jobs sit in `needs_local_approval` until you approve via loopback HTTP UI or `bridge-admin approve <id>`.

**What it does not do**

- It is not a generic remote shell. Group chats are ignored by default. Unlisted Telegram user IDs get a generic “unauthorized” response.

**Requirements**

- Python 3.9+ (3.11+ recommended).
- Cursor `agent` installed and logged in (`agent login`, `agent status`).
- A Telegram bot token and your numeric Telegram user id.

**Quick start**

```bash
git clone https://github.com/YOUR_USER/telegram-cursor-bridge.git
cd telegram-cursor-bridge
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

mkdir -p ~/.cursor-bridge
cp .env.example ~/.cursor-bridge/.env
chmod 600 ~/.cursor-bridge/.env
# Edit .env: TELEGRAM_BOT_TOKEN, ALLOWED_TELEGRAM_USER_IDS, DEFAULT_WORKSPACE, ADMIN_TOKEN

export BRIDGE_ENV_FILE=$HOME/.cursor-bridge/.env
telegram-cursor-bridge
```

**CLI entrypoints**

- `telegram-cursor-bridge` — daemon (polling + worker + admin HTTP).
- `bridge-admin approve|reject <job_id>` — local approval without browser.

**Tests**

```bash
pytest -q
```

**Security**

- Never commit `.env` or paste `TELEGRAM_BOT_TOKEN` / `ADMIN_TOKEN` into Telegram.
- Admin UI binds to `127.0.0.1` only; approve from the machine running the bridge (or use SSH port forwarding at your own risk).

**Publishing to GitHub** (requires `gh auth login`):

```bash
./scripts/publish-github.sh
```

**License:** [MIT](LICENSE)

---

## 中文

### 功能概览

| 能力 | 说明 |
|------|------|
| 鉴权 | `ALLOWED_TELEGRAM_USER_IDS` 白名单；非私聊拒绝 |
| 默认只读 | 无 `/` 前缀的纯文本视为 `/ask`（`--mode ask`） |
| 规划 | `/plan` |
| 受控写入 | `/agent`：要求 git 工作区干净；`--worktree` + `--sandbox enabled` |
| 本机闸门 | 可选：批准后入队；loopback 管理页 + `bridge-admin` |
| 运维 | 示例 `launchd` plist；日志与审计见 `LOG_DIR` |

### 前置条件

1. 安装 Cursor Agent CLI 并完成登录（见官方 [CLI 概览](https://cursor.com/docs/cli/overview)）。
2. Python 3.9+（推荐 3.11+）。

### 安装与运行

```bash
cd telegram-cursor-bridge
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

```bash
mkdir -p ~/.cursor-bridge
cp .env.example ~/.cursor-bridge/.env
chmod 600 ~/.cursor-bridge/.env
# 编辑：TELEGRAM_BOT_TOKEN、ALLOWED_TELEGRAM_USER_IDS、DEFAULT_WORKSPACE、ADMIN_TOKEN
```

```bash
export BRIDGE_ENV_FILE=$HOME/.cursor-bridge/.env
telegram-cursor-bridge
```

本机批准（二选一）：

- 浏览器：`http://127.0.0.1:18765/?token=<ADMIN_TOKEN>`（勿把完整链接转发到不可信聊天）。
- 命令行：`bridge-admin approve <job_id>` / `bridge-admin reject <job_id>`。

### macOS launchd 常驻

将 [com.github.telegram-cursor-bridge.plist](com.github.telegram-cursor-bridge.plist) 中的路径改为本机 venv 的 `python`、`BRIDGE_ENV_FILE` 与工作目录后：

```bash
cp com.github.telegram-cursor-bridge.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.github.telegram-cursor-bridge.plist
launchctl kickstart -k gui/$(id -u)/com.github.telegram-cursor-bridge
```

### 排障

| 现象 | 处理 |
|------|------|
| `AGENT_NOT_FOUND` | `which agent` 或设置 `AGENT_BIN` |
| agent 卡住 / 要信任工作区 | 可尝试 `HEADLESS_TRUST_WORKSPACE=true`（知悉风险） |
| `/agent` 拒绝 | `git status` 须干净；若开启批准流则需本机 Approve |
| Telegram 无更新 | 检查 token；本机需能访问 `api.telegram.org` |

### 用 GitHub CLI 创建公开仓库（维护者）

1. 登录（token 失效或换机时必做）：

   ```bash
   gh auth login -h github.com
   ```

2. 在本仓库根目录一键创建并推送（脚本：[scripts/publish-github.sh](scripts/publish-github.sh)）：

   ```bash
   ./scripts/publish-github.sh
   ```

   或手动：

   ```bash
   cd telegram-cursor-bridge
   gh repo create telegram-cursor-bridge --public --source=. --remote=origin --push \
     --description "Telegram bot gateway for local Cursor agent CLI (strict security model)"
   ```

若出现 `Forbidden` 或 `keyring` / token 错误，请重新 `gh auth login`；企业账号需完成 GitHub SSO 授权。

若远程仓库已存在、仅首次关联推送：

```bash
git remote add origin https://github.com/YOUR_USER/telegram-cursor-bridge.git
git branch -M main
git push -u origin main
```

---

## 风险说明

Cursor `agent -p` 在非交互模式下仍可能具备写文件与执行工具的能力；本项目的严格策略用于 **收敛默认攻击面**（只读默认、worktree、sandbox、本机批准）。具体行为以 Cursor 当前版本文档为准。
