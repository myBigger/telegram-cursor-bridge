import tempfile
from pathlib import Path

from bridge.db import JobStore, JobMode, JobStatus
from bridge.protocol import ErrorCode


def test_claim_respects_caps():
    with tempfile.TemporaryDirectory() as d:
        dbp = Path(d) / "t.sqlite"
        s = JobStore(dbp)

        s.create_job(
            telegram_user_id=1,
            telegram_chat_id=10,
            mode=JobMode.ASK,
            prompt="a",
            status=JobStatus.QUEUED,
        )
        s.create_job(
            telegram_user_id=2,
            telegram_chat_id=20,
            mode=JobMode.ASK,
            prompt="b",
            status=JobStatus.QUEUED,
        )

        j1 = s.claim_next_job(max_concurrent_global=2, max_concurrent_per_user=1)
        assert j1 is not None
        assert j1.status == JobStatus.RUNNING

        j2 = s.claim_next_job(max_concurrent_global=2, max_concurrent_per_user=1)
        assert j2 is not None

        j3 = s.claim_next_job(max_concurrent_global=2, max_concurrent_per_user=1)
        assert j3 is None

        s.update_job(j1.id, status=JobStatus.COMPLETED, exit_code=0)
        s.update_job(j2.id, status=JobStatus.COMPLETED, exit_code=0)

        j4 = s.claim_next_job(max_concurrent_global=2, max_concurrent_per_user=1)
        assert j4 is None


def test_approve_flow():
    with tempfile.TemporaryDirectory() as d:
        s = JobStore(Path(d) / "x.sqlite")
        jid = s.create_job(
            telegram_user_id=9,
            telegram_chat_id=99,
            mode=JobMode.AGENT,
            prompt="x",
            status=JobStatus.NEEDS_LOCAL_APPROVAL,
        )
        assert s.approve_job(jid)
        job = s.get_job(jid)
        assert job is not None
        assert job.status == JobStatus.QUEUED


def test_reject_sets_code():
    with tempfile.TemporaryDirectory() as d:
        s = JobStore(Path(d) / "y.sqlite")
        jid = s.create_job(
            telegram_user_id=9,
            telegram_chat_id=99,
            mode=JobMode.AGENT,
            prompt="x",
            status=JobStatus.NEEDS_LOCAL_APPROVAL,
        )
        assert s.reject_job(jid)
        job = s.get_job(jid)
        assert job is not None
        assert job.status == JobStatus.FAILED
        assert job.error_code == ErrorCode.REJECTED_LOCALLY.value
