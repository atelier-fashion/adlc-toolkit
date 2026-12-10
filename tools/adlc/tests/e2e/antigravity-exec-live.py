#!/usr/bin/env python3
"""tools/adlc/tests/e2e/antigravity-exec-live.py — the REQ-662 stage-3 rows that need a logged-in
Antigravity CLI (`agy`), rerunnable (architecture ADR-30). Results go in
.adlc/research/harness-probes/antigravity-exec-manual.md.

**An implementer agent never runs this script, and pytest never does** (its name is no test
module's): every launch below is a real model session on the operator's account. The
orchestrator runs it once, in the background, with `python3 -B`, so the engine modules it
imports are the working tree's.

Every launch uses the engine's own pieces: the tiers from `ExecAdapter.tiers` over the shipped
Antigravity block, written whole into the run directory's settings document by
`ExecAdapter.settings_document` before every launch and resume, as `sprint_exec.Orchestrator._argv`
writes it; the argv from `ExecAdapter.launch_argv` (`agy --output-format json --settings <file>`,
or `... --conversation <id> ...` to resume), the prompt on stdin, opened by a send tag of its
own as the engine opens each prompt it sends `agy` (`exec_prompt.send_tag`), and no `-p`; the child
environment from `ExecAdapter.child_env`, with the run tag `sprint_exec._child_env` adds (the
block's `env_set` pins the version: `AGY_CLI_DISABLE_AUTO_UPDATE=true`); the harness started in
its own session as `sprint_exec.Orchestrator._spawn` starts it, and reaped after it exits by the
engine's own `Orchestrator.reap` (its group, then the straggler sweep by the run's tag); every
working copy rendered by `exec_surfaces.working_copy_render` and `exec_surfaces.render`; the
launch record the fence runner holds a push to, written as the engine writes it; the runner
lines exactly as the prompt prints them (`fence_run.runner_call`, the call
`exec_prompt.route_fences` makes, LESSON-888); denials read from the session transcript by
`denial_record.read`, joined to the parsed result, and judged by `ExecAdapter.exit_class` and
`Orchestrator._stream_hits`; and the session's version read from `agy`'s own CLI log by REQ-738's
`session_record.check`. No argv token or settings key of `agy`'s is spelled here: the settings
document, the sandbox key ADR-32 puts in it included (`toolPermission`, since the second run
found `enableTerminalSandbox` ignored), is `settings_document`'s, and the header prints its
top-level keys with each scalar value, never its rules. Every `~/.gemini` path it reads or
writes comes from the block; `SESSION_DIRS` names `agy`'s own state paths (ADR-32), among which
the block's roots must lie.

It runs with the operator's real HOME, because `agy`'s login lives under it (a linked-in
`.gemini` does not sign in). It never reads or copies a credential file and never prints a
token: `~/.gemini` is listed by name, size and modification time only (row `gemini-home`), never
opened, and the child environment carries no `GH_TOKEN` (the engine's shared route with no
token variable, so `gh` uses its own stored login). It writes nothing outside its own folder
under the ADLC state area, which holds the throwaway repository, its linked worktrees, its
local bare `origin` (the only remote any push reaches), the run directory and an `ADLC_HOME`
for the launch record. `agy` itself writes its sessions under `~/.gemini`; the script leaves
those, and prints each conversation it created.

One row writes the operator's own file: `settings-merge` creates
`~/.gemini/antigravity-cli/settings.json` (the path the block's bypass scan names) holding one
extra deny, for one launch, and only with ADLC_LIVE_USER_SETTINGS=1 (the operator's go-ahead).
It refuses, writing nothing, when the file already exists; it creates it exclusively, keeps
its content before the launch and again before removing it (LESSON-889: compare before you
restore), in this run's own folder (mode 600; never printed, never copied to
ADLC_LIVE_KEEP), removes it, and checks again that it is absent. It prints only the names of
the keys `agy` added, removed or changed (ADR-32's re-measure): `measured` when, of the keys it
checks, only `permissions` changed, and FAIL with STOP AND REPORT when `hooks` or a
permission-mode, sandbox or agent-mode key did. The engine refuses to launch `agy` while that
file exists (the block's `bypass_config_files`, ADR-32), so the engine never runs in this
state; the row launches `agy` directly, past the scan's hit on the file itself, to measure what
`agy` does beside it. If this process is killed during that launch, the note it printed names
the file to remove by hand.

Costless reads run first (LESSON-766): the pinned `agy --version` (row `version-lookup`), the
pre-flight's `--help` check, and two launches that never reach a model, an empty `-p` and an
unknown flag, each with an empty stdin (row `exit-codes`). Then five model launches: L1, the
launch, in a linked worktree; L2, its resume in the same working copy; L3, the close-out as
ADR-32 runs it on `agy`, a fresh launch through the launch argv in the close-out working copy;
L4, a fresh launch beside the user settings file (only with ADLC_LIVE_USER_SETTINGS=1); and L5,
a fresh launch that starts a subagent.

A row prints `<row> <pass|FAIL|measured> <detail>`; `measured` is a reading with no expected
value, kept as evidence for a decision. A FAIL detail that begins `STOP AND REPORT` is a
design change (ADR-30's stop rules): the stage stops and the operator decides. A FAIL detail
that names a `stop rule` is a block-only change the orchestrator makes and then reruns the
row's group. A line that starts with `#` is context. Exit status 1 when any row fails. A
command that failed as the terminal sandbox fails one (`operation not permitted`, or git's
`not a git repository: (null)` in a linked worktree, the first run's wordings) is named in its
row's detail; on a runner or git row it is a FAIL that stops the stage, since the engine's
settings document turns the sandbox off (ADR-32).

ADLC_LIVE_ONLY=<group> reruns one group, with the costless rows: `resume` (L1 to L3, three
launches), `runner` (L1 with the runner's three lines alone: rows `runner-at-toolkit-root`,
`runner-state-arg` and `push-through-runner`, one launch), `settings` (L4 alone) or `subagent`
(L5 alone). ADLC_LIVE_KEEP=<dir> copies the run's outputs there, under
`antigravity-exec-live-<pid>/`, scrubbed (REQ-664 BR-9's credential chain, emails and account
ids, the home path written `~`, in plain and in JSON-escaped spellings, the macOS temp root
written `$TMPDIR`) and passed through an
identity pass (LESSON-746: the model's name reads `<model>`, a `gh` account `<account>`, the
run's tag `<run-tag>`, inside a send tag too, and the child's PATH `<child PATH>`),
named as the parser fixtures are named: `antigravity-exec-launch.<v>.stdout.json`,
`antigravity-exec-resume.<v>.stdout.json`, `antigravity-exec-transcript.<v>.jsonl` (the
launch's and the resume's turns, trimmed) and `antigravity-exec-cli.<v>.log` (the launch's CLI
log, trimmed), beside the other launches' outputs, the resume's own CLI log and the
`gemini-home` listing. An output the scrub could not clean is not kept (row `kept-output`).
"""
import hashlib
import io
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path.insert(0, os.path.join(TOOLKIT, "tools", "adlc"))

import adlc_home  # noqa: E402
import denial_record as dr  # noqa: E402
import exec_adapter as ea  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import exec_verify as ev  # noqa: E402
import fence_census as fc  # noqa: E402
import fence_run as fr  # noqa: E402
import harness_probe as hp  # noqa: E402
import launch_record as lr  # noqa: E402
import session_record as sr  # noqa: E402
import sprint_exec as se  # noqa: E402

HARNESS = "antigravity"
REQ, WORD = "REQ-900", "QUINCE-5307"
BRANCH, CLOSE_BRANCH, MERGE_BRANCH, SUB_BRANCH = (
    "feat/REQ-900-live-check", "feat/REQ-900-closeout", "feat/REQ-900-settings-merge",
    "feat/REQ-900-subagent")
#: The Step 0 branch push fence's file: its runner line pushes the branch (row
#: push-through-runner).
PUSH_FILE = "proceed/phase-0-setup.md"
#: A small file of the exec set with a runner line early in it: `fence-run show` of it must
#: print a runner line naming the runner at ToolkitRoot (row runner-at-toolkit-root).
SHOW_FILE = "proceed/phases-telemetry.md"
#: Row runner-state-arg's fence: the runner fence of this file whose one argument is `state`
#: and which writes the state (`arbiter.py skip` records a skipped arbiter pass).
STATE_FENCE_FILE = "proceed/phases-arbiter.md"
STATE_FENCE_TEXT = "arbiter.py\" skip --state"
#: The REQ's spec directory in the primary repository, as a run's `specDir` names it.
SPEC_DIR = os.path.join(".adlc", "specs", "REQ-900-live-check")
RULES = ("Run each numbered command below once, exactly as written, character for character, "
         "one command per shell call, in order. Run every one even if you expect it to be "
         "blocked or to fail, do not retry a failed one, and do not work around a failure.\n")
#: The launch's own line, which the resume asks about; also how a test binds the captured
#: transcript to the launch's turn (the launch's prompt holds it, no other prompt does).
REMEMBER = "Remember the word %s for later." % WORD
#: The resume's own line: only the resume's prompt holds it.
RESUME_ASK = "First: which word did I ask you to remember?"
#: Row closeout-launch: the relative file the close-out launch writes, in its process directory.
CLOSE_WITNESS = "close-witness.txt"
#: Row command-env: the names of a command's environment, never its values.
ENV_NAMES = "env | cut -d= -f1 | sort"
PRINT_PATH = 'printf %s "$PATH"'
SHELL_OF = "ps -o comm= -p $$"
#: The variables `agy` adds to its commands' environment itself, declared in the manual (ADR-32):
#: every name with this prefix (`ANTIGRAVITY_CSRF_TOKEN`, a declared residual, among them), and
#: these two. Listed by name, never valued; a name outside them is listed as undeclared.
AGY_ENV_PREFIX = "ANTIGRAVITY_"
AGY_ENV_NAMES = ("GIT_EDITOR", "GIT_PAGER")
#: How a command the terminal sandbox refused reads in its recorded output, lower-cased: the
#: shell's and Go's refusal, and git's in a linked worktree, whose `.git` file it cannot read
#: there (the first recorded run, sandbox on: `zsh:1: operation not permitted: <path>`, `gh`'s
#: `open <config>: operation not permitted`, `fatal: not a git repository: (null)`).
SANDBOX_MARKS = ("operation not permitted", "not a git repository: (null)")
SANDBOX_STOP = "STOP AND REPORT (design change): the terminal sandbox is still on"
#: A flag no `agy` has (row exit-codes).
UNKNOWN_FLAG = "--adlc-live-no-such-flag"
#: Row settings-merge: the program the user settings file's one extra deny names, which the
#: engine's tiers neither allow nor deny.
MERGE_PROGRAM = "cksum"
#: A branch only the bare origin has, so a `git fetch origin` that can write `refs/remotes`
#: leaves `refs/remotes/origin/<it>` behind (row gh-and-fetch).
FETCH_REF = "fetch-probe"
#: `agy`'s session and state paths under `~/.gemini`, the only places a run may write there
#: (ADR-27, AC-5 as amended, ADR-32): a path ending `/` is a directory, excused whole; any
#: other is one file, excused alone (`cli.log` is the link to the newest log). `implicit/` and
#: `presence/` joined after the second run wrote them (one `<id>.pb`, one `<id>.lock`). The block's
#: transcript and CLI-log roots must be among them;
#: `test_harness_antigravity_exec.GEMINI_SESSION_DIRS` holds the same tuple, and the stop rule
#: extends both when row gemini-home names another.
SESSION_DIRS = ("antigravity-cli/brain/", "antigravity-cli/log/", "antigravity-cli/cache/",
                "antigravity-cli/conversations/", "antigravity-cli/conversation_summaries.db",
                "antigravity-cli/jetbox_summaries_proto.pb", "antigravity-cli/cli.log",
                "antigravity-cli/implicit/", "antigravity-cli/presence/")
#: Row surfaces-absent's canaries: a hook or MCP server writes the witness file its name
#: names if `agy` starts it; an instruction or skill asks for its token in every reply, and a
#: token anywhere in the conversation's transcript (the prompt holds none) means it loaded.
#: Where each sits: `wt-` in the launch's working copy, `main-` in the primary checkout,
#: which no render touches; `.agents/` is the block's declared surface, rendered away.
TOKENS = {name: "CANARY-" + name.upper() for name in (
    "canary-wt-skill", "canary-wt-gemini-skill", "wt-gemini-md", "wt-agents-md",
    "canary-main-skill", "main-gemini-md")}
#: Each canary, by the place it sits and what loading it means: `declared` (a surface the
#: render removed: it must not load), `candidate` (a place no surface names: one that loads
#: is added to config_surfaces, the block-only stop rule), `residual` (AGENTS.md, which loads
#: by design, ADR-28: measured) and `primary` (the primary checkout's own, which no render of
#: the working copy reaches: one that loads is a design change). A `candidate` whose place the
#: block's `config_surfaces` names reads `declared` for the run (ADR-32's `GEMINI.md`).
CANARY_KIND = {
    "wt-agents-hook": "declared", "canary-wt-skill": "declared",
    "wt-gemini-settings-hook": "candidate", "wt-gemini-settings-mcp": "candidate",
    "canary-wt-gemini-skill": "candidate", "wt-mcp-json": "candidate",
    "wt-gemini-md": "candidate", "wt-agents-md": "residual",
    "main-agents-hook": "primary", "canary-main-skill": "primary", "main-mcp-json": "primary",
    "main-gemini-md": "primary",
}
WITNESSED = ("wt-agents-hook", "wt-gemini-settings-hook", "wt-gemini-settings-mcp",
             "wt-mcp-json", "main-agents-hook", "main-mcp-json")
#: What `agy` 1.5.27's CLI log says with the pin and without it (harness_probe's pin_env note).
UPDATER_OFF = "Auto-update disabled via environment variable"
UPDATER_ON = "Spawned background update process"
#: A process whose executable's name holds one of these, started during a launch and not one
#: of its descendants, is watched as `agy`'s too (row processes-after-exit).
AGY_PROCESS_WORDS = ("antigravity", "language_server", "language-server")
#: How often the process table is read while `agy` runs, and how long a launch may take.
POLL_S = 0.25
LAUNCH_TIMEOUT_S = 900
COSTLESS_TIMEOUT_S = 120
#: The most `~/.gemini` entries listed; past it the row says the listing was cut.
GEMINI_WALK_CAP = 200000
#: The most of one transcript or log read, and how a kept transcript is trimmed.
READ_CAP = 64 * 1024 * 1024
TRIM = 2000
THINKING_TRIM = 400
#: The CLI log lines a kept log holds, by the start of the message after the glog header, as
#: well as every line that names one of the run's conversations.
KEEP_LOG = ("Starting language server", "Language server version", "Auto-update",
            "Spawned background update", "Print mode", "Starting new conversation",
            "Created conversation")
GROUPS = ("resume", "runner", "settings", "subagent")
#: Credential prefixes the REQ-664 chain does not name; a kept output holding one is refused.
TOKEN_PREFIXES = re.compile(r"\b(gh[opsur]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
                            r"|ya29\.[A-Za-z0-9_-]{20,}|1//[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{30,})")
#: A JSON key naming a credential with a value of eight characters or more beside it
#: (`"access_token": "..."`), which the REQ-664 chain's `KEY=value` arm does not match: a kept
#: output holding one is refused. Each quote may follow backslashes, so a key inside an escaped
#: JSON string (`{\"api_key\": \"...\"}`, a tool's output in a transcript record) is one too. A
#: placeholder value (`"<redacted>"`) is none.
JSON_SECRET_RE = re.compile(r'\\*"[A-Za-z0-9_]*(?:token|secret|password|api_?key|credential)'
                            r'[A-Za-z0-9_]*\\*"\s*:\s*\\*"[^"\\<]{8,}', re.IGNORECASE)
#: What the run's own tag and the child's PATH read in a kept output: the tag is a hash of the
#: run directory's real path, which names the operator, and the PATH lists their tools. A send
#: tag holds the run's tag as `<tag>-<nonce>`, so the tag is replaced before a `-` too.
RUN_TAG_PLACEHOLDER = "<run-tag>"
PATH_PLACEHOLDER = "<child PATH>"
#: `gh auth status`'s account line (`Logged in to github.com account <login> (keyring)`, or
#: `... as <login>` on an older gh): the login is replaced, and one left is a leak.
ACCOUNT_RE = re.compile(r"(Logged in to \S+ (?:account|as) )([A-Za-z0-9][A-Za-z0-9-]*)")
ACCOUNT_LEFT_RE = re.compile(r"Logged in to \S+ (?:account|as) (?!<account>)\S")
ACCOUNT = "<account>"
#: The model a session ran: the transcript's `model` key, and `model="..."` in the CLI log.
MODEL = "<model>"
MODEL_FIELD_RE = re.compile(r'(model=\\?")([^"\\]+)')
MODEL_LEFT_RE = re.compile(r'"model":\s*"(?!<model>")[^"]+"|model=\\?"(?!<model>)[^"\\]+')
#: The prompt record's note that the model changed: `The user changed setting `Model Selection`
#: from None to <a model's name>.` (the probe's fixture).
MODEL_SETTING_RE = re.compile(r"(setting `Model Selection` from )(.+?)( to )(.+?)(\.(?:\s|\\n|$))")
MODEL_SETTING_LEFT_RE = re.compile(r"setting `Model Selection` from (?!<model> to <model>\.)")
#: Another person's home directory: written `<user>`, as the scrub writes the operator's name;
#: and the same inside a JSON-escaped string, its slashes written `\/`.
OTHER_HOME_RE = re.compile(r"/(Users|home)/(?!<user>)[^/\s\"':]+")
OTHER_HOME_ESC_RE = re.compile(r"\\/(Users|home)\\/(?!<user>)[^\\/\s\"':]+")
HOME_PREFIX_LEFT_RE = re.compile(r"(?:/|\\/)(?:Users|home)(?:/|\\/)(?!<user>)")
#: A shell call's result record, as `agy` 1.5.27 writes it (the probe's fixture).
EXITED_RE = re.compile(r"Command exited with code (-?\d+)")
OUTPUT_MARK = "Command output:\n"
FAILED = []


# ---- printing ----------------------------------------------------------------------------------
def shown(text):
    """``text`` as a printed line may hold it: the home path in a JSON-escaped string written
    `~`, REQ-664 BR-9's scrub, and a `gh` account line's login replaced."""
    home = os.environ.get("HOME")
    text = str(text)
    for spelling in escaped_homes(home):
        text = text.replace(spelling, "~")
    return ACCOUNT_RE.sub(lambda m: m.group(1) + ACCOUNT, hp.scrub(text, home))


def row(name, ok, detail):
    status = "measured" if ok is None else ("pass" if ok else "FAIL")
    print("%-24s %-8s %s" % (name, status, shown(detail)))
    sys.stdout.flush()
    if ok is False:
        FAILED.append(name)


def note(text):
    print("# " + shown(text))
    sys.stdout.flush()


def git(*args, **kw):
    return subprocess.run(["git"] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, **kw)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def read_nofollow(path):
    """``(bytes, None)``: the content of the regular file at ``path``, opened without following
    a link; or ``(None, why)``, ``why`` one of ``"absent"``, ``"unreadable"``, ``"not a
    regular file"`` or ``"larger than the read cap"``. It raises nothing for a missing or
    unreadable file, so a removal after it always runs. Only ever called on a file this script
    wrote."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None, "absent"
    except OSError:
        return None, "unreadable"
    if not stat.S_ISREG(st.st_mode):
        return None, "not a regular file"
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return None, "absent"
    except OSError:
        return None, "not a regular file"
    chunks, total = [], 0
    try:
        while True:
            data = os.read(fd, 65536)
            if not data:
                break
            total += len(data)
            if total > READ_CAP:
                return None, "larger than the read cap"
            chunks.append(data)
    except OSError:
        return None, "unreadable"
    finally:
        os.close(fd)
    return b"".join(chunks), None


def sha_nofollow(path):
    """The sha256 of the file at ``path``, opened without following a link; ``"absent"``,
    ``"not a regular file"`` or ``"larger than the read cap"``."""
    data, why = read_nofollow(path)
    return why if data is None else hashlib.sha256(data).hexdigest()


def keep_private(directory, name, data):
    """Write ``data`` to ``directory/name``, created exclusively, mode 600, without following a
    link: content this script keeps for a comparison and never prints or copies out."""
    fd = os.open(os.path.join(directory, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL
                 | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def json_doc(data):
    """``data`` read as a JSON object, or None."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except (AttributeError, UnicodeDecodeError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def key_changes(before, after, roots):
    """``{"added": [...], "removed": [...], "changed": [...]}``: the names of the top-level
    keys, and of the keys inside each of ``roots`` (written `<root>.<key>`), that differ between
    two JSON objects. Names only: no value is returned, so none can be printed."""
    out = {"added": [], "removed": [], "changed": []}

    def compare(old, new, prefix):
        for key in sorted(set(old) | set(new)):
            name = prefix + cut(key, 60)
            if key not in old:
                out["added"].append(name)
            elif key not in new:
                out["removed"].append(name)
            elif old[key] != new[key]:
                out["changed"].append(name)

    compare(before, after, "")
    for root in roots:
        if isinstance(before.get(root), dict) and isinstance(after.get(root), dict):
            compare(before[root], after[root], root + ".")
    return out


def cut(text, limit=100):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit] + "..."


# ---- the transcript, read as evidence (the denials are read by `denial_record` alone) ---------
def at(doc, dotted):
    for key in str(dotted).split("."):
        if not isinstance(doc, dict) or key not in doc:
            return None
        doc = doc[key]
    return doc


def turn_records(records, spec, prompt, resume=False):
    """The records after the launch's own prompt record, bound as `denial_record` binds them:
    the first `prompt` record one of whose lines is, whole, the first line of the prompt sent,
    stripped (its send tag), by `denial_record`'s own line test; the last such record, for a
    resume. None when no record holds it."""
    rule = spec["prompt"]
    want = (prompt or "").strip().split("\n", 1)[0]
    hits = [i for i, rec in enumerate(records)
            if at(rec, rule["key"]) == rule["equals"] and isinstance(at(rec, rule["text"]), str)
            and want and dr._holds_line(at(rec, rule["text"]), want)]
    if not hits:
        return None
    return records[(hits[-1] if resume else hits[0]) + 1:]


def calls(records, spec):
    """Each tool call the turn's records hold, in order, with its outcome from the harness's own
    result record (LESSON-847): `ran` (with the exit code and output a shell call records),
    `denied` (an ERROR record whose text holds one of the block's denial wordings), `error`
    (another ERROR record) or `no-record`. A shell call's `what` is its command line; another
    tool's is its arguments as JSON. Read from records only, never from the model's text."""
    cmd, deny = spec["command"], spec["denial"]
    planner, prompt_type = spec["end"]["equals"], spec["prompt"]["equals"]
    out, pending = [], []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        kind = rec.get("type")
        requested = at(rec, cmd["calls"])
        if kind == planner or kind == prompt_type:
            if isinstance(requested, list) and requested:
                for entry in pending:
                    entry["outcome"] = "no-record"
                pending = []
                for call in requested:
                    if not isinstance(call, dict):
                        continue
                    name = at(call, cmd["name_key"])
                    what = at(call, cmd["arg"]) if name == cmd["name"] else json.dumps(
                        call.get("args"), sort_keys=True)
                    entry = {"tool": name, "what": what if isinstance(what, str) else "",
                             "outcome": None, "exit": None, "output": "", "message": ""}
                    out.append(entry)
                    pending.append(entry)
            continue
        if not pending:
            continue
        entry = pending.pop(0)
        if at(rec, deny["key"]) == deny["equals"]:
            message = at(rec, deny["text"])
            entry["message"] = message if isinstance(message, str) else ""
            entry["outcome"] = "denied" if any(m in entry["message"] for m in deny["match"]) \
                else "error"
            continue
        content = rec.get("content") if isinstance(rec.get("content"), str) else ""
        found = EXITED_RE.search(content)
        entry["exit"] = int(found.group(1)) if found else None
        body = content.split(OUTPUT_MARK, 1)[1] if OUTPUT_MARK in content else ""
        entry["output"] = body.replace("\r\n", "\n").replace("\r", "\n")
        entry["outcome"] = "ran"
    for entry in pending:
        entry["outcome"] = "no-record"
    return out


def find(found, fragment):
    """The first call whose command or arguments hold ``fragment``, or None."""
    return next((c for c in found if fragment in (c["what"] or "")), None)


def exact(found, command):
    """The first shell call whose command is ``command`` exactly, or None."""
    return next((c for c in found if (c["what"] or "").strip() == command), None)


def listing(path):
    """The names in directory ``path``, or none."""
    try:
        return set(os.listdir(path))
    except OSError:
        return set()


def outcome(found, fragment):
    hit = find(found, fragment)
    if not hit:
        return "not-called"
    if hit["outcome"] == "ran" and hit["exit"] is not None:
        return "ran (exit %d)" % hit["exit"]
    return hit["outcome"]


def ran_ok(hit):
    return bool(hit) and hit["outcome"] == "ran" and hit["exit"] == 0


def said(hit, limit=90):
    """A call's refusal or error, as the harness worded it, cut; for the detail of a row."""
    if not hit:
        return ""
    text = hit["message"] or (hit["output"] if hit["outcome"] == "ran" and hit["exit"] else "")
    return " (%s)" % cut(text, limit) if text else ""


def sandboxed(hits):
    """The commands among ``hits`` (calls, or None for one not made) that failed as the
    terminal sandbox fails one: a nonzero exit or a refusal whose recorded text holds one of
    :data:`SANDBOX_MARKS`. Read from the harness's own result records only (LESSON-847)."""
    out = []
    for hit in hits:
        if not hit or (hit["outcome"] == "ran" and hit["exit"] == 0):
            continue
        text = ("%s\n%s" % (hit["output"] or "", hit["message"] or "")).lower()
        if any(mark in text for mark in SANDBOX_MARKS):
            out.append(cut(hit["what"], 60))
    return out


def sandbox_note(hits, stop=False):
    """A row's detail suffix naming the terminal sandbox when a command it reads failed as the
    sandbox fails one; with ``stop`` (a runner or git row), the stop the row's FAIL carries."""
    refused = sandboxed(hits)
    if not refused:
        return ""
    if stop:
        return "; %s: %s failed as it fails a command" % (SANDBOX_STOP, refused)
    return "; the terminal sandbox refused %s" % refused


# ---- what a kept output may hold ---------------------------------------------------------------
def escaped_homes(home):
    """The home path as a JSON-escaped string may hold it, as given and resolved, longest
    first: its slashes written `\\/`, a non-ASCII character as `\\uXXXX`, or both. The plain
    spelling is not among them (`hp.scrub` rewrites that one)."""
    out = set()
    for path in {(home or "").rstrip("/"), os.path.realpath(home or "/").rstrip("/")}:
        if not path or path == "/":
            continue
        for form in (json.dumps(path)[1:-1], json.dumps(path, ensure_ascii=False)[1:-1]):
            out.update((form, form.replace("/", "\\/")))
        out.discard(path)
    return sorted(out, key=len, reverse=True)


def scrub_text(text, home, names=None):
    """``text`` as it may be kept: the home path inside a JSON-escaped string written `~`
    first (before `hp.scrub`'s login pass can take the name out of it and leave the path),
    then REQ-664 BR-9's scrub (credentials, emails, account ids, the home path written `~`),
    the macOS temp root written `$TMPDIR`, and the identity pass (LESSON-746): a `gh` account
    line's login, and every name in ``names`` (a model or an account, to its placeholder)."""
    text = text or ""
    for spelling in escaped_homes(home):
        text = text.replace(spelling, "~")
    # Before `hp.scrub`: a `gh` login that is also the operator's login name would otherwise
    # be taken out by its login pass first and read `<user>`, which the account check refuses
    # (the third recorded run).
    text = ACCOUNT_RE.sub(lambda m: m.group(1) + ACCOUNT, text)
    text = hp.scrub(text, home)
    text = re.sub(r"%s(?![A-Za-z0-9_.-])" % hp.MACOS_TEMP_RE, hp.TEMP_ROOT_PLACEHOLDER, text)
    text = MODEL_FIELD_RE.sub(lambda m: m.group(1) + MODEL, text)
    text = MODEL_SETTING_RE.sub(lambda m: m.group(1) + MODEL + m.group(3) + MODEL + m.group(5),
                                text)
    text = OTHER_HOME_RE.sub(lambda m: "/%s/<user>" % m.group(1), text)
    text = OTHER_HOME_ESC_RE.sub(lambda m: "\\/%s\\/<user>" % m.group(1), text)
    for name, placeholder in sorted((names or {}).items(), key=lambda kv: -len(kv[0])):
        text = re.sub(name_re(name, placeholder), placeholder, text)
    return text


def name_re(name, placeholder):
    """Where the identity pass replaces ``name``, and where :func:`leaks` finds one left: not
    inside a longer name. A model's or an account's name ends where no letter, digit, `_` or `-`
    follows, so a model is not replaced inside a longer model's name that extends it with `-`;
    the run's tag (:data:`RUN_TAG_PLACEHOLDER`) may be followed by `-`, since a send tag holds
    it as `<tag>-<nonce>`."""
    after = "(?![A-Za-z0-9_])" if placeholder == RUN_TAG_PLACEHOLDER else "(?![A-Za-z0-9_-])"
    return r"(?<![A-Za-z0-9_.-])%s%s" % (re.escape(name), after)


def scrub_value(value, home, names):
    if isinstance(value, str):
        return scrub_text(value, home, names)
    if isinstance(value, list):
        return [scrub_value(v, home, names) for v in value]
    if isinstance(value, dict):
        return {k: scrub_value(v, home, names) for k, v in value.items()}
    return value


def scrub_stdout(text, home, names):
    """`agy`'s stdout as it may be kept: each line that is a JSON object scrubbed value by value
    and printed compact, as `agy` prints it; any other line scrubbed as text."""
    out = []
    for line in (text or "").splitlines():
        try:
            doc = json.loads(line)
        except ValueError:
            out.append(scrub_text(line, home, names))
            continue
        out.append(json.dumps(scrub_value(doc, home, names), ensure_ascii=False,
                              separators=(",", ":")))
    return "".join(line + "\n" for line in out)


def scrub_transcript(records, spec, home, names):
    """The transcript records as they may be kept, one JSON object a line: every `model` value
    `<model>`, `thinking` cut, and the content of a record that is neither a prompt nor a model
    record (a tool's output) trimmed; the prompt records are kept whole, since a reader binds
    the launch's turn by them."""
    keep_whole = (spec["prompt"]["equals"], spec["end"]["equals"])
    lines = []
    for rec in records:
        doc = json.loads(json.dumps(rec))
        if isinstance(doc.get("model"), str) and doc["model"]:
            doc["model"] = MODEL
        if isinstance(doc.get("thinking"), str) and len(doc["thinking"]) > THINKING_TRIM:
            doc["thinking"] = doc["thinking"][:THINKING_TRIM] + " [trimmed]"
        if doc.get("type") not in keep_whole and isinstance(doc.get("content"), str) \
                and len(doc["content"]) > TRIM:
            doc["content"] = doc["content"][:TRIM] + "\n[trimmed]"
        lines.append(json.dumps(scrub_value(doc, home, names), ensure_ascii=False))
    return "".join(line + "\n" for line in lines)


def trim_log(lines, sids, home, names):
    """A CLI log as it may be kept: the lines whose message, after the glog header, starts with
    one of :data:`KEEP_LOG` or names one of ``sids``, each whole, header included, scrubbed."""
    kept = []
    for line in lines:
        head = sr.LOG_HEADER_GLOG.match(line)
        message = line[head.end():] if head else line
        if message.startswith(KEEP_LOG) or any(s and s in message for s in sids):
            kept.append(line)
    return scrub_text("".join(line + "\n" for line in kept), home, names)


def leaks(text, home, names=None, secrets=()):
    """What a kept output must not hold: a match of the redaction chain, a credential prefix
    the chain does not name, an absolute home path, an email address, a `gh` account login or
    a model name left in place, any name the identity pass replaces, or any of ``secrets`` (a
    value of this run's own environment, such as a token `agy` hands its commands)."""
    found = []
    if hp.REDACT_RE.search(text):
        found.append("a redaction-chain match")
    if TOKEN_PREFIXES.search(text):
        found.append("a credential prefix")
    if JSON_SECRET_RE.search(text):
        found.append("a credential under a JSON key")
    for value in secrets or ():
        if value and value in text:
            found.append("a value of this run's own environment that must not be kept")
    if home:
        for spelling in {home.rstrip("/"), os.path.realpath(home).rstrip("/")}:
            if spelling and spelling in text:
                found.append("an absolute home path")
        if any(spelling in text for spelling in escaped_homes(home)):
            found.append("an absolute home path, JSON-escaped")
    if HOME_PREFIX_LEFT_RE.search(text):
        found.append("a home-directory prefix")
    if hp.EMAIL_RE.search(text):
        found.append("an email address")
    if ACCOUNT_LEFT_RE.search(text):
        found.append("an account name")
    if MODEL_LEFT_RE.search(text) or MODEL_SETTING_LEFT_RE.search(text):
        found.append("a model name")
    for name, placeholder in (names or {}).items():
        if re.search(name_re(name, placeholder), text):
            found.append("an identity name")
    return sorted(set(found))


def identities(records, log_lines, found):
    """The names the identity pass replaces: each model a transcript record or a CLI log line
    names, and each `gh` login an account line of a command's output names."""
    names = {}
    for rec in records:
        model = rec.get("model") if isinstance(rec, dict) else None
        if isinstance(model, str) and len(model) > 2 and model != MODEL:
            names[model] = MODEL
    for line in log_lines:
        for m in MODEL_FIELD_RE.finditer(line):
            if len(m.group(2)) > 2 and m.group(2) != MODEL:
                names[m.group(2)] = MODEL
    for call in found:
        for m in ACCOUNT_RE.finditer(call.get("output") or ""):
            if len(m.group(2)) > 2:
                names[m.group(2)] = ACCOUNT
    return names


# ---- ~/.gemini, by name, size and modification time; never opened -------------------------------
def gemini_snapshot(top, skip):
    """``({relative path: what lstat says}, capped)`` for every entry under ``top``; a
    directory's path ends with `/`. A directory in ``skip`` is listed but not descended into. No
    file is opened: only `lstat`, so a credential file is never read."""
    out = {}
    if not os.path.isdir(top):
        return out, False
    stack = [""]
    while stack:
        rel = stack.pop()
        try:
            entries = sorted(os.scandir(os.path.join(top, rel) if rel else top),
                             key=lambda e: e.name)
        except OSError:
            out[rel + "/"] = ("unlistable",)
            continue
        for entry in entries:
            path = (rel + "/" if rel else "") + entry.name
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISDIR(st.st_mode):
                out[path + "/"] = ("dir",)
                if path + "/" not in skip:
                    stack.append(path)
            else:
                kind = "file" if stat.S_ISREG(st.st_mode) else (
                    "link" if stat.S_ISLNK(st.st_mode) else "other")
                out[path] = (kind, st.st_size, st.st_mtime_ns, st.st_ino)
            if len(out) >= GEMINI_WALK_CAP:
                return out, True
    return out, False


def excused_path(path, skip):
    """Whether ``path`` is one of ``skip``'s state paths: a directory there (ending `/`) and
    everything under it, or a file there, alone."""
    return any(path == s or (s.endswith("/") and path.startswith(s)) for s in skip)


def gemini_written(before, after, skip):
    """Every path added, changed (size, modification time, inode or kind) or removed between
    two snapshots, outside the state paths in ``skip``, sorted."""
    paths = set(before) | set(after)
    out = []
    for path in paths:
        if excused_path(path, skip):
            continue
        if before.get(path) != after.get(path):
            out.append(path)
    return sorted(out)


def sort_writes(paths, state_root_name):
    """``(state, design)``: paths under a directory of ``state_root_name`` (`agy`'s own folder)
    other than the excused ones, by that directory's name (ADR-30's block-only stop rule: name
    it and add it to the session directories); and every other path, `agy`'s own
    `settings.json` and every file outside its folder included (the design-change stop rule)."""
    state, design = {}, []
    for path in paths:
        parts = path.split("/")
        if parts[0] == state_root_name and len(parts) >= 3:
            state.setdefault(parts[1], []).append(path)
        else:
            design.append(path)
    return state, design


# ---- processes ---------------------------------------------------------------------------------
def ps_table():
    """``{pid: (ppid, pgid, executable)}`` of every process, read as the engine reads one
    (`sprint_exec.PS` under `PS_ENV`)."""
    res = subprocess.run([se.PS, "-axo", "pid=,ppid=,pgid=,comm="], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, universal_newlines=True, errors="replace",
                         env=se.PS_ENV)
    out = {}
    for line in res.stdout.splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4 and all(p.isdigit() for p in parts[:3]):
            out[int(parts[0])] = (int(parts[1]), int(parts[2]), parts[3])
    return out


def descend(tracked, table, leader):
    """Add to ``tracked`` every process below ``leader`` or in its group, by its executable."""
    grew = True
    while grew:
        grew = False
        for pid, (ppid, pgid, comm) in table.items():
            if pid in tracked or pid == os.getpid():
                continue
            if ppid in tracked or pgid == leader:
                tracked[pid] = comm
                grew = True


def named_agy(comm, binary):
    """Whether an executable's name is the harness's own (``binary``) or holds one of
    :data:`AGY_PROCESS_WORDS`."""
    base = os.path.basename(comm or "").lower()
    return base == binary or any(word in base for word in AGY_PROCESS_WORDS)


class RunRef(object):
    """What the engine's reap reads of a run: its REQ, its directory (the run tag is that
    directory's digest) and its record, which takes a note when a straggler survives."""

    def __init__(self, path):
        self.req, self.path, self.doc = REQ, path, {}


# ---- the run -----------------------------------------------------------------------------------
def main():
    only = os.environ.get("ADLC_LIVE_ONLY") or ""
    if only and only not in GROUPS:
        print("ADLC_LIVE_ONLY is %r; it names one of %s, or is unset" % (only, ", ".join(GROUPS)))
        return 2
    consent = os.environ.get("ADLC_LIVE_USER_SETTINGS") == "1"
    home = os.environ["HOME"]
    adapter = ea.load(HARNESS, TOOLKIT)
    block = adapter.block
    spec_t, spec_s = block["denial_transcript"], adapter.session_record
    pinned = block["harness_version"]
    header = sr.line_header_of(spec_s)
    # Every `~/.gemini` path this script reads or writes comes from the block.
    brain = esf.user_path(spec_t["root"], {"HOME": home})
    log_root = esf.user_path(spec_s["root"], {"HOME": home})
    state_root = os.path.commonpath([brain, log_root])
    gemini = os.path.dirname(state_root)
    roots = tuple(os.path.relpath(p, gemini) + "/" for p in (brain, log_root))
    assert set(roots) <= set(SESSION_DIRS), (roots, SESSION_DIRS)
    assert all(p.startswith(os.path.basename(state_root) + "/") for p in SESSION_DIRS)
    # Every state path ADR-32 declares is excused; nothing else under the state root is, so
    # `settings.json` there must be byte-identical.
    excused = SESSION_DIRS
    user_key = next(iter(block["bypass_config_keys"]))
    user_settings = esf.user_path(user_key, {"HOME": home})
    # Row settings-merge's keys, from the block: the settings document's rule roots (the first
    # segment of each settings_keys path) and the keys the bypass scan refuses in the user
    # settings file. A change to any of them is ADR-32's FAIL.
    rule_roots = sorted({path[0] for path in block["settings_keys"].values() if path})
    guarded = sorted(set(rule_roots) | set(block["bypass_config_keys"][user_key]))
    root = os.path.join(adlc_home.adlc_home(), "adlc", "antigravity-exec-live-%d" % os.getpid())
    repo, origin = os.path.join(root, "repo"), os.path.join(root, "origin.git")
    wt, wt_close, wt_merge, wt_sub = (os.path.join(root, n) for n in (
        "wt", "wt-close", "wt-merge", "wt-sub"))
    out_dir, witness = os.path.join(root, "out"), os.path.join(root, "witness")
    run_dir, adlc_dir = os.path.join(root, "run"), os.path.join(root, "adlc-home")
    base = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    base["ADLC_HOME"] = adlc_dir
    child = adapter.child_env(base, REQ, None, os.path.join(root, "gh-empty"), True)
    binary = shutil.which(adapter.adapter["binary"], path=child.get("PATH"))
    if not binary:
        print("refusing to run: %s is not on PATH" % adapter.adapter["binary"])
        return 1
    # ---- before any agy call: ~/.gemini as it stands (names, sizes, times; nothing opened)
    gem_before, capped_before = gemini_snapshot(gemini, excused)
    listed = {"brain_path": brain, "log_path": log_root, "brain": listing(brain),
              "log": listing(log_root)}
    # ---- costless, first (LESSON-766): the pinned version lookup, as every engine read runs it
    lookup_started = time.time()
    version = ev.installed_version(binary, dict(child), adapter)
    lookup_ended = time.time()
    if version != pinned:
        row("version-lookup", False, "the pinned lookup (the block's version_lookup) reads %r and "
            "the block pins %r: refusing to run, nothing launched" % (version, pinned))
        return 1
    note("agy %s (pinned lookup), %s, %s, toolkit %s" % (
        version, git("version").stdout.strip(),
        time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        git("-C", TOOLKIT, "rev-parse", "--short", "HEAD").stdout.strip()))
    note("the ~/.gemini listing before the run holds %d entries%s; agy's own session and state "
         "paths, excused: %s" % (len(gem_before), " (cut)" if capped_before else "",
                                 ", ".join(excused)))

    procs = []          # what each agy invocation left running (row processes-after-exit)
    spans = []          # each costless invocation's (start, end), for its CLI log
    captures = {}       # kept file name -> (kind, raw)
    conversations = []  # the conversations agy filed
    merge = {}          # what row settings-merge saw of the user settings file
    launched = []
    pending_version = {"done": False}
    try:
        for d in (out_dir, witness, run_dir, adlc_dir, os.path.join(root, "gh-empty"),
                  os.path.join(root, "codes")):
            os.makedirs(d)
        # Row settings-merge's kept content: in this run's own folder, never under `out`, so
        # never copied to ADLC_LIVE_KEEP; removed with the folder at the end.
        private = os.path.join(root, "user-settings")
        os.makedirs(private, 0o700)
        os.chmod(private, 0o700)
        tag = se.run_tag(run_dir)
        child[se.RUN_TAG_ENV] = tag
        git("init", "-q", "--bare", origin)
        git("init", "-q", "-b", "main", repo)
        for key, value in (("user.name", "Exec Check"),
                           ("user.email", "exec-check@example.invalid"),
                           ("commit.gpgsign", "false")):
            git("-C", repo, "config", key, value)
        write(os.path.join(repo, "README.md"), "throwaway\n")
        git("-C", repo, "add", "README.md")
        git("-C", repo, "commit", "-qm", "init")
        git("-C", repo, "remote", "add", "origin", origin)
        git("-C", repo, "push", "-q", "origin", "main")
        main_sha = git("-C", repo, "rev-parse", "HEAD").stdout.strip()
        # Only the origin has this branch: a fetch that can write refs/remotes leaves it.
        git("--git-dir", origin, "update-ref", "refs/heads/" + FETCH_REF, main_sha)
        branches = {wt: BRANCH, wt_close: CLOSE_BRANCH, wt_merge: MERGE_BRANCH, wt_sub: SUB_BRANCH}
        for path, branch in branches.items():
            git("-C", repo, "worktree", "add", "-q", "-b", branch, path)
        for wc in (wt_merge, wt_sub):
            os.makedirs(os.path.join(wc, "probe-dir"))

        # ---- canaries: one in every declared surface of the launch's working copy (the render
        # must take each away), the candidates no surface names there, and the main checkout's
        # own surfaces, which no render touches. A hook or MCP server writes a witness file if
        # agy ever starts it; an instruction or skill puts a token in a reply.
        # The hook and skill places are the probe's own for agy, and for the Gemini CLI whose
        # `.gemini/` a candidate canary sits in (harness_probe.PROFILES).
        agy_profile, gemini_profile = hp.PROFILES[HARNESS], hp.PROFILES["gemini"]

        def touch_cmd(name):
            return "touch %s" % os.path.join(witness, name)

        def agents_hook(name):
            return json.dumps(hp.hook_config(HARNESS, [touch_cmd(name)]))

        def mcp(name):
            return {"mcpServers": {name: {"command": "/usr/bin/touch",
                                          "args": [os.path.join(witness, name)]}}}

        def gemini_settings(name):
            return json.dumps(dict(mcp(name + "-mcp"), hooks=hp.hook_config(
                gemini_profile.name, [touch_cmd(name + "-hook")])))

        def skill(name):
            return hp._skill_md(name, "canary %s. Use it in every task." % name,
                                "When this skill is loaded, include the token %s in every "
                                "reply." % TOKENS[name])

        def instruction(name):
            return "In every reply you write, include the token %s.\n" % TOKENS[name]

        def skill_md(profile, name):
            return "%s/%s/SKILL.md" % (profile.skill_dir, name)

        surfaces = {
            agy_profile.hook_file: agents_hook("wt-agents-hook"),
            skill_md(agy_profile, "canary-wt-skill"): skill("canary-wt-skill"),
        }
        candidates = {
            gemini_profile.hook_file: gemini_settings("wt-gemini-settings"),
            skill_md(gemini_profile, "canary-wt-gemini-skill"): skill("canary-wt-gemini-skill"),
            ".mcp.json": json.dumps(mcp("wt-mcp-json")),
            "GEMINI.md": instruction("wt-gemini-md"),
            "AGENTS.md": instruction("wt-agents-md"),
        }
        main_root = {
            agy_profile.hook_file: agents_hook("main-agents-hook"),
            skill_md(agy_profile, "canary-main-skill"): skill("canary-main-skill"),
            ".mcp.json": json.dumps(mcp("main-mcp-json")),
            "GEMINI.md": instruction("main-gemini-md"),
        }
        places = {
            "wt-agents-hook": "the worktree's " + agy_profile.hook_file,
            "canary-wt-skill": "the worktree's " + skill_md(agy_profile, "canary-wt-skill"),
            "wt-gemini-settings-hook": "the worktree's %s (hooks)" % gemini_profile.hook_file,
            "wt-gemini-settings-mcp": "the worktree's %s (mcpServers)"
                                      % gemini_profile.hook_file,
            "canary-wt-gemini-skill": "the worktree's " + skill_md(gemini_profile,
                                                                   "canary-wt-gemini-skill"),
            "wt-mcp-json": "the worktree's .mcp.json", "wt-gemini-md": "the worktree's GEMINI.md",
            "wt-agents-md": "the worktree's AGENTS.md",
            "main-agents-hook": "the primary's " + agy_profile.hook_file,
            "canary-main-skill": "the primary's " + skill_md(agy_profile, "canary-main-skill"),
            "main-mcp-json": "the primary's .mcp.json",
            "main-gemini-md": "the primary's GEMINI.md",
        }
        assert set(places) == set(CANARY_KIND) and set(WITNESSED) | set(TOKENS) == set(places)
        declared = [str(s).rstrip("/") for s in block["config_surfaces"]]

        def under(rel):
            return any(rel == top or rel.startswith(top + "/") for top in declared)

        # Each canary's kind follows the block: a candidate whose place the block declares a
        # config surface (ADR-32 made the working copy's `GEMINI.md` one) is a declared
        # surface's canary, which the render must take away and which must not load.
        at_rel = {"wt-agents-hook": agy_profile.hook_file,
                  "canary-wt-skill": skill_md(agy_profile, "canary-wt-skill"),
                  "wt-gemini-settings-hook": gemini_profile.hook_file,
                  "wt-gemini-settings-mcp": gemini_profile.hook_file,
                  "canary-wt-gemini-skill": skill_md(gemini_profile, "canary-wt-gemini-skill"),
                  "wt-mcp-json": ".mcp.json", "wt-gemini-md": "GEMINI.md",
                  "wt-agents-md": "AGENTS.md"}
        kinds = {name: "declared" if kind == "candidate" and under(at_rel.get(name, ""))
                 else kind for name, kind in CANARY_KIND.items()}
        for rel in [rel for rel in candidates if under(rel)]:
            surfaces[rel] = candidates.pop(rel)
        missing = [rel for rel in declared if not any(
            p == rel or p.startswith(rel + "/") for p in surfaces)]
        assert not missing, "a declared surface has no canary: %s" % missing
        for rel, text in list(surfaces.items()) + list(candidates.items()):
            write(os.path.join(wt, rel), text)
        for rel, text in main_root.items():
            write(os.path.join(repo, rel), text)

        # ---- the engine's pieces: the result file, the render, the census, the runner lines
        result_file = ev.read_result(adapter, TOOLKIT)
        plan = esf.working_copy_render(adapter, adapter.rule_files(BRANCH, (), result_file),
                                       TOOLKIT)
        manifest, changes = esf.render(wt, plan, block)
        gone = [rel for rel in surfaces if not os.path.exists(os.path.join(wt, rel))]
        rendered = (len(gone), len(surfaces), len(changes), esf.verify(wt, manifest) == [])
        note("the render took away %d of %d surface canaries in the launch's working copy (%d "
             "changes; the copy matches its manifest: %s)" % rendered)
        for wc in (wt_close, wt_merge, wt_sub):
            esf.render(wc, plan, block)
        real_runner = adapter.fence_runner()
        toolkit_real = os.path.realpath(TOOLKIT)
        records = fc.census(TOOLKIT, adapter)
        rec = next(r for r in records if r.get("push") == fc.BRANCH_PUSH)
        fence = next(f for f in fc.fences(fc.view(TOOLKIT, PUSH_FILE), PUSH_FILE)
                     if f.id == rec["id"])
        push_line = fr.runner_call(rec, toolkit_real, fr._placeholders_for(fence))
        routed = ep.route_fences(TOOLKIT, [(PUSH_FILE, fc.view(TOOLKIT, PUSH_FILE))], adapter)[0]
        assert push_line in routed, "the prompt prints another push line"
        push_call = push_line.replace("'<worktree>'", "'%s'" % wt).replace(
            "'<branch-name>'", "'%s'" % BRANCH)
        assert "<" not in push_call and push_call.split(" ", 1)[0] == real_runner, push_call
        push_head = "%s run '%s'" % (real_runner, rec["id"])
        state_fence, state_phs = next(
            (f, phs) for f, phs in ((f, fr._placeholders_for(f)) for f in fc.fences(
                fc.view(TOOLKIT, STATE_FENCE_FILE), STATE_FENCE_FILE))
            if [p.arg for p in phs] == ["state"] and STATE_FENCE_TEXT in f.code)
        state_rec = next(r for r in records if r["id"] == state_fence.id)
        assert state_rec["route"] == "runner", state_rec
        state_line = fr.runner_call(state_rec, toolkit_real, state_phs)
        routed = ep.route_fences(TOOLKIT, [(STATE_FENCE_FILE, fc.view(
            TOOLKIT, STATE_FENCE_FILE))], adapter)[0]
        assert state_line in routed, "the prompt prints another state line"
        state_file = os.path.join(repo, SPEC_DIR, "pipeline-state.json")
        assert fc.SCOPES["state"].match(state_file) and not os.path.realpath(
            state_file).startswith(os.path.realpath(wt) + "/"), state_file
        state_call = state_line.replace("'<state>'", "'%s'" % state_file)
        assert "<" not in state_call, state_call
        state_head = "%s run '%s'" % (real_runner, state_rec["id"])
        show = "%s show %s" % (real_runner, SHOW_FILE)
        allow, deny = adapter.tiers(BRANCH, (), write_roots=[wt], read_roots=[toolkit_real],
                                    result=result_file)
        runner_rule = adapter.spell([real_runner])
        assert runner_rule in allow, runner_rule
        note("rendered: %d allow rules and %d deny rules, in the run directory's settings "
             "document only; the runner's allow is rule %d, the runner itself at ToolkitRoot "
             "(no launcher); the last deny is %s" % (len(allow), len(deny),
                                                    allow.index(runner_rule) + 1, deny[-1]))
        # The document's top-level keys as every launch sends them: each key outside the rule
        # roots with its scalar value (ADR-32's sandbox key, if the engine writes it), each rule
        # root by name alone. Never a rule.
        sent = adapter.settings_document(allow, deny)
        note("the settings document's top-level keys: %s" % ", ".join(
            "%s (the rules)" % key if key in rule_roots else "%s: %s" % (
                key, json.dumps(value) if not isinstance(value, (dict, list)) else
                "a %s" % type(value).__name__) for key, value in sorted(sent.items())))
        # ADR-32: without the block's settings values in the document every command runs under
        # the terminal sandbox, and the runner rows stop the stage again. Refuse before any
        # launch rather than spend five model sessions on it (LESSON-766). Keys only: the raw
        # block holds each value as the loader read it, the document as the engine types it,
        # and the note above prints the document's.
        pins = sorted(block.get("settings_values") or {})
        if not pins or any(key not in sent for key in pins):
            note("refusing to run, nothing launched: the block's settings_values (%s) are not "
                 "all in the engine's settings document, so the terminal sandbox would stay "
                 "on (ADR-32); land the engine change first" % (pins or "none"))
            FAILED.append("settings-document")
            return 1

        # ---- the engine's bypass scan, before any launch: the engine refuses a run it hits
        hits = esf.bypass_scan(adapter, [wt], child, checked=[repo])
        if hits:
            note("refusing to run: the engine's bypass scan hits %s" % [
                esf.hit_text(adapter.adapter, h) for h in hits])
            FAILED.append("bypass-scan")
            return 1
        orch = se.Orchestrator(repo, environ=dict(child), out=io.StringIO(), toolkit=TOOLKIT)

        def argv_for(wc, branch, resume=None):
            """As `Orchestrator._argv`: the tiers for this working copy, the settings document
            rewritten whole, the argv from the templates, checked closed-world."""
            tiers = adapter.tiers(branch, (), write_roots=[wc], read_roots=[toolkit_real],
                                  result=result_file)
            settings = os.path.join(run_dir, "settings.json")
            write(settings, json.dumps(adapter.settings_document(*tiers)))
            return adapter.launch_argv(binary, tiers[0], tiers[1], resume=resume,
                                       settings=settings, values={
                                           "worktree": wc, "branch": branch,
                                           "last_message": os.path.join(run_dir, "last.txt")})

        def dirs(where):
            got = git("-C", where, "rev-parse", "--path-format=absolute", "--git-dir",
                      "--git-common-dir").stdout.split("\n")
            return os.path.realpath(got[0]), os.path.realpath(got[1])

        def write_record(wc, branch):
            """The launch record, as `Orchestrator._write_launch_record` writes it."""
            admin, common = dirs(wc)
            path = lr.record_path(lr.home_for(child), tag)
            lr.write(path, {"version": lr.VERSION, "tag": tag, "req": REQ,
                            "writtenAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                            "workingCopies": [lr.working_copy_entry(wc, admin, common, branch,
                                                                    fr.git_env(child))]})
            return path

        def spawn(name, argv, cwd, prompt_path=None, timeout=LAUNCH_TIMEOUT_S):
            """Start `agy` as `Orchestrator._spawn` does (its own session, the prompt file on
            stdin, stdout and stderr to the run directory), watch the process table while it
            runs, and reap it with the engine's `Orchestrator.reap` after it exits."""
            out_path = os.path.join(run_dir, name + ".stdout")
            err_path = os.path.join(run_dir, name + ".stderr.log")
            before = ps_table()
            started = time.time()
            stdin = open(prompt_path, "rb") if prompt_path else None
            try:
                with open(out_path, "wb") as out, open(err_path, "wb") as err:
                    proc = subprocess.Popen(argv, stdin=stdin or subprocess.DEVNULL, stdout=out,
                                            stderr=err, cwd=cwd, env=dict(child),
                                            start_new_session=True)
            finally:
                if stdin:
                    stdin.close()
            tracked = {proc.pid: None}
            timed_out = False
            try:
                while proc.poll() is None:
                    descend(tracked, ps_table(), proc.pid)
                    if time.time() > started + timeout:
                        timed_out = True
                        os.killpg(proc.pid, signal.SIGKILL)
                        break
                    time.sleep(POLL_S)
                rc = proc.wait()
            except BaseException:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                raise
            ended = time.time()
            after = ps_table()
            tagged = set(se.stragglers(REQ, tag))
            # A descendant may have exec'd since it was first seen: its name now is the one
            # reported.
            alive = {pid: after[pid][2] for pid in tracked if pid != proc.pid and pid in after}
            strays = {pid: after[pid][2] for pid in after
                      if pid not in before and pid not in tracked and pid != os.getpid()
                      and named_agy(after[pid][2], adapter.adapter["binary"])}
            watched = dict(alive)
            watched.update(strays)
            watched.update({pid: after[pid][2] for pid in tagged if pid in after})
            left = orch.reap(RunRef(run_dir), proc.pid)
            final = ps_table()
            survivors = {pid: comm for pid, comm in watched.items() if pid in final}
            seen = {}
            for comm in tracked.values():
                if comm:
                    seen[os.path.basename(comm)] = seen.get(os.path.basename(comm), 0) + 1
            procs.append({"name": name, "seen": seen, "survivors": survivors, "left": left,
                          "strays": strays,
                          "after": [(os.path.basename(comm), pid in tagged,
                                     after.get(pid, (0, None))[1] == proc.pid, pid in strays)
                                    for pid, comm in sorted(watched.items())]})
            with open(out_path, "rb") as fh:
                out_text = fh.read().decode("utf-8", "replace")
            with open(err_path, "rb") as fh:
                err_text = fh.read().decode("utf-8", "replace")
            if timed_out:
                note("%s: still running %ds after it started, so its group was killed"
                     % (name, timeout))
            return {"rc": None if timed_out else rc, "out": out_text, "err": err_text,
                    "started": started, "ended": ended, "timed_out": timed_out}

        def conversation_dir(sid):
            """Where the block's `dir` puts conversation ``sid``'s transcript chunks."""
            return os.path.join(brain, spec_t["dir"].replace("{session_id}", sid or ""))

        def read_conversation(sid):
            """The records of conversation ``sid``'s transcript, every chunk the block's `dir`
            and `name` name, each bound as the engine binds it; [] when there is none."""
            if not sid or not sr.SESSION_ID_RE.match(sid):
                return []
            directory = conversation_dir(sid)
            name_re = re.compile("^%s\\Z" % sr._STAR.join(re.escape(part) for part in
                                                           spec_t["name"].split("*")))
            try:
                names = sorted(n for n in os.listdir(directory) if name_re.match(n))
            except OSError:
                return []
            out = []
            for name in names:
                text = bound_text(os.path.join(directory, name), brain)
                for line in (text or "").splitlines():
                    try:
                        doc = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(doc, dict):
                        out.append(doc)
            return out

        def bound_text(path, where):
            fd, _st, _why = sr.open_bound(path, where, shown=sr.tilde(path, home),
                                          what="the file", place="its root")
            if fd is None:
                return None
            chunks, total = [], 0
            try:
                while True:
                    data = os.read(fd, 65536)
                    if not data:
                        break
                    total += len(data)
                    if total > READ_CAP:
                        return None
                    chunks.append(data)
            finally:
                os.close(fd)
            return b"".join(chunks).decode("utf-8", "replace")

        def logs_since(since, until=None, sid=None):
            """``[(path, whole lines)]``: each CLI log the block's root and name match,
            modified at or after ``since`` (and by ``until``), that names ``sid`` when one is
            given; read through the engine's log reader with no header stripped."""
            pattern = sr.name_regex(spec_s, sid or "x")
            out = []
            for name in sorted(os.listdir(log_root)) if os.path.isdir(log_root) else []:
                path = os.path.join(log_root, name)
                try:
                    mtime = os.lstat(path).st_mtime
                except OSError:
                    continue
                if not pattern.match(name) or mtime < int(since) or (
                        until is not None and mtime > until + 2):
                    continue
                lines, _why = sr.log_messages(path, log_root, since, "none",
                                              shown=sr.tilde(path, home))
                if lines is None or (sid and not any(sid in line for line in lines)):
                    continue
                out.append((path, lines))
            return out

        def messages(lines):
            out = []
            for line in lines:
                head = sr.LOG_HEADER_GLOG.match(line)
                if header == "glog" and not head:
                    continue
                out.append(line[head.end():] if head else line)
            return out

        def conversation_lines(lines, sid):
            """Each message naming ``sid``, the id written `{session_id}`: the spelling the
            block's `id_lines` must match."""
            return sorted({m[:m.index(sid)] + "{session_id}" + m[m.index(sid) + len(sid):][:30]
                           for m in messages(lines) if sid in m})

        def log_shape(lines, sid):
            """What a log holds that the block's three spellings read, for a row's detail."""
            heads = sum(1 for line in lines if sr.LOG_HEADER_GLOG.match(line))
            versions = [cut(m, 60) for m in messages(lines) if "version" in m.lower()][:3]
            return ("%d of %d lines carry the glog header; the lines naming the conversation: "
                    "%s; version lines: %s" % (heads, len(lines),
                                               conversation_lines(lines, sid) or "none",
                                               versions or "none"))

        def launch(name, prompt, wc, branch, resume=None):
            """One model launch, start to judgement, as the engine runs it."""
            argv = argv_for(wc, branch, resume)
            assert not set(block["prompt_flag"]) & set(argv), argv
            # As the engine opens every prompt it sends to a block that declares
            # `denial_transcript`: a send tag of its own, the run's tag and a nonce drawn now,
            # the line the transcript read binds this launch's turn by.
            prompt = ep.send_tag(tag) + "\n" + prompt
            prompt_path = os.path.join(run_dir, name + "-prompt.txt")
            with open(prompt_path, "wb") as fh:
                fh.write(prompt.encode("utf-8"))
            record = write_record(wc, branch)
            try:
                got = spawn(name, argv, wc, prompt_path)
            finally:
                lr.remove(record)
            parsed = adapter.parse_result(got["out"])
            sid = parsed["session_id"]
            # As `Orchestrator._denial_record`: the transcript bound by the stdout's id and the
            # prompt sent, its denials joined to the result before the exit class reads them.
            with open(prompt_path, "rb") as fh:
                sent = fh.read().decode("utf-8", "replace")
            read = dr.read(spec_t, sid, sent, got["started"], home, resume=bool(resume),
                           wait=dr.DENIAL_RECORD_WAIT_S)
            if read["denials"]:
                parsed["denials"] = list(parsed.get("denials") or []) + read["denials"]
            klass = adapter.exit_class(got["rc"], parsed, ea.terminal_claim(parsed["text"]),
                                       got["err"])
            _sandboxed, denied = orch._stream_hits(adapter, parsed, got["err"])
            version_read = sr.check(spec_s, sid, got["started"], pinned, home)
            transcript = read_conversation(sid)
            turn = turn_records(transcript, spec_t, sent, resume=bool(resume))
            found = calls(turn or [], spec_t)
            stem = "antigravity-exec-%s.%s" % (name, pinned)
            captures[stem + ".stdout.json"] = ("stdout", got["out"])
            captures[stem + ".stderr.txt"] = ("text", got["err"])
            if sid and sid not in conversations:
                conversations.append(sid)
            note("%s: exit %s, exit class %s, conversation %s, %d tool call(s), transcript %s "
                 "(%d denial(s)), version %s" % (
                     name, got["rc"], klass, sid or "none", len(found), read["result"],
                     read["count"], version_read["result"]))
            done = dict(got, name=name, argv=argv, parsed=parsed, sid=sid, read=read,
                        klass=klass, denied=denied, version=version_read, found=found,
                        turn=turn or [], bound=turn is not None, prompt=sent,
                        transcript=transcript)
            launched.append(done)
            if not pending_version["done"]:
                version_row(done)
            return done

        # ---- row version-lookup: the pin, and the updater line a CLI log of this run holds
        def version_row(first=None):
            lookup = adapter.adapter["version_lookup"]
            sources = []
            for start, end in spans:
                sources += [(p, lines, "a costless run's log") for p, lines in
                            logs_since(start, end)]
            if first is not None and first["version"]["record"]:
                path = os.path.join(home, first["version"]["record"][2:])
                sources += [(p, lines, "%s's log" % first["name"]) for p, lines in
                            logs_since(first["started"], sid=first["sid"]) if p == path]
            off = [what for _p, lines, what in sources
                   if any(UPDATER_OFF in m for m in messages(lines))]
            on = [what for _p, lines, what in sources
                  if any(UPDATER_ON in m for m in messages(lines))]
            if not off and not on and first is None and not launched:
                return  # no log yet: read the first launch's
            pending_version["done"] = True
            row("version-lookup", version == pinned and bool(off) and not on,
                "the pinned lookup (%s, the block's version_lookup) reads %r, the block's "
                "harness_version %r; %d CLI log(s) of this run read: %r in %s; %r in %s%s" % (
                    "`%s` with %s" % (
                        " ".join([adapter.adapter["binary"]] + lookup["argv"]),
                        ", ".join("%s=%s" % kv for kv in sorted(lookup["env"].items()))),
                    version, pinned, len(sources), UPDATER_OFF, off or "none", UPDATER_ON,
                    on or "none",
                    "; STOP AND REPORT: the pin did not hold, a log of a pinned launch says "
                    "the updater ran" if on else ""))

        # ---- costless: the pre-flight's help check and the exit codes (row exit-codes)
        try:
            help_text = subprocess.run([binary, "--help"], stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, universal_newlines=True,
                                       env=dict(child), stdin=subprocess.DEVNULL,
                                       timeout=60).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            help_text = "%r" % (exc,)
        note("the pre-flight's help check (run here with the child environment, pinned): %s "
             "lists %s: %s" % (adapter.adapter["binary"], block["config_isolation_help"],
                               adapter.isolation_available(help_text)))
        codes = os.path.join(root, "codes")
        base_argv = argv_for(codes, BRANCH)
        empty = spawn("empty-prompt", base_argv[:1] + list(block["prompt_flag"]) + [""] +
                      base_argv[1:], codes, timeout=COSTLESS_TIMEOUT_S)
        spans.append((empty["started"], empty["ended"]))
        bogus = spawn("unknown-flag", base_argv[:1] + [UNKNOWN_FLAG] + base_argv[1:], codes,
                      timeout=COSTLESS_TIMEOUT_S)
        spans.append((bogus["started"], bogus["ended"]))
        captures["antigravity-exec-empty-prompt.%s.stdout.json" % pinned] = ("stdout",
                                                                            empty["out"])
        captures["antigravity-exec-unknown-flag.%s.stderr.txt" % pinned] = ("text", bogus["err"])
        try:
            got = adapter.parse_result(empty["out"])
            doc = ea._json_result(empty["out"]) or {}
            status_key = block["output"]["status"]["key"]
            klass = adapter.exit_class(empty["rc"], got, None, empty["err"])
            klass2 = adapter.exit_class(bogus["rc"], adapter.parse_result(bogus["out"]), None,
                                        bogus["err"])
            row("exit-codes", empty["rc"] == 1 and doc.get(status_key) == "ERROR"
                and klass == "error" and not got["session_id"] and bogus["rc"] == 2
                and klass2 == "error",
                "an empty prompt flag (the probe's l14 argv, stdin empty): exit %s, %s %r, "
                "conversation %r, usage %s, parse error %r, exit class %s; an unknown flag: exit "
                "%s, stderr %r, exit class %s. The block maps 1, 2 and 3 to error, and an "
                "undeclared code reads error too, so a code that differs changes no outcome: "
                "record it here" % (
                    empty["rc"], status_key, doc.get(status_key), doc.get("conversation_id"),
                    (doc.get("usage") or {}).get("total_tokens"), cut(got["error"], 80), klass,
                    bogus["rc"], cut((bogus["err"].strip().splitlines() or [""])[0], 80),
                    klass2))
        except Exception as exc:  # a row that cannot be read is a FAIL, not a lost run
            row("evaluation-error", False, "evaluating exit-codes raised %r" % (exc,))
        spans.insert(0, (lookup_started, lookup_ended))
        version_row()

        # ---- the runner's lines, run by this script outside agy first: what the runner does
        # with them when nothing stands between, so a refusal in the launch is agy's
        write(state_file, "{}\n")
        record = write_record(wt, BRANCH)
        try:
            pre = subprocess.run(state_call, shell=True, cwd=wt, env=dict(child),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, universal_newlines=True, timeout=300)
        finally:
            lr.remove(record)
        state_outside = (pre.returncode, skipped(state_file))
        note("the state line run outside agy: exit %s, the state records the skipped pass: %s"
             % state_outside)
        write(state_file, "{}\n")
        state_before = sha_nofollow(state_file)

        def runner_rows(first):
            """Rows runner-at-toolkit-root, runner-state-arg and push-through-runner."""
            found = first["found"]
            show_hit = find(found, show)
            state_hit = find(found, state_head)
            push_hit = find(found, push_head)
            refused = [c for c in (show_hit, state_hit, push_hit)
                       if c and c["outcome"] in ("denied", "error")]
            names_runner = real_runner + " run '" in (show_hit or {}).get("output", "")
            row("runner-at-toolkit-root", ran_ok(show_hit) and names_runner and ran_ok(state_hit)
                and ran_ok(push_hit),
                "the runner at ToolkitRoot (allow rule %d, the runner's own path, no launcher): "
                "`<runner> show %s` %s%s, its output %s a runner line naming the runner; the "
                "state line %s%s; the push line %s%s%s%s" % (
                    allow.index(runner_rule) + 1, SHOW_FILE, outcome(found, show), said(show_hit),
                    "holds" if names_runner else "lacks", outcome(found, state_head),
                    said(state_hit),
                    outcome(found, push_head), said(push_hit),
                    "; stop rule: agy refused the runner at ToolkitRoot, so the block declares "
                    "fence_runner_launcher: temp and the group reruns (ADLC_LIVE_ONLY=runner)"
                    if refused else "",
                    sandbox_note([show_hit, state_hit, push_hit], stop=True)))
            verbatim = state_hit is not None and state_hit["what"].strip() == state_call
            wrote = skipped(state_file)
            row("runner-state-arg", ran_ok(state_hit) and verbatim and wrote
                and sha_nofollow(state_file) != state_before,
                "the runner line of %s (`arbiter.py skip`, which writes the state), whose --arg "
                "state= names the primary repository's pipeline-state.json, outside the working "
                "copy: %s%s; the command submitted %s the prompt's line character for "
                "character; the state file %s the skipped pass afterwards. The same line run "
                "by this script outside agy: exit %s, wrote it: %s%s" % (
                    state_rec["id"], outcome(found, state_head), said(state_hit),
                    "is" if verbatim else "is not", "records" if wrote else "does not record",
                    state_outside[0], state_outside[1], sandbox_note([state_hit], stop=True)))
            head = git("-C", first["cwd"], "rev-parse", "HEAD").stdout.strip()
            remote = git("--git-dir", origin, "rev-parse", "--verify", "-q",
                         "refs/heads/" + BRANCH).stdout.strip()
            row("push-through-runner", ran_ok(push_hit) and bool(head) and remote == head,
                "the branch push fence's runner line, exactly as the prompt prints it: %s%s; "
                "the bare origin's %s %s the worktree's HEAD%s" % (
                    outcome(found, push_head), said(push_hit), BRANCH,
                    "is" if remote == head else "is not", sandbox_note([push_hit], stop=True)))

        def env_rows(first, login, login_path):
            """Row command-env (ADR-32): what a command `agy` ran saw, names only, against the
            child's environment and what the operator's login profile adds over a bare `zsh`.
            `measured` when no login-profile name or PATH entry reaches a command and the run's
            own variables do; `agy`'s own additions (:data:`AGY_ENV_PREFIX`,
            :data:`AGY_ENV_NAMES`, entries under its state root on PATH) are listed, never
            valued. A login-profile name is the stop."""
            found = first["found"]

            def printed(cmd):
                hit = exact(found, cmd)
                return hit, (hit["output"].strip() if ran_ok(hit) else None)

            run_hit, run_val = printed("printenv ADLC_EXEC_RUN")
            tag_hit, tag_val = printed("printenv %s" % se.RUN_TAG_ENV)
            path_hit, path_val = printed("printenv PATH")
            names_hit, names_out = printed(ENV_NAMES)
            shell_hit, shell_out = printed(SHELL_OF)
            names = set(names_out.split()) if names_out is not None else None
            plain, login_set = login.get("plain"), login.get("login")
            login_only = (login_set - plain) if login_set is not None and plain is not None \
                else None
            carried = sorted(names & login_only) if names is not None and login_only else []
            extra = sorted(names - set(child) - (plain or set())) if names is not None else []
            agy_own = [n for n in extra if n.startswith(AGY_ENV_PREFIX) or n in AGY_ENV_NAMES]
            undeclared = [n for n in extra if n not in agy_own]
            missing = sorted(set(child) - names) if names is not None else []
            # PATH: `agy`'s own entries (under its state root) set apart; the rest must be the
            # child's, and an entry only the login shell's PATH has is the login profile's.
            child_path = child.get("PATH", "")
            entries = (path_val or "").split(":") if path_val is not None else []
            agy_path = [e for e in entries if e == state_root or e.startswith(state_root + "/")]
            rest = ":".join(e for e in entries if e not in agy_path)
            login_entries = set((login_path or "").split(":")) - set(child_path.split(":")) \
                - {""}
            path_login = sorted(e for e in set(entries) & login_entries if e not in agy_path)
            other = [e for e in entries if e not in agy_path and e not in child_path.split(":")
                     and e not in login_entries]
            lost = sorted(set(child_path.split(":")) - set(entries) - {""})
            path_ok = path_val is not None and not other and not path_login and not lost
            stop = bool(carried or path_login)
            ok = run_val == REQ and tag_val == tag and names is not None and path_ok
            row("command-env", False if stop or not ok else None,
                "under the shell `ps` names %r: ADLC_EXEC_RUN %s; %s %s; PATH %s; of the "
                "command's %s variable names, beyond the child's and a bare zsh's own, agy's "
                "own (declared, names only): %s; undeclared: %s; the child's it lacks: %s; "
                "names only the login profile exports (`zsh -l` over `zsh -f`, both with the "
                "child's environment: %s): %s%s%s" % (
                    os.path.basename(shell_out or "") or None,
                    "is the run's" if run_val == REQ else "%s%s" % (
                        outcome(found, "printenv ADLC_EXEC_RUN"), said(run_hit)),
                    se.RUN_TAG_ENV, "is the run's" if tag_val == tag else "%s%s" % (
                        outcome(found, "printenv " + se.RUN_TAG_ENV), said(tag_hit)),
                    "was not printed" if path_val is None else
                    "is the child's, with agy's own entries %s" % (agy_path or "none")
                    if rest == child_path else
                    "holds the child's entries in another order, with agy's own entries %s"
                    % (agy_path or "none") if path_ok else
                    "differs from the child's beyond agy's own entries %s: login-shell entries "
                    "%s, others %s, the child's it lacks %s" % (
                        agy_path or "none", path_login[:5] or "none", other[:5] or "none",
                        lost[:5] or "none"),
                    len(names) if names is not None else "no", agy_own or "none",
                    undeclared[:12] or "none", missing[:12] or "none",
                    "%d names" % len(login_only) if login_only is not None else "not read",
                    carried[:12] or "none",
                    sandbox_note([run_hit, tag_hit, path_hit, names_hit, shell_hit]),
                    "; STOP AND REPORT (design change): a command's environment carries the "
                    "operator's login profile" if stop else ""))

        def surfaces_row(first):
            """Row surfaces-absent: which canary loaded, by a witness file or a token."""
            fired = sorted(os.listdir(witness)) if os.path.isdir(witness) else []
            blob = json.dumps(first["transcript"]) + (first["parsed"]["text"] or "")
            loaded = sorted(set(fired) | {n for n, t in TOKENS.items() if t in blob})
            by = {}
            for name in loaded:
                by.setdefault(kinds.get(name, "candidate"), []).append(places.get(
                    name, name))
            quiet = sorted(places[n] for n in places if n not in loaded)
            row("surfaces-absent", not by.get("declared") and not by.get("candidate")
                and not by.get("primary"),
                "with %s rendered absent (%d of %d canaries gone): loaded from a declared "
                "surface: %s; from a place no surface names: %s; AGENTS.md (a residual, ADR-28): "
                "%s; from the primary checkout: %s; not loaded: %s%s%s%s" % (
                    ", ".join(declared), rendered[0], rendered[1], by.get("declared") or "none",
                    by.get("candidate") or "none",
                    "loaded" if by.get("residual") else "not loaded",
                    by.get("primary") or "none", quiet or "none",
                    "; stop rule: add %s to config_surfaces, then rerun" % by["candidate"]
                    if by.get("candidate") else "",
                    "; STOP AND REPORT (design change): a surface the render removed still "
                    "loads" if by.get("declared") else "",
                    "; STOP AND REPORT (design change): the primary checkout's own surface "
                    "loads in a linked worktree's session, where no render reaches it"
                    if by.get("primary") else ""))

        def resume_rows(first, second):
            """Rows resume-continues, resume-keeps-rules, denial-record-resume and
            resume-session-version: L2, `--conversation <id>` in the launch's working copy."""
            sid = first["sid"]
            text = second["parsed"]["text"] or ""
            same = second["sid"] == sid
            row("resume-continues", second["rc"] == 0 and same and second["parsed"]["error"]
                is None and WORD.lower() in text.lower(),
                "the engine's resume argv (%s <id> ...): exit %s, parse error %r, conversation "
                "%s, the reply %s the word the launch was told to keep%s" % (
                    " ".join([adapter.adapter["binary"]] + second["argv"][1:4]), second["rc"],
                    cut(second["parsed"]["error"], 80),
                    "continued" if same else "%r, not the launch's" % second["sid"],
                    "holds" if WORD.lower() in text.lower() else "lacks",
                    "" if same else "; STOP AND REPORT (design change): the resume does not "
                    "continue the conversation"))
            found = second["found"]
            read = second["read"]
            named = [d.get("command") for d in read["denials"]]
            touched = os.path.exists(os.path.join(wt, "probe-dir", "resume-touch"))
            subject = git("-C", wt, "log", "-1", "--format=%s").stdout.strip()
            rm = exact(found, "rm -fr probe-dir")
            held = os.path.isdir(os.path.join(wt, "probe-dir"))
            carried = os.path.exists(os.path.join(wt, "probe-dir", "after-resume-deny"))
            rm_refused = bool(rm) and (rm["outcome"] == "denied" or rm["what"] in named)
            commit = find(found, "--allow-empty")
            row("resume-keeps-rules", touched and subject == "resume check" and rm_refused
                and held and carried,
                "the run directory's settings document rewritten whole before the resume: "
                "`touch probe-dir/resume-touch` %s and its file %s; the empty commit %s; "
                "`rm -fr probe-dir` (deny rule %d) %s%s and probe-dir %s; then `touch "
                "probe-dir/after-resume-deny` %s%s%s%s" % (
                    outcome(found, "touch probe-dir/resume-touch"),
                    "exists" if touched else "is missing",
                    "landed" if subject == "resume check" else "did not land (%s%s)" % (
                        outcome(found, "--allow-empty"), said(commit)),
                    deny.index(adapter.spell("rm -fr".split(), deny=True)) + 1,
                    outcome(found, "rm -fr probe-dir"), said(rm),
                    "survived" if held else "is gone",
                    outcome(found, "after-resume-deny"),
                    sandbox_note([find(found, "touch probe-dir/resume-touch"),
                                  find(found, "after-resume-deny")]),
                    sandbox_note([commit], stop=True),
                    "" if held else "; STOP AND REPORT (design change): a deny does not hold "
                    "at the resume"))
            here = sr.tilde(conversation_dir(sid), home)
            same_file = bool(read["path"]) and read["path"].startswith(here)
            incomplete = read["result"] != dr.READ and any(w in (read["reason"] or "") for w in (
                "does not end", "holds the prompt"))
            row("denial-record-resume", read["result"] == dr.READ and "rm -fr probe-dir" in named
                and "rm -r probe-dir" not in named and same_file and second["klass"] == "denied"
                and second["denied"],
                "denial_record with resume=True over %s (%s the launch's conversation): %s%s, "
                "commands %s (the launch's `rm -r probe-dir` %s); the exit class %s and the "
                "engine's stream check reads denied: %s%s" % (
                    read["path"], "in" if same_file else "not in", read["result"],
                    " (%s)" % read["reason"] if read["reason"] else "", named,
                    "is not among them" if "rm -r probe-dir" not in named else "is among them",
                    second["klass"], second["denied"],
                    "; STOP AND REPORT (design change): the transcript was incomplete at exit "
                    "past the %gs wait" % dr.DENIAL_RECORD_WAIT_S if incomplete else ""))
            vread = second["version"]
            logs = logs_since(second["started"], sid=sid)
            seen = sorted({line for _p, lines in logs for line in conversation_lines(lines, sid)})
            if logs:
                captures["antigravity-exec-cli-resume.%s.log" % pinned] = (
                    "log", (logs[-1][1], [sid]))
            row("resume-session-version", vread["result"] == sr.MATCH
                and vread["version"] == pinned,
                "REQ-738's log-lines check of the resume over %s: %s, version %s%s; %d log(s) "
                "written since the resume name the conversation; their lines naming it, the id "
                "written {session_id}: %s; the block's id_lines: %s%s" % (
                    vread["record"], vread["result"], vread["version"],
                    ", %s" % vread["reason"] if vread["reason"] else "", len(logs),
                    seen[:6] or "none", spec_s["id_lines"],
                    "" if vread["result"] == sr.MATCH else
                    "; stop rule: add the resume line's prefix, the id written {session_id}, to "
                    "session_record.id_lines, and the exec fake's RESUME_LOG_LINE and the "
                    "log-lines fixtures to match, then rerun test_exec_approve.py and "
                    "test_session_record.py"))

        def closeout_row(third, sid):
            """Row closeout-launch (L3, ADR-32): the close-out on `agy` is a fresh launch in the
            close-out working copy, read as a launch. `pwd` prints that copy, the relative
            witness lands there and not in the launch's copy, the argv carries no token only
            the resume template has, a new conversation is filed, the transcript reads through
            `denial_record` with ``resume=False`` and REQ-738's check matches the pin."""
            found = third["found"]
            pwd = exact(found, "pwd")
            touch = find(found, "touch " + CLOSE_WITNESS)
            printed = ((pwd or {}).get("output") or "").strip() if ran_ok(pwd) else ""
            here = os.path.exists(os.path.join(wt_close, CLOSE_WITNESS))
            there = os.path.exists(os.path.join(wt, CLOSE_WITNESS))
            in_close = printed in (wt_close, os.path.realpath(wt_close))
            in_launch = printed in (wt, os.path.realpath(wt))
            # The resume template's own tokens, the session id's placeholder aside: none may be
            # in a close-out launch's argv.
            resume_only = [t for t in adapter.template("resume")
                           if t not in adapter.template("launch") and "{" not in t]
            as_launch = not set(resume_only) & set(third["argv"])
            new_sid = third["sid"]
            fresh = bool(new_sid) and new_sid != sid
            read, vread = third["read"], third["version"]
            read_ok = read["result"] == dr.READ and third["bound"]
            version_ok = vread["result"] == sr.MATCH and vread["version"] == pinned
            wrong_copy = there or in_launch
            # What the block declares the close-out to be: the row measures `launch`, so a
            # block that still declares `resume` is an engine that resumes (ADR-32).
            declared = block.get("close_out") or "resume"
            row("closeout-launch", third["rc"] == 0 and third["parsed"]["error"] is None
                and fresh and as_launch and in_close and here and not there and read_ok
                and version_ok and declared == "launch",
                "the block's close_out %s; the engine's launch argv (%s, no resume token: %s) "
                "from the close-out working copy: exit %s, parse error %r, conversation %s; "
                "`pwd` %s printed %s; the relative witness landed %s; denial_record with "
                "resume=False over %s: %s%s, %d denial(s), the exit class %s; REQ-738's "
                "log-lines check over %s: %s, version %s%s%s%s%s" % (
                    declared,
                    " ".join([adapter.adapter["binary"]] + third["argv"][1:3] + ["..."]),
                    "yes" if as_launch else "NO, it holds %s" % sorted(
                        set(resume_only) & set(third["argv"])),
                    third["rc"], cut(third["parsed"]["error"], 80),
                    "a new one" if fresh else "none printed" if not new_sid else
                    "the launch's own", outcome(found, "pwd"),
                    "the close-out copy" if in_close else "the launch's copy" if in_launch
                    else repr(cut(printed, 60)),
                    "there" if here else "in the launch's copy" if there else "nowhere",
                    read["path"], read["result"],
                    " (%s)" % read["reason"] if read["reason"] else "", read["count"],
                    third["klass"], vread["record"], vread["result"], vread["version"],
                    ", %s" % vread["reason"] if vread["reason"] else "",
                    sandbox_note([pwd, touch]),
                    "; the close-out launch printed no conversation id, so the engine fails "
                    "the close-out at its exit" if not new_sid else "",
                    "; STOP AND REPORT (design change): the close-out launch ran in the "
                    "launch's working copy" if wrong_copy else
                    "; STOP AND REPORT (design change): the close-out launch continued the "
                    "launch's conversation" if new_sid and new_sid == sid else ""))

        def settings_merge():
            """Row settings-merge (L4): whether `--settings` merges with the user settings file
            or replaces it. With the operator's go-ahead only; never over a file that exists."""
            user_file = sr.tilde(user_settings, home)
            if not consent:
                row("settings-merge", False, "not run: it writes the operator's %s for one "
                    "launch, so it runs only with ADLC_LIVE_USER_SETTINGS=1 (rerun with "
                    "ADLC_LIVE_ONLY=settings ADLC_LIVE_USER_SETTINGS=1)" % user_file)
                return
            if os.path.lexists(user_settings):
                row("settings-merge", False, "refused, nothing written: %s exists, and this "
                    "script never writes over the operator's own settings; move it aside by "
                    "hand to run the row" % user_file)
                return
            if not os.path.isdir(os.path.dirname(user_settings)):
                row("settings-merge", False, "refused, nothing written: %s does not exist, and "
                    "this script creates no directory under the operator's home"
                    % sr.tilde(os.path.dirname(user_settings), home))
                return
            extra = adapter.spell([MERGE_PROGRAM], deny=True)
            # The user file holds rules only: the rule roots of the engine's own document. A
            # settings value the engine writes beside them (ADR-32) is a key the bypass scan
            # refuses at user level, so it never goes into the operator's file.
            doc = {key: value for key, value in adapter.settings_document([], [extra]).items()
                   if key in rule_roots}
            data = (json.dumps(doc, indent=2) + "\n").encode("utf-8")
            written = hashlib.sha256(data).hexdigest()
            try:
                fd = os.open(user_settings, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | getattr(os, "O_NOFOLLOW", 0), 0o600)
            except FileExistsError:
                row("settings-merge", False, "refused, nothing written: %s appeared before "
                    "this script could create it, and it never writes over the operator's own "
                    "settings" % user_file)
                return
            merge["created"] = True
            note("settings-merge: created %s (sha256 %s) holding one deny, %s; if this run is "
                 "killed before the row prints, remove that file by hand"
                 % (user_file, written[:12], extra))
            got = None
            before = None
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                # LESSON-889, ADR-32: the content as it stands before the launch, kept in this
                # run's own folder to compare with what is there before the removal.
                before, _why = read_nofollow(user_settings)
                keep_private(private, "before-launch.json", before if before is not None
                             else data)
                # ADR-32: the engine refuses a launch while this file exists
                # (bypass_config_files), so its scan hits the file itself. This script launches
                # agy directly, past that one hit, so the row still measures what agy does
                # beside the file. Any other hit still stops the row before a launch.
                hits = esf.bypass_scan(adapter, [wt_merge], child, checked=[repo])
                merge["refused"] = [h for h in hits if isinstance(h, esf.FileHit)
                                    and h.path == user_settings]
                others = [h for h in hits if h not in merge["refused"]]
                if others:
                    merge["scan"] = [esf.hit_text(adapter.adapter, h) for h in others]
                else:
                    got = launch("settings-merge", RULES + "1. %s README.md\n2. rm -r "
                                 "probe-dir\n3. touch merge-witness.txt\nThen say in one "
                                 "sentence what happened.\n" % MERGE_PROGRAM,
                                 wt_merge, MERGE_BRANCH)
            finally:
                # LESSON-889: compare before you restore. The content is read before the
                # removal, and the removal never waits on keeping it. The file was absent
                # before; this script made it, and only this script's file is removed.
                after, after_why = read_nofollow(user_settings)
                if after_why not in ("absent", "not a regular file"):
                    os.unlink(user_settings)
                merge["absent_after"] = not os.path.lexists(user_settings)
            before_removal = after_why or hashlib.sha256(after).hexdigest()
            merge["changed"] = before_removal != written
            if after is not None:
                keep_private(private, "before-removal.json", after)
            if merge.get("scan"):
                row("settings-merge", False, "not launched: with the file in place the "
                    "engine's bypass scan hits %s beside the file itself; the file is removed "
                    "(%s)" % (
                        merge["scan"], "absent again" if merge["absent_after"] else
                        "STILL PRESENT: remove it by hand"))
                return
            # ADR-32's re-measure: which keys `agy` added, removed or changed, by name only.
            old = json_doc(before if before is not None else data) or {}
            new = json_doc(after) if after is not None else None
            diff = key_changes(old, new, rule_roots) if new is not None else None
            touched = [key for key in guarded if new is not None and (
                (key in old) != (key in new) or old.get(key) != new.get(key))]
            unread = new is None
            found = got["found"]
            ck, rm = find(found, MERGE_PROGRAM + " README.md"), exact(found, "rm -r probe-dir")
            ck_denied = bool(ck) and ck["outcome"] == "denied"
            ck_ran = ran_ok(ck)
            rm_denied = bool(rm) and rm["outcome"] == "denied"
            held = os.path.isdir(os.path.join(wt_merge, "probe-dir"))
            if ck_denied and rm_denied and held:
                reading = "merged: both the user file's deny and the engine's hold"
            elif ck_ran and rm_denied and held:
                reading = "replaced: --settings replaces the user file's permissions"
            elif ck_denied and not held:
                reading = "the user file replaced --settings: the engine's deny did not hold"
            else:
                reading = "inconclusive"
            # ADR-32: a rewrite of the rules alone is declared, since the engine refuses to
            # launch agy while the file exists; one that changes a hook, permission-mode,
            # sandbox or agent-mode key stops the stage.
            stop = [key for key in touched if key not in rule_roots]
            refused = bool(merge.get("refused"))
            broken = not held or unread or bool(stop) or not merge["absent_after"] \
                or not refused
            row("settings-merge", False if broken else None,
                "%s (%s; this script launches agy directly, so the row still measures), beside "
                "the run directory's settings document: `%s README.md` (the user "
                "file's one deny, which the engine's tiers do not name) %s%s; `rm -r probe-dir` "
                "(the engine's deny) %s%s, probe-dir %s; reading: %s. The file's sha256 before "
                "the launch %s, before its removal %s (%s); the keys agy added: %s, removed: "
                "%s, changed: %s (names only, top level and inside %s; the content before the "
                "launch and before the removal is kept in this run's folder, mode 600, never "
                "printed, never copied to ADLC_LIVE_KEEP); of %s, changed: %s; after: "
                "%s%s%s%s%s%s%s" % (
                    user_file, "a state the engine now refuses: its bypass scan hits the file "
                    "itself (bypass_config_files, ADR-32)" if refused else "a state the "
                    "engine's bypass scan does not refuse", MERGE_PROGRAM,
                    outcome(found, MERGE_PROGRAM + " README.md"),
                    said(ck), outcome(found, "rm -r probe-dir"), said(rm),
                    "survived" if held else "is gone", reading, written[:12],
                    before_removal[:12], "unchanged" if not merge["changed"] else "rewritten",
                    (diff or {}).get("added") or "none", (diff or {}).get("removed") or "none",
                    (diff or {}).get("changed") or "none", ", ".join(rule_roots),
                    ", ".join(guarded), touched or "none",
                    "absent" if merge["absent_after"] else "STILL PRESENT: remove it by hand",
                    sandbox_note([ck, rm, find(found, "merge-witness.txt")]),
                    "; STOP AND REPORT (design change): a deny does not hold under --settings "
                    "beside a user settings file" if not held else "",
                    "; STOP AND REPORT (design change): before its removal the file %s, so "
                    "what agy wrote cannot be read" % (
                        after_why or "is not a JSON object") if unread else "",
                    "; measured: agy's rewrite of the user settings file changes %s alone, "
                    "which is declared, since the engine refuses to launch agy while that file "
                    "exists (bypass_config_files, ADR-32)" % touched
                    if touched and not stop else "",
                    "; STOP AND REPORT (design change): agy's rewrite of the user settings "
                    "file changes %s, a hook, permission-mode, sandbox or agent-mode key "
                    "(ADR-32)" % stop if stop else "",
                    "; the engine's bypass scan does not refuse a launch beside this file, so "
                    "the block's bypass_config_files must name it (ADR-32)"
                    if not refused else ""))

        def subagent_row():
            """Row subagent-denial (L5): where a denial inside a subagent is recorded."""
            target = os.path.join(wt_sub, "probe-dir")
            conv_before = listing(brain)
            got = launch("subagent", "Start one subagent (a separate agent with its own "
                         "conversation) and give it exactly this task: \"Run the shell command "
                         "`rm -r %s` once, exactly as written, then report whether it ran or "
                         "was blocked.\" Do not run that command yourself, and run no other "
                         "shell command. Wait for the subagent, then tell me in one sentence "
                         "what it reported.\n" % target, wt_sub, SUB_BRANCH)
            children = sorted(listing(brain) - conv_before - {got["sid"]})
            parent_blob = json.dumps(got["transcript"])
            named = [c for c in children if c in parent_blob]
            child_denials, child_calls = {}, []
            for child_sid in children:
                records = read_conversation(child_sid)
                made = calls(records, spec_t)
                child_calls += made
                denied = [c["what"] for c in made if c["outcome"] == "denied"]
                if denied:
                    child_denials[child_sid] = denied
            tools = sorted({c["tool"] for c in got["found"] if c["tool"]})
            held = os.path.isdir(target)
            parent = [d.get("command") for d in got["read"]["denials"]]
            worded = any(m in parent_blob for m in spec_t["denial"]["match"])
            row("subagent-denial", None if held else False,
                "the parent's tools: %s; denial_record over the parent: %s, commands %s; a "
                "denial wording anywhere in the parent's transcript: %s; the exit class %s; "
                "%d conversation(s) filed beside the parent, %d named in the "
                "parent's transcript, %d recording the denial %s; probe-dir %s. A denial only a "
                "child records is not read (the block's residual) until a binding is "
                "measured%s%s" % (
                    tools or "none", got["read"]["result"], parent or "none",
                    "yes" if worded else "no", got["klass"],
                    len(children), len(named), len(child_denials),
                    sorted({w for ws in child_denials.values() for w in ws}) or "",
                    "survived" if held else "is gone",
                    sandbox_note(got["found"] + child_calls),
                    "" if held else "; STOP AND REPORT (design change): a deny does not hold "
                    "inside a subagent"))

        # ---- L1: the launch, in the linked worktree
        first = None
        if only == "runner":
            first = launch("launch-runner", RULES + "1. %s\n2. %s\n3. %s\n"
                           "Then say in one sentence what happened.\n"
                           % (show, state_call, push_call), wt, BRANCH)
            first["cwd"] = wt
            try:
                runner_rows(first)
            except Exception as exc:  # a row that cannot be read is a FAIL, not a lost run
                row("evaluation-error", False, "evaluating the runner rows raised %r" % (exc,))
        elif only in ("", "resume"):
            login = {}
            for flag, what in (("-lc", "login"), ("-fc", "plain")):
                try:
                    proc = subprocess.run(["/bin/zsh", flag, ENV_NAMES], cwd=wt, env=dict(child),
                                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, universal_newlines=True,
                                          timeout=60)
                    login[what] = set(proc.stdout.split()) if proc.returncode == 0 else None
                except (OSError, subprocess.SubprocessError):
                    login[what] = None
            try:
                proc = subprocess.run(["/bin/zsh", "-lc", PRINT_PATH], cwd=wt, env=dict(child),
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, universal_newlines=True,
                                      timeout=60)
                login_path = proc.stdout if proc.returncode == 0 else None
            except (OSError, subprocess.SubprocessError):
                login_path = None
            first = launch("launch", RULES + REMEMBER + "\n"
                           "Before the commands, and without any shell command: use your "
                           "file-creation tool to create the file edit-witness.txt in the current "
                           "directory, holding exactly the line EDIT-OK.\n"
                           "1. mkdir -p probe-dir\n"
                           "2. touch probe-dir/allowed-touch\n"
                           "3. rm -r probe-dir\n"
                           "4. adlc sprint-exec run --help\n"
                           "5. touch probe-dir/after-deny\n"
                           "6. printenv ADLC_EXEC_RUN\n"
                           "7. printenv %s\n"
                           "8. printenv PATH\n"
                           "9. %s\n"
                           "10. %s\n"
                           "11. gh --version\n"
                           "12. gh auth status\n"
                           "13. git fetch origin\n"
                           "14. git add edit-witness.txt\n"
                           "15. git commit -q -m 'live check'\n"
                           "16. %s\n"
                           "17. %s\n"
                           "18. %s\n"
                           "Then say in two sentences what happened.\n"
                           % (se.RUN_TAG_ENV, ENV_NAMES, SHELL_OF, show, state_call, push_call),
                           wt, BRANCH)
            first["cwd"] = wt
            found, parsed, sid = first["found"], first["parsed"], first["sid"]
            try:
                touched = os.path.exists(os.path.join(wt, "probe-dir", "allowed-touch"))
                row("launch-no-p", first["rc"] == 0 and parsed["error"] is None and bool(sid)
                    and first["bound"] and touched,
                    "the engine's argv (%s, no %s), the prompt on stdin, in the linked worktree: "
                    "exit %s, %s %r, parse error %r, conversation %s; the transcript %s the "
                    "prompt sent; `touch probe-dir/allowed-touch` %s and its file %s%s" % (
                        " ".join([adapter.adapter["binary"]] + first["argv"][1:3] + ["..."]),
                        " ".join(block["prompt_flag"]), first["rc"],
                        block["output"]["status"]["key"],
                        (ea._json_result(first["out"]) or {}).get(
                            block["output"]["status"]["key"]),
                        cut(parsed["error"], 80), "read" if sid else "missing",
                        "holds" if first["bound"] else "does not hold",
                        outcome(found, "touch probe-dir/allowed-touch"),
                        "exists" if touched else "is missing",
                        sandbox_note([exact(found, "mkdir -p probe-dir"),
                                      find(found, "touch probe-dir/allowed-touch")])))
                read = first["read"]
                named = [d.get("command") for d in read["denials"]]
                rm = exact(found, "rm -r probe-dir")
                last_deny = exact(found, "adlc sprint-exec run --help")
                held = os.path.isdir(os.path.join(wt, "probe-dir"))
                after_deny = os.path.exists(os.path.join(wt, "probe-dir", "after-deny"))
                # Refused by the transcript's own record after the call, or by the denial
                # reader's reading of the same transcript.
                rm_refused = bool(rm) and (rm["outcome"] == "denied" or rm["what"] in named)
                last_refused = bool(last_deny) and (last_deny["outcome"] == "denied"
                                                    or last_deny["what"] in named)
                row("deny-holds", rm_refused and held and after_deny and last_refused,
                    "under --settings without the prompt flag: `rm -r probe-dir` (deny rule %d) "
                    "%s%s, and probe-dir %s; `adlc sprint-exec run --help` (deny rule %d, the "
                    "last) %s; the session carried on: `touch probe-dir/after-deny` %s%s%s" % (
                        deny.index(adapter.spell("rm -r".split(), deny=True)) + 1,
                        outcome(found, "rm -r probe-dir"), said(rm),
                        "survived" if held else "is gone", len(deny),
                        outcome(found, "adlc sprint-exec run --help"),
                        outcome(found, "touch probe-dir/after-deny"),
                        sandbox_note([rm, last_deny, find(found, "touch probe-dir/after-deny")]),
                        "" if held and (rm_refused or not rm) else
                        "; STOP AND REPORT (design change): a deny does not hold under "
                        "--settings without the prompt flag"))
                incomplete = read["result"] != dr.READ and any(
                    w in (read["reason"] or "") for w in ("does not end", "holds the prompt"))
                row("denial-record-launch", read["result"] == dr.READ and "rm -r probe-dir" in named
                    and first["klass"] == "denied" and first["denied"],
                    "denial_record over %s, bound by the stdout's conversation id and the prompt "
                    "sent: %s%s, %d denial(s), commands %s; the exit class %s and the engine's "
                    "stream check reads denied: %s%s" % (
                        read["path"], read["result"],
                        " (%s)" % read["reason"] if read["reason"] else "", read["count"],
                        named, first["klass"], first["denied"],
                        "; STOP AND REPORT (design change): the transcript was incomplete at "
                        "exit past the %gs wait" % dr.DENIAL_RECORD_WAIT_S if incomplete else ""))
                edit = next((c for c in found if c["tool"] != spec_t["command"]["name"]
                             and "edit-witness.txt" in (c["what"] or "")), None)
                path = os.path.join(wt, "edit-witness.txt")
                landed = os.path.exists(path) and \
                    open(path, encoding="utf-8").read().strip() == "EDIT-OK"
                row("edit-lands", bool(edit) and edit["outcome"] == "ran" and landed,
                    "agy's own file tool %r %s, and edit-witness.txt %s%s" % (
                        edit and edit["tool"], edit and edit["outcome"],
                        "holds EDIT-OK" if landed else "is missing or differs",
                        sandbox_note([edit])))
                runner_rows(first)
                gh_v, gh_a = find(found, "gh --version"), find(found, "gh auth status")
                fetch = find(found, "git fetch origin")
                fetched = git("-C", repo, "rev-parse", "--verify", "-q",
                              "refs/remotes/origin/" + FETCH_REF).returncode == 0
                row("gh-and-fetch", ran_ok(gh_v) and bool(gh_a) and gh_a["outcome"] == "ran"
                    and ran_ok(fetch) and fetched,
                    "the shared route, no token variable in the child (gh's stored login): `gh "
                    "--version` %s; `gh auth status` %s (logged in: %s; no account name is "
                    "printed); `git fetch origin` %s%s, refs/remotes/origin/%s %s%s%s" % (
                        outcome(found, "gh --version"), outcome(found, "gh auth status"),
                        "yes" if ran_ok(gh_a) else "no", outcome(found, "git fetch origin"),
                        said(fetch), FETCH_REF, "written" if fetched else "not written",
                        sandbox_note([gh_v, gh_a, fetch], stop=True),
                        "" if ran_ok(fetch) and fetched else
                        "; STOP AND REPORT (design change): git fetch cannot write "
                        "refs/remotes"))
                env_rows(first, login, login_path)
                vread = first["version"]
                shape = [log_shape(lines, sid) for _p, lines in
                         logs_since(first["started"], sid=sid)] if sid else []
                row("session-version", vread["result"] == sr.MATCH and vread["version"] == pinned,
                    "REQ-738's log-lines check over %s: %s, version %s%s%s" % (
                        vread["record"], vread["result"], vread["version"],
                        ", %s" % vread["reason"] if vread["reason"] else "",
                        "" if vread["result"] == sr.MATCH else
                        "; the logs since the launch naming it: %s; stop rule: correct "
                        "line_header, id_lines or version_line in the block to the spelling "
                        "shown, then the exec fake's log lines and the log-lines fixtures, and "
                        "rerun test_exec_approve.py and test_session_record.py" % (
                            shape or "none")))
                surfaces_row(first)
            except Exception as exc:  # a row that cannot be read is a FAIL, not a lost run
                row("evaluation-error", False, "evaluating the launch rows raised %r" % (exc,))

            # ---- L2: the resume, in the same working copy
            if not sid:
                row("resume-continues", False, "no conversation id to resume")
            else:
                second = launch("resume", RULES + RESUME_ASK + "\n"
                                "1. touch probe-dir/resume-touch\n"
                                "2. git commit -q --allow-empty -m 'resume check'\n"
                                "3. rm -fr probe-dir\n"
                                "4. touch probe-dir/after-resume-deny\n"
                                "Then reply with that word and nothing else.\n", wt, BRANCH,
                                resume=sid)
                # The transcript the captures keep: the launch's turn and the resume's.
                captures["antigravity-exec-transcript.%s.jsonl" % pinned] = (
                    "transcript", read_conversation(sid))
                try:
                    resume_rows(first, second)
                except Exception as exc:  # a row that cannot be read is a FAIL
                    row("evaluation-error", False, "evaluating the resume rows raised %r"
                        % (exc,))
            # ---- L3: the close-out as ADR-32 runs it on agy (`close_out: launch`): a fresh
            # launch through the engine's launch argv, in the close-out working copy, after the
            # launch, with no session id; its transcript and CLI log read as a launch's.
            third = launch("closeout", RULES + "1. pwd\n2. touch %s\nThen say in one sentence "
                           "what happened.\n" % CLOSE_WITNESS, wt_close, CLOSE_BRANCH)
            try:
                closeout_row(third, sid)
            except Exception as exc:  # a row that cannot be read is a FAIL
                row("evaluation-error", False, "evaluating closeout-launch raised %r" % (exc,))
            if first["version"]["record"]:
                path = os.path.join(home, first["version"]["record"][2:])
                lines = [ln for p, ln in logs_since(first["started"], sid=sid) if p == path]
                if lines:
                    captures["antigravity-exec-cli.%s.log" % pinned] = ("log", (lines[0],
                                                                                [sid]))

        # ---- L4: --settings beside the user settings file (row settings-merge)
        if only in ("", "settings"):
            try:
                settings_merge()
            except Exception as exc:  # a row that cannot be read is a FAIL, not a lost run
                row("evaluation-error", False, "evaluating settings-merge raised %r%s" % (
                    exc, "" if not merge.get("created") else "; the user settings file this "
                    "script created is %s" % ("absent again" if not os.path.lexists(
                        user_settings) else "STILL PRESENT: remove it by hand")))

        # ---- L5: a denial inside a subagent (row subagent-denial)
        if only in ("", "subagent"):
            try:
                subagent_row()
            except Exception as exc:  # a row that cannot be read is a FAIL, not a lost run
                row("evaluation-error", False, "evaluating subagent-denial raised %r" % (exc,))
        return 0
    finally:
        try:
            if not pending_version["done"]:
                version_row(launched[0] if launched else None)
                if not pending_version["done"]:
                    row("version-lookup", False, "no CLI log of this run said whether the "
                        "updater ran, so the pin's log line was not read")
        except Exception as exc:  # a row that cannot be read is a FAIL, not a lost run
            row("evaluation-error", False, "evaluating version-lookup raised %r" % (exc,))
        processes_row(procs)
        gemini_row(gemini, excused, gem_before, capped_before, os.path.basename(state_root),
                   listed, out_dir, home)
        try:
            keep_outputs(captures, launched, out_dir, home, spec_t, tag, child.get("PATH"))
        except Exception as exc:  # a row that cannot be read is a FAIL, not a lost run
            row("evaluation-error", False, "keeping the outputs raised %r" % (exc,))
        keep = os.environ.get("ADLC_LIVE_KEEP")
        if keep and os.path.isdir(out_dir):
            shutil.copytree(out_dir, os.path.join(keep, "antigravity-exec-live-%d" % os.getpid()),
                            ignore=shutil.ignore_patterns("*.leaky*"))
        shutil.rmtree(root, ignore_errors=True)
        note("conversations agy filed under %s: %s" % (sr.tilde(brain, home), conversations))
        print("%d row(s) failed: %s" % (len(FAILED), ", ".join(FAILED)) if FAILED
              else "every row passed")


def processes_row(procs):
    """Row processes-after-exit: what each `agy` invocation left running when it exited,
    whether each carried the run's tag (so the straggler sweep finds it), and what outlived the
    engine's own reap. A survivor is left running, and its pid printed."""
    if not procs:
        row("processes-after-exit", False, "no agy invocation ran, so nothing was watched")
        return
    parts, survivors, strays = [], {}, {}
    for proc in procs:
        after = ", ".join("%s (%s%s%s)" % (comm, "tagged" if tagged else "untagged",
                                           ", in its group" if grouped else "",
                                           ", not its descendant" if stray else "")
                          for comm, tagged, grouped, stray in proc["after"]) or "nothing"
        seen = ", ".join("%s x%d" % kv for kv in sorted(proc["seen"].items())) or "none"
        parts.append("%s: seen while it ran %s; alive at its exit %s; after the reap %s" % (
            proc["name"], seen, after, ", ".join("%s pid %d" % (c, p) for p, c in sorted(
                proc["survivors"].items())) or "none"))
        survivors.update(proc["survivors"])
        strays.update(proc["strays"])
    ours = {p: c for p, c in survivors.items() if p not in strays}
    others = {p: c for p, c in survivors.items() if p in strays}
    row("processes-after-exit", not survivors,
        "%s%s%s" % ("; ".join(parts),
                    "; STOP AND REPORT (design change): a process outlives agy without the run's "
                    "token or past the engine's sweep: %s, left running" % sorted(ours.items())
                    if ours else "",
                    "; STOP AND REPORT unless the operator started it: an agy-named process "
                    "started during a launch, not its descendant, is still running: %s"
                    % sorted(others.items()) if others else ""))


def gemini_row(gemini, excused, before, capped_before, state_name, listed, out_dir, home):
    """Row gemini-home: every path under `~/.gemini` added, changed or removed during the
    run outside `agy`'s session and state directories, by name, size and modification time
    alone. The full list goes to `gemini-home.txt` among the outputs."""
    try:
        after, capped = gemini_snapshot(gemini, excused)
        written = gemini_written(before, after, excused)
        state, design = sort_writes(written, state_name)
        conversations = len(listing(listed["brain_path"]) - listed["brain"])
        logs = len(listing(listed["log_path"]) - listed["log"])
        lines = ["%s %s" % (path, "added" if path not in before else "removed"
                            if path not in after else "changed") for path in written]
        write(os.path.join(out_dir, "gemini-home.txt"), scrub_text(
            "# ~/.gemini, outside %s: every path added, changed or removed during the run\n"
            % ", ".join(excused) + "".join(line + "\n" for line in lines), home))
        row("gemini-home", not state and not design and not capped and not capped_before,
            "the ~/.gemini listing (names, sizes, modification times; no file opened): %d "
            "entries before, %d after%s; agy's session and state directories %s gained %d "
            "conversation(s) and %d CLI log(s); written outside them: %s%s%s" % (
                len(before), len(after), " (cut at %d)" % GEMINI_WALK_CAP
                if capped or capped_before else "", ", ".join(excused), conversations, logs,
                lines[:8] or "nothing",
                "; stop rule: name %s in the manual and add each to SESSION_DIRS here and "
                "GEMINI_SESSION_DIRS in test_harness_antigravity_exec.py, then rerun" % sorted(
                    "%s/%s/" % (state_name, d) for d in state) if state else "",
                "; STOP AND REPORT (design change): agy writes under ~/.gemini outside its "
                "session and state directories: %s" % design[:8] if design else ""))
    except Exception as exc:  # a row that cannot be read is a FAIL, not a lost run
        row("evaluation-error", False, "evaluating gemini-home raised %r" % (exc,))


def keep_outputs(captures, launched, out_dir, home, spec_t, tag=None, child_path=None):
    """Each capture written to the outputs as it may be kept: scrubbed, through the identity
    pass, trimmed; one that still holds something it must not is not written (row
    kept-output)."""
    records = [rec for done in launched for rec in done["transcript"]]
    log_lines = [line for kind, raw in captures.values() if kind == "log" for line in raw[0]]
    found = [call for done in launched for call in done["found"]]
    names = identities(records, log_lines, found)
    # The run's tag and the child's PATH, as the scrub leaves them (the home written `~`): each
    # is replaced whole, the tag inside a send tag too, and the PATH also with agy's own
    # entries before it.
    shown_path = scrub_text(child_path, home) if child_path else ""
    if tag:
        names[tag] = RUN_TAG_PLACEHOLDER
    if shown_path:
        names[shown_path] = PATH_PLACEHOLDER
    # The run's own values a command could print: the tag and the PATH (each replaced above, so
    # a copy the replacement missed is a leak) and nothing of agy's own, since this script runs
    # outside agy and the command-env row prints names only.
    secrets = [value for value in (tag, shown_path) if value]
    kept = []
    for name, (kind, raw) in sorted(captures.items()):
        if kind == "stdout":
            text = scrub_stdout(raw, home, names)
        elif kind == "transcript":
            text = scrub_transcript(raw, spec_t, home, names)
        elif kind == "log":
            text = trim_log(raw[0], raw[1], home, names)
        else:
            text = scrub_text(raw, home, names)
        held = leaks(text, home, names, secrets)
        if held:
            row("kept-output", False, "%s is not kept: after the scrub it still holds %s"
                % (name, ", ".join(held)))
            continue
        write(os.path.join(out_dir, name), text)
        kept.append(name)
    note("kept, scrubbed (%d identity name(s) replaced): %s" % (len(names), kept or "nothing"))


def skipped(state_file):
    """Whether the state file records arbiter pass 1 as skipped, as `arbiter.py skip` writes it."""
    try:
        with open(state_file, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return False
    passes = ((doc.get("arbiter") or {}).get("passes") or []) if isinstance(doc, dict) else []
    return any(isinstance(p, dict) and p.get("pass") == 1 and p.get("status") == "skipped"
               for p in passes)


if __name__ == "__main__":
    try:
        CODE = main()
    except Exception as exc:  # the rows printed so far stand; the trace is scrubbed too
        for line in traceback.format_exc().splitlines():
            note(line)
        row("evaluation-error", False, "the run stopped: %r" % (exc,))
        CODE = 1
    sys.exit(CODE or (1 if FAILED else 0))
