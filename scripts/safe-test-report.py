"""Publish safe JUnit counts and validate the API coverage artifact."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def publish_junit(source: Path, destination: Path) -> bool:
    tree = ET.parse(source)
    if tree.getroot().tag not in {"testsuite", "testsuites"}:
        raise ValueError("Unexpected JUnit root")
    root = ET.Element("testsuite", name="isolated")
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    passed = 0
    for case in tree.iter("testcase"):
        counts["tests"] += 1
        raw_time = case.get("time", "")
        duration = raw_time if raw_time.replace(".", "", 1).isdigit() and len(raw_time) < 15 else "0"
        safe = ET.SubElement(root, "testcase", name=f"case-{counts['tests']}", time=duration)
        outcomes = (("failure", "failures"), ("error", "errors"), ("skipped", "skipped"))
        outcome = next(((tag, key) for tag, key in outcomes if case.find(tag) is not None), None)
        if outcome is None:
            passed += 1
        else:
            tag, key = outcome
            counts[key] += 1
            ET.SubElement(safe, tag)
            print(f"Case {counts['tests']}: {tag}")
    root.attrib.update({key: str(value) for key, value in counts.items()})
    destination.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(destination, encoding="utf-8", xml_declaration=True)
    print("Tests={tests}, failed={failures}, errors={errors}, skipped={skipped}".format(**counts))
    return bool(passed and not counts["failures"] and not counts["errors"])


def publish_coverage(source: Path, destination: Path) -> bool:
    tree = ET.parse(source)
    root = tree.getroot()
    if root.tag != "coverage":
        raise ValueError("Unexpected coverage root")
    covered = int(root.attrib["lines-covered"])
    total = int(root.attrib["lines-valid"])
    if not 0 <= covered <= total or total == 0:
        raise ValueError("Invalid coverage counts")
    destination.parent.mkdir(parents=True, exist_ok=True)
    tree.write(destination, encoding="utf-8", xml_declaration=True)
    print(f"API line coverage: {covered / total:.2%} ({covered}/{total})")
    return covered * 5 >= total * 4


def main() -> int:
    kind = sys.argv[1]
    source, destination = map(Path, sys.argv[2:4])
    publish = {"junit": publish_junit, "coverage": publish_coverage}[kind]
    try:
        return 0 if publish(source, destination) else 1
    except (OSError, ET.ParseError, ValueError, LookupError):
        print(f"Required {kind} report is missing, invalid, or could not be published.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
