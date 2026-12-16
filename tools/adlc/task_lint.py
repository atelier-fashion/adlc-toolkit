#!/usr/bin/env python3
"""tools/adlc/task_lint.py — the mechanical task checks and the Shared Contracts tier check
(REQ-746).

``lint`` decides every mechanical item of ``/validate``'s "Validating Tasks" for one REQ:
frontmatter, dependency ids and cycles, file lists, cross-repo ``repo:`` values, BR/AC
coverage by ``## Verification`` rows, benign paths, the dependency budget and the
``## Shared Contracts`` section that tasks cite with ``contracts:``. ``/architect`` runs it
before it returns and ``/validate`` runs the same code, so the two cannot drift
(LESSON-945). It prints one verdict line, then one ``BLOCKER`` or ``WARNING`` line per
finding, and exits 0 (no blocker), 1 (a blocker) or 2 (it could not run). A caller gates
on the exit code, never on its own reading of the lines (LESSON-616).

Task frontmatter is read with ``lessons.read_frontmatter``, the reader the pipeline's own
lesson and acknowledgement steps use, and every line that reader would skip or misread is
refused, naming file and line: the lint never passes a value the pipeline would read
differently (LESSON-716).

Standard library only, plus the sibling ``lessons.py`` and ``harness_yaml.py``.
"""

import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import harness_yaml  # noqa: E402  (sibling, pure stdlib; REQ-657 ADR-1)
import lessons  # noqa: E402  (sibling; its frontmatter reader is the pipeline's)

CONFIG_RELPATH = os.path.join(".adlc", "config.yml")
REQUIRED_KEYS = ("id", "title", "status", "parent", "created", "updated", "dependencies")
LIST_KEYS = ("dependencies", "contracts")
MAX_DEPENDENCIES = 3
CONTRACT_KINDS = ("enum", "token", "key", "flag", "schema", "format")
CONTRACTS_HEADING = "## Shared Contracts"
CONTRACTS_NONE = "None — no value crosses a task boundary."
CONTRACT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
CONTRACT_HEADER = ("name", "kind", "values", "producers", "consumers")
TASK_FILE_RE = re.compile(r"^(TASK-[0-9]{3,6})(?:-[^/]*)?\.md$")
TASK_ID_RE = re.compile(r"^TASK-[0-9]{3,6}$")
REQ_DIR_RE = re.compile(r"^(REQ-[0-9]{3,6})(?:-|$)")
RULE_RE = re.compile(r"^(BR|AC)-[0-9]+$")
BR_BULLET_RE = re.compile(r"^[ \t]*[-*][ \t]+(?:\[[ xX]\][ \t]+)?\**(BR-[0-9]+)\b")
BULLET_RE = re.compile(r"^[-*][ \t]+")
COMMENT_RE = re.compile(r"^[ \t]*#")
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
FILE_BULLET_RE = re.compile(r"^[ \t]*[-*][ \t]+`([^`]+)`")
#: The REQ-595 detector stems, matched case-insensitively with no word anchors (LESSON-013).
DETECTOR_STEM_RE = re.compile(r"detect|refus|halt|reject|block|flag", re.IGNORECASE)

PASS, BLOCKED, ERROR = "task-lint: pass", "task-lint: blocked", "task-lint: error"


class LintError(Exception):
    """The lint cannot run: exit 2, never a pass."""


class Report(object):
    def __init__(self):
        self.blockers = []
        self.warnings = []
        self.notices = []

    def block(self, where, check, text):
        self.blockers.append((where, check, text))

    def warn(self, where, check, text):
        self.warnings.append((where, check, text))


# --------------------------------------------------------------------------- files

def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise LintError("cannot read %s (%s)" % (path, exc.__class__.__name__))


def _lines(text):
    if text.startswith("﻿"):
        text = text[1:]
    return [line[:-1] if line.endswith("\r") else line for line in text.split("\n")]


def sections(text):
    """``{heading: [lines]}`` for every ``## `` heading at line start, outside code fences
    (LESSON-404). A repeated heading keeps its first section."""
    out, current, fenced = {}, None, False
    for line in _lines(text):
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            current = line[3:].strip()
            if current in out:
                current = "\x00dup"
            out.setdefault(current, [])
            continue
        if current is not None:
            out[current].append(line)
    out.pop("\x00dup", None)
    return out


def _cells(line):
    """The cells of a Markdown table row, or None when the line is not one."""
    stripped = line.strip()
    if not stripped.startswith("|"):
        return None
    inner = stripped[1:-1] if stripped.endswith("|") and len(stripped) > 1 else stripped[1:]
    return [cell.strip() for cell in inner.split("|")]


def _is_separator(cells):
    return all(re.match(r"^:?-{2,}:?$", c) for c in cells if c) and any(cells)


# --------------------------------------------------------------------------- contracts

class Contract(object):
    __slots__ = ("name", "kind", "values", "producers", "consumers", "line")

    def __init__(self, name, kind, values, producers, consumers, line):
        self.name, self.kind, self.values = name, kind, values
        self.producers, self.consumers, self.line = producers, consumers, line

    @property
    def tasks(self):
        return list(dict.fromkeys(self.producers + self.consumers))


def _task_ids(cell):
    ids = re.findall(r"TASK-[0-9]{3,6}", cell)
    rest = re.sub(r"TASK-[0-9]{3,6}", "", cell)
    return ids, not re.sub(r"[\s,`;]|and|—|-", "", rest)


def parse_contracts(text):
    """Parse ``architecture.md``'s ``## Shared Contracts``.

    Returns ``(present, contracts, problems)``: ``present`` is whether the section exists,
    ``contracts`` maps name to :class:`Contract`, and ``problems`` holds
    ``(line_number, text)`` for every row that does not parse or names a contract twice.
    A section holding only the ``None — …`` line has no contracts and no problems.
    """
    lines = _lines(text)
    start, fenced = None, False
    for i, line in enumerate(lines):
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and line.rstrip() == CONTRACTS_HEADING:
            start = i
            break
    if start is None:
        return False, {}, []
    contracts, problems, header_seen = {}, [], False
    for offset, line in enumerate(lines[start + 1:]):
        number = start + 2 + offset
        if line.startswith("## ") or line.startswith("# "):
            break
        cells = _cells(line)
        if cells is None:
            continue
        if not header_seen:
            names = tuple(c.strip("` ").lower() for c in cells)
            if names != CONTRACT_HEADER:
                problems.append((number, "the table header is not `%s`" % " | ".join(CONTRACT_HEADER)))
                return True, contracts, problems
            header_seen = True
            continue
        if _is_separator(cells):
            continue
        if len(cells) != len(CONTRACT_HEADER):
            problems.append((number, "a row with %d cells, not %d" % (len(cells), len(CONTRACT_HEADER))))
            continue
        name, kind = cells[0].strip("` "), cells[1].strip("` ")
        values = BACKTICK_RE.findall(cells[2])
        producers, ok_p = _task_ids(cells[3])
        consumers, ok_c = _task_ids(cells[4])
        why = []
        if not CONTRACT_NAME_RE.match(name):
            why.append("name %r is not lowercase letters, digits and hyphens" % name)
        if kind not in CONTRACT_KINDS:
            why.append("kind %r is not one of %s" % (kind, ", ".join(CONTRACT_KINDS)))
        if not values:
            why.append("no value in backticks")
        if not ok_p or not ok_c:
            why.append("producers and consumers must be TASK ids")
        if why:
            problems.append((number, "; ".join(why)))
            continue
        if name in contracts:
            problems.append((number, "contract %s is listed twice" % name))
            continue
        contracts[name] = Contract(name, kind, values, producers, consumers, number)
    return True, contracts, problems


# --------------------------------------------------------------------------- tasks

class Task(object):
    def __init__(self, path, fields, body):
        self.path = path
        self.file = os.path.basename(path)
        self.fields = fields
        self.body = body
        self.id = fields.get("id") if isinstance(fields.get("id"), str) else ""
        self.dependencies = self._list("dependencies")
        self.contracts = self._list("contracts")
        repo = fields.get("repo")
        self.repo = repo if isinstance(repo, str) else ""

    def _list(self, key):
        value = self.fields.get(key)
        return [v for v in value if v] if isinstance(value, list) else []


def read_task(path, report):
    """One task file through the pipeline's reader, refusing what that reader would not
    read as written (BR-4). Returns a :class:`Task`, or None when the file has no block."""
    text = _read(path)
    name = os.path.basename(path)
    fields, block, body = lessons.read_frontmatter(text)
    if fields is None:
        report.block(name, "frontmatter", "no frontmatter block (a first line `---` and a closing `---`)")
        return None
    first = len(_lines(text)) - len(body) - len(block) + 1  # 1-based line of the opening ---
    seen = {}
    for offset, raw in enumerate(block[1:-1]):
        number = first + 1 + offset
        if not raw.strip() or COMMENT_RE.match(raw):
            continue
        match = lessons.KEY_RE.match(raw)
        if not match:
            what = ("a block-style list item; write the list inline, `key: [a, b]`"
                    if raw.lstrip().startswith("- ") else "not a `key: value` line")
            report.block("%s:%d" % (name, number), "frontmatter", "%s: %s" % (what, raw.strip()[:80]))
            continue
        key = match.group(1)
        if key in seen:
            report.block("%s:%d" % (name, number), "frontmatter",
                         "key %s repeated (first at line %d); readers disagree on which wins" % (key, seen[key]))
        seen.setdefault(key, number)
        value = (match.group(2) or "").strip()
        if key in LIST_KEYS and not value.startswith("["):
            report.block("%s:%d" % (name, number), "frontmatter",
                         "%s must be an inline list, `%s: [...]`" % (key, key))
    return Task(path, fields, body)


def files_listed(body_lines):
    out, inside = [], False
    for line in body_lines:
        if line.startswith("## "):
            inside = line[3:].strip() == "Files to Create/Modify"
            continue
        if inside:
            match = FILE_BULLET_RE.match(line)
            if match:
                out.append(match.group(1).strip())
    return out


def verification_rows(body_lines):
    """``[(rule, benign)]`` from the ``## Verification`` table."""
    rows, inside = [], False
    for line in body_lines:
        if line.startswith("## "):
            inside = line[3:].strip() == "Verification"
            continue
        if not inside:
            continue
        cells = _cells(line)
        if cells and RULE_RE.match(cells[0]):
            benign = len(cells) >= 4 and cells[3].strip().lower() == "yes"
            rows.append((cells[0], benign))
    return rows


def requirement_rules(spec_text):
    """``(brs, acs)``: ``{"BR-n": text}`` from bullets under ``## Business Rules`` and the
    ``AC-<ordinal>`` ids of the bullets under ``## Acceptance Criteria`` (REQ-595)."""
    secs = sections(spec_text)
    brs = {}
    for line in secs.get("Business Rules", []):
        match = BR_BULLET_RE.match(line)
        if match:
            brs.setdefault(match.group(1), line)
    acs = []
    for line in secs.get("Acceptance Criteria", []):
        if BULLET_RE.match(line):
            acs.append("AC-%d" % (len(acs) + 1))
    return brs, acs


def find_cycles(graph):
    """Each dependency cycle once, as a list of ids starting at its smallest id."""
    cycles, seen, colour = [], set(), {}

    def visit(node, stack):
        colour[node] = 1
        stack.append(node)
        for dep in graph.get(node, ()):
            if dep not in graph:
                continue
            if colour.get(dep) == 1:
                cycle = stack[stack.index(dep):]
                i = cycle.index(min(cycle))
                canon = tuple(cycle[i:] + cycle[:i])
                if canon not in seen:
                    seen.add(canon)
                    cycles.append(list(canon))
            elif colour.get(dep) is None:
                visit(dep, stack)
        stack.pop()
        colour[node] = 2

    for node in sorted(graph):
        if colour.get(node) is None:
            visit(node, [])
    return cycles


def load_config(root):
    path = os.path.join(root, CONFIG_RELPATH)
    if not os.path.isfile(path):
        return {}
    try:
        data = harness_yaml.loads(_read(path), CONFIG_RELPATH)
    except harness_yaml.YamlError as exc:
        raise LintError("%s does not parse (%s)" % (CONFIG_RELPATH, exc))
    return data if isinstance(data, dict) else {}


def repo_registry(config):
    """``(ids, primary)`` of a cross-repo config, or ``((), None)`` in single-repo mode."""
    repos = config.get("repos")
    if not isinstance(repos, dict) or len(repos) <= 1:
        return (), None
    primary = None
    for rid, entry in repos.items():
        if isinstance(entry, dict) and entry.get("primary") is True:
            primary = rid
    return tuple(repos), primary


# --------------------------------------------------------------------------- lint

def resolve(spec):
    """``(spec_dir, req_id, root)`` from a ``requirement.md`` path."""
    if not os.path.isfile(spec):
        raise LintError("no spec at %s" % spec)
    spec_dir = os.path.dirname(os.path.abspath(spec))
    match = REQ_DIR_RE.match(os.path.basename(spec_dir))
    if not match:
        raise LintError("%s is not in a REQ-<n>-… spec directory" % spec)
    root = spec_dir
    while os.path.basename(root) != ".adlc":
        parent = os.path.dirname(root)
        if parent == root:
            raise LintError("%s is not under a .adlc directory" % spec)
        root = parent
    return spec_dir, match.group(1), os.path.dirname(root)


def lint(spec):
    """Run every check; returns a :class:`Report`. Raises :class:`LintError` when it cannot."""
    report = Report()
    spec_dir, req_id, root = resolve(spec)
    tasks_dir = os.path.join(spec_dir, "tasks")
    if not os.path.isdir(tasks_dir):
        raise LintError("no tasks directory at %s" % tasks_dir)
    try:
        names = sorted(os.listdir(tasks_dir))
    except OSError as exc:
        raise LintError("cannot list %s (%s)" % (tasks_dir, exc.__class__.__name__))
    tasks = []
    for name in names:
        match = TASK_FILE_RE.match(name)
        if not match:
            continue
        task = read_task(os.path.join(tasks_dir, name), report)
        if task is None:
            continue
        tasks.append(task)
        missing = [k for k in REQUIRED_KEYS if k not in task.fields]
        if missing:
            report.block(name, "frontmatter", "missing %s" % ", ".join(missing))
        if task.id != match.group(1):
            report.block(name, "frontmatter", "id %r is not the file's %s" % (task.id, match.group(1)))
            task.id = match.group(1)
        if "parent" in task.fields and task.fields.get("parent") != req_id:
            report.block(task.id, "frontmatter", "parent %r is not %s" % (task.fields.get("parent"), req_id))
        if not files_listed(task.body):
            report.block(task.id, "files", "no path under `## Files to Create/Modify`")
    if not tasks:
        raise LintError("no TASK-*.md file in %s" % tasks_dir)

    ids = {t.id for t in tasks}
    graph = {t.id: t.dependencies for t in tasks}
    for task in tasks:
        for dep in task.dependencies:
            if dep not in ids:
                report.block(task.id, "dependencies", "dependency %s names no task of %s" % (dep, req_id))
        if len(task.dependencies) > MAX_DEPENDENCIES:
            report.warn(task.id, "dependencies", "%d dependencies, more than %d"
                        % (len(task.dependencies), MAX_DEPENDENCIES))
    for cycle in find_cycles(graph):
        report.block(cycle[0], "cycle", "dependency cycle %s" % " -> ".join(cycle + [cycle[0]]))

    # Cross-repo mode (BR-1): the config declares more than one repo.
    repo_ids, primary = repo_registry(load_config(root))
    if repo_ids:
        for task in tasks:
            if not task.repo:
                report.block(task.id, "repo", "no `repo:` in cross-repo mode")
            elif task.repo not in repo_ids:
                report.block(task.id, "repo", "repo %r is not declared in %s" % (task.repo, CONFIG_RELPATH))
        if primary and not any(t.repo == primary for t in tasks):
            report.warn("tasks", "repo", "no task targets the primary repo %s" % primary)

    # Shared Contracts (BR-5, BR-6).
    arch_path = os.path.join(spec_dir, "architecture.md")
    arch_text = _read(arch_path) if os.path.isfile(arch_path) else ""
    present, contracts, problems = parse_contracts(arch_text)
    for number, text in problems:
        report.block("architecture.md:%d" % number, "contracts", text)
    if not present:
        report.warn("architecture.md", "contracts",
                    "no `%s` section%s" % (CONTRACTS_HEADING, "" if arch_text else " (no architecture.md)"))
    for task in tasks:
        for name in task.contracts:
            if name not in contracts:
                report.block(task.id, "contracts", "contract %s is not in %s" % (name, CONTRACTS_HEADING))
    by_id = {t.id: t for t in tasks}
    for contract in contracts.values():
        for tid in contract.tasks:
            task = by_id.get(tid)
            if task is None:
                report.warn("architecture.md:%d" % contract.line, "contracts",
                            "contract %s names %s, which is no task of %s" % (contract.name, tid, req_id))
            elif contract.name not in task.contracts:
                report.warn(tid, "contracts", "lists no `%s` in `contracts:`, though Shared Contracts names it"
                            % contract.name)

    # `## Files` in architecture.md, each covered by a task (advisory).
    arch_files = []
    for line in sections(arch_text).get("Files", []):
        match = FILE_BULLET_RE.match(line)
        if match:
            arch_files.append(match.group(1).strip())
    if arch_text and "Files" not in sections(arch_text):
        report.notices.append("architecture.md has no `## Files` section; file coverage not checked")
    listed = {p for t in tasks for p in files_listed(t.body)}
    for path in arch_files:
        if path not in listed:
            report.warn("architecture.md", "files", "%s is in `## Files` but no task lists it" % path)

    # BR/AC coverage and benign paths (REQ-595, advisory).
    brs, acs = requirement_rules(_read(spec))
    rows = [row for t in tasks for row in verification_rows(t.body)]
    cited = {rule for rule, _ in rows}
    benign = {rule for rule, yes in rows if yes}
    if not brs:
        report.notices.append("the REQ has no numbered BR; BR coverage passes trivially")
    for rule in sorted(brs, key=lambda r: int(r.split("-")[1])) + acs:
        if rule not in cited:
            report.warn(rule, "coverage", "no task's `## Verification` block cites %s" % rule)
    for rule in sorted(brs, key=lambda r: int(r.split("-")[1])):
        if DETECTOR_STEM_RE.search(brs[rule]) and rule not in benign:
            report.warn(rule, "benign-path", "describes detection, refusal or a halt, and no row "
                        "for it has `benign_path: yes`")
    report.tasks = len(tasks)
    return report


def render(report):
    head = ("%s (%d blockers, %d warnings)" % (BLOCKED, len(report.blockers), len(report.warnings))
            if report.blockers else
            "%s (%d tasks, %d warnings)" % (PASS, report.tasks, len(report.warnings)))
    out = [head]
    out += ["BLOCKER %s %s: %s" % b for b in report.blockers]
    out += ["WARNING %s %s: %s" % w for w in report.warnings]
    out += ["note: %s" % n for n in report.notices]
    return out


# --------------------------------------------------------------------------- CLI

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise LintError("usage: %s" % message)


def _parser():
    parser = _Parser(prog="task_lint.py", add_help=True,
                     description="REQ-746: the mechanical task checks and the tier check.")
    sub = parser.add_subparsers(dest="verb")
    p_lint = sub.add_parser("lint", help="check a REQ's task set")
    p_lint.add_argument("--spec", required=True, help="the REQ's requirement.md")
    p_tier = sub.add_parser("tier-check", help="spelling variants of Shared Contracts values")
    p_tier.add_argument("--root", required=True, help="the worktree whose branch is checked")
    p_tier.add_argument("--spec", required=True, help="the REQ's requirement.md")
    p_tier.add_argument("--integration-branch", required=True, help="the branch the REQ integrates into")
    return parser, sub


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser, sub = _parser()
    prefix = ERROR
    try:
        if argv and argv[0] in sub.choices and argv[0] != "lint":
            prefix = "%s: error" % argv[0]
        args = parser.parse_args(argv)
        if args.verb == "lint":
            report = lint(args.spec)
            print("\n".join(render(report)))
            return 1 if report.blockers else 0
        if args.verb in VERBS:
            return VERBS[args.verb](args)
        raise LintError("usage: task_lint.py {lint,%s} …" % ",".join(sorted(VERBS)))
    except LintError as exc:
        print("%s — %s" % (prefix, exc))
        return 2


#: Further verbs register here: name -> handler(args).
VERBS = {}


# --------------------------------------------------------------------------- tier check

TIER_PASS, TIER_BLOCKED, TIER_ERROR = "tier-check: pass", "tier-check: blocked", "tier-check: error"
#: Lines under the spec directory quote contract values and their wrong spellings as
#: documentation; the scan never reads them (BR-8).
SKIP_PREFIX = ".adlc/specs/"
QUOTES = "\"'`"
#: An advisory near miss needs a value at least this long once normalised: at distance 2,
#: every short literal is "near" a short value.
NEAR_MIN_LEN = 6
NEAR_DISTANCE = 2
MAX_LITERAL = 80
HUNK_RE = re.compile(r"^@@ -[0-9]+(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@")
#: The one-letter escapes of a C-quoted path, as git writes them.
QUOTED_CHARS = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13}


def literals(line):
    """The text between each matching pair of ``"``, ``'`` or backticks on one line, left to
    right and non-overlapping. An opening quote with no partner on the line is skipped."""
    out, i, n = [], 0, len(line)
    while i < n:
        ch = line[i]
        if ch in QUOTES:
            end = line.find(ch, i + 1)
            if end == -1:
                i += 1
                continue
            if end > i + 1:
                out.append(line[i + 1:end])
            i = end + 1
            continue
        i += 1
    return out


def norm(text):
    """Lowercase, drop ``-``, ``_`` and spaces, then one trailing ``s`` (BR-8)."""
    out = re.sub(r"[-_ ]", "", text.lower())
    return out[:-1] if out.endswith("s") else out


def distance(a, b):
    """Levenshtein distance."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _git(root, *args):
    proc = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True)
    if proc.returncode != 0:
        raise LintError("git %s failed: %s" % (args[0], (proc.stderr.strip().splitlines() or ["?"])[-1]))
    return proc.stdout


def _diff_path(target):
    """The repository path a ``+++ `` header names, or None for ``/dev/null``. Git appends a
    tab to a path holding a space, and C-quotes one holding a quote, a backslash, a control
    character or (by default) a byte outside ASCII, which it writes as three octal digits."""
    if target.endswith("\t"):
        target = target[:-1]
    if len(target) >= 2 and target.startswith('"') and target.endswith('"'):
        body, raw, i = target[1:-1], bytearray(), 0
        while i < len(body):
            if body[i] == "\\" and i + 1 < len(body):
                octal = body[i + 1:i + 4]
                if re.match(r"^[0-7]{3}$", octal):
                    raw.append(int(octal, 8))
                    i += 4
                    continue
                esc = body[i + 1]
                raw += bytes([QUOTED_CHARS[esc]]) if esc in QUOTED_CHARS else esc.encode("utf-8")
                i += 2
                continue
            raw += body[i].encode("utf-8")
            i += 1
        target = raw.decode("utf-8", "replace")
    return target[2:] if target.startswith("b/") else None


def added_lines(root, integration_branch):
    """``[(path, line_number, text)]`` for every line the branch added since its merge-base
    with ``origin/<integration_branch>``, committed changes only.

    A hunk's lines are counted off its header, so an added line whose text begins ``++ `` (or
    a removed one beginning ``-- ``) is read as content, never as the next file's header."""
    base = _git(root, "merge-base", "origin/%s" % integration_branch, "HEAD").strip()
    diff = _git(root, "diff", "--unified=0", "--no-color", "--no-ext-diff", base, "HEAD")
    out, path, number, old_left, new_left = [], None, 0, 0, 0
    for line in diff.split("\n"):
        if old_left or new_left:
            if line.startswith("+") and new_left:
                if path is not None:
                    out.append((path, number, line[1:]))
                number += 1
                new_left -= 1
                continue
            if line.startswith("-") and old_left:
                old_left -= 1
                continue
            if line.startswith("\\"):  # "\ No newline at end of file"
                continue
            old_left = new_left = 0
        if line.startswith("diff "):
            path = None
            continue
        if line.startswith("+++ "):
            path = _diff_path(line[4:])
            continue
        match = HUNK_RE.match(line)
        if match:
            old_left = int(match.group(1) or 1)
            number = int(match.group(2))
            new_left = int(match.group(3) or 1)
    return out


def tier_check(root, spec, integration_branch):
    """``(variants, advisories, scanned_literals, scanned_files)``; raises :class:`LintError`."""
    spec_dir, _, _ = resolve(spec)
    if not os.path.isdir(root):
        raise LintError("no worktree at %s" % root)
    arch_path = os.path.join(spec_dir, "architecture.md")
    arch_text = _read(arch_path) if os.path.isfile(arch_path) else ""
    _, contracts, problems = parse_contracts(arch_text)
    if problems:
        raise LintError("Shared Contracts does not parse (architecture.md:%d %s); run `task_lint.py lint`"
                        % problems[0])
    exact = {v for c in contracts.values() for v in c.values}
    # Files a contract's producer and consumer tasks list, for the advisory near misses.
    near_files = {}
    tasks_dir = os.path.join(spec_dir, "tasks")
    if contracts and os.path.isdir(tasks_dir):
        scratch = Report()
        files_by_task = {}
        for name in sorted(os.listdir(tasks_dir)):
            match = TASK_FILE_RE.match(name)
            if match:
                task = read_task(os.path.join(tasks_dir, name), scratch)
                if task is not None:
                    files_by_task[match.group(1)] = files_listed(task.body)
        for contract in contracts.values():
            for tid in contract.tasks:
                for path in files_by_task.get(tid, ()):
                    near_files.setdefault(path, []).append(contract)
    variants, advisories, scanned, files = [], [], 0, set()
    lines = added_lines(root, integration_branch)
    for path, number, text in lines:
        if path.startswith(SKIP_PREFIX):
            continue
        files.add(path)
        for lit in literals(text):
            if len(lit) > MAX_LITERAL:
                continue
            scanned += 1
            if lit in exact:
                continue
            key = norm(lit)
            if not key:
                continue
            hit = None
            for contract in contracts.values():
                for value in contract.values:
                    if norm(value) == key:
                        hit = (contract, value)
                        break
                if hit:
                    break
            if hit:
                variants.append('VARIANT %s:%d "%s" is a variant of %s value "%s"'
                                % (path, number, lit, hit[0].name, hit[1]))
                continue
            for contract in near_files.get(path, ()):
                for value in contract.values:
                    nv = norm(value)
                    if len(nv) >= NEAR_MIN_LEN and abs(len(nv) - len(key)) <= NEAR_DISTANCE \
                            and distance(nv, key) <= NEAR_DISTANCE:
                        advisories.append('ADVISORY %s:%d "%s" is near %s value "%s"'
                                          % (path, number, lit, contract.name, value))
                        break
    return variants, list(dict.fromkeys(advisories)), scanned, len(files)


def _cmd_tier_check(args):
    try:
        variants, advisories, scanned, files = tier_check(args.root, args.spec, args.integration_branch)
    except LintError as exc:
        print("%s — %s" % (TIER_ERROR, exc))
        return 2
    if variants:
        print("%s (%d variants)" % (TIER_BLOCKED, len(variants)))
    else:
        print("%s (%d literals in %d files)" % (TIER_PASS, scanned, files))
    for line in variants + advisories:
        print(line)
    return 1 if variants else 0


VERBS["tier-check"] = _cmd_tier_check


if __name__ == "__main__":
    sys.exit(main())
