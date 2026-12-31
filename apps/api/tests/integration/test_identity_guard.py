"""Exercise the real cleanup functions. Corruption is never enrolled as setup."""

import json
import os
from contextlib import AbstractContextManager, contextmanager, nullcontext
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from tests import auth_receipts, seed_e2e
from tests.integration import test_auth
from tests.integration.test_e2e_guard import snapshot
from tests.integration.test_postgres import engine
from tests.integration.test_store_guard import no_mutations

ADMIN = " WHERE email IN ('integration@example.com','browser@example.com')"
USER = "UPDATE asset_registry.users SET "
AUDIT = "UPDATE asset_registry.audit_logs SET "
SESSION = "UPDATE asset_registry.sessions SET "
TOKEN = "UPDATE asset_registry.audit_logs SET details=jsonb_build_object('edit_token_after',gen_random_uuid()::text)"
REPLACE = USER + "edit_token=gen_random_uuid()" + ADMIN

MUTATIONS = {
    "audit": [TOKEN],
    "user": [REPLACE],
    "paired": [
        REPLACE,
        AUDIT
        + "details=jsonb_build_object('edit_token_after',(SELECT edit_token FROM asset_registry.users WHERE email IN ('integration@example.com','browser@example.com')))",
    ],
    "after": [TOKEN],
    "missing_audit": ["DELETE FROM asset_registry.audit_logs WHERE action='auth.bootstrap_admin'"],
    "other_audit": [
        """INSERT INTO asset_registry.audit_logs SELECT gen_random_uuid(),actor_id,action,target_type,target_id,details,request_id,occurred_at FROM asset_registry.audit_logs WHERE action='auth.bootstrap_admin'"""
    ],
    "wrong_target": [
        AUDIT
        + "target_id=(SELECT id FROM asset_registry.users WHERE email='other@example.com') WHERE action='auth.bootstrap_admin'"
    ],
    "audit_id": [AUDIT + "id=gen_random_uuid() WHERE action='auth.bootstrap_admin'"],
    "role": [USER + "role='MEMBER'" + ADMIN],
    "version": [USER + "auth_version=auth_version+1"],
    "display": [USER + "display_name='other'"],
    "hash": [USER + "password_hash='substitution'"],
    "pair": [USER + "must_change_password=true,temporary_expires_at=now()"],
    "activity": [USER + "is_active=false"],
    "timestamps": [USER + "created_at=created_at-interval '1 day'"],
    "email": [USER + "email='replacement@example.com'" + ADMIN],
    "extra": [
        """INSERT INTO asset_registry.sessions SELECT gen_random_uuid(),id,decode(repeat('dd',32),'hex'),1,now(),now()+interval '1 hour',NULL FROM asset_registry.users WHERE email IN ('integration@example.com','browser@example.com')"""
    ],
    "removed": ["DELETE FROM asset_registry.sessions"],
    "reowned": [
        SESSION + "user_id=(SELECT id FROM asset_registry.users WHERE email='other@example.com')"
    ],
    "stale": [SESSION + "auth_version=auth_version+1"],
    "expiry": [SESSION + "expires_at=expires_at+interval '1 microsecond'"],
    "start": [SESSION + "created_at=created_at-interval '1 second'"],
    "revoked": [SESSION + "revoked_at=now()"],
    "digest": [SESSION + "token_digest=decode(repeat('ff',32),'hex')"],
    "id": [SESSION + "id=gen_random_uuid()"],
    "management": [
        """INSERT INTO asset_registry.login_limits VALUES('management_account',decode(repeat('cc',32),'hex'),now(),1,now()+interval '1 hour')"""
    ],
}


@pytest.fixture(params=["integration", "browser"])
def path(compose, request, monkeypatch, capsys):
    db = engine("migration")
    with db.connect() as c, db.connect() as observer, db.connect() as writer:

        @contextmanager
        def transaction():
            with c.begin_nested() if c.in_transaction() else c.begin():
                yield c

        adapter = MagicMock()
        adapter.begin.side_effect = transaction
        captured = {}
        if request.param == "integration":
            original = test_auth.recover_auth

            def save(c, *args):
                captured["args"] = args
                original(c, *args)

            monkeypatch.setattr(test_auth, "recover_auth", save)
            scope = test_auth.owned_auth_data(
                adapter, "fixture", test_auth.AssetFixture("other@example.com")
            )
            scope.__enter__()
            c.info["guard_plan"] = dict(writes=auth_receipts.active)

            def finish():
                scope.__exit__(None, None, None)

            def retry():
                with transaction():
                    original(c, *captured["args"])
        else:
            monkeypatch.setattr(seed_e2e, "isolated_port", lambda: 5432)
            monkeypatch.setattr(seed_e2e, "create_database_engine", lambda _: adapter)
            monkeypatch.setenv("TEST_AUTH_PASSWORD", "synthetic test admin")
            monkeypatch.setenv("TEST_AUTH_OTHER_PASSWORD", "synthetic test member")
            seed_e2e.main()
            monkeypatch.delenv("TEST_AUTH_PASSWORD")
            evidence = json.loads(capsys.readouterr().out)
            monkeypatch.setenv("TEST_E2E_OWNER", json.dumps(evidence))
            for key, value in (("ASSETS", "{}"), ("OPERATIONS", "[]"), ("LOANS", "{}")):
                monkeypatch.setenv("TEST_E2E_" + key, value)
            finish = retry = seed_e2e.main
        yield c, observer, writer, finish, retry, request.param
    db.dispose()


def compare(observer, baseline):
    observer.rollback()
    if snapshot(observer) != baseline:
        pytest.fail("observer detected changed stores")
    observer.rollback()


def legitimate_session(path):
    scope: AbstractContextManager
    c, _, _, _, _, kind = path
    if kind == "browser":
        writes = json.loads(os.environ["TEST_E2E_OWNER"])[5]["writes"]
        scope = auth_receipts.recording(writes)
    else:
        scope = nullcontext()
    with scope, c.begin():
        # Explicitly issued synthetic sessions; real service logins are tested separately.
        if kind == "browser":
            actor = json.loads(os.environ["TEST_E2E_OWNER"])[0]
        else:
            actor = c.scalar(
                text("SELECT id FROM asset_registry.users WHERE email=:email"),
                dict(email=test_auth.EMAIL),
            )
        auth_receipts.fixture_sessions(c, [UUID(str(actor))])
    if kind == "browser":
        e = json.loads(os.environ["TEST_E2E_OWNER"])
        e[5]["writes"] = writes
        os.environ["TEST_E2E_OWNER"] = json.dumps(e)


@pytest.mark.parametrize("damage", MUTATIONS)
def test_identity_mismatch(path, damage, monkeypatch):
    work, observer, writer, finish, retry, kind = path
    legitimate_session(path)
    if damage == "after":
        # Test-side token rotation; this stage has no management endpoint.
        if kind == "browser":
            plan = json.loads(os.environ["TEST_E2E_OWNER"])[5]
        else:
            plan = work.info["guard_plan"]
        ctx = auth_receipts.recording(plan["writes"]) if kind == "browser" else nullcontext()
        with ctx, work.begin():
            actor = UUID(
                str(
                    work.scalar(
                        text(
                            "SELECT id FROM asset_registry.users WHERE email IN ('integration@example.com','browser@example.com')"
                        )
                    )
                )
            )
            # Synthetic, pre-issued follow-up. Never change the bootstrap expectation.
            issued = uuid4()
            xid = work.scalar(text("SELECT pg_current_xact_id()::text"))
            plan["writes"].append(
                [xid, "users", False, dict(id=str(actor), edit_token=str(issued))]
            )
            if (
                work.execute(
                    text("UPDATE asset_registry.users SET edit_token=:edit WHERE id=:actor"),
                    dict(edit=issued, actor=actor),
                ).rowcount
                != 1
            ):
                pytest.fail("synthetic update missed")

        if kind == "browser":
            item = json.loads(os.environ["TEST_E2E_OWNER"])
            item[5] = plan
            monkeypatch.setenv("TEST_E2E_OWNER", json.dumps(item))
    clean = snapshot(observer)
    observer.rollback()
    with writer.begin() as outer:
        for sql in MUTATIONS[damage]:
            writer.execute(text(sql))
        # Make anomalies visible to a separate backend during the attempted recovery.
        outer.commit()
    bad = snapshot(observer)
    if bad == clean:
        pytest.fail("fault not injected")
    observer.rollback()
    try:
        with no_mutations(work), pytest.raises(RuntimeError):
            finish()
        work.rollback()
        compare(observer, bad)
    finally:
        # Withdraw only fixture-injected changes, not by calling a permissive cleanup.
        with writer.begin():
            restore_fixture(writer, clean, damage)
    compare(observer, clean)
    retry()


def restore_fixture(c, clean, damage):
    # Fixture repair uses the pre-injection copy exclusively; the guard never sees this copy.
    idx = (
        1
        if damage
        in {"audit", "after", "missing_audit", "other_audit", "wrong_target", "audit_id", "paired"}
        else None
    )
    if idx or damage in (
        "email",
        "role",
        "user",
        "paired",
        "activity",
        "version",
        "pair",
        "hash",
        "display",
        "timestamps",
    ):
        if idx:
            c.execute(
                text("DELETE FROM asset_registry.audit_logs WHERE action='auth.bootstrap_admin'")
            )
            for row in clean[1]:
                if row.action == "auth.bootstrap_admin":
                    c.execute(
                        text(
                            """INSERT INTO asset_registry.audit_logs SELECT (jsonb_populate_record(NULL::asset_registry.audit_logs,CAST(:data AS jsonb))).*"""
                        ),
                        dict(data=json.dumps(dict(row._mapping), default=str)),
                    )
        for row in clean[0]:
            c.execute(
                text("""UPDATE asset_registry.users SET email=:email,role=:role,display_name=:display_name,password_hash=:password_hash,is_active=:is_active,
            auth_version=:auth_version,created_at=:created_at,edit_token=:edit_token,must_change_password=:must_change_password,temporary_expires_at=:temporary_expires_at WHERE id=:id"""),
                dict(row._mapping),
            )
    elif damage == "management":
        c.execute(text("DELETE FROM asset_registry.login_limits WHERE scope='management_account'"))
    else:
        c.execute(text("DELETE FROM asset_registry.sessions"))
        for row in clean[2]:
            c.execute(
                text(
                    "INSERT INTO asset_registry.sessions VALUES(:id,:user_id,:token_digest,:auth_version,:created_at,:expires_at,:revoked_at)"
                ),
                dict(row._mapping),
            )
