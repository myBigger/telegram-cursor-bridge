"""Load configuration from environment (.env supported)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv


def _parse_ids(raw: Optional[str]) -> List[int]:
    if not raw:
        return []
    out: List[int] = []
    for part in raw.replace(" ", "").split(","):
        if not part:
            continue
        out.append(int(part))
    return out


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    allowed_telegram_user_ids: tuple[int, ...]
    default_workspace: Path
    agent_bin: str
    database_path: Path
    admin_bind: str
    admin_port: int
    admin_token: str
    require_local_approval_for_agent: bool
    rate_limit_per_min: int
    max_concurrent_jobs_per_user: int
    max_concurrent_jobs_global: int
    job_timeout_sec: int
    log_dir: Path
    headless_trust_workspace: bool
    poll_timeout_sec: int

    @staticmethod
    def load() -> Settings:
        env_path = os.environ.get("BRIDGE_ENV_FILE")
        if env_path:
            load_dotenv(env_path, override=True)
        else:
            load_dotenv(override=False)

        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        if not token:
            raise ValueError("TELEGRAM_BOT_TOKEN is required")

        ids = tuple(_parse_ids(os.environ.get("ALLOWED_TELEGRAM_USER_IDS", "")))
        if not ids:
            raise ValueError("ALLOWED_TELEGRAM_USER_IDS must list at least one numeric user id")

        ws = Path(os.environ.get("DEFAULT_WORKSPACE", "").strip()).expanduser().resolve()
        if not ws.is_dir():
            raise ValueError(f"DEFAULT_WORKSPACE must be an existing directory: {ws}")

        db = Path(
            os.environ.get("DATABASE_PATH", "").strip()
            or (Path.home() / ".cursor-bridge" / "jobs.sqlite")
        ).expanduser()
        log_dir = Path(os.environ.get("LOG_DIR", "").strip() or (Path.home() / ".cursor-bridge" / "logs")).expanduser()

        admin_token = os.environ.get("ADMIN_TOKEN", "").strip()
        if not admin_token:
            raise ValueError("ADMIN_TOKEN is required (secret for loopback admin UI)")

        return Settings(
            telegram_bot_token=token,
            allowed_telegram_user_ids=ids,
            default_workspace=ws,
            agent_bin=os.environ.get("AGENT_BIN", "agent").strip() or "agent",
            database_path=db,
            admin_bind=os.environ.get("ADMIN_BIND", "127.0.0.1").strip() or "127.0.0.1",
            admin_port=int(os.environ.get("ADMIN_PORT", "18765")),
            admin_token=admin_token,
            require_local_approval_for_agent=_bool_env("REQUIRE_LOCAL_APPROVAL_FOR_AGENT", True),
            rate_limit_per_min=int(os.environ.get("RATE_LIMIT_PER_MIN", "20")),
            max_concurrent_jobs_per_user=int(os.environ.get("MAX_CONCURRENT_JOBS_PER_USER", "1")),
            max_concurrent_jobs_global=int(os.environ.get("MAX_CONCURRENT_JOBS_GLOBAL", "2")),
            job_timeout_sec=int(os.environ.get("JOB_TIMEOUT_SEC", "3600")),
            log_dir=log_dir,
            headless_trust_workspace=_bool_env("HEADLESS_TRUST_WORKSPACE", False),
            poll_timeout_sec=int(os.environ.get("TELEGRAM_POLL_TIMEOUT_SEC", "50")),
        )


def _bool_env(key: str, default: bool) -> bool:
    v = os.environ.get(key)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")
