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
                    ("UPDATE", editable | {"version", "updated_at"}),
                ]:
                    assert conn.scalar(
                        text("SELECT has_column_privilege('asset_registry.assets',:col,:op)"),
                        {"col": col, "op": op},
                    ) is (col in allowed)
            for sql in [
                "UPDATE asset_registry.assets SET status='AVAILABLE'",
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
