"""Cross-check a single-asset browser scenario without writing or amending its ledger."""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

from app.persistence.database import DatabaseSettings, create_database_engine
from tests.seed_e2e import isolated_port, verify_owner


def require(ok):
    if not ok:
        raise RuntimeError("Unexpected business snapshot")


def check(conn, evidence):
    conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    verify_owner(
        conn,
        evidence["owner"],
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
    require(asset.updated_at == datetime.fromisoformat(evidence["updated_at"]))
    events = conn.execute(
        text(
            "SELECT occurred_at,details FROM asset_registry.audit_logs "
            "WHERE target_type='asset' ORDER BY occurred_at"
        )
    ).all()
    require(len(events) == asset.version)
    if asset.version > 1:
        require(events[-1].details["new_version"] == asset.version)
        require(events[-2].occurred_at < asset.updated_at <= events[-1].occurred_at)
    rows = conn.execute(
        text(
            "SELECT id::text, checked_out_at, returned_at FROM asset_registry.loans "
            "ORDER BY checked_out_at DESC, id DESC"
        )
    ).all()
    require(sum(row.returned_at is None for row in rows) == int(evidence["status"] == "ON_LOAN"))
    for row, item in zip(rows, evidence["history"], strict=True):
        require(row[0] == item["id"] and item["asset"]["id"] == asset[0])
        require(row.checked_out_at == datetime.fromisoformat(item["checked_out_at"]))
        returned = item["returned_at"]
        require(row.returned_at == (datetime.fromisoformat(returned) if returned else None))
        require(row.checked_out_at <= (row.returned_at or asset.updated_at) <= asset.updated_at)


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
