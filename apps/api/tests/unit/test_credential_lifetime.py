"""ADR-0022. Synthetic values and an in-memory connection double only."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, Mock, patch
from uuid import UUID

import pytest

from app.auth import service

H = 9223372036854775807
LIMIT = datetime(2030, 1, 3, tzinfo=UTC)
EARLY = LIMIT - timedelta(seconds=1)


def subject(version=1, *, forced=False, expiry=None):
    return dict(
        id=UUID(int=1),
        session_id=UUID(int=2),
        edit_token=UUID(int=3),
        role="ADMIN",
        is_active=True,
        auth_version=version,
        must_change_password=forced,
        temporary_expires_at=expiry,
        expires_at=LIMIT,
        password_hash="synthetic",
    )


@pytest.mark.parametrize(
    ("version", "forced", "valid"),
    [
        (0, False, False),
        (1, False, True),
        (H - 2, True, True),
        (H - 1, True, False),
        (H - 1, False, True),
        (H, False, False),
        (H + 1, False, False),
    ],
)
def test_reservations(version, forced, valid):
    row = subject(version, forced=forced, expiry=EARLY if forced else None)
    if valid:
        assert service.credential_deadline(row, LIMIT) == (EARLY if forced else LIMIT)
    else:
        with pytest.raises(service.Denied) as err:
            service.credential_deadline(row, LIMIT)
        assert err.value.status == 401


@pytest.mark.parametrize("forced,temporary", [(True, None), (False, EARLY)])
def test_inconsistent_state(forced, temporary):
    with pytest.raises(service.Denied):
        service.credential_deadline(subject(forced=forced, expiry=temporary), LIMIT)


@pytest.mark.parametrize("role", ["MEMBER", "ADMIN"])
def test_restricted_business_scope(role):
    row = subject(forced=True, expiry=LIMIT)
    row["role"] = role
    with pytest.raises(service.Denied) as err:
        service.business_actor(row)
    assert err.value.status == 403
    assert (
        service.business_actor(
            dict(row, must_change_password=False, temporary_expires_at=None)
        ).user_id
        == row["id"]
    )


def change_context(row):
    connection = Mock()
    connection.execute.return_value.rowcount = 1
    transaction = MagicMock()
    transaction.__enter__.return_value = connection
    auth = Mock(spec=service.AuthService)
    auth.engine = Mock()
    auth.hashes = Mock()
    auth.engine.begin.return_value = transaction
    auth.require.return_value = row
    auth.hashes.run.return_value = ("computed", None)
    return auth, connection, transaction


def change(auth):
    service.AuthService.change_password(
        auth, None, None, "previous", "replacement", b"fixture", UUID(int=6)
    )


@pytest.mark.parametrize("temporary", [None, EARLY, LIMIT, LIMIT + timedelta(seconds=1)])
@pytest.mark.parametrize("expired_at", ["before", "last", "neither"])
def test_deadline_order(temporary, expired_at):
    row = subject(H - 2, forced=temporary is not None, expiry=temporary)
    auth, c, tx = change_context(row)
    c.scalar.side_effect = [expired_at != "before", expired_at != "last"]
    with patch.object(service, "uuid4", side_effect=[row["edit_token"], UUID(int=4), UUID(int=5)]):
        if expired_at == "neither":
            change(auth)
            assert tx.__exit__.call_args.args[0] is None
        else:
            with pytest.raises(service.Denied) as denied:
                change(auth)
            assert denied.value.status == 401
            assert tx.__exit__.call_args.args[0] is service.Denied
    assert auth.require.call_count == 2
    checks = [call for call in c.method_calls if call[0] == "scalar"]
    assert len(checks) == (1 if expired_at == "before" else 2)
    for check in checks:
        assert str(check.args[0]) == "SELECT clock_timestamp() < :deadline"
        assert check.args[1]["deadline"] == (EARLY if temporary == EARLY else LIMIT)
    if expired_at == "before":
        c.execute.assert_not_called()
        return
    assert [call[0] for call in c.method_calls] == [
        "scalar",
        "execute",
        "execute",
        "execute",
        "execute",
        "scalar",
    ]
    update, version, revoke, audit = c.execute.call_args_list
    assert update.args[1]["edit"] == UUID(int=4)
    assert "must_change_password=false" in str(update.args[0])
    assert "temporary_expires_at=NULL" in str(update.args[0])
    assert version.args[1]["maximum"] == H
    assert revoke.args[1] == dict(id=row["id"])
    assert "revoked_at IS NULL" in str(revoke.args[0])
    assert audit.args[0].compile().params["details"] == dict(
        edit_token_before=str(row["edit_token"]), edit_token_after=str(UUID(int=4))
    )


def test_last_reserved_version():
    auth, c, _ = change_context(subject(H - 1))
    with pytest.raises(service.Denied) as err:
        change(auth)
    assert (err.value.status, err.value.code) == (409, "AUTH_VERSION_LIMIT")
    c.execute.assert_not_called()


@pytest.mark.parametrize("affected", [0, 2, -1, None])
def test_unexpected_password_update_count_aborts_transaction(affected):
    auth, c, tx = change_context(subject(H - 2, forced=True, expiry=EARLY))
    c.scalar.return_value = True
    c.execute.side_effect = [Mock(rowcount=affected)]
    with pytest.raises(RuntimeError, match="Unexpected credential update count") as err:
        change(auth)
    assert tx.__exit__.call_args.args[:2] == (RuntimeError, err.value)
    c.execute.assert_called_once()
    assert "password_hash=:hash" in str(c.execute.call_args.args[0])
    c.scalar.assert_called_once()


def test_failed_increment_stops_before_sessions():
    c = Mock()
    c.execute.return_value.rowcount = 0
    with pytest.raises(service.Denied) as err:
        service.invalidate_sessions(c, UUID(int=1))
    assert err.value.status == 409
    assert c.execute.call_count == 1


@pytest.mark.parametrize(
    "version,seconds,accepted",
    [
        (H - 2, -1, False),
        (H - 2, 0, False),
        (H - 2, 1, True),
        (H - 2, 86400, True),
        (H - 1, 1, False),
        (H - 1, None, True),
        (H, None, False),
    ],
)
def test_login_under_lock(version, seconds, accepted):
    temporary = LIMIT + timedelta(seconds=seconds) if seconds is not None else None
    row = subject(version, forced=temporary is not None, expiry=temporary)
    auth, c, tx = change_context(row)
    auth.config = Mock(audit_key=bytes(32))
    auth.engine.connect.return_value = tx
    auth._find_session.return_value = None
    auth.hashes.run.return_value = True
    # The second lookup, not the unlocked copy, determines the deadline.
    c.execute.return_value.mappings.return_value.one_or_none.side_effect = [subject(version), row]
    c.scalar.return_value = True

    def login():
        return service.AuthService.login(
            auth, "sample@example.com", "fixture", b"fixture", UUID(int=7), None
        )

    with patch.object(service, "now", return_value=LIMIT):
        if accepted:
            _, expiry, _ = login()
            assert expiry == min(
                LIMIT + timedelta(hours=12), temporary or LIMIT + timedelta(hours=12)
            )
            assert c.execute.call_args_list[2].args[1]["expiry"] == expiry
        else:
            with pytest.raises(service.Denied) as denied:
                login()
            assert denied.value.code == "INVALID_CREDENTIALS"
            assert all(
                "INSERT INTO asset_registry.sessions" not in str(call.args[0])
                for call in c.execute.call_args_list
            )
