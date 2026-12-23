"""Publish only test outcomes and durations, independent of failure messages."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

source, destination = map(Path, sys.argv[1:3])
if not source.is_file():
    print("Test process did not produce a report.")
    raise SystemExit(1)

tree = ET.parse(source)
root = ET.Element("testsuite", name="isolated")
counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
for case in tree.iter("testcase"):
    counts["tests"] += 1
    raw_time = case.get("time", "")
    duration = raw_time if raw_time.replace(".", "", 1).isdigit() and len(raw_time) < 15 else "0"
    safe = ET.SubElement(root, "testcase", name=f"case-{counts['tests']}", time=duration)
    for tag, counter in (("failure", "failures"), ("error", "errors"), ("skipped", "skipped")):
        if case.find(tag) is not None:
            counts[counter] += 1
            ET.SubElement(safe, tag)
            print(f"Case {counts['tests']}: {tag}")
root.attrib.update({key: str(value) for key, value in counts.items()})
destination.parent.mkdir(parents=True, exist_ok=True)
ET.ElementTree(root).write(destination, encoding="utf-8", xml_declaration=True)
print("Tests={tests}, failed={failures}, errors={errors}, skipped={skipped}".format(**counts))
if not counts["tests"] or counts["failures"] or counts["errors"]:
    raise SystemExit(1)
