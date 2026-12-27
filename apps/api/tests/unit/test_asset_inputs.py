import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.asset_models import AssetCreate, AssetPatch, AssetQuery
from app.main import create_app

BASE = {"asset_code": " pc-1_ ", "name": "PC", "category": "端末"}
PATH = "/api/v1/assets"


@pytest.mark.parametrize(
    ("key", "limit"),
    [
        ("asset_code", 40),
        ("name", 120),
        ("category", 80),
        ("manufacturer", 120),
        ("model", 120),
        ("serial_number", 120),
        ("notes", 2000),
    ],
)
def test_length(key, limit):
    unit = "a" if key == "asset_code" else "🍎"
    for size in [1, limit]:
        model = AssetCreate.model_validate(BASE | {key: unit * size})
        assert len(getattr(model, key)) == size
    with pytest.raises(ValidationError):
        AssetCreate.model_validate(BASE | {key: unit * (limit + 1)})
    for blank in [None, "", " \t"]:
        if key in BASE:
            with pytest.raises(ValidationError):
                AssetCreate.model_validate(BASE | {key: blank})
        else:
            assert getattr(AssetCreate.model_validate(BASE | {key: blank}), key) is None


@pytest.mark.parametrize("space", ["\x1c", "\x85", "\ufeff", "\u3000"])
def test_spaces(space):
    strip = space != "\ufeff"
    for value in (space, space + "a" + space, "a" + space + "b"):
        expected = value.strip() if strip else value
        patch = AssetPatch(version=1, model=value, notes=value)
        assert patch.model == (expected or None)
        assert patch.notes == (value if expected else None)
        assert AssetQuery(q=value, category=value).q == (expected or None)
        if expected:
            assert AssetPatch(version=1, name=value).name == expected
        else:
            with pytest.raises(ValidationError):
                AssetPatch(version=1, name=value)
        if expected == "a":
            assert AssetCreate.model_validate(BASE | {"asset_code": value}).asset_code == "A"
        else:
            with pytest.raises(ValidationError):
                AssetCreate.model_validate(BASE | {"asset_code": value})


def test_validation():
    model = AssetCreate.model_validate(BASE | {"notes": " A\rB\r\n ", "name": "e\u0301" * 60})
    assert model.notes == " A\nB\n " and model.asset_code == "PC-1_"
    for value in ["ß", "ａ", "ı", "A B", "é", "a/1", "\0", "\ud800"]:
        with pytest.raises(ValidationError):
            AssetCreate.model_validate(BASE | {"asset_code": value})
    for key in ["name", "category", "model", "notes"]:
        for bad in ["\0", "\ud800", 1, False]:
            with pytest.raises(ValidationError):
                AssetPatch.model_validate({"version": 1, key: bad})
    assert AssetPatch(version=1, notes=None).model_dump(exclude_unset=True) == {
        "version": 1,
        "notes": None,
    }


def test_http_inputs(monkeypatch):
    monkeypatch.delenv("AUTH_MODE", raising=False)
    with TestClient(create_app()) as client:
        for raw in ["1.0", "1e0", "true", '"1"', "-1", "0", "9007199254740992"]:
            r = client.patch(
                PATH + "/" + str(uuid4()),
                content='{"name":"x","version":' + raw + "}",
                headers={"Content-Type": "application/json"},
            )
            assert r.status_code == 422 and set(r.json()["field_errors"]) == {"version"}
        cases: list[dict[str, object]] = [
            {},
            {"name": None},
            {"category": None},
            {"status": "AVAILABLE"},
            {"asset_code": "A"},
            {"id": str(uuid4())},
            {"unexpected_private": "secret_input"},
        ]
        for extra in cases:
            r = client.patch(PATH + "/" + str(uuid4()), json={"version": 1, **extra})
            assert (
                r.status_code == 422
                and "unexpected_private" not in r.text
                and "secret_input" not in r.text
            )
        for query in [
            "q=x&q=y",
            "extra=x",
            "status=",
            "status=X",
            "page=0",
            "page=-1",
            "page=1.0",
            "page=2147483648",
            "page_size=101",
            "page=%2B1",
            "q=%FF",
            "q=%00",
            "q=" + "a" * 121,
            "category=" + "b" * 81,
        ]:
            assert client.get(PATH + "?" + query).status_code == 422
        assert client.post(PATH, content="bad").status_code == 415
        assert client.get(PATH + "/bad").status_code == 422


@pytest.mark.parametrize(
    ("path", "size", "data"),
    [
        (PATH, 65536, BASE),
        ("/api/v1/auth/login", 8192, {"email": "demo@example.com", "password": "fixture password"}),
    ],
)
@pytest.mark.asyncio
async def test_chunks(path, size, data):
    from app.api.common import LimitJsonBody

    for n in (size - 1, size, size + 1):
        for headers in [[], [(b"content-length", b"1")]]:
            raw = json.dumps(data).encode().ljust(n)
            chunks = iter([raw[:32], raw[32:]])
            messages = []

            async def receive():
                chunk = next(chunks)
                return {"type": "http.request", "body": chunk, "more_body": len(chunk) == 32}

            async def send(message):
                messages.append(message)

            async def accepted(scope, receive, send):
                assert (await receive())["body"] == raw
                await send({"status": 200})

            await LimitJsonBody(accepted)(
                {
                    "type": "http",
                    "method": "POST",
                    "path": path,
                    "headers": [(b"content-type", b"application/json"), *headers],
                },
                receive,
                send,
            )
            assert messages[0]["status"] == (422 if n > size else 200)
