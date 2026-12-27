import os
import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar, cast

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[3]
T = TypeVar("T")


def eventually(fn: Callable[[], T | None], timeout: float = 20) -> T:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = fn()
            if result is not None:
                return result
        except httpx.TransportError:
            pass
        time.sleep(0.05)
    raise AssertionError("test condition did not become true before the deadline")


@pytest.fixture
def compose():
    project = os.environ.get("TEST_COMPOSE_PROJECT", "")
    if not re.fullmatch(r"asset-m104-[a-zA-Z0-9]+", project):
        pytest.fail("Run isolated DB tests using scripts/test-db.sh")
    if os.environ.get("POSTGRES_DB") != "asset_registry_test":
        pytest.fail("Unexpected database")

    def run(*args):
        return subprocess.check_output(
            [
                "docker",
                "compose",
                "--env-file",
                "/dev/null",
                "-p",
                project,
                "-f",
                "compose.yaml",
                "-f",
                "tests/compose.test.yaml",
                *args,
            ],
            cwd=ROOT,
            text=True,
            timeout=100,
        ).strip()

    return run


@pytest.fixture
def api(compose):
    url = cast(str, os.getenv("TEST_API_URL"))
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+", url)
    with httpx.Client(base_url=url, timeout=8) as client:
        yield client
