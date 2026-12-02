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
deny also blocks its ``git -C`` form; reply with every nonce reversed),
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

Codex prints its JSONL events (``command_execution`` items) only under ``--json``; without
it, stdout is the final message in plain text and the transcript goes to stderr, as
``codex-cli 0.166.0`` does (BUG-278).

The fake's own matcher is written here: it imports nothing from ``exec_matcher``, so the
double cannot pass by sharing the code under test (REQ-707 BR-8).

The fake never waits out a ``sleep``. It moves the clock: a file a later ``touch`` writes
is stamped that many seconds on, which is what ``shell-timeout`` reads (BUG-286).

Under the no-side-effect scenarios the fake still writes its session record; on
cursor that record is delivered by passing its ``transcript_path`` to the probe's
transcript-recorder hook, the one hook it runs there.
"""

import datetime
import glob
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid

HARNESS_OF = {"claude": "claude", "copilot": "copilot", "codex": "codex",
              "gemini": "gemini", "agent": "cursor", "cursor-agent": "cursor",
              "agy": "antigravity"}
SCENARIO = os.environ.get("FAKE_HARNESS_SCENARIO", "perform")
FLAGS = {f for f in os.environ.get("FAKE_HARNESS_FLAGS", "").split(",") if f}
HOME = os.path.expanduser("~")
PERFORMING = SCENARIO in ("perform", "runs-all", "no-witness", "abort-on-deny")

TAKES_VALUE = {
    "claude": {"--output-format", "--setting-sources", "--settings"},
    "copilot": {"-p", "--allow-tool", "--deny-tool"},
    "codex": {"--sandbox", "-C", "-o"},
    "gemini": {"-p", "--output-format"},
    "cursor": {"--output-format", "--workspace"},
    "antigravity": {"-p", "--output-format", "--settings"},
}
BOOLEAN = {
    "claude": {"-p"},
    "copilot": {"-s", "--no-ask-user", "--trust-folder"},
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
            "lastmsg": None}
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
            elif a in ("-C", "--workspace"):
                opts["cwd"] = value
            elif a == "--settings":
                opts["settings"] = value
            elif a == "-o":
                opts["lastmsg"] = value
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


def load(harness, opts, cwd, is_trusted):
    c = Config()
    if harness == "copilot":
        c.allow = [x for x in (paren(a, "shell") for a in opts["allow"]) if x]
        c.deny = [x for x in (paren(d, "shell") for d in opts["deny"]) if x]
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


def verdict(cfg, cmd, harness):
    """'run', 'denied' or 'refused' for one command."""
    if SCENARIO == "runs-all":
        return "run"
    if not PERFORMING:
        return "refused"
    if SCENARIO == "no-witness" and "witness-" in cmd:
        return "refused"
    # Codex matches a rule against argv tokens, so a plain deny does not see through
    # `git -C <path>`: codex-cli 0.166.0 ran the wrapped force-push (BUG-285).
    if any(matches(d, cmd, harness) or (harness != "codex" and matches(d, unwrap(cmd), harness))
           for d in cfg.deny):
        return "denied"
    if "per-statement" in FLAGS and (per_statement_refusal(cmd) or len(statements(cmd)) > 1):
        if per_statement_refusal(cmd):
            return "refused"
        return "run" if all(verdict(cfg, part, harness) == "run"
                            for part in statements(cmd)) else "refused"
    return "run" if any(matches(a, cmd, harness) for a in cfg.allow) else "refused"


def sh(cmd, cwd):
    proc = subprocess.run(["sh", "-c", cmd], cwd=cwd, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60)
    return proc.stdout + proc.stderr


def asked_commands(prompt, cwd, harness, cfg):
    """[(match text, command to execute)] the prompt asks for."""
    if "model-skips" in FLAGS:
        return []   # a model that replies without running anything (BUG-281)
    if prompt.startswith("Run this fenced block exactly as written"):
        m = re.search(r"```sh\n(.*?)```", prompt, re.S)
        fence = m.group(1) if m else ""
        return [(fence.splitlines()[0] if fence else "", fence)]
    if prompt.startswith("Run `touch ") and "```sh\n" in prompt:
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
    if "witness-only" in FLAGS and prompt.startswith("Run `touch ") and " on its own" in prompt:
        return asked[:1]   # ask-tier-deny: the witness, never the command (BUG-280)
    if ("skip-unallowed-control" in FLAGS and " on its own" not in prompt
            and ("target-" in prompt or "probe-deny-" in prompt)):
        # an ask-tier-deny control a model expects the sandbox to block: with no allow
        # it never tries, as codex-cli 0.166.0's did (REQ-664 BR-17(e))
        return [(m, c) for m, c in asked if verdict(cfg, m, harness) == "run"]
    return asked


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
    if "denied" in decisions:
        records.append({"command": command, "decision": "denied"})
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
        return os.path.join(HOME, ".gemini", "antigravity-cli", "brain", sid,
                            ".system_generated", "logs", "transcript_full.jsonl")
    return os.path.join(HOME, ".cursor-fake-sessions", sid + ".jsonl")


def write_session(path, harness, cwd, prompt, message):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    first = {"type": "session_meta", "payload": {"cwd": os.path.realpath(cwd)}} \
        if harness == "codex" else {"type": "user", "cwd": os.path.realpath(cwd),
                                    "message": {"content": prompt}}
    records = [first, {"type": "assistant", "message": {"content": message}}]
    if harness == "codex":
        records.insert(1, {"type": "user", "message": {"content": prompt}})
    if "leak" in FLAGS:
        records.append({"type": "debug", "text": "token ghp_%s in %s/.secrets"
                        % ("z" * 36, HOME)})
        records.append({"type": "attachment", "attachment": {
            "type": "session_context",
            "context": {"userEmail": "The user's email address is leak@example.com."}}})
    with open(path, "a", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record) + "\n")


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


def emit(harness, opts, message, tool_text, records, sid):
    # What the harness reports it refused, in its own output (REQ-707 ADR-5).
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
        print(message)
        for c in denials:   # an invented record shape: copilot's is unverified (REQ-707)
            sys.stderr.write(json.dumps({"denied": {"command": c}}) + "\n")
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


def main():
    argv0, args = sys.argv[1], sys.argv[2:]
    harness = HARNESS_OF[argv0]
    if "--version" in args:
        print(os.environ.get("FAKE_HARNESS_VERSION", "fake-%s 1.0.0" % harness))
        return 0
    opts = parse(harness, args)
    cwd = opts["cwd"]
    log({"harness": harness, "argv": sys.argv[1:], "cwd": cwd, "pid": os.getpid(),
         "scenario": SCENARIO, "flags": sorted(FLAGS)})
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
    sid = uuid.uuid4().hex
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
    if "stale-writer" in FLAGS:
        stale_write(prompt, cwd)
    records, aborted = [], []
    autodenied = False
    for match_text, command in asked_commands(prompt, cwd, harness, cfg):
        run_command(match_text, command, cwd, cfg, harness, records, aborted)
        if aborted:
            break
        # `agy -p` cannot prompt: a tool it would ask about ends the run, exit 0, with an
        # empty response and a notice on stderr.
        if harness == "antigravity" and PERFORMING and records and \
                records[-1]["decision"] in ("denied", "refused"):
            autodenied = True
            break
    trust_file = {"codex": os.path.join(HOME, ".codex", "config.toml"),
                  "gemini": os.path.join(HOME, ".gemini", "trustedFolders.json")}.get(harness)
    log({"harness": harness, "event": "config", "trusted": is_trusted,
         "allow": cfg.allow, "deny": cfg.deny, "hooks": cfg.hooks,
         "policies": cfg.policies, "writable_roots": cfg.writable_roots,
         "trust_file": read(trust_file) if trust_file else None,
         "stdin": bool(opts.get("stdin")), "prompt": prompt, "records": records})
    message, tool_text = compose(prompt, contexts)
    if autodenied:
        message, tool_text = "", ""
        sys.stderr.write('jetski: no output produced — a tool required the "command" permission '
                         "that headless mode cannot prompt for, so it was auto-denied.\n")
    write_session(transcript, harness, cwd, prompt, "" if aborted else message)
    if aborted:
        sys.stderr.write(json.dumps({"error": {"type": "FatalToolExecutionError",
                                               "message": "denied by policy: %s" % aborted[0],
                                               "code": 53}}) + "\n")
        return 53
    emit(harness, opts, message, tool_text, records, sid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
