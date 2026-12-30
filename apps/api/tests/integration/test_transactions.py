"""Stage 1: real PostgreSQL boundaries, synthetic contradictions, independent snapshots."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, text
from sqlalchemy.orm import Session, registry

from app.persistence.assets import assets
from tests import loan_guard
from tests.integration.operation_ledger import AssetFixture
from tests.integration.test_assets import BODY, PATH, browser
from tests.integration.test_assets import stores as stores
from tests.integration.test_auth import owned_auth_data
from tests.integration.test_e2e_guard import snapshot
from tests.integration.test_postgres import engine
from tests.integration.test_store_guard import no_mutations
from tests.integration.transaction_probe import Probe


@pytest.fixture
def database(compose):
    db = engine("migration")
    try:
        with db.begin() as conn:
            loan_guard.lock_stores(conn)
            loan_guard.identity(conn)
            loan_guard.verify_global_limit(conn)
            rows = snapshot(conn)
            if any(rows[:5]) or len(rows[5]) != 1 or rows[5][0].attempts:
                pytest.fail("Non-empty test stores")
        yield db
    finally:
        db.dispose()


@pytest.mark.parametrize("case", ["success", "rollback", "reject", "unchanged"])
def test_reservation_and_http(stores, monkeypatch, case):
    """TX-01/02/03/05/12/13. Exercise the existing reservation in the request context."""
    with browser() as (client, _):
        api = client.app.state.auth
        ledger = stores.ledger
        if case == "unchanged":
            url = client.post(PATH, json=BODY).headers["location"]
        with stores.connect() as reader:
            before = snapshot(reader)
            original = api.authorized_asset_write

            @contextmanager
            def reserve(*args, **kwargs):
                entry = ledger.probe.active.get()
                entry["reservation_scopes"] = ["global", "change_source", "change_account"]
                api._reserve("change", b"fixture", b"local", uuid4())
                with original(*args, **kwargs) as state:
                    yield state

            monkeypatch.setattr(api, "authorized_asset_write", reserve)
            if case == "rollback":
                from app.api import assets as routes

                def reject(conn, *args):
                    conn.execute(text("SELECT 1 FROM asset_registry.audit_logs"))

                monkeypatch.setattr(routes, "audit_asset", reject)
            if case == "unchanged":
                response = client.patch(url, json={"name": BODY["name"], "version": 1})
            elif case == "reject":
                response = client.patch(PATH + "/" + str(uuid4()), json={"name": "x", "version": 1})
            else:
                response = client.post(PATH, json=BODY)
            after = snapshot(reader)
            op = ledger.operations[-1]
            reservation, business = op["transactions"]
            assert (
                response.status_code
                == dict(success=201, rollback=503, reject=404, unchanged=200)[case]
            )
            assert (
                op["outcome"]
                == dict(
                    success="confirmed",
                    rollback="rolled_back",
                    reject="rejected",
                    unchanged="unchanged",
                )[case]
            )
            assert op["reservations"] == [reservation.number] and reservation.result == "committed"
            assert reservation.number != business.number
            assert reservation.physical == business.physical
            assert (
                reservation.pid
                == business.pid
                != reader.connection.driver_connection.info.backend_pid
            )
            assert business.result == (
                "committed" if case in ("success", "unchanged") else "rolled_back"
            )
            assert after[5] != before[5]
            assert (
                reader.scalar(
                    text(
                        "SELECT count(*) FROM asset_registry.login_limits WHERE scope LIKE 'change%' AND attempts=1"
                    )
                )
                == 2
            )
            if case == "success":
                assert len(after[3]) == 1 and len(after[1]) == len(before[1]) + 1
                assert (
                    reader.scalar(
                        text(
                            "SELECT count(*) FROM asset_registry.audit_logs WHERE request_id=:r AND target_id=:a AND action='asset.created'"
                        ),
                        dict(r=op["request"], a=response.json()["id"]),
                    )
                    == 1
                )
            else:
                assert after[:5] == before[:5]


def creation(f):
    return dict(
        outcome="unknown",
        asset=str(f.issue("asset")),
        audit=str(f.issue("audit")),
        action="asset.created",
        sequence=[],
        actor=str(uuid4()),
    )


def response(op):
    return SimpleNamespace(
        is_success=True,
        status_code=201,
        headers={"x-request-id": str(uuid4())},
        json=lambda: {"id": op["asset"]},
    )


def write(c, op):
    c.execute(
        assets.insert().values(id=UUID(op["asset"]), asset_code="TX", name="test", category="test")
    )


def refused(db, op):
    # Independent seeded sandbox: real recovery must refuse before the first mutation.
    with db.connect() as c, c.begin() as outer:

        @contextmanager
        def begin():
            with c.begin_nested():
                yield c

        fixture = AssetFixture("second@example.com")
        fixture.operations.append(op)
        context = owned_auth_data(SimpleNamespace(begin=begin), "fixture", fixture)
        context.__enter__()
        with no_mutations(c), pytest.raises(RuntimeError, match="ownership lost"):
            context.__exit__(None, None, None)
        outer.rollback()


@pytest.fixture
def independent(compose):
    db = engine("migration")
    try:
        yield db
    finally:
        db.dispose()


@pytest.mark.parametrize(
    "case", ["same", "other", "release", "nested_cancel", "missing", "unknown_sql", "split"]
)
def test_wrong_commit(database, case, independent):
    """TX-05/06/07/10/11/14. A real unrelated commit plus a fake HTTP 201."""
    f = AssetFixture("fixture")
    op = creation(f)
    db = database
    with independent.connect() as reader:
        original = snapshot(reader)
        f.probe.attach(db)
        try:
            with f.probe.request(op):
                with db.connect() as c:
                    if case == "other":
                        with db.begin() as other:
                            other.execute(text("SELECT 1"))
                    else:
                        with c.begin():
                            c.execute(text("SELECT 1"))
                    outer = c.begin()
                    if case == "missing":
                        c.execute(text("SELECT 1"))
                    elif case == "unknown_sql":
                        c.execute(text("DELETE FROM asset_registry.assets WHERE false"))
                    elif case == "split":
                        c.execute(assets.update().where(assets.c.id == uuid4()).values(name="test"))
                    else:
                        nested = c.begin_nested() if case in ("release", "nested_cancel") else None
                        write(c, op)
                        assert c.scalar(text("SELECT count(*) FROM asset_registry.assets")) == 1
                        if nested is not None:
                            if case == "nested_cancel":
                                nested.rollback()
                            else:
                                nested.commit()
                        assert (
                            reader.scalar(text("SELECT count(*) FROM asset_registry.assets")) == 0
                        )
                    if case in ("nested_cancel", "split", "missing"):
                        outer.commit()
                    else:
                        outer.rollback()
                    if case == "split":
                        from app.auth.tables import audit_logs

                        with c.begin():
                            c.execute(
                                audit_logs.update()
                                .where(audit_logs.c.id == uuid4())
                                .values(action="asset.created")
                            )
                first, second, *_ = op["transactions"]
                assert (first.pid == second.pid) == (case != "other")
                assert first.result == "committed"
                if case == "nested_cancel":
                    assert second.statements[0].cancelled and second.result == "committed"
                if case in ("same", "other", "release"):
                    assert second.result == "rolled_back" and not second.statements[0].cancelled
                if case == "split":
                    assert [t.writes()[0].kind for t in op["transactions"][1:]] == [
                        "update.assets",
                        "update.audit_logs",
                    ]
                with pytest.raises(RuntimeError):
                    f.resolve(op, response(op), {})
                assert op["outcome"] == "unknown"
        finally:
            f.probe.close()
        assert snapshot(reader) == original
    refused(db, op)


@pytest.mark.parametrize("case", ["commit_error", "invalidate", "missing_after"])
def test_unknown(database, case, monkeypatch):
    """TX-04/14. Lose acknowledgement after real commit of a read-only transaction."""
    db = database
    original = db.dialect.do_commit
    f = AssetFixture("fixture")
    op = creation(f)

    def lost(conn):
        original(conn)
        raise RuntimeError("lost")

    if case == "commit_error":
        monkeypatch.setattr(db.dialect, "do_commit", lost)
    with db.connect() as reader:
        before = snapshot(reader)
        f.probe.attach(db)
        with f.probe.request(op):
            with db.connect() as c:
                if case == "missing_after":
                    event.remove(db, "after_cursor_execute", f.probe.after)
                c.execute(text("SELECT 1"))
                if case == "missing_after":
                    event.listen(db, "after_cursor_execute", f.probe.after)
                if case == "invalidate":
                    c.invalidate()
                elif case == "commit_error":
                    with pytest.raises(RuntimeError, match="lost"):
                        c.commit()
                else:
                    c.commit()
            with pytest.raises(RuntimeError):
                f.resolve(op, response(op), {})
        with pytest.raises(RuntimeError):
            f.probe.close()
        assert op["transactions"][0].result == "unknown" and snapshot(reader) == before
    refused(db, op)


def test_request_isolation(database):
    """TX-09, OBS-06. Overlap two different request contexts."""
    gate = Barrier(2, timeout=5)
    probe = Probe()
    probe.attach(database)

    def request():
        op: dict = {}
        with probe.request(op), database.begin() as c:
            gate.wait()
            pid = c.scalar(text("SELECT pg_backend_pid()"))
        (tx,) = op["transactions"]
        assert tx.pid == pid and tx.result == "committed"
        return op["operation"], tx.number, pid

    try:
        with ThreadPoolExecutor(2) as workers:
            a, b = [f.result() for f in [workers.submit(request) for _ in range(2)]]
        assert all(x != y for x, y in zip(a, b, strict=True))
    finally:
        probe.close()


def test_orm_flush(database):
    mapper = registry()

    class Row:
        id: UUID
        asset_code: str
        name: str
        category: str

    mapper.map_imperatively(Row, assets)
    probe = Probe()
    probe.attach(database)
    op: dict = {}
    try:
        with probe.request(op), Session(database) as session:
            item = Row()
            item.id = uuid4()
            item.asset_code = item.name = item.category = "ORM"
            session.add(item)
            session.flush()
            assert session.scalar(text("SELECT count(*) FROM asset_registry.assets")) == 1
            session.rollback()
        (tx,) = op["transactions"]
        assert tx.result == "rolled_back" and tx.writes()[0].ids["id"] == str(item.id)
        with database.connect() as c:
            assert c.scalar(text("SELECT count(*) FROM asset_registry.assets")) == 0
    finally:
        probe.close()
        mapper.dispose()


@pytest.mark.parametrize(
    "case", ["normal", "exception", "partial", "existing", "derived", "busy", "tamper"]
)
def test_observation_lifetime(database, case, monkeypatch):
    """OBS-01..08. Reuse the same dialect with a fresh ledger after teardown."""
    d = database.dialect
    if case == "existing":
        monkeypatch.setattr(d, "do_commit", d.do_commit)

    def methods():
        return {
            k: vars(d)[k] for k in ("do_commit", "do_rollback", "_ledger_owner") if k in vars(d)
        }

    initial = methods()
    old = Probe()
    op: dict = {}
    derived = database.execution_options()
    if case == "partial":
        listen = event.listen

        def fail(target, name, *args):
            if name == "rollback":
                raise RuntimeError("partial")
            listen(target, name, *args)

        with monkeypatch.context() as patch:
            patch.setattr(event, "listen", fail)
            with pytest.raises(RuntimeError, match="partial"):
                old.attach(database)
    else:
        old.attach(database)
        old.attach(database)
        if case == "derived":
            with pytest.raises(RuntimeError):
                Probe().attach(derived)
        try:
            with old.request(op), database.begin() as c:
                c.execute(text("SELECT 1"))
                if case == "busy":
                    with pytest.raises(RuntimeError, match="Unfinished"):
                        old.close()
                if case == "exception":
                    raise ValueError("fixture")
        except ValueError:
            assert case == "exception"
        finally:
            if case == "tamper":
                d.do_commit = d.do_rollback
            if case in ("busy", "tamper"):
                with pytest.raises(RuntimeError):
                    old.close()
            else:
                old.close()
        assert old.active.get() is None and not old.live and not old.requests
    assert methods() == initial
    for name, fn in (
        ("begin", old.begin),
        ("commit", old.commit),
        ("rollback", old.rollback),
        ("before_cursor_execute", old.before),
        ("after_cursor_execute", old.after),
    ):
        assert not event.contains(database, name, fn)
    assert not event.contains(database.pool, "invalidate", old.invalidate)
    if case in {"partial", "busy", "tamper"}:
        with pytest.raises(RuntimeError):
            old.require_idle()
    before = repr(op)
    fresh = Probe()
    fresh.attach(derived)
    new: dict = {}
    try:
        with fresh.request(new), derived.begin() as c:
            c.execute(text("SELECT 1"))
        assert len(new["transactions"]) == 1 and new["run"] != old.run
        assert repr(op) == before
    finally:
        fresh.close()


@pytest.mark.parametrize("purpose", ["asset", "user", "session", "edit_token"])
def test_reused_identifier(database, purpose):
    """TX-08. Only an allocated identifier, never a committed operation."""
    f = AssetFixture("second@example.com")
    with database.connect() as c, c.begin() as outer:

        @contextmanager
        def begin():
            with c.begin_nested():
                yield c

        context = owned_auth_data(SimpleNamespace(begin=begin), "fixture", f)
        actor = context.__enter__()
        key = f.issue(purpose)
        with c.begin_nested() as attempt:
            write(c, dict(asset=str(key)))
            attempt.rollback()
        f.operations.append(dict(outcome="rolled_back", **{purpose: str(key)}))
        # A foreign row appears later with this identifier, even with a plausible audit.
        write(c, dict(asset=str(key)))
        c.execute(
            text("""INSERT INTO asset_registry.audit_logs
            (id,action,target_type,target_id,actor_id,request_id,details,occurred_at)
            VALUES (:audit,'asset.created','asset',:asset,:actor,:request,
            '{"status":"AVAILABLE","version": 1}',clock_timestamp())"""),
            dict(audit=f.issue("audit"), asset=key, actor=actor, request=uuid4()),
        )
        with no_mutations(c), pytest.raises(RuntimeError, match="ownership lost"):
            context.__exit__(None, None, None)
        outer.rollback()
