import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.persistence import readiness
from app.persistence.database import DatabaseSettings


@pytest.mark.asyncio
@pytest.mark.parametrize(("size", "rejected"), [(12, 0), (20, 4)])
async def test_one_process_and_http_statuses(monkeypatch, size, rejected):
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app

    admitted = asyncio.Event()
    release = asyncio.Event()
    arrivals = 0
    probe = readiness.ReadinessProbe()
    api = create_app()
    api.state.readiness_probe = probe
    original_check = probe.check

    async def counted_check():
        nonlocal arrivals
        arrivals += 1
        if arrivals == size:
            admitted.set()
        return await original_check()

    async def wait():
        await release.wait()
        return 0

    spawn = AsyncMock(return_value=SimpleNamespace(wait=wait, returncode=0))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(probe, "check", counted_check)
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as client:
        async with asyncio.timeout(3), asyncio.TaskGroup() as group:
            requests = [group.create_task(client.get("/readyz")) for _ in range(size)]
            await admitted.wait()
            assert probe._waiters == size - rejected
            release.set()
        codes = [task.result().status_code for task in requests]
        assert codes.count(503) == rejected
        assert codes.count(200) == size - rejected
        spawn.assert_awaited_once()
        assert probe._waiters == 0
        assert (await client.get("/readyz")).status_code == 200
        assert spawn.await_count == 2


@pytest.mark.asyncio
async def test_cancellation_does_not_cancel_shared_probe(monkeypatch):
    both_admitted = asyncio.Event()
    release = asyncio.Event()

    async def run():
        await release.wait()
        return True

    probe = readiness.ReadinessProbe()
    execute = AsyncMock(side_effect=run)
    monkeypatch.setattr(probe, "_run", execute)
    shield = asyncio.shield
    shared = []

    def track_waiter(task):
        shared.append(task)
        if len(shared) == 2:
            both_admitted.set()
        return shield(task)

    monkeypatch.setattr(asyncio, "shield", track_waiter)
    async with asyncio.timeout(3), asyncio.TaskGroup() as group:
        first = group.create_task(probe.check())
        second = group.create_task(probe.check())
        await both_admitted.wait()
        assert shared[0] is shared[1] and probe._waiters == 2
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert not shared[0].done()
        release.set()
    assert second.result()
    execute.assert_awaited_once()
    assert probe._waiters == 0
    await probe.close()
    assert not await probe.check()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["timeout", "unexpected"])
async def test_reaps_process_on_failure(monkeypatch, failure):
    process = Mock(returncode=None)
    process.wait = AsyncMock(
        side_effect=[TimeoutError() if failure == "timeout" else RuntimeError("wait"), -9]
    )
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
    probe = readiness.ReadinessProbe()
    assert not await probe.check()
    process.kill.assert_called_once()
    assert process.wait.await_count == 2
    if failure == "unexpected":
        with pytest.raises(RuntimeError, match="wait"):
            await probe.close()
    else:
        await probe.close()


@pytest.mark.asyncio
async def test_spawn_failure_is_recoverable(monkeypatch):
    spawn = AsyncMock(
        side_effect=[
            OSError("spawn"),
            SimpleNamespace(wait=AsyncMock(return_value=0), returncode=0),
        ]
    )
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    probe = readiness.ReadinessProbe()
    assert not await probe.check()
    assert await probe.check()


@pytest.mark.parametrize("matches", [True, False, None])
def test_child_database_check_logic(monkeypatch, matches):
    engine = MagicMock()
    settings = Mock()
    monkeypatch.setattr(DatabaseSettings, "from_environment", lambda: settings)
    monkeypatch.setattr(readiness, "create_database_engine", lambda *args, **kwargs: engine)
    context = Mock()
    context.get_current_heads.return_value = ("0005_user_management",) if matches else ()
    monkeypatch.setattr(readiness.MigrationContext, "configure", lambda *args, **kwargs: context)
    if matches is None:
        engine.connect.side_effect = SQLAlchemyError("unreachable")
    assert readiness.database_ready() is (matches is True)
    engine.dispose.assert_called_once()


@pytest.mark.asyncio
async def test_individual_wait_deadline_leaves_shared_probe_running(monkeypatch):
    from contextlib import asynccontextmanager

    started = asyncio.Event()
    release = asyncio.Event()
    expire = asyncio.Event()
    actual_timeout = asyncio.timeout
    calls = 0

    @asynccontextmanager
    async def wait_deadline(seconds):
        nonlocal calls
        calls += 1
        if calls == 1:
            async with actual_timeout(None) as deadline:
                async with asyncio.TaskGroup() as group:

                    async def expire_when_released():
                        await expire.wait()
                        deadline.reschedule(asyncio.get_running_loop().time())

                    group.create_task(expire_when_released())
                    yield
        else:
            async with actual_timeout(seconds):
                yield

    async def run():
        started.set()
        await release.wait()
        return True

    probe = readiness.ReadinessProbe()
    monkeypatch.setattr(probe, "_run", run)
    monkeypatch.setattr(asyncio, "timeout", wait_deadline)
    async with actual_timeout(3), asyncio.TaskGroup() as group:
        first = group.create_task(probe.check())
        await started.wait()
        second = group.create_task(probe.check())
        expire.set()
        assert not await first
        assert probe._waiters == 1
        release.set()
    assert second.result()
    assert probe._waiters == 0
