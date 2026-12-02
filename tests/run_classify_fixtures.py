#!/usr/bin/env python3
"""Run the issue-body classifier embedded in reusable-issue-to-test-check.yaml
against tests/classify-fixtures.txt.

The fixtures are a verbatim copy of scripts/classify-fixtures.txt in
pangeachat/.github, the one test set for the body rules. That repo's
qa-unverified.py is the reference parser; this workflow keeps a second copy
because a public reusable cannot call a private script. When a rule changes
there, copy the fixture file here and make this test pass.

    python3 tests/run_classify_fixtures.py

Exit 0 when every case matches, 1 otherwise.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github/workflows/reusable-issue-to-test-check.yaml"
FIXTURES = ROOT / "tests/classify-fixtures.txt"
CASE = re.compile(r"^=== HUMAN=([01]) AGENT=([01]) UNTAGGED=(\d+) \| (.*)$")


def load_classifier():
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.rindex("\n", 0, text.index("# BEGIN classify\n")) + 1
    end = text.index("# END classify", start)
    lines = text[start:end].splitlines()
    indent = len(lines[0]) - len(lines[0].lstrip())
    source = "\n".join(line[indent:] if line.strip() else "" for line in lines)
    namespace = {"__name__": "classify_under_test"}
    exec(compile(source, str(WORKFLOW), "exec"), namespace)
    return namespace


def load_cases():
    cases, current = [], None
    for line in FIXTURES.read_text(encoding="utf-8").splitlines():
        m = CASE.match(line)
        if m:
            current = {"want": tuple(int(g) for g in m.groups()[:3]), "name": m.group(4), "body": []}
            cases.append(current)
        elif current is not None:
            current["body"].append(line)
    for case in cases:
        case["body"] = "\n".join(case["body"]).strip("\n") + "\n"
    return cases


def main():
    ns = load_classifier()
    cases = load_cases()
    if not cases:
        print("no fixture cases found")
        return 1
    failed = 0
    for case in cases:
        agent, tt, untagged = ns["classify"](case["body"])
        human = 1 if tt - untagged > 0 else 0
        got = (human, 1 if agent > 0 else 0, untagged)
        if got != case["want"]:
            failed += 1
            print(f"FAIL {case['name']}: want HUMAN={case['want'][0]} AGENT={case['want'][1]} "
                  f"UNTAGGED={case['want'][2]}, got HUMAN={got[0]} AGENT={got[1]} UNTAGGED={got[2]}")
    print(f"{len(cases) - failed}/{len(cases)} cases match")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
