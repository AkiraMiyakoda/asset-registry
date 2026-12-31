"""Use an actual committed 0004 and a different backend for the rollback oracle."""

from contextlib import contextmanager
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text

from tests.integration.test_e2e_guard import snapshot
from tests.integration.test_postgres import engine
from tests.integration.test_user_schema import historical, migration


@contextmanager
def run(c):
    ctx = MigrationContext.configure(c, opts={"version_table_schema": "migration"})
    with Operations.context(ctx):
        yield
        c.execute(
            text("UPDATE migration.alembic_version SET version_num=:rev"),
            dict(rev=migration.revision),
        )


def evidence(c):
    # Private comparison; never render rows, ACLs or keys as assertion operands.
    return (
        snapshot(c),
        c.scalar(text("SELECT version_num FROM migration.alembic_version")),
        *[
            c.execute(text(q)).all()
            for q in (
                """SELECT oid,relname,relowner,relacl::text FROM pg_class WHERE relnamespace='asset_registry'::regnamespace ORDER BY oid""",
                """SELECT attrelid,attname,attnum,atttypid,attnotnull,attacl::text,pg_get_expr(adbin,adrelid) FROM pg_attribute LEFT JOIN pg_attrdef ON adrelid=attrelid AND adnum=attnum WHERE attrelid IN (SELECT oid FROM pg_class WHERE relnamespace='asset_registry'::regnamespace) AND attnum>0 AND NOT attisdropped ORDER BY 1,3""",
                """SELECT oid,convalidated,pg_get_constraintdef(oid) FROM pg_constraint WHERE connamespace='asset_registry'::regnamespace ORDER BY oid""",
                """SELECT indexname,indexdef FROM pg_indexes WHERE schemaname='asset_registry' ORDER BY 1""",
            )
        ],
    )


def admin_sql(compose, database, sql):
    compose(
        "exec",
        "-u",
        "postgres",
        "-T",
        "db",
        "psql",
        "-X",
        "-U",
        "postgres",
        "-d",
        database,
        "-v",
        "ON_ERROR_STOP=1",
        "-c",
        sql,
    )


@pytest.fixture
def old_db(compose, isolated_integration):
    """Per-case clone. On rejection discard only this generated Compose database."""
    name = "t5_" + uuid4().hex
    source = engine("migration")
    try:
        with source.connect() as initial:
            if initial.scalar(text("SELECT current_database()")) != "asset_registry_test":
                pytest.fail("wrong disposable database")
            url = source.url.set(database=name)
    finally:
        source.dispose()

    def privileged(sql, database=name):
        admin_sql(compose, database, sql)

    privileged("CREATE DATABASE " + name + " TEMPLATE asset_registry_test", "postgres")
    try:
        privileged(
            "REVOKE ALL ON DATABASE "
            + name
            + " FROM PUBLIC; GRANT CONNECT ON DATABASE "
            + name
            + " TO asset_migrator,asset_app"
        )
        isolated_integration.add(name)
        db = create_engine(
            url,
            connect_args={"options": "-c search_path=asset_registry"},
            hide_parameters=True,
            pool_pre_ping=True,
        )
        try:
            with db.begin() as c, Operations.context(MigrationContext.configure(c)):
                if c.scalar(text("SELECT current_database()")) != name or any(snapshot(c)[:5]):
                    pytest.fail("wrong historical clone")
                historical(c)
                c.execute(text("UPDATE migration.alembic_version SET version_num='0004_loans'"))
            yield db
        finally:
            db.dispose()
    finally:
        isolated_integration.discard(name)
        privileged("DROP DATABASE " + name, "postgres")


def attempt(db, reason):
    with db.connect() as reader, db.connect() as writer:
        before = evidence(reader)
        reader.rollback()
        with pytest.raises(RuntimeError, match=reason), writer.begin(), run(writer):
            migration.upgrade()
        if evidence(reader) != before:
            pytest.fail("rollback changed history or catalog")
        reader.rollback()


DROP = "ALTER TABLE asset_registry.users DROP CONSTRAINT users_version_positive"
CHECK = (
    "ALTER TABLE asset_registry.users ADD CONSTRAINT users_version_positive CHECK(auth_version>0)"
)
FAULTS = {
    "missing": DROP,
    "different": DROP + ";" + CHECK.replace(">0", ">=0"),
    "unvalidated": DROP + ";" + CHECK + " NOT VALID",
    "zero": DROP + ";UPDATE asset_registry.users SET auth_version=0",
    "negative": DROP + ";UPDATE asset_registry.users SET auth_version=-1",
    "delete": "GRANT DELETE ON asset_registry.users TO asset_app",
    "public": "GRANT DELETE ON asset_registry.sessions TO PUBLIC",
    "column": "GRANT UPDATE(role) ON asset_registry.users TO asset_app",
    "whole": "GRANT INSERT ON asset_registry.assets TO asset_app",
    "option": "GRANT UPDATE(revoked_at) ON asset_registry.sessions TO asset_app WITH GRANT OPTION",
    "lost": "REVOKE INSERT ON asset_registry.audit_logs FROM asset_app",
    "reference": "GRANT REFERENCES(id) ON asset_registry.users TO asset_app",
    "trigger": "GRANT TRIGGER ON asset_registry.users TO asset_app",
    "maintenance": "GRANT MAINTAIN ON asset_registry.users TO asset_app",
    "truncate": "GRANT TRUNCATE ON asset_registry.users TO asset_app",
    "log": "ALTER TABLE asset_registry.audit_logs DROP CONSTRAINT audit_logs_operation,ADD CONSTRAINT audit_logs_operation CHECK (actor_id IS NULL OR True)",
}


@pytest.mark.parametrize("fault", [*FAULTS, "inherit", "owner"])
def test_reject_drift(old_db, compose, fault):
    def privileged(sql):
        admin_sql(compose, old_db.url.database, sql)

    if fault in ("inherit", "owner"):
        try:
            if fault == "inherit":
                privileged(
                    "CREATE ROLE fixture_extra NOLOGIN; GRANT fixture_extra TO asset_app; GRANT DELETE ON asset_registry.users TO fixture_extra"
                )
            else:
                privileged("GRANT asset_migrator TO asset_app")
            attempt(old_db, "privilege|owner")
        finally:
            if fault == "inherit":
                privileged(
                    "REVOKE DELETE ON asset_registry.users FROM fixture_extra; DROP ROLE fixture_extra"
                )
            else:
                privileged("REVOKE asset_migrator FROM asset_app")
        return
    # Deliberately drift in a committed transaction. Restore with explicit inverse SQL.
    with old_db.begin() as c:
        c.exec_driver_sql(FAULTS[fault])
    try:
        attempt(old_db, "version|authentication version|privilege|constraint")
    finally:
        with old_db.begin() as c:
            if fault in ("missing", "different", "unvalidated", "zero", "negative"):
                if fault in ("different", "unvalidated"):
                    c.exec_driver_sql(DROP)
                c.exec_driver_sql("UPDATE asset_registry.users SET auth_version=9")
                c.exec_driver_sql(CHECK)
            elif fault == "log":
                c.exec_driver_sql(
                    "ALTER TABLE asset_registry.audit_logs DROP CONSTRAINT audit_logs_operation,ADD CONSTRAINT audit_logs_operation "
                    + migration.OLD_LOG
                )
            elif fault == "whole":
                c.exec_driver_sql("REVOKE INSERT ON asset_registry.assets FROM asset_app")
                c.exec_driver_sql(
                    "GRANT INSERT(id,asset_code,name,category,manufacturer,model,serial_number,notes) ON asset_registry.assets TO asset_app"
                )
            elif fault == "lost":
                c.exec_driver_sql("GRANT INSERT ON asset_registry.audit_logs TO asset_app")
            elif fault == "option":
                c.exec_driver_sql(
                    "REVOKE GRANT OPTION FOR UPDATE(revoked_at) ON asset_registry.sessions FROM asset_app"
                )
            else:
                c.exec_driver_sql(
                    FAULTS[fault].replace("GRANT", "REVOKE").replace(" TO ", " FROM ")
                )


MUTATIONS = {
    "name": "UPDATE asset_registry.users SET display_name='unexpected'",
    "credential": "UPDATE asset_registry.users SET password_hash='changed'",
    "extra": "INSERT INTO asset_registry.users(id,email,display_name,role,password_hash,is_active,auth_version,created_at,updated_at,edit_token) SELECT gen_random_uuid(),'extra@example.com',display_name,role,password_hash,is_active,1,now(),now(),gen_random_uuid() FROM asset_registry.users LIMIT 1",
    "missing": "DELETE FROM asset_registry.users WHERE email='idle@example.com'",
    "replace": "UPDATE asset_registry.users SET id=gen_random_uuid() WHERE email='idle@example.com'",
    "asset": "UPDATE asset_registry.assets SET name='other'",
    "loan": "UPDATE asset_registry.loans SET checked_out_at=checked_out_at-interval '1 second'",
    "session": "UPDATE asset_registry.sessions SET expires_at=expires_at+interval '1 second'",
    "audit": "UPDATE asset_registry.audit_logs SET request_id=gen_random_uuid()",
    "limits": "UPDATE asset_registry.login_limits SET attempts=attempts+1",
}


@pytest.mark.parametrize("case", MUTATIONS)
def test_history_mismatch(old_db, monkeypatch, case):
    with old_db.begin() as c:
        c.execute(
            text(
                """INSERT INTO asset_registry.users(id,email,display_name,role,password_hash,is_active,auth_version,created_at,updated_at) SELECT gen_random_uuid(),'idle@example.com','idle','MEMBER','fixture',true,1,now(),now()"""
            )
        )
    original = migration.op.execute

    def inject(sql, *args, **kwargs):
        result = original(sql, *args, **kwargs)
        if str(sql).startswith("UPDATE asset_registry.users SET edit_token="):
            migration.op.get_bind().exec_driver_sql(MUTATIONS[case])
        return result

    with monkeypatch.context() as ctx:
        ctx.setattr(migration.op, "execute", inject)
        attempt(old_db, "Historical data mismatch")
    with old_db.begin() as c, run(c):
        migration.upgrade()
    with old_db.connect() as other:
        assert (
            other.scalar(text("SELECT version_num FROM migration.alembic_version"))
            == migration.revision
        )


def test_blocked_writers(old_db):
    from concurrent.futures import ThreadPoolExecutor

    from tests.conftest import eventually

    with (
        old_db.connect() as writer,
        old_db.connect() as other,
        old_db.connect() as reader,
        ThreadPoolExecutor(1) as workers,
    ):
        hold, blocked = [c.scalar(text("SELECT pg_backend_pid()")) for c in (writer, other)]
        writer.rollback()
        before = evidence(reader)
        reader.rollback()
        with writer.begin() as outer, Operations.context(MigrationContext.configure(writer)):
            migration.protect()
            future = workers.submit(
                other.execute, text("UPDATE asset_registry.users SET display_name='blocked'")
            )
            try:
                assert eventually(
                    lambda: (
                        reader.scalar(
                            text("SELECT :pid=ANY(pg_blocking_pids(:other))"),
                            dict(pid=hold, other=blocked),
                        )
                        or None
                    )
                )
                assert (
                    reader.scalar(
                        text(
                            """SELECT count(*) FROM pg_locks WHERE pid=:pid AND mode='AccessExclusiveLock' AND granted AND relation=ANY(SELECT oid FROM pg_class WHERE relnamespace='asset_registry'::regnamespace AND relkind='r')"""
                        ),
                        dict(pid=hold),
                    )
                    == 6
                )
            finally:
                outer.rollback()
                future.result(timeout=10)
                other.rollback()
        if evidence(reader) != before:
            pytest.fail("concurrent update survived")
