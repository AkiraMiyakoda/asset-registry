"""Check the fixed SQL boundary without connecting to a database."""

from unittest.mock import Mock

from sqlalchemy.dialects.postgresql.psycopg import dialect

from app.auth.service import AuthService
from tests.integration.transaction_probe import classify


def test_session_read_classification():
    conn = Mock()
    AuthService._find_session(Mock(), conn, "fixture")
    conn.execute.assert_called_once()
    query, params = conn.execute.call_args.args
    sql = str(query.compile(dialect=dialect()))
    assert classify(sql, params, False) is None

    for changed in (
        sql.replace("THEN 2", "THEN 1"),
        sql.replace(" - CASE", " + CASE"),
        sql.replace("u.is_active AND", ""),
        sql.replace("s.revoked_at IS NULL", "TRUE"),
        sql + " FOR UPDATE OF u",
        sql + " /* extra */",
        sql + "; SELECT 1",
        "SELECT auth_version - 1 FROM asset_registry.users WHERE id=%(id)s",
    ):
        assert changed != sql
        assert classify(changed, params, False).kind == "unknown"
    for invalid in (
        {"digest": params["digest"]},
        dict(params, maximum=1),
        dict(params, digest=b"short"),
        dict(params, extra=True),
    ):
        assert classify(sql, invalid, False).kind == "unknown"
    assert classify(sql, params, True).kind == "unknown"
