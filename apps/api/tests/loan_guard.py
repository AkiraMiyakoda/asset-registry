"""Fail closed under the disposable database's exclusive fixture lock."""

from collections import Counter

from sqlalchemy import text

from app.auth.service import GLOBAL_KEY

TABLES = ("assets", "audit_logs", "login_limits", "loans", "sessions", "users")


def lock_stores(conn):
    names = ", ".join("asset_registry." + name for name in TABLES)
    conn.execute(text(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE"))


def identity(conn):
    rows = conn.execute(
        text("""SELECT relname,oid,relowner FROM pg_class
        WHERE relnamespace='asset_registry'::regnamespace AND relname=ANY(:tables)
        AND relowner=current_user::regrole AND relkind='r' ORDER BY relname"""),
        {"tables": list(TABLES)},
    ).all()
    if sorted(r.relname for r in rows) != sorted(TABLES):
        raise RuntimeError("Store identity lost")
    return [list(r) for r in rows]


def verify_global_limit(conn):
    keys = conn.scalars(
        text("SELECT subject_key FROM asset_registry.login_limits WHERE scope='global'")
    ).all()
    if keys != [GLOBAL_KEY]:
        raise RuntimeError("Unexpected global limit")


def verify_loans(conn, expected, users, assets):
    rows = conn.execute(
        text("""SELECT id::text,asset_id::text,borrower_id::text,
        checked_out_by::text,returned_by::text,returned_at IS NULL FROM asset_registry.loans""")
    ).all()
    events = Counter(
        conn.execute(
            text("""SELECT details->>'loan_id',action,target_id::text,
        actor_id::text,request_id::text FROM asset_registry.audit_logs
        WHERE action IN ('asset.checked_out','asset.returned')""")
        )
        .tuples()
        .all()
    )
    wanted: Counter[tuple] = Counter()
    active = set()
    if not isinstance(expected, dict) or len(rows) != len(expected):
        raise RuntimeError("Unexpected loan count")
    for key, asset, borrower, actor, returned, opened in rows:
        item = expected.get(key)
        if (
            not isinstance(item, dict)
            or set(item)
            != {"asset", "borrower", "actor", "returned", "return_request", "checkout_request"}
            or asset not in assets
            or borrower not in users
            or actor not in users
            or (returned is not None and returned not in users)
            or (asset, borrower, actor, returned)
            != tuple(item[k] for k in ("asset", "borrower", "actor", "returned"))
            or opened != (returned is None)
            or opened != (item["return_request"] is None)
        ):
            raise RuntimeError("Unexpected loan owner")
        wanted[key, "asset.checked_out", asset, actor, item["checkout_request"]] += 1
        if opened:
            active.add(asset)
        else:
            wanted[key, "asset.returned", asset, returned, item["return_request"]] += 1
    if events != wanted or active != set(
        conn.scalars(text("SELECT id::text FROM asset_registry.assets WHERE status='ON_LOAN'"))
    ):
        raise RuntimeError("Unexpected loan audit or status")
