"""Synthetic clocks inside the existing rollback-only E2E fixture."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests import seed_e2e
from tests.inspect_e2e import check_snapshot
from tests.integration.test_e2e_guard import isolated as isolated
from tests.integration.test_e2e_guard import prepare_cleanup


def scenario(c, monkeypatch, seconds):
    prepare_cleanup(c, monkeypatch)
    owner = seed_e2e.ownership(c)
    actor = owner[0]
    asset, loan, first, second = (str(uuid4()) for _ in range(4))
    base = datetime(2026, 1, 1, tzinfo=UTC)
    created, updated, event = [base + timedelta(seconds=n) for n in seconds]
    checkout = base + timedelta(seconds=10)
    c.execute(
        text("""
        INSERT INTO asset_registry.assets(id,asset_code,name,category,status,version,updated_at)
        VALUES(:asset,'TEST','test','test','ON_LOAN',2,:updated)
    """),
        dict(asset=asset, updated=updated),
    )
    c.execute(
        text("""
        INSERT INTO asset_registry.loans(id,asset_id,borrower_id,checked_out_by,checked_out_at)
        VALUES(:loan,:asset,:actor,:actor,:checkout)
    """),
        dict(loan=loan, asset=asset, actor=actor, checkout=checkout),
    )
    ops = []

    def audit(action, request, stamp, details):
        entry = dict(
            asset=asset,
            actor=actor,
            action=action,
            request=request,
            details=details,
            outcome="confirmed",
        )
        ops.append(entry)
        c.execute(
            text("""
            INSERT INTO asset_registry.audit_logs(id,actor_id,target_type,target_id,action,request_id,occurred_at,details)
            VALUES(:id,:actor,'asset',:asset,:action,:request,:stamp,CAST(:details AS jsonb))
        """),
            dict(entry, id=uuid4(), stamp=stamp, details=json.dumps(details)),
        )

    audit("asset.created", first, created, dict(status="AVAILABLE", version=1))
    audit(
        "asset.checked_out",
        second,
        event,
        dict(
            previous_status="AVAILABLE",
            new_status="ON_LOAN",
            previous_version=1,
            new_version=2,
            loan_id=loan,
        ),
    )
    evidence = dict(
        owner=owner,
        assets={asset: "TEST"},
        operations=ops,
        id=asset,
        status="ON_LOAN",
        version=2,
        updated_at=updated.isoformat(),
        loans={
            loan: dict(
                asset=asset,
                actor=actor,
                borrower=actor,
                returned=None,
                checkout_request=second,
                return_request=None,
            )
        },
        history=[
            dict(
                id=loan, asset=dict(id=asset), checked_out_at=checkout.isoformat(), returned_at=None
            )
        ],
    )
    return evidence, audit


@pytest.mark.parametrize("seconds", [(0, 1, 2), (0, 0, 0), (3, 1, 2), (0, 2, 1), (0, 0, 1)])
def test_snapshot_clock(isolated, monkeypatch, seconds):
    c = isolated
    evidence, audit = scenario(c, monkeypatch, seconds)
    check_snapshot(c, evidence)
    # Return at exactly checkout time, both later than the asset timestamp.
    item = evidence["history"][0]
    key = item["id"]
    actor = evidence["owner"][0]
    request = str(uuid4())
    c.execute(
        text(
            "UPDATE asset_registry.loans SET returned_at=checked_out_at,returned_by=:actor WHERE id=:id"
        ),
        dict(actor=actor, id=key),
    )
    c.execute(
        text("UPDATE asset_registry.assets SET status='AVAILABLE',version=3 WHERE id=:id"),
        dict(id=evidence["id"]),
    )
    audit(
        "asset.returned",
        request,
        datetime(2026, 1, 1, tzinfo=UTC),
        dict(
            previous_status="ON_LOAN",
            new_status="AVAILABLE",
            previous_version=2,
            new_version=3,
            loan_id=key,
        ),
    )
    evidence.update(status="AVAILABLE", version=3)
    evidence["loans"][key].update(returned=actor, return_request=request)
    item["returned_at"] = item["checked_out_at"]
    check_snapshot(c, evidence)
    for bad in (None, "2026-01-01T00:00:00", "2026-01-01T00:00:00+00:60", "2026-01-02T00:00:00Z"):
        with pytest.raises(RuntimeError):
            check_snapshot(c, evidence | {"updated_at": bad})
    for field in ("checked_out_at", "returned_at"):
        with pytest.raises(RuntimeError):
            check_snapshot(c, evidence | {"history": [item | {field: "2026-01-02T00:00:00Z"}]})


@pytest.mark.parametrize(
    "change",
    [
        "SET request_id=gen_random_uuid()",
        "SET action='asset.retired'",
        "SET details=jsonb_set(details,'{new_version}','3')",
        "SET target_id=gen_random_uuid()",
        "DELETE",
        "duplicate",
        "SET details='{}'",
    ],
)
def test_invalid_event(isolated, monkeypatch, change):
    evidence, _ = scenario(isolated, monkeypatch, (0, 0, 0))
    check_snapshot(isolated, evidence)
    if change == "duplicate":
        stmt = """INSERT INTO asset_registry.audit_logs(id,actor_id,target_type,target_id,action,request_id,occurred_at,details)
        SELECT gen_random_uuid(),actor_id,target_type,target_id,action,request_id,occurred_at,details FROM asset_registry.audit_logs"""
    elif change == "DELETE":
        stmt = "DELETE FROM asset_registry.audit_logs"
    else:
        stmt = "UPDATE asset_registry.audit_logs " + change
    isolated.execute(text(stmt + " WHERE action='asset.checked_out'"))
    with pytest.raises(RuntimeError):
        check_snapshot(isolated, evidence)
