from unittest.mock import MagicMock

import pytest

from tests.integration.conftest import verify_connection


@pytest.mark.parametrize("phase", ["setup", "body", "cleanup"])
@pytest.mark.parametrize("bad", ["host", "port", "dbname", "user", "actual", "container"])
def test_foreign_connection_before_sql(phase, bad):
    raw = MagicMock()
    info = raw.info
    info.host, info.port, info.dbname, info.user, info.backend_pid = (
        "127.0.0.1",
        50001,
        "asset_registry_test",
        "asset_migrator",
        451,
    )
    cursor = raw.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (
        "other" if bad == "actual" else "asset_registry_test",
        info.user,
        5432,
        451,
        "123.456",
    )
    compose = MagicMock(return_value="wrong" if bad == "container" else "123.456")
    if bad not in {"actual", "container"}:
        setattr(info, bad, "other")

    def operation():
        verify_connection(raw, compose, 50001)
        cursor.execute(
            {
                "setup": "CREATE TABLE fixture",
                "body": "DELETE FROM fixture",
                "cleanup": "TRUNCATE fixture",
            }[phase]
        )

    with pytest.raises(ValueError):
        operation()
    assert all(call.args[0].strip().startswith("SELECT") for call in cursor.execute.call_args_list)
