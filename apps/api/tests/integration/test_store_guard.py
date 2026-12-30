"""Exercise real commits and observe recovery on a separate PostgreSQL backend."""

import json
from contextlib import contextmanager
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import event, text

from tests import seed_e2e
from tests.integration.test_auth import AssetFixture, owned_auth_data
from tests.integration.test_e2e_guard import snapshot
from tests.integration.test_postgres import engine

BAD = {
    "missing": "DELETE FROM asset_registry.login_limits WHERE scope='global'",
    "wrong": "UPDATE asset_registry.login_limits SET subject_key=decode(repeat('01',32),'hex') WHERE scope='global'",
    "extra": """INSERT INTO asset_registry.login_limits SELECT scope,decode(repeat('01',32),'hex'),window_start,attempts,expires_at FROM asset_registry.login_limits WHERE scope='global'""",
}


def writes(conn, cursor, sql, params, ctx, many):
    if sql.strip().split()[0].upper() in ("DELETE", "UPDATE", "INSERT", "TRUNCATE"):
        raise AssertionError("mutation before verification")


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
            before = snapshot(c)
            event.listen(c, "before_cursor_execute", writes)
            with pytest.raises(RuntimeError, match="global limit|ownership lost"):
                if phase == "cleanup":
                    scope.__exit__(None, None, None)
                else:
                    scope.__enter__()
            if snapshot(c) != before:
                pytest.fail("stores changed")
            outer.rollback()
    finally:
        db.dispose()


@pytest.mark.parametrize("kind", ["integration", "e2e"])
def test_committed_recovery(compose, monkeypatch, kind):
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
                owner = seed_e2e.ownership(observer)
                admin, member = owner[:2]
                monkeypatch.setenv("TEST_E2E_OWNER", json.dumps(owner))
                monkeypatch.setenv("TEST_E2E_ASSETS", "{}")
                monkeypatch.setenv("TEST_E2E_LOANS", "{}")
                observer.rollback()
                cleanup = seed_e2e.main
            asset, key = str(fixture.issue()), str(fixture.issue())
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
                work.execute(
                    text(
                        "INSERT INTO asset_registry.assets(id,asset_code,name,category) VALUES (:id,'TEST','test','test')"
                    ),
                    dict(id=asset),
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
                ]:
                    work.execute(
                        text("""INSERT INTO asset_registry.audit_logs(id,actor_id,target_id,target_type,action,request_id,occurred_at,details)
                        VALUES(:id,:actor,:asset,'asset',:action,:request,now(),CAST(:details AS jsonb))"""),
                        dict(
                            id=fixture.issue(),
                            actor=actor,
                            asset=asset,
                            action=action,
                            request=request,
                            details=json.dumps({} if actor == admin else {"loan_id": key}),
                        ),
                    )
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
                    start = snapshot(work)
                    event.listen(work, "before_cursor_execute", writes)
                    try:
                        with pytest.raises(RuntimeError):
                            if kind == "e2e":
                                from tests.loan_guard import lock_stores

                                lock_stores(work)
                                seed_e2e.cleanup(work, owner, {asset: "TEST"}, fixture.loans)
                            else:
                                recover_auth(work, *adapter.recovery)
                    finally:
                        event.remove(work, "before_cursor_execute", writes)
                    if snapshot(work) != start:
                        pytest.fail("changed unowned data")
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
