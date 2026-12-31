"""Fixture-local evidence from Core/ORM cursor events and actual DBAPI returns."""

import re
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from itertools import count
from threading import RLock
from uuid import UUID, uuid4

from sqlalchemy import event

from app.persistence.assets import assets


def require(condition):
    if not condition:
        raise RuntimeError("Incomplete transaction evidence")


@dataclass
class Statement:
    kind: str
    ids: dict[str, str]
    rows: int | None = None
    cancelled: bool = False
    returned: dict = field(default_factory=dict)
    binding: tuple = ()


@dataclass
class Transaction:
    number: int
    physical: int
    pid: int
    result: str = "open"
    statements: list[Statement] = field(default_factory=list)
    pending: dict = field(default_factory=dict)
    saves: dict = field(default_factory=dict)
    starts: int = 0
    engine_path: list = field(default_factory=list)
    dialect_path: list = field(default_factory=list)
    issued: dict[str, str] = field(default_factory=dict)

    def verify(self, entry):
        require(self.engine_path == self.dialect_path)
        require(self.result != "committed" or len(self.engine_path) == self.starts)
        for i, item in enumerate(self.engine_path):
            require(
                item[:6]
                == (i, entry["run"], entry["operation"], self.number, self.physical, self.pid)
            )
        require(self.result != "committed" or not self.pending)

    def writes(self):
        return [s for s in self.statements if not s.cancelled and s.kind != "lock"]


# Independent expectation for AuthService._find_session. Never allow arithmetic
# generally or retain bind values in the transaction ledger.
_SESSION_READ = (
    "SELECT u.id, u.email, u.display_name, u.role, u.is_active, u.auth_version, u.password_hash, "
    "u.edit_token, u.must_change_password, u.temporary_expires_at, "
    "s.id AS session_id, s.expires_at "
    "FROM asset_registry.sessions s JOIN asset_registry.users u ON u.id=s.user_id "
    "WHERE s.token_digest=%(digest)s AND s.revoked_at IS NULL AND s.expires_at>clock_timestamp() "
    "AND u.is_active AND u.auth_version=s.auth_version "
    "AND u.auth_version BETWEEN 1 AND %(maximum)s - CASE WHEN u.must_change_password THEN 2 ELSE 1 END "
    "AND u.must_change_password=(u.temporary_expires_at IS NOT NULL) "
    "AND (NOT u.must_change_password OR u.temporary_expires_at>clock_timestamp())"
)


def permitted_read(sql):
    # Only the current fixed query families. No user-supplied SQL.
    lowered = sql.lower()
    if lowered.endswith(" for update of a, u"):
        lowered = lowered.removesuffix(" for update of a, u")
    if re.search(
        r"\b(into|with|insert|update(?!($| of u$))|delete|merge|call|copy|union|intersect|except|nextval|setval|set_config)\b",
        lowered,
    ):
        return False
    if lowered in {"select 1", "select pg_backend_pid()", "select clock_timestamp()"}:
        return True
    if not re.fullmatch(r"select [a-z0-9_%()., *:=<>'!\[\]]+", lowered):
        return False
    if re.search(
        r"(?<!%)\b(?!count\b|clock_timestamp\b|in\b|and\b|or\b|any\b|uuid\b)\w+ *\(", lowered
    ):
        return False
    return bool(
        re.search(
            r" from asset_registry\.(assets|loans|users|sessions|login_limits|audit_logs) ", lowered
        )
    )


def classify(sql, params, many):
    # Do not retain SQL, credentials, session values or arbitrary parameters.
    compact = " ".join(sql.split())
    if many or any(x in sql for x in (";", "--", "/*", "*/")):
        return Statement("unknown", {})
    if re.fullmatch(
        r"(?:SAVEPOINT|ROLLBACK TO SAVEPOINT|RELEASE SAVEPOINT) sa_savepoint_[0-9]+", compact, re.I
    ):
        return Statement(compact.split()[0].upper(), {"name": compact.split()[-1]})
    if not isinstance(params, dict):
        params = {}
    ids = {
        k: str(v)
        for k, v in params.items()
        if isinstance(v, UUID)
        and k
        in {
            "id",
            "id_1",
            "actor_id",
            "target_id",
            "request_id",
            "asset_id",
            "borrower_id",
            "checked_out_by",
            "returned_by",
        }
    }
    if compact.upper().startswith("SELECT "):
        if "u.must_change_password" in compact.lower():
            if (
                compact == _SESSION_READ
                and params.keys() == {"digest", "maximum"}
                and isinstance(params["digest"], bytes)
                and len(params["digest"]) == 32
                and type(params["maximum"]) is int
                and params["maximum"] == 2**63 - 1
            ):
                return None
            return Statement("unknown", {})
        if not permitted_read(compact):
            return Statement("unknown", {})
        if re.search(r"\bfor (?:no key update|share|key share)\b", compact, re.I):
            return Statement("unknown", {})
        if "for update" in compact.lower():
            shape = compact.lower()
            if (
                " join " in shape
                and "asset_registry.assets" in shape
                and not shape.endswith("for update of a, u")
            ):
                return Statement("unknown", {})
            table = "asset_registry.assets"
            projection = ", ".join(table + "." + col.name for col in assets.c)
            where = " where " + table + ".id = %(id_1)s::uuid for update"
            if shape == "select id from asset_registry.assets where id=%(id)s for update":
                return Statement("lock", {"id_1": ids["id"]} if "id" in ids else {})
            if "id_1" in ids and shape in {
                "select " + projection + " from " + table + where,
                "select " + table + ".status, " + table + ".version from " + table + where,
                "select asset_registry.assets.id from asset_registry.assets where asset_registry.assets.id = %(id_1)s::uuid for update",
            }:
                return Statement("lock", ids)
            if (
                shape
                == (
                    "select a.id from asset_registry.assets a join asset_registry.users u "
                    "on u.id = %(uid)s::uuid where a.id = %(id_1)s::uuid for update of a, u"
                )
                and isinstance(params.get("uid"), UUID)
                and "id_1" in ids
            ):
                return Statement("lock", ids)
            if not (
                shape.endswith("for update of u")
                and shape.startswith(
                    "select u.id from asset_registry.sessions s join asset_registry.users u "
                )
                or shape.startswith("select id from asset_registry.users where id = any(")
                or shape.startswith("select scope from asset_registry.login_limits ")
                or shape.startswith("select asset_registry.loans.")
            ):
                return Statement("unknown", {})
        return None
    compact = re.sub(
        r"^[a-zA-Z]+(?:\s+[iI][nN][tT][oO]|\s+[fF][rR][oO][mM])? ", lambda m: m[0].upper(), compact
    )
    if compact == "SET LOCAL lock_timeout = '750ms'":
        return None
    if compact.startswith(
        (
            "INSERT INTO asset_registry.login_limits ",
            "UPDATE asset_registry.login_limits ",
            "DELETE FROM asset_registry.login_limits ",
        )
    ):
        return Statement("reservation", {"scope": params.get("scope", "cleanup")})
    if compact == "UPDATE asset_registry.sessions SET revoked_at=clock_timestamp()":
        return Statement("session", {})
    for verb, prefix in (("insert", "INSERT INTO "), ("update", "UPDATE ")):
        for table in ("assets", "loans", "audit_logs", "users", "sessions"):
            if compact.startswith(prefix + "asset_registry." + table + " "):
                if table == "audit_logs":
                    ids["action"] = params.get("action", "")
                return Statement(verb + "." + table, ids)
    return Statement("unknown", {})


class Probe:
    def __init__(self):
        self.run = uuid4()
        self.active: ContextVar[dict | None] = ContextVar("operation", default=None)
        self.serial = count(1)
        self.lock = RLock()
        self.live: dict = {}
        self.engines: dict = {}
        self.requests: set = set()
        self.stack = ExitStack()
        self.closing = False
        self.closed = False
        self.failed = False

    @contextmanager
    def request(self, entry):
        with self.lock:
            require(not self.closed and not self.closing and self.active.get() is None)
            key = uuid4()
            entry.update(run=self.run, operation=key, transactions=[])
            self.requests.add(key)
        token = self.active.set(entry)
        try:
            yield
        finally:
            self.active.reset(token)
            with self.lock:
                self.requests.remove(key)
                if self.closing and not self.requests:
                    self.close(deferred=True)

    def begin(self, conn):
        entry = self.active.get()
        if entry is None:
            return
        raw = conn.connection.driver_connection
        with self.lock:
            require(
                not self.closed
                and entry["operation"] in self.requests
                and raw not in self.live
                and not raw.autocommit
            )
            tx = Transaction(next(self.serial), id(raw), raw.info.backend_pid)
            entry["transactions"].append(tx)
            self.live[raw] = (entry, tx)

    def invalidate(self, raw, record, error):
        pair = self.live.pop(raw, None)
        if pair:
            pair[1].result = "unknown"
            self.failed = True

    def current(self, conn):
        if conn.invalidated:
            self.failed = True
            raise RuntimeError("Invalidated connection")
        pair = self.live.get(conn.connection.driver_connection)
        if pair is None and self.active.get() is None:
            return None
        if pair is None or pair[0] is not self.active.get():
            self.failed = True
            raise RuntimeError("Unmatched transaction")
        return pair[1]

    def receipt(self, tx, cursor, sql, params, context, many, stream):
        op = self.active.get()
        if op is None:
            raise RuntimeError("No operation")
        stmt = classify(sql, params, many)
        if (
            stmt
            and stmt.kind in ("insert.assets", "update.assets")
            and cursor.rowcount == 1
            and "RETURNING" in sql.upper()
            and cursor.pgresult is not None
            and context.compiled is not None
            and context.compiled.returning
            and context.compiled.returning[0].name == "id"
        ):
            from tests.integration.write_receipt import returning

            stmt.returned = returning(cursor)
            stmt.binding = (
                self.run,
                op["operation"],
                tx.number,
                tx.physical,
                tx.pid,
                len(stream),
            )
        stream.append(
            (
                len(stream),
                self.run,
                op["operation"],
                tx.number,
                tx.physical,
                tx.pid,
                id(context),
                id(cursor),
                stmt,
                cursor.rowcount,
                cursor.statusmessage,
            )
        )
        return stmt

    def before(self, conn, cursor, sql, params, context, many):
        tx = self.current(conn)
        if tx:
            if id(context) in tx.pending:
                self.failed = True
                raise RuntimeError("Missing SQL result")
            tx.starts += 1
            tx.pending[id(context)] = (cursor, sql, params, many, "before")

    def execute(self, original):
        # Separate dialect dispatch. Missing both Engine events still leaves a mismatch.
        def run(cursor, sql, params, context=None):
            pair = self.live.get(cursor.connection)
            if pair is None:
                if self.active.get() is not None:
                    self.failed = True
                return original(cursor, sql, params, context)
            entry, tx = pair
            key = id(context)
            pending = tx.pending.get(key)
            valid = (
                entry is self.active.get()
                and pending is not None
                and pending[0] is cursor
                and pending[1] == sql
                and pending[2] is params
                and pending[3:] == (False, "before")
            )
            if not valid:
                self.failed = True
                tx.pending[key] = None
            else:
                tx.pending[key] = "executing"
            try:
                original(cursor, sql, params, context)
            except BaseException:
                tx.pending[key] = "execution_error"
                raise
            if valid:
                statement = self.receipt(tx, cursor, sql, params, context, False, tx.dialect_path)
                tx.pending[key] = (cursor, statement, cursor.rowcount)

        return run

    def unsupported(self, original):
        def run(*args, **kwargs):
            if self.active.get() is not None:
                self.failed = True
            return original(*args, **kwargs)

        return run

    def after(self, conn, cursor, sql, params, context, many):
        tx = self.current(conn)
        if not tx:
            return
        if id(context) not in tx.pending:
            self.failed = True
            raise RuntimeError("Missing SQL start")
        if tx.pending[id(context)] is None and self.failed:
            # Keep the actual DBAPI outcome observable even for a broken notification.
            # The poisoned probe already prevents resolution and cleanup.
            del tx.pending[id(context)]
            return
        s = self.receipt(tx, cursor, sql, params, context, many, tx.engine_path)
        if (
            tx.pending[id(context)] != (cursor, s, cursor.rowcount)
            or tx.engine_path[-1] != tx.dialect_path[-1]
        ):
            self.failed = True
            raise RuntimeError("SQL evidence mismatch")
        del tx.pending[id(context)]
        if not s:
            return
        from copy import deepcopy

        s = deepcopy(s)
        s.rows = cursor.rowcount
        if s.kind == "SAVEPOINT":
            tx.saves[s.ids["name"]] = (len(tx.statements), tx.issued.copy())
        elif s.kind in {"ROLLBACK", "RELEASE"}:
            start, issued = tx.saves.pop(s.ids["name"])
            if s.kind == "ROLLBACK":
                tx.issued = issued
                for prior in tx.statements[start:]:
                    prior.cancelled = True
        else:
            tx.statements.append(s)

    def commit(self, conn):
        self.ending(conn, "committing")

    def rollback(self, conn):
        if conn.invalidated:
            return
        self.ending(conn, "rolling_back")

    def ending(self, conn, state):
        tx = self.current(conn)
        if tx:
            require(tx.result == "open")
            tx.result = state

    def wrap(self, original, expected, result):
        def finish(proxy):
            raw = getattr(proxy, "driver_connection", None)
            pair = self.live.get(raw)
            if pair is None:
                # Includes pool reset outside an application transaction.
                return original(proxy)
            entry, tx = pair
            valid = entry is self.active.get() and tx.result == expected
            tx.result = "unknown"
            try:
                original(proxy)
                if valid and not (
                    result == "committed" and (tx.pending or tx.engine_path != tx.dialect_path)
                ):
                    tx.result = result
            finally:
                del self.live[raw]
                if tx.result == "unknown":
                    self.failed = True

        return finish

    @contextmanager
    def registration(self):
        try:
            with ExitStack() as undo:
                yield undo
        except BaseException:
            self.failed = True
            raise

    def require_idle(self):
        require(not (self.failed or self.engines or self.live or self.requests))

    def attach(self, engine):
        with self.lock:
            require(not self.closed)
            d = engine.dialect
            if d in self.engines:
                require(self.engines[d] == (engine, engine.pool))
                return
            require(not hasattr(d, "_ledger_owner"))
            with self.registration() as undo:
                d._ledger_owner = self
                undo.callback(delattr, d, "_ledger_owner")
                for method in ("do_execute", "do_executemany", "do_execute_no_params"):
                    old = getattr(d, method)
                    hook = self.execute(old) if method == "do_execute" else self.unsupported(old)
                    if method in vars(d):
                        undo.callback(setattr, d, method, vars(d)[method])
                    else:
                        undo.callback(delattr, d, method)
                    setattr(d, method, hook)
                    undo.callback(self.check_wrapper, d, method, hook)
                for name, state, result in (
                    ("do_commit", "committing", "committed"),
                    ("do_rollback", "rolling_back", "rolled_back"),
                ):
                    original = getattr(d, name)
                    wrapper = self.wrap(original, state, result)
                    if name in vars(d):
                        undo.callback(setattr, d, name, vars(d)[name])
                    else:
                        undo.callback(delattr, d, name)
                    setattr(d, name, wrapper)
                    undo.callback(self.check_wrapper, d, name, wrapper)
                for name, fn in (
                    ("begin", self.begin),
                    ("commit", self.commit),
                    ("rollback", self.rollback),
                    ("before_cursor_execute", self.before),
                    ("after_cursor_execute", self.after),
                ):
                    event.listen(engine, name, fn)
                    undo.callback(event.remove, engine, name, fn)
                invalidate = self.invalidate
                event.listen(engine.pool, "invalidate", invalidate)
                undo.callback(event.remove, engine.pool, "invalidate", invalidate)
                self.engines[d] = (engine, engine.pool)
                self.stack.callback(undo.pop_all().close)

    @staticmethod
    def check_wrapper(d, name, wrapper):
        require(getattr(d, name) is wrapper)

    def close(self, *, deferred=False):
        with self.lock:
            if self.requests:
                self.failed = True
                self.closing = True
                raise RuntimeError("Unfinished observation")
            if self.live:
                self.failed = True
                for _, tx in self.live.values():
                    tx.result = "unknown"
                self.live.clear()
            self.closed = True
            try:
                self.stack.close()
            except BaseException:
                self.failed = True
                raise
            finally:
                self.engines.clear()
            if not deferred:
                require(not self.failed)
