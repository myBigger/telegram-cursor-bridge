"""Frozen protocol: command names, job states, error codes."""

from enum import Enum


class ErrorCode(str, Enum):
    REJECTED_LOCALLY = "E_REJECTED_LOCALLY"
    UNAUTHORIZED = "E_UNAUTHORIZED"
    NOT_PRIVATE = "E_NOT_PRIVATE"
    RATE_LIMIT = "E_RATE_LIMIT"
    CONCURRENCY = "E_CONCURRENCY"
    UNKNOWN_COMMAND = "E_UNKNOWN_COMMAND"
    EMPTY_PROMPT = "E_EMPTY_PROMPT"
    NOT_GIT = "E_NOT_GIT"
    DIRTY_WORKTREE = "E_DIRTY_WORKTREE"
    AGENT_NOT_FOUND = "E_AGENT_NOT_FOUND"
    AGENT_FAILED = "E_AGENT_FAILED"
    JOB_NOT_FOUND = "E_JOB_NOT_FOUND"
    APPROVAL_PENDING = "E_APPROVAL_PENDING"
    INTERNAL = "E_INTERNAL"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    NEEDS_LOCAL_APPROVAL = "needs_local_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class JobMode(str, Enum):
    ASK = "ask"
    PLAN = "plan"
    AGENT = "agent"


# Commands (Telegram)
CMD_HELP = "/help"
CMD_STATUS = "/status"
CMD_ASK = "/ask"
CMD_PLAN = "/plan"
CMD_AGENT = "/agent"
CMD_JOBS = "/jobs"
CMD_JOB = "/job"
CMD_CANCEL = "/cancel"
