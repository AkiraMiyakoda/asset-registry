from typing import Any
from uuid import uuid4

import pytest

from app.auth import authorization as policy
from app.auth.authorization import Permission as P
from app.auth.authorization import (
    Principal,
    Role,
    Scope,
    authorize,
    history_owner,
    principal_from,
    scope_for,
)
from app.auth.errors import Denied

PUBLIC_TO_MEMBERS = {P.DASHBOARD, P.ASSET_LIST, P.ASSET_DETAIL}
PERSONAL = {P.CHECKOUT, P.RETURN, P.HISTORY, P.HISTORY_DETAIL}
MANAGEMENT = {
    P.ASSET_CREATE,
    P.ASSET_EDIT,
    P.MAINTENANCE_START,
    P.MAINTENANCE_END,
    P.RETIRE,
    P.USER_LIST,
    P.USER_DETAIL,
    P.USER_CREATE,
    P.USER_EDIT,
    P.USER_DISABLE,
    P.PASSWORD_RESET,
    P.AUDIT_READ,
    P.CSV_IMPORT,
    P.CSV_EXPORT,
}


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("permission", list(P))
def test_matrix(role, permission):
    assert (
        set(P)
        == set(policy.MATRIX)
        == PUBLIC_TO_MEMBERS | PERSONAL | MANAGEMENT | {P.PASSWORD_CHANGE}
    )
    actor = Principal(uuid4(), role)
    expected = Scope.ALL
    if permission is P.PASSWORD_CHANGE or (role is Role.MEMBER and permission in PERSONAL):
        expected = Scope.OWN
    elif role is Role.MEMBER and permission in MANAGEMENT:
        expected = Scope.DENY
    assert scope_for(actor, permission) is expected
    for owner in (None, actor.user_id, uuid4()):
        if expected is Scope.ALL or (expected is Scope.OWN and owner == actor.user_id):
            authorize(actor, permission, owner_id=owner)
        else:
            with pytest.raises(Denied) as caught:
                authorize(actor, permission, owner_id=owner)
            assert caught.value.status == (404 if permission is P.HISTORY_DETAIL else 403)


@pytest.mark.parametrize(
    "row",
    [
        None,
        {},
        {"id": "invalid", "is_active": True},
        {"id": uuid4(), "is_active": False},
        {"id": uuid4(), "is_active": True, "role": "ROOT"},
    ],
)
def test_invalid_identity(row):
    with pytest.raises(Denied):
        principal_from(row)


def test_invalid_inputs():
    invalid: Any = "ADMIN"
    actor = Principal(uuid4(), Role.ADMIN)
    bad: Any
    for bad in (None, invalid, Principal(invalid, Role.ADMIN), Principal(uuid4(), invalid)):
        with pytest.raises(Denied):
            authorize(bad, P.DASHBOARD)
        with pytest.raises(Denied):
            history_owner(bad)
    with pytest.raises(Denied):
        authorize(actor, invalid)
    assert history_owner(actor) is None
    assert history_owner(Principal(actor.user_id, Role.MEMBER)) == actor.user_id


def test_policy_error_cannot_grant_access(monkeypatch):
    def broken(*args):
        raise RuntimeError("policy failure")

    monkeypatch.setattr(policy, "scope_for", broken)
    with pytest.raises(RuntimeError, match="policy failure"):
        authorize(Principal(uuid4(), Role.ADMIN), P.ASSET_CREATE)
