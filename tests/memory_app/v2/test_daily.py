import asyncio
import threading

from fastapi import FastAPI
import pytest

from backend.memory_app.v2.daily import DailyJobs, install_daily_jobs


def test_startup_does_not_wait_for_slow_daily_job():
    app = FastAPI()
    jobs = install_daily_jobs(app)
    entered, release = threading.Event(), threading.Event()

    def slow():
        entered.set()
        release.wait(2)

    jobs.register("slow", slow)

    async def exercise():
        lifespan = app.router.lifespan_context(app)
        try:
            await asyncio.wait_for(lifespan.__aenter__(), 0.1)
            assert not entered.is_set()
            assert jobs.task is not None
        finally:
            release.set()
            await lifespan.__aexit__(None, None, None)

    asyncio.run(exercise())


def test_first_run_waits_for_delay_then_repeats_and_stops():
    async def exercise():
        jobs = DailyJobs(initial_delay=0.03, interval=0.03)
        calls, first, repeated = [], asyncio.Event(), asyncio.Event()
        loop = asyncio.get_running_loop()

        def callback():
            calls.append(loop.time())
            loop.call_soon_threadsafe((first if len(calls) == 1 else repeated).set)

        jobs.register("tick", callback)
        started = loop.time()
        await jobs.start()
        assert calls == []
        await asyncio.wait_for(first.wait(), 1)
        assert calls[0] - started >= 0.03
        await asyncio.wait_for(repeated.wait(), 1)
        assert calls[1] - calls[0] >= 0.03
        await jobs.stop()
        count = len(calls)
        await asyncio.sleep(0.05)
        assert len(calls) == count
        assert jobs.task.done()

    asyncio.run(exercise())


def test_shutdown_before_first_run_cancels_pending_job():
    async def exercise():
        jobs, calls = DailyJobs(), []
        jobs.register("tick", lambda: calls.append(True))
        await jobs.start()
        await jobs.stop()
        assert calls == []
        assert jobs.task.done()

    asyncio.run(exercise())


@pytest.mark.parametrize('deleting', [False, True])
def test_real_server_admission_keeps_disabled_or_deleting_maintenance_stoppable(tmp_path, deleting):
    from backend.memory_app.server_jobs import ServerJobScheduler
    from backend.memory_app.v2.server_deletion import ServerUserDeletion
    from core.storage_provider import SQLiteStructuredRecordStore
    from tests.memory_app.v2.test_server_jobs import setup

    users, admin, user, _other = setup(tmp_path)
    user_id = user['user_id']
    disabled = users.update(admin, user_id, disabled=True, expected_revision=user['revision'])
    records = SQLiteStructuredRecordStore(users.root_for(user_id) / '.rebuild-data/structured-records.sqlite3')
    async def exercise():
        scheduler = ServerJobScheduler(users)
        if deleting:
            deletion = ServerUserDeletion(users, None, scheduler)
            deletion._prepare(admin, user_id, disabled['revision'], user_id)
        jobs = DailyJobs(records=records, server_jobs=scheduler, user_id=user_id,
            initial_delay=0, check_interval=0.01)
        try:
            await jobs.start()
            await asyncio.sleep(0.04)
            assert not jobs.task.done()
            assert scheduler.pending_for(user_id) == 0
            assert records.list_all() == ()
            await jobs.stop()
            assert jobs.task.done() and jobs.task.cancelled()
        finally:
            await scheduler.close()

    asyncio.run(exercise())


def test_real_server_admission_preserves_quota_failures(tmp_path):
    from backend.memory_app.server_jobs import QuotaError, ServerJobScheduler
    from tests.memory_app.v2.test_server_jobs import setup

    users, admin, user, _other = setup(tmp_path)
    user_id = user['user_id']
    users.update(admin, user_id, job_minutes_per_day=0, expected_revision=user['revision'])

    async def exercise():
        scheduler = ServerJobScheduler(users)
        jobs = DailyJobs(server_jobs=scheduler, user_id=user_id)
        try:
            with pytest.raises(QuotaError, match='^job_quota_exceeded$'):
                await jobs._run_background(lambda: None)
            assert scheduler.pending_for(user_id) == 0
        finally:
            await scheduler.close()

    asyncio.run(exercise())
