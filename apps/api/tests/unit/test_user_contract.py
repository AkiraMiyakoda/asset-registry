"""M3-05 §7: public wire shapes and isolated validation. No live sessions or database."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.auth import public_identity
from app.api.common import MESSAGES, error_response
from app.api.user_models import Reset, UserPatch
from app.auth.errors import Denied
from app.auth.service import business_actor
from app.main import create_app


@pytest.fixture(scope="module")
def schema():
    return create_app().openapi()


@pytest.mark.parametrize("forced", [False, True])
def test_public_identity(schema, forced):
    row = dict(
        id=uuid4(),
        role="ADMIN",
        is_active=True,
        display_name="Example",
        email="admin@example.com",
        session_id=uuid4(),
        must_change_password=forced,
        auth_version=1,
        edit_token=uuid4(),
    )
    result = public_identity(row, datetime(2030, 1, 1, tzinfo=UTC)).model_dump(mode="json")
    assert result["must_change_password"] is forced
    assert set(result) == {"must_change_password", "expires_at", "session_epoch", "user"}
    assert set(result["user"]) == {"id", "role", "is_active", "display_name", "email"}
    for path, method in (("login", "post"), ("me", "get")):
        operation = schema["paths"]["/api/v1/auth/" + path][method]
        assert (
            operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
            == "#/components/schemas/Identity"
        )
    identity = schema["components"]["schemas"]["Identity"]
    assert "must_change_password" in identity["required"]
    assert identity["properties"]["must_change_password"]["type"] == "boolean"


def test_change_only_error_is_serializable(schema):
    with pytest.raises(Denied) as denied:
        business_actor(dict(id=uuid4(), role="ADMIN", is_active=True, must_change_password=True))
    request = SimpleNamespace(state=SimpleNamespace(request_id=uuid4()))
    reply = error_response(request, denied.value)
    assert reply.status_code == 403
    assert json.loads(bytes(reply.body)) == dict(
        code="PASSWORD_CHANGE_REQUIRED",
        message=MESSAGES["PASSWORD_CHANGE_REQUIRED"],
        request_id=str(request.state.request_id),
    )
    assert reply.headers["Cache-Control"] == "no-store"
    assert (
        "AUTH_VERSION_LIMIT"
        in schema["paths"]["/api/v1/auth/change-password"]["post"]["responses"]["409"][
            "description"
        ]
    )


def test_user_contract(schema):
    models = schema["components"]["schemas"]
    assert set(models["UserPage"]["required"]) == {"items", "total", "page", "page_size"}
    assert set(models["UserRow"]["required"]) == {
        "id",
        "email",
        "display_name",
        "role",
        "is_active",
    }
    detail = models["UserDetail"]
    assert set(detail["required"]) == set(models["UserRow"]["required"]) | {
        "edit_token",
        "created_at",
        "updated_at",
        "must_change_password",
        "terminal_on_disable",
        "temporary_issue",
        "disable_blocks_reactivation",
    }
    assert detail["properties"]["temporary_issue"]["enum"] == ["available", "last", "blocked"]
    for key in ("UserRow", "UserDetail"):
        assert set(models[key]["properties"]) == set(models[key]["required"])
    assert set(models["UserCreate"]["required"]) == {
        "email",
        "display_name",
        "initial_password",
        "role",
    }
    operations = {
        op["operationId"]: op
        for path, methods in schema["paths"].items()
        if path.startswith("/api/v1/users")
        for op in methods.values()
    }
    for name, success, output in [
        ("listUsers", "200", "UserPage"),
        ("getUser", "200", "UserDetail"),
        ("createUser", "201", "UserDetail"),
        ("updateUser", "200", "UserDetail"),
        ("resetUserPassword", "200", "UserDetail"),
    ]:
        op = operations[name]
        assert (
            op["responses"][success]["content"]["application/json"]["schema"]["$ref"]
            == "#/components/schemas/" + output
        )
        assert "PASSWORD_CHANGE_REQUIRED" in op["responses"]["403"]["description"]
        assert all(
            tag in MESSAGES
            for status, response in op["responses"].items()
            if status != success
            for tag in response["description"].split(" / ")
        )
        assert all(
            resp["content"]["application/json"]["schema"]["$ref"]
            == "#/components/schemas/ErrorBody"
            for status, resp in op["responses"].items()
            if status != success
        )
    assert "404" not in operations["createUser"]["responses"]
    assert "Location" in operations["createUser"]["responses"]["201"]["headers"]
    for name in ("createUser", "updateUser", "resetUserPassword"):
        assert "Retry-After" in operations[name]["responses"]["429"]["headers"]
    assert set(operations["resetUserPassword"]["responses"]["409"]["description"].split(" / ")) == {
        "EDIT_TOKEN_CONFLICT",
        "AUTH_VERSION_LIMIT",
        "LAST_ADMIN",
        "CONFLICT",
    }
    assert set(operations["updateUser"]["responses"]["409"]["description"].split(" / ")) == {
        "EDIT_TOKEN_CONFLICT",
        "AUTH_VERSION_LIMIT",
        "LAST_ADMIN",
        "CONFLICT",
        "ACTIVE_LOANS",
        "EMAIL_EXISTS",
    }
    params = operations["listUsers"]["parameters"]
    assert {p["name"] for p in params} == {"q", "role", "is_active", "page", "page_size"}
    assert all(not p["required"] and "anyOf" not in p["schema"] for p in params)


def test_patch_disjoint_shapes(schema):
    variants = schema["components"]["schemas"]["UserPatch"]["oneOf"]
    expected: list[dict[str, object]] = [
        {"display_name": "Test"},
        {"email": "test@example.com"},
        {"display_name": "Test", "email": "test@example.com"},
        {"role": "MEMBER"},
        {"is_active": False},
        {"is_active": True, "temporary_password": "x" * 12},
    ]
    assert len(variants) == len(expected)
    for fields in expected:
        data = dict(fields, edit_token=str(uuid4()))
        matching = [v for v in variants if set(v["required"]) == set(data)]
        assert len(matching) == 1
        variant = matching[0]
        assert variant["additionalProperties"] is False
        assert variant["properties"]["edit_token"]["format"] == "uuid4"
        assert set(variant["properties"]) - data.keys() == (
            {"confirm_terminal" if not data["is_active"] else "confirm_last_temporary"}
            if "is_active" in data
            else set()
        )
        for prop, key in variant["properties"].items():
            assert "anyOf" not in key and key["type"] != "null"
            if prop.startswith("confirm_"):
                assert key["const"] is True
                UserPatch.model_validate(dict(data, **{prop: True}))
            if prop == "is_active":
                assert key["const"] is data["is_active"]
        UserPatch.model_validate(data)


@pytest.mark.parametrize(
    "model,key", [("UserCreate", "initial_password"), ("Reset", "temporary_password")]
)
def test_write_only(schema, model, key):
    properties = schema["components"]["schemas"][model]["properties"]
    secret = properties[key]
    assert secret["writeOnly"] and secret["format"] == "password"
    assert (secret["minLength"], secret["maxLength"]) == (12, 128)
    assert key in schema["components"]["schemas"][model]["required"]


def test_reset_confirmation(schema):
    model = schema["components"]["schemas"]["Reset"]
    assert model["properties"]["confirm_last_temporary"]["const"] is True
    data = {"edit_token": str(uuid4()), "temporary_password": "x" * 12}
    for flag in (False, None, 1, "true"):
        with pytest.raises(ValidationError):
            Reset.model_validate(dict(data, confirm_last_temporary=flag))
    Reset.model_validate(data)
    Reset.model_validate(dict(data, confirm_last_temporary=True))
