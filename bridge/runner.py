"""Run Cursor `agent` CLI as subprocess."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
from pathlib import Path
from typing import List, Optional, Tuple

from bridge.config import Settings
from bridge.db import JobStore
from bridge.logging_util import audit
from bridge.protocol import JobMode

def resolve_agent_bin(agent_bin: str) -> Optional[str]:
    p = shutil.which(agent_bin)
    return p


def build_agent_argv(
    settings: Settings,
    *,
    mode: JobMode,
    prompt: str,
) -> List[str]:
    ws = str(settings.default_workspace)
    agent_path = resolve_agent_bin(settings.agent_bin)
    if not agent_path:
        raise FileNotFoundError(settings.agent_bin)

    argv: List[str] = [
        agent_path,
        "-p",
        prompt,
        "--workspace",
        ws,
        "--output-format",
        "text",
    ]

    if mode.value == "ask":
        argv.extend(["--mode", "ask"])
    elif mode.value == "plan":
        argv.extend(["--plan"])
    elif mode.value == "agent":
        argv.extend(["--worktree", "--sandbox", "enabled"])
    else:
        raise ValueError(f"unknown mode {mode}")

    if settings.headless_trust_workspace:
        argv.append("--trust")

    return argv


async def run_agent_job(
    *,
    settings: Settings,
    store: JobStore,
    job_id: int,
    mode: JobMode,
    prompt: str,
    log: logging.Logger,
) -> Tuple[Optional[int], str]:
    """Run agent; stream combined log to job log file. Returns (exit_code, tail_summary)."""
    log_dir = settings.log_dir
    log_dir.mkdir(parents=True, exist_ok=True)
    job_log_path = log_dir / f"job-{job_id}.log"

    argv = build_agent_argv(settings, mode=mode, prompt=prompt)
    audit(
        log,
        "agent_spawn",
        job_id=job_id,
        mode=mode.value,
        argv=_redact_argv(argv),
        workspace=str(settings.default_workspace),
    )

    env = os.environ.copy()
    # Ensure UTF-8 for logs
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("LC_ALL", "C.UTF-8")

    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=str(settings.default_workspace),
        env=env,
    )

    tail: List[str] = []
    max_tail = 40

    def push_line(line: str) -> None:
        tail.append(line)
        if len(tail) > max_tail:
            tail.pop(0)

    async def drain_and_wait() -> int:
        with job_log_path.open("wb") as f:
            assert proc.stdout is not None
            while True:
                if store.is_cancel_requested(job_id):
                    proc.kill()
                    await proc.wait()
                    push_line("[bridge] cancel requested; process killed")
                    break
                line = await proc.stdout.readline()
                if not line:
                    break
                f.write(line)
                f.flush()
                try:
                    push_line(line.decode("utf-8", errors="replace").rstrip())
                except Exception:
                    push_line("<binary>")
        return int(await proc.wait())

    timeout = float(settings.job_timeout_sec)
    try:
        code = await asyncio.wait_for(drain_and_wait(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        try:
            await asyncio.wait_for(proc.wait(), timeout=15.0)
        except asyncio.TimeoutError:
            pass
        push_line(f"[bridge] job timeout after {timeout}s")
        code = 124

    summary = "\n".join(tail[-20:]) if tail else ""
    return int(code), summary


def _redact_argv(argv: List[str]) -> List[str]:
    out = list(argv)
    # prompt is argv[2] in our construction (-p PROMPT) — redact long prompts
    if len(out) >= 3 and out[1] == "-p":
        p = out[2]
        if len(p) > 120:
            out = out.copy()
            out[2] = p[:60] + "…<redacted>…" + p[-40:]
    return out
