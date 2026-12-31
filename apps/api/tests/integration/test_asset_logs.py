"""Exercise both supported launch paths without publishing raw logs."""

import json
import socket
import subprocess
import sys
from contextlib import contextmanager
from tempfile import TemporaryFile
from urllib.parse import quote
from uuid import uuid4

import httpx

from tests import auth_receipts
from tests.conftest import eventually
from tests.integration.test_auth import EMAIL, OLD, ORIGIN
from tests.integration.test_auth import auth_environment as auth_environment


@contextmanager
def host_api(out, err):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        fd = listener.fileno()
        with subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "tests.auth_receipts:app",
                "--no-access-log",
                "--fd",
                str(fd),
            ],
            pass_fds=(fd,),
            stdout=out,
            stderr=err,
        ) as process:
            try:
                with httpx.Client(
                    base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False
                ) as client:
                    eventually(lambda: client.get("/healthz").is_success or None)
                    yield client
            finally:
                process.terminate()


def exercise(client):
    path = "/api/v1/assets"
    marker = "非公開" + uuid4().hex
    headers = {"Origin": ORIGIN}
    identity = client.post(
        "/api/v1/auth/login", json={"email": EMAIL, "password": OLD}, headers=headers
    ).json()
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers["X-CSRF-Token"] = csrf
    expected = {}
    for code, response in [
        (200, client.get(path, params={"q": marker})),
        (403, client.get("/api/v1/borrowers", params={"q": marker})),
        (200, client.get("/api/v1/loans")),
        (422, client.get("/api/v1/loans", params={"q": marker})),
        (422, client.get(path, params={"q": marker, "page": 0})),
        (
            403,
            client.post(
                path,
                params={"q": marker},
                headers=headers,
                json={"asset_code": "LOG", "name": marker, "category": "PC"},
            ),
        ),
    ]:
        assert response.status_code == code
        expected[response.headers["x-request-id"]] = (
            response.request.method,
            code,
            response.request.url.path,
        )
    return expected, [
        marker,
        quote(marker),
        marker[3:],
        "?q=",
        OLD,
        csrf,
        identity["session_epoch"],
        client.cookies["asset_session_local"],
    ]


def verify(streams, expected, private):
    observed = {}
    for stream in streams:
        if any(value in stream for value in private):
            raise AssertionError("Private request data in log")
        for line in stream.splitlines():
            if '"api_request"' in line:
                item = json.loads(line[line.index("{") :])
                if item["request_id"] in expected:
                    assert item["elapsed_ms"] >= 0
                    observed[item["request_id"]] = (item["method"], item["status"], item["route"])
    assert expected == observed


def test_host_and_docker_logs(auth_environment, api, compose, monkeypatch, tmp_path):
    _, db = auth_environment
    with db.begin() as conn:
        conn.execute(
            auth_receipts.fixture_sql(
                "UPDATE asset_registry.users SET role='MEMBER' WHERE email=:email"
            ),
            {"email": EMAIL},
        )
    journal = tmp_path / "receipts"
    monkeypatch.setenv("T5_PRIVATE_DIR", str(journal))
    with TemporaryFile() as out, TemporaryFile() as err:
        with host_api(out, err) as client:
            expected, private = exercise(client)
        out.seek(0)
        err.seek(0)
        verify([out.read().decode(), err.read().decode()], expected, private)
    auth_receipts.foreign(journal)
    expected, private = exercise(api)
    auth_receipts.in_container()
    cid = compose("ps", "-q", "api")
    logs = subprocess.run(
        ["docker", "logs", cid], capture_output=True, text=True, timeout=10, check=True
    )
    verify([logs.stdout, logs.stderr], expected, private)
