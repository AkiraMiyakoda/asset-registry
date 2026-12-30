"""Seed a synthetic administrator only in the isolated Playwright database."""

import json
import os
import re
import subprocess
from pathlib import Path

from sqlalchemy import Engine, text

from app.auth.security import HASH
from app.auth.service import GLOBAL_KEY
from app.cli.bootstrap_admin import create_admin
from app.persistence.database import DatabaseSettings, create_database_engine
from tests.loan_guard import (
    check_unmanaged,
    identity,
    lock_stores,
    verify_global_limit,
    verify_operations,
)


def isolated_port() -> int:
    project = os.environ.get("TEST_COMPOSE_PROJECT", "")
    port_text = os.environ.get("TEST_DB_PORT", "")
    if (
        not re.fullmatch(r"asset-m104-[a-z0-9]+", project)
        or os.environ.get("POSTGRES_DB") != "asset_registry_test"
        or not re.fullmatch(r"[0-9]{1,5}", port_text)
        or not 1 <= int(port_text) <= 65535
    ):
        raise ValueError("Invalid isolated E2E database configuration")

    identity = subprocess.check_output(
        [
            "docker",
            "ps",
            "-q",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "--filter",
            "label=com.docker.compose.service=db",
        ],
        text=True,
        timeout=5,
    ).split()
    if len(identity) != 1:
        raise ValueError("Expected exactly one running isolated database container")

    result = json.loads(
        subprocess.check_output(
            ["docker", "inspect", identity[0]],
            text=True,
            timeout=5,
        )
    )
    container = result[0]
    labels = container["Config"]["Labels"]
    bindings = container["NetworkSettings"]["Ports"].get("5432/tcp") or []
    if (
        labels.get("com.docker.compose.project") != project
        or labels.get("com.docker.compose.service") != "db"
        or not any(
            Path(path).parts[-2:] == ("tests", "compose.test.yaml")
            for path in labels.get("com.docker.compose.project.config_files", "").split(",")
        )
        or bindings != [{"HostIp": "127.0.0.1", "HostPort": port_text}]
        or "POSTGRES_DB=asset_registry_test" not in container["Config"]["Env"]
    ):
        raise ValueError("The supplied port is not bound to the isolated E2E database")
    return int(port_text)


def ownership(conn):
    users = conn.execute(
        text("SELECT id::text,email,edit_token::text FROM asset_registry.users ORDER BY email")
    ).all()
    markers = conn.execute(
        text(
            "SELECT id::text,target_id::text FROM asset_registry.audit_logs WHERE action='auth.bootstrap_admin' AND target_type='user'"
        )
    ).all()
    if (
        [row.email for row in users] != ["browser@example.com", "other@example.com"]
        or len(markers) != 1
        or markers[0].target_id != users[0].id
    ):
        raise RuntimeError("Missing E2E owner")
    return [
        users[0].id,
        users[1].id,
        markers[0].id,
        identity(conn),
        {r.id: r.edit_token for r in users},
    ]


def verify_owner(conn, owner, expected, loans, operations):
    verify_global_limit(conn)
    if ownership(conn) != owner:
        raise RuntimeError("E2E owner changed")
    actual = dict(
        conn.execute(text("SELECT id::text,asset_code FROM asset_registry.assets")).tuples().all()
    )
    logs = conn.execute(
        text(
            "SELECT action,target_id::text,actor_id::text FROM asset_registry.audit_logs WHERE target_type='asset'"
        )
    ).all()
    created = [target for action, target, _ in logs if action == "asset.created"]
    if (
        expected != actual
        or len(created) != len(actual)
        or set(created) != set(actual)
        or any(
            actor
            not in (owner[:2] if action in ("asset.checked_out", "asset.returned") else owner[:1])
            or target not in actual
            for action, target, actor in logs
        )
    ):
        raise RuntimeError("Unexpected business data")
    verify_operations(conn, operations, actual, owner[:2], loans)
    check_unmanaged(conn, owner[4])


def cleanup(conn, owner, expected, loans=None, operations=None):
    verify_owner(conn, owner, expected, loans, operations)
    conn.execute(text("DELETE FROM asset_registry.loans"))
    conn.execute(text("DELETE FROM asset_registry.assets"))
    conn.execute(text("DELETE FROM asset_registry.audit_logs"))
    conn.execute(text("DELETE FROM asset_registry.sessions"))
    conn.execute(text("DELETE FROM asset_registry.users"))
    conn.execute(text("DELETE FROM asset_registry.login_limits WHERE scope <> 'global'"))
    if (
        conn.execute(
            text(
                "UPDATE asset_registry.login_limits SET attempts=0 WHERE scope='global' AND subject_key=:key"
            ),
            {"key": GLOBAL_KEY},
        ).rowcount
        != 1
    ):
        raise RuntimeError("Missing global limit")


def main():
    port = isolated_port()
    engine = create_database_engine(
        DatabaseSettings(
            host="127.0.0.1",
            port=port,
            name="asset_registry_test",
            user="asset_migrator",
            password_file=Path(os.environ["TEST_DB_MIGRATION_FILE"]),
        )
    )
    try:
        with engine.begin() as conn:
            lock_stores(conn)
            secret = os.environ.get("TEST_AUTH_PASSWORD")
            if not secret:
                evidence = (
                    conn,
                    json.loads(os.environ["TEST_E2E_OWNER"]),
                    json.loads(os.environ["TEST_E2E_ASSETS"]),
                    json.loads(os.environ["TEST_E2E_LOANS"]),
                    json.loads(os.environ["TEST_E2E_OPERATIONS"]),
                )
                if os.environ.get("TEST_DISABLE_MEMBER") == "yes":
                    verify_owner(*evidence)
                    member = evidence[1][1]
                    # The six exclusive locks remain held through the conditional write.
                    if evidence[3] or not conn.scalar(
                        text(
                            "SELECT EXISTS (SELECT FROM asset_registry.users "
                            "WHERE id=:id AND role='MEMBER' AND is_active)"
                        ),
                        {"id": member},
                    ):
                        raise RuntimeError("Unexpected member state")
                    if (
                        conn.execute(
                            text(
                                "UPDATE asset_registry.users SET is_active=false "
                                "WHERE id=:id AND role='MEMBER' AND is_active"
                            ),
                            {"id": member},
                        ).rowcount
                        != 1
                    ):
                        raise RuntimeError("Unexpected member state")
                else:
                    cleanup(*evidence)
                return
            verify_global_limit(conn)
            if conn.scalar(
                text("""SELECT EXISTS(SELECT FROM asset_registry.loans) OR EXISTS(SELECT FROM asset_registry.assets)
               OR EXISTS(SELECT FROM asset_registry.audit_logs) OR EXISTS(SELECT FROM asset_registry.users)
               OR EXISTS(SELECT FROM asset_registry.sessions)
               OR EXISTS(SELECT FROM asset_registry.login_limits WHERE scope<>'global' OR attempts<>0)""")
            ):
                raise RuntimeError("Unexpected business data")
            identity(conn)
            from contextlib import nullcontext
            from unittest.mock import MagicMock

            # Reuse the CLI on the already locked connection, without a second commit.
            bootstrap = MagicMock(spec=Engine)
            bootstrap.begin.return_value = nullcontext(conn)
            if not create_admin(bootstrap, "browser@example.com", "検証管理者", HASH.hash(secret)):
                raise RuntimeError("Could not create the isolated E2E administrator")
            conn.execute(
                text("""
                INSERT INTO asset_registry.users (edit_token,id,email,display_name,role,password_hash,is_active,created_at,updated_at)
                VALUES (gen_random_uuid(),gen_random_uuid(),'other@example.com',:name,'MEMBER',:hash,true,now(),now())
            """),
                {
                    "hash": HASH.hash(os.environ["TEST_AUTH_OTHER_PASSWORD"]),
                    "name": "検証管理者"
                    if os.environ.get("TEST_SAME_NAME") == "yes"
                    else "別の検証利用者",
                },
            )
            marker = ownership(conn)
        print(json.dumps(marker))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
