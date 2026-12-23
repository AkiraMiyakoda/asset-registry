import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[4]
PASS = '<testsuite><testcase name="private-fixture" time="1"/></testsuite>'
GOOD_COVERAGE = '<coverage lines-covered="80" lines-valid="100"/>'


@pytest.fixture
def harness(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (tmp_path / "apps/api").mkdir(parents=True)
    for name in ("test-db.sh", "safe-test-report.py"):
        shutil.copy(ROOT / "scripts" / name, scripts / name)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    def executable(name, source):
        target = bin_dir / name
        target.write_text(f"#!{sys.executable}\n" + source)
        target.chmod(0o700)

    executable(
        "docker",
        """
import sys
if 'port' in sys.argv:
    print('127.0.0.1:54320')
""",
    )
    executable(
        "uv",
        """
import os, sys, time
from pathlib import Path
scratch = Path(os.environ['TEST_PRIVATE_OUTPUT'])
Path(os.environ['HANDSHAKE']).write_text(str(scratch))
if os.environ.get('HANG'):
    time.sleep(60)
for var, name in [('JUNIT', 'report.xml'), ('COVERAGE', 'coverage.xml')]:
    if var in os.environ:
        (scratch/name).write_text(os.environ[var])
print('private-fixture')
print('private-fixture', file=sys.stderr)
sys.exit(int(os.environ.get('TEST_EXIT', '0')))
""",
    )
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HANDSHAKE": str(tmp_path / "handshake"),
        "GITHUB_ACTIONS": "",
    }
    for name in ("JUNIT", "COVERAGE", "TEST_EXIT", "HANG"):
        env.pop(name, None)
    return tmp_path, env, ["bash", str(scripts / "test-db.sh"), "coverage"]


@pytest.mark.parametrize(
    ("junit", "coverage", "status", "expected"),
    [
        (PASS, GOOD_COVERAGE, 0, 0),
        (None, GOOD_COVERAGE, 0, 1),
        ("", GOOD_COVERAGE, 0, 1),
        ("<testsuite", GOOD_COVERAGE, 0, 1),
        ('<?xml version="1.0" encoding="private-fixture"?><testsuite/>', GOOD_COVERAGE, 0, 1),
        ("<testsuite/>", GOOD_COVERAGE, 0, 1),
        ("<testsuite><testcase><failure/></testcase></testsuite>", GOOD_COVERAGE, 0, 1),
        ("<testsuite><testcase><error/></testcase></testsuite>", GOOD_COVERAGE, 0, 1),
        ("<testsuite><testcase><skipped/></testcase></testsuite>", GOOD_COVERAGE, 0, 1),
        (PASS, None, 0, 1),
        (PASS, "<coverage", 0, 1),
        (PASS, '<coverage lines-covered="79" lines-valid="100"/>', 0, 1),
        (PASS, GOOD_COVERAGE, 17, 17),
        (None, None, 17, 17),
    ],
)
def test_verification_requires_artifacts(harness, junit, coverage, status, expected):
    root, env, cmd = harness
    if junit is not None:
        env["JUNIT"] = junit
    if coverage is not None:
        env["COVERAGE"] = coverage
    result = subprocess.run(
        cmd, env={**env, "TEST_EXIT": str(status)}, capture_output=True, timeout=15
    )
    assert result.returncode == expected
    assert b"private-fixture" not in result.stdout + result.stderr
    assert not Path((root / "handshake").read_text()).exists()
    xml = root / "test-results/coverage.xml"
    if xml.exists():
        assert "private-fixture" not in xml.read_text()
        assert ElementTree.parse(xml).getroot().get("tests") == (
            "0" if junit == "<testsuite/>" else "1"
        )


def test_cannot_publish_report(harness):
    root, env, cmd = harness
    (root / "test-results").write_text("not a directory")
    result = subprocess.run(
        cmd, env={**env, "JUNIT": PASS, "COVERAGE": GOOD_COVERAGE}, capture_output=True, timeout=15
    )
    assert result.returncode != 0
    assert not Path((root / "handshake").read_text()).exists()


def test_sigterm_preserves_status_and_cleans_up(harness):
    root, env, cmd = harness
    proc = subprocess.Popen(
        cmd, env={**env, "HANG": "1"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        handshake = root / "handshake"
        for _ in range(100):
            if handshake.exists():
                break
            time.sleep(0.03)
        scratch = Path(handshake.read_text())
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=10)
        assert proc.returncode == 143
        assert not scratch.exists()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
