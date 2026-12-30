"""M3-06: management decisions and projections, no engine or database."""

from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import dialect

from app.api.user_changes import plan
from app.api.user_models import Reset, UserCreate, UserDetail, UserPatch, UserQuery
from app.api.user_writes import check_admin_count, persist
from app.api.users import detail, summary
from app.auth.errors import Denied
from app.auth.service import TERMINAL_VERSION as H


@pytest.fixture
def row():
    return dict(
        id=uuid4(),
        edit_token=uuid4(),
        auth_version=1,
        display_name="Example",
        email="person@example.com",
        role="MEMBER",
        is_active=True,
        must_change_password=False,
        created_at=datetime(2030, 1, 1, tzinfo=UTC),
        updated_at=datetime(2030, 1, 1, tzinfo=UTC),
    )


def patch(row, **values):
    return UserPatch.model_validate(dict(edit_token=str(row["edit_token"]), **values))


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"email": None},
        {"role": "ADMIN", "display_name": "A"},
        {"is_active": 1},
        {"is_active": True},
        {"is_active": False, "confirm_terminal": False},
        {"display_name": " "},
        {"email": "bad"},
        {"auth_version": 1},
        {"role": "OTHER"},
        {"is_active": False, "temporary_password": "x" * 12},
        {"confirm_last_temporary": True},
        {"role": "ADMIN", "confirm_terminal": True},
        {"display_name": "a", "email": None},
    ],
)
def test_exclusive_patch(row, fields):
    with pytest.raises(ValidationError):
        patch(row, **fields)


@pytest.mark.parametrize(
    "query",
    [
        {"q": " "},
        {"q": "x" * 255},
        {"q": "a\x00b"},
        {"role": "member"},
        {"is_active": "1"},
        {"page": "0"},
        {"page_size": "101"},
        {"unknown": "x"},
    ],
)
def test_invalid_filters(query):
    with pytest.raises(ValidationError):
        UserQuery(**query)


def test_create_boundary():
    data = UserCreate.model_validate(
        dict(
            email=" Person@Example.com ",
            role="ADMIN",
            display_name=" A ",
            initial_password="x" * 12,
        )
    )
    assert data.email == "person@example.com" and data.display_name == "A"
    assert "x" * 12 not in repr(data)


@pytest.mark.parametrize(
    ("version", "issue"),
    [(H - 4, "available"), (H - 3, "last"), (H - 2, "blocked"), (H - 1, "blocked"), (H, "blocked")],
)
def test_detail(row, version, issue):
    row.update(auth_version=version, password_hash="excluded")
    result = UserDetail.project(row)
    assert result.temporary_issue == issue
    assert result.terminal_on_disable == (version == H - 1)
    assert result.disable_blocks_reactivation == (version >= H - 3)
    assert (
        not {"password_hash", "auth_version", "temporary_expires_at"} & result.model_dump().keys()
    )
    assert set(summary.selected_columns.keys()) == {
        "email",
        "display_name",
        "is_active",
        "role",
        "id",
    }
    assert "password_hash" not in detail.selected_columns.keys()


def test_profile_noop_and_stale(row):
    body = patch(row, display_name=" Example ")
    assert plan(row, body, row["id"]) is None
    row["edit_token"] = uuid4()
    with pytest.raises(Denied) as err:
        plan(row, body, row["id"])
    assert err.value.code == "EDIT_TOKEN_CONFLICT"


@pytest.mark.parametrize(
    "fields", [{"email": "other@example.com"}, {"role": "MEMBER"}, {"is_active": False}]
)
def test_self(row, fields):
    row["role"] = "ADMIN"
    with pytest.raises(Denied) as err:
        plan(row, patch(row, **fields), row["id"])
    assert err.value.status == 403


@pytest.mark.parametrize(
    ("fields", "action", "revoke"),
    [
        ({"email": "new@example.com"}, "user.updated", True),
        ({"display_name": "New"}, "user.updated", False),
        ({"role": "ADMIN"}, "user.promoted", True),
        ({"is_active": False}, "user.disabled", True),
    ],
)
def test_changes(row, fields, action, revoke):
    change = plan(row, patch(row, **fields), uuid4())
    assert change and (change.action, change.revoke) == (action, revoke)
    if "role" in fields:
        assert change.details == {"role_before": "MEMBER", "role_after": "ADMIN"}
    elif "is_active" not in fields:
        assert change.details == {"changed_fields": list(fields)}


@pytest.mark.parametrize("active", [True, False])
@pytest.mark.parametrize(
    ("version", "confirmation", "error"),
    [
        (H - 4, False, None),
        (H - 4, True, 422),
        (H - 3, False, 409),
        (H - 3, True, None),
        (H - 2, True, 409),
    ],
)
def test_issue(row, active, version, confirmation, error):
    row.update(is_active=active, auth_version=version, role="ADMIN")
    data: dict[str, object] = {"edit_token": str(row["edit_token"]), "temporary_password": "x" * 12}
    if confirmation:
        data["confirm_last_temporary"] = True
    body = (
        Reset.model_validate(data)
        if active
        else UserPatch.model_validate(dict(data, is_active=True))
    )
    if error:
        with pytest.raises(Denied) as err:
            plan(row, body, uuid4())
        assert err.value.status == error
    else:
        change = plan(row, body, uuid4())
        assert change and change.revoke
        assert change.values == ({} if active else {"is_active": True, "role": "MEMBER"})


def test_terminal_disable(row):
    row.update(auth_version=H - 1)
    with pytest.raises(Denied):
        plan(row, patch(row, is_active=False), uuid4())
    change = plan(row, patch(row, is_active=False, confirm_terminal=True), uuid4())
    assert change and change.details["entered_terminal"]


def test_admin_and_loan_guards(row):
    row.update(role="ADMIN")
    change = plan(row, patch(row, is_active=False), uuid4())
    assert change
    conn = Mock()
    conn.scalar.side_effect = [False, True, True]
    with pytest.raises(Denied) as err:
        check_admin_count(conn, row, change)
    assert err.value.code == "LAST_ADMIN"
    with pytest.raises(Denied) as err:
        persist(conn, row, change, None)
    assert err.value.code == "ACTIVE_LOANS"
    conn.execute.assert_not_called()


@pytest.mark.parametrize("field", ["display_name", "email"])
def test_update_predicates(row, field):
    conn = Mock()
    body = patch(row, **{field: "changed@example.com"})
    change = plan(row, body, uuid4())
    assert change
    conn.execute.return_value.mappings.return_value.one_or_none.return_value = row
    persist(conn, row, change, None)
    sql = [str(call.args[0].compile(dialect=dialect())) for call in conn.execute.call_args_list]
    assert "users.id =" in sql[0] and "users.edit_token =" in sql[0]
    assert "password_hash" not in sql[0]
    assert len(sql) == (2 if field == "email" else 1)
    if field == "email":
        assert "auth_version +" in sql[0] and "revoked_at IS NULL" in sql[1]


@pytest.fixture
def operation(row, monkeypatch):
    from unittest.mock import MagicMock

    from app.api import user_writes as api

    actor = dict(row, role="ADMIN", id=uuid4(), session_id=uuid4())
    request = Mock(query_params={})
    service = MagicMock()
    service.require.return_value = actor
    conn = MagicMock()
    service.engine.begin.return_value.__enter__.return_value = conn
    for name in ("check_origin", "cookie_token", "csrf_header"):
        monkeypatch.setattr(api, name, Mock())
    monkeypatch.setattr(api, "get_service", lambda _: service)
    saved = dict(row, display_name="Edited", edit_token=uuid4())
    conn.execute.return_value.mappings.return_value.one_or_none.side_effect = [row, row, saved]
    return request, service, conn, actor


@pytest.mark.parametrize("final_expiry", [True, False])
def test_audit_and_final_check(row, operation, final_expiry):
    from app.api.user_writes import write

    request, service, conn, actor = operation
    body = patch(row, display_name="Edited")
    conn.scalar.side_effect = sorted([row["id"], actor["id"]])
    if final_expiry:
        service.require.side_effect = [actor] * 5 + [Denied(401, "UNAUTHENTICATED")]
        with pytest.raises(Denied) as err:
            write(request, body, row["id"])
        assert err.value.status == 401
        assert service.engine.begin.return_value.__exit__.call_args.args[0] is Denied
    else:
        response = write(request, body, row["id"])
        assert response.edit_token != body.edit_token
        assert response.display_name == "Edited"
        assert service.engine.begin.return_value.__exit__.call_args.args[0] is None
    assert service.require.call_count == 6
    statements = [args.args[0] for args in conn.execute.call_args_list]
    assert len(statements) == 5
    assert "pg_advisory_xact_lock" in str(statements[1])
    assert statements[-1].table.name == "audit_logs"
    assert str(row["edit_token"]) in str(statements[-1].compile().params["details"])
    assert "Edited" not in str(statements[-1].compile().params["details"])


@pytest.mark.parametrize(
    "overrides", [{"role": "MEMBER"}, {"must_change_password": True}, {"is_active": False}]
)
def test_reject_before_subject_lookup(row, operation, overrides):
    from app.api.user_writes import write

    request, service, conn, actor = operation
    actor.update(overrides)
    with pytest.raises(Denied) as err:
        write(request, patch(row, display_name="Edited"), row["id"])
    assert err.value.status in (401, 403)
    conn.execute.assert_not_called()
    service.hash_temporary.assert_not_called()


def test_recheck_after_wait(row, operation):
    from app.api.user_writes import write

    request, service, conn, actor = operation
    service.require.side_effect = [actor, actor, dict(actor, session_id=uuid4())]
    with pytest.raises(Denied) as err:
        write(request, patch(row, display_name="Edited"), row["id"])
    assert err.value.status == 401
    assert conn.execute.call_count == 2
    conn.scalar.assert_not_called()


def test_create_scalar_projection(row):
    from app.api.user_changes import Change

    conn = Mock()
    conn.scalar.return_value = row["created_at"]
    conn.execute.return_value.mappings.return_value.one_or_none.return_value = row
    change = Change(
        "user.created",
        {k: row[k] for k in ("role", "display_name", "email")},
        {"role": row["role"]},
        False,
    )
    persist(conn, None, change, "fixture")
    conn.execute.assert_called_once()
    compiled = conn.execute.call_args.args[0].compile(dialect=dialect())
    assert "ON CONFLICT" in str(compiled)
    assert "password_hash" not in str(compiled).split("RETURNING")[1]
    assert compiled.params["must_change_password"] is True
    assert (compiled.params["temporary_expires_at"] - row["created_at"]).total_seconds() == 86400
    assert compiled.params["edit_token"].version == 4
    assert "auth_version" not in compiled.params


@pytest.mark.parametrize("forced", [True, False])
def test_profile_reserve(row, forced):
    row.update(must_change_password=forced, auth_version=H - (3 if forced else 2))
    body = patch(row, email="next@example.com")
    assert plan(row, body, uuid4())
    row["auth_version"] += 1
    with pytest.raises(Denied) as err:
        plan(row, body, uuid4())
    assert err.value.code == "AUTH_VERSION_LIMIT"
    change = plan(row, patch(row, display_name="Updated"), uuid4())
    assert change and not change.revoke


def test_no_promotion_during_temporary_state(row):
    row.update(must_change_password=True)
    with pytest.raises(Denied):
        plan(row, patch(row, role="ADMIN"), uuid4())


def test_profile_noop_skips_audit(row, operation):
    from app.api.user_writes import write

    request, service, conn, _ = operation
    response = write(request, patch(row, display_name=row["display_name"]), row["id"])
    assert response.edit_token == row["edit_token"]
    assert service.require.call_count == 6
    assert conn.execute.call_count == 3
    assert all(
        c.args[0].is_select or "pg_advisory_xact_lock" in str(c.args[0])
        for c in conn.execute.call_args_list
    )


def test_management_routes():
    from app.main import create_app

    routes = create_app().openapi()["paths"]
    root = "/api/v1/users"
    operations = {
        (method, route): spec["operationId"]
        for route, methods in routes.items()
        if route.startswith(root)
        for method, spec in methods.items()
    }
    assert operations == {
        ("get", root): "listUsers",
        ("post", root): "createUser",
        ("get", root + "/{id}"): "getUser",
        ("patch", root + "/{id}"): "updateUser",
        ("post", root + "/{id}/reset-password"): "resetUserPassword",
    }
    for method, path in operations:
        assert ("CsrfHeader" in routes[path][method]["security"][0]) == (method != "get")


def test_create_and_audit_are_separate_projections(row, operation, monkeypatch):
    from app.api import user_writes as api

    request, service, conn, _ = operation
    monkeypatch.setattr(api, "source", lambda _: b"fixture")
    service.hash_temporary.return_value = "synthetic"
    conn.scalar.side_effect = [row["id"], row["created_at"]]
    conn.execute.return_value.mappings.return_value.one_or_none.side_effect = [
        dict(row, must_change_password=True)
    ]
    body = UserCreate.model_validate(
        dict(
            email=row["email"],
            display_name=row["display_name"],
            role=row["role"],
            initial_password="x" * 12,
        )
    )
    response = api.write(request, body)
    service.hash_temporary.assert_called_once()
    assert response.must_change_password
    assert service.require.call_count == 5
    stmts = [call.args[0] for call in conn.execute.call_args_list]
    assert len(stmts) == 3
    assert stmts[-1].compile().params["details"] == {
        "role": row["role"],
        "edit_token_after": str(row["edit_token"]),
    }
    assert "synthetic" not in response.model_dump_json()


@pytest.mark.parametrize("change", [{"email": "another@example.com"}, {"display_name": "New"}])
def test_concurrent_edit_rejected_before_update(row, operation, change):
    from app.api.user_writes import write

    request, service, conn, _ = operation
    conn.execute.return_value.mappings.return_value.one_or_none.side_effect = [
        row,
        dict(row, edit_token=uuid4(), **change),
    ]
    with pytest.raises(Denied) as err:
        write(request, patch(row, **change), row["id"])
    assert err.value.code == "EDIT_TOKEN_CONFLICT"
    assert conn.execute.call_count == 3


@pytest.mark.parametrize("active", ["true", "false"])
def test_list_statement(row, monkeypatch, active):
    from contextlib import nullcontext

    from app.api import users as api

    request = Mock(query_params={})
    conn = Mock()
    paged = Mock(return_value=[dict(row, total=1)])
    monkeypatch.setattr(api, "validate_query", Mock())
    monkeypatch.setattr(api, "authorized_read", lambda *_: nullcontext((conn, None)))
    monkeypatch.setattr(api, "page_rows", paged)
    page = api.list_users(request, UserQuery(q="z%_/", is_active=active, role="MEMBER"))
    stmt = paged.call_args.args[1].compile(dialect=dialect())
    assert "IS " + active in str(stmt)
    assert str(stmt).count("ESCAPE") == 2
    assert "z/%/_//" in stmt.params.values()
    assert page.total == 1
    assert "edit_token" not in page.model_dump_json()


def test_token_rotation(row, monkeypatch):
    from app.api import user_changes as decisions

    current = row["edit_token"]
    replacement = uuid4()
    issue = Mock(side_effect=[current, replacement])
    monkeypatch.setattr(decisions, "uuid4", issue)
    assert decisions.next_token(current) == replacement
    issue.side_effect = None
    issue.return_value = current
    with pytest.raises(RuntimeError):
        decisions.next_token(current)
