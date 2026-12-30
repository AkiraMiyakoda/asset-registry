"""Test-side HTTP evidence. Never infer successful writes from stores at cleanup."""

import json
from contextvars import ContextVar
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api import assets, loans

PATH = "/api/v1/assets"
ACTIONS = {
    "checkout": "asset.checked_out",
    "return": "asset.returned",
    "retire": "asset.retired",
    "start-maintenance": "asset.maintenance_started",
    "end-maintenance": "asset.maintenance_ended",
}


@dataclass
class AssetFixture:
    email: str
    second: UUID = field(default_factory=uuid4)
    loans: dict = field(default_factory=dict)
    issued: dict[str, set[str]] = field(
        default_factory=lambda: {k: set() for k in ("asset", "loan", "audit")}
    )
    operations: list[dict] = field(default_factory=list)
    rows: dict = field(default_factory=dict)

    def issue(self, purpose: str) -> UUID:
        key = uuid4()
        self.issued[purpose].add(str(key))
        return key

    def install(self, monkeypatch):
        # TestClient forwards this context into the individual ASGI worker.
        active: ContextVar[dict] = ContextVar("asset_operation")

        def issue():
            entry = active.get()
            kind = entry["sequence"].pop(0)
            key = self.issue(kind)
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
            if not hasattr(client, "observed_boundary"):
                self.observe(client)
                client.observed_boundary = True
            entry = dict(
                outcome="unknown",
                action=action,
                actor=client.fixture_actor,
                asset=parts[0],
                sequence=sequence,
            )
            self.operations.append(entry)
            token = active.set(entry)
            try:
                result = original(client, request, **kwargs)
                if result.is_success:
                    self.confirm(entry, result, json.loads(request.content))
                elif entry.get("boundary") == "rolled_back":
                    entry["outcome"] = (
                        "rolled_back"
                        if result.status_code >= 500 or "audit" in entry
                        else "rejected"
                    )
                elif result.is_client_error and "boundary" not in entry and "audit" not in entry:
                    entry["outcome"] = "rejected"
                return result
            finally:
                active.reset(token)

        monkeypatch.setattr(TestClient, "send", send)
        self.active = active

    def observe(self, client):
        # Record completed DBAPI calls, not a pre-commit SQLAlchemy event.
        dialect = client.app.state.auth.engine.dialect
        commit, rollback = dialect.do_commit, dialect.do_rollback

        def record_commit(conn):
            entry = self.active.get(None)
            if entry is not None:
                entry["boundary"] = "committing"
            commit(conn)
            if entry is not None:
                entry["boundary"] = "committed"

        def record_rollback(conn):
            rollback(conn)
            entry = self.active.get(None)
            if entry is not None and "boundary" not in entry:
                entry["boundary"] = "rolled_back"

        dialect.do_commit = record_commit
        dialect.do_rollback = record_rollback

    def confirm(self, entry, result, body):
        row = result.json()
        asset = entry["asset"]
        action = entry["action"]
        if entry.get("boundary") != "committed" or row["id"] != asset:
            raise RuntimeError("Unconfirmed write")
        request = result.headers["x-request-id"]
        if action == "asset.created":
            details = {"status": "AVAILABLE", "version": 1}
        else:
            previous = self.rows[asset]
            details = {"previous_version": body["version"], "new_version": row["version"]}
            if action == "asset.updated":
                if body["version"] == row["version"] and "audit" not in entry:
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
        if entry["sequence"]:
            raise RuntimeError("Incomplete write identity")
        self.rows[asset] = self.rows.get(asset, {}) | row
        entry.update(outcome="confirmed", request=request, details=details)
