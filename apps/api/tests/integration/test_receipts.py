"""Real PostgreSQL receipts and deliberate contradictions in independent channels."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from tests.integration.test_assets import BODY, PATH
from tests.integration.test_evidence import sandbox as sandbox
from tests.integration.transaction_probe import classify
from tests.integration.write_receipt import instant


@pytest.mark.parametrize(
    "value",
    [
        "2024-02-29T23:59:59.123456Z",
        "2024-02-29T23:59:59.123456000000000000Z",
        "2024-03-01T08:59:59.123456+09:00",
        "2024-02-29T18:59:59.123456-05:00",
    ],
)
def test_instant(value):
    assert instant(value) == datetime(2024, 2, 29, 23, 59, 59, 123456, tzinfo=UTC)


@pytest.mark.parametrize(
    "value",
    [
        "2024-02-29T23:59:59.1234561Z",
        "2024-02-29T23:59:59.1234560000000000001Z",
        "2024-02-29T23:59:59.123456+09:00",
        "2024-02-30T00:00:00Z",
        "2024-01-01T24:00:00Z",
        None,
        1,
        "2024-01-01 12:34:56Z",
        "2024-01-01T00:00:00",
    ],
)
def test_different(value):
    try:
        result = instant(value)
    except RuntimeError, ValueError:
        return
    assert result != datetime(2024, 2, 29, 23, 59, 59, 123456, tzinfo=UTC)


@pytest.mark.parametrize(
    "case", ["regular", "both", "user", "alias", "other", "absent", "unsupported"]
)
def test_target_lock(sandbox, case):
    fixture, client, url, db, reader, created = sandbox
    key = UUID(url.split("/")[-1])
    target = key
    other = client.post(PATH, json=BODY | {"asset_code": "B2"}).json()["id"]
    if case == "other":
        target = UUID(other)
    if case == "absent":
        target = uuid4()
    stmt = "SELECT asset_registry.assets.id FROM asset_registry.assets WHERE asset_registry.assets.id = %(id_1)s::UUID FOR UPDATE"
    if case in ("both", "user", "alias", "unsupported"):
        stmt = (
            "SELECT a.id FROM asset_registry.assets a JOIN asset_registry.users u ON u.id = %(uid)s::UUID WHERE a.id = %(id_1)s::UUID FOR UPDATE OF "
            + dict(both="a, u", user="u", alias="a", unsupported="u, a")[case]
        )
    params = dict(uid=UUID(client.fixture_actor), id_1=target)
    with db.begin() as conn:
        observer = classify(stmt, params, False)
        count = conn.exec_driver_sql(stmt, params).rowcount
        accepted = observer.kind == "lock" and observer.ids.get("id_1") == str(key) and count == 1
        assert accepted == (case in ("regular", "both"))
        for table, uid, locked in (
            ("assets", key, case in ("regular", "both", "alias", "unsupported")),
            ("users", params["uid"], case in ("both", "user", "unsupported")),
            ("assets", UUID(other), case == "other"),
        ):
            with reader.begin():
                query = text(
                    f"SELECT id FROM asset_registry.{table} WHERE id=:id FOR UPDATE NOWAIT"
                )
                if locked:
                    with pytest.raises(OperationalError) as error:
                        reader.execute(query, dict(id=uid))
                    assert getattr(error.value.orig, "sqlstate", None) == "55P03"
                else:
                    assert reader.scalar(query, dict(id=uid)) == uid


@pytest.mark.parametrize(
    "case",
    [
        "after_create",
        "patch",
        "multiple",
        "missing",
        "foreign",
        "transaction",
        "classification",
        "no_dialect",
        "no_engine",
        "request",
        "sequence_number",
        "physical",
        "statusmessage",
        "rows",
        "duplicate",
        "order",
        "another",
        "cursor",
        "precision",
    ],
)
def test_receipt_rejection(sandbox, case, monkeypatch):
    from copy import deepcopy

    from tests.integration.operation_ledger import AssetFixture
    from tests.integration.test_auth import lock_stores, recover_auth
    from tests.integration.test_e2e_guard import snapshot
    from tests.integration.test_store_guard import no_mutations

    ledger, client, url, db, reader, created = sandbox
    shadow = AssetFixture(ledger.email, second=ledger.second, probe=ledger.probe)
    shadow.issued = ledger.issued
    shadow.rows = deepcopy(ledger.rows)
    initial = deepcopy(shadow.rows)
    original = ledger.resolve
    rejected: list[dict] = []

    def inject(entry, response, body):
        # Preserve an independent genuine control fixture for isolation and retry.
        original(entry, response, body)
        candidate = deepcopy(entry)
        candidate.update(outcome="unknown")
        candidate.pop("http")
        shadow.operations.append(candidate)
        tx = candidate["transactions"][-1]
        if rejected:
            # Run genuine later responses through the same isolated candidate ledger.
            # Even a valid later write cannot supply the missing earlier confirmation.
            token = shadow.probe.active.set(candidate)
            try:
                with pytest.raises(RuntimeError):
                    shadow.resolve(candidate, response, body)
                assert candidate["outcome"] == "unknown"
            finally:
                shadow.probe.active.reset(token)
            return
        if case == "no_dialect":
            tx.dialect_path.pop()
        if case == "no_engine":
            tx.engine_path.pop()
        if case == "classification":
            next(
                r[8] for r in tx.dialect_path if r[8] and r[8].kind == "update.assets"
            ).kind = "unknown"
        if case in (
            "rows",
            "another",
            "cursor",
            "request",
            "sequence_number",
            "physical",
            "statusmessage",
        ):
            i = dict(
                rows=-2,
                another=3,
                cursor=7,
                request=2,
                sequence_number=0,
                physical=4,
                statusmessage=-1,
            )[case]
            r = list(tx.dialect_path[-1])
            r[i] = -42
            tx.dialect_path[-1] = tuple(r)
        if case == "duplicate":
            tx.engine_path.append(tx.engine_path[-1])
        if case == "order":
            tx.engine_path.reverse()
        write = tx.writes()[-2]
        if case == "missing":
            write.returned.clear()
        if case == "foreign":
            write.returned["id"] = str(uuid4())
        if case == "transaction":
            write.binding = ()
        if case in ("patch", "multiple", "after_create", "precision"):
            data = response.json()
            data["updated_at"] = (
                "2020-01-01T00:00:00Z"
                if case != "precision"
                else data["updated_at"].removesuffix("Z").split(".")[0] + ".0000001Z"
            )
            response = type(response)(response.status_code, json=data, headers=response.headers)
        token = shadow.probe.active.set(candidate)
        try:
            with pytest.raises(RuntimeError):
                shadow.resolve(candidate, response, body)
        finally:
            shadow.probe.active.reset(token)
        rejected.append(candidate)

    monkeypatch.setattr(ledger, "resolve", inject)
    if case == "after_create":
        assert client.post(PATH, json=BODY | {"asset_code": "X2"}).status_code == 201
    else:
        assert client.patch(url, json={"name": "new", "version": 1}).status_code == 200
    if case in ("patch", "multiple"):
        for v in range(2, 5 if case == "multiple" else 3):
            assert client.patch(url, json={"name": str(v), "version": v}).status_code == 200
    assert rejected and rejected[0]["outcome"] == "unknown"
    assert shadow.rows == initial
    ledger.probe.close()
    before = snapshot(reader)
    reader.rollback()
    with db.begin() as c:
        ids = lock_stores(c)
        marker = c.scalar(
            text("SELECT id FROM asset_registry.audit_logs WHERE action='auth.bootstrap_admin'")
        )
        with no_mutations(c), pytest.raises(RuntimeError, match="Asset fixture ownership lost"):
            recover_auth(
                c, ids, UUID(client.fixture_actor), marker, {"subject_key": bytes(32)}, shadow
            )
    assert snapshot(reader) == before
