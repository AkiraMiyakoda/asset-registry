import os
import secrets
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


def coverage_xml(covered=80, total=100, rate="0.8"):
    root = ElementTree.Element(
        "coverage", {"lines-covered": str(covered), "lines-valid": str(total), "line-rate": rate}
    )
    classes = ElementTree.SubElement(root, "packages")
    classes = ElementTree.SubElement(classes, "package")
    classes = ElementTree.SubElement(classes, "classes")
    item = ElementTree.SubElement(classes, "class", filename="example.py")
    lines = ElementTree.SubElement(item, "lines")
    for number in range(1, total + 1):
        ElementTree.SubElement(lines, "line", number=str(number), hits=str(int(number <= covered)))
    return ElementTree.tostring(root, encoding="unicode")


GOOD_COVERAGE = coverage_xml()


@pytest.fixture
def harness(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    source = tmp_path / "apps/api/app"
    source.mkdir(parents=True)
    (source / "example.py").write_text("x = 0\n" * 100)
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
        (PASS, "", 0, 1),
        (PASS, coverage_xml(79, rate="0.79"), 0, 1),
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


def publish_report(root, kind, data):
    destination = root / "public.xml"
    source = root / "raw.xml"
    ElementTree.ElementTree(data).write(source)
    result = subprocess.run(
        [sys.executable, root / "scripts/safe-test-report.py", kind, source, destination],
        capture_output=True,
        timeout=10,
    )
    return result, destination


@pytest.mark.parametrize("key", ["tests", "failures", "errors", "skipped"])
@pytest.mark.parametrize("aggregate", ["root", "suite"])
def test_junit_checks_declared_totals(harness, key, aggregate):
    root, _, _ = harness
    report = ElementTree.fromstring(
        '<testsuites tests="2" failures="0" errors="0" skipped="1">'
        '<testsuite tests="1"><testcase/></testsuite>'
        '<testsuite tests="1" skipped="1"><testcase><skipped/></testcase></testsuite>'
        "</testsuites>"
    )
    result, destination = publish_report(root, "junit", report)
    assert result.returncode == 0
    assert len(ElementTree.parse(destination).getroot().findall("testcase")) == 2
    destination.unlink()
    target = report if aggregate == "root" else report[0]
    target.set(key, "3" if key == "tests" else "2")
    result, destination = publish_report(root, "junit", report)
    assert result.returncode == 1
    assert not destination.exists()


@pytest.mark.parametrize("change", ["covered", "total", "rate", "duplicate-line", "duplicate-file"])
def test_coverage_rejects_inconsistent_details(harness, change):
    root, _, _ = harness
    report = ElementTree.fromstring(GOOD_COVERAGE)
    if change == "covered":
        report.set("lines-covered", "81")
    elif change == "total":
        report.set("lines-valid", "99")
    elif change == "rate":
        report.set("line-rate", "0.81")
    else:
        parent = report.find(
            "./packages/package/classes/class/lines"
            if change == "duplicate-line"
            else "./packages/package/classes"
        )
        assert parent is not None
        parent.append(parent[0])
    result, destination = publish_report(root, "coverage", report)
    assert result.returncode == 1
    assert not destination.exists()


def test_coverage_publishes_only_validated_fields(harness):
    root, _, _ = harness
    marker = secrets.token_hex(20)
    report = ElementTree.fromstring(coverage_xml(17, 21, "0.8095"))
    ElementTree.SubElement(
        ElementTree.SubElement(report, "sources"), "source"
    ).text = f"/tmp/{marker}"
    ElementTree.SubElement(report, "metadata", value=marker).text = marker
    report.set("timestamp", marker)
    item = report.find("./packages/package/classes/class")
    assert item is not None
    item.set("name", marker)
    line = item.find("./lines/line")
    assert line is not None
    line.set("metadata", marker)
    result, destination = publish_report(root, "coverage", report)
    assert result.returncode == 0
    assert marker.encode() not in result.stdout + result.stderr + destination.read_bytes()
    published = ElementTree.parse(destination).getroot()
    assert published.findtext("./sources/source") == "apps/api/app"
    assert published.get("line-rate") == "0.8095"
    assert len(published.findall("./packages/package/classes/class/lines/line")) == 21
    assert published.find("metadata") is None


@pytest.mark.parametrize("filename", ["/tmp/{}", "../{}.py", "other/{}.py", "./example.py"])
def test_coverage_rejects_unapproved_filename(harness, filename):
    root, _, _ = harness
    marker = secrets.token_hex(20)
    report = ElementTree.fromstring(GOOD_COVERAGE)
    item = report.find("./packages/package/classes/class")
    assert item is not None
    item.set("filename", filename.format(marker))
    result, destination = publish_report(root, "coverage", report)
    assert result.returncode == 1
    assert not destination.exists()
    assert marker.encode() not in result.stdout + result.stderr
