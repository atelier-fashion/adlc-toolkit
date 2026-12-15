#!/usr/bin/env python3
"""verify_panel.py — the ``verify.panel`` record of a Phase-5 panel (REQ-744 BR-8).

``verify.panel`` says what each panel member was given, so a later reader can
audit the panel: one entry per panel member per run, in the primary-path
``pipeline-state.json``. The schema is shared with REQ-745 (deterministic panel
routing): whichever REQ lands first creates the key, and the other adds its
fields through this module without renaming any.

Entry::

    { agent, status: "dispatched" | "skipped",
      rule?, reason?,              # only on a skip (REQ-745)
      slicePaths?, model?,         # only on a dispatch
      digest?, digestReason? }     # only when the digest build failed (REQ-744 BR-1)

Subcommands::

    record --state S --input FILE|-
        Validate the entries and write them to ``verify.panel``, keeping every
        other key of ``verify`` (and of the file) as it was.
    check --state S
        Validate the recorded ``verify.panel``; exit 1 naming each problem.

Exit codes: 0 ok; 1 entries or a recorded panel that fail the schema, or a state
file that cannot be read or written; 2 usage. Stdlib only.
"""
import argparse
import json
import os
import re
import sys
import tempfile

STATUSES = ("dispatched", "skipped")
DIGEST_VALUES = ("failed",)
ENTRY_KEYS = ("agent", "status", "rule", "reason", "slicePaths", "model", "digest", "digestReason")
SKIP_ONLY = ("rule", "reason")
DISPATCH_ONLY = ("slicePaths", "model")
AGENT_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
MAX_TEXT = 300
MAX_PATH = 512
MAX_ENTRIES = 32


class UsageError(Exception):
    pass


class StateError(Exception):
    pass


def _is_text(value, limit=MAX_TEXT):
    return isinstance(value, str) and 0 < len(value) <= limit and "\n" not in value


def _is_slice_path(value):
    if not isinstance(value, str) or not value or len(value) > MAX_PATH or "\n" in value:
        return False
    path = value.split(":", 1)[1] if ":" in value else value
    return ".." not in path.split("/") and not path.startswith("/")


def validate_entries(entries):
    """Return a list of problems with ``entries``; empty when they fit the schema."""
    problems = []
    if not isinstance(entries, list):
        return ["verify.panel is not a list"]
    if len(entries) > MAX_ENTRIES:
        problems.append(f"verify.panel holds {len(entries)} entries, more than {MAX_ENTRIES}")
    seen = set()
    for i, entry in enumerate(entries):
        where = f"entry {i}"
        if not isinstance(entry, dict):
            problems.append(f"{where} is not an object")
            continue
        agent = entry.get("agent")
        if not isinstance(agent, str) or not AGENT_RE.match(agent):
            problems.append(f"{where}: agent is not an agent name")
        else:
            where = f"entry {i} ({agent})"
            if agent in seen:
                problems.append(f"{where}: the agent has a second entry in this run")
            seen.add(agent)
        for key in entry:
            if key not in ENTRY_KEYS:
                problems.append(f"{where}: unknown key {key!r}")
        status = entry.get("status")
        if status not in STATUSES:
            problems.append(f"{where}: status must be one of {', '.join(STATUSES)}")
        if status == "dispatched":
            for key in SKIP_ONLY:
                if key in entry:
                    problems.append(f"{where}: {key} is set only on a skip")
            if "model" in entry and not _is_text(entry["model"], 128):
                problems.append(f"{where}: model is not a model name")
            if "slicePaths" in entry:
                paths = entry["slicePaths"]
                if not isinstance(paths, list) or not all(_is_slice_path(p) for p in paths):
                    problems.append(f"{where}: slicePaths is not a list of relative paths")
        elif status == "skipped":
            for key in DISPATCH_ONLY:
                if key in entry:
                    problems.append(f"{where}: {key} is set only on a dispatch")
            for key in SKIP_ONLY:
                if key in entry and not _is_text(entry[key]):
                    problems.append(f"{where}: {key} is not one line of text")
        if "digest" in entry:
            if entry["digest"] not in DIGEST_VALUES:
                problems.append(f"{where}: digest must be {DIGEST_VALUES[0]!r} when present")
            if not _is_text(entry.get("digestReason")):
                problems.append(f"{where}: a failed digest needs a digestReason")
        elif "digestReason" in entry:
            problems.append(f"{where}: digestReason is set only with digest")
    return problems


def read_state(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise StateError(f"cannot read the state file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise StateError(f"the state file {path} is not a JSON object")
    return data


def _write_state(path, data):
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".pipeline-state.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    except OSError as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise StateError(f"cannot write the state file {path}: {exc}") from exc


def record(state_path, entries):
    """Validate ``entries`` and write them to ``verify.panel`` (atomic, merge-preserving)."""
    problems = validate_entries(entries)
    if problems:
        raise StateError("; ".join(problems))
    data = read_state(state_path)
    verify = data.get("verify") if isinstance(data.get("verify"), dict) else {}
    verify["panel"] = entries
    data["verify"] = verify
    _write_state(state_path, data)
    return entries


def summary(entries):
    parts = []
    for entry in entries:
        text = f"{entry['agent']} {entry['status']}"
        if entry["status"] == "dispatched":
            text += f" ({len(entry.get('slicePaths') or [])} path(s), {entry.get('model', '-')})"
        if entry.get("digest") == "failed":
            text += " digest failed"
        parts.append(text)
    return "verify.panel: " + "; ".join(parts)


def _load_input(source):
    try:
        if source == "-":
            return json.load(sys.stdin)
        with open(source, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise UsageError(f"--input is not readable JSON: {exc}") from exc


def cmd_record(args):
    entries = record(args.state, _load_input(args.input))
    print(summary(entries))
    return 0


def cmd_check(args):
    data = read_state(args.state)
    verify = data.get("verify") if isinstance(data.get("verify"), dict) else {}
    if "panel" not in verify:
        print("verify.panel: not recorded")
        return 0
    problems = validate_entries(verify["panel"])
    for problem in problems:
        print(f"verify.panel: {problem}", file=sys.stderr)
    if problems:
        return 1
    print(summary(verify["panel"]))
    return 0


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _parser():
    p = _Parser(prog="verify_panel.py", add_help=False)
    sub = p.add_subparsers(dest="command", parser_class=_Parser)
    r = sub.add_parser("record", add_help=False)
    r.add_argument("--state", required=True)
    r.add_argument("--input", required=True)
    c = sub.add_parser("check", add_help=False)
    c.add_argument("--state", required=True)
    return p


COMMANDS = {"record": cmd_record, "check": cmd_check}


def main(argv=None):
    try:
        args = _parser().parse_args(argv)
        if args.command not in COMMANDS:
            raise UsageError("usage: verify_panel.py record|check …")
        return COMMANDS[args.command](args)
    except UsageError as exc:
        print(f"verify-panel: {exc}", file=sys.stderr)
        return 2
    except StateError as exc:
        print(f"verify-panel: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
