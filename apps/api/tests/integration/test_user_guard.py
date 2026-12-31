"""Stage 2: predeclared, synthetic writes. No management endpoint or real credential."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests import loan_guard
from tests.integration.test_e2e_guard import snapshot
from tests.integration.test_postgres import engine
from tests.integration.test_store_guard import no_mutations
from tests.integration.transaction_probe import Probe, require

NOW = datetime(2026, 1, 1, tzinfo=UTC)
DAY = NOW + timedelta(days=1)
ACT = "user.disabled"


def seed(conn):
    loan_guard.lock_stores(conn)
    identity = loan_guard.identity(conn)
    loan_guard.verify_global_limit(conn)
    original = snapshot(conn)
    require(not any(original[:5]) and len(original[5]) == 1 and original[5][0].attempts == 0)
    actor, member, first, old, new, session, audit, request = (uuid4() for _ in range(8))
    for key, edit, email, role in (
        (actor, first, "admin@example.com", "ADMIN"),
        (member, old, "member@example.com", "MEMBER"),
    ):
        conn.execute(
            text("""INSERT INTO asset_registry.users(id,email,display_name,role,password_hash,is_active,created_at,updated_at,edit_token)
            VALUES(:id,:email,'T5',:role,'fixture',true,:ts,:ts,:edit)"""),
            dict(id=key, edit=edit, email=email, role=role, ts=NOW),
        )
    digest = uuid4().bytes + uuid4().bytes
    conn.execute(
        text(
            """INSERT INTO asset_registry.sessions VALUES(:id,:member,:digest,1,:ts,:expiry,NULL)"""
        ),
        dict(id=session, member=member, digest=digest, ts=NOW, expiry=DAY),
    )
    # Full projections from declared fixture inputs only. The common slot predates seeding.
    expected = [
        [
            (
                actor,
                "admin@example.com",
                "T5",
                "ADMIN",
                "fixture",
                True,
                1,
                NOW,
                NOW,
                first,
                False,
                None,
            ),
            (
                member,
                "member@example.com",
                "T5",
                "MEMBER",
                "fixture",
                False,
                2,
                NOW,
                DAY,
                new,
                True,
                DAY,
            ),
        ],
        [
            (
                audit,
                actor,
                ACT,
                "user",
                member,
                {"edit_token_before": str(old), "edit_token_after": str(new)},
                request,
                DAY,
            )
        ],
        [(session, member, digest, 1, NOW, DAY, DAY)],
        [],
        [],
        list(original[5]),
    ]
    return identity, original, expected


@contextmanager
def synthetic(db, expected):
    users, logs, sessions, _, _, limits = expected
    admin, member = users
    audit = logs[0]
    probe = Probe()
    entry: dict = {}
    probe.attach(db)
    key = uuid4().bytes + uuid4().bytes
    try:
        with probe.request(entry):
            with db.begin() as c:
                c.execute(
                    text(
                        """INSERT INTO asset_registry.login_limits VALUES('management_account',:key,:ts,1,:end)"""
                    ),
                    dict(key=key, ts=NOW, end=DAY),
                )
            with db.begin() as c:
                c.execute(
                    text(
                        """UPDATE asset_registry.users SET is_active=false,auth_version=auth_version+1,updated_at=:ts,edit_token=:token,must_change_password=true,temporary_expires_at=:expiry WHERE id=:id AND edit_token=:old"""
                    ),
                    dict(
                        id=member[0],
                        old=audit[5]["edit_token_before"],
                        ts=DAY,
                        expiry=DAY,
                        token=member[9],
                    ),
                )
                c.execute(
                    text("""UPDATE asset_registry.sessions SET revoked_at=:ts WHERE id=:id"""),
                    dict(id=sessions[0][0], ts=DAY),
                )
                c.execute(
                    text("""INSERT INTO asset_registry.audit_logs (id,actor_id,action,target_type,target_id,details,request_id,occurred_at)
                    VALUES(:id,:actor_id,:action,'user',:target_id,jsonb_build_object('edit_token_before',CAST(:before AS text),'edit_token_after',CAST(:after AS text)),:request_id,:ts)"""),
                    dict(
                        id=audit[0],
                        actor_id=admin[0],
                        action=ACT,
                        target_id=member[0],
                        request_id=audit[6],
                        ts=DAY,
                        before=audit[5]["edit_token_before"],
                        after=audit[5]["edit_token_after"],
                    ),
                )
    finally:
        probe.close()
    probe.require_idle()
    reserve, business = entry["transactions"]
    for tx in (reserve, business):
        tx.verify(entry)
        require(tx.result == "committed")
    require(reserve.number != business.number)
    require([(s.kind, s.rows) for s in reserve.writes()] == [("reservation", 1)])
    require(
        [(s.kind, s.rows) for s in business.writes()]
        == [("update.users", 1), ("update.sessions", 1), ("insert.audit_logs", 1)]
    )
    change, revoke, event = business.writes()
    require(change.ids["id"] == str(member[0]) and revoke.ids["id"] == str(sessions[0][0]))
    require(
        event.ids
        == dict(
            id=str(audit[0]),
            actor_id=str(admin[0]),
            target_id=str(member[0]),
            request_id=str(audit[6]),
            action=ACT,
        )
    )
    limits.append(("management_account", key, NOW, 1, DAY))
    yield


def recover(c, identity, expected, interrupt=False):
    loan_guard.lock_stores(c)
    require(loan_guard.identity(c) == identity)
    loan_guard.verify_global_limit(c)
    for actual, planned in zip(snapshot(c), expected, strict=True):
        require([tuple(row) for row in actual] == sorted(planned, key=lambda r: r[:2]))
    c.execute(
        text("DELETE FROM asset_registry.audit_logs WHERE id=:id"), dict(id=expected[1][0][0])
    )
    c.execute(text("DELETE FROM asset_registry.sessions WHERE id=:id"), dict(id=expected[2][0][0]))
    if interrupt:
        raise RuntimeError("interrupted")
    c.execute(
        text("DELETE FROM asset_registry.users WHERE id=ANY(:ids)"),
        dict(ids=[r[0] for r in expected[0]]),
    )
    c.execute(
        text(
            "DELETE FROM asset_registry.login_limits WHERE scope='management_account' AND subject_key=:key"
        ),
        dict(key=expected[5][-1][1]),
    )


@pytest.fixture
def managed(compose):
    db = engine("migration")
    try:
        with db.begin() as c:
            identity, original, expected = seed(c)
        with synthetic(db, expected), db.connect() as reader:
            before = snapshot(reader)
            reader.rollback()
            try:
                yield db, identity, expected
            finally:
                with pytest.raises(RuntimeError, match="interrupted"), db.begin() as work:
                    recover(work, identity, expected, interrupt=True)
                if snapshot(reader) != before:
                    pytest.fail("not restored after rollback")
                reader.rollback()
                with db.begin() as work:
                    recover(work, identity, expected)
                if snapshot(reader) != original:
                    pytest.fail("recovery incomplete")
    finally:
        db.dispose()


CHANGES = {
    "edit": "UPDATE asset_registry.users SET edit_token=gen_random_uuid()",
    "flags": "UPDATE asset_registry.users SET must_change_password=false,temporary_expires_at=NULL",
    "expiry": "UPDATE asset_registry.users SET temporary_expires_at=temporary_expires_at+interval '1 microsecond'",
    "version": "UPDATE asset_registry.users SET auth_version=auth_version+1",
    "extra": "INSERT INTO asset_registry.users SELECT gen_random_uuid(),'extra@example.com',display_name,role,password_hash,true,1,now(),now(),gen_random_uuid(),false,NULL FROM asset_registry.users LIMIT 1",
    "missing": "DELETE FROM asset_registry.users WHERE role='MEMBER'",
    "replacement": "UPDATE asset_registry.users SET id=gen_random_uuid() WHERE role='MEMBER'",
    "email": "UPDATE asset_registry.users SET email='changed@example.com' WHERE role='MEMBER'",
    "name": "UPDATE asset_registry.users SET display_name='unknown'",
    "role": "UPDATE asset_registry.users SET role='ADMIN'",
    "active": "UPDATE asset_registry.users SET is_active=true",
    "limit": "INSERT INTO asset_registry.login_limits SELECT 'management_source',subject_key,window_start,attempts,expires_at FROM asset_registry.login_limits WHERE scope='management_account'",
    "global": "UPDATE asset_registry.login_limits SET subject_key=decode(repeat('ab',32),'hex') WHERE scope='global'",
    "no_log": "DELETE FROM asset_registry.audit_logs",
    "extra_log": "INSERT INTO asset_registry.audit_logs SELECT gen_random_uuid(),actor_id,action,target_type,target_id,details,request_id,occurred_at FROM asset_registry.audit_logs",
    "purpose": "UPDATE asset_registry.audit_logs SET id=request_id",
    "operation": "UPDATE asset_registry.audit_logs SET action='user.updated'",
    "session": "UPDATE asset_registry.sessions SET user_id=(SELECT id FROM asset_registry.users WHERE role='ADMIN')",
    "revoked": "UPDATE asset_registry.sessions SET revoked_at=NULL",
}


@pytest.mark.parametrize("case", CHANGES)
def test_stop_before_cleanup(managed, case):
    db, identity, expected = managed
    with db.connect() as c, c.begin() as outer:
        if case in ("missing", "replacement"):
            c.execute(text("DELETE FROM asset_registry.sessions"))
        c.execute(text(CHANGES[case]))
        with no_mutations(c), pytest.raises(RuntimeError):
            recover(c, identity, expected)
        outer.rollback()
