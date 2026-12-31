from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

BASE = "/api/v1"
URL = f"{BASE}/assets/{uuid4()}"


def test_contract():
    paths = create_app().openapi()["paths"]
    operations = {v["operationId"]: v for ops in paths.values() for v in ops.values()}
    # Independent inventory: M3-1 and earlier, then the M3-06 additions.
    existing = {
        "getHealth",
        "getReadiness",
        "getDashboard",
        "getCurrentUser",
        "getCsrfToken",
        "login",
        "logout",
        "changePassword",
        "listAssets",
        "createAsset",
        "getAsset",
        "updateAsset",
        "checkoutAsset",
        "returnAsset",
        "startMaintenance",
        "endMaintenance",
        "retireAsset",
        "listLoans",
        "listBorrowers",
    }
    management = {
        ("get", "/api/v1/users"): "listUsers",
        ("post", "/api/v1/users"): "createUser",
        ("get", "/api/v1/users/{id}"): "getUser",
        ("patch", "/api/v1/users/{id}"): "updateUser",
        ("post", "/api/v1/users/{id}/reset-password"): "resetUserPassword",
    }
    assert len(existing) == 19 and len(management) == 5
    assert sum(len(ops) for ops in paths.values()) == len(operations) == 24
    assert set(operations) == existing | set(management.values())
    for (method, path), expected in management.items():
        assert paths[path][method]["operationId"] == expected
    for op in (
        "checkoutAsset",
        "returnAsset",
        "startMaintenance",
        "endMaintenance",
        "retireAsset",
        "listLoans",
        "listBorrowers",
        "getAsset",
    ):
        item = operations[op]
        security: dict[str, list[str]] = {"SessionCookie": []}
        if "requestBody" in item:
            security["CsrfHeader"] = []
            assert {"409", "415"} <= item["responses"].keys()
        assert item["security"] == [security]
        for response in item["responses"].values():
            assert {"Cache-Control", "X-Request-ID"} <= response["headers"].keys()


@pytest.mark.parametrize("v", [True, False, None, "1", 1.0, 0, -1, 2**53])
def test_input(v):
    with TestClient(create_app()) as c:
        for op in ["checkout", "return", "start-maintenance", "end-maintenance", "retire"]:
            r = c.post(URL + "/" + op, json={"version": v})
            assert r.status_code == 422 and "version" in r.json()["field_errors"]


@pytest.mark.parametrize(
    "bad",
    [
        "page=0",
        "page=1&page=1",
        "page=1.0",
        "page_size=101",
        "page=2147483648",
        "borrower_id=x",
        "unknown=x",
    ],
)
def test_page(bad):
    with TestClient(create_app()) as c:
        for name in ("borrowers", "loans"):
            r = c.get(f"{BASE}/{name}?{bad}")
            assert r.status_code == 422 and r.headers["cache-control"] == "no-store"


def test_checkout_validation():
    with TestClient(create_app()) as c:
        extras: list[dict[str, object]] = [
            {"borrower_id": None},
            {"borrower_id": 123},
            {"extra": True},
        ]
        for extra in extras:
            r = c.post(URL + "/checkout", json={"version": 1, **extra})
            assert r.status_code == 422
        assert c.post(URL + "/checkout", content="{}").status_code == 415
        assert c.post(URL + "/checkout", json={"version": 1, "x": "x" * 65536}).status_code == 422
        assert c.get(BASE + "/loans?q=x").status_code == 422
        for q in (" ", "a" * 81):
            r = c.get(BASE + "/borrowers", params={"q": q})
            assert r.status_code == 422 and "q" in r.json()["field_errors"]
