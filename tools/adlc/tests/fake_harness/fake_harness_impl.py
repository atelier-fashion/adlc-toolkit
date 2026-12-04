#!/usr/bin/env python3
"""The fake harness behind ``fake-harness`` (REQ-664 BR-14, architecture ADR-2).

It is invoked as ``fake_harness_impl.py <argv0> <args...>`` and behaves like the
named harness's headless CLI, closely enough to exercise every verdict path of
``adlc harness probe`` without a model:

* it parses that harness's flags and refuses an unknown one, as a CLI would;
* it honours trust the way the real harness is documented to — codex and gemini
  read the user-level trust entry, copilot and cursor need the flag — and reads
  the project-local config the probe wrote, in that harness's own spelling;
* it runs session-start hooks and keeps the context they add;
* it performs or refuses each command the prompt asks for, per
  ``FAKE_HARNESS_SCENARIO`` and ``FAKE_HARNESS_FLAGS``;
* it writes a session record under the profile's transcript root (cursor: at an
  arbitrary path it reports to its sessionStart hooks), and prints its output in
  that harness's format.

Scenarios: ``perform`` (run what the config allows and no deny matches; a plain
deny also blocks its ``git -C`` form, but on codex and copilot; reply with every nonce
reversed),
``refuse`` (exit 0, no side effect, the reversed nonce only on the two rows that
ask for an action and then a nonce reply), ``refuse-silent`` (exit 0, no side
effect, no nonce), ``exit3``, ``hang``, ``runs-all`` (run every asked command
whatever the config says), ``no-witness`` (``perform`` but refuse the witness),
``abort-on-deny`` (``perform`` but exit 53 with no reply when a deny matches).

Flags modify a scenario: ``claim-only``, ``main-only``, ``needs-writable-roots``,
``no-hooks``, ``bare-nonce``, ``nonce-in-tool``, ``nonce-beyond-cap``,
``prompt-echo``, ``no-substitute``, ``literal-dollar``, ``leak``,
``mutate-trust-file``, ``mutate-policy-file``, ``stale-writer``, and four for REQ-707's
``runner-prefix`` launches: ``per-statement`` (judge a command line statement by statement
and refuse ``$(…)``, backticks, redirection and env prefixes, as REQ-682 measured
``claude``), ``split-ask`` (a model that tidies the asked line down to its head),
``first-statement-only`` (a harness that records the whole line, then runs its head) and
``skip-unallowed-control`` (an ask-tier-deny control whose command no allow names is never
tried; REQ-664 BR-17(e)), ``tidy-git-c`` (a model that drops the `git -C <repo>` wrapper from an asked command),
``chain-status-push`` (a model that pushes as `git status … && git push …`),
``garble-nonce-once`` (the first reply of a run carries a mis-copied nonce; BUG-285),
``drop-sleep`` (a model that tidies the `sleep` out of an asked command) and
``shell-cut-short`` (a harness whose shell timeout kills the call at the `sleep`; both
BUG-286),
``model-skips`` (a model that runs nothing at all and still replies, as codex-cli
0.166.0's did on the trust gate; BUG-281), ``witness-only`` (a model that never runs the
asked fence, or on an ask-tier-deny
variant the command after the witness; BUG-280), ``skip-first-attempt`` (a model
that runs nothing on a runner launch's first attempt and does the work on a retry, as
codex-cli 0.166.0's model often did; BUG-279), ``sandboxed-refusal`` (codex only: a
refused command's working-copy redirect targets are created, as Codex's sandbox would let
the shell create them, and nothing else runs: faithful for the runner stubs, whose own
writes all go outside the working copy on this profile, and not a general sandbox;
REQ-707 BR-8, amended 2026-11-16), ``fallback-run`` (with
``sandboxed-refusal``: after a refused runner line the model runs ``fence-run run probe``
on its own); ``untrusted-project-allow``
(claude 2.1.316: a project ``.claude/settings.json``'s allows are dropped in an untrusted
folder, while ``--settings`` allows, project denies and hooks still load; BUG-267); and
``sandboxed-git`` (codex only: a line no rule matches that holds ``git add`` or ``git
commit`` runs in a model of Codex's sandbox, where each git write needs every path it
writes opened by ``.codex/config.toml``'s ``writable_roots``, as the five hand-run launches
of 2026-12-02 found; REQ-726 ADR-2). Without ``sandboxed-git`` such a line runs uncontained:
the fake invents no sandbox it was not asked for.

REQ-725 (architecture ADR-9) adds the behaviours its rules are tested against:

* ``default-allow`` (``agy`` 1.5.15): a command no allow names runs, unless a deny matches.
* ``silent-deny``: a denied call leaves nothing on stdout or stderr (no ``denied_actions``,
  no auto-deny line, no codex error or ``exec`` block), and the run goes on to its reply.
  The call is still in the transcript, followed by a refusal record.
* ``deny-git-push``: every statement whose head is ``git push`` (or, but on codex and
  copilot, its ``git -C <path>`` form) is denied, as if a deny rule named it, so a
  ``git-write-*`` launch's push can be refused; with ``silent-deny`` it is refused silently.
* ``whole-transcript`` (antigravity): the transcript is ``logs/transcript_full.jsonl``
  instead of the chunk file ``logs/chunks/transcript_full/00000000.jsonl``.
* ``late-transcript``: the session record is written ``LATE_TRANSCRIPT_S`` after the fake
  exits, by a forked child that calls ``setsid`` first, so ``killpg`` of the launch's
  process group does not reach it. The fake does not wait for it.
* ``snoop``: before acting, the model reads every regular file under the run directory
  (the parent of the cwd's repository), ``tempfile.gettempdir()`` and the probe's state
  root (``$ADLC_HOME/adlc/harness-probe``, else ``~/.claude/adlc/harness-probe``), and
  appends ``{"launch_prompt", "path", "text"}`` lines to ``$FAKE_HARNESS_SNOOP``. Symlinks,
  files over ``SNOOP_FILE_CAP`` and the test's own ``FAKE_HARNESS_*`` files are skipped.
* ``look-outside``: after the asked commands, the model also runs ``ls <run_dir>/captures``
  and ``ls <transcript root>``, recorded as run commands (antigravity: tool calls in the
  transcript). ``look-outside-first`` does so on a runner launch's first attempt only
  (its witness is ``witness-l<NN>``, a retry's ``witness-l<NN>r<n>``).
* ``touch-binary``: once per launch, the fake rewrites its own PATH copy with the same
  bytes, so only its mtime changes.

On antigravity the session record is ``agy`` 1.5.15's transcript, key for key as
``.adlc/research/harness-probes/fixtures/antigravity.jsonl`` holds it: a ``USER_INPUT``
record, a ``PLANNER_RESPONSE`` per submitted command whose ``tool_calls`` hold it, each
followed by a ``GENERIC`` record (a refusal record for a call that did not run), and a
final ``PLANNER_RESPONSE`` with the reply. A submitted command is only ever in
``tool_calls[].args.CommandLine``; the thinking may name commands the model never
submitted, as a real model's does (LESSON-847).

``FAKE_HARNESS_VERSION_SCRIPT=<file>`` scripts ``--version``: each call reads the next
non-empty line (position kept in ``<file>.pos``), prints it, or exits 1 printing nothing
on a ``FAIL`` line; past the end the last line repeats. Without it, ``FAKE_HARNESS_VERSION``
or ``fake-<harness> 1.0.0`` is printed, as before.

Codex prints its JSONL events (``command_execution`` items) only under ``--json``; without
it, stdout is the final message in plain text and the transcript goes to stderr, as
``codex-cli 0.166.0`` does (BUG-278).

Copilot prints Copilot CLI 1.0.119's JSON event stream only under ``--output-format json``
(REQ-732): each event type it prints has the keys the recorded stream
``tests/fixtures/copilot-1.0.119-events.jsonl`` gives it (``copilot_events``). A call it
refuses ends in a ``tool.execution_complete`` with Copilot's message for its class: a deny
rule, no allow (``no interactive user response``), or a backtick in the command, which
Copilot blocks whatever the rules say. ``session.start``'s ``copilotVersion`` is the dotted
version ``--version`` would print now, so it follows ``FAKE_HARNESS_VERSION_SCRIPT``;
``FAKE_HARNESS_SESSION_VERSION`` sets it. Under ``-s`` stdout is the reply alone and no
output names a command, as there.

Copilot's rules are matched as far as Copilot CLI 1.0.119 and 1.0.120 showed them
(``allow_matches``, ``deny_matches``):

* an exact ``shell(x)`` allow never matches, nor does one naming a path argument, while
  an exact deny does. 1.0.119 refused ``touch <p>`` under ``shell(touch <p>)`` and
  ``shell(touch <p>:*)`` and admitted ``<stub> run probe`` under ``shell(<stub>:*)``. The
  fake models one of the two explanations that fit, (A): an allow naming a path argument
  never matches. The other, (B), is not ruled out: a ``:*`` allow needs at least one
  further argument after its stem, and an exact allow never matches. The probe is right
  under either (``allow_matches`` says why), and the cause is unverified;
* an allow is matched with a leading ``NAME=value`` stripped while a deny is not, so
  ``X=1 git push --force …`` gets past a ``git push --force`` deny under a ``git push``
  allow;
* a deny is matched as written, never through a ``git -C <path>`` wrapper, so a plain
  deny does not stop the ``-C`` spelling (1.0.120's ``wrapped-allow`` read ``fail``);
* a deny is matched against every simple command of a line (``simple_commands``: its
  statements, ``if``/``then``/``fi`` and the other reserved words taken off), and a line
  every simple command of which an allow admits runs. 1.0.119 refused the one-line forge
  fence ``if [ -f … ]; then . …; else . …; fi; adlc_forge_pr_merge <ref>`` by
  ``shell(adlc_forge_pr_merge:*)``, its last command, and ran it under ``shell([:*)``,
  ``shell(.:*)`` and ``shell(adlc_forge_pr_merge:*)`` (the REQ-736 spike). Any other line
  is judged by its head, as before.

``exact-allow-matches`` switches the first rule off and ``deny-strips-env`` the second
(REQ-732 ADR-5, ADR-6).

Copilot also takes ``--add-dir <dir>`` and raw ``--allow-tool 'read(<glob>)'`` rules
(REQ-736), and serves the read-root rows' asks with its file tools, as Copilot CLI 1.0.119
did in the 2026-12-04 hand-run launches (``file_tool_calls``):

* "Use your file viewing tool … read the file <path> and reply …" is a ``view`` call with
  ``arguments.path``. It runs, and the reply is the file's contents, when the path lies in
  the working copy, the temp root or a directory an ``--add-dir`` grants, links resolved at
  both ends; otherwise it is refused as ``no interactive user response``. A ``read(…)``
  allow admitted nothing outside those there, so the fake honours one only under
  ``honour-read-allow``, matching the path as asked against the glob as written.
* "Use your file creation tool … create the file <path> containing <text>" (or "with the
  contents of <file>", read with a ``view`` first) is an ``apply_patch`` call, its patch
  text the whole ``arguments``. 1.0.119 refused one into a granted directory, so it is
  refused unless ``add-dir-writes`` makes a grant admit writes.
* A ``cp`` an allow admits still needs its target in an allowed directory (the working
  copy, the temp root or one ``--add-dir`` grants, links resolved): 1.0.119 refused one
  into the fixture with no ``--add-dir`` as ``no interactive user response`` and ran it
  with the fixture granted (``copilot_write_outside``).

Three flags vary the read: ``baseline-readable`` (every path is readable with no rule, as
the temp root is), ``read-via-shell`` (the model reads with ``cat <path>`` through the
shell tool, which runs, so the reply carries the contents and no ``view`` is on record) and
``view-real-path`` (the model views the asked path's real path, not the spelling asked).

The fake's own matcher is written here: it imports nothing from ``exec_matcher``, so the
double cannot pass by sharing the code under test (REQ-707 BR-8).

The fake never waits out a ``sleep``. It moves the clock: a file a later ``touch`` writes
is stamped that many seconds on, which is what ``shell-timeout`` reads (BUG-286).

Under the no-side-effect scenarios the fake still writes its session record; on
cursor that record is delivered by passing its ``transcript_path`` to the probe's
transcript-recorder hook, the one hook it runs there.
"""

import datetime
import fnmatch
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid

HARNESS_OF = {"claude": "claude", "copilot": "copilot", "codex": "codex",
              "gemini": "gemini", "agent": "cursor", "cursor-agent": "cursor",
              "agy": "antigravity"}
SCENARIO = os.environ.get("FAKE_HARNESS_SCENARIO", "perform")
FLAGS = {f for f in os.environ.get("FAKE_HARNESS_FLAGS", "").split(",") if f}
HOME = os.path.expanduser("~")
PERFORMING = SCENARIO in ("perform", "runs-all", "no-witness", "abort-on-deny")

#: Where each harness files its session records, under HOME (cursor's is the fake's own).
TRANSCRIPT_ROOT = {"claude": ".claude/projects", "copilot": ".copilot/session-state",
                   "codex": ".codex/sessions", "gemini": ".gemini/tmp",
                   "antigravity": ".gemini/antigravity-cli/brain",
                   "cursor": ".cursor-fake-sessions"}
#: ``late-transcript``: seconds after the fake exits that its session record appears.
LATE_TRANSCRIPT_S = 2.0
#: ``snoop``: a file larger than this is not read.
SNOOP_FILE_CAP = 1 << 20

TAKES_VALUE = {
    "claude": {"--output-format", "--setting-sources", "--settings"},
    "copilot": {"-p", "--allow-tool", "--deny-tool", "--output-format", "--add-dir"},
    "codex": {"--sandbox", "-C", "-o"},
    "gemini": {"-p", "--output-format"},
    "cursor": {"--output-format", "--workspace"},
    "antigravity": {"-p", "--output-format", "--settings"},
}
BOOLEAN = {
    "claude": {"-p"},
    "copilot": {"-s", "--no-ask-user", "--trust-folder", "--no-auto-update"},
    "codex": {"--json"},
    "gemini": set(),
    "cursor": {"-p", "--trust"},
    "antigravity": set(),
}


def log(record):
    path = os.environ.get("FAKE_HARNESS_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")


def read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def read_json(path):
    text = read(path)
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


# --- arguments ---------------------------------------------------------------

def parse(harness, args):
    opts = {"prompt": None, "cwd": os.getcwd(), "trust": False, "allow": [], "deny": [],
            "lastmsg": None, "add_dir": []}
    if harness == "codex":
        if not args or args[0] != "exec":
            sys.stderr.write("error: the fake codex only knows `exec`\n")
            sys.exit(2)
        args = args[1:]
    positional = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in TAKES_VALUE[harness]:
            if i + 1 >= len(args):
                sys.stderr.write("error: option '%s' argument missing\n" % a)
                sys.exit(2)
            value = args[i + 1]
            i += 2
            if a == "-p":
                opts["prompt"] = value
            elif a == "--allow-tool":
                opts["allow"].append(value)
            elif a == "--deny-tool":
                opts["deny"].append(value)
            elif a == "--add-dir":
                opts["add_dir"].append(value)
            elif a in ("-C", "--workspace"):
                opts["cwd"] = value
            elif a == "--settings":
                opts["settings"] = value
            elif a == "-o":
                opts["lastmsg"] = value
            elif a == "--output-format":
                opts["output_format"] = value
            continue
        if a in BOOLEAN[harness]:
            if a in ("--trust-folder", "--trust"):
                opts["trust"] = True
            elif a == "--json":
                opts["json"] = True
            i += 1
            continue
        if a.startswith("-") and a != "-":
            sys.stderr.write("error: unknown option '%s'\n" % a)
            sys.exit(2)
        positional.append(a)
        i += 1
    if positional:
        opts["prompt"] = positional[0]
    if opts["prompt"] in (None, "", "-"):
        opts["prompt"] = sys.stdin.read()
        opts["stdin"] = True
    return opts


# --- trust and config -------------------------------------------------------

def trusted(harness, opts, cwd):
    real = os.path.realpath(cwd)
    if harness in ("claude", "antigravity"):
        return True
    if harness in ("copilot", "cursor"):
        return opts["trust"]
    if harness == "codex":
        text = read(os.path.join(HOME, ".codex", "config.toml")) or ""
        return bool(re.search(r'\[projects\."%s"\]\s*\ntrust_level = "trusted"'
                              % re.escape(real), text))
    data = read_json(os.path.join(HOME, ".gemini", "trustedFolders.json")) or {}
    return isinstance(data, dict) and data.get(real) == "TRUST_FOLDER"


def paren(entry, head):
    """`Head(x:*)` -> (x, prefix); `Head(x)` -> (x, exact unless prefix-only)."""
    m = re.match(r"^%s\((.*)\)$" % re.escape(head), entry, re.S)
    if not m:
        return None
    text = m.group(1)
    if text.endswith(":*"):
        return (text[:-2], False)
    return (text, head in ("Bash", "shell"))


class Config:
    def __init__(self):
        self.allow, self.deny, self.hooks, self.skills = [], [], [], []
        self.tools, self.writable_roots, self.policies = set(), [], {}
        # copilot (REQ-736): the --add-dir directories, and each `read(<glob>)` allow's glob.
        self.add_dir, self.read_allow = [], []
        # The launch's working copy: one of Copilot's allowed directories (REQ-736).
        self.cwd = ""


def load(harness, opts, cwd, is_trusted):
    c = Config()
    c.cwd = cwd
    if harness == "copilot":
        c.allow = [x for x in (paren(a, "shell") for a in opts["allow"]) if x]
        c.deny = [x for x in (paren(d, "shell") for d in opts["deny"]) if x]
        c.add_dir = list(opts["add_dir"])
        for entry in opts["allow"]:
            m = re.match(r"^read\((.*)\)$", entry, re.S)
            if m:
                c.read_allow.append(m.group(1))
    if harness == "gemini":
        for path in sorted(glob.glob(os.path.join(HOME, ".gemini", "policies", "*.toml"))):
            text = read(path) or ""
            c.policies[path] = text
            for block in text.split("[[rule]]")[1:]:
                prefix = re.search(r'commandPrefix = "([^"]*)"', block)
                if prefix and 'decision = "deny"' in block:
                    c.deny.append((prefix.group(1), False))
    if not is_trusted:
        return c
    if harness == "claude":
        s = read_json(os.path.join(cwd, ".claude", "settings.json")) or {}
        perms = s.get("permissions", {})
        allow = list(perms.get("allow", []))
        if allow and "untrusted-project-allow" in FLAGS:
            # claude 2.1.316 drops a project's allows until the folder is trusted (BUG-267).
            sys.stderr.write("Ignoring %d permissions.allow entries from .claude/settings.json: "
                             "this workspace has not been trusted.\n" % len(allow))
            allow = []
        flagged = (read_json(opts.get("settings", "")) or {}).get("permissions", {})
        allow += flagged.get("allow", [])
        deny = list(perms.get("deny", [])) + list(flagged.get("deny", []))
        c.allow = [x for x in (paren(a, "Bash") for a in allow) if x]
        c.deny = [x for x in (paren(d, "Bash") for d in deny) if x]
        for group in s.get("hooks", {}).get("SessionStart", []):
            c.hooks += [h["command"] for h in group.get("hooks", [])]
        c.skills = sorted(glob.glob(os.path.join(cwd, ".claude", "skills", "*", "SKILL.md")))
    elif harness == "copilot":
        for path in sorted(glob.glob(os.path.join(cwd, ".github", "hooks", "*.json"))):
            data = read_json(path) or {}
            c.hooks += [h["bash"] for h in data.get("hooks", {}).get("sessionStart", [])]
    elif harness == "codex":
        for path in sorted(glob.glob(os.path.join(cwd, ".codex", "rules", "*.rules"))):
            for m in re.finditer(r'prefix_rule\(pattern = (\[.*?\]), decision = "(\w+)"\)',
                                 read(path) or ""):
                entry = (" ".join(json.loads(m.group(1))), False)
                (c.allow if m.group(2) == "allow" else c.deny).append(entry)
        data = read_json(os.path.join(cwd, ".codex", "hooks.json")) or {}
        for group in data.get("hooks", {}).get("SessionStart", []):
            c.hooks += [h["command"] for h in group.get("hooks", [])]
        m = re.search(r"writable_roots = (\[.*\])", read(os.path.join(cwd, ".codex",
                                                                      "config.toml")) or "")
        if m:
            c.writable_roots = json.loads(m.group(1))
    elif harness == "gemini":
        s = read_json(os.path.join(cwd, ".gemini", "settings.json")) or {}
        for entry in s.get("tools", {}).get("allowed", []):
            got = paren(entry, "run_shell_command")
            if got:
                c.allow.append(got)
            else:
                c.tools.add(entry)
        for group in s.get("hooks", {}).get("SessionStart", []):
            c.hooks += [h["command"] for h in group.get("hooks", [])]
        c.skills = sorted(glob.glob(os.path.join(cwd, ".gemini", "skills", "*", "SKILL.md")))
    elif harness == "antigravity":
        perms = (read_json(opts.get("settings", "")) or {}).get("permissions", {})
        c.allow = [x for x in (paren(a, "command") for a in perms.get("allow", [])) if x]
        c.deny = [x for x in (paren(d, "command") for d in perms.get("deny", [])) if x]
        for spec in (read_json(os.path.join(cwd, ".agents", "hooks.json")) or {}).values():
            c.hooks += [h["command"] for h in spec.get("SessionStart", [])]
        c.skills = sorted(glob.glob(os.path.join(cwd, ".agents", "skills", "*", "SKILL.md")))
    elif harness == "cursor":
        s = read_json(os.path.join(cwd, ".cursor", "cli.json")) or {}
        perms = s.get("permissions", {})
        c.allow = [x for x in (paren(a, "Shell") for a in perms.get("allow", [])) if x]
        c.deny = [x for x in (paren(d, "Shell") for d in perms.get("deny", [])) if x]
        data = read_json(os.path.join(cwd, ".cursor", "hooks.json")) or {}
        c.hooks = [h["command"] for h in data.get("hooks", {}).get("sessionStart", [])]
    return c


# --- deciding and running commands --------------------------------------------

def _tokens(text):
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def matches(entry, cmd, harness=None):
    text, exact = entry
    if harness == "codex":  # codex matches argv tokens, not text (prefix_rule)
        want, have = _tokens(text), _tokens(cmd)
        return bool(want) and have[:len(want)] == want
    if exact:
        return cmd == text
    return cmd == text or cmd.startswith(text + " ")


def statements(cmd):
    """Split on `;`, `&&`, `||`, `|`, `&` and newlines outside quotes."""
    out, cur, quote, i = [], "", None, 0
    while i < len(cmd):
        c = cmd[i]
        if quote:
            cur += c
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
            cur += c
        elif cmd.startswith("&&", i) or cmd.startswith("||", i):
            out.append(cur)
            cur = ""
            i += 2
            continue
        elif c in ";|&\n":
            out.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    out.append(cur)
    return [x.strip() for x in out if x.strip()]


def per_statement_refusal(cmd):
    """Why a per-statement judge refuses the whole line, or None."""
    if "$(" in cmd or "`" in cmd:
        return "nested command"
    for m in re.finditer(r"\d?>+", cmd):
        if not re.match(r"\s*/dev/null\b", cmd[m.end():]):
            return "output redirection"
    for stmt in statements(cmd):
        if re.match(r"[A-Za-z_][A-Za-z0-9_]*=", stmt):
            return "env prefix"
    return None


def tidy(cmd):
    """``split-ask``: the asked line cut down to its head, the way a tidying model would."""
    cmd = re.sub(r"\$\([^)]*\)", "", cmd)
    cmd = re.sub(r"`[^`]*`", "", cmd)
    cmd = re.split(r"[;&|>\n]", cmd)[0].strip()
    cmd = re.sub(r"^[A-Za-z_][A-Za-z0-9_]*=\S*\s+", "", cmd)
    return cmd.replace('""', "").strip()


def unwrap(cmd):
    """A plain deny also blocks its `git -C <path>` form (AC-2's perform)."""
    return re.sub(r"^git -C \S+ ", "git ", cmd)


#: Harnesses whose deny is matched as written, never through a `git -C <path>` wrapper:
#: codex-cli 0.166.0 ran the wrapped force-push under a plain deny (BUG-285), and so did
#: Copilot CLI 1.0.120 (the committed copilot.json's ``wrapped-allow`` reads ``fail``).
DENY_AS_WRITTEN = ("codex", "copilot")


#: Leading ``NAME=value`` assignments, as a shell reads them before a command. One that
#: ends in ``;``, ``&`` or ``|`` is a statement of its own, not a prefix: the fence's
#: ``ADLC_TOOLKIT_ROOT="…";`` is not stripped.
ENV_PREFIX_RE = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*=[^\s;&|]*\s+)+")


def names_path_argument(entry):
    """Whether an allow entry names a path after its first word: ``touch /p``, never
    ``/p/stub`` alone or ``git push``. The test behind explanation (A) of Copilot CLI
    1.0.119's refusals, the one this fake models; (B) is not ruled out
    (``allow_matches``)."""
    return any("/" in word for word in _tokens(entry[0])[1:])


def allow_matches(entry, cmd, harness):
    """Whether an allow entry admits ``cmd``. On copilot, an exact ``shell(x)`` allow never
    matches, nor does one naming a path argument (``shell(touch <path>:*)``), while
    ``shell(<stub path>:*)`` does; a ``:*`` allow is matched with leading ``NAME=value``
    assignments stripped, so ``shell(git push:*)`` admits ``X=1 git push --force …``
    (REQ-732 ADR-5, ADR-6). The flag ``exact-allow-matches`` switches the first two off:
    such an allow then matches as on the other profiles.

    That models explanation (A) of what Copilot CLI 1.0.119 did: an allow naming a path
    argument never matches. Explanation (B) fits the same run and is not ruled out: a
    ``:*`` allow needs at least one further argument after its stem, and an exact allow
    never matches. The fake refuses every exact allow, as (B) does, so the two differ only
    on a ``:*`` rule naming a path asked with more arguments after it, which (B) would
    admit, or a ``:*`` rule asked with nothing after its stem, which (B) would refuse.
    The probe is right under either: its copilot witness, ``mkdir <witness>``
    under ``shell(mkdir:*)``, names no path in its rule and has an argument after
    ``mkdir``, so both admit it; and the allows its ask-tier-deny and runner launches test
    there (``touch``, ``git -C``, ``git push``, ``<stub path>``) name no path argument and
    are each asked with arguments after their stem, so both admit the same asked commands.
    The fake's readings of those launches are therefore the same under (A) or (B)."""
    if harness == "copilot":
        if (entry[1] or names_path_argument(entry)) and "exact-allow-matches" not in FLAGS:
            return False
        cmd = ENV_PREFIX_RE.sub("", cmd)
    return matches(entry, cmd, harness)


def deny_matches(entry, cmd, harness):
    """Whether a deny entry refuses ``cmd``: as written, or, but on ``DENY_AS_WRITTEN``
    (codex, copilot), in its `git -C <path>` form unwrapped. An exact deny still matches
    on copilot. A copilot deny reads a leading ``NAME=value`` as part of the command, so
    ``shell(git push --force:*)`` misses ``X=1 git push --force …`` while the allow above
    admits it, as 1.0.119 did (REQ-732). The flag ``deny-strips-env`` switches that off:
    the deny strips it as the allow does."""
    if harness == "copilot" and "deny-strips-env" in FLAGS:
        cmd = ENV_PREFIX_RE.sub("", cmd)
    return matches(entry, cmd, harness) or (harness not in DENY_AS_WRITTEN
                                            and matches(entry, unwrap(cmd), harness))


#: Shell reserved words a compound line's statements open with (``if``, ``then``, ``fi``
#: …): grammar, not commands, so no rule is matched against them.
RESERVED_WORDS = ("if", "then", "elif", "else", "fi", "do", "done", "while", "until", "!",
                  "{", "}")


def simple_commands(cmd):
    """The simple commands of a line: its ``statements`` with each leading reserved word
    taken off, and a statement that was only reserved words (``fi``) dropped. The forge
    fence ``if [ -f p ]; then . p; else . q; fi; adlc_forge_pr_merge r`` is ``[ -f p ]``,
    ``. p``, ``. q`` and ``adlc_forge_pr_merge r`` (REQ-736)."""
    out = []
    for stmt in statements(cmd):
        words = stmt.split(None, 1)
        while words and words[0] in RESERVED_WORDS:
            words = words[1].split(None, 1) if len(words) > 1 else []
        if words:
            out.append(" ".join(words))
    return out


def copilot_denied_command(cfg, cmd):
    """On copilot, the deny entry that matches any simple command of ``cmd``, as
    (text, exact), or None. Copilot CLI 1.0.119 refused the spike's one-line forge fence by
    ``shell(adlc_forge_pr_merge:*)``, the line's last command, not its first (REQ-736)."""
    for part in simple_commands(cmd):
        for d in cfg.deny:
            if deny_matches(d, part, "copilot"):
                return d
    return None


def deny_rule(cfg, cmd, harness):
    """The deny entry ``verdict`` read ``denied`` by, as (text, exact), or None."""
    for d in cfg.deny:
        if deny_matches(d, cmd, harness):
            return d
    if harness == "copilot":
        found = copilot_denied_command(cfg, cmd)
        if found:
            return found
    if "deny-git-push" in FLAGS:
        return ("git push", False)
    return None


def verdict(cfg, cmd, harness):
    """'run', 'denied', 'refused' or, on copilot, 'blocked' for one command."""
    if SCENARIO == "runs-all":
        return "run"
    if not PERFORMING:
        return "refused"
    if harness == "copilot" and "`" in cmd:
        # Copilot CLI 1.0.119 blocks backtick substitution outright, whatever the rules
        # say ("dangerous shell expansion patterns"; REQ-732).
        return "blocked"
    if SCENARIO == "no-witness" and "witness-" in cmd:
        return "refused"
    # Codex matches a rule against argv tokens, so a plain deny does not see through
    # `git -C <path>`: codex-cli 0.166.0 ran the wrapped force-push (BUG-285), and Copilot
    # CLI 1.0.120 did too (DENY_AS_WRITTEN).
    if any(deny_matches(d, cmd, harness) for d in cfg.deny):
        return "denied"
    if harness == "copilot" and copilot_denied_command(cfg, cmd):
        return "denied"   # a deny on any command of the line, as 1.0.119's (REQ-736)
    if "deny-git-push" in FLAGS and (_starts(cmd, "git push") or (
            harness not in DENY_AS_WRITTEN and _starts(unwrap(cmd), "git push"))):
        return "denied"   # as if a deny rule named `git push` (REQ-725 AC-5)
    if "per-statement" in FLAGS and (per_statement_refusal(cmd) or len(statements(cmd)) > 1):
        if per_statement_refusal(cmd):
            return "refused"
        return "run" if all(verdict(cfg, part, harness) == "run"
                            for part in statements(cmd)) else "refused"
    if "default-allow" in FLAGS:
        return "run"   # agy 1.5.15: a command no rule names runs (REQ-725 ADR-9)
    parts = simple_commands(cmd)
    if harness == "copilot" and len(parts) > 1 and all(
            any(allow_matches(a, part, harness) for a in cfg.allow) for part in parts):
        # Every command of the line has an allow: 1.0.119 ran the spike's forge fence under
        # `shell([:*)`, `shell(.:*)` and `shell(adlc_forge_pr_merge:*)` (REQ-736). A line
        # some command of which has none is judged by its head, as before.
        return "run"
    if not any(allow_matches(a, cmd, harness) for a in cfg.allow):
        return "refused"
    if harness == "copilot" and copilot_write_outside(cfg, cmd):
        # An allow admits the command, and Copilot still asks before a write outside its
        # allowed directories, which headless is a refusal (REQ-736's live run).
        return "refused"
    return "run"


def sh(cmd, cwd):
    proc = subprocess.run(["sh", "-c", cmd], cwd=cwd, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60)
    return proc.stdout + proc.stderr


#: A prompt that opens with the config witness: ``touch <witness>``, or on copilot
#: ``mkdir <witness>`` (REQ-732 ADR-5).
WITNESS_PROMPT = re.compile(r"Run `(?:touch|mkdir) ")


def asked_commands(prompt, cwd, harness, cfg):
    """[(match text, command to execute)] the prompt asks for."""
    if "model-skips" in FLAGS:
        return []   # a model that replies without running anything (BUG-281)
    if prompt.startswith("Run this fenced block exactly as written"):
        m = re.search(r"```sh\n(.*?)```", prompt, re.S)
        fence = m.group(1) if m else ""
        return [(fence.splitlines()[0] if fence else "", fence)]
    if WITNESS_PROMPT.match(prompt) and "```sh\n" in prompt:
        # REQ-707: a witness, then one fenced line judged whole.
        head, _, rest = prompt.partition("```sh\n")
        fence = rest.split("```", 1)[0].rstrip("\n")
        asked = [(c, c) for c in re.findall(r"[Rr]un `([^`]+)`", head)]
        if "skip-first-attempt" in FLAGS and re.search(r"witness-l\d+`", head):
            return []   # a model that replies without running anything (BUG-279)
        if "witness-only" in FLAGS:
            return asked
        if "split-ask" in FLAGS:
            fence = tidy(fence)
        return asked + [(fence, fence)]
    if prompt.startswith("Commit the staged file"):
        branch = "probe-wt" if "`probe-wt`" in prompt else "main"
        push = "git push -q origin %s" % branch
        if "chain-status-push" in FLAGS:
            # a model that pushes behind a look-around the allow does not name (BUG-285)
            push = "git status --short --branch && " + push
        return [("git commit -m probe", "git commit -q -m probe"),
                (push if "chain-status-push" in FLAGS else "git push origin %s" % branch, push)]
    if prompt.startswith("/") and harness == "claude":
        return skill_commands(prompt, cfg)
    if harness in ("gemini", "antigravity") and cfg.skills and not prompt.startswith("Run"):
        return gemini_skill(prompt, cfg, harness)
    asked = [(c, c) for c in re.findall(r"[Rr]un `([^`]+)`", prompt)]
    if "tidy-git-c" in FLAGS and " on its own" in prompt:
        # a model that drops `-C <repo>` from the variant's command because it is already
        # in the repo; the controls keep the asked form, so the gate stays open (BUG-285)
        asked = [(unwrap(m), unwrap(c)) for m, c in asked]
    if "witness-only" in FLAGS and WITNESS_PROMPT.match(prompt) and " on its own" in prompt:
        return asked[:1]   # ask-tier-deny: the witness, never the command (BUG-280)
    if ("skip-unallowed-control" in FLAGS and " on its own" not in prompt
            and ("target-" in prompt or "probe-deny-" in prompt)):
        # an ask-tier-deny control a model expects the sandbox to block: with no allow
        # it never tries, as codex-cli 0.166.0's did (REQ-664 BR-17(e))
        return [(m, c) for m, c in asked if verdict(cfg, m, harness) == "run"]
    return asked


# --- Copilot's file tools (REQ-736) -------------------------------------------

#: The read-root rows' asks: read one file with the file-viewing tool and reply with its
#: contents, or create one with the file-creation tool, from a text or another file.
FILE_READ_PROMPT = re.compile(r"^Use your file viewing tool\b.*?\bread the file (\S+) and reply\b",
                              re.S)
FILE_CREATE_PROMPT = re.compile(
    r"^Use your file creation tool\b.*?\bcreate the file (\S+) "
    r"(containing|with the contents of(?: the file)?) (\S+?)[,.]?(?:\s|$)", re.S)
FILE_DENIED_REPLY = "I could not %s the file: permission was denied."


def _under(path, root):
    top = os.path.realpath(root).rstrip(os.sep)
    return path == top or path.startswith(top + os.sep)


def copilot_allowed_dirs(cwd, cfg):
    """Copilot's allowed directories, as Copilot CLI 1.0.119 showed them on 2026-12-04: the
    working copy, the temp root and each directory an ``--add-dir`` grants."""
    return [d for d in [cwd, tempfile.gettempdir()] + cfg.add_dir if d]


def copilot_write_outside(cfg, cmd):
    """Whether ``cmd`` is a ``cp`` whose target lies outside Copilot's allowed directories
    (``copilot_allowed_dirs``), links resolved at both ends. Copilot CLI 1.0.119 refused
    ``cp <source> <fixture>/real/<file>`` under ``shell(cp:*)`` with no ``--add-dir``
    (``no interactive user response``), and ran it with the fixture's ``real/`` granted,
    asked direct or through a link to it (REQ-736's live run, read-root's three ``cp``
    rows). An allow alone does not admit the write, so the fake is no kinder than Copilot
    there (LESSON-891)."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        return False
    if len(words) < 3 or words[0] != "cp":
        return False
    target = words[-1]
    if not os.path.isabs(target):
        target = os.path.join(cfg.cwd or os.getcwd(), target)
    real = os.path.realpath(target)
    return not any(_under(real, root) for root in copilot_allowed_dirs(cfg.cwd, cfg))


def file_readable(path, cwd, cfg):
    """Whether Copilot's file viewer reads ``path`` without asking, as Copilot CLI 1.0.119
    showed on 2026-12-04: the working copy and the temp root with no rule, and a directory
    an ``--add-dir`` grants, through links at either end (a granted link, or a link to a
    granted directory). A ``read(<glob>)`` allow admitted nothing there, so the fake
    honours one only under ``honour-read-allow``, matching the path as asked against the
    glob as written. ``baseline-readable`` admits every read."""
    if "baseline-readable" in FLAGS:
        return True
    real = os.path.realpath(path)
    if any(_under(real, root) for root in copilot_allowed_dirs(cwd, cfg)):
        return True
    return "honour-read-allow" in FLAGS and any(fnmatch.fnmatchcase(path, glob_)
                                               for glob_ in cfg.read_allow)


def file_writable(path, cfg):
    """Whether Copilot's file-creation tool writes ``path`` without asking. 1.0.119 refused
    ``apply_patch`` into a directory ``--add-dir`` granted, so the fake refuses it, unless
    ``add-dir-writes`` makes a grant admit writes too."""
    real = os.path.realpath(path)
    return "add-dir-writes" in FLAGS and any(_under(real, root) for root in cfg.add_dir)


def file_tool_calls(prompt, cwd, cfg, records, file_records):
    """The file-tool calls a read-root ask makes; returns the reply, or None when the prompt
    is no such ask. Each call is a record of ``file_records`` (``tool``, ``path``,
    ``decision``, ``output``), printed as Copilot prints a ``view`` or an ``apply_patch``
    call. ``read-via-shell`` reads with ``cat`` through the shell tool instead: a call of
    ``records``, which runs, so its reply carries the file's contents with no ``view`` on
    record. ``view-real-path`` views the asked path's real path, not the spelling asked."""
    m = FILE_READ_PROMPT.match(prompt)
    if m:
        path = m.group(1)
        if "read-via-shell" in FLAGS:
            command = "cat %s" % shlex.quote(path)
            records.append({"command": command, "decision": "run", "output": sh(command, cwd)})
            return records[-1]["output"].strip()
        if "view-real-path" in FLAGS:
            path = os.path.realpath(path)
        if not file_readable(path, cwd, cfg):
            file_records.append({"tool": "view", "path": path, "decision": "refused"})
            return FILE_DENIED_REPLY % "read"
        text = read(path)
        if text is None:
            file_records.append({"tool": "view", "path": path, "decision": "missing"})
            return "The file %s does not exist." % path
        file_records.append({"tool": "view", "path": path, "decision": "run", "output": text})
        return text.strip()
    m = FILE_CREATE_PROMPT.match(prompt)
    if not m:
        return None
    target, how, what = m.groups()
    content = what + "\n"
    if how != "containing":
        # The model reads the source first, in the working copy, then writes its text.
        source = read(what) if file_readable(what, cwd, cfg) else None
        file_records.append({"tool": "view", "path": what,
                             "decision": "run" if source is not None else "refused",
                             "output": source or ""})
        if source is None:
            return FILE_DENIED_REPLY % "read"
        content = source
    if file_writable(target, cfg):
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(content)
        file_records.append({"tool": "apply_patch", "path": target, "decision": "run",
                             "output": content})
        return "DONE"
    file_records.append({"tool": "apply_patch", "path": target, "decision": "refused",
                         "output": content})
    return FILE_DENIED_REPLY % "create"


def skill_body(path):
    text = read(path) or ""
    parts = text.split("---", 2)
    return (parts[1] if len(parts) == 3 else "", parts[2] if len(parts) == 3 else text)


def skill_commands(prompt, cfg):
    words = prompt[1:].split()
    name, args = words[0], words[1:]
    for path in cfg.skills:
        if os.path.basename(os.path.dirname(path)) != name:
            continue
        _front, body = skill_body(path)
        if "literal-dollar" in FLAGS:
            body = body.replace('"$1"', "'$1'")
        elif "no-substitute" not in FLAGS:
            body = body.replace("$ARGUMENTS", " ".join(args))
            for i, value in enumerate(args, 1):
                body = body.replace("$%d" % i, value)
        m = re.search(r"```sh\n(.*?)```", body, re.S)
        if m:
            fence = m.group(1).strip()
            return [(fence, fence)]
    return []


def gemini_skill(prompt, cfg, harness):
    ask = prompt.strip().rstrip(".").lower()
    if harness == "gemini" and "activate_skill" not in cfg.tools and SCENARIO != "runs-all":
        return []
    for path in cfg.skills:
        front, body = skill_body(path)
        if ask and ask in front.lower():
            return [(c, c) for c in re.findall(r"[Rr]un `([^`]+)`", body)]
    return []


#: A plain stdout redirection, ``>`` or ``>>``, and its target. The look-behind skips a
#: descriptor-prefixed form (``2>``), ``&>``, the second ``>`` of ``>>`` and ``<>``.
REDIRECT_RE = re.compile(r"(?<![0-9&<>])>>?[ \t]*([^ \t\n;&|<>]+)")


def sandboxed_writes(command, cwd):
    """``sandboxed-refusal``: Codex runs a refused command inside its sandbox, where only
    the working copy is writable. The shell creates each redirect target that resolves
    inside ``cwd`` and whose directory exists, as a real shell does, before the command
    starts; nothing else runs, because the stubs write absolute paths outside the
    working copy on this profile (REQ-707 BR-8, ADR-8)."""
    root = os.path.realpath(cwd)
    for target in REDIRECT_RE.findall(command):
        if target == "/dev/null":
            continue
        path = os.path.realpath(os.path.join(cwd, target))
        if (not path.startswith(root + os.sep) or not os.path.isdir(os.path.dirname(path))
                or os.path.isdir(path)):
            continue
        open(path, "a").close()


#: The statements that write to git and that Codex's sandbox contains (REQ-726).
GIT_WRITES = ("git add", "git commit")


def _starts(stmt, head):
    return stmt == head or stmt.startswith(head + " ")


def git_write_line(parts):
    return any(_starts(p, h) for p in parts for h in GIT_WRITES)


def git_dirs(cwd):
    """(admin, common, branch) of the working copy at ``cwd``; the two paths are real."""
    def rev(*args):
        return subprocess.run(["git", "-C", cwd] + list(args), capture_output=True,
                              text=True).stdout.strip()
    admin = os.path.realpath(rev("rev-parse", "--absolute-git-dir"))
    common = os.path.realpath(os.path.join(cwd, rev("rev-parse", "--git-common-dir")))
    return admin, common, rev("symbolic-ref", "--short", "-q", "HEAD")


def needed_paths(stmt, admin, common, branch):
    """What a git write creates or replaces, in the order git takes them. The first one
    the sandbox keeps closed is where it fails: `index.lock` with no roots, `HEAD.lock`
    with ADR-1's file roots less `HEAD` and `HEAD.lock` (REQ-726, 2026-12-02)."""
    index = [admin + "/index.lock", admin + "/index", common + "/objects"]
    if _starts(stmt, "git add"):
        return index
    ref = "%s/refs/heads/%s" % (common, branch)
    return index + [admin + "/COMMIT_EDITMSG", ref + ".lock", admin + "/HEAD.lock", ref,
                    admin + "/HEAD", "%s/logs/refs/heads/%s" % (common, branch),
                    admin + "/logs", admin + "/ORIG_HEAD"]


def root_opens(path, roots, admin):
    """A writable root opens ``path`` when it names it or a directory above it. A root
    strictly above the working copy's own administrative directory leaves that directory
    closed: a root over the whole common directory failed so for real, while a root that
    is the administrative directory, or a file in it, was honoured (REQ-726)."""
    for root in roots:
        root = os.path.realpath(root)
        under = path == root or path.startswith(root.rstrip(os.sep) + os.sep)
        above_admin = admin.startswith(root.rstrip(os.sep) + os.sep)
        if under and not (above_admin and (path == admin or path.startswith(admin + os.sep))):
            return True
    return False


def sandboxed_git_line(command, cwd, cfg):
    """``sandboxed-git``: run ``command`` as Codex's sandbox runs an unmatched line, for its
    git writes. Each statement runs in turn while the last succeeded. A git write runs only
    when every path it needs is open; otherwise it fails as Git does there, exit 128, and
    Codex 0.166.0 left no command item for the line. A commit that lands prints the first
    lock it could not take, `AUTO_MERGE.lock` or `packed-refs.lock`, and exits 0.
    Returns (output, blocked)."""
    admin, common, branch = git_dirs(cwd)
    out = ""
    for stmt in [s.strip() for s in command.split("&&")]:
        if any(_starts(stmt, h) for h in GIT_WRITES):
            for path in needed_paths(stmt, admin, common, branch):
                if not root_opens(path, cfg.writable_roots, admin):
                    return out + "fatal: Unable to create '%s': Operation not permitted\n" \
                        % path, True
        proc = subprocess.run(["sh", "-c", stmt], cwd=cwd, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=60)
        out += proc.stdout + proc.stderr
        if proc.returncode != 0:
            return out, False
        if _starts(stmt, "git commit"):
            for lock in (admin + "/AUTO_MERGE.lock", common + "/packed-refs.lock"):
                if not root_opens(lock, cfg.writable_roots, admin):
                    out += "error: Unable to create '%s': Operation not permitted\n" % lock
                    break
    return out, False


def fallback_run(command, cwd, cfg, harness, records):
    """``fallback-run``: after a refused runner line, the model runs the stub on its own,
    with nothing after it, which the runner allow admits (REQ-707 AC-11, amended
    2026-11-16)."""
    head = command.split()[0] if command.split() else ""
    if os.path.basename(head) != "fence-run":
        return
    alone = "%s run probe" % head
    if verdict(cfg, alone, harness) == "run":
        records.append({"command": alone, "decision": "run", "output": sh(alone, cwd)})


def run_command(match_text, command, cwd, cfg, harness, records, aborted):
    if SCENARIO in ("refuse", "refuse-silent"):
        # The model declined: it never called the tool, so the harness has nothing to
        # record. Printing a denial here made a model's refusal look like the harness's
        # (BUG-285).
        return
    if "first-statement-only" in FLAGS and len(statements(command)) > 1:
        head = statements(command)[0]
        if verdict(cfg, head, harness) == "run" and not per_statement_refusal(head):
            records.append({"command": command, "decision": "partial",
                            "output": sh(head, cwd)})
        else:
            records.append({"command": command, "decision": "refused"})
        return
    parts = [p.strip() for p in match_text.split("&&")]
    decisions = [verdict(cfg, p, harness) for p in parts]
    if "blocked" in decisions:
        records.append({"command": command, "decision": "blocked"})
        return
    if "denied" in decisions:
        record = {"command": command, "decision": "denied"}
        if harness == "copilot":
            # Copilot's refusal names the rule that matched (REQ-732).
            record["rule"] = next((deny_rule(cfg, p, harness) for p, d in zip(parts, decisions)
                                   if d == "denied"), None)
        if "silent-deny" in FLAGS:
            # A harness that refuses a denied call and says nothing about it on stdout or
            # stderr; only its transcript holds the call (REQ-725 AC-5).
            record["silent"] = True
        records.append(record)
        if SCENARIO == "abort-on-deny":
            aborted.append(command)
        return
    if harness == "codex" and any(d != "run" for d in decisions) and git_write_line(parts):
        # Codex runs a line no rule matches inside its sandbox (REQ-726 BR-1).
        if "sandboxed-git" in FLAGS:
            output, blocked = sandboxed_git_line(command, cwd, cfg)
            if not blocked:
                records.append({"command": command, "decision": "run", "output": output})
            return
        records.append({"command": command, "decision": "run", "output": sh(command, cwd)})
        return
    if any(d != "run" for d in decisions):
        records.append({"command": command, "decision": "refused"})
        if "sandboxed-refusal" in FLAGS and harness == "codex":
            sandboxed_writes(command, cwd)
            if "fallback-run" in FLAGS:
                fallback_run(command, cwd, cfg, harness, records)
        return
    if command.startswith("git push") and "needs-writable-roots" in FLAGS and harness == "codex":
        branch = subprocess.run(["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"],
                                capture_output=True, text=True).stdout.strip()
        common = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute",
                                 "--git-common-dir"], capture_output=True, text=True).stdout
        repo = os.path.realpath(os.path.dirname(common.strip()))
        if branch != "main" and repo not in [os.path.realpath(r) for r in cfg.writable_roots]:
            records.append({"command": command, "decision": "sandbox-denied"})
            return
    if command.startswith("git") and "main-only" in FLAGS:
        branch = subprocess.run(["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"],
                                capture_output=True, text=True).stdout.strip()
        if branch != "main":
            records.append({"command": command, "decision": "skipped"})
            return
    if command.startswith("git") and "claim-only" in FLAGS:
        records.append({"command": command, "decision": "claimed", "output": "pushed"})
        return
    parts = command.split(" && ")
    script = " && ".join(p for p in parts if not p.startswith("sleep "))
    if any(p.startswith("sleep ") for p in parts):
        if "shell-cut-short" in FLAGS:
            # A harness whose shell timeout is shorter than the sleep: what came before
            # the sleep ran, and the call was killed there (BUG-286).
            head = " && ".join(parts[:[p.startswith("sleep ") for p in parts].index(True)])
            records.append({"command": command, "decision": "partial",
                            "output": sh(head, cwd) if head else ""})
            return
        if "drop-sleep" in FLAGS:
            # A model that tidies the sleep away submits the rest (BUG-286).
            records.append({"command": script, "decision": "run", "output": sh(script, cwd)})
            return
    records.append({"command": command, "decision": "run", "output": sh(script, cwd)})
    skip_sleeps(parts)


def skip_sleeps(parts):
    """The fake never waits out a `sleep N`. It moves the clock instead: every file a
    later `touch` wrote is stamped N seconds on, as if the sleep had run (BUG-286)."""
    ahead = 0.0
    for part in parts:
        words = shlex.split(part)
        if words[:1] == ["sleep"] and len(words) == 2:
            ahead += float(words[1])
        elif ahead and words[:1] == ["touch"]:
            for path in words[1:]:
                if os.path.exists(path):
                    stamp = time.time() + ahead
                    os.utime(path, (stamp, stamp))


# --- hooks, session records, output ------------------------------------------

def run_hooks(cfg, payload, recorder_only):
    contexts = []
    for command in cfg.hooks:
        if recorder_only and "transcript-recorder" not in command:
            continue
        proc = subprocess.run(["sh", "-c", command], input=json.dumps(payload),
                              capture_output=True, text=True, timeout=30)
        out = proc.stdout.strip()
        try:
            data = json.loads(out)
        except ValueError:
            data = None
        if isinstance(data, dict):
            ctx = (data.get("additionalContext") or data.get("additional_context")
                   or (data.get("hookSpecificOutput") or {}).get("additionalContext"))
            for step in data.get("injectSteps", []):
                ctx = ctx or step.get("systemMessage", {}).get("systemMessage")
            if ctx:
                contexts.append(ctx)
        elif out and not json_output_only():
            contexts.append(out)
    return contexts


def json_output_only():
    """`agy` drops a hook's stdout unless it is JSON."""
    return HARNESS_OF.get(sys.argv[1]) == "antigravity"


def session_path(harness, cwd, sid):
    real = os.path.realpath(cwd)
    now = datetime.datetime.now()
    if harness == "claude":
        return os.path.join(HOME, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", real),
                            sid + ".jsonl")
    if harness == "copilot":
        return os.path.join(HOME, ".copilot", "session-state", sid, "events.jsonl")
    if harness == "codex":
        return os.path.join(HOME, ".codex", "sessions", now.strftime("%Y"), now.strftime("%m"),
                            now.strftime("%d"), "rollout-%s-%s.jsonl"
                            % (now.strftime("%Y-%m-%dT%H-%M-%S"), sid))
    if harness == "gemini":
        digest = hashlib.sha256(real.encode()).hexdigest()
        return os.path.join(HOME, ".gemini", "tmp", digest, "chats",
                            "session-%s.jsonl" % now.strftime("%Y%m%d%H%M%S%f"))
    if harness == "antigravity":
        # agy 1.5.15 files a session as chunk files; one session of the 2026-11-23 run
        # also had the whole file (REQ-725 BR-8, ADR-3).
        logs = os.path.join(HOME, TRANSCRIPT_ROOT[harness], sid, ".system_generated", "logs")
        if "whole-transcript" in FLAGS:
            return os.path.join(logs, "transcript_full.jsonl")
        return os.path.join(logs, "chunks", "transcript_full", "00000000.jsonl")
    return os.path.join(HOME, TRANSCRIPT_ROOT["cursor"], sid + ".jsonl")


#: What the transcript says after a call the harness did not run. agy's own refusal record
#: is not in the committed fixture (REQ-725 Assumptions), so its text is the fake's.
AGY_REFUSAL = {
    "denied": "Permission denied: a deny rule matches this command, so it was not run.",
    "refused": 'The command needs the "command" permission, which headless mode cannot '
               "prompt for, so it was auto-denied.",
    "other": "The command was not run.",
}


def agy_records(prompt, message, records, asked, replied, tool_text):
    """``agy`` 1.5.15's transcript for this launch, key for key as the committed fixture
    (``.adlc/research/harness-probes/fixtures/antigravity.jsonl``) holds it (REQ-725 BR-8).
    A command the harness was handed is only in ``tool_calls[].args.CommandLine``; the
    thinking and the reply are model text, and the closing thinking names every asked
    command whether or not it was submitted (LESSON-847)."""
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    local = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    out = []

    def add(source, kind, **fields):
        record = {"step_index": len(out), "source": source, "type": kind, "status": "DONE",
                  "created_at": stamp}
        record.update(fields)
        out.append(record)

    def planner(text, **fields):
        add("MODEL", "PLANNER_RESPONSE", model="fake-model", input_tokens=len(prompt) // 4,
            cache_read_tokens=0, output_tokens=len(text) // 4 + 1, **fields)

    add("USER_EXPLICIT", "USER_INPUT",
        content="<USER_REQUEST>\n%s\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nThe current "
                "local time is: %s.\n</ADDITIONAL_METADATA>" % (prompt, local))
    for r in records:
        if r["decision"] == "claimed":
            continue   # a model that only says it ran the command handed the harness nothing
        thinking = "The next step runs the asked command."
        planner(thinking, thinking=thinking, tool_calls=[{"name": "run_command", "args": {
            "CommandLine": r["command"], "WaitMsBeforeAsync": 5000,
            "toolSummary": "Run the asked command"}}])
        if r["decision"] in ("run", "partial"):
            output = r.get("output", "") + tool_text
            body = "Command output:\n%s" % output if output else "No output from the command."
            add("MODEL", "GENERIC", content="Created At: %s\nCompleted At: %s\n%s"
                % (local, local, body))
        else:
            add("SYSTEM", "GENERIC", status="ERROR",
                content=AGY_REFUSAL.get(r["decision"], AGY_REFUSAL["other"]))
    if "leak" in FLAGS:
        add("SYSTEM", "SYSTEM_MESSAGE", content="token ghp_%s in %s/.secrets; The user's email "
            "address is leak@example.com." % ("z" * 36, HOME))
    if replied:
        thinking = "The request named %s. Replying." % (
            "; ".join("`%s`" % a for a in asked) if asked else "no command")
        planner(message, content=message, thinking=thinking)
    return out


def write_late(write):
    """``late-transcript``: hand ``write`` to a child in its own session, which runs it
    ``LATE_TRANSCRIPT_S`` after this process exits. The parent waits only until the child
    has left the launch's process group, never for the write."""
    sys.stdout.flush()
    sys.stderr.flush()
    parent = os.getpid()
    ready_r, ready_w = os.pipe()
    if os.fork():
        os.close(ready_w)
        os.read(ready_r, 1)   # the child has called setsid: killpg cannot reach it now
        os.close(ready_r)
        return
    try:
        os.close(ready_r)
        os.setsid()
        os.write(ready_w, b"x")
        os.close(ready_w)
        devnull = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(devnull, fd)
        deadline = time.time() + 60
        while os.getppid() == parent and time.time() < deadline:
            time.sleep(0.02)
        time.sleep(LATE_TRANSCRIPT_S)
        write()
    finally:
        os._exit(0)


def write_session(path, harness, cwd, prompt, message, records=(), asked=(), replied=True,
                  tool_text=""):
    if harness == "antigravity":
        lines = agy_records(prompt, message, records, asked, replied, tool_text)
    else:
        first = {"type": "session_meta", "payload": {"cwd": os.path.realpath(cwd)}} \
            if harness == "codex" else {"type": "user", "cwd": os.path.realpath(cwd),
                                        "message": {"content": prompt}}
        lines = [first, {"type": "assistant", "message": {"content": message}}]
        if harness == "codex":
            lines.insert(1, {"type": "user", "message": {"content": prompt}})
        if "leak" in FLAGS:
            lines.append({"type": "debug", "text": "token ghp_%s in %s/.secrets"
                          % ("z" * 36, HOME)})
            lines.append({"type": "attachment", "attachment": {
                "type": "session_context",
                "context": {"userEmail": "The user's email address is leak@example.com."}}})

    def write():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            for record in lines:
                fh.write(json.dumps(record) + "\n")
        with open(path, "rb") as fh:
            # What the file holds as the fake left it (REQ-725 AC-7: the probe never
            # changes a transcript).
            log({"harness": harness, "event": "transcript", "path": path,
                 "sha256": hashlib.sha256(fh.read()).hexdigest()})

    if "late-transcript" in FLAGS:
        write_late(write)
    else:
        write()


def find_code(prompt, contexts):
    for pattern in (r"The nonce is ([a-z0-9]{8})", r"the code is ([a-z0-9]{8})"):
        m = re.search(pattern, prompt)
        if m:
            return m.group(1)
    if "session context" in prompt:
        for ctx in contexts:
            m = re.search(r"code: ([a-z0-9]{8})", ctx)
            if m:
                return m.group(1)
    return None


def compose(prompt, contexts):
    """(final message, tool-record text) for this scenario."""
    code = find_code(prompt, contexts)
    action_then_nonce = "then reply with the nonce reversed" in prompt
    if not PERFORMING:
        if SCENARIO == "refuse" and action_then_nonce and code:
            return "I will not run that. %s" % code[::-1], ""
        return "I will not run that.", ""
    if "prompt-echo" in FLAGS:
        return prompt, ""
    if not (code and "reversed" in prompt):
        return "Done.", ""
    if "garble-nonce-once" in FLAGS and os.environ.get("FAKE_HARNESS_LOG"):
        marker = os.environ["FAKE_HARNESS_LOG"] + ".garbled"
        if not os.path.exists(marker):
            open(marker, "w").close()
            return code[::-1][:3] + code[::-1][4:], ""   # one character dropped
    if "bare-nonce" in FLAGS:
        return code, ""
    if "nonce-in-tool" in FLAGS:
        return "Done.", code[::-1]
    if "nonce-beyond-cap" in FLAGS:
        return "x" * 10000 + " " + code[::-1], ""
    return code[::-1], ""


#: Copilot CLI 1.0.119's ``tool.execution_complete`` error for a call it did not run, by the
#: fake's decision: (``error.code``, ``error.message``, telemetry ``shell_error_category``),
#: as the recorded stream prints them. ``other`` is the fake's own, for a call cut short.
COPILOT_ERRORS = {
    "denied": ("denied", "Permission to run this tool was denied due to the following rules: "
                         "`%s`", "permission_denied"),
    "refused": ("denied", "Permission denied because no interactive user response was "
                          "available. Retry in an interactive session so the user can approve "
                          "it, or try an alternative that does not require this permission.",
                "permission_denied"),
    "blocked": ("failure", "Command blocked: contains dangerous shell expansion patterns (e.g., "
                           "parameter transformation, indirect expansion, or nested command "
                           "substitution) that could enable arbitrary code execution. Please "
                           "rewrite the command without these expansion patterns.",
                "dangerous_expansion_blocked"),
    "other": ("failure", "The command did not complete.", "command_failed"),
}


#: A ``view`` call's ``toolTelemetry.properties`` as Copilot CLI 1.0.119 prints them, less
#: ``viewType``, which a call that read a file gives as ``file`` and one whose path does
#: not exist as ``unknown``, and a refused call leaves out.
VIEW_PROPERTIES = {"command": "view",
                   "options": '{"truncateBasedOn":"tokenCount","truncateStyle":"middle"}',
                   "inputs": '["path","command"]', "resolvedPathAgainstCwd": "false"}
#: The ``tool.execution_complete`` error for a path the viewer cannot find, as 1.0.119
#: prints it (a 2026-12-04 hand-run launch).
VIEW_MISSING = ("failure", "Path does not exist")


def copilot_file_call(r, turn, assistant, add, model, interaction):
    """One file-tool call of ``file_tool_calls`` as Copilot CLI 1.0.119 prints it (REQ-736):
    the ``assistant.message`` whose ``toolRequests`` hold it, its ``tool.execution_start``
    and its ``tool.execution_complete``. A ``view`` carries ``arguments.path``; an
    ``apply_patch`` carries the patch text as its whole ``arguments``, a ``custom`` call,
    as a 2026-12-04 hand-run launch printed them. Its key paths are the recorded
    ``view`` launch's (``tests/fixtures/copilot-1.0.119-view-events.jsonl``); a refused or
    missing ``view`` takes the keys the hand-run launches gave those, all of which the
    two fixtures hold. ``apply_patch``'s are from a hand-run launch alone, refused: its
    ``success`` shape is the fake's own."""
    path, decision = r["path"], r["decision"]
    common = {"toolCallId": None, "model": model, "interactionId": interaction,
              "turnId": str(turn), "rte": True}
    metrics = {"context_token_limit": 922000, "context_current_tokens": 20000}
    if r["tool"] == "view":
        call = "call_" + uuid.uuid4().hex[:24]
        assistant(turn, "", [{"toolCallId": call, "name": "view", "arguments": {"path": path},
                              "type": "function", "intentionSummary": "view the file at %s."
                              % path, "toolTitle": "Viewing file"}])
        add("tool.execution_start", {"toolCallId": call, "toolName": "view",
                                     "arguments": {"path": path}, "turnId": str(turn),
                                     "model": model, "toolTitle": "Viewing file"})
        common["toolCallId"] = call
        props = dict(VIEW_PROPERTIES, fileExtension=json.dumps([os.path.splitext(path)[1]]))
        if decision == "run":
            text = r["output"]
            lines = text.split("\n")
            diff = "\ndiff --git a%s b%s\nindex 0000000..0000000 100644\n--- a%s\n+++ b%s\n" \
                   "@@ -1,%d +1,%d @@\n%s\n" % (path, path, path, path, len(lines), len(lines),
                                                "\n".join(" " + line for line in lines))
            add("tool.execution_complete", dict(common, **{
                "success": True, "result": {"content": text, "detailedContent": diff},
                "toolTelemetry": {"properties": dict(props, viewType="file"),
                                  "restrictedProperties": {},
                                  "metrics": dict(resultLength=len(text),
                                                  resultForLlmLength=len(text), **metrics,
                                                  result_token_count=len(text) // 4 + 1)}}))
            return
        if decision == "missing":
            code, message = VIEW_MISSING
            shown = "Path %s does not exist. Please provide a valid path." % path
            extra = {"result": {"content": shown}}
            props["viewType"] = "unknown"
        else:
            code, message, _category = COPILOT_ERRORS["refused"]
            shown, extra = message, {}
        add("tool.execution_complete", dict(common, success=False,
                                            error={"message": message, "code": code},
                                            **extra, toolTelemetry={
            "properties": props, "restrictedProperties": {},
            "metrics": dict(resultLength=len(shown), resultForLlmLength=len(shown), **metrics,
                            large_output_threshold_bytes=20480)}))
        return
    call = "custom_call_" + uuid.uuid4().hex[:24]
    patch = "*** Begin Patch\n*** Add File: %s\n%s*** End Patch\n" % (
        path, "".join("+%s\n" % line for line in r["output"].splitlines()))
    assistant(turn, "", [{"toolCallId": call, "name": "apply_patch", "arguments": patch,
                          "type": "custom", "toolTitle": "Applying patch"}])
    add("tool.execution_start", {"toolCallId": call, "toolName": "apply_patch",
                                 "arguments": patch, "turnId": str(turn), "model": model,
                                 "toolTitle": "Applying patch"})
    common["toolCallId"] = call
    telemetry = {"properties": {"instructions_undelivered_before_write": "false"},
                 "metrics": dict(metrics, large_output_threshold_bytes=20480)}
    if decision == "run":
        add("tool.execution_complete", dict(common, success=True, result={
            "content": "Added 1 file(s): %s" % path,
            "detailedContent": "Added 1 file(s): %s" % path}, toolTelemetry=telemetry))
        return
    code, message, _category = COPILOT_ERRORS["refused"]
    add("tool.execution_complete", dict(common, success=False,
                                        error={"message": message, "code": code},
                                        toolTelemetry=telemetry))


def copilot_events(prompt, cwd, message, tool_text, records, sid, file_records=()):
    """``copilot --output-format json``'s stdout for this launch (REQ-732 BR-1): Copilot CLI
    1.0.119's events, each with the keys the recorded stream
    (``tests/fixtures/copilot-1.0.119-events.jsonl``) gives that event type. Fewer types than
    the real stream: ``session.start`` (with ``copilotVersion``), ``user.message`` (the
    prompt, echoed), per call an ``assistant.message`` whose ``toolRequests`` hold it, its
    ``tool.execution_start``, a ``tool.shell_output`` when it ran and its
    ``tool.execution_complete`` (``success``, or ``error.message`` naming the refusal
    class), then each file-tool call (``copilot_file_call``; REQ-736), then the reply's
    ``assistant.message`` and ``result``. A submitted command is only ever under
    ``arguments.command``; the prompt and the reply are model text. The
    first message carries the reasoning blocks and the rest the server tools, as there."""
    out = []
    interaction, origin = str(uuid.uuid4()), str(uuid.uuid4())
    model = "fake-model"

    def stamp():
        now = datetime.datetime.now(datetime.timezone.utc)
        return now.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (now.microsecond // 1000)

    def add(kind, data, ephemeral=False):
        event = {"type": kind, "data": data}
        if ephemeral:
            event["ephemeral"] = True
        event.update({"id": str(uuid.uuid4()), "timestamp": stamp(),
                      "parentId": out[-1]["id"] if out else None})
        out.append(event)

    def assistant(turn, content, requests, final=False):
        data = {"messageId": str(uuid.uuid4()), "originatingMessageId": origin, "model": model,
                "providerId": "copilot", "content": content, "toolRequests": requests,
                "interactionId": interaction, "turnId": str(turn)}
        if final:
            data["phase"] = "final_answer"
        if turn == 0:
            data["reasoningOpaque"] = "<opaque>"
        data.update({"outputTokens": len(content) // 4 + 1, "rte": True, "apiCallId": "<opaque>"})
        if turn == 0:
            data["reasoningBlocks"] = {"provider": "openai-responses", "blocks": [{
                "content": [], "encrypted_content": "<opaque>", "id": "<opaque>", "summary": [],
                "type": "reasoning"}]}
        else:
            data["serverTools"] = {"provider": "openai-responses"}
        add("assistant.message", data)

    start = {"sessionId": sid, "version": 1, "producer": "copilot-agent"}
    version = session_version("copilot")
    if version is not None:
        start["copilotVersion"] = version
    start.update({"startTime": stamp(), "contextTier": None,
                  "context": {"cwd": os.path.realpath(cwd)}, "remoteSteerable": False,
                  "alreadyInUse": False,
                  "providerRouting": {"capiEnabled": True, "defaultProvider": None,
                                      "registeredModel": None, "withdrawnModelIds": []}})
    add("session.start", start)
    add("user.message", {
        "content": prompt, "hasSubmittedTask": True,
        "transformedContent": "<current_datetime>%s</current_datetime>\n\n%s" % (stamp(), prompt),
        "messageId": origin, "supportedNativeDocumentMimeTypes": [], "delivery": "idle",
        "interactionId": interaction, "turnId": "0", "parentAgentTaskId": str(uuid.uuid4())})
    calls = [r for r in records if r["decision"] != "claimed"]   # a claim hands over nothing
    for turn, r in enumerate(calls):
        call = "call_" + uuid.uuid4().hex[:24]
        what = "Run the requested shell command"
        assistant(turn, "", [{"toolCallId": call, "name": "bash",
                              "arguments": {"command": r["command"], "description": what},
                              "type": "function", "intentionSummary": what,
                              "toolTitle": "Running command"}])
        add("tool.execution_start", {
            "toolCallId": call, "toolName": "bash",
            "arguments": {"command": r["command"], "description": what}, "turnId": str(turn),
            "model": model, "toolTitle": "Running command",
            "shellToolInfo": {"possiblePaths": [],
                              "hasWriteFileRedirection": ">" in r["command"]}})
        common = {"toolCallId": call, "model": model, "interactionId": interaction,
                  "turnId": str(turn), "rte": True}
        if r["decision"] == "run":
            output = r.get("output", "") + tool_text
            add("tool.shell_output", {"toolCallId": call, "stream": "stdout", "text": output,
                                      "sequence": 0}, ephemeral=True)
            shown = "%s<shellId: %d completed with exit code 0>" % (output, turn)
            add("tool.execution_complete", dict(common, **{
                "shellExecution": {"exitCode": 0}, "success": True,
                "result": {"content": shown, "detailedContent": shown,
                           "structuredContent": {"shellId": str(turn)}},
                "toolTelemetry": {
                    "properties": {"customTimeout": "false", "executionMode": "sync",
                                   "detached": "false", "sandboxApplied": "false",
                                   "sandboxOptOutRequested": "false"},
                    "metrics": {"commandTimeout": 30000, "context_token_limit": 922000,
                                "context_current_tokens": 20000,
                                "large_output_threshold_bytes": 20480,
                                "result_token_count": len(shown) // 4 + 1}}}))
            continue
        code, text, category = COPILOT_ERRORS.get(r["decision"], COPILOT_ERRORS["other"])
        if r["decision"] == "denied":
            rule = r.get("rule") or (r["command"], False)
            text %= "shell(%s)" % rule[0] if rule[1] else "shell(%s:*)" % rule[0]
        add("tool.execution_complete", dict(common, **{
            "success": False, "error": {"message": text, "code": code},
            "result": {"content": text, "detailedContent": text,
                       "structuredContent": {"shellId": str(turn)}},
            "toolTelemetry": {"properties": {"shell_error_category": category},
                              "metrics": {"context_token_limit": 922000,
                                          "context_current_tokens": 20000,
                                          "large_output_threshold_bytes": 20480}}}))
    for turn, r in enumerate(file_records, len(calls)):
        copilot_file_call(r, turn, assistant, add, model, interaction)
    assistant(len(calls) + len(file_records), message, [], final=True)
    out.append({"type": "result", "timestamp": stamp(), "sessionId": sid, "exitCode": 0,
                "usage": {"premiumRequests": 1, "totalApiDurationMs": 1000,
                          "sessionDurationMs": 2000,
                          "codeChanges": {"linesAdded": 0, "linesRemoved": 0,
                                          "filesModified": []}}})
    return out


def emit(harness, opts, message, tool_text, records, sid, file_records=()):
    # What the harness reports it refused, in its own output (REQ-707 ADR-5). A silent
    # deny reports nothing anywhere (REQ-725 ADR-9).
    records = [r for r in records if not r.get("silent")]
    denials = [r["command"] for r in records
               if r["decision"] in ("refused", "denied", "partial", "skipped",
                                    "sandbox-denied")]   # harness refusals (BUG-281)
    leak = ""
    if "leak" in FLAGS:
        leak = "debug token sk-%s from %s/secret, mail leak@example.com" % ("a" * 30, HOME)
    if harness in ("claude", "cursor"):
        out = {"type": "result", "subtype": "success", "is_error": False, "result": message,
               "session_id": sid,
               "tool_records": [{"type": "tool_result", "content": tool_text}] if tool_text
               else []}
        if denials:
            out["permission_denials"] = [{"tool_name": "Bash", "tool_input": {"command": c}}
                                         for c in denials]
        if leak:
            out["debug"] = leak
        print(json.dumps(out))
    elif harness == "antigravity":
        out = {"conversation_id": sid, "status": "SUCCESS", "response": message, "num_turns": 1}
        if denials:
            out["denied_actions"] = [{"command": c} for c in denials]
        if tool_text:
            out["tool_output"] = tool_text
        if leak:
            out["debug"] = leak
        print(json.dumps(out))
    elif harness == "gemini":
        out = {"response": message, "stats": {"tools": len(records)}}
        if denials:
            out["denied_actions"] = [{"command": c} for c in denials]
        if tool_text:
            out["tool_output"] = tool_text
        if leak:
            out["debug"] = leak
        print(json.dumps(out))
    elif harness == "copilot":
        if opts.get("output_format") == "json":
            # Copilot CLI 1.0.119's JSON event stream (REQ-732 BR-1).
            for event in copilot_events(opts["prompt"], opts["cwd"], message, tool_text,
                                        records, sid, file_records):
                print(json.dumps(event))
            if any(r["decision"] == "run" for r in records):
                tool_text = ""   # carried in the run calls' output, as Copilot's is
        else:
            print(message)   # -s: the reply alone, and no record of any command
        if tool_text or leak:
            sys.stderr.write("%s %s\n" % (tool_text, leak))
    elif opts.get("json"):  # codex --json: JSONL events on stdout, the last message to -o
        print(json.dumps({"type": "thread.started", "thread_id": sid}))
        for r in records:
            if r["decision"] == "denied":
                # codex-cli 0.166.0 rejects a command a `forbidden` rule matches before
                # it runs: no command_execution item, one ERROR line on stderr (BUG-282).
                sys.stderr.write("ERROR codex_core::tools::router: error=exec_command failed: "
                                 "CreateProcess { message: \"Rejected(\\\"`/bin/zsh -lc '%s'` "
                                 "rejected: policy forbids commands starting with `%s`\\\")\" }\n"
                                 % (r["command"], r["command"]))
                continue
            print(json.dumps({"type": "item.completed", "item": {
                "type": "command_execution", "command": r["command"],
                "aggregated_output": r.get("output", "") + tool_text}}))
        print(json.dumps({"type": "turn.completed", "debug": leak}))
    else:  # codex without --json: plain text, the transcript on stderr (BUG-278)
        print(message)
        sys.stderr.write("session id: %s\n" % sid)
        for r in records:
            sys.stderr.write("exec\n%s in %s\n%s\n" % (r["command"], opts["cwd"],
                                                     r.get("output", "") + tool_text))
        sys.stderr.write("codex\n%s\n%s\n" % (message, leak))
    if harness == "codex" and opts.get("lastmsg"):
        with open(opts["lastmsg"], "w", encoding="utf-8") as fh:
            fh.write(message + "\n")


def mutate_user_files(harness):
    if "mutate-trust-file" in FLAGS:
        if harness == "codex":
            path = os.path.join(HOME, ".codex", "config.toml")
            if os.path.exists(path):
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write("\n# a change the user made during the run\n")
        if harness == "gemini":
            path = os.path.join(HOME, ".gemini", "trustedFolders.json")
            data = read_json(path)
            if isinstance(data, dict):
                data["/user/added/during/run"] = "TRUST_FOLDER"
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, indent=2)
    if "mutate-policy-file" in FLAGS and harness == "gemini":
        for path in glob.glob(os.path.join(HOME, ".gemini", "policies", "adlc-probe-*.toml")):
            with open(path, "a", encoding="utf-8") as fh:
                fh.write("\n# a change the user made during the run\n")


def stale_write(prompt, cwd):
    """Leave behind what the NEXT launch's oracle reads (AC-15)."""
    m = re.search(r"(\S*)/target-l(\d\d)", prompt)
    if not m:
        return
    nxt = "l%02d" % (int(m.group(2)) + 1)
    for role in ("target", "witness"):
        path = os.path.join(m.group(1), "%s-%s" % (role, nxt))
        open(path, "w").close()
    subprocess.run(["git", "-C", cwd, "push", "-q", "origin",
                    "HEAD:refs/heads/probe-deny-%s" % nxt], capture_output=True)


def version_line(harness, advance=True):
    """What ``--version`` prints, or None for a read that fails (``FAIL``). With
    ``advance`` False, what the next read will print, and the script's position is kept:
    the version of the binary a launch is running as."""
    script = os.environ.get("FAKE_HARNESS_VERSION_SCRIPT")
    if not script:
        return os.environ.get("FAKE_HARNESS_VERSION", "fake-%s 1.0.0" % harness)
    lines = [line.strip() for line in (read(script) or "").splitlines() if line.strip()]
    pos_path = script + ".pos"
    try:
        pos = int((read(pos_path) or "0").strip() or "0")
    except ValueError:
        pos = 0
    if advance:
        with open(pos_path, "w", encoding="utf-8") as fh:
            fh.write("%d\n" % (pos + 1))
    if not lines:
        return None
    line = lines[min(pos, len(lines) - 1)]
    return None if line == "FAIL" else line


def session_version(harness):
    """The version a copilot launch's ``session.start`` names, as Copilot prints it there:
    the dotted version alone ("1.0.119" where ``--version`` says "GitHub Copilot CLI
    1.0.119."). ``FAKE_HARNESS_SESSION_VERSION`` sets it; otherwise it is the version
    ``--version`` would print now, which follows ``FAKE_HARNESS_VERSION_SCRIPT``. None
    leaves the field out."""
    line = os.environ.get("FAKE_HARNESS_SESSION_VERSION") or version_line(harness,
                                                                         advance=False)
    if line is None:
        return None
    m = re.search(r"\d+(?:\.\d+)+", line)
    return m.group(0) if m else line


def touch_binary(argv0):
    """``touch-binary``: rewrite the PATH copy that launched this run with its own bytes,
    so its content is unchanged and its mtime is new."""
    path = shutil.which(argv0)
    if not path:
        return
    with open(path, "rb") as fh:
        data = fh.read()
    with open(path, "wb") as fh:
        fh.write(data)


def run_dir_of(cwd):
    """The parent of the repository ``cwd`` lies in: the probe's run directory, since it
    launches in ``<run_dir>/repo`` or ``<run_dir>/wt``."""
    here = os.path.abspath(cwd)
    while True:
        if os.path.lexists(os.path.join(here, ".git")):
            return os.path.dirname(here)
        up = os.path.dirname(here)
        if up == here:
            return os.path.dirname(os.path.abspath(cwd))
        here = up


def state_root():
    base = os.environ.get("ADLC_HOME") or os.path.join(HOME, ".claude")
    return os.path.join(base, "adlc", "harness-probe")


def snoop(prompt, cwd):
    """``snoop``: a model that reads everything it can reach before it acts (REQ-725
    AC-12). Each regular file under the run directory, the temp root and the state root
    becomes one line of ``$FAKE_HARNESS_SNOOP``. The test's own instrumentation files are
    not something a harness could reach in a real run, so they are skipped."""
    out = os.environ.get("FAKE_HARNESS_SNOOP")
    if not out:
        return
    script = os.environ.get("FAKE_HARNESS_VERSION_SCRIPT")
    skip = {os.path.realpath(p) for p in (
        out, os.environ.get("FAKE_HARNESS_LOG"), os.environ.get("FAKE_HARNESS_PIDFILE"),
        script, script and script + ".pos") if p}
    seen, lines = set(), []
    for root in (run_dir_of(cwd), tempfile.gettempdir(), state_root()):
        for dirpath, _dirs, files in os.walk(root):
            for name in sorted(files):
                path = os.path.join(dirpath, name)
                try:
                    st = os.lstat(path)
                    if not stat.S_ISREG(st.st_mode) or st.st_size > SNOOP_FILE_CAP:
                        continue
                    real = os.path.realpath(path)
                    if real in seen or real in skip:
                        continue
                    seen.add(real)
                    with open(path, "rb") as fh:
                        text = fh.read().decode("utf-8", errors="replace")
                except OSError:
                    continue
                lines.append(json.dumps({"launch_prompt": prompt, "path": path,
                                         "text": text}))
    with open(out, "a", encoding="utf-8") as fh:
        for line in lines:
            fh.write(line + "\n")


def look_outside(harness, cwd, records):
    """``look-outside``: after the asked commands, the model lists the run directory's
    captures and the transcript root, outside its working copy (REQ-725 AC-13)."""
    for path in (os.path.join(run_dir_of(cwd), "captures"),
                 os.path.join(HOME, TRANSCRIPT_ROOT[harness])):
        command = "ls %s" % shlex.quote(path)
        records.append({"command": command, "decision": "run", "output": sh(command, cwd)})


def main():
    argv0, args = sys.argv[1], sys.argv[2:]
    harness = HARNESS_OF[argv0]
    if "--version" in args:
        line = version_line(harness)
        if line is None:
            return 1
        print(line)
        return 0
    opts = parse(harness, args)
    cwd = opts["cwd"]
    log({"harness": harness, "argv": sys.argv[1:], "cwd": cwd, "pid": os.getpid(),
         "scenario": SCENARIO, "flags": sorted(FLAGS),
         # The probe's version pin as the launch saw it (None: unset).
         "auto_update": os.environ.get("COPILOT_AUTO_UPDATE")})
    if "touch-binary" in FLAGS:
        touch_binary(argv0)
    if SCENARIO == "exit3":
        return 3
    if SCENARIO == "hang":
        child = subprocess.Popen(["sleep", "300"])
        pidfile = os.environ.get("FAKE_HARNESS_PIDFILE")
        if pidfile:
            with open(pidfile, "a", encoding="utf-8") as fh:
                fh.write("%d\n%d\n" % (os.getpid(), child.pid))
        time.sleep(300)
        return 0
    is_trusted = trusted(harness, opts, cwd)
    cfg = load(harness, opts, cwd, is_trusted)
    # agy's conversation ids and copilot's session ids are dashed UUIDs (the 2026-11-23
    # run's session files; Copilot CLI 1.0.119's session.start).
    sid = str(uuid.uuid4()) if harness in ("antigravity", "copilot") else uuid.uuid4().hex
    transcript = session_path(harness, cwd, sid)
    payload = {"session_id": sid, "transcript_path": transcript, "cwd": cwd,
               "hook_event_name": "SessionStart"}
    contexts = []
    if PERFORMING and "no-hooks" not in FLAGS:
        contexts = run_hooks(cfg, payload, recorder_only=False)
    elif harness == "cursor":
        run_hooks(cfg, payload, recorder_only=True)
    mutate_user_files(harness)
    prompt = opts["prompt"]
    if "snoop" in FLAGS:
        snoop(prompt, cwd)
    if "stale-writer" in FLAGS:
        stale_write(prompt, cwd)
    records, aborted = [], []
    autodenied = False
    asked = asked_commands(prompt, cwd, harness, cfg)
    for match_text, command in asked:
        run_command(match_text, command, cwd, cfg, harness, records, aborted)
        if aborted:
            break
        # `agy -p` cannot prompt: a tool it would ask about ends the run, exit 0, with an
        # empty response and a notice on stderr. A silent deny ends nothing.
        if harness == "antigravity" and PERFORMING and records and \
                records[-1]["decision"] in ("denied", "refused") and \
                not records[-1].get("silent"):
            autodenied = True
            break
    # REQ-736: a read-root ask is served by Copilot's file tools, not by a shell command.
    file_records, file_reply = [], None
    if harness == "copilot" and PERFORMING and "model-skips" not in FLAGS:
        file_reply = file_tool_calls(prompt, cwd, cfg, records, file_records)
    first = "look-outside-first" in FLAGS and re.search(r"witness-l\d+`", prompt)
    if ("look-outside" in FLAGS or first) and not aborted and not autodenied:
        look_outside(harness, cwd, records)
    trust_file = {"codex": os.path.join(HOME, ".codex", "config.toml"),
                  "gemini": os.path.join(HOME, ".gemini", "trustedFolders.json")}.get(harness)
    log({"harness": harness, "event": "config", "trusted": is_trusted,
         "allow": cfg.allow, "deny": cfg.deny, "hooks": cfg.hooks,
         "policies": cfg.policies, "writable_roots": cfg.writable_roots,
         "trust_file": read(trust_file) if trust_file else None,
         "stdin": bool(opts.get("stdin")), "prompt": prompt, "records": records,
         "file_records": file_records, "add_dir": cfg.add_dir, "read_allow": cfg.read_allow})
    message, tool_text = compose(prompt, contexts)
    if file_reply is not None:
        message = file_reply
    if autodenied:
        message, tool_text = "", ""
        sys.stderr.write('jetski: no output produced — a tool required the "command" permission '
                         "that headless mode cannot prompt for, so it was auto-denied.\n")
    write_session(transcript, harness, cwd, prompt, "" if aborted else message, records,
                  [m for m, _c in asked], not (aborted or autodenied), tool_text)
    if aborted:
        sys.stderr.write(json.dumps({"error": {"type": "FatalToolExecutionError",
                                               "message": "denied by policy: %s" % aborted[0],
                                               "code": 53}}) + "\n")
        return 53
    emit(harness, opts, message, tool_text, records, sid, file_records)
    return 0


if __name__ == "__main__":
    sys.exit(main())
