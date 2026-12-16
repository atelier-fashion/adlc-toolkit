#!/usr/bin/env python3
"""A runner-agnostic test command for innovate_gate.py's tests (REQ-741 TASK-368).

    fake_runner.py SCENARIO JUNIT

Reads SCENARIO (a JSON file, relative to the working directory) and writes JUnit
XML to JUNIT, so every arm of the gate can be tested without pytest's timing.

    {"log": "/abs/path"?,          append one line per invocation: the JUnit path
     "exit": 0?,                   the exit status (default: 1 when any case is not passed)
     "nojunit": false?,            write no JUnit at all
     "raw": "<xml>"?,              write these bytes as the JUnit, verbatim
     "cases": [{"id": "pkg.mod::test_a", "status": "passed|failed|errored|skipped",
                "type": "..."?, "message": "..."?}
               | {"id": ..., "seq": [{"status": ..., "message": ...?}, ...]}]}

A ``seq`` case takes its entry by invocation number (the lines already in
``log``), its last entry once the sequence runs out: the flake case. An id is
split at its last ``::`` into the classname and the name.
"""
import json
import os
import sys
from xml.sax.saxutils import quoteattr

_CHILD = {"failed": "failure", "errored": "error", "skipped": "skipped"}


def _invocation(log):
    if not log or not os.path.exists(log):
        return 0
    with open(log, encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def _case(case, n):
    if "seq" in case:
        seq = case["seq"]
        step = dict(seq[min(n, len(seq) - 1)])
        step["id"] = case["id"]
        return step
    return case


def _xml(cases):
    parts = ['<?xml version="1.0" encoding="utf-8"?>', '<testsuites><testsuite name="fake">']
    for case in cases:
        classname, _, name = case["id"].rpartition("::")
        attrs = "classname=%s name=%s" % (quoteattr(classname), quoteattr(name))
        status = case.get("status", "passed")
        if status == "passed":
            parts.append("<testcase %s/>" % attrs)
            continue
        child = _CHILD[status]
        extra = ""
        if case.get("type"):
            extra += " type=%s" % quoteattr(case["type"])
        extra += " message=%s" % quoteattr(case.get("message", ""))
        parts.append("<testcase %s><%s%s>detail</%s></testcase>" % (attrs, child, extra, child))
    parts.append("</testsuite></testsuites>")
    return "".join(parts)


def main(argv):
    scenario_path, junit = argv[1], argv[2]
    with open(scenario_path, encoding="utf-8") as handle:
        scenario = json.load(handle)
    log = scenario.get("log")
    n = _invocation(log)
    if log:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(junit + "\n")
    cases = [_case(case, n) for case in scenario.get("cases", [])]
    if "raw" in scenario:
        with open(junit, "w", encoding="utf-8") as handle:
            handle.write(scenario["raw"])
    elif not scenario.get("nojunit"):
        with open(junit, "w", encoding="utf-8") as handle:
            handle.write(_xml(cases))
    default = 1 if any(case.get("status", "passed") != "passed" for case in cases) else 0
    return int(scenario.get("exit", default))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
