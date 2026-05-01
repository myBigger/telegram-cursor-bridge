"""Parse Telegram text and perform command actions."""

from __future__ import annotations

import asyncio
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Coroutine, Optional

from bridge.config import Settings
from bridge.db import Job, JobStore
from bridge.git_util import is_git_repo, working_tree_clean
from bridge.ratelimit import RateLimiter
from bridge.protocol import (
    CMD_AGENT,
    CMD_ASK,
    CMD_CANCEL,
    CMD_HELP,
    CMD_JOB,
    CMD_JOBS,
    CMD_PLAN,
    CMD_STATUS,
    ErrorCode,
    JobMode,
    JobStatus,
)
from bridge.runner import resolve_agent_bin

if TYPE_CHECKING:
    import logging


@dataclass
class HandlerContext:
    settings: Settings
    store: JobStore
    rate_limiter: RateLimiter
    log: "logging.Logger"
    notify: Callable[[int, str, Optional[int]], Coroutine[Any, Any, None]]


def _normalize_cmd(first_token: str) -> str:
    t = first_token.strip()
    if "@" in t:
        t = t.split("@", 1)[0]
    return t.lower()


def parse_command(text: str) -> tuple[str, str]:
    """Return (verb, rest). verb is 'ask'|'plan'|'agent'|'help'|... or 'raw_ask' for plain text."""
    t = (text or "").strip()
    if not t:
        return ("empty", "")
    if not t.startswith("/"):
        return ("ask", t)
    parts = t.split(maxsplit=1)
    cmd = _normalize_cmd(parts[0])
    rest = parts[1].strip() if len(parts) > 1 else ""
    mapping = {
        "/help": "help",
        "/start": "help",
        CMD_HELP: "help",
        CMD_STATUS: "status",
        CMD_ASK: "ask",
        CMD_PLAN: "plan",
        CMD_AGENT: "agent",
        CMD_JOBS: "jobs",
        CMD_JOB: "job",
        CMD_CANCEL: "cancel",
    }
    verb = mapping.get(cmd, "unknown")
    return (verb, rest)


async def handle_message(
    ctx: HandlerContext,
    *,
    chat_id: int,
    user_id: int,
    chat_type: str,
    text: str,
    reply_to_message_id: Optional[int],
) -> None:
    settings = ctx.settings
    if chat_type != "private":
        await ctx.notify(chat_id, "仅支持私聊。", reply_to_message_id)
        return
    if user_id not in settings.allowed_telegram_user_ids:
        await ctx.notify(chat_id, "未授权。", reply_to_message_id)
        return
    if not ctx.rate_limiter.allow(user_id):
        await ctx.notify(
            chat_id,
            f"触发速率限制（每 {settings.rate_limit_per_min} 条/分钟）。",
            reply_to_message_id,
        )
        return

    verb, rest = parse_command(text)

    if verb == "empty":
        await ctx.notify(chat_id, "发送 /help 查看用法。", reply_to_message_id)
        return
    if verb == "unknown":
        await ctx.notify(chat_id, f"未知命令。{ErrorCode.UNKNOWN_COMMAND.value}", reply_to_message_id)
        return

    if verb == "help":
        await ctx.notify(chat_id, _help_text(settings), reply_to_message_id)
        return

    if verb == "status":
        body = await _status_body(settings)
        await ctx.notify(chat_id, body, reply_to_message_id)
        return

    if verb == "jobs":
        jobs = ctx.store.list_recent_jobs(limit=10)
        lines = ["最近任务:"]
        for j in jobs:
            lines.append(f"#{j.id} {j.mode.value} {j.status.value}")
        await ctx.notify(chat_id, "\n".join(lines) if jobs else "暂无任务。", reply_to_message_id)
        return

    if verb == "job":
        if not rest.isdigit():
            await ctx.notify(chat_id, "用法: /job <id>", reply_to_message_id)
            return
        jid = int(rest)
        job = ctx.store.get_job(jid)
        if not job or job.telegram_user_id != user_id:
            await ctx.notify(chat_id, ErrorCode.JOB_NOT_FOUND.value, reply_to_message_id)
            return
        msg = _format_job_detail(job)
        await ctx.notify(chat_id, msg, reply_to_message_id)
        return

    if verb == "cancel":
        if not rest.isdigit():
            await ctx.notify(chat_id, "用法: /cancel <id>", reply_to_message_id)
            return
        jid = int(rest)
        ok = ctx.store.request_cancel(jid, user_id)
        await ctx.notify(
            chat_id,
            "已请求取消。" if ok else "无法取消（任务不存在或已结束）。",
            reply_to_message_id,
        )
        return

    if verb in ("ask", "plan", "agent"):
        if not rest.strip():
            await ctx.notify(chat_id, ErrorCode.EMPTY_PROMPT.value, reply_to_message_id)
            return
        mode = JobMode.ASK if verb == "ask" else JobMode.PLAN if verb == "plan" else JobMode.AGENT
        await _enqueue_mode(
            ctx,
            chat_id=chat_id,
            user_id=user_id,
            mode=mode,
            prompt=rest.strip(),
            reply_to_message_id=reply_to_message_id,
        )
        return


def _help_text(settings: Settings) -> str:
    return (
        "Telegram → Cursor agent（严格模式）\n\n"
        "默认：只读 /ask。\n"
        "/plan — 规划模式\n"
        "/agent — 仅在干净 git 工作区 + worktree + sandbox；"
        f"{'需本机批准后执行' if settings.require_local_approval_for_agent else '直接入队'}\n\n"
        "/status /jobs /job <id> /cancel <id>\n"
        f"Workspace: {settings.default_workspace}\n"
        f"本机管理台: http://{settings.admin_bind}:{settings.admin_port}/?token=…\n"
        "token 仅保存在本机环境变量 ADMIN_TOKEN；请在本机浏览器打开，勿粘贴到 Telegram。\n"
        "也可用: bridge-admin approve <id>"
    )


async def _status_body(settings: Settings) -> str:
    agent = resolve_agent_bin(settings.agent_bin)
    agent_line = f"agent: {agent or 'NOT FOUND'}"
    if agent:
        try:
            r = await asyncio.to_thread(
                subprocess.run,
                [agent, "status"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=str(settings.default_workspace),
            )
            tail = (r.stdout or r.stderr or "").strip()[:800]
            agent_line += f"\n```\n{tail}\n```"
        except Exception as e:
            agent_line += f"\n(status 失败: {e})"
    return agent_line


def _format_job_detail(job: Job) -> str:
    lines = [
        f"Job #{job.id}",
        f"mode={job.mode.value} status={job.status.value}",
    ]
    if job.exit_code is not None:
        lines.append(f"exit={job.exit_code}")
    if job.error_code:
        lines.append(f"err={job.error_code}")
    if job.agent_log_path:
        lines.append(f"log={job.agent_log_path}")
    if job.worktree_path:
        lines.append(f"worktree={job.worktree_path}")
    return "\n".join(lines)


async def _enqueue_mode(
    ctx: HandlerContext,
    *,
    chat_id: int,
    user_id: int,
    mode: JobMode,
    prompt: str,
    reply_to_message_id: Optional[int],
) -> None:
    settings = ctx.settings
    ws: Path = settings.default_workspace

    if mode == JobMode.AGENT:
        if not is_git_repo(ws):
            await ctx.notify(chat_id, ErrorCode.NOT_GIT.value, reply_to_message_id)
            return
        clean, detail = await asyncio.to_thread(working_tree_clean, ws)
        if not clean:
            await ctx.notify(
                chat_id,
                f"{ErrorCode.DIRTY_WORKTREE.value}\n请先提交或 stash：\n{detail[:1500]}",
                reply_to_message_id,
            )
            return
        if not resolve_agent_bin(settings.agent_bin):
            await ctx.notify(chat_id, ErrorCode.AGENT_NOT_FOUND.value, reply_to_message_id)
            return

        if settings.require_local_approval_for_agent:
            jid = ctx.store.create_job(
                telegram_user_id=user_id,
                telegram_chat_id=chat_id,
                mode=mode,
                prompt=prompt,
                status=JobStatus.NEEDS_LOCAL_APPROVAL,
            )
            url = f"http://{settings.admin_bind}:{settings.admin_port}/?token={settings.admin_token}"
            await ctx.notify(
                chat_id,
                f"Job #{jid} 等待本机批准。\n在电脑浏览器打开管理台（loopback）：\n{url}\n"
                f"或运行: bridge-admin approve {jid}",
                reply_to_message_id,
            )
            return

    if not resolve_agent_bin(settings.agent_bin):
        await ctx.notify(chat_id, ErrorCode.AGENT_NOT_FOUND.value, reply_to_message_id)
        return

    # Concurrency: count queued+running for user
    ru = ctx.store.count_running_for_user(user_id) + ctx.store.count_queued_for_user(user_id)
    if ru >= settings.max_concurrent_jobs_per_user:
        await ctx.notify(chat_id, ErrorCode.CONCURRENCY.value, reply_to_message_id)
        return
    rg = ctx.store.count_running_global()
    if rg >= settings.max_concurrent_jobs_global:
        await ctx.notify(chat_id, ErrorCode.CONCURRENCY.value, reply_to_message_id)
        return

    jid = ctx.store.create_job(
        telegram_user_id=user_id,
        telegram_chat_id=chat_id,
        mode=mode,
        prompt=prompt,
        status=JobStatus.QUEUED,
    )
    await ctx.notify(
        chat_id,
        f"已入队 Job #{jid}（{mode.value}）。完成后会推送结果。",
        reply_to_message_id,
    )
