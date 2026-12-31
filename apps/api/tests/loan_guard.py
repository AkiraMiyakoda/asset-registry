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


# Independent of the product transition and audit tables.
EDGES = {
    "asset.checked_out": ({"AVAILABLE"}, "ON_LOAN"),
    "asset.returned": ({"ON_LOAN"}, "AVAILABLE"),
    "asset.maintenance_started": ({"AVAILABLE"}, "MAINTENANCE"),
    "asset.maintenance_ended": ({"MAINTENANCE"}, "AVAILABLE"),
    "asset.retired": ({"AVAILABLE", "MAINTENANCE"}, "RETIRED"),
}


def verify_operations(conn, operations, assets, users, loans, issued=None):
    """Only confirmed responses may explain rows. Compare JSON types and multiplicity."""
    import json

    def require(ok):
        if not ok:
            raise RuntimeError("Asset fixture ownership lost")

    def canonical(value):
        return json.dumps(value, sort_keys=True, allow_nan=False)

    require(isinstance(operations, list) and isinstance(loans, dict))
    require(not set(assets).intersection(loans))
    expected: Counter[tuple] = Counter()
    created: Counter[str] = Counter()
    requests = set()
    audits = set()
    for entry in operations:
        require(isinstance(entry, dict))
        outcome = entry.get("outcome")
        if outcome in ("rejected", "rolled_back", "unchanged"):
            continue
        require(outcome == "confirmed")
        action = entry["action"]
        asset = entry["asset"]
        actor = entry["actor"]
        request = entry["request"]
        details = entry["details"]
        require(asset in assets and actor in users and request and request not in requests)
        requests.add(request)
        if action == "asset.created":
            created[asset] += 1
            require(details == {"status": "AVAILABLE", "version": 1})
        elif action == "asset.updated":
            require(
                set(details) == {"changed_fields", "previous_version", "new_version"}
                and details["changed_fields"]
                and details["new_version"] == details["previous_version"] + 1
            )
        else:
            require(action in EDGES)
            allowed, target = EDGES[action]
            keys = {"previous_status", "new_status", "previous_version", "new_version"}
            if action in ("asset.checked_out", "asset.returned"):
                keys.add("loan_id")
                require(details.get("loan_id") in loans)
            require(
                set(details) == keys
                and details["previous_status"] in allowed
                and details["new_status"] == target
                and details["new_version"] == details["previous_version"] + 1
            )
        key = None
        if issued is not None:
            key = entry["audit"]
            require(key in issued["audit"] and key not in audits)
            audits.add(key)
        expected[key, action, asset, actor, request, canonical(details)] += 1
    require(created == Counter(assets.keys()))
    if issued is not None:
        require(set(assets) <= issued["asset"] and set(loans) <= issued["loan"])
        require(sum(map(len, issued.values())) == len(set.union(*issued.values())))
    actual: Counter[tuple] = Counter()
    for key, action, asset, actor, request, details in conn.execute(
        text("""
        SELECT id::text,action,target_id::text,actor_id::text,request_id::text,details
        FROM asset_registry.audit_logs WHERE target_type='asset'""")
    ):
        require(key not in assets and key not in loans)
        actual[
            key if issued is not None else None, action, asset, actor, request, canonical(details)
        ] += 1
    require(actual == expected)
    verify_loans(conn, loans, users, assets)


def check_unmanaged(conn, expected):
    """No legitimate management writes in pre-API fixtures."""
    rows = conn.execute(
        text("""SELECT id::text, edit_token::text FROM asset_registry.users
        WHERE NOT must_change_password AND temporary_expires_at IS NULL""")
    ).all()
    if dict(rows) != expected or conn.scalar(
        text("""SELECT EXISTS(SELECT FROM asset_registry.login_limits WHERE scope LIKE 'management%')
       OR EXISTS(SELECT FROM asset_registry.audit_logs WHERE action LIKE 'user.%')""")
    ):
        raise RuntimeError("User fixture ownership lost")
