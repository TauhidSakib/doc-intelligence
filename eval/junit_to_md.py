"""Render pytest's JUnit XML as a readable Markdown test report."""
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime

src, dst = sys.argv[1], sys.argv[2]
root = ET.parse(src).getroot()
suite = root if root.tag == "testsuite" else root.find("testsuite")
groups = defaultdict(list)
for tc in suite.iter("testcase"):
    status = "FAIL" if tc.find("failure") is not None or tc.find("error") is not None else \
        "skip" if tc.find("skipped") is not None else "pass"
    groups[tc.get("classname")].append((tc.get("name"), status, float(tc.get("time", 0))))
tot = sum(len(v) for v in groups.values())
passed = sum(s == "pass" for v in groups.values() for _, s, _ in v)
lines = ["# Test results", "", f"Generated {datetime.now():%Y-%m-%d %H:%M} · run inside the API Docker image against PostgreSQL 16 + pgvector.", "",
         f"**{passed}/{tot} passed** · failures: {suite.get('failures')} · errors: {suite.get('errors')} · skipped: {suite.get('skipped')} · "
         f"total time {float(suite.get('time', 0)):.1f} s", ""]
for cls, cases in groups.items():
    lines += [f"## {cls}  ({sum(s == 'pass' for _, s, _ in cases)}/{len(cases)})", "", "| Test | Result | Time |", "|---|---|---|"]
    lines += [f"| `{n}` | {'✅' if s == 'pass' else '❌' if s == 'FAIL' else '⏭'} {s} | {t:.2f}s |" for n, s, t in cases]
    lines.append("")
open(dst, "w").write("\n".join(lines))
print(f"{passed}/{tot} passed -> {dst}")
