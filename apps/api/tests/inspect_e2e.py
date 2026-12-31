"""Cross-check a single-asset browser scenario without writing or amending its ledger."""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

from app.persistence.database import DatabaseSettings, create_database_engine
from tests.seed_e2e import isolated_port, receive, verify_owner


def require(ok):
    if not ok:
        raise RuntimeError("Unexpected business snapshot")


def api_time(value):
    require(
        isinstance(value, str)
        and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]{1,6}0*)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
            value,
        )
    )
    stamp = datetime.fromisoformat(value.upper())
    require(stamp.utcoffset() is not None)
    return stamp


def check(conn, evidence):
    conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    check_snapshot(conn, evidence)


def check_snapshot(conn, evidence):
    # verify_owner matches the full audit multiset, including request, actor and details.
    verify_owner(
        conn,
        receive(evidence["owner"]),
        evidence["assets"],
        evidence["loans"],
        evidence["operations"],
    )
    counts = conn.execute(
        text("SELECT status,count(*) FROM asset_registry.assets GROUP BY status")
    ).all()
    require(counts == [(evidence["status"], 1)])
    asset = conn.execute(
        text("SELECT id::text,version,updated_at FROM asset_registry.assets")
    ).one()
    require(asset[0] == evidence["id"] and asset.version == evidence["version"])
    require(asset.updated_at == api_time(evidence["updated_at"]))
    # This single-asset scenario has one creation and consecutive state operations.
    # Registration carries version/status, not previous_version/new_version.
    versions = {}
    for op in evidence["operations"]:
        if op["outcome"] != "confirmed":
            continue
        details = op["details"]
        created = op["action"] == "asset.created"
        version = details["version" if created else "new_version"]
        require(op["asset"] == asset[0] and version not in versions)
        versions[version] = details
    require(len(versions) == asset.version and 1 in versions)
    status = versions[1]["status"]
    for version in range(2, asset.version + 1):
        require(version in versions)
        step = versions[version]
        require(step["previous_version"] == version - 1 and step["previous_status"] == status)
        status = step["new_status"]
    require(status == evidence["status"])
    times = conn.scalars(
        text("SELECT occurred_at FROM asset_registry.audit_logs WHERE target_type='asset'")
    ).all()
    require(len(times) == asset.version and all(t and t.utcoffset() is not None for t in times))
    rows = conn.execute(
        text(
            "SELECT id::text, checked_out_at, returned_at FROM asset_registry.loans "
            "ORDER BY checked_out_at DESC, id DESC"
        )
    ).all()
    require(sum(row.returned_at is None for row in rows) == int(evidence["status"] == "ON_LOAN"))
    for row, item in zip(rows, evidence["history"], strict=True):
        require(row[0] == item["id"] and item["asset"]["id"] == asset[0])
        require(row.checked_out_at == api_time(item["checked_out_at"]))
        returned = item["returned_at"]
        require(row.returned_at == (api_time(returned) if returned is not None else None))
        require(row.returned_at is None or row.checked_out_at <= row.returned_at)


def main():
    engine = create_database_engine(
        DatabaseSettings(
            host="127.0.0.1",
            port=isolated_port(),
            name="asset_registry_test",
            user="asset_migrator",
            password_file=Path(os.environ["TEST_DB_MIGRATION_FILE"]),
        )
    )
    try:
        with engine.begin() as conn:
            check(conn, json.load(sys.stdin))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
