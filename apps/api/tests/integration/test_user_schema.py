"""Stage 2 only: relational contracts on a disposable Compose cluster."""

from importlib import import_module

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.integration.test_e2e_guard import snapshot
from tests.integration.test_postgres import engine

migration = import_module("migrations.versions.0005_user_management")
CREATE = """INSERT INTO asset_registry.users
(id,email,role,display_name,password_hash,is_active,created_at,updated_at,edit_token)
VALUES(gen_random_uuid(),'member@example.com','MEMBER','sample','fixture',true,now(),now(),gen_random_uuid())"""
EVENT = """INSERT INTO asset_registry.audit_logs(id,actor_id,action,target_type,target_id,request_id,occurred_at)
SELECT gen_random_uuid(),id,:action,'user',id,gen_random_uuid(),now() FROM asset_registry.users"""
LIMIT = """INSERT INTO asset_registry.login_limits VALUES(:scope,decode(repeat('02',32),'hex'),now(),1,now()+interval '1 minute')"""


@pytest.fixture
def schema(compose):
    db = engine("migration")
    try:
        with (
            db.connect() as c,
            c.begin() as outer,
            Operations.context(MigrationContext.configure(c)),
        ):
            yield c
            outer.rollback()
    finally:
        db.dispose()


def historical(c):
    migration.downgrade()
    for sql in (
        """INSERT INTO asset_registry.users(id,email,role,display_name,password_hash,is_active,created_at,updated_at,auth_version)
        SELECT gen_random_uuid(),lower(r)||'@example.com',r,r,'fixture',true,now(),now(),9 FROM (VALUES ('ADMIN'),('MEMBER')) AS v(r)""",
        """INSERT INTO asset_registry.sessions SELECT gen_random_uuid(),id,decode(repeat('01',32),'hex'),9,now(),now()+interval '1 hour',NULL FROM asset_registry.users WHERE role='MEMBER'""",
        """INSERT INTO asset_registry.assets(id,asset_code,name,category,status) VALUES(gen_random_uuid(),'KEEP','A','C','ON_LOAN')""",
        """INSERT INTO asset_registry.loans(id,asset_id,borrower_id,checked_out_by,checked_out_at)
        SELECT gen_random_uuid(),a.id,b.id,u.id,now() FROM asset_registry.assets a,asset_registry.users b,asset_registry.users u WHERE u.role='ADMIN' AND b.role='MEMBER'""",
        """INSERT INTO asset_registry.audit_logs(id,action,target_type,target_id,request_id,occurred_at)
        SELECT gen_random_uuid(),'auth.bootstrap_admin','user',id,gen_random_uuid(),now() FROM asset_registry.users WHERE role='ADMIN'""",
    ):
        c.execute(text(sql))


def test_history(schema):
    historical(schema)
    before = snapshot(schema)
    migration.upgrade()
    after = snapshot(schema)
    assert after[1:] == before[1:] and [r[:-3] for r in after[0]] == before[0]
    tokens = {r[-3] for r in after[0]}
    assert len(tokens) == 2 and all(
        r[-3].version == 4 and r[-2:] == (False, None) for r in after[0]
    )
    migration.downgrade()
    assert snapshot(schema) == before
    migration.upgrade()
    assert tokens.isdisjoint(r[-3] for r in snapshot(schema)[0])


@pytest.mark.parametrize("fault", ["terminal", "inactive", "grant", "constraint", "late"])
def test_atomic_upgrade(schema, monkeypatch, fault):
    historical(schema)
    if fault == "late":
        original = migration.verify

        def fail(up):
            original(up)
            if up:
                raise RuntimeError("late")

        monkeypatch.setattr(migration, "verify", fail)
    else:
        schema.execute(
            text(
                {
                    "terminal": "UPDATE asset_registry.users SET auth_version=9223372036854775807",
                    "inactive": "UPDATE asset_registry.users SET is_active=false",
                    "grant": "GRANT UPDATE(role) ON asset_registry.users TO asset_app",
                    "constraint": "ALTER TABLE asset_registry.login_limits DROP CONSTRAINT login_limits_scope_allowed",
                }[fault]
            )
        )
    before = snapshot(schema)
    with pytest.raises((DBAPIError, RuntimeError)), schema.begin_nested():
        migration.upgrade()
    assert snapshot(schema) == before
    assert not schema.scalar(
        text("SELECT has_column_privilege('asset_app','asset_registry.users','email','INSERT')")
    )


@pytest.mark.parametrize(
    "reason", ["temporary", "audit", "account", "source", "bootstrap", "password", "terminal"]
)
def test_refuse_downgrade(schema, reason):
    schema.execute(text(CREATE.replace("MEMBER", "ADMIN")))
    if reason == "audit":
        schema.execute(text(EVENT), dict(action="user.updated"))
    elif reason in ("account", "source"):
        schema.execute(text(LIMIT), dict(scope="management_" + reason))
    elif reason in ("bootstrap", "password"):
        schema.execute(
            text("""INSERT INTO asset_registry.audit_logs(id,actor_id,action,target_type,target_id,request_id,occurred_at,details)
        SELECT gen_random_uuid(),CASE WHEN :cli THEN NULL ELSE id END,:action,'user',id,gen_random_uuid(),now(),jsonb_build_object('edit_token_after',edit_token) FROM asset_registry.users"""),
            dict(
                cli=reason == "bootstrap",
                action="auth.bootstrap_admin" if reason == "bootstrap" else "auth.password_changed",
            ),
        )
    else:
        schema.execute(
            text(
                "UPDATE asset_registry.users SET "
                + (
                    "must_change_password=true,temporary_expires_at=now()"
                    if reason == "temporary"
                    else "auth_version=9223372036854775807"
                )
            )
        )
    before = snapshot(schema)
    with pytest.raises((DBAPIError, RuntimeError)), schema.begin_nested():
        migration.downgrade()
    assert snapshot(schema) == before
    migration.verify(True)


def test_real_app_permissions(compose):
    db = engine("app")
    try:
        with db.connect() as c, c.begin() as outer:
            user = c.scalar(text(CREATE + " RETURNING id"))
            assert (
                c.scalar(
                    text("SELECT auth_version FROM asset_registry.users WHERE id=:id"),
                    dict(id=user),
                )
                == 1
            )
            c.execute(
                text(
                    """UPDATE asset_registry.users SET email='new@example.com',display_name='B',role='ADMIN',is_active=false,edit_token=gen_random_uuid(),must_change_password=true,temporary_expires_at=now()+interval '24 hours',updated_at=now(),password_hash='changed',auth_version=auth_version+1"""
                )
            )
            for action in (
                "created",
                "updated",
                "promoted",
                "demoted",
                "disabled",
                "reactivated",
                "password_reset",
            ):
                c.execute(text(EVENT), dict(action="user." + action))
            for scope in ("management_account", "management_source"):
                c.execute(text(LIMIT), dict(scope=scope))
            for sql in (
                "UPDATE asset_registry.users SET id=id",
                "UPDATE asset_registry.users SET created_at=now()",
                CREATE.replace("edit_token)", "edit_token,auth_version)").replace(
                    "gen_random_uuid())", "gen_random_uuid(),2)"
                ),
                "DELETE FROM asset_registry.users",
                "TRUNCATE asset_registry.users CASCADE",
                "ALTER TABLE asset_registry.users ADD COLUMN forbidden int",
                "CREATE TABLE asset_registry.forbidden(n int)",
                "UPDATE asset_registry.audit_logs SET action='x'",
                "DELETE FROM asset_registry.loans",
            ):
                with pytest.raises(DBAPIError) as exc, c.begin_nested():
                    c.execute(text(sql))
                assert getattr(exc.value.orig, "sqlstate", None) == "42501"
            with c.begin_nested() as grant:
                with c.begin_nested():
                    c.execute(text("GRANT DELETE ON asset_registry.users TO PUBLIC"))
                assert not c.scalar(
                    text("SELECT has_table_privilege('asset_registry.users','DELETE')")
                )
                grant.rollback()
            outer.rollback()
    finally:
        db.dispose()


def test_invalid_pairs(schema):
    schema.execute(text(CREATE))
    for sql in (
        "UPDATE asset_registry.users SET must_change_password=true",
        "UPDATE asset_registry.users SET temporary_expires_at=now()",
        "UPDATE asset_registry.users SET edit_token='00000000-0000-0000-0000-000000000000'",
        EVENT.replace(":action", "'user.other'"),
        EVENT.replace(":action", "'user.created'").replace("'user'", "'asset'"),
        LIMIT.replace(":scope", "'unknown'"),
    ):
        with pytest.raises(DBAPIError) as exc, schema.begin_nested():
            schema.execute(text(sql))
        assert getattr(exc.value.orig, "sqlstate", None) == "23514"
    with pytest.raises(DBAPIError) as exc, schema.begin_nested():
        schema.execute(text("UPDATE asset_registry.users SET is_active=false"))
        schema.execute(text(CREATE))
    assert getattr(exc.value.orig, "sqlstate", None) == "23505"


def test_borrower_plan(schema):
    """Use synthetic history and a savepoint-only candidate index."""
    historical(schema)
    migration.upgrade()
    schema.execute(
        text("""INSERT INTO asset_registry.loans(id,asset_id,borrower_id,checked_out_by,checked_out_at,returned_by,returned_at)
        SELECT gen_random_uuid(),asset_id,borrower_id,checked_out_by,checked_out_at-i*interval '1 day',checked_out_by,checked_out_at
        FROM asset_registry.loans CROSS JOIN generate_series(1,10000) AS g(i)""")
    )
    schema.execute(text("ANALYZE asset_registry.loans"))
    query = """SELECT EXISTS(SELECT FROM asset_registry.loans WHERE borrower_id=:owner AND returned_at IS NULL)"""
    owner = schema.scalar(text("SELECT id FROM asset_registry.users WHERE role='MEMBER'"))

    def measure():
        plan = schema.scalar(
            text("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) " + query), dict(owner=owner)
        )[0]
        assert "Execution Time" in plan
        return (
            plan["Execution Time"],
            plan["Plan"]["Shared Hit Blocks"],
            plan["Plan"]["Plans"][0]["Node Type"],
        )

    for active in (True, False):
        if not active:
            schema.execute(
                text(
                    "UPDATE asset_registry.loans SET returned_at=now(),returned_by=checked_out_by WHERE returned_at IS NULL"
                )
            )
        assert schema.scalar(text(query), dict(owner=owner)) is active
        before = measure()
        with schema.begin_nested() as local:
            schema.execute(
                text(
                    "CREATE INDEX candidate_active_owner ON asset_registry.loans(borrower_id) WHERE returned_at IS NULL"
                )
            )
            after = measure()
            assert schema.scalar(text(query), dict(owner=owner)) is active
            local.rollback()
        print("borrower plans", active, before, after)


def test_preserve_reservations_and_privileges(schema):
    for scope in ("login_account", "login_source", "change_account", "change_source"):
        schema.execute(text(LIMIT), dict(scope=scope))
    before = snapshot(schema)
    migration.downgrade()
    assert snapshot(schema) == before
    migration.upgrade()
    assert snapshot(schema) == before
    assert not schema.scalar(
        text("""SELECT EXISTS(SELECT FROM information_schema.table_privileges
    WHERE table_schema='asset_registry' AND table_name='users' AND grantee IN ('asset_app','PUBLIC')
    AND (privilege_type<>'SELECT' OR is_grantable='YES'))""")
    )
    assert not schema.scalar(
        text("""SELECT EXISTS(SELECT FROM information_schema.column_privileges
    WHERE table_schema='asset_registry' AND table_name='users' AND (grantee='PUBLIC' OR (grantee='asset_app' AND is_grantable='YES')))""")
    )
    assert schema.scalar(
        text("SELECT has_table_privilege('asset_app','asset_registry.users','SELECT')")
    )
