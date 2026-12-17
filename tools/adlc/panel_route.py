#!/usr/bin/env python3
"""The Phase-5 panel router (REQ-745).

Decides, from the diff alone, which Phase-5 reviewers run, and is the one writer of
``verify.panel`` in the primary-path ``pipeline-state.json``. The model never decides a
skip (BR-1): the pipeline text runs a fence and dispatches what this prints::

    panel_route.py route      --root WT --base REV --state FILE --repo-id ID
                              [--touched-repos N] [--candidate-dim DIM]...
                              [--inline] [--json]
    panel_route.py record-all --state FILE --repo-id ID --reason TEXT
                              [--inline] [--rerouted]
    panel_route.py reroute    --root WT --base REV --state FILE --repo-id ID
                              [--touched-repos N] [--candidate-dim DIM]...
                              [--inline] [--json]
    panel_route.py check      --root WT --base REV --state FILE --repo-id ID
                              [--touched-repos N] [--candidate-dim DIM]...
    panel_route.py ran        --state FILE --repo-id ID --agent AGENT [--agent AGENT]...
    panel_route.py pr-section --state FILE
    panel_route.py replay     --panel FILE... --root R --base REV --head REV

(each run as ``python3 -E tools/adlc/panel_route.py``).

``route`` routes ``merge-base(REV, HEAD)..HEAD`` of ``WT``, replaces the repo's six
``verify.panel`` entries in one atomic write, then prints one line per member in panel
order: ``dispatch <agent> <model>`` or ``skip <agent> <rule>: <reason>`` (``--json``: one
object line instead). Exit 0 on a route, 2 on a usage or I/O error, with nothing written:
the caller then runs ``record-all``, which writes the whole panel dispatched.

``reroute`` turns every recorded skip the current diff now routes to into a dispatch
(``rerouted: true``), never the reverse; with nothing recorded for the repo it routes
afresh and marks each routable reviewer it dispatches ``rerouted: true``. A rewrite
(``route``, ``record-all``) never erases a ``rerouted`` mark or its ``ran``. ``ran``
records that a re-routed reviewer ran (``ran: true``), an attestation the caller makes.
``check`` writes nothing and exits 1 with one line per problem: uncommitted changes in the
work tree (files the pipeline writes do not count), an ambiguous base, a stale skip
(``panel check: <repo> <agent> skipped by <rule> no longer holds``) or a rerouted reviewer
not recorded as run. ``replay`` routes a recorded panel run's diff and lists each upheld
finding raised only by skipped reviewers (``lost …``, exit 1), then each rule's fire count
(BR-13).

Fail toward dispatch (ADR-4): an unclassified path, a change to ``.adlc/config.yml`` or a
``.gitattributes``, an empty diff, uncommitted changes in the work tree, an ambiguous base,
a config that does not parse, a git read that fails or anything nobody planned for
dispatches every reviewer. reflector and correctness-reviewer are never routable (BR-2).

Where the code and inputs come from (BR-9, LESSON-718): the fence runs the installed
toolkit's copy. When the tree under review is itself a toolkit (``HEAD`` holds this file),
the installed copy executes the router as committed at ``--base`` instead (one hop: the
``_ADLC_BASE_LOADED`` global it is handed stops a second; ``ADLC_PANEL_ROUTE_BASE_LOADED=1``
is set only while it runs, for a base copy that knows only that), and a base without a
router, or one that fails, prints nothing or returns no exit code, dispatches everyone.
``harness_yaml`` and ``lane_check`` are loaded by path from the installed copy's
directory, never from ``sys.path``; ``.adlc/config.yml`` and ``.gitattributes`` are read
at the base revision, never from the worktree. Standard library only; every git call is a
list argv with ``-C <root>``, never a shell.
"""

import argparse
import datetime
import fnmatch
import importlib.util
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile

#: The installed copy's directory. A base-revision copy executed by the installed one
#: (BR-9) is handed it as ``_ADLC_INSTALL_DIR`` so it loads its helpers from there.
HERE = globals().get("_ADLC_INSTALL_DIR") or os.path.dirname(os.path.realpath(__file__))
TOOLKIT_ROOT = os.path.dirname(os.path.dirname(HERE))
SELF_RELPATH = "tools/adlc/panel_route.py"
BASE_LOADED_ENV = "ADLC_PANEL_ROUTE_BASE_LOADED"
#: The re-entry guard handed to a base-revision copy in its exec namespace. An inherited
#: ``ADLC_PANEL_ROUTE_BASE_LOADED`` is never honoured: a caller's environment cannot turn
#: the hop off (P11).
BASE_LOADED_GLOBAL = "_ADLC_BASE_LOADED"
#: How much of an agent file is read for its ``model:`` front matter.
AGENT_HEAD_BYTES = 8192

EXIT_OK, EXIT_LISTED, EXIT_USAGE = 0, 1, 2

# --- the panel (contract.md, pinned) -----------------------------------------

PANEL = ("reflector", "correctness-reviewer", "quality-reviewer", "architecture-reviewer",
         "test-auditor", "security-auditor")
ROUTABLE = ("quality-reviewer", "architecture-reviewer", "test-auditor", "security-auditor")
DIMENSIONS = {"reflector": "reflector", "correctness-reviewer": "correctness",
              "quality-reviewer": "quality", "architecture-reviewer": "architecture",
              "test-auditor": "test-coverage", "security-auditor": "security"}
AGENT_OF_DIM = {dim: agent for agent, dim in DIMENSIONS.items()}

RULES_VERSION = 1
#: The closed rule list: (rule id, the reviewer it may skip). Each predicate is in
#: :func:`decide`; each has a benign and must-fire test (LESSON-906).
RULES = (
    ("security-prose-only", "security-auditor"),
    ("tests-no-testable-source", "test-auditor"),
    ("architecture-single-component", "architecture-reviewer"),
    ("quality-generated-only", "quality-reviewer"),
)

# --- path classes (architecture.md "Facts per changed path") -----------------

PROSE_EXT = (".md", ".markdown", ".txt", ".rst", ".adoc")
CODE_EXT = (".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash", ".zsh", ".rb",
            ".go", ".rs", ".java", ".kt", ".swift", ".c", ".h", ".cc", ".cpp", ".hpp", ".php",
            ".pl", ".ps1", ".lua")
DATA_EXT = (".yml", ".yaml", ".json", ".toml", ".ini", ".cfg", ".xml", ".csv", ".lock")
#: A prose-extension file a build tool executes: code, never prose (matched by basename,
#: case-insensitively).
BUILD_FILES = ("cmakelists.txt",)
#: Dependency manifests on top of lane_check.DEPENDENCY_FILES (basename globs, matched
#: case-insensitively): a file a package tool installs from grants access, never prose.
EXTRA_DEPENDENCY_FILES = ("*requirements*.txt", "*constraints*.txt")
#: Directories whose files a package tool installs from (``pip -r requirements/dev.txt``).
DEPENDENCY_DIRS = ("requirements", "constraints")
INSTRUCTION_FILES = ("agents.md", "agents.override.md", "claude.md", "gemini.md")
#: Markdown under these directories, at any depth, is read by a harness as instructions
#: (``commands/`` holds slash-command prompts), never prose.
HARNESS_DIRS = (".claude", ".codex", ".gemini", ".github", ".cursor", ".agents", "commands")
#: Markdown an agent reads as project context (matched lower-cased): never prose.
CONTEXT_FILES = (".adlc/ethos.md",)
CONTEXT_PREFIXES = (".adlc/context/", ".adlc/knowledge/", "partials/")
#: BR-4: files that grant or configure access, on top of lane_check.DEFAULT_BLOCKED_PATHS
#: and the base's lanes.lite.blocked_paths. Matched case-insensitively.
ACCESS_PATHS = ("templates/permissions.yml", "templates/hooks.yml", "harness/**",
                ".claude/**", "**/.claude/settings*.json", ".github/**", "workflows/**")
#: BR-9: a change to either routes to every reviewer (compared case-insensitively).
INPUT_FILES = (".adlc/config.yml",)
INPUT_BASENAMES = (".gitattributes",)
#: BR-6's public-surface paths.
SURFACE_PATHS = ("agents/**", "templates/**", "proceed/phases-state.md", "**/*.schema.json",
                 "workflows/**")
_SURFACE_LINE_RES = (
    re.compile(r"(?<![\w-])--[A-Za-z][A-Za-z0-9_-]*"),
    re.compile(r"\badd_(?:argument|parser)\("),
    re.compile(r"^(?:async\s+)?def\s+[A-Za-z]"),
    re.compile(r"^\s*export\b"),
    re.compile(r"\bmodule\.exports\b"),
    re.compile(r"^\s*(?:function\s+[A-Za-z_][\w-]*\s*(?:\(\s*\))?|[A-Za-z_][\w-]*\s*\(\s*\))\s*\{"),
    re.compile(r"^\s*(?:function\s+[A-Za-z_][\w-]*|[A-Za-z_][\w-]*\s*\(\s*\))\s*$"),
    re.compile(r"""["'][a-z][a-z0-9]*(?:[A-Z][A-Za-z0-9]*)+["']\s*:"""),
    re.compile(r"""["'][A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+["']\s*:"""),
)
TEST_DIRS = ("tests", "test", "__tests__")
#: The same test-file shapes as git pathspecs, for ``git grep`` at the base (BR-5).
TEST_PATHSPECS = (":(glob,icase)**/tests/**", ":(glob,icase)**/test/**",
                  ":(glob,icase)**/__tests__/**", ":(glob,icase)**/test_*.py",
                  ":(glob,icase)**/*_test.*", ":(glob,icase)**/*.test.*",
                  ":(glob,icase)**/*.spec.*")
GENERATED_ATTRS = ("linguist-generated", "linguist-vendored")

_QUOTE_RE = re.compile(r"^[ \t]*>[ ]?")
_LIST_MARK_RE = re.compile(r"^[ \t]*(?:[-*+]|[0-9]{1,9}[.)])[ \t]+")
_FENCE_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")
#: A control character (C0, DEL, C1) or a Unicode line/paragraph separator: anything that
#: could break or forge a printed line (P10, D2).
_CTRL_RE = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
_ZERO_RE = re.compile(r"^0+$")
_MODEL_RE = re.compile(r"^model:\s*['\"]?([A-Za-z0-9_.:\-/\[\]]+)['\"]?\s*(?:#.*)?$")


class UsageError(Exception):
    pass


class RouteError(Exception):
    """A fact the route needs could not be read: the route dispatches everyone (ADR-4)."""


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _esc(text):
    """``text`` with every :data:`_CTRL_RE` character written as ``\\xNN`` (``\\uNNNN``
    above U+00FF): a path or reason never breaks a printed line (P10)."""
    return _CTRL_RE.sub(lambda m: ("\\x%02x" if ord(m.group()) <= 0xff else "\\u%04x")
                        % ord(m.group()), str(text))


def _say(line):
    print(_esc(line))


def _warn(lines):
    for line in lines:
        print(_esc(line), file=sys.stderr)


# --- helpers loaded by path from the installed copy ---------------------------

_MODULES = {}


def _sibling(name):
    """``tools/adlc/<name>.py`` beside the installed copy, executed by path, never on
    ``sys.path`` and never registered in ``sys.modules``. Raises :class:`RouteError`."""
    if name in _MODULES:
        return _MODULES[name]
    path = os.path.join(HERE, name + ".py")
    try:
        spec = importlib.util.spec_from_file_location("_adlc_panel_route_" + name, path)
        if spec is None or spec.loader is None or not os.path.isfile(path):
            raise RouteError("%s not found beside the router (%s)" % (name, path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except RouteError:
        raise
    except Exception as exc:  # a helper that does not load is a dispatch, never a skip
        raise RouteError("%s could not be loaded: %s: %s" % (name, type(exc).__name__, exc))
    _MODULES[name] = module
    return module


# --- git ----------------------------------------------------------------------

_GIT_OPTS = ("--no-replace-objects", "--no-optional-locks", "-c", "core.fsmonitor=false",
             "-c", "core.quotePath=false")


_ENV_NOTED = []


def _git_env():
    try:
        return _sibling("lane_check")._git_env()
    except Exception as exc:
        if not _ENV_NOTED:
            _ENV_NOTED.append(True)
            _warn(["panel route: lane_check._git_env could not be loaded (%s); git runs with "
                   "the inherited environment" % exc])
        return None


def _git(root, *args, env_extra=None):
    """``(rc, stdout bytes, stderr text)``; never raises on a non-zero exit."""
    env = _git_env()
    if env_extra:
        env = dict(os.environ if env is None else env)
        env.update(env_extra)
    try:
        proc = subprocess.run(["git", *_GIT_OPTS, "-C", root, *args], stdin=subprocess.DEVNULL,
                              capture_output=True, env=env)
    except (OSError, ValueError) as exc:
        return 127, b"", str(exc)
    return proc.returncode, proc.stdout, proc.stderr.decode("utf-8", "replace")


def _git_ok(root, *args, what):
    rc, out, err = _git(root, *args)
    if rc != 0:
        last = err.strip().splitlines()[-1] if err.strip() else "git exit %d" % rc
        raise RouteError("%s failed: %s" % (what, last))
    return out


def _text(raw):
    return raw.decode("utf-8", "surrogateescape")


def repo_root(root):
    rc, out, _ = _git(root, "rev-parse", "--show-toplevel")
    if rc != 0 or not out.strip():
        raise UsageError("--root is not a git work tree: %r" % (root,))
    return os.path.realpath(_text(out).strip())


def resolve(root, ref, flag="--base"):
    if not ref or ref.startswith("-"):
        raise UsageError("%s is not a usable revision: %r" % (flag, ref))
    rc, out, _ = _git(root, "rev-parse", "--verify", "-q", "--end-of-options", ref + "^{commit}")
    sha = _text(out).strip()
    if rc != 0 or not _SHA_RE.match(sha):
        raise UsageError("%s does not name a commit in %s: %r" % (flag, root, ref))
    return sha


_REV_NAME_RE = re.compile(r"^((?:[^~^:@]|@(?!\{))+)(.*)$", re.S)
_REF_KINDS = ("refs/heads/", "refs/remotes/", "refs/tags/")


def resolve_base(root, ref):
    """``(sha, None)``, or ``(None, reason)`` when ``ref``'s name is ambiguous (P2).

    A ``<remote>/<branch>`` name with that remote configured resolves to
    ``refs/remotes/<remote>/<branch>`` only, never a local branch of the same name; any
    other short name must be at most one of ``refs/heads/``, ``refs/remotes/`` and
    ``refs/tags/``. A full ref, a sha or ``HEAD`` resolves as given.
    """
    if not ref or ref.startswith("-"):
        raise UsageError("--base is not a usable revision: %r" % (ref,))
    m = _REV_NAME_RE.match(ref)
    if not m or m.group(1).startswith("refs/") or m.group(1) == "HEAD":
        return resolve(root, ref), None
    name, suffix = m.group(1), m.group(2)
    rc, out, err = _git(root, "for-each-ref", "--format=%(refname)",
                        *(kind + name for kind in _REF_KINDS))
    if rc != 0:
        raise UsageError("the refs named %r could not be listed: %s" % (name, err.strip()))
    refs = {r for r in _text(out).splitlines() if r in {kind + name for kind in _REF_KINDS}}
    rc, out, err = _git(root, "remote")
    if rc != 0:
        raise UsageError("the remotes could not be listed: %s" % err.strip())
    remote = any(name.startswith(r + "/") for r in _text(out).split())
    ambiguous = "base %s is ambiguous" % ref
    if remote and "refs/remotes/" + name in refs:
        full = "refs/remotes/" + name
    elif remote and refs:
        return None, ambiguous  # a local branch or tag shaped like a remote branch
    elif len(refs) > 1:
        return None, ambiguous
    elif refs:
        full = next(iter(refs))
    else:
        full = name  # a sha, or a name git resolves without a branch, remote or tag
    return resolve(root, full + suffix), None


#: Why ``route`` dispatches everyone on a dirty work tree (P3, contract item 3).
DIRTY_REASON = "uncommitted changes in the work tree (commit before routing)"


#: Files the pipeline itself writes while a REQ runs (D1): never "uncommitted changes".
#: Matched case-sensitively against the repo-relative path (the toolkit writes these
#: names); ``*`` is one path segment.
PIPELINE_OWNED = (".adlc/specs/*/pipeline-state.json", ".adlc/specs/*/arbiter-*.json",
                  ".adlc/specs/*/adversary-*.json", ".adlc/specs/*/innovate-*.json")
PIPELINE_OWNED_DIRS = (".adlc/.session/",)


def _state_relpath(root, state):
    """``state``'s path relative to ``root`` when it lies under it, else ``None``."""
    if not state:
        return None
    rel = os.path.relpath(os.path.realpath(os.path.abspath(state)), root)
    if rel == os.curdir or rel == os.pardir or rel.startswith(os.pardir + os.sep) \
            or os.path.isabs(rel):
        return None
    return rel.replace(os.sep, "/")


def pipeline_owned(path, state_rel=None):
    """True for a path the pipeline writes (:data:`PIPELINE_OWNED`, ``.adlc/.session/**``
    and the ``--state`` file itself), which the dirty-tree test ignores (D1)."""
    if path == state_rel or path.startswith(PIPELINE_OWNED_DIRS):
        return True
    segs = path.split("/")
    for pattern in PIPELINE_OWNED:
        want = pattern.split("/")
        if len(segs) == len(want) and all(fnmatch.fnmatchcase(s, w) and (w != "*" or s)
                                          for s, w in zip(segs, want)):
            return True
    return False


def work_tree_problem(root, state=None):
    """``None`` when ``git status`` sees nothing to commit (ignored files and the files
    :func:`pipeline_owned` names do not count), else the ``panel check`` problem text."""
    rc, out, err = _git(root, "status", "--porcelain", "-z", "--no-renames",
                        "--untracked-files=all")
    if rc != 0:
        return "the work tree status could not be read (%s)" % (err.strip().splitlines() or
                                                                   ["git exit %d" % rc])[-1]
    state_rel = _state_relpath(root, state)
    toks = [t for t in out.split(b"\0")]
    i = 0
    while i < len(toks):
        tok = toks[i]
        i += 1
        if not tok:
            continue
        paths = [tok[3:]]
        if tok[:1] in (b"R", b"C") or tok[1:2] in (b"R", b"C"):
            paths.append(toks[i] if i < len(toks) else b"")  # the record's source path
            i += 1
        if len(tok) < 4 or not all(p and pipeline_owned(_text(p), state_rel) for p in paths):
            return "the work tree has uncommitted changes"
    return None


def merge_base(root, a, b):
    rc, out, _ = _git(root, "merge-base", a, b)
    sha = _text(out).strip()
    if rc != 0 or not _SHA_RE.match(sha):
        raise UsageError("no merge-base of %s and %s" % (a[:12], b[:12]))
    return sha


# --- the diff -------------------------------------------------------------------

class Change(object):
    __slots__ = ("path", "old_mode", "new_mode", "old_oid", "new_oid", "status")

    def __init__(self, path, old_mode, new_mode, old_oid, new_oid, status):
        self.path, self.old_mode, self.new_mode = path, old_mode, new_mode
        self.old_oid, self.new_oid, self.status = old_oid, new_oid, status


def parse_raw(out):
    """:class:`Change` per record of ``git diff --raw -z --no-renames``."""
    tokens = out.split(b"\0")
    if tokens and tokens[-1] == b"":
        tokens.pop()
    changes, i = [], 0
    while i < len(tokens):
        head = tokens[i]
        fields = head[1:].split(b" ") if head.startswith(b":") else []
        if len(fields) != 5 or i + 1 >= len(tokens) or not tokens[i + 1]:
            raise RouteError("unexpected git diff --raw record %r" % _text(head[:80]))
        if fields[4][:1] in (b"R", b"C"):
            raise RouteError("a rename record in a --no-renames diff")
        old_mode, new_mode, old_oid, new_oid = (_text(f) for f in fields[:4])
        changes.append(Change(_text(tokens[i + 1]), old_mode, new_mode,
                              None if _ZERO_RE.match(old_oid) else old_oid,
                              None if _ZERO_RE.match(new_oid) else new_oid, _text(fields[4])))
        i += 2
    return changes


def parse_hunks(patch):
    """``(binary, removed old line numbers, added new line numbers, changed line texts)``."""
    binary = False
    removed, added, texts = set(), set(), []
    old_no = new_no = 0
    in_hunk = False
    for line in patch.split("\n"):
        if line.startswith("@@"):
            m = _HUNK_RE.match(line)
            if not m:
                raise RouteError("unexpected hunk header %r" % line[:80])
            old_no, new_no = int(m.group(1)), int(m.group(3))
            in_hunk = True
            continue
        if not in_hunk:
            if line.startswith("Binary files ") or line.startswith("GIT binary patch"):
                binary = True
            continue
        if line.startswith("-"):
            removed.add(old_no)
            texts.append(line[1:])
            old_no += 1
        elif line.startswith("+"):
            added.add(new_no)
            texts.append(line[1:])
            new_no += 1
        elif line.startswith("\\"):
            continue
        elif line.startswith("diff --git "):
            in_hunk = False
    return binary, removed, added, texts


def _fence_opener(line):
    """``(quote depth, column, marker)`` when ``line`` opens a fence, else ``None``.

    Blockquote markers and list-item markers are stripped first, in any order and any
    indentation (``> ```sh``, ``1. ```sh``, ``- > ~~~``), so every fence a renderer would
    show opens one here; one it would not (an indented code block) may open one too: the
    over-count only dispatches. A backtick fence's info string holds no backtick
    (CommonMark): ```` ```x``` is inline code. ```` opens nothing.
    """
    exp = line.expandtabs(4)
    rest, depth = exp, 0
    while True:
        m = _QUOTE_RE.match(rest)
        if m:
            depth += 1
            rest = rest[m.end():]
            continue
        m = _LIST_MARK_RE.match(rest)
        if m:
            rest = rest[m.end():]
            continue
        break
    body = rest.lstrip(" \t")
    m = _FENCE_RE.match(body)
    if not m or (m.group(1)[0] == "`" and "`" in m.group(2)):
        return None
    return depth, len(exp) - len(body), m.group(1)


def _fence_closes(line, depth, column, marker):
    """True only for a line that certainly closes the fence: the same blockquote depth,
    the same column, and a run of the marker at least as long. Anything less certain keeps
    the fence open (an unclosed fence runs to the end: the over-count only dispatches)."""
    exp = line.expandtabs(4)
    rest, d = exp, 0
    while True:
        m = _QUOTE_RE.match(rest)
        if not m:
            break
        d += 1
        rest = rest[m.end():]
    body = rest.lstrip(" \t")
    if d != depth or len(exp) - len(body) != column:
        return False
    run = body.rstrip(" \t\r")
    return len(run) >= len(marker) and set(run) == {marker[0]}


def _strip_bom(text):
    return text[1:] if text.startswith("\ufeff") else text


def fence_lines(text):
    """Line numbers (1-based) inside a fenced block, delimiters included."""
    inside, lines = None, set()
    for no, line in enumerate(_strip_bom(text).split("\n"), 1):
        if inside is None:
            inside = _fence_opener(line)
            if inside is not None:
                lines.add(no)
        else:
            lines.add(no)
            if _fence_closes(line, *inside):
                inside = None
    return lines


def frontmatter_lines(text):
    """Line numbers of a leading ``---`` front matter, delimiters included; an unclosed
    one runs to the end of the file. A leading byte-order mark is skipped."""
    rows = _strip_bom(text).split("\n")
    if not rows or rows[0].rstrip() != "---":
        return set()
    for no, line in enumerate(rows[1:], 2):
        if line.rstrip() in ("---", "..."):
            return set(range(1, no + 1))
    return set(range(1, len(rows) + 1))


# --- facts ------------------------------------------------------------------------

class Inputs(object):
    """The project inputs read at the base revision (BR-9)."""

    def __init__(self):
        self.blocked_paths = ()
        self.dispatch = set()        # proceed.panel.dispatch (BR-12): narrows only
        self.refusals = []           # stderr lines naming a refused entry
        self.everyone = None         # a reason to dispatch everyone (an unreadable config)


def read_inputs(root, base_sha, base_label):
    lane = _sibling("lane_check")
    yaml = _sibling("harness_yaml")
    inputs = Inputs()
    label = "%s:.adlc/config.yml" % base_label
    try:
        data = lane.read_base_config(root, base_sha, label)
    except Exception as exc:
        inputs.everyone = "the config at the base cannot be read (%s)" % exc
        return inputs
    if data is None:
        return inputs
    try:
        doc = yaml.loads(data.decode("utf-8"), label)
    except Exception as exc:
        inputs.everyone = "the config at the base does not parse (%s)" % exc
        return inputs
    if doc is None:
        return inputs
    if not isinstance(doc, dict):
        inputs.everyone = "the config at the base is not a mapping"
        return inputs
    lanes = doc.get("lanes")
    lite = lanes.get("lite") if isinstance(lanes, dict) else None
    blocked = lite.get("blocked_paths") if isinstance(lite, dict) else None
    if blocked is not None:
        if not isinstance(blocked, list) or not all(isinstance(p, str) for p in blocked):
            inputs.everyone = "lanes.lite.blocked_paths at the base is not a list of paths"
            return inputs
        inputs.blocked_paths = tuple(p for p in blocked if p)
    proceed = doc.get("proceed")
    panel = proceed.get("panel") if isinstance(proceed, dict) else None
    if panel is None or panel == "":
        return inputs
    refusal = ("panel route: refused proceed.panel.%s: the config may only add reviewers "
               "(BR-12); the shipped rules apply")
    if not isinstance(panel, dict):
        inputs.refusals.append(refusal % "(not a mapping)")
        inputs.dispatch = set(ROUTABLE)  # a narrowing entry it may hold is never lost
        return inputs
    for key in panel:
        if key != "dispatch":
            inputs.refusals.append(refusal % key)
    wanted = panel.get("dispatch")
    if wanted is None or wanted == "":
        return inputs
    if isinstance(wanted, str):
        wanted = [wanted]
    if not isinstance(wanted, list):
        inputs.refusals.append(refusal % "dispatch (not a list of reviewers)")
        inputs.dispatch = set(ROUTABLE)
        return inputs
    for name in wanted:
        if isinstance(name, str) and name in ROUTABLE:
            inputs.dispatch.add(name)
        else:
            inputs.refusals.append(refusal % ("dispatch entry %r: not one of %s"
                                              % (name, ", ".join(ROUTABLE))))
    return inputs


def _match(path, patterns):
    lane = _sibling("lane_check")
    return any(lane.glob_match(path, p, ignore_case=True) for p in patterns)


def _blob(root, oid, cache):
    if oid not in cache:
        cache[oid] = _text(_git_ok(root, "cat-file", "blob", oid, what="reading blob %s" % oid[:12]))
    return cache[oid]


def _skill_dirs(root, revs, path, cache):
    """True when the file's directory, or any directory above it, holds a ``SKILL.md`` at
    either revision (a skill's companions and ``references/``; over-broad dispatches)."""
    parts = path.split("/")[:-1]
    for depth in range(len(parts), -1, -1):
        d = "/".join(parts[:depth])
        key = (d,)
        if key not in cache:
            name = (d + "/SKILL.md") if d else "SKILL.md"
            cache[key] = any(_git(root, "cat-file", "-e", "%s:%s" % (r, name))[0] == 0 for r in revs)
        if cache[key]:
            return True
    return False


def is_test_file(path):
    segs = path.lower().split("/")
    base = segs[-1]
    if any(s in TEST_DIRS for s in segs[:-1]):
        return True
    return (base.startswith("test_") and base.endswith(".py")) or "_test." in base \
        or ".test." in base or ".spec." in base


def is_dependency(path):
    """A dependency manifest or lockfile (lane_check's list plus
    :data:`EXTRA_DEPENDENCY_FILES`, by basename, case-insensitively), or a file under a
    ``requirements/`` or ``constraints/`` directory: a package tool installs from it (P1)."""
    segs = path.lower().split("/")
    names = tuple(_sibling("lane_check").DEPENDENCY_FILES) + EXTRA_DEPENDENCY_FILES
    return any(fnmatch.fnmatchcase(segs[-1], n.lower()) for n in names) \
        or any(s in DEPENDENCY_DIRS for s in segs[:-1])


def is_context_md(path):
    """``.adlc/ETHOS.md``, ``.adlc/context/**``, ``.adlc/knowledge/**`` and
    ``partials/**``: text an agent reads as project instructions (P17)."""
    low = path.lower()
    return low in CONTEXT_FILES or low.startswith(CONTEXT_PREFIXES)


def is_instruction(path):
    low = path.lower()
    base = posixpath.basename(low)
    return base in INSTRUCTION_FILES or low == ".github/copilot-instructions.md" \
        or base.endswith(".instructions.md")


def classify(root, ch, revs, blobs, skill_cache, binary):
    """``code`` | ``prose`` | ``harness-md`` | ``data`` | ``unclassified``."""
    if _CTRL_RE.search(ch.path):
        return "unclassified"  # P10: a control character in a path is nobody's plan
    modes = {ch.old_mode, ch.new_mode} - {"000000"}
    if modes & {"120000", "160000"} or binary or not modes <= {"100644", "100755"}:
        return "unclassified"
    low = ch.path.lower()
    ext = posixpath.splitext(low)[1]
    if "100755" in modes:
        return "code"
    for oid in (ch.old_oid, ch.new_oid):  # a shebang on either side (P29)
        if oid and _strip_bom(_blob(root, oid, blobs)).startswith("#!"):
            return "code"
    segs = low.split("/")
    if ext in PROSE_EXT:
        # P1: a build file or a dependency manifest with a prose extension is never prose.
        if segs[-1] in BUILD_FILES:
            return "code"
        if is_dependency(ch.path):
            return "data"
        # BR-4's exclusions: text a harness reads as instructions is never prose.
        if segs[-1] == "skill.md" or "agents" in segs[:-1] \
                or is_instruction(ch.path) or is_context_md(ch.path) \
                or any(s in HARNESS_DIRS for s in segs[:-1]) \
                or _skill_dirs(root, revs, ch.path, skill_cache):
            return "harness-md"
        return "prose"
    if ext in CODE_EXT:
        return "code"
    if ext in DATA_EXT:
        return "data"
    return "unclassified"


def named_by_test(root, base_sha, path):
    """BR-5: the path, or its file name with its parent directory's name, appears in a test
    file at the base. A git failure counts as named (the route dispatches)."""

    def grep(needle, specs):
        rc, out, _ = _git(root, "grep", "-F", "-l", "-z", "--no-color", "-e", needle, base_sha,
                          "--", *specs)
        if rc == 1:
            return []
        if rc != 0:
            return None
        prefix = base_sha + ":"
        return [_text(n)[len(prefix):] if _text(n).startswith(prefix) else _text(n)
                for n in out.split(b"\0") if n]

    hits = grep(path, TEST_PATHSPECS)
    if hits is None or hits:
        return True
    name = posixpath.basename(path)
    parent = posixpath.basename(posixpath.dirname(path))
    hits = grep(name, TEST_PATHSPECS)
    if hits is None:
        return True
    if not hits:
        return False
    if not parent:
        return True
    hits = grep(parent, [":(literal)" + h for h in hits])
    return hits is None or bool(hits)


def generated_paths(root, base_sha, paths, notes):
    """BR-7: the paths ``.gitattributes`` at the base marks linguist-generated or -vendored.

    Only the base's ``.gitattributes`` counts: ``core.attributesFile`` and the system file
    are switched off (P18), and a non-empty ``$GIT_DIR/info/attributes``, which the branch's
    checkout can write and git always reads, makes nothing generated. Every failure makes
    nothing generated, so quality-reviewer runs; each appends a line to ``notes``."""
    if not paths:
        return set()
    rc, out, _ = _git(root, "rev-parse", "--git-path", "info/attributes")
    info = os.path.join(root, _text(out).strip()) if rc == 0 and out.strip() else None
    try:
        local = info is None or os.path.getsize(info) > 0
    except OSError:
        local = False  # absent
    if local:
        notes.append("panel route: quality-reviewer dispatched: %s is not empty or cannot "
                     "be found, so no attribute at the base is trusted"
                     % (info or "$GIT_DIR/info/attributes"))
        return set()
    rc, out, err = _git(root, "-c", "core.attributesFile=" + os.devnull, "check-attr",
                        "--source=" + base_sha, "-z", *GENERATED_ATTRS, "--", *paths,
                        env_extra={"GIT_ATTR_NOSYSTEM": "1"})
    if rc != 0:
        last = (err.strip().splitlines() or ["git exit %d" % rc])[-1]
        why = "git check-attr --source is unsupported (git < 2.40)" \
            if "unknown option" in err or "usage:" in err \
            else "git check-attr failed (%s)" % last
        notes.append("panel route: quality-reviewer dispatched: %s, so no path counts as "
                     "generated" % why)
        return set()  # unknown: nothing is generated, so quality-reviewer runs
    toks = out.split(b"\0")
    if toks[-1:] != [b""] or (len(toks) - 1) % 3:
        notes.append("panel route: quality-reviewer dispatched: unexpected git check-attr output")
        return set()
    marked = set()
    for i in range(0, len(toks) - 2, 3):
        path, _attr, value = (_text(t) for t in toks[i:i + 3])
        if value in ("set", "true"):
            marked.add(path)
    return marked


class Facts(object):
    def __init__(self):
        self.paths = []           # dicts: path, cls, fence, frontmatter, test, access, named, ...
        self.everyone = None      # a reason every reviewer is dispatched (precedence)
        self.components = set()
        self.surface = []         # why the public surface changed
        self.generated = set()
        self.notes = []           # stderr lines (a fact read the safe way)


def gather(root, base_sha, head_sha, base_label, inputs):
    facts = Facts()
    mb = merge_base(root, base_sha, head_sha)
    raw = _git_ok(root, "diff", "--raw", "-z", "--no-renames", "--no-color", "--no-ext-diff",
                  "--no-textconv", "--ignore-submodules=none", mb, head_sha, "--", what="git diff --raw")
    changes = parse_raw(raw)
    if not changes:
        facts.everyone = "empty diff against %s" % base_label
        return facts
    lane = _sibling("lane_check")
    access = tuple(lane.DEFAULT_BLOCKED_PATHS) + ACCESS_PATHS + tuple(inputs.blocked_paths)
    blobs, skill_cache, revs = {}, {}, (mb, head_sha)
    for ch in changes:
        low = ch.path.lower()
        if low in INPUT_FILES or posixpath.basename(low) in INPUT_BASENAMES:
            facts.everyone = "%s changed: a project input the rules read at the base (BR-9)" % ch.path
            return facts
        if _CTRL_RE.search(ch.path):
            facts.everyone = "%s is a path with a control character (BR-3)" % ch.path
            return facts
        patch = _text(_git_ok(root, "diff", "-U0", "--no-color", "--no-ext-diff", "--no-textconv",
                              "--no-renames", "--ignore-submodules=none", mb, head_sha, "--",
                              ":(literal)" + ch.path, what="git diff of %s" % ch.path))
        binary, removed, added, texts = parse_hunks(patch)
        cls = classify(root, ch, revs, blobs, skill_cache, binary)
        if cls == "unclassified":
            facts.everyone = "%s is a path no rule classifies (BR-3)" % ch.path
            return facts
        fact = {"path": ch.path, "cls": cls, "fence": False, "frontmatter": False,
                "test": is_test_file(ch.path), "named": False,
                "access": _match(ch.path, access) or is_dependency(ch.path)}
        if posixpath.splitext(low)[1] in PROSE_EXT:
            old = _blob(root, ch.old_oid, blobs) if ch.old_oid else ""
            new = _blob(root, ch.new_oid, blobs) if ch.new_oid else ""
            fact["fence"] = bool(removed & fence_lines(old)) or bool(added & fence_lines(new))
            fact["frontmatter"] = bool(removed & frontmatter_lines(old)) \
                or bool(added & frontmatter_lines(new))
            if cls == "prose":
                fact["named"] = named_by_test(root, base_sha, ch.path)
        facts.components.add(ch.path.split("/")[0])
        if _match(ch.path, SURFACE_PATHS):
            facts.surface.append("%s is a public-surface path" % ch.path)
        for line in texts:
            if any(r.search(line) for r in _SURFACE_LINE_RES):
                facts.surface.append("%s changes a public-surface line" % ch.path)
                break
        facts.paths.append(fact)
    facts.generated = generated_paths(root, base_sha, [f["path"] for f in facts.paths],
                                      facts.notes)
    return facts


# --- the decision --------------------------------------------------------------------

class Route(object):
    """``skips``: {agent: (rule, reason)}; ``everyone``: why nothing was skipped, or None;
    ``problems``: what ``check`` reports before its stale skips (a dirty work tree, an
    ambiguous base)."""

    def __init__(self, skips=None, everyone=None, notes=(), problems=()):
        self.skips = dict(skips or {})
        self.everyone = everyone
        self.notes = list(notes)
        self.problems = list(problems)
        self.fired = [rule for rule, agent in RULES if agent in self.skips
                      and self.skips[agent][0] == rule]

    @classmethod
    def all(cls, reason, notes=(), problems=()):
        return cls({}, everyone=reason, notes=notes, problems=problems)

    def dispatched(self):
        return [a for a in PANEL if a not in self.skips]


def decide(facts, touched_repos):
    """The four rules over gathered facts: ``{agent: (rule, reason)}``."""
    skips = {}
    paths = facts.paths
    n = len(paths)
    all_prose = all(f["cls"] == "prose" for f in paths)
    fenced = [f["path"] for f in paths if f["fence"] or f["frontmatter"]]
    if all_prose and not fenced and not any(f["access"] for f in paths):
        skips["security-auditor"] = (
            "security-prose-only",
            "every changed path is prose (%d file%s), with no fence or front-matter edit and "
            "no file that grants or configures access" % (n, "" if n == 1 else "s"))
    if all_prose and not fenced and not any(f["test"] or f["named"] for f in paths):
        skips["test-auditor"] = (
            "tests-no-testable-source",
            "no source a test could cover and no test file: %d prose file%s that no test "
            "file names at the base" % (n, "" if n == 1 else "s"))
    if len(facts.components) == 1 and not facts.surface and touched_repos == 1:
        skips["architecture-reviewer"] = (
            "architecture-single-component",
            "one component (%s), no public surface added or changed, one repo"
            % next(iter(facts.components)))
    if paths and all(f["path"] in facts.generated for f in paths):
        skips["quality-reviewer"] = (
            "quality-generated-only",
            "every changed path is marked linguist-generated or linguist-vendored at the base")
    return skips


def compute_route(root, base_sha, head_sha, base_label, touched_repos=1, candidate_dims=()):
    """The route of ``merge-base..head``. Every failure dispatches everyone (ADR-4)."""
    notes = []
    try:
        inputs = read_inputs(root, base_sha, base_label)
        notes.extend(inputs.refusals)
        if inputs.everyone:
            return Route.all(inputs.everyone, notes)
        facts = gather(root, base_sha, head_sha, base_label, inputs)
        notes.extend(facts.notes)
        if facts.everyone:
            return Route.all(facts.everyone, notes)
        skips = decide(facts, touched_repos)
    except UsageError:
        raise
    except Exception as exc:  # anything nobody planned for is a dispatch, never a skip
        return Route.all("the route could not be computed (%s: %s)" % (type(exc).__name__, exc),
                         notes)
    route = Route(skips, notes=notes)
    for agent in sorted(inputs.dispatch):
        if agent in route.skips:
            del route.skips[agent]
            route.notes.append("panel route: %s dispatched by proceed.panel.dispatch (BR-12)" % agent)
    for dim in candidate_dims:
        agent = AGENT_OF_DIM.get(dim)
        if agent in route.skips:
            del route.skips[agent]
            route.notes.append("panel route: %s dispatched for a validated pre-pass candidate "
                               "(BR-14)" % agent)
    return route


# --- state --------------------------------------------------------------------------

def read_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError) as exc:
        raise UsageError("the state file could not be read: %s" % exc)
    if not isinstance(state, dict):
        raise UsageError("the state file is not a JSON object")
    verify = state.get("verify")
    if verify is not None and not isinstance(verify, dict):
        raise UsageError("the state's verify is not an object")
    panel = (verify or {}).get("panel")
    if panel is not None and not (isinstance(panel, list) and all(isinstance(e, dict) for e in panel)):
        raise UsageError("the state's verify.panel is not a list of entries")
    return state


def write_state(path, state):
    """Temp file beside ``path`` + ``os.replace``: a reader never sees half a file."""
    path = os.path.abspath(path)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def panel_of(state):
    return list(((state.get("verify") or {}).get("panel")) or [])


def mine_of(state, repo):
    """``repo``'s entries whose ``agent`` is a panel member; any other entry is ignored by
    every reader (D6)."""
    return [e for e in panel_of(state)
            if e.get("repo") == repo and isinstance(e.get("agent"), str) and e["agent"] in PANEL]


def carry_reroutes(old, entries, inline=False):
    """D3: a rewrite never erases a re-route obligation. Each new entry whose agent was
    ``rerouted: true`` in ``old`` keeps ``rerouted`` and ``ran`` as they were, and stays
    dispatched even when the new route would skip it (a reroute is never undone)."""
    was = {e["agent"]: e for e in old if e.get("rerouted") is True}
    for e in entries:
        prior = was.get(e["agent"])
        if prior is None:
            continue
        if e["status"] == "skipped":
            e["status"] = "dispatched"
            e.pop("rule", None)
            e.pop("reason", None)
            e["model"] = agent_model(e["agent"], inline)
        e["rerouted"] = True
        if "ran" in prior:
            e["ran"] = prior["ran"]
        else:
            e.pop("ran", None)
    return entries


def set_repo_entries(state, repo, entries, inline=False):
    """Replace ``repo``'s entries with ``entries``, carrying every re-route obligation
    (:func:`carry_reroutes`)."""
    carry_reroutes(mine_of(state, repo), entries, inline)
    verify = state.get("verify")
    if not isinstance(verify, dict):
        verify = {}
        state["verify"] = verify
    verify["panel"] = [e for e in panel_of(state) if e.get("repo") != repo] + entries


_MODEL_CACHE = {}


def agent_model(agent, inline=False):
    """The agent file's ``model:`` front matter in the installed toolkit, ``inherit`` when
    it has none, ``inline`` for a checklist run inline (BR-8)."""
    if inline:
        return "inline"
    if agent not in PANEL:
        return "inherit"  # D6: never a path built from a name the panel does not hold
    if agent not in _MODEL_CACHE:
        model = "inherit"
        try:
            with open(os.path.join(TOOLKIT_ROOT, "agents", agent + ".md"), encoding="utf-8") as fh:
                rows = fh.read(AGENT_HEAD_BYTES).split("\n")
            if rows and rows[0].strip() == "---":
                for row in rows[1:]:
                    if row.strip() == "---":
                        break
                    m = _MODEL_RE.match(row.strip())
                    if m:
                        model = m.group(1)
                        break
        except OSError:
            pass
        _MODEL_CACHE[agent] = model
    return _MODEL_CACHE[agent]


def entries_for(route, repo, inline):
    at = _now()
    out = []
    for agent in PANEL:
        if agent in route.skips:
            rule, reason = route.skips[agent]
            out.append({"agent": agent, "repo": repo, "status": "skipped", "rule": rule,
                        "reason": reason, "at": at})
        else:
            out.append({"agent": agent, "repo": repo, "status": "dispatched",
                        "model": agent_model(agent, inline), "at": at})
    return out


def _public(entry):
    keys = ("agent", "status", "rule", "reason") if entry["status"] == "skipped" \
        else ("agent", "status", "model")
    return {k: entry[k] for k in keys}


def _line(entry):
    if entry["status"] == "skipped":
        return _esc("skip %s %s: %s" % (entry["agent"], entry["rule"], entry["reason"]))
    return _esc("dispatch %s %s" % (entry["agent"], entry["model"]))


# --- verbs -----------------------------------------------------------------------------

def preflight(args):
    """``(root, base sha or None, forced route or None)`` for route/reroute/check.

    The route is forced to the whole panel, with a ``check`` problem per cause, when the
    work tree has uncommitted or untracked changes (the route reads commits only, P3) or
    the base's name is ambiguous (P2). The installed copy runs this before any base hop.
    """
    root = repo_root(args.root)
    base_sha, ambiguous = resolve_base(root, args.base)
    resolve(root, "HEAD", "HEAD")
    problems, reasons = [], []
    dirty = work_tree_problem(root, getattr(args, "state", None))
    if dirty:
        problems.append(dirty)
        reasons.append(DIRTY_REASON if dirty.endswith("uncommitted changes") else dirty)
    if ambiguous:
        problems.append(ambiguous)
        reasons.append(ambiguous)
    if problems:
        return root, base_sha, Route.all("; ".join(reasons), problems=problems)
    return root, base_sha, None


def _routing(args, forced=None):
    """``(root, route)`` for route/reroute/check; ``forced`` replaces the computed route."""
    if forced is not None:
        return repo_root(args.root), forced
    root, base_sha, pre = preflight(args)
    if pre is not None:
        return root, pre
    head_sha = resolve(root, "HEAD", "HEAD")
    return root, compute_route(root, base_sha, head_sha, args.base, args.touched_repos,
                               [d for d in (getattr(args, "candidate_dim", None) or ()) if d])


def _write(path, state):
    try:
        write_state(path, state)
    except OSError as exc:
        raise UsageError("the state file could not be written: %s" % exc)


def _record_route(args, route, state, rerouted=False):
    """Replace the repo's entries with ``route`` and write the state; the entries. With
    ``rerouted``, every routable reviewer it dispatches is marked ``rerouted: true`` (D4)."""
    entries = entries_for(route, args.repo_id, args.inline)
    if rerouted:
        for e in entries:
            if e["status"] == "dispatched" and e["agent"] in ROUTABLE:
                e["rerouted"] = True
    set_repo_entries(state, args.repo_id, entries, args.inline)
    _write(args.state, state)
    _warn(route.notes)
    if route.everyone:
        _warn(["panel route: %s whole panel dispatched (%s)" % (args.repo_id, route.everyone)])
    return entries


def cmd_route(args, forced=None):
    _, route = _routing(args, forced)
    state = read_state(args.state)
    entries = _record_route(args, route, state)
    if args.json:
        print(json.dumps({"repo": args.repo_id, "entries": [_public(e) for e in entries]}))
    else:
        for e in entries:
            _say(_line(e))
    return EXIT_OK


def cmd_record_all(args):
    state = read_state(args.state)
    mine = mine_of(state, args.repo_id)
    if getattr(args, "rerouted", False) and mine:
        # Contract item 4: a reroute that failed. Every recorded skip is dispatched and
        # marked rerouted (its rule and reason kept); every other entry stays as it is.
        at = _now()
        for e in mine:
            if e.get("status") == "skipped":
                e["status"] = "dispatched"
                e["model"] = agent_model(e.get("agent"), args.inline)
                e["rerouted"] = True
                e["at"] = at
        state["verify"]["panel"] = panel_of(state)
    else:
        set_repo_entries(state, args.repo_id,
                         entries_for(Route.all(args.reason), args.repo_id, args.inline),
                         args.inline)
    _write(args.state, state)
    _say("panel route: %s whole panel dispatched (%s)" % (args.repo_id, args.reason))
    return EXIT_OK


def cmd_reroute(args, forced=None):
    _, route = _routing(args, forced)
    state = read_state(args.state)
    entries = panel_of(state)
    mine = mine_of(state, args.repo_id)
    if not mine:
        # P20/D4: nothing was recorded for this repo, so route it afresh and record that;
        # each routable reviewer it dispatches is a re-route (rerouted: true), which `ran`
        # and `check` then cover. Only those are printed, as for any reroute.
        _warn(["panel route: no verify.panel entries for %s: routed afresh" % args.repo_id])
        fresh = _record_route(args, route, state, rerouted=True)
        flipped = [e for e in fresh if e.get("rerouted") is True]
    else:
        flipped = _flip(args, route, state, entries, mine)
        _warn(route.notes)
        if route.everyone:
            _warn(["panel route: %s whole panel dispatched (%s)"
                   % (args.repo_id, route.everyone)])
    if args.json:
        print(json.dumps({"repo": args.repo_id, "dispatch": [e["agent"] for e in flipped]}))
    elif flipped:
        for e in flipped:
            _say("dispatch %s %s" % (e["agent"], e["model"]))
    else:
        print("reroute: none")
    return EXIT_OK


def _flip(args, route, state, entries, mine):
    """Dispatch (``rerouted: true``) each of ``mine``'s skips ``route`` no longer allows;
    write the state when one flips. The flipped entries."""
    flipped = []
    at = _now()
    for e in mine:
        if e.get("status") == "skipped" and e.get("agent") not in route.skips:
            e["status"] = "dispatched"
            e.pop("rule", None)
            e.pop("reason", None)
            e.pop("ran", None)
            e["model"] = agent_model(e.get("agent"), args.inline)
            e["rerouted"] = True
            e["at"] = at
            flipped.append(e)
    if flipped:
        state["verify"]["panel"] = entries
        _write(args.state, state)
    return flipped


def not_run_lines(state, repo):
    """Contract item 2: a rerouted entry nobody recorded as run (``ran``)."""
    return ["panel check: %s %s rerouted but not recorded as run" % (repo, e["agent"])
            for e in mine_of(state, repo) if e.get("rerouted") and e.get("ran") is not True]


def cmd_check(args, forced=None):
    _, route = _routing(args, forced)
    state = read_state(args.state)
    lines = ["panel check: %s %s" % (args.repo_id, p) for p in route.problems]
    lines += ["panel check: %s %s skipped by %s no longer holds"
              % (args.repo_id, e["agent"], e.get("rule"))
              for e in mine_of(state, args.repo_id)
              if e.get("status") == "skipped" and e["agent"] not in route.skips]
    if not globals().get(BASE_LOADED_GLOBAL):
        # A base-loaded copy leaves this to the installed copy that ran it (base_hop).
        lines += not_run_lines(state, args.repo_id)
    if not lines:
        print("panel check: ok")
        return EXIT_OK
    for line in lines:
        _say(line)
    return EXIT_LISTED


def cmd_ran(args):
    """Contract item 1: record that each named rerouted reviewer was dispatched."""
    state = read_state(args.state)
    agents = list(dict.fromkeys(args.agent))
    mine = [e for e in mine_of(state, args.repo_id) if e.get("rerouted")]
    missing = [a for a in agents if not any(e.get("agent") == a for e in mine)]
    if missing:
        _warn(["panel route: %s %s was not rerouted" % (args.repo_id, a) for a in missing])
        return EXIT_USAGE
    for e in mine:
        if e.get("agent") in agents:
            e["ran"] = True
    state["verify"]["panel"] = panel_of(state)
    _write(args.state, state)
    _say("panel ran: %s %s" % (args.repo_id, " ".join(agents)))
    return EXIT_OK


def cmd_pr_section(args):
    state = read_state(args.state)
    entries = [e for e in panel_of(state)
               if isinstance(e.get("agent"), str) and e["agent"] in PANEL]
    print("### Panel route")
    print("")
    if not entries:
        print("No panel route was recorded: the whole panel counts as dispatched.")
        return EXIT_OK
    skipped = [e for e in entries if e.get("status") == "skipped"]
    rerouted = [e for e in entries if e.get("status") == "dispatched" and e.get("rerouted")]
    for e in skipped:
        _say("- %s skipped in %s: %s — %s" % (e.get("agent"), e.get("repo"), e.get("rule"),
                                             e.get("reason")))
    for e in rerouted:
        _say("- %s in %s: skipped at first, dispatched after a fix pass (rerouted)"
             % (e.get("agent"), e.get("repo")))
    if not skipped:
        print("All six reviewers dispatched.")
    return EXIT_OK


def cmd_replay(args):
    root = repo_root(args.root)
    base_sha = resolve(root, args.base)
    head_sha = resolve(root, args.head, "--head")
    runs = []
    for path in args.panel:
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as exc:
            raise UsageError("the panel file could not be read: %s: %s" % (path, exc))
        findings = doc.get("findings") if isinstance(doc, dict) else None
        if not isinstance(findings, list):
            raise UsageError("the panel file has no findings list: %s" % path)
        runs.append((path, findings))
    route = compute_route(root, base_sha, head_sha, args.base)
    _warn(route.notes)
    if route.everyone:
        _warn(["panel replay: whole panel dispatched (%s)" % route.everyone])
    lost = []
    for _path, findings in runs:
        for f in findings:
            if not isinstance(f, dict) or str(f.get("verdict", "")).lower() != "upheld":
                continue
            raised = f.get("raisedBy") or []
            if isinstance(raised, str):
                raised = [raised]
            agents = [AGENT_OF_DIM.get(r, r) for r in raised if isinstance(r, str)]
            if agents and all(a in route.skips for a in agents):
                rules = sorted({route.skips[a][0] for a in agents})
                lost.append("lost %s %s %s" % (f.get("ref", "?"), ",".join(agents), ",".join(rules)))
    for line in lost:
        _say(line)
    for rule, _agent in RULES:
        n = len(runs) if rule in route.fired else 0
        print("rule %s fired %d" % (rule, n))
        if n == 0:
            print("rule %s not exercised" % rule)
    return EXIT_LISTED if lost else EXIT_OK


# --- BR-9: the router as committed at the base ----------------------------------------

class _Capture(object):
    """Holds what the base router prints, so a run that fails or prints nothing is
    replaced whole by the installed copy's fallback (P11)."""
    encoding = "utf-8"

    def __init__(self):
        self.parts = []

    def write(self, text):
        self.parts.append(text)
        return len(text)

    def flush(self):
        pass

    def isatty(self):
        return False

    def text(self):
        return "".join(self.parts)


def base_hop(args, argv, runner, verb):
    """Run the base revision's router when the tree under review is a toolkit.

    ``None`` means no hop (run the installed copy's own verb). Otherwise the verb's exit
    code: the base router's, or the installed copy's whole-panel route when the work tree
    is dirty, the base is ambiguous, the base has no router, or its router fails, prints
    nothing or returns no exit code (``check``: one ``panel check`` line, exit 1).
    """
    if globals().get(BASE_LOADED_GLOBAL):
        return None  # this is the base copy: never a second hop
    root, base_sha, forced = preflight(args)
    if forced is not None:
        return runner(args, forced)
    if _git(root, "cat-file", "-e", "HEAD:" + SELF_RELPATH)[0] != 0:
        return None
    rc, text, _ = _git(root, "cat-file", "blob", "%s:%s" % (base_sha, SELF_RELPATH))
    if rc != 0:
        return runner(args, Route.all("no router at %s" % args.base))
    namespace = {"__name__": "_adlc_panel_route_base",
                 "__file__": os.path.join(HERE, "panel_route.py"),
                 "_ADLC_INSTALL_DIR": HERE, BASE_LOADED_GLOBAL: True,
                 "__builtins__": __builtins__}
    previous = os.environ.get(BASE_LOADED_ENV)
    os.environ[BASE_LOADED_ENV] = "1"  # only for a base copy that knows just the env var
    captured, real_stdout = _Capture(), sys.stdout
    result, failure = None, None
    sys.stdout = captured
    try:
        code = compile(_text(text), "%s:%s" % (args.base, SELF_RELPATH), "exec")
        exec(code, namespace)  # the base revision's router, never the branch's (LESSON-718)
        result = namespace["main"](list(argv))
    except SystemExit as exc:
        result = exc.code
    except Exception as exc:
        failure = "the router at %s failed (%s: %s)" % (args.base, type(exc).__name__, exc)
    finally:
        sys.stdout = real_stdout
        if previous is None:
            os.environ.pop(BASE_LOADED_ENV, None)
        else:
            os.environ[BASE_LOADED_ENV] = previous
    out = captured.text()
    if failure is None and (isinstance(result, bool) or not isinstance(result, int)):
        failure = "the router at %s returned no exit code (%r)" % (args.base, result)
    if failure is None and not out.strip():
        failure = "the router at %s printed nothing (exit %d)" % (args.base, result)
    if verb == "check":
        extra = not_run_lines(read_state(args.state), args.repo_id)
        if failure:
            for line in ["panel check: %s %s" % (args.repo_id, failure)] + extra:
                _say(line)
            return EXIT_LISTED
        if extra:
            kept = [ln for ln in out.splitlines() if ln != "panel check: ok"]
            for line in kept + extra:
                _say(line)
            return EXIT_LISTED if result == EXIT_OK else result
    elif failure:
        return runner(args, Route.all(failure))
    sys.stdout.write(out)
    return result


# --- CLI ---------------------------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _touched(value):
    if value == "":
        return 1
    if not re.match(r"^[0-9]{1,3}$", value) or int(value) < 1:
        raise argparse.ArgumentTypeError("--touched-repos must be a number >= 1, got %r" % value)
    return int(value)


def _dim(value):
    if value != "" and value not in AGENT_OF_DIM:
        raise argparse.ArgumentTypeError("--candidate-dim must be one of %s, got %r"
                                         % (", ".join(AGENT_OF_DIM), value))
    return value


def _routable(value):
    if value not in ROUTABLE:
        raise argparse.ArgumentTypeError("--agent must be one of %s, got %r"
                                         % (", ".join(ROUTABLE), value))
    return value


def _one_line(flag):
    """D5: a non-empty single line with no control character (:data:`_CTRL_RE`) and no
    leading or trailing whitespace; anything else is a usage error (exit 2)."""

    def check(value):
        if not value or value != value.strip() or _CTRL_RE.search(value):
            raise argparse.ArgumentTypeError(
                "%s must be a non-empty single line with no control character and no "
                "leading or trailing space, got %s" % (flag, _esc(repr(value))))
        return value
    return check


_repo_id = _one_line("--repo-id")
_reason = _one_line("--reason")


def _parser(verb):
    p = _Parser(prog="panel_route.py %s" % verb, add_help=False, allow_abbrev=False)
    if verb in ("route", "reroute", "check"):
        p.add_argument("--root", required=True)
        p.add_argument("--base", required=True)
        p.add_argument("--touched-repos", type=_touched, default=1)
    if verb in ("route", "reroute", "check", "record-all", "ran"):
        p.add_argument("--repo-id", required=True, type=_repo_id)
    if verb != "replay":
        p.add_argument("--state", required=True)
    if verb in ("route", "reroute", "record-all"):
        p.add_argument("--inline", action="store_true")
    if verb in ("route", "reroute"):
        p.add_argument("--json", action="store_true")
    if verb in ("route", "reroute", "check"):
        # Accepted on reroute and check too (a candidate keeps its reviewer dispatched),
        # so a caller that passes the same options to every routed verb is not refused.
        p.add_argument("--candidate-dim", action="append", type=_dim)
    if verb == "record-all":
        p.add_argument("--reason", required=True, type=_reason)
        p.add_argument("--rerouted", action="store_true")
    if verb == "ran":
        p.add_argument("--agent", action="append", required=True, type=_routable)
    if verb == "replay":
        p.add_argument("--panel", action="append", required=True)
        p.add_argument("--root", required=True)
        p.add_argument("--base", required=True)
        p.add_argument("--head", required=True)
    return p


VERBS = {"route": cmd_route, "record-all": cmd_record_all, "reroute": cmd_reroute,
         "check": cmd_check, "ran": cmd_ran, "pr-section": cmd_pr_section,
         "replay": cmd_replay}
ROUTED_VERBS = ("route", "reroute", "check")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    verb = argv[0] if argv else ""
    try:
        if verb not in VERBS:
            raise UsageError("usage: panel_route.py <%s> …" % "|".join(VERBS))
        args = _parser(verb).parse_args(argv[1:])
        if verb in ROUTED_VERBS:
            hopped = base_hop(args, argv, VERBS[verb], verb)
            if hopped is not None:
                return hopped
        return VERBS[verb](args)
    except UsageError as exc:
        _warn(["panel route: error: %s" % exc])
        return EXIT_USAGE
    except Exception as exc:  # an error nobody planned for is never a route
        _warn(["panel route: error: %s: %s" % (type(exc).__name__, exc)])
        return EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())
