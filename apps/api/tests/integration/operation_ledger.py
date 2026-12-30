"""Test-side HTTP evidence. Never infer successful writes from stores at cleanup."""

import json
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api import assets, loans
from app.api.asset_models import AssetResponse
from tests.integration.transaction_probe import Probe, require
from tests.integration.write_receipt import instant

PATH = "/api/v1/assets"
ACTIONS = {
    "checkout": "asset.checked_out",
    "return": "asset.returned",
    "retire": "asset.retired",
    "start-maintenance": "asset.maintenance_started",
    "end-maintenance": "asset.maintenance_ended",
}


def normalized(field, value):
    if not isinstance(value, str):
        return value
    if field == "notes":
        return value.replace("\r\n", "\n").replace("\r", "\n") if value.strip() else None
    return value.strip() or None


@dataclass
class AssetFixture:
    email: str
    probe: Probe = field(default_factory=Probe)
    second: UUID = field(default_factory=uuid4)
    loans: dict = field(default_factory=dict)
    issued: dict[str, set[str]] = field(
        default_factory=lambda: {
            k: set() for k in ("asset", "loan", "audit", "user", "session", "edit_token")
        }
    )
    operations: list[dict] = field(default_factory=list)
    rows: dict = field(default_factory=dict)

    def issue(self, purpose: str) -> UUID:
        key = uuid4()
        require(all(str(key) not in keys for keys in self.issued.values()))
        self.issued[purpose].add(str(key))
        return key

    def install(self, monkeypatch):
        # TestClient forwards this context into the individual ASGI worker.
        active = self.probe.active

        def issue():
            entry = active.get()
            if entry is None:
                raise RuntimeError("Missing operation")
            kind = entry["sequence"].pop(0)
            key = self.issue(kind)
            # Issuance belongs to an outer transaction, not just its request.
            (owner,) = [t for t in entry["transactions"] if t.result == "open"]
            owner.issued[kind] = str(key)
            entry[kind] = str(key)
            return key

        monkeypatch.setattr(assets, "uuid4", issue)
        monkeypatch.setattr(loans, "uuid4", issue)
        original = TestClient.send

        def send(client, request, **kwargs):
            path = request.url.path
            if request.method not in {"POST", "PATCH"} or not path.startswith(PATH):
                return original(client, request, **kwargs)
            parts = path[len(PATH) :].strip("/").split("/")
            if path == PATH:
                action = "asset.created"
                sequence = ["asset", "audit"]
            elif request.method == "PATCH":
                action = "asset.updated"
                sequence = ["audit"]
            else:
                action = ACTIONS[parts[-1]]
                sequence = ["loan", "audit"] if parts[-1] == "checkout" else ["audit"]
            self.probe.attach(client.app.state.auth.engine)
            entry = dict(
                outcome="unknown",
                action=action,
                actor=client.fixture_actor,
                asset=parts[0],
                sequence=sequence,
            )
            self.operations.append(entry)
            with self.probe.request(entry):
                result = original(client, request, **kwargs)
                self.resolve(
                    entry, result, json.loads(request.content) if result.is_success else {}
                )
                return result

        monkeypatch.setattr(TestClient, "send", send)

    def resolve(self, entry, result, body):
        require(self.probe.active.get() is entry and not self.probe.failed)
        require(
            all(
                item is entry
                or item["outcome"] != "unknown"
                or item.get("asset") != entry["asset"]
                or "http" not in item
                for item in self.operations
            )
        )
        require(entry["run"] == self.probe.run and entry["outcome"] == "unknown")
        require("http" not in entry)
        entry["http"] = result.status_code
        entry["request"] = result.headers["x-request-id"]
        business: list = []
        reservations = []
        for tx in entry["transactions"]:
            tx.verify(entry)
            require(tx.result in ("committed", "rolled_back"))
            require(all(s.kind != "unknown" for s in tx.statements))
            writes = tx.writes()
            if any(s.kind == "reservation" for s in writes):
                require(all(s.kind == "reservation" for s in writes))
                require(not business and tx.result == "committed")
                scopes = [s.ids["scope"] for s in writes if s.ids["scope"] != "cleanup"]
                require(
                    scopes == entry.get("reservation_scopes")
                    and all(s.rows == 1 for s in writes if s.ids["scope"] != "cleanup")
                )
                reservations.append(tx.number)
            elif writes or any(s.kind == "lock" and not s.cancelled for s in tx.statements):
                business.append(tx)
        require(len(reservations) == int("reservation_scopes" in entry))
        entry["reservations"] = reservations
        require(len(business) <= 1)
        tx = business[0] if business else None
        if not result.is_success:
            require(tx is None or tx.result == "rolled_back")
            require(
                result.is_client_error
                or any(t.result == "rolled_back" for t in entry["transactions"])
            )
            require(all(not t.issued or t.result == "rolled_back" for t in entry["transactions"]))
            entry["outcome"] = "rolled_back" if tx and (tx.writes() or tx.issued) else "rejected"
            return
        if tx is None or tx.result != "committed":
            raise RuntimeError("Missing commit")
        require(all(t is tx or not t.issued for t in entry["transactions"]))
        entry["business"] = tx.number
        require(result.status_code == (201 if entry["action"] == "asset.created" else 200))
        self.confirm(entry, result, body, tx)

    def verify_assets(self, conn):
        from sqlalchemy import text

        actual = {}
        for row in conn.execute(text("SELECT * FROM asset_registry.assets")).mappings():
            actual[str(row["id"])] = dict(row) | {"id": str(row["id"])}
        if actual != self.rows:
            raise RuntimeError("Asset ownership lost")

    def confirm(self, entry, result, body, tx):
        row = result.json()
        creation = entry["action"] == "asset.created"
        if creation or entry["action"] == "asset.updated":
            require(set(row) == set(AssetResponse.model_fields))
            AssetResponse.model_validate_json(result.content, strict=True)
        else:
            require(set(row) == {"id", "status", "version", "updated_at"})
        for k in ("created_at", "updated_at"):
            if k in row:
                row[k] = instant(row[k])
                require(row[k].tzinfo is not None)
        asset = entry["asset"]
        action = entry["action"]
        if row["id"] != asset:
            raise RuntimeError("Unconfirmed write")
        request = result.headers["x-request-id"]
        if action == "asset.created":
            details = {"status": "AVAILABLE", "version": 1}
        else:
            previous = self.rows[asset]
            details = {"previous_version": body["version"], "new_version": row["version"]}
            if action == "asset.updated":
                if body["version"] == row["version"] and "audit" not in entry:
                    require(previous == row)
                    require(
                        previous["version"] == row["version"] and entry["sequence"] == ["audit"]
                    )
                    require(
                        not tx.issued
                        and not tx.writes()
                        and any(
                            s.kind == "lock"
                            and not s.cancelled
                            and s.ids.get("id_1") == asset
                            and s.rows == 1
                            for s in tx.statements
                        )
                    )
                    require(
                        all(
                            k == "version" or previous[k] == row[k] == normalized(k, v)
                            for k, v in body.items()
                        )
                    )
                    entry["outcome"] = "unchanged"
                    return
                details["changed_fields"] = sorted(
                    k for k in body if k != "version" and previous[k] != row[k]
                )
            else:
                details.update(previous_status=previous["status"], new_status=row["status"])
                if action == "asset.checked_out":
                    details["loan_id"] = entry["loan"]
                elif action == "asset.returned":
                    (key,) = [
                        k
                        for k, v in self.loans.items()
                        if v["asset"] == asset and v["returned"] is None
                    ]
                    details["loan_id"] = key
        require(row["version"] == (1 if action == "asset.created" else body["version"] + 1))
        if entry["sequence"]:
            raise RuntimeError("Incomplete write identity")
        writes = tx.writes()
        creation = action == "asset.created"
        issued = {"audit": entry["audit"]}
        if creation:
            issued["asset"] = asset
        if action == "asset.checked_out":
            issued["loan"] = entry["loan"]
        require(
            tx.issued == issued
            and all(key in self.issued[purpose] for purpose, key in issued.items())
        )
        expected = ["insert.assets" if creation else "update.assets", "insert.audit_logs"]
        if action in ("asset.checked_out", "asset.returned"):
            checkout = action == "asset.checked_out"
            expected.insert(0, "insert.loans" if checkout else "update.loans")
            loan = writes[0].ids
            require(loan["id" if checkout else "id_1"] == details["loan_id"])
            if checkout:
                require(
                    loan["asset_id"] == asset
                    and loan["borrower_id"] == (body.get("borrower_id") or entry["actor"])
                    and loan["checked_out_by"] == entry["actor"]
                )
            else:
                require(loan["returned_by"] == entry["actor"])
        require([s.kind for s in writes] == expected and all(s.rows == 1 for s in writes))
        require(writes[-2].ids["id" if creation else "id_1"] == asset)
        audit = writes[-1].ids
        require(
            audit["id"] == entry["audit"]
            and audit["actor_id"] == entry["actor"]
            and audit["target_id"] == asset
            and audit["request_id"] == request
            and audit["action"] == action
        )
        proof = writes[-2]
        require(proof.returned == row)
        require(proof.binding and tx.engine_path[proof.binding[-1]][8].binding == proof.binding)
        require(tx.engine_path[proof.binding[-1]][8].ids == proof.ids)
        require(
            proof.binding[:5] == (entry["run"], entry["operation"], tx.number, tx.physical, tx.pid)
        )
        require(tx.dialect_path[proof.binding[-1]][8].returned == row)
        if creation:
            expected_row = {k: normalized(k, body.get(k)) for k in AssetResponse.model_fields}
            expected_row.update(
                asset_code=body["asset_code"].strip().upper(),
                id=asset,
                status="AVAILABLE",
                version=1,
                created_at=proof.returned["created_at"],
                updated_at=proof.returned["updated_at"],
            )
        else:
            expected_row = self.rows[asset].copy()
            if action == "asset.updated":
                expected_row.update(
                    {k: normalized(k, v) for k, v in body.items() if k != "version"}
                )
            else:
                expected_row["status"] = {
                    "asset.checked_out": "ON_LOAN",
                    "asset.returned": "AVAILABLE",
                    "asset.maintenance_started": "MAINTENANCE",
                    "asset.maintenance_ended": "AVAILABLE",
                    "asset.retired": "RETIRED",
                }[action]
            expected_row.update(
                version=body["version"] + 1, updated_at=proof.returned["updated_at"]
            )
        require(all(expected_row[k] == v for k, v in row.items()))
        self.rows[asset] = expected_row
        entry.update(outcome="confirmed", request=request, details=details)
