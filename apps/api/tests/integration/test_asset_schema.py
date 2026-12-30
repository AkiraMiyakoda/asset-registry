from importlib import import_module
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.integration.test_postgres import engine


@pytest.fixture
def schema(compose):
    db = engine("migration")
    try:
        with db.connect() as conn, conn.begin() as outer:
            yield conn
            outer.rollback()
    finally:
        db.dispose()


def test_columns_and_constraints(schema):
    db = engine("app")
    try:
        with db.connect() as conn:
            editable = {"name", "category", "manufacturer", "model", "serial_number", "notes"}
            for col in editable | {
                "id",
                "asset_code",
                "version",
                "created_at",
                "updated_at",
                "status",
            }:
                for op, allowed in [
                    ("INSERT", editable | {"id", "asset_code"}),
                    ("UPDATE", editable | {"version", "updated_at", "status"}),
                ]:
                    assert conn.scalar(
                        text("SELECT has_column_privilege('asset_registry.assets',:col,:op)"),
                        {"col": col, "op": op},
                    ) is (col in allowed)
            for sql in [
                "UPDATE asset_registry.assets SET asset_code='B'",
                "INSERT INTO asset_registry.assets(status) VALUES('AVAILABLE')",
                "DELETE FROM asset_registry.assets",
                "TRUNCATE asset_registry.assets",
            ]:
                with pytest.raises(DBAPIError) as denied, conn.begin_nested():
                    conn.execute(text(sql))
                assert getattr(denied.value.orig, "sqlstate", None) == "42501"
    finally:
        db.dispose()
    schema.execute(
        text(
            "INSERT INTO asset_registry.assets(id,asset_code,name,category) VALUES(gen_random_uuid(),'OK','A','C')"
        )
    )
    for assignment in [
        "name=' '",
        "category=''",
        "asset_code='lower'",
        "asset_code='A!'",
        "version=0",
        "version=9007199254740992",
        "status='BAD'",
    ]:
        with pytest.raises(DBAPIError) as invalid, schema.begin_nested():
            schema.execute(
                text("UPDATE asset_registry.assets SET " + assignment + " WHERE asset_code='OK'")
            )
        assert getattr(invalid.value.orig, "sqlstate", None) == "23514"


def test_audit_matrix_and_migration(schema):
    migration = import_module("migrations.versions.0003_assets")
    with Operations.context(MigrationContext.configure(schema)):
        import_module("migrations.versions.0005_user_management").downgrade()
        import_module("migrations.versions.0004_loans").downgrade()
        assert not schema.scalar(
            text(
                "SELECT has_column_privilege('asset_app','asset_registry.assets','status','UPDATE')"
            )
        )
        migration.downgrade()
        user = uuid4()
        schema.execute(
            text("""INSERT INTO asset_registry.users(id,email,display_name,role,password_hash,is_active,created_at,updated_at)
        VALUES(:id,'fixture@example.com','fixture','ADMIN','fixture',true,now(),now())"""),
            {"id": user},
        )
        schema.execute(
            text(
                """INSERT INTO asset_registry.sessions VALUES(gen_random_uuid(),:id,decode(repeat('01',32),'hex'),1,now(),now()+interval '1 hour',NULL)"""
            ),
            {"id": user},
        )

        def record(action, kind, target, actor):
            schema.execute(
                text("""INSERT INTO asset_registry.audit_logs(id,action,target_type,target_id,actor_id,request_id,occurred_at)
            VALUES(gen_random_uuid(),:a,:k,:t,:u,gen_random_uuid(),now())"""),
                dict(a=action, k=kind, t=target, u=actor),
            )

        def snapshot():
            return [
                schema.execute(text("SELECT * FROM asset_registry." + table + " ORDER BY 1")).all()
                for table in ("users", "sessions", "login_limits", "audit_logs")
            ]

        record("auth.bootstrap_admin", "user", user, None)
        with schema.begin_nested() as simulated:
            record("auth.logout", "user", user, None)
            invalid = snapshot()
            with pytest.raises(DBAPIError) as incompatible, schema.begin_nested():
                migration.upgrade()
            assert getattr(incompatible.value.orig, "sqlstate", None) == "23514"
            assert snapshot() == invalid
            simulated.rollback()
        before = snapshot()
        migration.upgrade()
        assert snapshot() == before
        with schema.begin_nested() as populated:
            schema.execute(
                text(
                    "INSERT INTO asset_registry.assets(id,asset_code,name,category) VALUES(gen_random_uuid(),'OK','A','C')"
                )
            )
            with pytest.raises(DBAPIError, match="Asset data exists"), schema.begin_nested():
                migration.downgrade()
            populated.rollback()
        asset = uuid4()
        matrix = {
            **{
                "auth." + a: ("user", user, user)
                for a in ["login_succeeded", "logout", "password_changed", "password_change_failed"]
            },
            "auth.bootstrap_admin": ("user", user, None),
            "auth.login_failed": ("unknown", None, None),
            "auth.login_limited": ("unknown", None, None),
            "asset.created": ("asset", asset, user),
            "asset.updated": ("asset", asset, user),
        }
        for action, allowed in matrix.items():
            record(action, *allowed)
            kind, target, actor = allowed
            for args in [
                ("asset" if kind != "asset" else "user", target, actor),
                (kind, None if target else user, actor),
                (kind, target, None if actor else user),
            ]:
                with pytest.raises(DBAPIError) as denied, schema.begin_nested():
                    record(action, *args)
                assert getattr(denied.value.orig, "sqlstate", None) == "23514"
        with pytest.raises(DBAPIError), schema.begin_nested():
            record("auth.logout", "user", asset, user)
        with pytest.raises(DBAPIError, match="Asset data exists"), schema.begin_nested():
            migration.downgrade()


@pytest.mark.parametrize(
    "phase", ["normal", "marker", "third", "audit", "second", "global", "late"]
)
def test_joint_cleanup(schema, phase):
    from contextlib import contextmanager
    from unittest.mock import MagicMock

    from sqlalchemy import event

    from tests.integration.test_auth import AssetFixture, owned_auth_data

    @contextmanager
    def transaction():
        with schema.begin_nested():
            yield schema

    def snapshot():
        return [
            schema.execute(text("SELECT * FROM asset_registry." + table + " ORDER BY 1,2")).all()
            for table in ("assets", "audit_logs", "users", "sessions", "login_limits", "loans")
        ]

    db = MagicMock()
    db.begin.side_effect = transaction
    assets = AssetFixture("second@example.com")
    initial = snapshot()
    deletes = []

    def guard(conn, cursor, statement, *args):
        if statement.startswith("DELETE FROM"):
            deletes.append(statement)
        if phase == "late" and statement.startswith(
            "UPDATE asset_registry.login_limits SET attempts="
        ):
            raise RuntimeError("late cleanup failure")

    try:
        with owned_auth_data(db, "fixture", assets) as owner:
            key = assets.issue("asset")
            audit_id = assets.issue("audit")
            request = uuid4()
            created, updated = schema.execute(
                text("""INSERT INTO asset_registry.assets(id,asset_code,name,category)
                VALUES(:key,'TEST','fixture','fixture') RETURNING created_at,updated_at"""),
                {"key": key},
            ).one()
            assets.rows[str(key)] = dict(
                id=str(key),
                asset_code="TEST",
                name="fixture",
                category="fixture",
                status="AVAILABLE",
                version=1,
                manufacturer=None,
                model=None,
                serial_number=None,
                notes=None,
                created_at=created,
                updated_at=updated,
            )
            schema.execute(
                text("""INSERT INTO asset_registry.audit_logs
                (id,actor_id,action,target_type,target_id,request_id,occurred_at,details)
                VALUES(:id,:actor,'asset.created','asset',:target,:request,now(),jsonb_build_object('status','AVAILABLE','version',1))"""),
                {
                    "id": audit_id,
                    "request": request,
                    "actor": owner,
                    "target": uuid4() if phase == "audit" else key,
                },
            )
            assets.operations.append(
                dict(
                    outcome="confirmed",
                    action="asset.created",
                    asset=str(key),
                    actor=str(owner),
                    request=str(request),
                    audit=str(audit_id),
                    details=dict(status="AVAILABLE", version=1),
                )
            )
            schema.execute(
                text("""INSERT INTO asset_registry.sessions
                SELECT gen_random_uuid(),id,uuid_send(id)||uuid_send(id),1,now(),
                now()+interval '1 hour',NULL FROM asset_registry.users""")
            )
            schema.execute(
                text("""INSERT INTO asset_registry.login_limits VALUES
                ('login_account',decode(repeat('01',32),'hex'),now(),1,now()+interval '1 hour')""")
            )
            schema.execute(text("UPDATE asset_registry.login_limits SET attempts=1"))
            if phase == "marker":
                schema.execute(
                    text(
                        "DELETE FROM asset_registry.audit_logs WHERE action='auth.bootstrap_admin'"
                    )
                )
            elif phase == "third":
                schema.execute(
                    text("""INSERT INTO asset_registry.users
                SELECT gen_random_uuid(),'third@example.com','third','MEMBER','fixture',true,1,now(),now(),gen_random_uuid()""")
                )
            elif phase == "second":
                schema.execute(
                    text("UPDATE asset_registry.users SET email='other@example.com' WHERE id=:id"),
                    {"id": assets.second},
                )
            elif phase == "global":
                schema.execute(text("DELETE FROM asset_registry.login_limits WHERE scope='global'"))
            prepared = snapshot()
            event.listen(schema, "before_cursor_execute", guard)
    except RuntimeError as error:
        expected = {"late": "late cleanup failure", "audit": "Asset fixture ownership lost"}.get(
            phase, "Authentication fixture ownership lost"
        )
        if phase == "normal" or str(error) != expected:
            raise
    else:
        if phase != "normal":
            pytest.fail("cleanup should have failed")
    finally:
        if event.contains(schema, "before_cursor_execute", guard):
            event.remove(schema, "before_cursor_execute", guard)
    if len(deletes) != (6 if phase in ("normal", "late") else 0):
        pytest.fail("unexpected cleanup attempts")
    if snapshot() != (initial if phase == "normal" else prepared):
        pytest.fail("partial cleanup or unexpected data loss")


def test_loan_schema(schema):
    c = schema
    migration = import_module("migrations.versions.0004_loans")
    with Operations.context(MigrationContext.configure(c)):
        import_module("migrations.versions.0005_user_management").downgrade()
        migration.downgrade()
        c.execute(
            text("""INSERT INTO asset_registry.users(id,email,display_name,role,password_hash,is_active,created_at,updated_at)
        VALUES(gen_random_uuid(),'loan@example.com','test','MEMBER','fixture',true,now(),now())""")
        )
        c.execute(
            text("""INSERT INTO asset_registry.assets(id,asset_code,name,category)
          VALUES(gen_random_uuid(),'A','asset','test')""")
        )
        for status in ("ON_LOAN", "MAINTENANCE"):
            with c.begin_nested() as bad:
                c.execute(
                    text("UPDATE asset_registry.assets SET status=:s,version=9007199254740991"),
                    {"s": status},
                )
                with pytest.raises(DBAPIError, match="Incompatible asset state"), c.begin_nested():
                    migration.upgrade()
                assert c.scalar(text("SELECT to_regclass('asset_registry.loans')")) is None
                bad.rollback()

        def snapshot():
            return [
                c.execute(text("SELECT * FROM asset_registry." + t)).all()
                for t in ("assets", "users", "sessions", "audit_logs", "login_limits")
            ]

        before = snapshot()
        migration.upgrade()
        assert snapshot() == before
        for op in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            assert not c.scalar(
                text("SELECT has_table_privilege('asset_app','asset_registry.loans',:op)"),
                {"op": op},
            )
        create = {"id", "asset_id", "borrower_id", "checked_out_by", "checked_out_at"}
        finish = {"returned_by", "returned_at"}
        for col in create | finish:
            for op, allowed in [
                ("INSERT", create),
                ("UPDATE", finish),
                ("SELECT", create | finish),
            ]:
                assert c.scalar(
                    text(
                        "SELECT has_column_privilege('asset_app','asset_registry.loans',:col,:op)"
                    ),
                    {"col": col, "op": op},
                ) is (col in allowed)
        for name in (
            "checked_out",
            "returned",
            "maintenance_started",
            "maintenance_ended",
            "retired",
            "unknown",
        ):
            uid = c.scalar(text("SELECT id FROM asset_registry.users"))
            with c.begin_nested() as check:

                def audit(actor, target, kind):
                    c.execute(
                        text("""INSERT INTO asset_registry.audit_logs(id,action,target_type,target_id,actor_id,request_id,occurred_at)
                    VALUES(gen_random_uuid(),:action,:kind,:target,:actor,gen_random_uuid(),now())"""),
                        dict(action="asset." + name, kind=kind, target=target, actor=actor),
                    )

                for args in [
                    (None, uuid4(), "asset"),
                    (uid, None, "asset"),
                    (uid, uuid4(), "user"),
                ]:
                    with pytest.raises(DBAPIError), c.begin_nested():
                        audit(*args)
                if name == "unknown":
                    with pytest.raises(DBAPIError), c.begin_nested():
                        audit(uid, uuid4(), "asset")
                else:
                    audit(uid, uuid4(), "asset")
                    with pytest.raises(DBAPIError), c.begin_nested():
                        migration.downgrade()
                check.rollback()
        with c.begin_nested() as broken:
            c.execute(text("UPDATE asset_registry.assets SET status='ON_LOAN'"))
            with pytest.raises(DBAPIError, match="Loan data exists"), c.begin_nested():
                migration.downgrade()
            broken.rollback()
        sql = """INSERT INTO asset_registry.loans SELECT gen_random_uuid(),a.id,u.id,u.id,now(),NULL,NULL
                FROM asset_registry.users u CROSS JOIN asset_registry.assets a"""
        c.execute(text(sql))
        with pytest.raises(DBAPIError), c.begin_nested():
            c.execute(text(sql))
        for change in [
            "returned_by=borrower_id",
            "returned_at=now()",
            "returned_by=borrower_id,returned_at=now()-interval '1 second'",
            "id='00000000-0000-0000-0000-000000000000'",
            "borrower_id=gen_random_uuid()",
            "asset_id=gen_random_uuid()",
            "checked_out_by=gen_random_uuid()",
            "returned_by=gen_random_uuid(),returned_at=now()",
        ]:
            with pytest.raises(DBAPIError), c.begin_nested():
                c.execute(text("UPDATE asset_registry.loans SET " + change))
        for table in ("users", "assets"):
            with pytest.raises(DBAPIError), c.begin_nested():
                c.execute(text("DELETE FROM asset_registry." + table))
        for i in range(2):
            if i:
                c.execute(text(sql))
            c.execute(
                text(
                    "UPDATE asset_registry.loans SET returned_by=borrower_id,returned_at=checked_out_at"
                )
            )
        assert c.scalar(text("SELECT count(*) FROM asset_registry.loans")) == 2
        with pytest.raises(DBAPIError), c.begin_nested():
            c.execute(text("INSERT INTO asset_registry.loans SELECT * FROM asset_registry.loans"))
        with pytest.raises(DBAPIError, match="Loan data exists"), c.begin_nested():
            migration.downgrade()
