import subprocess
import sys

import pytest

PROGRAM = """
import json, os
from unittest.mock import MagicMock, patch
from tests import seed_e2e

port = '54321'
os.environ.update(TEST_COMPOSE_PROJECT='asset-m104-isolation', POSTGRES_DB='asset_registry_test',
                  TEST_DB_PORT=port, TEST_DB_MIGRATION_FILE='/tmp/mock-file',
                  TEST_AUTH_PASSWORD='synthetic fixture password', TEST_AUTH_OTHER_PASSWORD='another fixture password')
case = sys_arg = __import__('sys').argv[1]
if case == 'project':
    os.environ['TEST_COMPOSE_PROJECT'] = 'ordinary-project'
if case == 'database':
    os.environ['POSTGRES_DB'] = 'ordinary_database'
container = {
    'Config': {'Labels': {'com.docker.compose.project': 'asset-m104-isolation',
                          'com.docker.compose.service': 'db',
                          'com.docker.compose.project.config_files': '/tmp/tests/compose.test.yaml'},
               'Env': ['POSTGRES_DB=asset_registry_test']},
    'NetworkSettings': {'Ports': {'5432/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '59999' if case == 'port' else port}]}},
}
seed_e2e.identity=lambda conn: []
seed_e2e.ownership=lambda conn: ['admin','member','marker',[],{'admin':'token','member':'other'}]
seed_e2e.auth_receipts.uuid4=MagicMock(side_effect=['admin','token','request','marker'])
seed_e2e.uuid4=MagicMock(side_effect=['member','other'])
engine = MagicMock()
connection=engine.begin.return_value.__enter__.return_value
connection.scalars.return_value.all.return_value = {
    'missing': [], 'changed': [bytes([1])*32], 'extra': [bytes(32), bytes([1])*32]
}.get(case,[bytes(32)])
connection.scalar.return_value=case=='assets'
with patch.object(seed_e2e.subprocess, 'check_output', side_effect=['a123', json.dumps([container])]),      patch.object(seed_e2e, 'create_database_engine', return_value=engine) as connect,      patch.object(seed_e2e.HASH, 'hash', return_value='mocked-hash'),      patch.object(seed_e2e.auth_receipts, 'create_admin', return_value=True) as create:
    try:
        seed_e2e.main()
    except RuntimeError as exc:
        expected = 'Unexpected business data' if case=='assets' else 'Unexpected global limit'
        if case not in ('assets','missing','changed','extra') or str(exc)!=expected or create.called or connection.execute.call_count!=1:
            raise
        if case in ('missing','changed','extra'):
            try:
                seed_e2e.cleanup(connection, ['admin','member','marker'], {})
            except RuntimeError as guard:
                if str(guard)!='Unexpected global limit' or connection.execute.call_count!=1:
                    raise
            else:
                raise RuntimeError('cleanup accepted unexpected global limit')
    except ValueError:
        if case == 'safe' or connect.called or engine.begin.called or create.called:
            raise RuntimeError('unsafe guard behavior')
    else:
        if case != 'safe' or not engine.begin.called or create.call_count != 1:
            raise RuntimeError('bootstrap not executed as intended')
"""


@pytest.mark.parametrize("optimized", [False, True])
@pytest.mark.parametrize(
    "case", ["project", "database", "port", "assets", "safe", "missing", "changed", "extra"]
)
def test_seed_guard_before_database_changes(optimized, case):
    args = [sys.executable] + (["-O"] if optimized else []) + ["-c", PROGRAM, case]
    result = subprocess.run(args, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr.decode()


@pytest.mark.parametrize("case", ["owner", "code", "actor", "missing", "extra"])
def test_cleanup_verifies_all_business_rows_before_deletion(monkeypatch, case):
    from unittest.mock import MagicMock

    from tests import seed_e2e

    conn = MagicMock()
    conn.scalars.return_value.all.return_value = [bytes(32)]
    owner = ["admin", "member", "marker"]
    monkeypatch.setattr(seed_e2e, "ownership", lambda _: owner)
    rows, audits = MagicMock(), MagicMock()
    rows.tuples.return_value.all.return_value = [("id", "EQ-001")]
    logs = [("asset.created", "id", "member" if case == "actor" else "admin")]
    if case == "extra":
        logs.append(("asset.updated", "unknown", "admin"))
    audits.all.return_value = [] if case == "missing" else logs
    conn.execute.side_effect = [rows, audits]
    with pytest.raises(RuntimeError, match="E2E owner changed|Unexpected business data"):
        seed_e2e.cleanup(
            conn, [] if case == "owner" else owner, {"id": "EQ-002" if case == "code" else "EQ-001"}
        )
    assert all(str(call.args[0]).startswith("SELECT") for call in conn.execute.call_args_list)
