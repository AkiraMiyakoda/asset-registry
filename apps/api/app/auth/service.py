import logging
import math
import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from pwdlib.exceptions import UnknownHashError
from sqlalchemy import Connection, Engine, func, insert, text

from app.auth.authorization import (
    Permission,
    Principal,
    Scope,
    authorize,
    principal_from,
    scope_for,
)
from app.auth.errors import Denied as Denied
from app.auth.security import HASH, AuthSettings, HashSlots, digest, keyed
from app.auth.tables import audit_logs

GLOBAL_KEY = bytes(32)
MAX_LIMIT_ROWS = 20_000


TERMINAL_VERSION = 2**63 - 1


def credential_deadline(user, absolute: datetime) -> datetime:
    """The caller supplies the absolute deadline of the issuing session."""
    forced = user["must_change_password"]
    temporary = user["temporary_expires_at"]
    ceiling = TERMINAL_VERSION - (2 if forced else 1)
    if not 0 < user["auth_version"] <= ceiling or forced != (temporary is not None):
        raise Denied(401, "UNAUTHENTICATED")
    return min(absolute, temporary) if forced else absolute


def business_actor(row) -> Principal:
    actor = principal_from(row)
    if row["must_change_password"]:
        raise Denied(403, "PASSWORD_CHANGE_REQUIRED")
    return actor


def check_deadline(conn: Connection, deadline: datetime, *, code: str = "UNAUTHENTICATED") -> None:
    if (
        conn.scalar(text("SELECT clock_timestamp() < :deadline"), {"deadline": deadline})
        is not True
    ):
        raise Denied(401, code)


def invalidate_sessions(conn: Connection, user_id: UUID) -> None:
    """Ordinary changes reserve the terminal version and, if needed, self-service."""
    result = conn.execute(
        text("""
        UPDATE asset_registry.users SET auth_version=auth_version+1,
        updated_at=clock_timestamp() WHERE id=:id AND auth_version > 0
        AND auth_version <= :maximum - CASE WHEN must_change_password THEN 3 ELSE 2 END
    """),
        {"id": user_id, "maximum": TERMINAL_VERSION},
    )
    if result.rowcount != 1:
        raise Denied(409, "AUTH_VERSION_LIMIT")
    conn.execute(
        text("""
        UPDATE asset_registry.sessions SET revoked_at=clock_timestamp()
        WHERE user_id=:id AND revoked_at IS NULL
    """),
        {"id": user_id},
    )


def now(connection: Connection):
    return connection.scalar(text("SELECT clock_timestamp()"))


def audit(
    connection: Connection, action: str, request_id: UUID, actor=None, target=None, details=None
):
    # inline() disables implicit RETURNING for the INSERT-only role.
    connection.execute(
        insert(audit_logs)
        .inline()
        .values(
            id=uuid4(),
            actor_id=actor,
            action="auth." + action,
            target_type="user" if target is not None else "unknown",
            target_id=target,
            details=details or {},
            request_id=request_id,
            occurred_at=func.clock_timestamp(),
        )
    )


class AuthService:
    def __init__(self, engine: Engine, config: AuthSettings):
        self.engine = engine
        self.config = config
        self.hashes = HashSlots()

    def _verify(self, password: str, encoded: str) -> bool:
        try:
            return HASH.verify(password, encoded)
        except ValueError, UnknownHashError:
            logging.getLogger(__name__).error("Invalid stored credential encoding")
            HASH.verify(password, self.hashes.dummy)
            return False

    def hash_temporary(
        self, actor_id: UUID, peer: bytes, request_id: UUID, raw: str, previous: str | None
    ) -> str:
        """Reserve independently, then compare and hash in one slot outside the transaction."""
        self._reserve("management", actor_id.bytes, peer, request_id)

        def compute() -> str:
            if previous is not None and self._verify(raw, previous):
                raise Denied(409, "CONFLICT")
            return HASH.hash(raw)

        return self.hashes.run(compute)

    def _reserve(self, operation: str, account: bytes, peer: bytes, request_id: UUID) -> None:
        fields = [
            ("global", GLOBAL_KEY, 300, 60),
            (
                operation + "_source",
                keyed(self.config.limit_key, operation + "_source", peer),
                100 if operation == "login" else 60,
                300,
            ),
            (
                operation + "_account",
                keyed(self.config.limit_key, operation + "_account", account),
                10 if operation == "login" else 5,
                900,
            ),
        ]
        retry = 0
        with self.engine.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '750ms'"))
            # This pre-existing row serializes new-key admission and all window reservations.
            conn.execute(
                text(
                    "SELECT scope FROM asset_registry.login_limits WHERE scope='global' AND subject_key=:key FOR UPDATE"
                ),
                {"key": GLOBAL_KEY},
            ).one()
            timestamp = now(conn)
            read_window = text("""
                SELECT attempts, expires_at FROM asset_registry.login_limits
                WHERE scope=:scope AND subject_key=:key
            """)
            windows = [
                conn.execute(read_window, {"scope": scope, "key": key}).one_or_none()
                for scope, key, _, _ in fields
            ]
            blocked_until = max(
                (
                    row.expires_at
                    for row, (_, _, maximum, _) in zip(windows, fields, strict=True)
                    if row is not None and row.expires_at > timestamp and row.attempts >= maximum
                ),
                default=None,
            )
            for scope, key, maximum, lifetime in fields:
                params = {"scope": scope, "key": key}
                # Earlier reservations may have reclaimed this expired row.
                row = conn.execute(read_window, params).one_or_none()
                if row is None:
                    # Bounded reclamation before rejecting new keys. The global row stays fixed.
                    conn.execute(
                        text("""
                        DELETE FROM asset_registry.login_limits WHERE (scope, subject_key) IN (
                          SELECT scope, subject_key FROM asset_registry.login_limits
                          WHERE scope <> 'global' AND expires_at <= :now
                          ORDER BY expires_at LIMIT 500)
                    """),
                        {"now": timestamp},
                    )
                    count = conn.scalar(
                        text(
                            "SELECT count(*) FROM asset_registry.login_limits WHERE scope <> 'global'"
                        )
                    )
                    assert count is not None
                    if count >= MAX_LIMIT_ROWS:
                        retry = 1
                        break
                if row is not None and row.expires_at > timestamp:
                    if row.attempts >= maximum:
                        retry = max(1, math.ceil((row.expires_at - timestamp).total_seconds()))
                        if row.attempts == maximum:
                            conn.execute(
                                text("""
                                UPDATE asset_registry.login_limits SET attempts=attempts+1
                                WHERE scope=:scope AND subject_key=:key
                            """),
                                params,
                            )
                            if operation == "login":
                                audit(conn, "login_limited", request_id)
                        break
                    conn.execute(
                        text("""
                        UPDATE asset_registry.login_limits SET attempts=attempts+1
                        WHERE scope=:scope AND subject_key=:key
                    """),
                        params,
                    )
                else:
                    conn.execute(
                        text("""
                        INSERT INTO asset_registry.login_limits VALUES (:scope,:key,:now,1,:expiry)
                        ON CONFLICT (scope,subject_key) DO UPDATE
                        SET window_start=excluded.window_start, attempts=1, expires_at=excluded.expires_at
                    """),
                        {
                            **params,
                            "now": timestamp,
                            "expiry": timestamp + timedelta(seconds=lifetime),
                        },
                    )
            if blocked_until is not None:
                retry = max(retry, math.ceil((blocked_until - timestamp).total_seconds()))
        if retry:
            raise Denied(429, "RATE_LIMITED", retry=retry)

    def _find_session(self, conn: Connection, token: str | None, *, lock=False, shared=False):
        if token is None:
            return None
        # Lock the user first. Validate again after waiting for an earlier mutation.
        params = {"digest": digest(token)}
        if lock or shared:
            mode = "UPDATE" if lock else "SHARE"
            conn.execute(
                text(f"""
                SELECT u.id FROM asset_registry.sessions s JOIN asset_registry.users u ON u.id=s.user_id
                WHERE s.token_digest=:digest FOR {mode} OF u
            """),
                params,
            ).one_or_none()
        return (
            conn.execute(
                text("""
            SELECT u.id, u.email, u.display_name, u.role, u.is_active, u.auth_version, u.password_hash,
                   u.edit_token, u.must_change_password, u.temporary_expires_at,
                   s.id AS session_id, s.expires_at
            FROM asset_registry.sessions s JOIN asset_registry.users u ON u.id=s.user_id
            WHERE s.token_digest=:digest AND s.revoked_at IS NULL AND s.expires_at>clock_timestamp()
              AND u.is_active AND u.auth_version=s.auth_version
              AND u.auth_version BETWEEN 1 AND :maximum - CASE WHEN u.must_change_password THEN 2 ELSE 1 END
              AND u.must_change_password=(u.temporary_expires_at IS NOT NULL)
              AND (NOT u.must_change_password OR u.temporary_expires_at>clock_timestamp())
        """),
                {**params, "maximum": TERMINAL_VERSION},
            )
            .mappings()
            .one_or_none()
        )

    def require(
        self,
        conn: Connection,
        token: str | None,
        csrf: str | None = None,
        *,
        write=False,
        verify_csrf=False,
    ):
        user = self._find_session(conn, token, lock=write)
        if user is None:
            raise Denied(401, "UNAUTHENTICATED")
        if write or verify_csrf:
            import hmac

            expected = self.config.csrf(user["session_id"].bytes)
            if csrf is None or not csrf.isascii() or not hmac.compare_digest(expected, csrf):
                raise Denied(403, "CSRF_INVALID")
        return user

    @contextmanager
    def authorized_read(
        self, token: str | None, permission: Permission
    ) -> Iterator[tuple[Connection, Principal]]:
        """Materialize the response under a shared user lock, then check expiry before release."""
        with self.engine.begin() as conn:
            row = self._find_session(conn, token, shared=True)
            actor = business_actor(row)
            if scope_for(actor, permission) is Scope.DENY:
                raise Denied(403, "FORBIDDEN")
            yield conn, actor
            current = self.require(conn, token)
            if business_actor(current) != actor or current["session_id"] != row["session_id"]:
                raise Denied(401, "UNAUTHENTICATED")

    @contextmanager
    def authorized_write(
        self,
        token: str | None,
        csrf: str | None,
        permission: Permission,
        *,
        owner_under_lock: Callable[[Connection], UUID] | None = None,
    ) -> Iterator[tuple[Connection, Principal]]:
        """Authenticate, authorize and mutate in one single-user transaction."""
        with self.engine.begin() as conn:
            _, actor = self._write_actor(conn, token, csrf, permission)
            owner = None
            if owner_under_lock is not None:
                owner = owner_under_lock(conn)
                # Time can pass while the target row is locked.
                actor = business_actor(self.require(conn, token, csrf, write=True))
            authorize(actor, permission, owner_id=owner)
            yield conn, actor

    def _write_actor(
        self, conn: Connection, token: str | None, csrf: str | None, permission: Permission
    ):
        row = self.require(conn, token, csrf, write=True)
        actor = business_actor(row)
        if scope_for(actor, permission) is Scope.DENY:
            raise Denied(403, "FORBIDDEN")
        return row, actor

    @contextmanager
    def state_transaction(
        self, token: str | None, csrf: str | None, permission: Permission
    ) -> Iterator[tuple[Connection, Principal, Callable[[], None]]]:
        """No actor-only lock. The state service must lock the entire participant set."""
        if permission not in {
            Permission.CHECKOUT,
            Permission.RETURN,
            Permission.MAINTENANCE_START,
            Permission.MAINTENANCE_END,
            Permission.RETIRE,
        }:
            raise Denied(403, "FORBIDDEN")
        with self.engine.begin() as conn:

            def identify():
                row = self.require(conn, token, csrf, verify_csrf=True)
                actor = business_actor(row)
                if scope_for(actor, permission) is Scope.DENY:
                    raise Denied(403, "FORBIDDEN")
                return row["session_id"], row["auth_version"], actor

            initial = identify()
            active = True

            def recheck() -> None:
                if not active:
                    raise RuntimeError("Write scope ended")
                if identify() != initial:
                    raise Denied(401, "UNAUTHENTICATED")

            try:
                yield conn, initial[2], recheck
                recheck()
            finally:
                active = False

    @contextmanager
    def authorized_asset_write(
        self, token: str | None, csrf: str | None, permission: Permission
    ) -> Iterator[tuple[Connection, Principal, Callable[[], None]]]:
        if permission not in (Permission.ASSET_CREATE, Permission.ASSET_EDIT):
            raise Denied(403, "FORBIDDEN")
        with self.engine.begin() as conn:
            initial, actor = self._write_actor(conn, token, csrf, permission)
            authorize(actor, permission)
            identity = (initial["session_id"], initial["auth_version"], actor)
            active = True

            def recheck() -> None:
                if not active:
                    raise RuntimeError("Write scope ended")
                row, current = self._write_actor(conn, token, csrf, permission)
                if (row["session_id"], row["auth_version"], current) != identity:
                    raise Denied(401, "UNAUTHENTICATED")
                authorize(current, permission)

            try:
                yield conn, actor, recheck
                recheck()
            finally:
                active = False

    def login(self, email: str, password: str, peer: bytes, request_id: UUID, token: str | None):
        with self.engine.connect() as conn:
            if self._find_session(conn, token) is not None:
                raise Denied(409, "ALREADY_AUTHENTICATED")
        self._reserve("login", email.encode(), peer, request_id)
        with self.engine.connect() as conn:
            snapshot = (
                conn.execute(
                    text("SELECT * FROM asset_registry.users WHERE email=:email"), {"email": email}
                )
                .mappings()
                .one_or_none()
            )
        match = self.hashes.run(
            self._verify, password, snapshot["password_hash"] if snapshot else self.hashes.dummy
        )
        result = None
        with self.engine.begin() as conn:
            current = (
                conn.execute(
                    text("""
                SELECT * FROM asset_registry.users WHERE email=:email FOR UPDATE
            """),
                    {"email": email},
                )
                .mappings()
                .one_or_none()
                if snapshot is not None
                else None
            )
            started = now(conn)
            expires = started + timedelta(hours=12)
            if current:
                try:
                    expires = credential_deadline(current, expires)
                except Denied:
                    match = False
            if (
                started < expires
                and match
                and current
                and snapshot
                and current["is_active"]
                and all(
                    current[field] == snapshot[field]
                    for field in ("id", "auth_version", "password_hash")
                )
            ):
                secret = secrets.token_urlsafe(32)
                session_id = uuid4()
                conn.execute(
                    text("""
                    INSERT INTO asset_registry.sessions
                    (id,user_id,token_digest,auth_version,created_at,expires_at)
                    VALUES (:id,:user,:digest,:version,:started,:expiry)
                """),
                    {
                        "id": session_id,
                        "user": current["id"],
                        "digest": digest(secret),
                        "version": current["auth_version"],
                        "started": started,
                        "expiry": expires,
                    },
                )
                audit(conn, "login_succeeded", request_id, current["id"], current["id"])
                if current["must_change_password"]:
                    check_deadline(conn, expires, code="INVALID_CREDENTIALS")
                result = (dict(current, session_id=session_id), expires, secret)
            else:
                audit(
                    conn,
                    "login_failed",
                    request_id,
                    details={
                        "subject": keyed(
                            self.config.audit_key, "login_account", email.encode()
                        ).hex(),
                        "peer": keyed(self.config.audit_key, "login_source", peer).hex(),
                    },
                )
        if result is None:
            raise Denied(401, "INVALID_CREDENTIALS")
        return result

    def logout(self, token: str | None, csrf: str | None, request_id: UUID):
        with self.engine.begin() as conn:
            user = self.require(conn, token, csrf, write=True)
            conn.execute(
                text(
                    "UPDATE asset_registry.sessions SET revoked_at=clock_timestamp() WHERE id=:id"
                ),
                {"id": user["session_id"]},
            )
            audit(conn, "logout", request_id, user["id"], user["id"])

    def change_password(
        self,
        token: str | None,
        csrf: str | None,
        current: str,
        new: str,
        peer: bytes,
        request_id: UUID,
    ) -> None:
        with self.engine.begin() as conn:
            snapshot = self.require(conn, token, csrf, write=True)
        self._reserve("change", snapshot["id"].bytes, peer, request_id)

        def compute():
            if not self._verify(current, snapshot["password_hash"]):
                return None, "CURRENT_PASSWORD_INVALID"
            if current == new:
                return None, "PASSWORD_UNCHANGED"
            return HASH.hash(new), None

        new_hash, error = self.hashes.run(compute)
        with self.engine.begin() as conn:
            user = self.require(conn, token, csrf, write=True)
            if any(
                user[field] != snapshot[field]
                for field in ("id", "auth_version", "password_hash", "session_id")
            ):
                raise Denied(401, "UNAUTHENTICATED")
            actor = principal_from(user)
            authorize(actor, Permission.PASSWORD_CHANGE, owner_id=user["id"])
            if error:
                audit(conn, "password_change_failed", request_id, user["id"], user["id"])
            else:
                deadline = credential_deadline(user, user["expires_at"])
                if user["auth_version"] > TERMINAL_VERSION - 2:
                    raise Denied(409, "AUTH_VERSION_LIMIT")
                previous = user["edit_token"]
                replacement = uuid4()
                while replacement == previous:
                    replacement = uuid4()
                check_deadline(conn, deadline)
                updated = conn.execute(
                    text("""
                    UPDATE asset_registry.users SET password_hash=:hash, edit_token=:edit,
                        must_change_password=false, temporary_expires_at=NULL WHERE id=:id
                """),
                    {"hash": new_hash, "edit": replacement, "id": user["id"]},
                )
                if updated.rowcount != 1:
                    raise RuntimeError("Unexpected credential update count")
                invalidate_sessions(conn, actor.user_id)
                audit(
                    conn,
                    "password_changed",
                    request_id,
                    user["id"],
                    user["id"],
                    {"edit_token_before": str(previous), "edit_token_after": str(replacement)},
                )
                # The session is now deliberately revoked. Last statement before commit.
                check_deadline(conn, deadline)
        if error:
            raise Denied(422, error)
