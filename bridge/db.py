"""SQLite job queue."""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from bridge.protocol import ErrorCode, JobMode, JobStatus


@dataclass
class Job:
    id: int
    telegram_user_id: int
    telegram_chat_id: int
    mode: JobMode
    prompt: str
    status: JobStatus
    exit_code: Optional[int]
    error_code: Optional[str]
    agent_log_path: Optional[str]
    worktree_path: Optional[str]
    created_at: float
    updated_at: float
    cancel_requested: bool


class JobStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS jobs (
                      id INTEGER PRIMARY KEY AUTOINCREMENT,
                      telegram_user_id INTEGER NOT NULL,
                      telegram_chat_id INTEGER NOT NULL,
                      mode TEXT NOT NULL,
                      prompt TEXT NOT NULL,
                      status TEXT NOT NULL,
                      exit_code INTEGER,
                      error_code TEXT,
                      agent_log_path TEXT,
                      worktree_path TEXT,
                      created_at REAL NOT NULL,
                      updated_at REAL NOT NULL,
                      cancel_requested INTEGER NOT NULL DEFAULT 0
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def create_job(
        self,
        *,
        telegram_user_id: int,
        telegram_chat_id: int,
        mode: JobMode,
        prompt: str,
        status: JobStatus,
        agent_log_path: Optional[str] = None,
        worktree_path: Optional[str] = None,
        error_code: Optional[str] = None,
    ) -> int:
        now = time.time()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    """
                    INSERT INTO jobs (
                      telegram_user_id, telegram_chat_id, mode, prompt, status,
                      exit_code, error_code, agent_log_path, worktree_path,
                      created_at, updated_at, cancel_requested
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,0)
                    """,
                    (
                        telegram_user_id,
                        telegram_chat_id,
                        mode.value,
                        prompt,
                        status.value,
                        None,
                        error_code,
                        agent_log_path,
                        worktree_path,
                        now,
                        now,
                    ),
                )
                conn.commit()
                return int(cur.lastrowid)
            finally:
                conn.close()

    def update_job(
        self,
        job_id: int,
        *,
        status: Optional[JobStatus] = None,
        exit_code: Optional[int] = None,
        error_code: Optional[str] = None,
        agent_log_path: Optional[str] = None,
        worktree_path: Optional[str] = None,
    ) -> None:
        fields: list[str] = []
        values: list[object] = []
        if status is not None:
            fields.append("status = ?")
            values.append(status.value)
        if exit_code is not None:
            fields.append("exit_code = ?")
            values.append(exit_code)
        if error_code is not None:
            fields.append("error_code = ?")
            values.append(error_code)
        if agent_log_path is not None:
            fields.append("agent_log_path = ?")
            values.append(agent_log_path)
        if worktree_path is not None:
            fields.append("worktree_path = ?")
            values.append(worktree_path)
        if not fields:
            return
        fields.append("updated_at = ?")
        values.append(time.time())
        values.append(job_id)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    f"UPDATE jobs SET {', '.join(fields)} WHERE id = ?",
                    values,
                )
                conn.commit()
            finally:
                conn.close()

    def request_cancel(self, job_id: int, telegram_user_id: int) -> bool:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE jobs SET cancel_requested = 1, updated_at = ? "
                    "WHERE id = ? AND telegram_user_id = ? AND status IN (?, ?)",
                    (
                        time.time(),
                        job_id,
                        telegram_user_id,
                        JobStatus.QUEUED.value,
                        JobStatus.RUNNING.value,
                    ),
                )
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    def get_job(self, job_id: int) -> Optional[Job]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
                return _row_to_job(row) if row else None
            finally:
                conn.close()

    def list_recent_jobs(self, *, limit: int = 10) -> List[Job]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT * FROM jobs ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
                return [_row_to_job(r) for r in rows]
            finally:
                conn.close()

    def count_running_for_user(self, telegram_user_id: int) -> int:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM jobs WHERE telegram_user_id = ? AND status = ?",
                    (telegram_user_id, JobStatus.RUNNING.value),
                ).fetchone()
                return int(row[0]) if row else 0
            finally:
                conn.close()

    def count_running_global(self) -> int:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM jobs WHERE status = ?",
                    (JobStatus.RUNNING.value,),
                ).fetchone()
                return int(row[0]) if row else 0
            finally:
                conn.close()

    def count_queued_for_user(self, telegram_user_id: int) -> int:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM jobs WHERE telegram_user_id = ? AND status = ?",
                    (telegram_user_id, JobStatus.QUEUED.value),
                ).fetchone()
                return int(row[0]) if row else 0
            finally:
                conn.close()

    def next_runnable_job(self) -> Optional[int]:
        """Oldest queued job id, if any."""
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT id FROM jobs WHERE status = ? ORDER BY id ASC LIMIT 1",
                    (JobStatus.QUEUED.value,),
                ).fetchone()
                return int(row[0]) if row else None
            finally:
                conn.close()

    def claim_next_job(
        self,
        *,
        max_concurrent_global: int,
        max_concurrent_per_user: int,
    ) -> Optional[Job]:
        """Atomically claim oldest eligible queued job, respecting concurrency caps."""
        with self._lock:
            conn = self._connect()
            try:
                g = conn.execute(
                    "SELECT COUNT(*) FROM jobs WHERE status = ?",
                    (JobStatus.RUNNING.value,),
                ).fetchone()
                if g and int(g[0]) >= max_concurrent_global:
                    return None
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE status = ? ORDER BY id ASC LIMIT 50",
                    (JobStatus.QUEUED.value,),
                ).fetchall()
                for row in rows:
                    uid = int(row["telegram_user_id"])
                    u = conn.execute(
                        "SELECT COUNT(*) FROM jobs WHERE telegram_user_id = ? AND status = ?",
                        (uid, JobStatus.RUNNING.value),
                    ).fetchone()
                    if u and int(u[0]) >= max_concurrent_per_user:
                        continue
                    jid = int(row["id"])
                    cur = conn.execute(
                        "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
                        (JobStatus.RUNNING.value, time.time(), jid, JobStatus.QUEUED.value),
                    )
                    if cur.rowcount == 1:
                        conn.commit()
                        row2 = conn.execute("SELECT * FROM jobs WHERE id = ?", (jid,)).fetchone()
                        return _row_to_job(row2) if row2 else None
                conn.commit()
                return None
            finally:
                conn.close()

    def list_pending_approval(self) -> List[Job]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE status = ? ORDER BY id ASC",
                    (JobStatus.NEEDS_LOCAL_APPROVAL.value,),
                ).fetchall()
                return [_row_to_job(r) for r in rows]
            finally:
                conn.close()

    def approve_job(self, job_id: int) -> bool:
        """needs_local_approval -> queued."""
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE jobs SET status = ?, updated_at = ?, error_code = NULL "
                    "WHERE id = ? AND status = ?",
                    (
                        JobStatus.QUEUED.value,
                        time.time(),
                        job_id,
                        JobStatus.NEEDS_LOCAL_APPROVAL.value,
                    ),
                )
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    def reject_job(self, job_id: int) -> bool:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE jobs SET status = ?, updated_at = ?, error_code = ? "
                    "WHERE id = ? AND status = ?",
                    (
                        JobStatus.FAILED.value,
                        time.time(),
                        ErrorCode.REJECTED_LOCALLY.value,
                        job_id,
                        JobStatus.NEEDS_LOCAL_APPROVAL.value,
                    ),
                )
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    def is_cancel_requested(self, job_id: int) -> bool:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT cancel_requested FROM jobs WHERE id = ?", (job_id,)
                ).fetchone()
                return bool(row and row[0]) if row else False
            finally:
                conn.close()


def _row_to_job(row: sqlite3.Row) -> Job:
    return Job(
        id=int(row["id"]),
        telegram_user_id=int(row["telegram_user_id"]),
        telegram_chat_id=int(row["telegram_chat_id"]),
        mode=JobMode(row["mode"]),
        prompt=str(row["prompt"]),
        status=JobStatus(row["status"]),
        exit_code=int(row["exit_code"]) if row["exit_code"] is not None else None,
        error_code=str(row["error_code"]) if row["error_code"] is not None else None,
        agent_log_path=str(row["agent_log_path"]) if row["agent_log_path"] else None,
        worktree_path=str(row["worktree_path"]) if row["worktree_path"] else None,
        created_at=float(row["created_at"]),
        updated_at=float(row["updated_at"]),
        cancel_requested=bool(row["cancel_requested"]),
    )
