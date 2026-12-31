"""Faults in observation or HTTP are injected independently of the recovery SQL monitor."""

from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import text

from tests.integration.operation_ledger import AssetFixture
from tests.integration.test_assets import BODY, PATH, browser
from tests.integration.test_e2e_guard import snapshot
from tests.integration.test_postgres import engine
from tests.integration.test_store_guard import no_mutations
from tests.integration.transaction_probe import classify


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "select 1",
        "SeLeCT  1",
        "SELECT id FROM asset_registry.assets WHERE id=%(id)s FOR UPDATE",
        "select id from asset_registry.assets where id=%(id)s for update",
    ],
)
def test_read(sql):
    result = classify(sql, {}, False)
    assert result is None or result.kind == "lock"


@pytest.mark.parametrize(
    "sql",
    [
        "select 1 into tmp",
        "SELECT id InTo tmp FROM asset_registry.assets WHERE true",
        "select id\ninto\tTEMP foo from asset_registry.assets where true",
        "select 1 -- x",
        "/* comment */ SELECT 1",
        "select 1; delete from x",
        "WITH x AS (DELETE FROM x) SELECT 1",
        "SELECT set_config('x','y',true)",
        "select nextval('seq')",
        "SELECT f() FROM asset_registry.assets WHERE true",
        "select id from elsewhere",
        "select 1 union select 2",
        "COPY t TO STDOUT",
    ],
)
def test_unsupported(sql):
    assert classify(sql, {}, False).kind == "unknown"


@pytest.mark.parametrize("verb", ["update", "Update", "UPDATE"])
def test_write_case(verb):
    assert (
        classify(verb + " asset_registry.assets SET name=%(name)s", {}, False).kind
        == "update.assets"
    )


@pytest.fixture
def sandbox(compose, monkeypatch, tmp_path):
    from tests.integration.test_auth import isolated_environment

    f = AssetFixture("member@example.com")
    f.install(monkeypatch)
    observer = engine("migration")
    try:
        with isolated_environment(monkeypatch, tmp_path, f) as (_, db):
            with browser() as (client, _):
                created = client.post(PATH, json=BODY)
                assert created.status_code == 201
                with observer.connect() as reader:
                    yield f, client, created.headers["location"], db, reader, created
    finally:
        observer.dispose()


def test_real_patch(sandbox):
    f, client, url, db, reader, _ = sandbox
    updated = client.patch(url, json={"name": "changed", "version": 1})
    assert updated.status_code == 200
    before = snapshot(reader)
    reader.rollback()
    result = client.patch(url, json={"name": "changed", "version": 2})
    assert result.json() == updated.json()
    assert client.patch(url, json={"name": "changed", "version": 1}).status_code == 409
    assert [op["outcome"] for op in f.operations] == [
        "confirmed",
        "confirmed",
        "unchanged",
        "rejected",
    ]
    assert snapshot(reader) == before
    assert len(before[1]) >= 2


@pytest.mark.parametrize(
    "case", ["before", "after", "both", "duplicate", "reverse", "mock", "tamper", "all_missing"]
)
def test_committed_update(sandbox, case, monkeypatch):

    from app.persistence.assets import assets
    from tests.integration.test_auth import lock_stores, recover_auth

    ledger, client, url, db, reader, created = sandbox
    key = url.split("/")[-1]
    original = ledger.rows[key].copy()
    fixture = AssetFixture(ledger.email, second=ledger.second)
    fixture.rows = {key: original.copy()}
    fixture.issued = ledger.issued
    fixture.operations = ledger.operations.copy()
    probe = fixture.probe
    app = engine("app")
    with app.connect():
        pass
    op = dict(
        outcome="unknown",
        asset=key,
        action="asset.updated",
        sequence=["audit"],
        actor=client.fixture_actor,
    )
    fixture.operations.append(op)
    before = probe.before
    after = probe.after

    def pre(*args):
        if not args[2].startswith("UPDATE "):
            return before(*args)
        if case == "duplicate":
            before(*args)
        if case == "reverse":
            after(*args)
        if case not in ("before", "both", "mock", "all_missing"):
            before(*args)

    def post(*args):
        if not args[2].startswith("UPDATE ") or case not in (
            "after",
            "both",
            "mock",
            "all_missing",
        ):
            after(*args)

    # Simulate losing both signals and the dialect observer on one UPDATE.
    with monkeypatch.context() as patch:
        patch.setattr(probe, "before", pre)
        patch.setattr(probe, "after", post)
        probe.attach(app)

        try:
            with probe.request(op):
                try:
                    with app.begin() as c:
                        c.execute(assets.select().where(assets.c.id == UUID(key)).with_for_update())
                        if case == "all_missing":
                            with c.connection.driver_connection.cursor() as raw:
                                raw.execute(
                                    "UPDATE asset_registry.assets SET category='foreign' WHERE id=%s",
                                    (UUID(key),),
                                )
                        else:
                            c.execute(
                                text(
                                    "UPDATE asset_registry.assets SET category='foreign' WHERE id=:id"
                                ),
                                dict(id=key),
                            )
                except RuntimeError:
                    assert case in ("duplicate", "reverse", "before")
                fake = SimpleNamespace(
                    is_success=True,
                    status_code=200,
                    headers=created.headers,
                    json=created.json,
                    content=created.content,
                )
                if case in ("tamper", "all_missing"):
                    if case == "all_missing":
                        fixture.resolve(op, fake, {"name": original["name"], "version": 1})
                        assert op["outcome"] == "unchanged"
                    # Independently exercise the recovery gate with a genuine earlier ledger.
                    fixture.operations.pop()
                    fixture = ledger
                else:
                    with pytest.raises(RuntimeError):
                        fixture.resolve(op, fake, {"name": original["name"], "version": 1})
                    assert op["outcome"] == "unknown"
        finally:
            if probe.failed:
                with pytest.raises(RuntimeError):
                    probe.close()
            else:
                probe.close()
    app.dispose()
    changed = case not in ("duplicate", "reverse")
    state = snapshot(reader)
    assert state[3][0].category == ("foreign" if changed else original["category"])
    reader.rollback()
    try:
        with db.begin() as c:
            if case in ("tamper", "all_missing"):
                ledger.probe.close()
            ids = lock_stores(c)
            marker = c.scalar(
                text("SELECT id FROM asset_registry.audit_logs WHERE action='auth.bootstrap_admin'")
            )
            with (
                no_mutations(c),
                pytest.raises(
                    RuntimeError,
                    match="Asset ownership lost"
                    if case in ("tamper", "all_missing")
                    else "Incomplete transaction evidence|Asset fixture ownership lost",
                ),
            ):
                recover_auth(
                    c, ids, UUID(client.fixture_actor), marker, {"subject_key": bytes(32)}, fixture
                )
        reader.rollback()
        assert snapshot(reader) == state
    finally:
        if changed:
            # Undo only this controlled fault on the known test asset.
            with db.begin() as c:
                assert (
                    c.execute(
                        assets.update()
                        .where(assets.c.id == UUID(key), assets.c.category == "foreign")
                        .values(category=original["category"])
                    ).rowcount
                    == 1
                )


@pytest.mark.parametrize(
    "field",
    [
        "category",
        "model",
        "manufacturer",
        "serial_number",
        "notes",
        "asset_code",
        "created_at",
        "updated_at",
        "status",
        "version",
        "id",
        "missing",
        "wrong_type",
        "extra",
        "bad_time",
    ],
)
def test_mismatched_noop(sandbox, field):
    import json
    from uuid import uuid4

    from pydantic import ValidationError

    from app.persistence.assets import assets
    from tests.integration.transaction_probe import Probe

    ledger, client, url, db, reader, created = sandbox
    key = url.split("/")[-1]
    ledger.probe.close()
    probe = Probe()
    fixture = AssetFixture(ledger.email, second=ledger.second, probe=probe)
    fixture.operations = ledger.operations.copy()
    fixture.issued = ledger.issued
    fixture.rows = {key: ledger.rows[key].copy()}
    op = dict(
        outcome="unknown",
        action="asset.updated",
        actor=client.fixture_actor,
        asset=key,
        sequence=["audit"],
    )
    fixture.operations.append(op)
    data = created.json()
    if field == "missing":
        del data["notes"]
    else:
        data[{"bad_time": "updated_at", "wrong_type": "version"}.get(field, field)] = {
            "id": str(uuid4()),
            "status": "RETIRED",
            "version": 2,
            "wrong_type": True,
            "created_at": "2025-02-01T00:00:00Z",
            "updated_at": "2025-01-01T00:00:00Z",
            "bad_time": "2026-02-30T12:34:56Z",
        }.get(field, "different")
    fake = SimpleNamespace(
        is_success=True,
        status_code=200,
        headers={"x-request-id": str(uuid4())},
        json=lambda: data,
        content=json.dumps(data).encode(),
    )
    before = snapshot(reader)
    reader.rollback()
    probe.attach(db)
    try:
        with probe.request(op):
            with db.begin() as c:
                c.execute(assets.select().where(assets.c.id == UUID(key)).with_for_update())
            with pytest.raises((RuntimeError, ValidationError)):
                fixture.resolve(op, fake, {"version": 1, "name": ledger.rows[key]["name"]})
            assert op["outcome"] == "unknown"
    finally:
        probe.close()
    from tests.integration.test_auth import lock_stores, recover_auth

    with db.begin() as c:
        ids = lock_stores(c)
        marker = c.scalar(
            text("SELECT id FROM asset_registry.audit_logs WHERE action='auth.bootstrap_admin'")
        )
        with no_mutations(c), pytest.raises(RuntimeError, match="Asset fixture ownership lost"):
            recover_auth(
                c, ids, UUID(client.fixture_actor), marker, {"subject_key": bytes(32)}, fixture
            )
    assert snapshot(reader) == before
