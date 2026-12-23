import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
from conftest import eventually


def test_new_connection_without_handshake(compose, api):
    # Run the real child with a loopback listener which never sends a PostgreSQL reply.
    code = """
import asyncio, json, os, time
from app.persistence.readiness import ReadinessProbe

async def main():
    connections = set()
    async def listen(reader, writer):
        connections.add(writer)
        try:
            await reader.read()
        finally:
            writer.close()
            await writer.wait_closed()
            connections.discard(writer)
    async with await asyncio.start_server(listen, "127.0.0.1", 0) as server:
        os.environ["DB_HOST"] = "127.0.0.1"
        os.environ["DB_PORT"] = str(server.sockets[0].getsockname()[1])
        probe = ReadinessProbe()
        start = time.monotonic()
        result = await probe.check()
        await probe.close()
        assert probe._waiters == 0
        print(json.dumps([result, time.monotonic() - start]))
asyncio.run(main())
"""
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(compose, "exec", "-T", "api", "python", "-c", code)
        assert api.get("/healthz").status_code == 200
        ready, elapsed = json.loads(result.result())
    print(f"silent handshake: {elapsed:.3f}s")
    assert ready is False and elapsed <= 5
    assert api.get("/readyz").status_code == 200


def test_authenticated_connection_pause_and_recovery(compose, api):
    args: dict[str, str | int] = {
        "host": "127.0.0.1",
        "port": int(os.environ["TEST_DB_PORT"]),
        "dbname": "asset_registry_test",
        "user": "postgres",
        "password": os.environ["POSTGRES_ADMIN_PASSWORD"],
        "connect_timeout": 3,
    }
    conninfo = psycopg.conninfo.make_conninfo("", **args)
    with psycopg.connect(conninfo, autocommit=True) as observer:

        def probe_count(waiting=False):
            query = """
                SELECT count(*) FROM pg_stat_activity
                WHERE application_name = 'asset_registry_readiness'
                """
            if waiting:
                query += " AND wait_event_type = 'Lock'"
            row = observer.execute(query).fetchone()
            assert row is not None
            return row[0]

        with psycopg.connect(conninfo) as locker:
            locker.execute("LOCK TABLE migration.alembic_version IN ACCESS EXCLUSIVE MODE")
            with ThreadPoolExecutor(max_workers=12) as pool:
                gate = Barrier(12, timeout=5)

                def request():
                    gate.wait()
                    start = time.monotonic()
                    response = api.get("/readyz")
                    return response.status_code, time.monotonic() - start

                requests = [pool.submit(request) for _ in range(12)]
                paused = False
                try:
                    eventually(lambda: True if probe_count(waiting=True) == 1 else None, timeout=4)
                    compose("pause", "db")
                    paused = True
                    assert api.get("/healthz").status_code == 200
                    results = [future.result(timeout=8) for future in requests]
                    print(f"authenticated pause: max {max(t for _, t in results):.3f}s")
                    assert all(status == 503 and elapsed <= 5 for status, elapsed in results)
                finally:
                    if paused:
                        compose("unpause", "db")
                    locker.rollback()

        eventually(lambda: True if api.get("/readyz").status_code == 200 else None)
        eventually(lambda: True if probe_count() == 0 else None)


def test_normal_parallel_requests_share_one_live_database_probe(compose, api):
    conninfo = psycopg.conninfo.make_conninfo(
        "",
        host="127.0.0.1",
        port=int(os.environ["TEST_DB_PORT"]),
        dbname="asset_registry_test",
        user="postgres",
        password=os.environ["POSTGRES_ADMIN_PASSWORD"],
        connect_timeout=3,
    )
    gate = Barrier(12, timeout=5)

    def request():
        gate.wait()
        return api.get("/readyz").status_code

    with (
        psycopg.connect(conninfo, autocommit=True) as observer,
        psycopg.connect(conninfo) as locker,
    ):
        locker.execute("LOCK TABLE migration.alembic_version IN ACCESS EXCLUSIVE MODE")

        def observed_probe():
            rows = observer.execute("""
                SELECT pid FROM pg_stat_activity
                WHERE application_name = 'asset_registry_readiness' AND wait_event_type = 'Lock'
                """).fetchall()
            assert len(rows) <= 1
            return rows[0][0] if rows else None

        with ThreadPoolExecutor(max_workers=12) as pool:
            requests = [pool.submit(request) for _ in range(12)]
            try:
                assert eventually(observed_probe, timeout=3)
            finally:
                locker.rollback()
            assert [future.result(timeout=7) for future in requests] == [200] * 12
        eventually(
            lambda: (
                True
                if not observer.execute("""
                SELECT pid FROM pg_stat_activity
                WHERE application_name = 'asset_registry_readiness'
                """).fetchall()
                else None
            )
        )
