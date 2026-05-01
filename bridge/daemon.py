"""Async daemon: Telegram long polling + job worker."""

from __future__ import annotations

import asyncio
import logging
from typing import Optional, Tuple
from bridge.admin_http import start_admin_server
from bridge.config import Settings
from bridge.db import JobStore, JobStatus
from bridge.handlers import HandlerContext, handle_message
from bridge.logging_util import audit, setup_logging
from bridge.protocol import ErrorCode, JobMode
from bridge.ratelimit import RateLimiter
from bridge.runner import resolve_agent_bin, run_agent_job
from bridge.telegram_client import TelegramClient


def main() -> None:
    asyncio.run(amain())


async def amain() -> None:
    settings = Settings.load()
    log = setup_logging(settings.log_dir)
    store = JobStore(settings.database_path)
    start_admin_server(settings, store, log)

    tg = TelegramClient(settings.telegram_bot_token, poll_timeout_sec=settings.poll_timeout_sec)
    limiter = RateLimiter(max_events_per_minute=settings.rate_limit_per_min)

    outbox: asyncio.Queue[Tuple[int, str, Optional[int]]] = asyncio.Queue()

    async def notify(chat_id: int, text: str, reply_to: Optional[int]) -> None:
        await outbox.put((chat_id, text, reply_to))

    async def sender_loop() -> None:
        while True:
            chat_id, text, reply_to = await outbox.get()
            try:
                await tg.send_message(chat_id=chat_id, text=text, reply_to_message_id=reply_to)
            except Exception as e:
                log.exception("send_message failed: %s", e)

    ctx = HandlerContext(
        settings=settings,
        store=store,
        rate_limiter=limiter,
        log=log,
        notify=notify,
    )

    async def worker_loop() -> None:
        while True:
            await asyncio.sleep(0.2)
            job = store.claim_next_job(
                max_concurrent_global=settings.max_concurrent_jobs_global,
                max_concurrent_per_user=settings.max_concurrent_jobs_per_user,
            )
            if job is None:
                continue
            log_path = str(settings.log_dir / f"job-{job.id}.log")
            store.update_job(job.id, agent_log_path=log_path)
            audit(
                log,
                "job_start",
                job_id=job.id,
                mode=job.mode.value,
                user_id=job.telegram_user_id,
            )
            try:
                if not resolve_agent_bin(settings.agent_bin):
                    raise FileNotFoundError(settings.agent_bin)
                code, tail = await run_agent_job(
                    settings=settings,
                    store=store,
                    job_id=job.id,
                    mode=job.mode,
                    prompt=job.prompt,
                    log=log,
                )
            except FileNotFoundError:
                store.update_job(
                    job.id,
                    status=JobStatus.FAILED,
                    exit_code=127,
                    error_code=ErrorCode.AGENT_NOT_FOUND.value,
                )
                await notify(
                    job.telegram_chat_id,
                    f"Job #{job.id} 失败: {ErrorCode.AGENT_NOT_FOUND.value}",
                    None,
                )
                continue
            except Exception as e:
                log.exception("job %s failed", job.id)
                store.update_job(
                    job.id,
                    status=JobStatus.FAILED,
                    exit_code=1,
                    error_code=ErrorCode.INTERNAL.value,
                )
                await notify(job.telegram_chat_id, f"Job #{job.id} 内部错误: {e}", None)
                continue

            if store.is_cancel_requested(job.id):
                store.update_job(job.id, status=JobStatus.CANCELLED, exit_code=code)
                await notify(job.telegram_chat_id, f"Job #{job.id} 已取消。", None)
                continue

            if code == 0:
                wt = None
                if job.mode == JobMode.AGENT:
                    wt = "~/.cursor/worktrees (由 Cursor CLI 管理)"
                    store.update_job(
                        job.id,
                        status=JobStatus.COMPLETED,
                        exit_code=0,
                        worktree_path=wt,
                    )
                else:
                    store.update_job(job.id, status=JobStatus.COMPLETED, exit_code=0)
                audit(
                    log,
                    "job_done",
                    job_id=job.id,
                    mode=job.mode.value,
                    exit_code=0,
                    worktree_path=wt,
                )
                msg = f"Job #{job.id} 完成。\n```\n{tail[:3500]}\n```"
            else:
                store.update_job(
                    job.id,
                    status=JobStatus.FAILED,
                    exit_code=code,
                    error_code=ErrorCode.AGENT_FAILED.value,
                )
                msg = f"Job #{job.id} 失败 exit={code} {ErrorCode.AGENT_FAILED.value}\n```\n{tail[:3500]}\n```"
            await notify(job.telegram_chat_id, msg, None)

    async def poll_loop() -> None:
        offset: Optional[int] = None
        while True:
            try:
                updates = await tg.get_updates(offset)
            except Exception as e:
                log.warning("getUpdates: %s", e)
                await asyncio.sleep(2)
                continue
            for u in updates:
                offset = int(u["update_id"]) + 1
                msg = u.get("message") or u.get("edited_message")
                if not msg:
                    continue
                chat = msg.get("chat") or {}
                user = msg.get("from") or {}
                text = (msg.get("text") or "").strip()
                if not text:
                    continue
                chat_id = int(chat["id"])
                chat_type = str(chat.get("type") or "")
                user_id = int(user.get("id") or 0)
                reply_to = msg.get("message_id")
                rid = int(reply_to) if reply_to is not None else None
                try:
                    await handle_message(
                        ctx,
                        chat_id=chat_id,
                        user_id=user_id,
                        chat_type=chat_type,
                        text=text,
                        reply_to_message_id=rid,
                    )
                except Exception:
                    log.exception("handle_message")

    await asyncio.gather(
        poll_loop(),
        worker_loop(),
        sender_loop(),
    )
