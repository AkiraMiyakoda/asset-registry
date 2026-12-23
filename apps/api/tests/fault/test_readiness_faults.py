import asyncio
import os
import signal
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import psycopg
import pytest

from app.main import create_app
from app.persistence.readiness import ReadinessProbe
from tests.conftest import eventually


@pytest.fixture
def observed_api(compose, monkeypatch):
    # Only migrate and db run in Compose. The ASGI app uses the production
    # lifespan and real subprocesses without a periodic health check.
    assert not compose("ps", "--status", "running", "-q", "api")
    for name, value in {
        "DB_HOST": "127.0.0.1",
        "DB_PORT": os.environ["TEST_DB_PORT"],
        "DB_NAME": "asset_registry_test",
        "DB_USER": "asset_app",
        "DB_PASSWORD_FILE": os.environ["TEST_DB_APP_FILE"],
    }.items():
        monkeypatch.setenv(name, value)

    app = create_app()
    processes: list[asyncio.subprocess.Process] = []
    spawn = asyncio.create_subprocess_exec

    async def observed_spawn(*args, **kwargs):
        proc = await spawn(*args, **kwargs)
        processes.append(proc)
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", observed_spawn)
    return SimpleNamespace(app=app, processes=processes)


@pytest.mark.asyncio
async def test_new_connection_without_handshake(observed_api, monkeypatch):
    accepted = asyncio.Event()
    disconnected = asyncio.Event()

    async def listen(reader, writer):
        accepted.set()
        try:
            # Drain the request without completing the protocol handshake.
            while await reader.read(1024):
                pass
        finally:
            writer.close()
            await writer.wait_closed()
            disconnected.set()

    server = await asyncio.start_server(listen, "127.0.0.1", 0)
    assert server.sockets
    async with server:
        monkeypatch.setenv("DB_PORT", str(server.sockets[0].getsockname()[1]))
        app = observed_api.app
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            start = time.monotonic()
            async with asyncio.timeout(7), asyncio.TaskGroup() as group:
                result = group.create_task(client.get("/readyz"))
                await accepted.wait()
                assert (await client.get("/healthz")).status_code == 200
            elapsed = time.monotonic() - start
            assert result.result().status_code == 503 and elapsed <= 5
            await asyncio.wait_for(disconnected.wait(), timeout=2)
            assert len(observed_api.processes) == 1
            child = observed_api.processes[0]
            assert child.returncode is not None and not Path(f"/proc/{child.pid}").exists()
            assert app.state.readiness_probe._waiters == 0
    print(f"accepted silent handshake: {elapsed:.3f}s")


@pytest.mark.asyncio
@pytest.mark.parametrize("pause_db", [False, True], ids=["healthy-shared", "authenticated-pause"])
async def test_live_parallel_readiness(compose, observed_api, monkeypatch, pause_db):
    conninfo = psycopg.conninfo.make_conninfo(
        "",
        host="127.0.0.1",
        port=os.environ["TEST_DB_PORT"],
        dbname="asset_registry_test",
        user="postgres",
        password=os.environ["POSTGRES_ADMIN_PASSWORD"],
        connect_timeout=3,
    )
    app = observed_api.app
    processes = observed_api.processes

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        probe: ReadinessProbe = app.state.readiness_probe
        all_admitted = asyncio.Event()
        joined = []
        shield = asyncio.shield

        def observe_join(task):
            if task is probe._active:
                joined.append(task)
                if len(joined) == 12:
                    all_admitted.set()
            return shield(task)

        with (
            psycopg.connect(conninfo, autocommit=True) as observer,
            psycopg.connect(conninfo) as locker,
        ):

            def probe_sessions(waiting: bool = False) -> list[tuple[int]]:
                query = """
                    SELECT pid FROM pg_stat_activity
                    WHERE application_name = 'asset_registry_readiness'
                      AND usename = 'asset_app' AND datname = 'asset_registry_test'
                    """
                if waiting:
                    query += " AND wait_event_type = 'Lock'"
                return observer.execute(query).fetchall()

            locker.execute("LOCK TABLE migration.alembic_version IN ACCESS EXCLUSIVE MODE")
            paused = False
            start = time.monotonic()
            try:
                with monkeypatch.context() as patch:
                    patch.setattr(asyncio, "shield", observe_join)
                    async with asyncio.timeout(8), asyncio.TaskGroup() as group:
                        requests = [group.create_task(client.get("/readyz")) for _ in range(12)]
                        await all_admitted.wait()
                        assert len(set(joined)) == 1 and probe._waiters == 12
                        sessions = await asyncio.to_thread(
                            eventually, lambda: probe_sessions(waiting=True) or None, 3
                        )
                        assert len(sessions) == 1 and len(processes) == 1
                        if pause_db:
                            await asyncio.to_thread(compose, "pause", "db")
                            paused = True
                            assert await asyncio.to_thread(
                                compose, "ps", "--status", "paused", "-q", "db"
                            )
                            assert (await client.get("/healthz")).status_code == 200
                        else:
                            locker.rollback()
                elapsed = time.monotonic() - start
                assert [item.result().status_code for item in requests] == [
                    503 if pause_db else 200
                ] * 12
                assert probe._waiters == 0 and len(processes) == 1
                child = processes[0]
                assert not Path(f"/proc/{child.pid}").exists()
                if pause_db:
                    assert child.returncode == -signal.SIGKILL and elapsed <= 5
                    assert await asyncio.to_thread(compose, "ps", "--status", "paused", "-q", "db")
                else:
                    assert child.returncode == 0
            finally:
                if paused:
                    await asyncio.to_thread(compose, "unpause", "db")
                locker.rollback()

            assert (await client.get("/readyz")).status_code == 200
            await asyncio.to_thread(eventually, lambda: True if not probe_sessions() else None)
            assert probe._waiters == 0
    print(f"12 shared requests; paused={pause_db}; elapsed={elapsed:.3f}s; one child reaped")
