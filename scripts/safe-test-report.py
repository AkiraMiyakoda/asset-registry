"""Validate test report details and publish only approved XML fields."""

import sys
import xml.etree.ElementTree as ET
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

OUTCOMES = {"failure": "failures", "error": "errors", "skipped": "skipped"}
JUNIT_COUNTS = ("tests", *OUTCOMES.values())
API_SOURCE = Path("apps/api/app")


def junit_cases(suite: ET.Element) -> list[tuple[str, str | None]]:
    cases = []
    for child in suite:
        if child.tag in {"testsuite", "testsuites"}:
            cases.extend(junit_cases(child))
        elif child.tag == "testcase":
            raw_time = child.get("time", "")
            duration = "0"
            if (
                raw_time.isascii()
                and raw_time.replace(".", "", 1).isdigit()
                and len(raw_time) < 15
            ):
                duration = raw_time
            outcomes = [node.tag for node in child if node.tag in OUTCOMES]
            if len(outcomes) > 1:
                raise ValueError("Conflicting JUnit outcomes")
            cases.append((duration, next(iter(outcomes), None)))

    counts = Counter(OUTCOMES[outcome] for _, outcome in cases if outcome is not None)
    counts["tests"] = len(cases)
    for key in JUNIT_COUNTS:
        if key in suite.attrib and int(suite.attrib[key]) != counts[key]:
            raise ValueError("Inconsistent JUnit counts")
    return cases


def write_report(root: ET.Element, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(destination, encoding="utf-8", xml_declaration=True)


def publish_junit(source: Path, destination: Path) -> bool:
    original = ET.parse(source).getroot()
    if original.tag not in {"testsuite", "testsuites"}:
        raise ValueError("Unexpected JUnit root")
    cases = junit_cases(original)
    root = ET.Element("testsuite", name="isolated")
    counts = dict.fromkeys(JUNIT_COUNTS, 0)
    counts["tests"] = len(cases)
    for number, (duration, outcome) in enumerate(cases, start=1):
        safe = ET.SubElement(root, "testcase", name=f"case-{number}", time=duration)
        if outcome is not None:
            counts[OUTCOMES[outcome]] += 1
            ET.SubElement(safe, outcome)
            print(f"Case {number}: {outcome}")
    root.attrib.update({key: str(value) for key, value in counts.items()})
    write_report(root, destination)
    print(
        "Tests={tests}, failed={failures}, errors={errors}, skipped={skipped}".format(
            **counts
        )
    )
    return counts["tests"] > counts["skipped"] and not (
        counts["failures"] or counts["errors"]
    )


def coverage_rate(covered: int, total: int) -> str:
    # coverage.py 7.18.0 uses four significant digits and reserves 0 and 1 for exact endpoints.
    if covered == total:
        return "1"
    if covered == 0:
        return "0"
    return f"{min(max(covered / total, 0.0001), 0.9999):.4g}"


def coverage_details(root: ET.Element) -> dict[str, dict[int, int]]:
    source_dir = Path(__file__).resolve().parents[1] / API_SOURCE
    allowed = {
        path.relative_to(source_dir).as_posix(): path
        for path in source_dir.rglob("*.py")
        if not path.is_symlink() and path.resolve().is_relative_to(source_dir)
    }
    details: dict[str, dict[int, int]] = {}
    for item in root.findall("./packages/package/classes/class"):
        filename = item.attrib["filename"]
        if filename not in allowed or filename in details:
            raise ValueError("Unexpected or repeated coverage file")
        last_line = len(allowed[filename].read_bytes().splitlines())
        lines: dict[int, int] = {}
        for line in item.findall("./lines/line"):
            number, hits = int(line.attrib["number"]), int(line.attrib["hits"])
            if number in lines or not 1 <= number <= last_line or hits not in (0, 1):
                raise ValueError("Invalid or repeated coverage line")
            lines[number] = hits
        details[filename] = lines
    return details


def publish_coverage(source: Path, destination: Path) -> bool:
    original = ET.parse(source).getroot()
    if original.tag != "coverage":
        raise ValueError("Unexpected coverage root")
    details = coverage_details(original)
    total = sum(map(len, details.values()))
    covered = sum(sum(lines.values()) for lines in details.values())
    rate = coverage_rate(covered, total)
    if (
        not total
        or int(original.attrib["lines-valid"]) != total
        or int(original.attrib["lines-covered"]) != covered
        or Decimal(original.attrib["line-rate"]) != Decimal(rate)
    ):
        raise ValueError("Inconsistent coverage totals")

    root = ET.Element(
        "coverage",
        {
            "lines-valid": str(total),
            "lines-covered": str(covered),
            "line-rate": rate,
            "branches-valid": "0",
            "version": "1",
            "timestamp": "0",
            "branches-covered": "0",
            "branch-rate": "0",
            "complexity": "0",
        },
    )
    ET.SubElement(ET.SubElement(root, "sources"), "source").text = API_SOURCE.as_posix()
    packages = ET.SubElement(root, "packages")
    grouped: dict[str, list[str]] = {}
    for filename in sorted(details):
        grouped.setdefault(Path(filename).parent.as_posix(), []).append(filename)
    for name, filenames in grouped.items():
        package_lines = sum(len(details[filename]) for filename in filenames)
        package_covered = sum(sum(details[filename].values()) for filename in filenames)
        package = ET.SubElement(
            packages,
            "package",
            name=name,
            attrib={
                "line-rate": coverage_rate(package_covered, package_lines),
                "branch-rate": "0",
                "complexity": "0",
            },
        )
        classes = ET.SubElement(package, "classes")
        for filename in filenames:
            lines = details[filename]
            item = ET.SubElement(
                classes,
                "class",
                name=Path(filename).name,
                filename=filename,
                attrib={
                    "line-rate": coverage_rate(sum(lines.values()), len(lines)),
                    "branch-rate": "0",
                    "complexity": "0",
                },
            )
            ET.SubElement(item, "methods")
            published_lines = ET.SubElement(item, "lines")
            for number, hits in sorted(lines.items()):
                ET.SubElement(
                    published_lines, "line", number=str(number), hits=str(hits)
                )
    write_report(root, destination)
    print(f"API line coverage: {covered / total:.2%} ({covered}/{total})")
    return covered * 5 >= total * 4


def main() -> int:
    kind = sys.argv[1]
    source, destination = map(Path, sys.argv[2:4])
    publish = {"junit": publish_junit, "coverage": publish_coverage}[kind]
    try:
        return 0 if publish(source, destination) else 1
    except (OSError, ET.ParseError, ValueError, LookupError, InvalidOperation, RecursionError):
        print(
            f"Required {kind} report is missing, invalid, or could not be published.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
