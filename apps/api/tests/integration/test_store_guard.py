"""Exercise real commits and observe recovery on a separate PostgreSQL backend."""

import json
from contextlib import contextmanager
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import event, text

from tests import auth_receipts, seed_e2e
from tests.integration.test_auth import AssetFixture, owned_auth_data
from tests.integration.test_e2e_guard import snapshot
from tests.integration.test_postgres import engine

BAD = {
    "missing": "DELETE FROM asset_registry.login_limits WHERE scope='global'",
    "wrong": "UPDATE asset_registry.login_limits SET subject_key=decode(repeat('01',32),'hex') WHERE scope='global'",
    "extra": """INSERT INTO asset_registry.login_limits SELECT scope,decode(repeat('01',32),'hex'),window_start,attempts,expires_at FROM asset_registry.login_limits WHERE scope='global'""",
}


@contextmanager
def no_mutations(conn):
    before = snapshot(conn)
    changes = []

    def observe(conn, cursor, sql, *args):
        verb = sql.strip().split()[0].upper()
        if verb not in {"SELECT", "LOCK", "SAVEPOINT", "RELEASE", "ROLLBACK"}:
            changes.append(verb)

    event.listen(conn, "before_cursor_execute", observe)
    try:
        yield
    finally:
        event.remove(conn, "before_cursor_execute", observe)
        after = snapshot(conn)
        if changes or before != after:
            pytest.fail(f"unexpected SQL {changes} or changed stores")


@pytest.mark.parametrize("phase", ["init", "cleanup"])
@pytest.mark.parametrize("bad", BAD)
def test_integration_global(compose, phase, bad):
    db = engine("migration")
    try:
        with db.connect() as c, c.begin() as outer:

            @contextmanager
            def transaction():
                with c.begin_nested():
                    yield c

            adapter = MagicMock()
            adapter.begin.side_effect = transaction
            scope = owned_auth_data(adapter, "fixture")
            if phase == "cleanup":
                scope.__enter__()
            c.execute(text(BAD[bad]))
            with no_mutations(c), pytest.raises(RuntimeError, match="global limit|ownership lost"):
                if phase == "cleanup":
                    scope.__exit__(None, None, None)
                else:
                    scope.__enter__()
            outer.rollback()
    finally:
        db.dispose()


@pytest.mark.parametrize("kind", ["integration", "e2e"])
def test_committed_recovery(compose, monkeypatch, kind, capsys):
    db = engine("migration")
    try:
        with db.connect() as observer, db.connect() as work:

            @contextmanager
            def transaction():
                with work.begin():
                    yield work

            adapter = MagicMock()
            adapter.begin.side_effect = transaction
            fixture = AssetFixture("other@example.com")
            if kind == "integration":
                from tests.integration import test_auth

                recover_auth = test_auth.recover_auth

                def save(conn, *args):
                    adapter.recovery = args
                    recover_auth(conn, *args)

                monkeypatch.setattr(test_auth, "recover_auth", save)
                scope = owned_auth_data(adapter, "fixture", fixture)
                admin = str(scope.__enter__())
                member = str(fixture.second)

                def cleanup():
                    scope.__exit__(None, None, None)
            else:
                monkeypatch.setattr(seed_e2e, "create_database_engine", lambda _: adapter)
                monkeypatch.setenv("TEST_AUTH_PASSWORD", "fixture password")
                monkeypatch.setenv("TEST_AUTH_OTHER_PASSWORD", "other password")
                seed_e2e.main()
                monkeypatch.delenv("TEST_AUTH_PASSWORD")
                owner = json.loads(capsys.readouterr().out)
                admin, member = owner[:2]
                monkeypatch.setenv("TEST_E2E_OWNER", json.dumps(owner))
                monkeypatch.setenv("TEST_E2E_ASSETS", "{}")
                monkeypatch.setenv("TEST_E2E_LOANS", "{}")
                observer.rollback()
                cleanup = seed_e2e.main
            asset, key = str(fixture.issue("asset")), str(fixture.issue("loan"))
            checkout, returned = str(uuid4()), str(uuid4())
            fixture.loans[key] = dict(
                asset=asset,
                borrower=member,
                actor=member,
                returned=member,
                checkout_request=checkout,
                return_request=returned,
            )
            monkeypatch.setenv("TEST_E2E_ASSETS", json.dumps({asset: "TEST"}))
            monkeypatch.setenv("TEST_E2E_LOANS", json.dumps(fixture.loans))
            with work.begin():
                created, updated = work.execute(
                    text(
                        "INSERT INTO asset_registry.assets(id,asset_code,name,category) VALUES (:id,'TEST','test','test') RETURNING created_at,updated_at"
                    ),
                    dict(id=asset),
                ).one()
                fixture.rows[str(asset)] = dict(
                    id=str(asset),
                    asset_code="TEST",
                    name="test",
                    category="test",
                    status="RETIRED",
                    version=6,
                    manufacturer=None,
                    model=None,
                    serial_number=None,
                    notes=None,
                    created_at=created,
                    updated_at=updated,
                )
                work.execute(
                    text(
                        "INSERT INTO asset_registry.loans VALUES(:id,:asset,:member,:member,now(),:member,now())"
                    ),
                    dict(id=key, asset=asset, member=member),
                )
                for actor, action, request in [
                    (admin, "asset.created", str(uuid4())),
                    (member, "asset.checked_out", checkout),
                    (member, "asset.returned", returned),
                    (admin, "asset.maintenance_started", str(uuid4())),
                    (admin, "asset.maintenance_ended", str(uuid4())),
                    (admin, "asset.retired", str(uuid4())),
                ]:
                    audit = fixture.issue("audit")
                    version = len(fixture.operations)
                    statuses = [
                        "AVAILABLE",
                        "ON_LOAN",
                        "AVAILABLE",
                        "MAINTENANCE",
                        "AVAILABLE",
                        "RETIRED",
                    ]
                    details = (
                        dict(status="AVAILABLE", version=1)
                        if not version
                        else dict(
                            previous_status=statuses[version - 1],
                            new_status=statuses[version],
                            previous_version=version,
                            new_version=version + 1,
                        )
                    )
                    if actor == member:
                        details["loan_id"] = key
                    fixture.operations.append(
                        dict(
                            action=action,
                            actor=actor,
                            asset=asset,
                            audit=str(audit),
                            request=request,
                            details=details,
                            outcome="confirmed",
                        )
                    )
                    work.execute(
                        text("""INSERT INTO asset_registry.audit_logs(id,actor_id,target_id,target_type,action,request_id,occurred_at,details)
                        VALUES(:id,:actor,:asset,'asset',:action,:request,now(),CAST(:details AS jsonb))"""),
                        dict(
                            id=audit,
                            actor=actor,
                            asset=asset,
                            action=action,
                            request=request,
                            details=json.dumps(details),
                        ),
                    )
                work.execute(text("UPDATE asset_registry.assets SET status='RETIRED',version=6"))
            monkeypatch.setenv("TEST_E2E_OPERATIONS", json.dumps(fixture.operations))
            before = snapshot(observer)
            observer.rollback()

            def interrupt(conn, cursor, sql, *args):
                if sql.startswith("DELETE FROM asset_registry.loans"):
                    raise RuntimeError("interrupt")

            event.listen(work, "after_cursor_execute", interrupt)
            with pytest.raises(RuntimeError, match="interrupt"):
                cleanup()
            event.remove(work, "after_cursor_execute", interrupt)
            if before != snapshot(observer):
                pytest.fail("partial recovery")
            observer.rollback()

            def retry():
                if kind == "e2e":
                    cleanup()
                else:
                    with work.begin():
                        recover_auth(work, *adapter.recovery)

            def late(conn, cursor, sql, *args):
                if sql.startswith("UPDATE asset_registry.login_limits SET attempts"):
                    raise RuntimeError("late")

            event.listen(work, "after_cursor_execute", late)
            with pytest.raises(RuntimeError, match="late"):
                retry()
            event.remove(work, "after_cursor_execute", late)
            if before != snapshot(observer):
                pytest.fail("partial late cleanup")
            observer.rollback()
            for mutation in [
                "UPDATE asset_registry.loans SET returned_at=NULL,returned_by=NULL",
                "UPDATE asset_registry.audit_logs SET request_id=gen_random_uuid() WHERE action='asset.returned'",
                "UPDATE asset_registry.loans SET borrower_id=(SELECT id FROM asset_registry.users WHERE role='ADMIN' ORDER BY email LIMIT 1)",
                "INSERT INTO asset_registry.loans SELECT gen_random_uuid(),asset_id,borrower_id,checked_out_by,checked_out_at,returned_by,returned_at FROM asset_registry.loans",
                "ALTER TABLE asset_registry.loans RENAME TO replaced",
            ]:
                with work.begin() as outer:
                    work.execute(text(mutation))
                    if mutation.startswith("ALTER"):
                        work.execute(
                            text(
                                "CREATE TABLE asset_registry.loans (LIKE asset_registry.replaced INCLUDING ALL)"
                            )
                        )
                    with no_mutations(work), pytest.raises(RuntimeError):
                        if kind == "e2e":
                            from tests.loan_guard import lock_stores

                            lock_stores(work)
                            seed_e2e.cleanup(
                                work, owner, {asset: "TEST"}, fixture.loans, fixture.operations
                            )
                        else:
                            recover_auth(work, *adapter.recovery)
                    outer.rollback()
            retry()
            users, audit, sessions, assets, loans, limits = snapshot(observer)
            if (
                users
                or audit
                or sessions
                or assets
                or loans
                or len(limits) != 1
                or limits[0].attempts
            ):
                pytest.fail("incomplete cleanup")
    finally:
        db.dispose()


@pytest.mark.parametrize("kind", ["integration", "e2e"])
@pytest.mark.parametrize(
    "case",
    [
        "retired",
        "maintenance_started",
        "maintenance_ended",
        "swap",
        "request",
        "target",
        "actor",
        "missing",
        "duplicate",
        "details",
        "unknown",
        "pending",
        "rollback",
        "rejected",
        "loan_to_audit",
        "asset_to_audit",
        "audit_to_asset",
        "loan_to_asset",
        "asset_to_loan",
        "audit_to_loan",
        "wrong_loan",
        "wrong_asset",
        "valid",
    ],
)
def test_operation_ownership(compose, kind, case):
    """Real PostgreSQL, nested recovery under outer rollback. Observer never blocks DML."""
    from tests import loan_guard
    from tests.integration.test_auth import recover_auth

    db = engine("migration")
    try:
        with db.connect() as c, c.begin() as outer:
            loan_guard.lock_stores(c)
            stores = loan_guard.identity(c)
            loan_guard.verify_global_limit(c)
            baseline = (
                c.execute(text("SELECT * FROM asset_registry.login_limits WHERE scope='global'"))
                .mappings()
                .one()
            )
            if any(snapshot(c)[:5]) or len(snapshot(c)[5]) != 1 or baseline["attempts"]:
                pytest.fail("non-empty stores")
            fixture = AssetFixture("other@example.com")
            actor, marker = uuid4(), uuid4()
            tokens = {str(actor): str(uuid4()), str(fixture.second): str(uuid4())}
            baseline = dict(baseline, fixture_tokens=tokens)
            email = "browser@example.com" if kind == "e2e" else "integration@example.com"
            req = uuid4()
            plan = dict(
                seed=list(map(str, (actor, tokens[str(actor)], req, marker))),
                initial=tokens,
                writes=[],
                outer=str(c.scalar(text("SELECT pg_current_xact_id()::text"))),
            )
            baseline["identity_plan"] = plan
            with auth_receipts.recording(plan["writes"]):
                c.execute(
                    auth_receipts.fixture_sql("""INSERT INTO asset_registry.users(edit_token,id,email,display_name,role,password_hash,is_active,created_at,updated_at)
                VALUES (:first_token,:id,:email,'test','ADMIN','fixture',true,now(),now()),
                (:second_token,:other,'other@example.com','other','MEMBER','fixture',true,now(),now())"""),
                    dict(
                        id=actor,
                        email=email,
                        other=fixture.second,
                        first_token=tokens[str(actor)],
                        second_token=tokens[str(fixture.second)],
                    ),
                )
                c.execution_options(t5_bootstrap=True)
                c.execute(
                    auth_receipts.fixture_sql("""INSERT INTO asset_registry.audit_logs(id,action,target_type,target_id,request_id,occurred_at,details)
                VALUES(:marker,'auth.bootstrap_admin','user',:id,:req,now(),jsonb_build_object('edit_token_after',CAST(:initial AS text)))"""),
                    dict(marker=marker, id=actor, req=req, initial=tokens[str(actor)]),
                )
                owner = [str(actor), str(fixture.second), str(marker), stores, tokens, plan]
            c.execution_options(t5_bootstrap=False)
            asset = fixture.issue("asset")
            loan = fixture.issue("loan")
            audit = fixture.issue("audit")
            unused = {purpose: fixture.issue(purpose) for purpose in ("asset", "loan", "audit")}
            cancelled = fixture.issue("audit")
            fixture.operations.extend(
                [
                    dict(outcome="rolled_back", audit=str(cancelled)),
                    dict(outcome="rejected", audit=str(unused["audit"])),
                ]
            )
            if case in {"unknown", "pending"}:
                fixture.operations.append(dict(outcome=case))

            def insert(action, event_id, details, expected=True):
                request = uuid4()
                if expected:
                    fixture.operations.append(
                        dict(
                            outcome="confirmed",
                            action=action,
                            asset=str(asset),
                            actor=str(actor),
                            audit=str(event_id),
                            request=str(request),
                            details=details,
                        )
                    )
                c.execute(
                    text("""INSERT INTO asset_registry.audit_logs(id,action,target_type,target_id,actor_id,request_id,occurred_at,details)
                    VALUES(:id,:action,'asset',:asset,:actor,:request,now(),CAST(:details AS jsonb))"""),
                    dict(
                        id=event_id,
                        actor=actor,
                        asset=asset,
                        request=request,
                        action=action,
                        details=json.dumps(details),
                    ),
                )
                return str(request)

            created, updated = c.execute(
                text("""INSERT INTO asset_registry.assets(id,asset_code,name,category,status,version)
            VALUES(:id,'A','fixture','fixture','RETIRED',4) RETURNING created_at,updated_at"""),
                dict(id=asset),
            ).one()
            fixture.rows[str(asset)] = dict(
                id=str(asset),
                asset_code="A",
                name="fixture",
                category="fixture",
                status="RETIRED",
                version=4,
                manufacturer=None,
                model=None,
                serial_number=None,
                notes=None,
                created_at=created,
                updated_at=updated,
            )
            insert("asset.created", fixture.issue("audit"), dict(status="AVAILABLE", version=1))

            def transition(old, new, v, **extra):
                return dict(
                    previous_status=old,
                    new_status=new,
                    previous_version=v,
                    new_version=v + 1,
                    **extra,
                )

            checkout = insert(
                "asset.checked_out",
                fixture.issue("audit"),
                transition("AVAILABLE", "ON_LOAN", 1, loan_id=str(loan)),
            )
            returned = insert(
                "asset.returned",
                fixture.issue("audit"),
                transition("ON_LOAN", "AVAILABLE", 2, loan_id=str(loan)),
            )
            c.execute(
                text(
                    "INSERT INTO asset_registry.loans VALUES (:id,:asset,:actor,:actor,now(),:actor,now())"
                ),
                dict(id=loan, asset=asset, actor=actor),
            )
            fixture.loans[str(loan)] = dict(
                asset=str(asset),
                actor=str(actor),
                borrower=str(actor),
                returned=str(actor),
                checkout_request=checkout,
                return_request=returned,
            )
            retirement = transition("AVAILABLE", "RETIRED", 3)
            if case not in {"retired", "maintenance_started", "maintenance_ended"}:
                insert("asset.retired", audit, retirement)
            else:
                insert("asset." + case, audit, retirement, False)
            if case in ("rollback", "rejected"):
                insert(
                    "asset.retired",
                    cancelled if case == "rollback" else unused["audit"],
                    retirement,
                    False,
                )
            if "_to_" in case:
                source, target = case.split("_to_")
                if target == "audit":
                    c.execute(
                        text("UPDATE asset_registry.audit_logs SET id=:id WHERE id=:audit"),
                        dict(id=loan if source == "loan" else asset, audit=audit),
                    )
                elif target == "loan":
                    c.execute(
                        text("UPDATE asset_registry.loans SET id=:id"), dict(id=unused[source])
                    )
                else:
                    c.execute(
                        text(
                            "INSERT INTO asset_registry.assets(id,asset_code,name,category) VALUES (:id,'B','test','test')"
                        ),
                        dict(id=unused[source]),
                    )
            mutations = {
                "swap": "UPDATE asset_registry.audit_logs SET action='asset.maintenance_started' WHERE action='asset.retired'",
                "request": "UPDATE asset_registry.audit_logs SET request_id=gen_random_uuid() WHERE action='asset.retired'",
                "target": "UPDATE asset_registry.audit_logs SET target_id=gen_random_uuid() WHERE action='asset.retired'",
                "actor": "UPDATE asset_registry.audit_logs SET actor_id=(SELECT id FROM asset_registry.users WHERE role='MEMBER') WHERE action='asset.retired'",
                "missing": "DELETE FROM asset_registry.audit_logs WHERE action='asset.retired'",
                "duplicate": """INSERT INTO asset_registry.audit_logs(id,action,target_type,target_id,actor_id,request_id,occurred_at,details)
                    SELECT gen_random_uuid(),action,target_type,target_id,actor_id,request_id,occurred_at,details FROM asset_registry.audit_logs WHERE action='asset.retired'""",
                "details": "UPDATE asset_registry.audit_logs SET details=jsonb_set(details,'{new_version}','5') WHERE action='asset.retired'",
                "wrong_loan": "UPDATE asset_registry.audit_logs SET details=jsonb_set(details,'{loan_id}',to_jsonb(gen_random_uuid())) WHERE action='asset.returned'",
                "wrong_asset": "UPDATE asset_registry.audit_logs SET target_id=gen_random_uuid() WHERE action='asset.checked_out'",
            }
            if case in mutations:
                c.execute(text(mutations[case]))

            def recover():
                if kind == "integration":
                    recover_auth(c, stores, actor, marker, baseline, fixture)
                else:
                    loan_guard.lock_stores(c)
                    seed_e2e.cleanup(c, owner, {str(asset): "A"}, fixture.loans, fixture.operations)

            if case == "valid":
                recover()
                if any(snapshot(c)[:5]):
                    pytest.fail("not recovered")
            else:
                with no_mutations(c), pytest.raises(RuntimeError):
                    recover()
            outer.rollback()
    finally:
        db.dispose()


@pytest.mark.parametrize(
    "condition", ["uuid", "oid", "pending", "admin", "inactive", "normal", "rollback"]
)
def test_disable_member(compose, monkeypatch, capsys, condition):
    """Exercise the actual isolated helper, including its transaction boundary."""
    db = engine("migration")
    try:
        with db.connect() as work, db.connect() as observer:
            adapter = MagicMock()

            @contextmanager
            def transaction():
                with work.begin():
                    yield work

            adapter.begin.side_effect = transaction
            monkeypatch.setattr(seed_e2e, "create_database_engine", lambda _: adapter)
            monkeypatch.setenv("TEST_AUTH_PASSWORD", "synthetic admin fixture")
            monkeypatch.setenv("TEST_AUTH_OTHER_PASSWORD", "synthetic member fixture")
            seed_e2e.main()
            monkeypatch.delenv("TEST_AUTH_PASSWORD")
            owner = json.loads(capsys.readouterr().out)
            member = owner[1]
            monkeypatch.setenv("TEST_E2E_OWNER", json.dumps(owner))
            monkeypatch.setenv("TEST_E2E_ASSETS", "{}")
            monkeypatch.setenv("TEST_E2E_LOANS", "{}")
            monkeypatch.setenv("TEST_E2E_OPERATIONS", "[]")
            with monkeypatch.context() as case:
                case.setenv("TEST_DISABLE_MEMBER", "yes")
                if condition == "uuid":
                    owner[1] = str(uuid4())
                elif condition == "oid":
                    owner[3][0][1] = -1
                elif condition == "pending":
                    case.setenv("TEST_E2E_OPERATIONS", '[{"outcome":"unknown"}]')
                elif condition in ("admin", "inactive"):
                    with work.begin():
                        work.execute(
                            text(
                                "UPDATE asset_registry.users SET role=:role,is_active=:active WHERE id=:member"
                            ),
                            dict(
                                role="ADMIN" if condition == "admin" else "MEMBER",
                                active=condition != "inactive",
                                member=member,
                            ),
                        )
                case.setenv("TEST_E2E_OWNER", json.dumps(owner))
                before = snapshot(observer)
                observer.rollback()
                writes = []

                def observe(conn, cursor, sql, *args):
                    verb = sql.strip().split()[0].upper()
                    if verb not in {"SELECT", "LOCK"}:
                        writes.append(verb)

                def interrupt(conn, cursor, sql, *args):
                    if sql.startswith("UPDATE asset_registry.users") and cursor.rowcount == 1:
                        raise RuntimeError("interrupted after disable")

                event.listen(work, "before_cursor_execute", observe)
                try:
                    if condition in ("normal", "rollback"):
                        if condition == "rollback":
                            event.listen(work, "after_cursor_execute", interrupt)
                            try:
                                with pytest.raises(RuntimeError, match="interrupted after disable"):
                                    seed_e2e.main()
                            finally:
                                event.remove(work, "after_cursor_execute", interrupt)
                            if writes != ["UPDATE"] or snapshot(observer) != before:
                                pytest.fail("disable rollback failed")
                            observer.rollback()
                            writes.clear()
                        seed_e2e.main()
                        new_evidence = capsys.readouterr().out.strip()
                        after = snapshot(observer)
                        expected = [dict(r._mapping) for r in before[0]]
                        for row in expected:
                            if str(row["id"]) == member:
                                row["is_active"] = False
                        if (
                            writes != ["UPDATE"]
                            or after[1:] != before[1:]
                            or [dict(r._mapping) for r in after[0]] != expected
                            or before == after
                        ):
                            pytest.fail("unexpected disable changes")
                    else:
                        with pytest.raises(
                            RuntimeError,
                            match="E2E owner changed|ownership lost|Unexpected member state",
                        ):
                            seed_e2e.main()
                        if writes or before != snapshot(observer):
                            pytest.fail("mutation before eligibility check")
                    observer.rollback()
                finally:
                    event.remove(work, "before_cursor_execute", observe)
            # The rejected corruption has no authority to enter the ledger.
            if condition in ("admin", "inactive"):
                with work.begin():
                    work.execute(
                        text(
                            "UPDATE asset_registry.users SET role='MEMBER',is_active=true WHERE id=:id"
                        ),
                        dict(id=member),
                    )
            if condition in ("normal", "rollback"):
                monkeypatch.setenv("TEST_E2E_OWNER", new_evidence)
            seed_e2e.main()
    finally:
        db.dispose()
