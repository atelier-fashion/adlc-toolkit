#!/usr/bin/env python3
"""sprint_exec — the `/sprint` exec engine: an orchestrator that is a program (REQ-659).

Per REQ it prepares a working copy, builds the prompt, launches one headless harness with
that prompt on stdin, and reads what comes back as data. The model stops at the merge
gate. Every one-way move (merge, deploy, the close-out merge, cleanup) is performed here,
after an operator's recorded approval. See
`.adlc/specs/REQ-659-sprint-exec-engine/architecture.md`.

``run`` and ``resume`` are the long-lived supervisor, whose stdout is the dashboard and
the only place a token is printed. ``status``, ``approve``, ``reject``, ``answer`` and
``abort`` are clients, callable from a plain shell.

Standard library only (LESSON-395).
"""

import argparse
import calendar
import errno
import getpass
import hashlib
import json
import os
import re
import select
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import denial_record as dr  # noqa: E402
import exec_adapter as ea  # noqa: E402
import exec_gates as eg  # noqa: E402
import exec_ledger as el  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_safety as es  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import exec_trust as et  # noqa: E402
import exec_verify as ev  # noqa: E402
import fence_run as fr  # noqa: E402
import harness_adapter as ha  # noqa: E402
import launch_record as lr  # noqa: E402
import sandbox_roots as sr  # noqa: E402
import session_record as srec  # noqa: E402
import usage_record as ur  # noqa: E402
import toolkit_root  # noqa: E402

MAX_CONCURRENT = 5
#: The exits a run adds when its commit cannot run inside the harness's sandbox (REQ-726 BR-3,
#: ADR-4): `git add` and `git commit`, each a write beyond the sandbox's writable area. Data in
#: the run's render, never a branch on a harness.
FALLBACK_EXITS = tuple({"command": list(c), "reason": "write-outside"}
                       for c in ev.COMMIT_COMMANDS)
#: The hooks a `git commit` runs (REQ-726 OQ-9): one that is there and executable may write or
#: reach what the sandbox does not give, so the commit stays an exit. Besides the four commit
#: hooks, a commit runs `reference-transaction` as it moves the ref, `post-index-change` as it
#: writes the index, `pre-auto-gc` before its automatic gc, and `post-rewrite` on `--amend`
#: (REQ-726 Phase 5).
COMMIT_HOOKS = ("pre-commit", "prepare-commit-msg", "commit-msg", "post-commit",
                "reference-transaction", "post-index-change", "pre-auto-gc", "post-rewrite")
#: Why a run keeps the commit commands as exits (REQ-726 ADR-1 "Where it cannot be set up").
NO_DECLARATION = "no-declaration"
REF_NOT_LOOSE = "branch-ref-not-loose"
SIGNED = "commit-gpgsign"
HOOKED = "commit-hook"
FILTERED = "commit-filter"
#: The one pre-flight line of a run that falls back: the REQ, the reason, what was found.
SANDBOX_COMMIT_LINE = ("NOTE: %s: git add and git commit stay exits for this run (%s: %s), so "
                       "its commits run outside the harness's sandbox, and whether one lands "
                       "depends on how the session composes its line (REQ-726 BR-3)")
#: How long one read of the working copy's own git config may take.
SESSION_GIT_TIMEOUT = 30
#: The run directory's record of each object store as a launch started (REQ-726 Phase 5).
OBJECT_STORE = "object-store.json"
#: The run directory's record of each working copy's launch-record entry as its first launch
#: wrote it, which every later launch writes again (REQ-726 BR-16, Phase 5).
LAUNCH_BASELINE = "launch-baseline.json"
#: The one line a relaunch or resume says when a key the kept first-launch entry holds reads
#: otherwise now (REQ-726 BR-16, Phase 5): the REQ, then the keys.
LAUNCH_BASELINE_NOTE = (
    "NOTE: %s: %s changed after this run's first launch recorded the repository and remote "
    "config, and every later launch holds its fences to that first record (REQ-726 BR-16), so "
    "each fence is refused naming it. A change made outside the session after the first "
    "launch (`gh auth setup-git` writes a credential helper, say) is not taken into a run "
    "that has started: start the run over to take it")


def _forge_repo(origin):
    """``owner/name`` of the primary repo's origin, for the prompt, or None when it has no
    owner (a bare path with one component)."""
    origin = origin or {}
    if origin.get("owner") and origin.get("name"):
        return "%s/%s" % (origin["owner"], origin["name"])
    return None


def _commit_mode(run):
    """The sandbox commit mode recorded for ``run``'s latest launch decision (``roots`` or
    ``exits``, REQ-726 ADR-1), or None on a harness that records none."""
    return (run.exec.get("sandboxCommit") or {}).get("mode")


MOCK_HOST = "mock.forge"
TERMINAL = ("merged", "rejected", "failed")
#: Keys the primary-path copy keeps over a working copy's (REQ-647, REQ-648). REQ-722's
#: ``crossFamilyReview`` is written there at the event by ``run_outcome.py
#: record-cross-family``, REQ-723's ``arbiter`` by ``arbiter.py`` at each verdict
#: (BR-11), REQ-740's ``specAttack`` by ``spec_attack.py`` at each Phase-1 stage, and
#: REQ-741's ``innovate`` by ``innovate.py`` at each step of a bake-off (ADR-2), so all four
#: are among them: a close-out never carries a working copy's ``innovate`` over the primary's.
PRIMARY_OWNED = ("lessons", "harness", "validateAttempts", "verify", "lessonsWritten",
                 "crossFamilyReview", "arbiter", "specAttack", "innovate")
#: Keys a close-out's carried state file never sets in the primary path's: the engine writes
#: them (REQ-662 ADR-7).
CLOSE_OUT_ENGINE_OWNED = ("status", "exec", "approval")
#: The :data:`PRIMARY_OWNED` keys the primary path's copy keeps over a close-out's carried one:
#: all but ``lessonsWritten``, which the close-out itself produces, so its copy's value is
#: taken (REQ-648, REQ-662 ADR-7).
CLOSE_OUT_KEEPS = tuple(key for key in PRIMARY_OWNED if key != "lessonsWritten")
STATES = ("running", "awaiting_approval", "approved", "merging", "merged", "blocked", "failed",
          "rejected", "stalled")
PROTOCOL = "Rule B protocol violation"
#: The dashboard note for a run that ended on the session's own account after the harness
#: refused it a command (BUG-290): the launch it happened in, then what the harness recorded.
REFUSED_LINE = ("launch %d: the harness refused a command, and a refused line runs none of its "
                "commands, so the session's account may follow from the refusal: %s")
#: The most characters of the refused commands a denied run's blocker and note quote, joined
#: (REQ-662 ADR-16): room for a few whole command lines, and the blocker stays one row's worth.
#: A longer list is cut to it and ends with ``…``.
REFUSED_COMMANDS_MAX = 600
#: Git's own line when it cannot create its index lock (BUG-291), as launch 11's stream held it
#: for a `git add` chained after a command with no allow. Matched in the launch's own log.
SANDBOXED_GIT = re.compile(r"Unable to create '[^'\n]{1,400}index\.lock': Operation not permitted")
#: The dashboard note for a run that ended on the session's own account in a launch whose log
#: holds that line, on a harness that runs an unmatched command in a sandbox (BUG-291).
SANDBOXED_GIT_LINE = ("launch %d: the session's log holds Git's `%s`. A `git add` or a `git "
                      "commit` chained after a command with no allow runs in the harness's "
                      "sandbox, where Git cannot write its index, so the session's account may "
                      "follow from the chaining and not from a real blocker: an `answer` naming "
                      "the two commands, each on a line of its own, is usually enough")
#: The blocker and the dashboard note for a launch whose harness ended the turn on an error and
#: no terminal claim (BUG-305): the launch, then the harness's own message. The blocker leads
#: with the message, because the row shows a blocker cut at 300 characters.
HARNESS_ENDED = "launch %d: the harness ended the turn with an error: %s"
HARNESS_ENDED_LINE = ("launch %d: the harness ended the turn itself (exit %s, class %s, is_error "
                      "true) and the session claimed no terminal state, so any blocker above "
                      "this launch's may be an earlier launch's. The harness said: %s. If that "
                      "names the login, the plan or a usage limit, put it right, then answer "
                      "again: the reply the launch carried reached no session")
#: The most line events one launch adds to the run record (REQ-726 ADR-7), so a session that
#: loops on a refused line or a chained fence call cannot grow ``run.json`` without bound.
LINE_EVENTS_MAX = 50
#: The fence runner's line for a call it found inside the harness's sandbox
#: (``fence_run_sandboxed: <id>: …``, REQ-726 BR-15), at the start of a line of a command
#: item's own output. The id has ``fence_run._ID_RE``'s shape: the runner checks it before it
#: prints this line, so text with any other shape there is not the runner's.
CONTAINED = re.compile(r"^fence_run_sandboxed: "
                       r"([A-Za-z0-9_./-]{1,300}#[0-9]{1,4}:[0-9a-f]{8}): ", re.M)
#: A command item's call of the runner for one fence id, the id quoted or bare, as a session
#: writes it (``fence-run run '<id>'``): the id ends where its shape does.
RUNNER_CALL = re.compile(r"fence-run['\"]?\s+run\s+['\"]?"
                         r"([A-Za-z0-9_./-]{1,300}#[0-9]{1,4}:[0-9a-f]{8})(?![A-Za-z0-9_./#:-])")
#: The kind of a line event for Git's index-lock line in a command item, in a launch that had
#: the sandbox commit roots: the arrangement did not hold (REQ-726 BR-21).
SANDBOX_COMMIT_FAILED = "sandbox-commit-failed"
#: The statuses under which a run's launched harness is alive: only then is its ``exec.pid`` a
#: live exec pid (REQ-662 BR-18).
HARNESS_LIVE = ("running", "stalled")
#: The statuses of a run with no harness at work for it: a trust grant it still records
#: outlived the harness, and the sweep revokes it (REQ-662 BR-5).
SWEPT = TERMINAL + ("blocked",)
#: What an `abort` carries into the primary path's state (`Orchestrator._aborted`): the
#: working copy's state, as after the kill of a harness that was writing it, or only what the
#: engine owns, as `reject` does, for a blocked run whose session has long exited (REQ-719 BR-2).
CARRY_WORKING_COPY = "working-copy"
CARRY_ENGINE_OWNED = "engine-owned"
#: The ``innovate.status`` values that hold a REQ for its bake-off (REQ-741 BR-3, ADR-7): the
#: engine refuses to launch it under either, whatever its status and however old its phase.
#: ``tools/delegate/innovate.py``'s ``MARK_STATUSES`` and the workflow engine's
#: ``INNOVATE_MARKS`` are the same set; ``test_innovate_mark_parity.py`` holds the three equal.
INNOVATE_MARKS = ("in-progress", "stopped")


class Refused(Exception):
    """An operator-facing refusal: the message says why, nothing happened."""


class StoreChanged(Refused):
    """The object store changed after the engine last read it and before a launch (REQ-726
    Phase 5): a Rule B violation, recorded as the exit check's is; nothing was launched."""


def _commands(items):
    """``DenyUnsupported`` entries as the operator reads them: each command, quoted."""
    return ", ".join("`%s`" % item.command for item in items)


#: Held while the engine changes a file the common gitdir checksum covers and carries every
#: box past it (``Orchestrator._gitdir_write``), and while any box checks that checksum, so no
#: check, in the supervisor or the merge worker, reads the change before its box is carried.
GITDIR_LOCK = threading.RLock()


class Toolbox(es.Toolbox):
    """REQ-659's Toolbox, whose common gitdir check waits on :data:`GITDIR_LOCK` (REQ-662
    BR-17: the engine itself writes a working copy's ``config.worktree``)."""

    def check_gitdir(self, repo):
        with GITDIR_LOCK:
            return es.Toolbox.check_gitdir(self, repo)


class Run(object):
    """One REQ's run directory and its orchestrator-owned record."""

    def __init__(self, path, doc):
        self.path = path
        self.doc = doc
        # Called as ``on_status(run, before, after)`` when the status changes: the orchestrator
        # that holds this run binds it (:class:`Runs`). Loading a run sets no status, so a
        # client that loads one mints and prints nothing (REQ-720 BR-1).
        self.on_status = None

    @classmethod
    def load(cls, path):
        doc = el.read_json(os.path.join(path, el.RUN_RECORD))
        if not isinstance(doc, dict):
            raise Refused("run record unreadable in %s" % path)
        return cls(path, doc)

    def save(self):
        el.atomic_json(os.path.join(self.path, el.RUN_RECORD), self.doc)

    def file(self, name):
        return os.path.join(self.path, name)

    def last_message(self, log_name):
        """The file the harness writes its last message to on the launch whose stdout is
        ``log_name``: the ``{last_message}`` placeholder. It is in this run directory, which is
        mode 0700, and never in a working copy the model writes (REQ-662 ADR-6)."""
        stem = log_name[:-len(".json")] if log_name.endswith(".json") else log_name
        return self.file(stem + ".last-message.txt")

    def ledger(self):
        return el.Ledger(self.path, self.doc)

    @property
    def req(self):
        return self.doc["req"]

    @property
    def status(self):
        return self.doc["status"]

    @status.setter
    def status(self, value):
        before = self.doc.get("status")
        self.doc["status"] = value
        if value != before and self.on_status is not None:
            self.on_status(self, before, value)

    @property
    def exec(self):
        return self.doc["exec"]

    @property
    def primary_repo(self):
        return next(k for k, v in self.doc["repos"].items() if v.get("primary"))

    @property
    def primary_path(self):
        return self.doc["primary"]

    @property
    def wc(self):
        return self.doc["repos"][self.primary_repo]["workingCopy"]

    def wc_state_path(self):
        return os.path.join(self.wc, self.doc["specDir"], "pipeline-state.json")

    def primary_state_path(self):
        return os.path.join(self.primary_path, self.doc["specDir"], "pipeline-state.json")

    def read_wc_state(self):
        """The working copy's state, the model's: one over ``STATE_FILE_MAX_BYTES``, nested too
        deep to parse, or not one JSON object reads as none."""
        doc = el.read_json(self.wc_state_path(), {}, max_bytes=el.STATE_FILE_MAX_BYTES)
        return doc if isinstance(doc, dict) else {}

    def read_primary_state(self):
        doc = el.read_json(self.primary_state_path(), {})
        return doc if isinstance(doc, dict) else {}

    def write_primary_state(self, doc):
        path = self.primary_state_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        el.atomic_json(path, doc)

    def public_exec(self):
        """``exec`` as state shows it: file names, never the run directory (BR-9)."""
        return dict(self.exec)

    def violation(self, message):
        """Appended, never in ``run.json``: a client outside the supervisor records one too."""
        record = {"at": el.now(), "rule": "B", "evidence": message}
        with open(self.file("violations.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")


def violations_of(run):
    """Every violation recorded on this run, by the supervisor or a client."""
    seen = []
    path = run.file("violations.jsonl")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    seen.append(json.loads(line)["evidence"])
                except (ValueError, KeyError):
                    continue
    return seen


def pid_alive(pid):
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError):
        return False
    return True


PS = shutil.which("ps", path="/bin:/usr/bin") or "ps"
#: The straggler sweep's ``ps`` options: every process, with its environment, at full width,
#: in BSD letters with no dash, which procps-ng (Linux) and macOS both read. ``eww -axo``
#: is macOS-only: procps-ng refuses it ("must set personality to get -x option") (BUG-340).
PS_ARGS = ("axeww", "-o", "pid=,command=")

#: Beside ``ADLC_EXEC_RUN`` in every child's environment: a digest of the run directory, so the
#: straggler sweep is one run's own. A digest, because the directory's path is kept from the
#: model (REQ-659 AC-33). It also names the run's launch record, so the name and its pattern
#: are ``launch_record``'s, which the runner reads too (REQ-726 ADR-6).
RUN_TAG_ENV = lr.TAG_ENV


def run_tag(run_dir):
    """The run's tag: 32 lowercase hex digits (``launch_record.TAG_RE``)."""
    return hashlib.sha256(os.path.realpath(run_dir).encode("utf-8")).hexdigest()[:32]


#: The environment ``ps`` reads a start time in: fixed, so the supervisor that records one and a
#: client in another time zone or locale (a model's process among them) print the same text.
PS_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"}


def process_start(pid):
    """When ``pid`` started, as ``ps -o lstart=`` prints it under :data:`PS_ENV`, or None when
    ``ps`` cannot say. Recorded beside each harness pid the engine spawns, so a pid the OS later
    gives another process is not read as that harness (REQ-662 BR-18)."""
    try:
        res = subprocess.run([PS, "-o", "lstart=", "-p", str(int(pid))],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, env=PS_ENV)
    except (OSError, TypeError, ValueError):
        return None
    text = " ".join(res.stdout.split())
    return text if res.returncode == 0 and text else None


def same_process(pid, started):
    """Whether the recorded pid ``pid`` is still the process the engine recorded: alive, and,
    when the record holds its start time ``started`` (``pidStart``, ``closeOutPidStart``), a
    process that started then. A record with no start time, an older engine's, reads alive
    alone, and so does a start time ``ps`` cannot read now: a pid that cannot be told apart
    from the recorded process counts as it. A pid the OS has given another process since is
    not it (REQ-662 BR-18)."""
    if not pid_alive(pid):
        return False
    if not started:
        return True
    now = process_start(pid)
    return now is None or now == started


def parent_of(pid):
    """``pid``'s parent, 0 for a process with none, or None when ``ps`` cannot say."""
    try:
        res = subprocess.run([PS, "-o", "ppid=", "-p", str(pid)], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True)
    except OSError:
        return None
    text = res.stdout.strip()
    return int(text) if res.returncode == 0 and text.isdigit() else None


def ancestry(pid):
    """``(chain, complete)``: ``pid`` and each ancestor of it below pid 1, and whether the walk
    reached the top (pid 1, or a parent of 0). ``complete`` is False when ``ps`` could not read
    a parent on the way (it failed, or printed nothing) or the chain is deeper than 64: the
    chain holds what was read, and what is above it is unknown (REQ-662 BR-18)."""
    chain = []
    while pid and pid > 1:
        if len(chain) >= 64:
            return chain, False
        chain.append(pid)
        pid = parent_of(pid)
        if pid is None:
            return chain, False
    return chain, True


def live_harness_pids(doc):
    """The harness pids a run record holds that are a live exec process now (REQ-662 BR-18):
    ``exec.pid`` while the run's status says its harness is alive (:data:`HARNESS_LIVE`),
    ``exec.closeOutPid`` while its close-out is in progress (``exec.closeOutLive``; on a record
    without the key, an older engine's, while the run is ``merging``), and either only while
    a process holds it that started when the engine's did (``pidStart``,
    ``closeOutPidStart``, :func:`same_process`). A record with no start time falls back to the
    status alone, and so does a start time ``ps`` cannot read now: a pid that cannot be told
    apart from the harness's counts as the harness's."""
    record = doc.get("exec") if isinstance(doc.get("exec"), dict) else {}
    keys = []
    if doc.get("status") in HARNESS_LIVE:
        keys.append(("pid", "pidStart"))
    closing = record.get("closeOutLive") if "closeOutLive" in record \
        else doc.get("status") == "merging"
    if closing is True:
        keys.append(("closeOutPid", "closeOutPidStart"))
    return [int(record[key]) for key, start_key in keys
            if same_process(record.get(key), record.get(start_key))]


def recorded_harness_pids(doc):
    """The harness pids a run record holds that are still the processes it recorded
    (:func:`same_process`), whatever the run's status: ``exec.pid`` and ``exec.closeOutPid``.
    What ``approve``'s still-alive check and the caller guard read; ``abort`` asks
    :func:`same_process` of each before it signals one (REQ-662 BR-18)."""
    record = doc.get("exec") if isinstance(doc.get("exec"), dict) else {}
    return [int(record[key]) for key, start_key in (("pid", "pidStart"),
                                                     ("closeOutPid", "closeOutPidStart"))
            if same_process(record.get(key), record.get(start_key))]


#: The longest path an ``AF_UNIX`` address holds, its terminating NUL included: ``sun_path`` is
#: 108 bytes on Linux and 104 on macOS and the BSDs (the smaller where the platform is unknown).
SUN_PATH_MAX = 108 if sys.platform.startswith("linux") else 104
#: Held around every change of this process's working directory: binding the supervisor's
#: socket by its short relative name, and a connect to one whose absolute path is longer than
#: :data:`SUN_PATH_MAX`, so two threads never interleave a change and its restore.
CWD_LOCK = threading.Lock()


def unix_connect(sup, timeout):
    """A socket connected to the supervisor socket ``s`` in the directory ``sup``: by its
    absolute path when that fits in ``sun_path`` (:data:`SUN_PATH_MAX`), which leaves this
    process's working directory alone; else by the relative name from ``sup``, the working
    directory changed under :data:`CWD_LOCK` and changed back. Raises ``OSError``."""
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        conn.settimeout(timeout)
        path = os.path.join(sup, "s")
        if len(os.fsencode(path)) < SUN_PATH_MAX:
            conn.connect(path)
        else:
            with CWD_LOCK:
                try:
                    here = os.getcwd()
                except OSError as exc:
                    # This process's directory, not the socket: no errno that reads as gone.
                    raise OSError(None, "the working directory is gone: %s" % exc)
                os.chdir(sup)
                try:
                    conn.connect("s")
                finally:
                    os.chdir(here)
    except BaseException:
        conn.close()
        raise
    return conn


#: The connect errors that say no supervisor listens: a socket nothing has open (refused) and
#: no socket at all. Any other (a full backlog, a timeout) cannot tell.
_SUPERVISOR_GONE = (errno.ECONNREFUSED, errno.ENOENT)


def supervisor_live(run):
    """Whether a supervisor listens on the run's socket, by a connect with nothing sent, so a
    busy supervisor is not waited on: True when it is accepted; False with no supervisor
    directory, or when the connect is refused or finds no socket; None, cannot tell, when it
    fails any other way (a full backlog, a timeout, a permission error). On macOS a full
    listen backlog is refused too, so there it reads as False."""
    sup = run.doc.get("supervisorDir")
    if not sup or not os.path.isdir(sup):
        return False
    try:
        conn = unix_connect(sup, 2)
    except OSError as exc:
        return False if exc.errno in _SUPERVISOR_GONE else None
    conn.close()
    return True


#: Every block an engine trust grant appends (``exec_trust.trust_block``): taken out of a user
#: config before it is compared with itself, so runs that share the file do not read each
#: other's grants as a change (REQ-662 BR-5).
_ENGINE_BLOCK_RE = re.compile(r"\n" + re.escape(et.BLOCK_COMMENT)
                              + r'\[projects\."[^"\n]*"\]\ntrust_level = "trusted"\n\n')


#: A watched trust key's snapshot when its file does not read (REQ-662 ADR-15): logged, never
#: read as empty.
UNREADABLE = "unreadable"


def _watched_entries(doc, key):
    """The trust entries at the dotted ``key`` of a parsed ``json-comments`` config, sorted, each
    as text: a list's items, an object's keys, any other value once; none when the key is
    absent."""
    node = doc
    for part in key.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    if node is None:
        return []
    items = list(node) if isinstance(node, (list, dict)) else [node]
    return sorted(item if isinstance(item, str) else json.dumps(item, sort_keys=True)
                  for item in items)


def trust_snapshot(path, fmt=None, key=None):
    """``(sha256, project paths)`` of the user config at ``path`` with every engine grant's block
    taken out, an absent file reading as empty; None when it cannot be read.

    Under ``fmt`` ``json-comments`` (``exec.trust_watch``, REQ-662 ADR-15) only the trust key
    ``key`` is compared, never the file, which the harness rewrites for other reasons: the
    snapshot is ``(sha256 of the entries, the entries)``, the sorted entries at ``key`` once
    whole-line ``//`` comments are dropped, and ``(UNREADABLE, [])`` when what is left is not
    one JSON object."""
    try:
        with open(path, "rb") as fh:
            text = fh.read().decode("utf-8", errors="replace")
    except FileNotFoundError:
        text = None if fmt == et.JSON_COMMENTS else ""
    except OSError:
        return None
    if fmt == et.JSON_COMMENTS:
        try:
            entries = _watched_entries(et.read_json_comments(text), key) \
                if text is not None else []
        except et.JsonCommentsError:
            return (UNREADABLE, [])
        return (hashlib.sha256(json.dumps(entries).encode("utf-8")).hexdigest(), entries)
    text = _ENGINE_BLOCK_RE.sub("", text)
    return (hashlib.sha256(text.encode("utf-8")).hexdigest(),
            et.project_tables(text))


def launcher_avoid(doc, toolkit):
    """What the temp directory a run's fence-runner launcher goes under must neither be, hold
    nor sit inside (``exec_adapter.temp_dir``'s ``avoid``), as ``(name, path)`` pairs: the
    run's primary repository, each repository's path and working copy (one not made yet is
    compared by its nearest existing ancestor), the close-out's working copy once the record
    holds one, and the ToolkitRoot the engine runs from. A session may write anywhere under
    that directory (copilot-exec-manual.md fact 3), so a write there would reach a repository
    or the runner."""
    pairs = [("the primary repository", doc.get("primary"))]
    for rid, spec in sorted((doc.get("repos") or {}).items()):
        spec = spec if isinstance(spec, dict) else {}
        pairs.append(("repository %s" % rid, spec.get("path")))
        pairs.append(("the working copy of %s" % rid, spec.get("workingCopy")))
    pairs.append(("the close-out working copy", doc.get("closeOutWorkingCopy")))
    pairs.append(("the toolkit root", toolkit))
    return [(name, path) for name, path in pairs if path]


def login_token_refusal(adapter, token, var):
    """Why the scoped child token held in ``var`` cannot be the harness's own login, or None.

    On an adapter declaring ``exec.child_token_login`` the child's ``GH_TOKEN`` is the harness's
    login too (REQ-662 ADR-21: Copilot reads it ahead of its stored login), and a token that
    starts with one of its ``refused_prefixes`` fails every launch at authentication. The
    pre-flight refuses such a token, naming the variable, the kind of token (``refused``) and
    what the harness takes instead (``accepted``). Never the token: only the declared prefix
    is named."""
    spec = adapter.block.get("child_token_login")
    if not isinstance(spec, dict) or not isinstance(token, str):
        return None
    prefixes = [p for p in spec.get("refused_prefixes") or [] if isinstance(p, str) and p]
    hit = next((p for p in prefixes if token.startswith(p)), None)
    if hit is None:
        return None
    return ("harness %s takes the scoped child token as its own login, and %s holds %s (%s…), "
            "which %s rejects at authentication: set %s to %s, or pass --shared-credentials "
            "(REQ-662 ADR-21)"
            % (adapter.name, var, spec.get("refused") or "a token of a kind it rejects", hit,
               adapter.name, var, spec.get("accepted") or "a token it accepts"))


#: Why a user config's reading is :data:`UNREADABLE`, as the trust check's note says it.
UNPLACED_WHY = "this run's environment cannot place it"
OPEN_FAILED_WHY = "it could not be opened"
JSON_UNREAD_WHY = "it did not read as JSON once its `//` comment lines were dropped"


def _declared_user_config(data):
    """The user config the loaded adapter ``data`` names, as declared (``paths.config.user``,
    else ``exec.trust_watch``'s ``path``), or None when it names none."""
    user = ((data.get("paths") or {}).get("config") or {}).get("user")
    if isinstance(user, str) and user:
        return user
    watch = et.trust_watch(data)
    path = watch.get("path") if watch else None
    return path if isinstance(path, str) and path else None


def _trust_reading(path, fmt=None, key=None, unplaced=None):
    """``(sha256, entries, None)``: :func:`trust_snapshot` of the user config at ``path``; or
    ``(UNREADABLE, [], why)`` when it could not be read: no ``path`` (the run's environment
    could not place it, ``unplaced`` saying why), a file that cannot be opened, or a watched
    file that does not parse (REQ-662 BR-5, ADR-15)."""
    if path is None:
        return UNREADABLE, [], unplaced or UNPLACED_WHY
    snap = trust_snapshot(path, fmt, key)
    if snap is None:
        return UNREADABLE, [], OPEN_FAILED_WHY
    if snap[0] == UNREADABLE:
        return UNREADABLE, [], JSON_UNREAD_WHY
    return snap[0], snap[1], None


class SweepUnavailable(RuntimeError):
    """``ps`` could not list processes, so whether a run left any is unknown (BUG-340)."""


def stragglers(req, tag=None):
    """Live processes still carrying ``ADLC_EXEC_RUN=<req>`` in their environment and, when
    ``tag`` is given, ``ADLC_EXEC_RUN_TAG=<tag>`` beside it.

    The REQ id alone is not unique on a machine: two projects number their requirements
    alike, and two orchestrators may run the same id at once. A run's tag is, so the sweep
    that ends a run names both and never reaches another run's processes.

    Raises :class:`SweepUnavailable` when ``ps`` cannot list processes: an empty list would
    say none are left when none were looked for (BUG-340)."""
    try:
        res = subprocess.run([PS] + list(PS_ARGS), stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True, errors="replace")
    except OSError as exc:
        raise SweepUnavailable("%s could not run: %s" % (PS, exc))
    if res.returncode != 0:
        why = (res.stderr.strip().splitlines() or ["no message"])[0]
        raise SweepUnavailable("%s exited %d: %s" % (PS, res.returncode, _one_line(why)))
    needles = ["ADLC_EXEC_RUN=%s" % req]
    if tag:
        needles.append("%s=%s" % (RUN_TAG_ENV, tag))
    out = []
    for line in res.stdout.splitlines():
        head = line.strip().split(None, 1)
        if len(head) == 2 and head[0].isdigit() and int(head[0]) != os.getpid():
            if all(re.search(r"(^|\s)%s(\s|$)" % re.escape(n), head[1]) for n in needles):
                out.append(int(head[0]))
    return out


def peer_pid(conn):
    """The connecting process's pid from the kernel, or None."""
    try:
        if sys.platform == "darwin":
            return struct.unpack("i", conn.getsockopt(0, 2, 4))[0]        # LOCAL_PEERPID
        return struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                                   12))[0]
    except (OSError, AttributeError, struct.error):
        return None


#: The dispatched ops that start a harness: approve's close-out resume and answer's relaunch.
#: Like `run` and `resume`, each is refused from inside a run by the caller's ancestry as well
#: as by ``ADLC_EXEC_RUN`` (REQ-662 BR-18).
LAUNCH_OPS = ("approve", "answer")
#: The dispatched ops the nested-launch guard refuses from inside a run: those that start a
#: harness, and `reissue`, which mints the answer token `answer` spends, so it has the guards of
#: the verb that spends it (REQ-720 BR-11, BR-13; LESSON-781).
NESTED_GUARDED = LAUNCH_OPS + ("reissue",)


def _answer_digest(token, req):
    """The digest an answer token is held and checked as, bound to its REQ, so one run's token
    never answers another (REQ-720 BR-2, BR-3)."""
    return el.token_digest(token, "answer:" + req)


class Batch(object):
    """What the pre-flight established, once, for every REQ of a launch."""

    def __init__(self):
        self.adapter = None
        self.binary = None
        self.config = None
        self.provider = None
        self.host = None
        self.origin = None
        self.repos = {}
        self.order = []
        self.flags = []
        self.shared = False
        self.allow_unprotected = False
        self.protection = "unknown"
        self.child_token = None
        # The adapter's BR-11 verdict at pre-flight (``exec_verify.Verdict``), and whether this
        # invocation received --allow-unverified (REQ-662 ADR-2).
        self.verdict = None
        self.allow_unverified = False
        # The exec-scope render the pre-flight judged (REQ-662 ADR-3): the REQ-664 result file
        # it read from ToolkitRoot, the files' text (``harness_render.ExecFiles``; None when
        # both tiers are flags), the allowlist-fidelity report each run's log carries, and the
        # ``exec_adapter.DenyUnsupported`` entries each run's log names.
        self.result = None
        self.exec_files = None
        self.fidelity = []
        self.deny_unsupported = []
        # The user policy folder's manifest, as the pre-flight wrote and recorded it (REQ-662
        # BR-4); None when the adapter declares no user policy file.
        self.policy = None
        # Per repo id, `present` or `enabled`: extensions.worktreeConfig, which hiding what a
        # file-rendering adapter renders needs (REQ-662 BR-17). Empty for any other adapter.
        self.worktree_config = {}


class Runs(dict):
    """The runs an orchestrator holds, by REQ. Adding one binds the orchestrator's status
    observer to it, so every site that adds a run (`_prepare`, `_run`'s lazy load, `resume`)
    holds it to the answer token, and a path into `blocked` added later starts minted
    (REQ-720 BR-1, ADR-1; LESSON-781, LESSON-712)."""

    def __init__(self, observer):
        dict.__init__(self)
        self.observer = observer

    def __setitem__(self, req, run):
        run.on_status = self.observer
        dict.__setitem__(self, req, run)


class Orchestrator(object):
    def __init__(self, primary, environ=None, out=None, toolkit=None):
        self.primary = os.path.realpath(primary)
        self.environ = dict(os.environ if environ is None else environ)
        self.toolkit = toolkit or toolkit_root.toolkit_root()
        self.out = out or sys.stdout
        self.runs = Runs(self._status_changed)
        self.boxes = {}
        self.children = {}
        self.adapters = {}
        self.tokens = {}
        # Per blocked run, the digest of its one live answer token, bound to its REQ; the token
        # itself is in `unannounced` only until `_announce_blocked` prints it. Memory only,
        # never on disk (REQ-720 BR-2, BR-3).
        self.answer_tokens = {}
        self.unannounced = {}
        self.queue = []
        self.pending = []
        self.batch = None
        self.lock = threading.RLock()
        # Per held REQ the merge worker is rebasing and relaunching after a merge, the REQ that
        # merged. Changed under `lock`; `abort` and `answer` refuse a REQ in it (REQ-719 BR-3).
        self.rebasing = {}
        self.worker = None
        self.sup_dir = None
        # --allow-unverified reaches this invocation from its own command line alone, never
        # from config, state or the environment. Set by `run`, it covers that invocation's own
        # pre-flight and starts; an `answer` carries its own in its request (REQ-662 BR-18).
        self.allow_unverified = False
        self.invocation = el.invocation()
        # The latest verdict per adapter name, recomputed at each gate (REQ-662 ADR-2).
        self.verdicts = {}

    # ---- small helpers ---------------------------------------------------------------
    def say(self, line):
        self.out.write(line + "\n")
        self.out.flush()

    def box(self, run):
        if run.req not in self.boxes:
            self.boxes[run.req] = Toolbox.load(run.path, self.toolkit, self.environ)
        return self.boxes[run.req]

    def adapter(self, run):
        name = run.doc["harness"]
        if name not in self.adapters:
            self.adapters[name] = ea.load(name, self.toolkit)
        return self.adapters[name]

    def host_of(self, run):
        return run.doc["forgeHost"]

    def recorded_merges(self):
        out = set()
        for run in self.all_runs():
            out.update(run.doc.get("recordedMerges", []))
        return out

    def all_runs(self):
        return list(self.runs.values())

    def _git_plain(self, repo, *args):
        return subprocess.run(["git", "-C", repo] + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, env=self.environ)

    # ---- pre-flight (all or nothing; nothing is launched on a refusal) ---------------
    def read_config_text(self, repo=None):
        path = os.path.join(repo or self.primary, ".adlc", "config.yml")
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            return ""

    def integration_branch(self, repo, box):
        """``repo``'s own integration branch, by `/proceed` Step 0 item 4's rule, confirmed on
        ``repo``'s own origin (BUG-312).

        A ``branches.integration`` the repo declares is taken as written, and a declared branch
        its origin does not have is a refusal: the key is wrong or the branch was never pushed,
        and the engine cannot tell which. Otherwise the repo's own signals propose a branch,
        and the origin decides: when it has no such branch, the repo integrates into origin's
        default branch, and the engine says so. A sibling's config often repeats the primary's
        ``gcp`` block for the cross-repo REQs that start there, which made a Terraform-only
        sibling with only ``main`` resolve ``staging``, and its fetch refused the whole run."""
        text = self.read_config_text(repo)
        branches = eg.config_section(text, "branches")
        declared = isinstance(branches, dict) and bool(branches.get("integration"))
        if declared:
            candidate = es.valid_branch(str(branches["integration"]), "branches.integration")
        else:
            candidate = self._signalled_branch(repo, text)
        present, default = self._remote_heads(box, repo, candidate)
        if present:
            return candidate
        if declared:
            raise Refused("%s declares branches.integration: %s in .adlc/config.yml, and its "
                          "origin has no such branch: fix the key or push the branch (BUG-312)"
                          % (repo, candidate))
        if default is None:
            raise Refused("%s: origin has no %s, the branch its signals name, and its default "
                          "branch could not be read: declare branches.integration in its "
                          ".adlc/config.yml (BUG-312)" % (repo, candidate))
        default = es.valid_branch(default, "origin's default branch")
        self.say("NOTE: %s: origin has no %s, the branch its signals name; its integration "
                 "branch is origin's default branch, %s (BUG-312)" % (repo, candidate, default))
        return default

    @staticmethod
    def _signalled_branch(repo, text):
        gcp = eg.config_section(text, "gcp")
        if isinstance(gcp, dict) and gcp.get("staging_project"):
            return "staging"
        workflows = os.path.join(repo, ".github", "workflows")
        if os.path.isdir(workflows):
            for name in sorted(os.listdir(workflows)):
                try:
                    with open(os.path.join(workflows, name), encoding="utf-8") as fh:
                        if "verify-head-ref" in fh.read():
                            return "staging"
                except OSError:
                    continue
        return "main"

    @staticmethod
    def _remote_heads(box, repo, branch):
        """``(present, default)``: whether ``repo``'s origin has ``branch``, and the branch
        origin's HEAD names (None when it names none). One read of the remote; a remote that
        cannot be read is a refusal, never an absent branch."""
        res = box.git(repo, ["ls-remote", "--symref", "origin", "HEAD", "refs/heads/%s" % branch])
        if res.returncode != 0:
            raise Refused("the origin of %s could not be read: %s" % (repo, res.stderr.strip()))
        present, default = False, None
        for line in res.stdout.splitlines():
            ref, _, name = line.partition("\t")
            if ref.startswith("ref: refs/heads/") and name == "HEAD":
                default = ref[len("ref: refs/heads/"):]
            elif name == "refs/heads/%s" % branch:
                present = True
        return present, default

    def registry(self, text):
        repos = eg.config_section(text, "repos")
        order = eg.config_section(text, "merge_order")
        if not isinstance(repos, dict) or len(repos) < 2:
            rid = es.require(es.VALID_REPO_ID, os.path.basename(self.primary), "repo id")
            return {rid: {"path": self.primary, "primary": True}}, [rid]
        out = {}
        for rid, spec in repos.items():
            es.require(es.VALID_REPO_ID, rid, "repo id")
            spec = spec if isinstance(spec, dict) else {}
            if str(spec.get("primary", "")).lower() == "true":
                out[rid] = {"path": self.primary, "primary": True}
                continue
            path = os.path.realpath(os.path.join(self.primary, str(spec.get("path", ""))))
            if self._git_plain(path, "rev-parse", "--git-dir").returncode != 0:
                raise Refused("sibling repo %s is not a git repository: %s" % (rid, path))
            out[rid] = {"path": path, "primary": False}
        if not any(v["primary"] for v in out.values()):
            raise Refused(".adlc/config.yml marks no repo primary")
        listed = [r for r in (order or []) if r in out] if isinstance(order, list) else []
        return out, listed + [r for r in out if r not in listed]

    def resolve_provider(self, box):
        if self.environ.get("ADLC_FORGE_MOCK") == "1":
            return self.environ.get("ADLC_FORGE_MOCK_PROVIDER", "github")
        res = box.partial("forge.sh", "adlc_forge_provider", [self.primary], self.primary)
        name = res.stdout.strip().splitlines()[-1] if res.stdout.strip() else ""
        if res.returncode != 0 or not name:
            raise Refused("the forge provider could not be resolved: %s" % res.stderr.strip())
        return name

    def preflight(self, reqs, harness="claude", shared=False, allow_unprotected=False, flags=(),
                  allow_unverified=False):
        batch = Batch()
        self.allow_unverified = bool(allow_unverified)
        for req in reqs:
            try:
                es.valid_req(req)
            except es.SafetyError as exc:
                raise Refused(str(exc))
        if not reqs:
            raise Refused("no REQ to run")
        try:
            batch.adapter = ea.load(harness, self.toolkit)
        except ea.ExecRefused as exc:
            raise Refused(str(exc))
        adapter = batch.adapter
        self._home_preflight()
        if adapter.strategy != "worktree":
            raise Refused("working_copy %s has no engine arm yet (%s)"
                          % (adapter.strategy, ea.EXEC_ADAPTERS_REQ))
        reach = adapter.adapter.get("sandbox_can_reach_common_gitdir")
        if reach != "true":
            raise Refused("working_copy worktree needs sandbox_can_reach_common_gitdir: true, "
                          "and harness/%s.yml says %s" % (adapter.name, reach))
        # `flag` writes nothing: its token is in the templates, and the engine watches the file
        # the harness could record trust in (`exec.trust_watch`, REQ-662 ADR-15).
        if adapter.trust_grant not in et.NO_FILE + (et.USER_CONFIG_ENTRY,):
            raise Refused("exec.trust_grant %s has no engine arm yet (%s)"
                          % (adapter.trust_grant, ea.EXEC_ADAPTERS_REQ))
        if adapter.block.get("context_delivery") == "hooks":
            # The prompt carries ETHOS on every launch whatever the block says, so a `hooks`
            # block would silently change nothing (REQ-662 BR-11).
            raise Refused("exec.context_delivery hooks has no engine arm yet (%s): every launch "
                          "carries ETHOS in its prompt, so harness %s's `hooks` would change "
                          "nothing; declare `prompt`" % (ea.EXEC_ADAPTERS_REQ, adapter.name))
        if adapter.trust_grant not in et.NO_FILE:
            # REQ-662 BR-5, before any working copy is made: while REQ-664's recovery marker
            # exists a probe is editing the same user config, or died editing it, and a trust
            # file the grant could not edit refuses here. Writes nothing.
            config, marker = self._trust_file(adapter)
            try:
                et.preflight(adapter.trust_grant, config, marker)
            except et.TrustRefused as exc:
                raise Refused("harness %s: %s" % (adapter.name, exc))
            # A grant a run that ended still records, its revoke failed or never reached, is
            # revoked now: nothing else in an ended run retries it (REQ-662 BR-5).
            self.sweep_grants([config])
        batch.binary = shutil.which(adapter.binary, path=self.environ.get("PATH", ""))
        if not batch.binary:
            raise Refused("%s is not on PATH" % adapter.binary)
        # REQ-662 BR-11: recomputed from ToolkitRoot's result file, the adapter and the
        # binary's version. --allow-unverified lets the batch on; every check below still runs.
        batch.verdict = self._gate(adapter, batch.binary, "launch",
                                   allow_unverified=self.allow_unverified)
        batch.allow_unverified = self.allow_unverified
        if batch.verdict.notes:
            # A `recorded` block is not gated on the binary's version (BR-1): a difference is
            # said once here, where the operator watches the launch, and refuses nothing.
            self.say("NOTE: harness %s: %s; verification: recorded, so the launch goes on"
                     % (adapter.name, "; ".join(batch.verdict.notes)))
        # Every launch reads only the engine's settings file. Without the flags that do
        # that, the operator's and the project's own allowlists would widen the tiers. An
        # adapter with no isolation flags is isolated by its config surfaces instead, which the
        # engine renders whole before every launch and resume (REQ-662 ADR-4).
        # With the adapter's pinned values, so the call cannot update the binary the verdict
        # just read (REQ-662 ADR-23).
        help_out = subprocess.run([batch.binary, "--help"], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, universal_newlines=True,
                                  env=adapter.pinned_env(self.environ)).stdout
        if adapter.block.get("config_isolation") and not adapter.isolation_available(help_out):
            raise Refused("%s --help does not list the config-isolation flags %s, so a launch "
                          "would read settings files the engine does not control (BUG-260)"
                          % (adapter.binary, " ".join(adapter.block.get(
                              "config_isolation_help", []))))
        text = self.read_config_text()
        try:
            batch.config = eg.exec_config(text)
            batch.repos, batch.order = self.registry(text)
        except eg.GateError as exc:
            raise Refused(str(exc))
        if len(batch.repos) > 1 and not adapter.can_add_dir:
            # The launch hands the harness one working copy, and it has no flag for another, so
            # a sibling repo's working copy would be outside what the session can write
            # (REQ-662 ADR-7). Nothing is prepared.
            raise Refused("harness %s declares no add_dir_flag, so a session can write only the "
                          "primary repo's working copy, and this run has %d repos (%s): a "
                          "multi-repo REQ is refused on this harness"
                          % (adapter.name, len(batch.repos), ", ".join(batch.order)))
        self._anchors_preflight(adapter, reqs, batch.repos)
        batch.flags = [str(f) for f in batch.config["harness_flags"]] + list(flags)
        # The probe result reaches the render, so only a valid deny_under_allow pass restores
        # a wrapper allow (REQ-662 ADR-3). Read from ToolkitRoot, never a working copy.
        batch.result = ev.read_result(adapter, self.toolkit)
        try:
            ea.refuse_forbidden(batch.flags, adapter.forbidden)
            # A flag outside the adapter's operator_flags never reaches the harness: the final
            # argv is closed-world (REQ-662 BR-16), so it is refused here, before any launch.
            adapter.operator_tokens(batch.flags)
            adapter.check_templates()
            adapter.tiers("feat/preflight", batch.config["allow_extra"], result=batch.result)
            batch.exec_files = adapter.rule_files("feat/preflight", batch.config["allow_extra"],
                                                  batch.result)
            report = adapter.exec_report(batch.result, batch.verdict, batch.allow_unverified)
        except ea.ExecRefused as exc:
            raise Refused(str(exc))
        self._judge_render(adapter, batch, report)
        # The user config is scanned here too, before anything is prepared; each working copy's
        # is scanned at its launch, once it exists (REQ-662 BR-16).
        self._bypass_check(adapter, [], "launch")
        hit = ea.sandbox_setting(adapter, self.primary, el.read_json)
        if hit:
            raise Refused("the harness sandbox is on in %s: a worktree has not been shown to "
                          "reach the common git dir with it, so exec is refused (OQ-4)" % hit)
        batch.shared = shared
        batch.allow_unprotected = allow_unprotected
        token_var = batch.config["child_gh_token"]
        if token_var:
            batch.child_token = self.environ.get(str(token_var))
        if not shared and not batch.child_token:
            raise Refused("no scoped child token: set sprint.exec.child_gh_token to the name of "
                          "a variable holding one, or pass --shared-credentials")
        if not shared:
            why = login_token_refusal(adapter, batch.child_token, str(token_var))
            if why:
                raise Refused(why)
        scratch = el.create_run_dir(self.environ)
        try:
            box = es.Toolbox(scratch, self.toolkit, self.environ)
            box.prepare()
            batch.provider = self.resolve_provider(box)
            if batch.provider != "github":
                raise Refused("--exec on %s is refused until the forge adapter can pin a merge "
                              "(BR-26)" % batch.provider)
            box.provider = batch.provider
            if self.environ.get("ADLC_FORGE_MOCK") != "1" and "gh" not in box.tools:
                raise Refused("gh is not on PATH")
            origin = self._git_plain(self.primary, "remote", "get-url", "origin").stdout.strip()
            parts = es.origin_parts(origin)
            batch.origin = {"owner": parts[1], "name": parts[2]}
            batch.host = MOCK_HOST if self.environ.get("ADLC_FORGE_MOCK") == "1" else parts[0]
            ib = self.integration_branch(self.primary, box)
            extra = {"GH_TOKEN": batch.child_token} if batch.child_token else None
            value = box.forge("adlc_forge_branch_protection", [ib], self.primary,
                              extra).stdout.strip() or "unknown"
            batch.protection = value if value in ("protected", "unprotected") else "unknown"
            # What a file-rendering adapter renders untracked is hidden per working copy with
            # `git config --worktree`, which needs extensions.worktreeConfig in each repo: set
            # here when absent, and left set (REQ-662 BR-17). No other adapter reaches this.
            if esf.renders_files(adapter.block):
                for rid, spec in sorted(batch.repos.items()):
                    try:
                        # A write to the main config the gitdir checksum reads: under the lock
                        # every check of it waits on (`_gitdir_write`).
                        with GITDIR_LOCK:
                            batch.worktree_config[rid] = esf.worktree_config(box, spec["path"])
                    except esf.SurfaceRefused as exc:
                        raise Refused("harness %s: %s, so nothing is launched (REQ-662 BR-17)"
                                      % (adapter.name, exc))
                    if batch.worktree_config[rid] == "enabled":
                        self.say("NOTE: set %s = true in %s's git config, so harness %s's "
                                 "renders can be hidden per working copy; it stays set "
                                 "(REQ-662 BR-17)" % (esf.WORKTREE_CONFIG, spec["path"],
                                                      adapter.name))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        if batch.deny_unsupported and batch.config["require_branch_protection"] and \
                batch.protection != "protected":
            # --allow-unprotected accepts a direct push; it does not also accept a one-way
            # move the harness cannot deny (REQ-662 BR-4).
            raise Refused("harness %s has no deny for %s, sprint.exec.require_branch_protection "
                          "is set and %s on %s is %s, so the forge would not stop those moves "
                          "either: nothing is launched (REQ-662 BR-4); --allow-unprotected does "
                          "not cover a deny_unsupported entry"
                          % (adapter.name, _commands(batch.deny_unsupported), ib, self.primary,
                             batch.protection))
        if batch.protection != "protected":
            line = "%s on %s is %s, so a direct push from a run is not stopped by the forge " \
                   "(%s)" % (ib, self.primary, batch.protection, "Rule B")
            if batch.config["require_branch_protection"] and not allow_unprotected:
                raise Refused(line + "; pass --allow-unprotected to accept that for this run")
            self.say("WARNING: " + line)
        # Last, once nothing else refuses: the toolkit's user policy file, written whole and
        # atomically under the lock and its folder recorded, or the run refused when the folder
        # is not what the engine last recorded (REQ-662 BR-4).
        if batch.exec_files is not None and batch.exec_files.user_policy_file is not None:
            try:
                batch.policy = esf.ensure_policy_file(adapter, self.environ,
                                                      batch.exec_files.user_policy_file)
            except esf.SurfaceRefused as exc:
                raise Refused(str(exc))
        self.batch = batch
        return batch

    def _home_preflight(self):
        """REQ-726 Phase 5, on every adapter: the home directory the harness is handed is an
        absolute directory this user can write. The fence runner reads exactly that under an
        exec run (``fence_run.sandboxed``, ADR-5): a home it cannot write answers 69 to every
        fence, so a run there would end as a string of `fence_run_sandboxed:` lines. One line,
        and nothing is launched."""
        home = self.environ.get("HOME") or ""
        real = os.path.realpath(home) if home.startswith("/") and "\x00" not in home else ""
        if not real or real == "/" or not os.path.isdir(real) or not os.access(real, os.W_OK):
            raise Refused("HOME is %r, not a directory this user can write: under an exec run "
                          "the fence runner reads that as running inside a harness sandbox and "
                          "answers 69 to every fence (REQ-726 ADR-5), so nothing is launched"
                          % home[:200])

    def _anchors_preflight(self, adapter, reqs, repos):
        """REQ-726 BR-13, Phase 5, before anything is prepared: on a sandboxing harness, the
        home directory and the launch record's directory lie where no sandboxed command can
        write (:meth:`_anchor_problem`), with each working copy the batch will make and each
        repository's common git directory standing for what the sandbox will write. One line,
        and nothing is launched."""
        try:
            record_dir = lr.launch_dir(lr.home_for(self.environ))
        except lr.RecordError as exc:
            raise Refused("the launch record's place cannot be named: %s" % exc)
        wcs = [os.path.join(spec["path"], ".worktrees", req) for req in reqs
               for spec in repos.values()]
        commons = []
        for spec in repos.values():
            res = self._git_plain(spec["path"], "rev-parse", "--path-format=absolute",
                                  "--git-common-dir")
            if res.returncode == 0 and res.stdout.strip().startswith("/"):
                commons.append(res.stdout.strip())
        why = self._anchor_problem(adapter, record_dir, wcs, commons)
        if why:
            raise Refused(why)

    def _judge_render(self, adapter, batch, report):
        """REQ-662 BR-3 and BR-4 on the exec-scope render, before anything is launched.

        Every ``deny_unsupported`` entry is a loud line, whatever refuses the run after it. A
        loss ``accepted_fidelity`` does not declare at ``exec`` refuses the run; a ``recorded``
        block (BR-1) predates the comparison and its engine behaviour is unchanged, so its
        losses are in each run's report and refuse nothing. A local destructive
        ``deny_unsupported`` entry refuses the run, and so does the whole deny tier under
        --allow-unverified. The branch-protection rule waits for protection to be read.

        A deny is defense in depth and never the gate (Rule B): these refusals keep a one-way
        move the harness cannot deny from resting on nothing but the approval halt."""
        batch.fidelity = report.report
        batch.deny_unsupported = report.deny_unsupported
        for item in report.deny_unsupported:
            self.say("WARNING: deny_unsupported: harness %s has no deny for `%s` (%s): %s%s"
                     % (adapter.name, item.command, item.entry, item.reason,
                        "; a local destructive move" if item.destructive else ""))
        if report.undeclared and adapter.block.get("verification") != "recorded":
            raise Refused("harness %s: the exec-scope render loses what accepted_fidelity does "
                          "not declare at exec: %s; declare each one or change the render, so "
                          "nothing is launched (REQ-662 BR-3)"
                          % (adapter.name, "; ".join(f.format() for f in report.undeclared)))
        if report.whole_tier:
            raise Refused("harness %s: every deny-tier entry is deny_unsupported (%s), so "
                          "nothing is launched (REQ-662 BR-4)" % (adapter.name,
                                                                   report.whole_tier))
        destructive = [i for i in report.deny_unsupported if i.destructive]
        if destructive:
            raise Refused("harness %s has no deny for the local destructive move %s, and a "
                          "forge's branch protection does not reach a working copy, so nothing "
                          "is launched (REQ-662 BR-4)" % (adapter.name, _commands(destructive)))

    def _log_render(self, box, batch, fidelity=None):
        """Each run's log carries the pre-flight's fidelity report and its deny_unsupported
        entries (REQ-662 BR-3, BR-4). ``fidelity`` is the run's own report where its render
        differs from the batch's: a run that keeps the commit commands as exits (REQ-726
        BR-3)."""
        box.log("fidelity_report", batch.fidelity if fidelity is None else fidelity, None, 0)
        for item in batch.deny_unsupported:
            box.log("deny_unsupported", [item.entry, item.command, item.reason], None, 0)

    # ---- launch ----------------------------------------------------------------------
    def prepare(self, req, batch):
        """Everything up to the spawn: a refusal here has started nothing."""
        run_dir = el.create_run_dir(self.environ)
        try:
            return self._prepare(req, batch, run_dir)
        except (Refused, es.SafetyError, eg.GateError):
            shutil.rmtree(run_dir, ignore_errors=True)
            raise

    def _prepare(self, req, batch, run_dir):
        box = Toolbox(run_dir, self.toolkit, self.environ)
        box.prepare(batch.provider)
        repos = {}
        launch_tip = {}
        ibs = {}
        for rid, spec in batch.repos.items():
            box.register_tree(spec["path"])
            ib = self.integration_branch(spec["path"], box)
            ibs[rid] = ib
            eg.fetch_integration(box, spec["path"], ib)
            launch_tip[rid] = eg.rev_parse(box, spec["path"], "refs/remotes/origin/%s" % ib)
            repos[rid] = {"path": spec["path"], "primary": spec["primary"],
                          "workingCopy": os.path.join(spec["path"], ".worktrees", req)}
        rid = next(k for k, v in batch.repos.items() if v["primary"])
        specs = box.git(self.primary, ["ls-tree", "--name-only", "refs/remotes/origin/%s" % ibs[rid],
                                       ".adlc/specs/"]).stdout.split("\n")
        hits = [ln for ln in specs if os.path.basename(ln).startswith(req + "-")]
        if len(hits) != 1:
            raise Refused("%s has no spec on origin/%s: land its spec PR first" % (req, ibs[rid]))
        spec_dir = hits[0].strip()
        slug = es.require(es.VALID_SLUG, os.path.basename(spec_dir)[len(req) + 1:], "slug")
        branch = es.valid_branch("feat/%s-%s" % (req, slug))
        spec_text = eg.show_blob(box, self.primary, "origin/%s" % ibs[rid],
                                 spec_dir + "/requirement.md") or ""
        spec_status = eg.frontmatter_flag(spec_text, "status")
        lane = eg.frontmatter_flag(spec_text, "lane") or "full"
        self._innovate_hold(req, spec_dir)
        if spec_status == "complete" or (spec_status == "draft" and lane != "lite"):
            raise Refused("%s is %s on origin/%s, not approved" % (req, spec_status, ibs[rid]))
        for repo_id, spec in repos.items():
            self._collision_check(box, spec["path"], spec["workingCopy"], branch)
        doc = {"req": req, "primary": self.primary, "harness": batch.adapter.name,
               "strategy": batch.adapter.strategy, "slug": slug, "branch": branch,
               "integrationBranch": ibs[rid], "integrationBranches": ibs, "repos": repos,
               "order": batch.order, "specDir": spec_dir, "lane": lane, "config": batch.config,
               "launchTip": launch_tip, "forgeHost": batch.host, "origin": batch.origin,
               "sharedCredentials": batch.shared, "allowUnprotected": batch.allow_unprotected,
               "protection": batch.protection, "binary": batch.binary, "flags": batch.flags,
               "status": "running", "supervisorDir": self.sup_dir, "launches": 0,
               "recordedMerges": [], "ledgerHash": None,
               "exec": {"engine": "exec", "harness": batch.adapter.name,
                        "strategy": batch.adapter.strategy,
                        "workingCopy": repos[rid]["workingCopy"], "pid": None,
                        # When each harness pid's process started, and whether the close-out's
                        # is at work: what makes a recorded pid a live exec pid (REQ-662 BR-18).
                        # Absent, as an older engine wrote the record: the status decides.
                        "pidStart": None, "closeOutPid": None, "closeOutPidStart": None,
                        "closeOutLive": False, "sessionId": None, "startedAt": el.now(),
                        "promptPath": "prompt.txt", "logPath": "stdout.json", "stalledAt": None,
                        "trustMechanism": batch.adapter.trust_grant, "trustGrantedAt": None,
                        "trustRevokedAt": None, "exitCode": None, "exitClass": None,
                        # Who aborted the run, when, and the status `abort` found it in
                        # (`running`, `stalled` or `blocked`; REQ-719 BR-19), with the
                        # caller's pid as the kernel reported it and its channel (REQ-720
                        # BR-14, BR-16).
                        "abortedBy": None, "abortedAt": None, "abortedFrom": None,
                        "abortedPid": None, "abortedChannel": None}}
        if batch.policy is not None:
            # What this run checks the user policy folder against, before each launch and
            # resume and when each harness exits (REQ-662 BR-4); a newer, unmarked record of the
            # engine's replaces it there (`_policy_record`). Absent: no policy file.
            doc["policyManifest"] = batch.policy
        if batch.worktree_config:
            # Per repo id, whether the pre-flight found extensions.worktreeConfig or set it
            # (REQ-662 BR-17). Absent for an adapter that renders nothing into a working copy.
            doc["worktreeConfig"] = dict(batch.worktree_config)
        # REQ-726 BR-3, OQ-9: whether this run's commits can run inside the sandbox, read from
        # each repository before its working copy exists, and said once if they cannot. Each
        # launch reads it again from the working copy itself (`prepare_surfaces`).
        commit, _roots = self._sandbox_commit(
            batch.adapter, box, [(spec["path"], None) for spec in repos.values()], branch)
        fidelity = None
        if commit is not None:
            doc["exec"]["sandboxCommit"] = commit
            if commit["mode"] == "exits":
                self.say(SANDBOX_COMMIT_LINE % (req, commit["reason"], commit["detail"]))
                try:
                    # The run log's report is this run's render, its exits included.
                    fidelity = batch.adapter.exec_report(batch.result, batch.verdict,
                                                         batch.allow_unverified,
                                                         FALLBACK_EXITS).report
                except ea.ExecRefused as exc:
                    raise Refused(str(exc))
        if batch.adapter.fence_runner_launcher == "temp":
            # copilot-exec-manual.md fact 3: a session on this harness may touch only its
            # working directory and the temp directory, so it calls the fence runner through a
            # launcher there. Its path is chosen now, under the temp directory the harness's
            # own environment names, and kept for every launch and resume of the run: each
            # prompt names it, and `_spawn` writes the file before each (`_write_launcher`).
            try:
                doc["runnerLauncher"] = ea.new_launcher(batch.adapter.child_env(
                    self.environ, req, None, run_dir, True), launcher_avoid(doc, self.toolkit))
            except ea.ExecRefused as exc:
                raise Refused(str(exc))
        run = Run(run_dir, doc)
        data = self._pipeline_prompt(run, batch.adapter)
        el.atomic_write(run.file("prompt.txt"), data)
        os.makedirs(run.file("gh-empty"), exist_ok=True)
        self._log_render(box, batch, fidelity)
        run.save()
        self.runs[req] = run
        self.boxes[req] = box
        self.adapters[batch.adapter.name] = batch.adapter
        return run

    def _innovate_hold(self, req, spec_dir):
        """Refuse ``req`` while a bake-off holds it (REQ-741 BR-3, ADR-7): the primary path's
        ``<spec dir>/pipeline-state.json``, read from disk, whose ``innovate.status`` is one of
        :data:`INNOVATE_MARKS`. Read strictly, never through :meth:`Run.read_primary_state`,
        which reads a file that does not parse as no state: a state file that exists and
        cannot be read or parsed, or an ``innovate`` value that is not an object with a string
        ``status``, is refused too (fail closed). A missing file holds nothing."""
        path = os.path.join(self.primary, spec_dir, "pipeline-state.json")
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except FileNotFoundError:
            return
        except OSError as exc:
            raise Refused("%s: its state file %s cannot be read (%s), so whether an innovate run "
                          "holds it is unknown and it is not launched (the /innovate hold)"
                          % (req, path, exc.strerror or exc))
        try:
            doc = json.loads(data.decode("utf-8"))
        except (ValueError, RecursionError):
            doc = None
        if not isinstance(doc, dict):
            raise Refused("%s: its state file %s does not parse as one JSON object, so whether an "
                          "innovate run holds it is unknown and it is not launched: repair the "
                          "file by hand (the /innovate hold)" % (req, path))
        if "innovate" not in doc:
            return
        record = doc["innovate"]
        status = record.get("status") if isinstance(record, dict) else None
        if not isinstance(status, str):
            raise Refused("%s: the innovate record in %s is not one the innovate skill writes, so "
                          "the REQ is held and not launched: repair the state by hand (the "
                          "/innovate hold)" % (req, path))
        if status not in INNOVATE_MARKS:
            return
        if status == "in-progress":
            forward = ("resume the bake-off with the innovate skill (/innovate %s); it alone "
                       "clears the mark, at the pick" % req)
        else:
            forward = ("start the next bake-off with the innovate skill (/innovate %s), or clear "
                       "the mark with /innovate %s --release, after which /proceed %s continues "
                       "from Phase 2" % (req, req, req))
        raise Refused("%s is held by an innovate run, innovate.status %s, whatever its status and "
                      "however long its phase has not moved, so it is not launched (the /innovate hold): "
                      "%s" % (req, status, forward))

    def _prompt_refused(self, req, exc):
        """Say a prompt refusal; an unrouted fence is ``exec_prompt_refused`` (REQ-682 BR-8)."""
        if isinstance(exc, ep.ExecPromptRefused):
            self.say("%s %s" % (req, exc))

    def _pipeline_prompt(self, run, adapter, answer=None):
        """``run``'s pipeline prompt for its next launch, under the sandbox commit mode its
        record holds now (REQ-726 ADR-8), opened by a send tag of its own where the adapter
        reads its transcript (:meth:`_send_tag`). A refusal is said and raised as
        :class:`Refused`."""
        try:
            return ep.pipeline_prompt(self.toolkit, self.primary, run.req, run.doc["branch"],
                                      self.primary, run.wc, answer=answer, adapter=adapter,
                                      forge_repo=_forge_repo(run.doc.get("origin")),
                                      state=run.primary_state_path(),
                                      commit_mode=_commit_mode(run), fetched=self._fetched(run),
                                      integration_branches=run.doc.get("integrationBranches"),
                                      runner=run.doc.get("runnerLauncher"),
                                      tag=self._send_tag(run, adapter))
        except (ep.PromptBuildError, ep.PromptRefused) as exc:
            self._prompt_refused(run.req, exc)
            raise Refused(str(exc))

    @staticmethod
    def _send_tag(run, adapter):
        """REQ-662 ADR-24: on a block declaring ``denial_transcript``, the line a prompt sent
        to the harness opens with (:func:`exec_prompt.send_tag`): the run's tag and a nonce
        drawn for that one prompt, so a launch, a relaunch and a close-out each open with their
        own, and ``denial_record`` binds the session's turn by it. None on every other block,
        whose prompt bytes are unchanged."""
        if not adapter.block.get("denial_transcript"):
            return None
        return ep.send_tag(run_tag(run.path))

    def _prompt_basis(self, run):
        """What a pipeline prompt built now says that only the launch decides: the sandbox
        commit mode and whether the engine's fetch succeeded (:meth:`_prompt_follows_launch`)."""
        return _commit_mode(run), self._fetched(run)

    def _prompt_follows_launch(self, run, name, basis, answer=None):
        """REQ-726 ADR-8: prompt ``name``, written under ``basis`` (:meth:`_prompt_basis`)
        before :meth:`prepare_surfaces` decided this launch's commit mode and before the
        engine's fetch for it (:meth:`_fetch_for_launch`), written again when either differs.
        The pre-flight reads each repository before its working copy exists, and a relaunch's
        prompt is built before its surfaces, so a branch ref packed, a hook added or signing
        turned on since is found only here, and so is a fetch that failed: the session then
        reads what is true for the launch it is in (REQ-726 Phase 5, LESSON-920)."""
        if self._prompt_basis(run) != basis:
            el.atomic_write(run.file(name), self._pipeline_prompt(run, self.adapter(run), answer))

    def _collision_check(self, box, repo, path, branch):
        out = box.git(repo, ["worktree", "list", "--porcelain"]).stdout
        current = None
        for line in out.splitlines():
            if line.startswith("worktree "):
                current = line[len("worktree "):]
            elif current == path and line.startswith("branch "):
                if line[len("branch "):] != "refs/heads/" + branch:
                    raise Refused("worktree path in use by %s: %s" % (line[7:], path))
            elif current == path and line == "detached":
                raise Refused("worktree path in use by a detached HEAD: %s" % path)

    def _make_worktree(self, box, repo, path, branch, ib):
        listed = box.git(repo, ["worktree", "list", "--porcelain"]).stdout
        if ("worktree %s\n" % path) in listed:
            return
        have = box.git(repo, ["rev-parse", "--verify", "-q", "refs/heads/%s" % branch])
        args = ["worktree", "add"]
        if have.returncode == 0:
            args += [path, branch]
        else:
            args += ["--no-track", "-b", branch, path, "refs/remotes/origin/%s" % ib]
        res = box.git(repo, args)
        if res.returncode != 0:
            raise Refused("worktree add failed in %s: %s" % (repo, res.stderr.strip()))

    def _trust_file(self, adapter):
        """``(trust file, REQ-664 marker)`` of a mechanism that writes the user config: the
        adapter's ``paths.config.user`` and ``$ADLC_HOME`` expanded with the run's environment,
        the one the harness is handed (REQ-662 BR-5, LESSON-777)."""
        try:
            config = et.user_config_path(adapter.adapter, self.environ)
            home = esf.user_path("$ADLC_HOME", self.environ)
        except (et.TrustRefused, esf.SurfaceRefused) as exc:
            raise Refused("harness %s: %s" % (adapter.name, exc))
        return config, et.probe_marker(home, adapter.name)

    def grant_trust(self, run, wc=None):
        """Per run, per working copy: ``wc``, by default the run's own, and the close-out's
        separately; only the run's own sets ``exec.trustGrantedAt`` (REQ-662 BR-5, ADR-5).
        `none` records the moment and writes nothing. A mechanism that writes the user config
        appends one block for the resolved working copy through ``exec_trust``, under its lock.
        The grant is kept in the run record under ``trustGrants``, outside ``exec``, which state
        copies, and is recorded first as the grant built from the path alone, so a supervisor
        that dies inside the write leaves a record revoke can act on. A refusal is
        :class:`Refused`, and nothing was written."""
        own = wc is None
        wc = run.wc if own else wc
        mechanism = run.exec["trustMechanism"]
        box = self.box(run)
        adapter = self.adapter(run)
        fresh = self._trust_baseline(run, wc, adapter)
        if mechanism in et.NO_FILE:
            if own:
                run.exec["trustGrantedAt"] = el.now()
                run.exec["trustRevokedAt"] = None
            box.log("trust_granted", [mechanism], wc, 0)
            return
        config, marker = self._trust_file(adapter)
        # Every working copy is made as <repo>/.worktrees/<name>, the root its path must resolve
        # under.
        root = os.path.dirname(wc)
        grants = run.doc.setdefault("trustGrants", {})
        before = grants.get(wc), run.exec.get("trustGrantedAt"), run.exec.get("trustRevokedAt")
        try:
            pending = et.Grant(mechanism, config, et.check_path(wc, root), marker=marker)
            grants[wc] = pending.to_doc()
            if own:
                run.exec.update({"trustGrantedAt": pending.granted_at, "trustRevokedAt": None})
            run.save()
            grant = et.grant(mechanism, config, wc, root, marker)
        except et.TrustRefused as exc:
            if before[0] is None:
                grants.pop(wc, None)
            else:
                grants[wc] = before[0]
            if own:
                run.exec.update({"trustGrantedAt": before[1], "trustRevokedAt": before[2]})
            if fresh:
                run.doc["trustBaseline"].pop(wc, None)
            run.save()
            raise Refused("harness %s: the trust grant for %s is refused: %s"
                          % (adapter.name, wc, exc))
        except OSError as exc:
            # The write may have landed. The grant built from the path alone stays recorded, so
            # the revoke that ends this run takes the block out if it is there (REQ-662 BR-5).
            raise Refused("harness %s: the trust grant for %s failed: %s"
                          % (adapter.name, wc, exc))
        grants[wc] = grant.to_doc()
        if own:
            run.exec["trustGrantedAt"] = grant.granted_at
            run.exec["trustRevokedAt"] = None
        run.save()
        box.log("trust_granted", [mechanism], wc, 0,
                detail={"mechanism": mechanism, "config": config, "path": grant.path,
                        "pre_existing": grant.pre_existing, "adopted": grant.adopted,
                        "created": grant.created})

    def _revoke_grants(self, run, only=None, box=None, sweep=False):
        """Each trust grant the run record holds (``only``: that working copy's alone), revoked
        through ``exec_trust`` and dropped from the record. Each is logged ``trust_revoked``
        with what revoke found (``sweep`` marks one :meth:`sweep_grants` revoked) in ``box``'s
        log, the run's own by default, and a warning also goes to the run's notes. A grant
        whose revoke could not finish (the lock, a symlink, a user config it could not read)
        stays recorded for the next revoke, and is said. Returns the working copies still
        held."""
        box = box or self.box(run)
        grants = run.doc.get("trustGrants") or {}
        targets = [w for w in ([only] if only else list(grants)) if w in grants]
        for wc in targets:
            doc = grants[wc]
            try:
                grant = et.Grant.from_doc(doc)
            except et.TrustRefused as exc:
                del grants[wc]
                run.doc.setdefault("notes", []).append(
                    "the trust grant record for %s does not read back (%s), so it is dropped: "
                    "check %s by hand" % (wc, exc, doc.get("config") if isinstance(doc, dict)
                                          else "the user config"))
                continue
            try:
                revoked = et.revoke(grant)
            except (et.TrustRefused, OSError) as exc:
                run.doc.setdefault("notes", []).append(
                    "the trust revoke for %s did not finish, and the grant stays recorded for "
                    "the next one: %s" % (wc, exc))
                self.say("WARNING: %s trust revoke for %s did not finish: %s" % (run.req, wc, exc))
                continue
            del grants[wc]
            detail = {"status": revoked.status, "warning": revoked.warning, "path": grant.path,
                      "config": grant.config}
            if sweep:
                detail["sweep"] = True
            box.log("trust_revoked", [grant.mechanism], wc, 0, detail=detail)
            if revoked.warning:
                run.doc.setdefault("notes", []).append("trust revoke for %s: %s"
                                                       % (wc, revoked.warning))
            self._trust_file_check(run, wc, box)
        if targets:
            run.save()
        return [w for w in ([only] if only else grants) if w in grants]

    def revoke_trust(self, run, wc=None):
        """``wc``'s grant alone (the close-out's), or every grant the run holds and then
        ``exec.trustRevokedAt``, set whatever revoke found once no grant is held (REQ-662
        BR-5). Safe to call again. `none` writes nothing and records the moment. Then the user
        config is compared with what it was before the grant (:meth:`_trust_file_check`). The
        run's launch record goes with it, the close-out's included (REQ-726 ADR-6), and the
        runner's launcher with that (:meth:`_remove_launcher`)."""
        self._remove_launch_record(run)
        self._remove_launcher(run)
        mechanism = run.exec["trustMechanism"]
        held = self._revoke_grants(run, wc)
        self._trust_file_checks(run, wc)
        if wc is not None:
            if mechanism in et.NO_FILE:
                self.box(run).log("trust_revoked", [mechanism], wc, 0)
            return
        if not held and run.exec.get("trustGrantedAt") and not run.exec.get("trustRevokedAt"):
            run.exec["trustRevokedAt"] = el.now()
            if mechanism in et.NO_FILE:
                self.box(run).log("trust_revoked", [mechanism], run.wc, 0)

    # ---- REQ-662 BR-5: what the harness itself wrote into the user config ---------------------
    def _user_config(self, adapter):
        """``(path, why)``: the user config the adapter names (``paths.config.user``, else
        ``exec.trust_watch``'s ``path``, REQ-662 ADR-15) expanded with the run's environment,
        and None; ``(None, None)`` when it names none. One it names that this environment cannot
        place (``user_path`` refuses it: no ``HOME``, say) is the path as declared and why, so
        the trust check logs it unreadable rather than skipping it."""
        try:
            return et.user_config_path(adapter.adapter, self.environ), None
        except et.TrustRefused as exc:
            declared = _declared_user_config(adapter.adapter)
            return (declared, str(exc)) if declared else (None, None)

    def _trust_baseline(self, run, wc, adapter):
        """Before ``wc``'s grant, what the adapter's user config holds, kept in the run record
        under ``trustBaseline`` for the check after its revoke: on every adapter that names a
        user config, whatever its mechanism, because the harness writes its own trust there
        (``codex-exec-manual.md``, fact 2). A baseline still held from an earlier grant stays:
        it is the earlier state. Returns whether one was taken now.

        On an adapter trusted by a flag the file is ``exec.trust_watch``'s and the snapshot is
        its trust key alone (REQ-662 ADR-15), recorded with the format and the key so the check
        reads it the same way. A file that cannot be placed, opened or parsed is recorded
        :data:`UNREADABLE`, with why, so the check logs it: never skipped, never read as empty."""
        path, unplaced = self._user_config(adapter)
        if path is None:
            return False
        baselines = run.doc.setdefault("trustBaseline", {})
        if wc in baselines:
            return False
        watch = et.trust_watch(adapter.adapter) or {}
        fmt, key = watch.get("format"), watch.get("key")
        sha, projects, why = _trust_reading(None if unplaced else path, fmt, key, unplaced)
        baselines[wc] = {"config": path, "sha256": sha, "projects": projects}
        if unplaced:
            baselines[wc]["placed"] = False
        if why:
            baselines[wc]["unread"] = why
        if fmt:
            baselines[wc].update({"format": fmt, "key": key})
        return True

    def _trust_file_check(self, run, wc, box=None):
        """Once ``wc``'s grant is revoked (or, for a mechanism that writes no file, once its
        harness is gone): the user config against its baseline, every engine grant's block taken
        out of both. A difference is logged ``trust_file_changed`` and said in a note naming
        each ``[projects."…"]`` table there now that was not before, which is what a harness
        that trusted a path itself leaves (REQ-662 BR-5). It warns and refuses nothing: the
        operator may have edited the file meanwhile. The baseline is dropped; the caller
        saves.

        A watched trust key (``exec.trust_watch``, REQ-662 ADR-15) is compared alone, so a
        change elsewhere in the file logs nothing; an entry added under it is named. A file
        that did not read, before or now (it could not be placed, opened or parsed), is logged
        with ``unreadable`` in its place, and the note says on which side and why, since
        whether the harness trusted a path itself is then unknown."""
        base = (run.doc.get("trustBaseline") or {}).pop(wc, None)
        if not base:
            return
        placed = base.get("placed", True)
        sha, projects, why = _trust_reading(base["config"] if placed else None,
                                            base.get("format"), base.get("key"),
                                            None if placed else base.get("unread"))
        unread = UNREADABLE in (base["sha256"], sha)
        if sha == base["sha256"] and not unread:
            return
        added = [p for p in projects if p not in base["projects"]]
        (box or self.box(run)).log(
            "trust_file_changed", [run.exec["trustMechanism"], base["config"]], wc, None,
            detail={"config": base["config"], "path": wc, "before": base["sha256"],
                    "after": sha, "added": added})
        if unread:
            sides = [side for side, value in (("before", base["sha256"]), ("after", sha))
                     if value == UNREADABLE]
            # A baseline recorded before the reason was kept was a JSON parse failure.
            whys = [base.get("unread") or JSON_UNREAD_WHY] if base["sha256"] == UNREADABLE \
                else []
            whys += [why] if why and why not in whys else []
            note = ("the user config %s could not be read %s the trust grant for %s (%s), so "
                    "whether the harness trusted a path itself is unknown; this refuses nothing "
                    "(REQ-662 BR-5, ADR-15)"
                    % (base["config"], " and ".join(sides), wc, "; ".join(whys)))
        elif base.get("key"):
            what = ("now holds %s under %s, which it did not" % (", ".join(added), base["key"])
                    if added else "has lost entries under %s, which it held" % base["key"])
            note = ("the user config %s %s before the trust grant for %s; this refuses "
                    "nothing, since you may have edited it meanwhile (REQ-662 ADR-15)"
                    % (base["config"], what, wc))
        else:
            note = ("the user config %s is not what it was before the trust grant for %s%s; "
                    "this refuses nothing, since you may have edited it meanwhile (REQ-662 BR-5)"
                    % (base["config"], wc, ", and it now holds %s, which it did not"
                       % ", ".join('[projects."%s"]' % p for p in added) if added else ""))
        run.doc.setdefault("notes", []).append(note)
        self.say("WARNING: %s %s" % (run.req, note))

    def _trust_file_checks(self, run, only=None):
        """:meth:`_trust_file_check` for each baseline the run holds (``only``: that working
        copy's) with no grant recorded for it any more, then the record saved."""
        baselines = run.doc.get("trustBaseline") or {}
        grants = run.doc.get("trustGrants") or {}
        targets = [w for w in ([only] if only else sorted(baselines))
                   if w in baselines and w not in grants]
        for wc in targets:
            self._trust_file_check(run, wc)
        if targets:
            run.save()

    def sweep_grants(self, configs):
        """REQ-662 BR-5: every trust grant a run in this machine's engine state still records for
        one of the user configs ``configs`` names, once the run has ended or waits on a person
        (:data:`SWEPT`) and no live supervisor holds it, revoked: a revoke that failed, or a
        supervisor that died before its revoke, leaves one that nothing in the run retries. Each
        is logged ``trust_revoked`` with ``sweep`` in that run's own log, and said on the
        dashboard. A run at work (running, stalled, at the gate, merging) is never touched, nor
        one whose supervisor answers or cannot be told to be gone (:func:`supervisor_live`).
        Nor is a grant for a ``(config, working copy)`` pair that such a run records too: a
        new run of a REQ reuses the working copy path, and its grant adopts the block an ended
        run of it left, so revoking the ended run's record would take out the block the live
        run relies on. A grant whose revoke cannot finish stays recorded for the next sweep."""
        configs = set(c for c in configs if c)
        if not configs:
            return
        mine = {run.path: run for run in self.all_runs()}
        runs = []
        for path in el.run_dirs(self.environ):
            run = mine.get(path)
            if run is None:
                try:
                    run = Run.load(path)
                except Refused:
                    continue
            grants = run.doc.get("trustGrants")
            if isinstance(grants, dict) and grants:
                runs.append(run)
        sweepable, in_use = [], set()
        for run in runs:
            if run.doc.get("status") in SWEPT and (run.path in mine
                                                   or supervisor_live(run) is False):
                sweepable.append(run)
                continue
            for wc, doc in run.doc["trustGrants"].items():
                if isinstance(doc, dict):
                    in_use.update((doc.get("config"), p) for p in (wc, doc.get("path")) if p)
        for run in sweepable:
            grants = run.doc["trustGrants"]
            held = sorted(wc for wc, doc in grants.items()
                          if isinstance(doc, dict) and doc.get("config") in configs
                          and not {(doc["config"], wc), (doc["config"], doc.get("path"))}
                          & in_use)
            if not held:
                continue
            box = es.Toolbox(run.path, self.toolkit, self.environ)
            for wc in held:
                config = grants[wc].get("config")
                if not self._revoke_grants(run, wc, box=box, sweep=True):
                    self.say("NOTE: swept the trust grant %s left for %s in %s, which no run at "
                             "work holds (REQ-662 BR-5)" % (run.req, wc, config))
            record = run.doc.get("exec") if isinstance(run.doc.get("exec"), dict) else {}
            if not run.doc.get("trustGrants") and record.get("trustGrantedAt") \
                    and not record.get("trustRevokedAt"):
                record["trustRevokedAt"] = el.now()
                run.save()

    # ---- REQ-662 ADR-4: config surfaces, rule files and the user policy folder -------------
    @staticmethod
    def _working_copies(run):
        """Every repo's working copy of the run: each is a root the harness is handed."""
        return [spec["workingCopy"] for spec in run.doc["repos"].values()]

    def _bypass_check(self, adapter, roots, where, run=None, commit_roots=None):
        """BR-16: a ``bypass_config_keys`` key set to anything but the toolkit's own value, in
        the user config or the config of a working copy in ``roots``, refuses the launch or
        the resume, and so does a config that cannot be read with certainty, and so does a
        ``bypass_config_files`` path that is present (REQ-662 ADR-32). With a ``run``,
        its log names the refusal as ``adapter_refused``. ``commit_roots`` maps a working copy
        to the commit roots the engine last rendered into its config, the one value of the
        writable-roots key the scan accepts there (REQ-726 BR-7). A path-keyed map (REQ-662
        ADR-18) is checked against the working copies in ``roots`` and the main repository
        roots (:meth:`_main_roots`)."""
        checked = self._main_roots(run) if esf.path_maps(adapter) else []
        try:
            hits = esf.bypass_scan(adapter, roots, self.environ, commit_roots, checked)
        except esf.SurfaceRefused as exc:
            reason, rows = str(exc), [{"path": exc.path, "key": None, "value": None}]
        else:
            if not hits:
                return
            reason = "; ".join(esf.hit_text(adapter.adapter, hit) for hit in hits)
            rows = [hit._asdict() for hit in hits]
        if run is not None:
            self.box(run).log("adapter_refused", [adapter.name, rows[0]["path"] or ""], None,
                              None, detail={"harness": adapter.name, "reason": reason,
                                            "where": where, "hits": rows})
        raise Refused(reason)

    def _main_roots(self, run=None):
        """The repositories a path-keyed saved approval may be keyed at besides a working copy
        (REQ-662 ADR-18): the primary, each repository of ``run``, and the main working tree
        of each (the parent of its common git dir), which a harness may key a linked
        worktree's settings at (LESSON-777). Resolved; a repository git cannot read adds
        itself alone."""
        repos = [self.primary] + ([spec["path"] for spec in run.doc["repos"].values()]
                                  if run is not None else [])
        out = []
        for repo in repos:
            found = [repo]
            res = self._git_plain(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
            common = res.stdout.strip() if res.returncode == 0 else ""
            if common.startswith("/") and os.path.basename(common) == ".git":
                found.append(os.path.dirname(common))
            for path in found:
                path = os.path.realpath(path)
                if path not in out:
                    out.append(path)
        return out

    def _policy_record(self, run, adapter, record):
        """What ``run`` checks the user policy folder against now (REQ-662 BR-4): the engine's
        record when it is unmarked, describes the same file, differs from the run's copy
        ``record`` and was recorded no earlier, and so since that copy (the record only ever
        moves forward), in which case it replaces the run's copy and the run record is saved;
        else the run's copy."""
        shared = esf.read_record(adapter, self.environ)
        if shared is None or shared.get("violated") or shared == record \
                or shared.get("path") != record.get("path") \
                or (shared.get("recordedAt") or "") < (record.get("recordedAt") or ""):
            return record
        run.doc["policyManifest"] = shared
        run.save()
        return shared

    def prepare_surfaces(self, run, wcs, branch, where):
        """Before a launch (``where`` ``launch``) or a resume (``resume``), in this order: the
        user policy folder against the run's record, where any change refuses (BR-4); the
        bypass scan (BR-16); then each working copy in ``wcs`` brought to the exec render,
        whole, with the rule file rendered for ``branch``. Its manifest goes into the run
        record, and each path the render wrote or removed is logged ``rule_file_rerendered``,
        ``checksum_matched`` false where it was not already the render (BR-4, BR-15). A
        refusal is :class:`Refused`, and nothing is launched. An adapter with no surface, no
        rule file and no policy file writes and logs nothing else (BR-1): every adapter gets the
        scratch folder (:meth:`_scratch`, BUG-304), after the bypass scan.

        The run's record of the policy folder is its own copy of the engine's, taken at its
        pre-flight. When the engine's record is unmarked and was recorded since (the operator
        looked and ran `adlc harness install --exec`, or a later pre-flight recorded the folder
        as it then stood), the run takes it as its copy, and the folder is checked strictly
        against that. A refusal here marks nothing: only the check at a harness's exit does
        (:meth:`verify_surfaces`).

        On a sandboxing harness each launch first decides, from the working copies themselves,
        where a commit runs (:meth:`_sandbox_commit`, REQ-726 ADR-1, BR-3): with the commit
        roots, each working copy's config names its own, and the bypass scan accepts exactly
        the roots the engine last rendered there; without them, `git add` and `git commit` are
        this launch's exits, and a reason not said before is said in one line."""
        adapter = self.adapter(run)
        record = run.doc.get("policyManifest")
        if record:
            record = self._policy_record(run, adapter, record)
            try:
                problems = esf.check_policy(record)
            except esf.SurfaceRefused as exc:
                raise Refused(str(exc))
            if problems:
                raise Refused(esf.policy_refusal(
                    adapter.adapter, problems, where,
                    run.req if run.status == "blocked" else None))
        self._bypass_check(adapter, wcs, where, run, run.doc.get("sandboxRoots"))
        for wc in wcs:
            self._scratch(run, wc, where)
        if not esf.renders_files(adapter.block):
            return
        box = self.box(run)
        commit, roots = self._sandbox_commit(
            adapter, box, [(self._repo_of(run, wc), wc) for wc in wcs], branch, run)
        exits = ()
        if commit is not None:
            self._record_sandbox_commit(run, commit, where)
            exits = FALLBACK_EXITS if commit["mode"] == "exits" else ()
        try:
            files = adapter.rule_files(branch, run.doc["config"]["allow_extra"],
                                       ev.read_result(adapter, self.toolkit), exits)
            plans = {wc: esf.working_copy_render(adapter, files, self.toolkit, roots.get(wc))
                     for wc in wcs}
        except (ea.ExecRefused, esf.SurfaceRefused) as exc:
            raise Refused(str(exc))
        manifests = run.doc.setdefault("surfaces", {})
        for wc in wcs:
            try:
                manifest, changes = esf.render(wc, plans[wc], adapter.block)
            except (esf.SurfaceRefused, OSError) as exc:
                raise Refused("harness %s: the %s is refused: %s" % (adapter.name, where, exc))
            manifests[wc] = manifest
            if commit is not None:
                # What the bypass scan accepts in this working copy's config before the next
                # launch: the roots just rendered there, or none (REQ-726 BR-7).
                run.doc.setdefault("sandboxRoots", {})[wc] = list(roots.get(wc) or [])
            for change in changes:
                box.log("rule_file_rerendered", [adapter.name, change.path], wc, None,
                        detail={"harness": adapter.name, "path": change.path,
                                "checksum_matched": change.found == change.expected,
                                "expected": change.expected, "found": change.found,
                                "where": where})
            self._hide(run, wc, manifest, where)
        run.save()

    def _scratch(self, run, wc, where):
        """BUG-304: the working copy's scratch folder, made on every harness and proven ignored.
        The prompt sends every scratch file there, because a session on Claude cannot delete
        one, and a file left in the tree fails the lite lane check's clean-tree guard. Git must
        see nothing there, tracked or not ignored (``ls-files --cached --others
        --exclude-standard``): a path the branch tracks in the folder refuses the launch, since
        a session writing it would dirty the tree after all."""
        try:
            esf.make_scratch(wc)
        except (esf.SurfaceRefused, OSError) as exc:
            raise Refused("the %s's scratch folder %s: %s" % (where, esf.SCRATCH_DIR, exc))
        res = self.box(run).git(self._repo_of(run, wc), [
            "ls-files", "--cached", "--others", "--exclude-standard", "--", esf.SCRATCH_DIR],
            cwd=wc)
        if res.returncode != 0 or res.stdout.strip():
            raise Refused("the %s's scratch folder %s in %s is not hidden from git: %s" % (
                where, esf.SCRATCH_DIR, wc, (res.stdout or res.stderr).strip()[:200]))

    def verify_surfaces(self, run, wcs, where):
        """Once a harness has exited (``where`` ``exit``), the one check of the surfaces after a
        launch or the close-out: each working copy in ``wcs`` against the manifest its last
        render recorded, and the user policy folder against the run's record, whose change also
        marks the engine's record of the folder, the one place that mark is made (REQ-662
        BR-4). Each change is a ``config_surface_violation``: logged, and recorded as a Rule B
        protocol violation (BR-15), and so are surfaces that cannot be verified at all. Nothing
        is repaired here: the next launch or resume re-renders. Returns each violation's text,
        which a launch's exit takes into its protocol hits, so the run is blocked, and which
        fails a close-out before its state is carried back and its chore PR gated."""
        adapter = self.adapter(run)
        block = adapter.block
        found = []
        texts = []
        try:
            for wc in wcs:
                manifest = (run.doc.get("surfaces") or {}).get(wc)
                if manifest:
                    found += [(wc, change) for change in esf.verify(wc, manifest)]
            record = run.doc.get("policyManifest")
            if record:
                problems = esf.check_policy(record)
                found += [(None, change) for change in problems]
                if problems:
                    esf.mark_policy_violation(adapter, self.environ, problems)
        except (esf.SurfaceRefused, OSError) as exc:
            texts.append("config_surface_violation at %s: the surfaces could not be verified: "
                         "%s" % (where, exc))
            run.violation(texts[-1])
        for wc, change in found:
            self.box(run).log("config_surface_violation", [adapter.name, change.path], wc, None,
                              detail={"harness": adapter.name, "path": change.path,
                                      "expected": change.expected, "found": change.found,
                                      "where": where,
                                      "rules_reload": block.get("rules_reload"),
                                      "effective_mid_run": esf.reload_effective(block)})
            texts.append(esf.violation_text(change, block, where))
            run.violation(texts[-1])
        return texts

    # ---- REQ-662 BR-17: what the render wrote, hidden from git and restored ----------------
    @staticmethod
    def _repo_of(run, wc):
        """The repo a working copy of the run belongs to; the close-out's is the primary's."""
        for spec in run.doc["repos"].values():
            if spec["workingCopy"] == wc:
                return spec["path"]
        return run.primary_path

    def _gitdir_write(self, run, repo, write):
        """``write()``, the engine's own change to a file REQ-659's common gitdir checksum
        covers (a working copy's ``config.worktree``, or the worktree's removal), with every
        box of this orchestrator's runs carried from the checksum just before it to the one
        just after. A box whose checksum already differed keeps its own, so a change the engine
        did not make still reads as a violation. Every check waits meanwhile."""
        mine = self.box(run)
        tree = mine.trees.get(repo)
        if tree is None:
            return write()
        with GITDIR_LOCK:
            # The digest each box checks (`Toolbox.tree_digest`): it leaves out what the engine
            # writes there for itself, so most of the engine's writes change nothing. One still
            # does, and is why the carry stays: a working copy that existed before its run, with
            # a `config.worktree` holding something of the operator's, is counted, and the
            # engine's `core.excludesFile` write into it, or the removal of that working copy,
            # changes the digest every box on the repository holds
            # (`test_an_operators_worktree_config_is_carried_past_the_engines_write`).
            before = mine.tree_digest(tree["common"])
            try:
                return write()
            finally:
                after = mine.tree_digest(tree["common"])
                if after != before:
                    for other in self.all_runs():
                        try:
                            box = self.box(other)
                        except (OSError, ValueError, KeyError):
                            continue        # a run whose toolbox is gone checks nothing
                        # A box that has not yet seen a working copy made since reads the same
                        # (`exec_safety.gitdir_changes`, REQ-726 BR-6).
                        held = [t for t in box.trees.values()
                                if t["common"] == tree["common"]
                                and not es.gitdir_changes(t["digest"], before)]
                        for entry in held:
                            entry["digest"] = after
                        if held:
                            box.save()

    def _hide(self, run, wc, manifest, where):
        """BR-17, after each render: the render in ``wc`` hidden from git, best effort
        (``exec_surfaces.hide``). The run record keeps, per working copy under ``hidden``, the
        blob oids recorded at launch and what was hidden, which restoring needs. The excludes
        file is the run directory's, outside the working copy. A refusal is :class:`Refused`."""
        box = self.box(run)
        repo = self._repo_of(run, wc)
        record = run.doc.setdefault("hidden", {}).setdefault(wc, {})
        excludes = run.file("excludes-%s" % hashlib.sha256(wc.encode("utf-8")).hexdigest()[:12])
        try:
            # The run record is saved before each git write the hiding makes, so a supervisor
            # that dies after one leaves a record that names it for the restore.
            esf.hide(box, repo, wc, manifest, record, excludes, self.environ,
                     lambda write: self._gitdir_write(run, repo, write),
                     checkpoint=lambda _record: run.save())
        except (esf.SurfaceRefused, OSError) as exc:
            raise Refused("harness %s: the %s is refused: hiding the render from git in %s: %s"
                          % (self.adapter(run).name, where, wc, exc))
        box.log("exec_paths_hidden", [self.adapter(run).name, wc], wc, None,
                detail={"skipWorktree": record["skipWorktree"], "untracked": record["untracked"],
                        "excludesFile": record.get("excludesFile"), "where": where})

    def restore_surfaces(self, run, wcs=None):
        """BR-17: each working copy in ``wcs`` (by default every one the run hid a render in)
        back to what it was at launch, from the blob oids the run record holds, never HEAD
        (``exec_surfaces.restore``). Called before the final push and at cleanup, and where a
        run ends with its working copy left to a person (rejected, aborted, failed). A path that
        cannot be restored is a note on the run, and nothing stops. A run that hid nothing
        (every flags-only adapter, BR-1) does nothing here."""
        records = run.doc.get("hidden") or {}
        if not records:
            return
        box = self.box(run)
        for wc in sorted(records):
            if wcs is not None and wc not in wcs:
                continue
            repo = self._repo_of(run, wc)
            try:
                done = esf.restore(box, repo, wc, records[wc], run.file("restore"),
                                   lambda write: self._gitdir_write(run, repo, write))
            except (esf.SurfaceRefused, OSError, es.RuleBViolation) as exc:
                done = {"restored": [], "removed": [], "unmarked": [], "problems": [str(exc)]}
            for problem in done["problems"]:
                run.doc.setdefault("notes", []).append(
                    "restoring %s after the run: %s (REQ-662 BR-17)" % (wc, problem))
            if any(done.values()):
                box.log("exec_paths_restored", [self.adapter(run).name, wc], wc, None,
                        detail=done)
        run.save()

    def _argv(self, run, log_name, resume=None, wc=None, branch=None, write_roots=None,
              add_dir=None, operator=None):
        """The launch argv, or with ``resume`` the resume argv, filled from the adapter's
        templates and checked closed-world (REQ-662 ADR-7). ``log_name`` is the launch's stdout
        file, which names its ``{last_message}`` file. Without ``write_roots``, every repo's
        working copy, and nothing else, is writable (BUG-265). ``operator`` defaults to the
        run's --harness-flag tokens."""
        adapter = self.adapter(run)
        branch = branch or run.doc["branch"]
        if write_roots is None:
            write_roots = [spec["workingCopy"] for spec in run.doc["repos"].values()]
            write_roots += [add_dir] if add_dir else []
        allow, deny = adapter.tiers(branch, run.doc["config"]["allow_extra"],
                                    write_roots=write_roots,
                                    read_roots=[os.path.realpath(self.toolkit)],
                                    result=ev.read_result(adapter, self.toolkit),
                                    launcher=self._launcher(run, adapter))
        # Isolated like the close-out (BR-25): the tiers are the whole policy (BUG-260).
        settings = run.file("settings.json")
        el.atomic_json(settings, adapter.settings_document(allow, deny))
        last = run.last_message(log_name)
        if os.path.lexists(last):
            os.unlink(last)         # never read an earlier launch's message as this one's
        values = {"worktree": wc or run.wc, "last_message": last, "branch": branch}
        return adapter.launch_argv(run.doc["binary"], allow, deny, resume=resume,
                                   extra=run.doc["flags"] if operator is None else operator,
                                   add_dir=add_dir, settings=settings, values=values)

    @staticmethod
    def _launcher(run, adapter):
        """The run's fence-runner launcher (``runnerLauncher``, chosen at its preparation) on an
        adapter declaring ``fence_runner_launcher: temp``, else None. Such an adapter's run
        whose record names none is :class:`exec_adapter.ExecRefused`: its allow would name a
        runner the harness refuses to touch (copilot-exec-manual.md fact 3)."""
        if adapter.fence_runner_launcher != "temp":
            return None
        path = run.doc.get("runnerLauncher")
        if not path:
            raise ea.ExecRefused("harness %s reaches the fence runner through a launcher under "
                                 "the temp directory, and this run's record names none: nothing "
                                 "is launched" % adapter.name)
        return path

    def _write_launcher(self, run, child_env):
        """Before every launch, relaunch, resume and close-out launch, beside the launch record:
        on an adapter declaring ``fence_runner_launcher: temp``, the run's launcher written at
        the path its record and every prompt of the run name, to exec the runner
        :meth:`ExecAdapter.fence_runner` vets now (``exec_adapter.write_launcher``). Written
        whole each time, so a resume a later engine invocation makes finds it, and one a session
        rewrote in an earlier launch is the engine's again. A failure is :class:`Refused`, and
        nothing is launched. Any other adapter writes nothing."""
        adapter = self.adapter(run)
        try:
            launcher = self._launcher(run, adapter)
            if launcher is None:
                return
            ea.write_launcher(launcher, adapter.fence_runner(), child_env,
                              launcher_avoid(run.doc, self.toolkit))
        except (ea.ExecRefused, OSError) as exc:
            raise Refused("the fence runner's launcher could not be written: %s" % exc)
        self.box(run).log("runner_launcher_written", [launcher], None, 0)

    def _remove_launcher(self, run):
        """The run's launcher gone, with its launch record, at every end of a launch (the
        callers of :meth:`_remove_launch_record`): present only while a harness of the run
        runs. Never raises: one that cannot be removed (a session made its folder another
        mode, or a link) is a note, once however many ends of the launch meet it, and the next
        launch's write refuses that folder (``exec_adapter.write_launcher``)."""
        path = run.doc.get("runnerLauncher")
        if not path or not os.path.lexists(os.path.dirname(path)):
            return
        if not ea.remove_launcher(path):
            note = "the fence runner's launcher could not be removed: %s" % path
            notes = run.doc.setdefault("notes", [])
            if note not in notes:
                notes.append(note)
            return
        try:
            self.box(run).log("runner_launcher_removed", [path], None, 0)
        except (OSError, ValueError, KeyError):
            pass

    def _child_env(self, run):
        adapter = self.adapter(run)
        token = None
        if not run.doc["sharedCredentials"]:
            var = str(run.doc["config"]["child_gh_token"])
            token = self.environ.get(var)
            if not token:
                raise Refused("%s is not set in this shell, and the child's token comes from it"
                              % var)
            # The pre-flight's check again, for a relaunch, resume or close-out an invocation
            # makes later: a classic token set since then gets the same named refusal before
            # anything starts, not a failure at the harness's authentication (ADR-21).
            why = login_token_refusal(adapter, token, var)
            if why:
                raise Refused(why)
        env = adapter.child_env(self.environ, run.req, token, run.file("gh-empty"),
                                run.doc["sharedCredentials"])
        env[RUN_TAG_ENV] = run_tag(run.path)
        if ha.sandboxes_unmatched(adapter.adapter):
            # `fence-run show` gives a file the prompt's sandbox wording (REQ-726 TASK-302).
            env[ep.SANDBOX_ENV] = "sandbox"
            # The session's own git repacks nothing: its commit's automatic gc would rewrite
            # the object store the engine checks after the launch (REQ-726 Phase 5). Appended
            # to whatever the environment already pins.
            count = env.get("GIT_CONFIG_COUNT") or "0"
            index = int(count) if count.isdigit() else 0
            for key, value in sr.MAINTENANCE_PINS:
                env["GIT_CONFIG_KEY_%d" % index] = key
                env["GIT_CONFIG_VALUE_%d" % index] = value
                index += 1
            env["GIT_CONFIG_COUNT"] = str(index)
        return env

    @staticmethod
    def _fetched(run):
        """Whether the engine's fetch before the launch now starting succeeded, as the prompt
        must say (``exec_prompt.ENGINE_FETCH_FAILED_NOTE``): only a recorded failure is not."""
        return run.doc.get("integrationFetch") != "failed"

    def _fetch_for_launch(self, run):
        """REQ-726 TASK-302, BR-10: on a harness that sandboxes what no rule matches, the
        session's own `git fetch` runs in the sandbox, which has no network and cannot write
        `FETCH_HEAD`, so before each pipeline launch and relaunch the engine fetches, in each
        repo of the run from that repo's own path, its integration branch
        (``integrationBranches[<repo id>]``, else ``integrationBranch``), with the toolbox's
        pinned git environment, and the prompt says so in place of the fetch
        (``exec_prompt.SANDBOX_PAIRS``). A fetch that fails is logged
        ``integration_fetch_failed`` and the launch goes on with the ref as it stands, as it
        did with a stale ref before, and its prompt says the fetch failed: the outcome is kept
        in ``integrationFetch`` (``ok`` or ``failed``) before the prompt is final, so the
        prompt never says the engine fetched when it did not (REQ-726 Phase 5, LESSON-920). A
        toolbox check that fails is recorded as the violation it is and refuses the launch.
        Any other harness gets no call."""
        if not ha.sandboxes_unmatched(self.adapter(run).adapter):
            return
        box = self.box(run)
        ibs = run.doc.get("integrationBranches") or {}
        failed = False
        for rid, spec in run.doc["repos"].items():
            ib = ibs.get(rid) or run.doc["integrationBranch"]
            try:
                res = box.git(spec["path"], ["fetch", "origin",
                                             "+refs/heads/%s:refs/remotes/origin/%s" % (ib, ib)])
            except es.RuleBViolation as exc:
                run.violation(str(exc))
                raise Refused("%s: the integration fetch in %s: %s" % (PROTOCOL, spec["path"],
                                                                        exc))
            except es.SafetyError as exc:
                raise Refused("the integration fetch in %s: %s" % (spec["path"], exc))
            except (OSError, ValueError) as exc:
                box.log("integration_fetch_failed", [ib], spec["path"], None,
                        detail={"error": type(exc).__name__})
                failed = True
                continue
            if res.returncode != 0:
                box.log("integration_fetch_failed", [ib], spec["path"], res.returncode,
                        detail={"stderr": res.stderr.strip()[:300]})
                failed = True
        run.doc["integrationFetch"] = "failed" if failed else "ok"
        run.save()

    # ---- REQ-726 ADR-1, BR-3: where a session's commit runs ------------------------------------
    def _session_git(self, adapter, box, cwd, args, stdin=None):
        """``git <args>`` in ``cwd`` as the session's own `git commit` reads its config: the
        toolbox's git binary, the environment the harness is handed (``exec.env_passthrough``,
        no ``GIT_*`` variable), with nothing pinned but ``core.fsmonitor``, so the operator's
        user and system config and the repository's own are what git reads. A read, logged
        ``session_git_read``; the toolbox's own pins would hide the very keys it reads."""
        env = {k: self.environ[k] for k in adapter.block.get("env_passthrough") or []
               if k in self.environ and not k.startswith("GIT_")}
        env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor",
                    "GIT_CONFIG_VALUE_0": "false", "GIT_TERMINAL_PROMPT": "0"})
        argv = [box.tools["git"], "-C", cwd] + list(args)
        try:
            res = subprocess.run(argv, input=stdin if stdin is not None else "",
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 universal_newlines=True, env=env, timeout=SESSION_GIT_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            raise Refused("git could not read %s's config for the commit pre-flight: %s"
                          % (cwd, type(exc).__name__))
        box.log("session_git_read", argv, cwd, res.returncode)
        return res

    def _sandbox_commit(self, adapter, box, targets, branch, run=None):
        """REQ-726 ADR-1, BR-3, OQ-9: whether a commit of ``branch`` in each of ``targets``
        (``(repo, working copy)`` pairs; the working copy None before it exists, when the repo
        itself is read) can run inside the harness's sandbox. ``(record, roots)``:

        * ``record`` is ``{"mode": "roots", "reason": None, "detail": None}``, or
          ``{"mode": "exits", "reason": <one of the five>, "detail": <what was found>}``, or
          None on an adapter that does not sandbox what no rule matches;
        * ``roots`` maps each working copy to its ADR-1 roots (``sandbox_roots``), resolved
          from the toolbox's pinned ``git rev-parse`` and real paths, in mode ``roots`` only.

        The commit commands stay exits (mode ``exits``) when the adapter declares no
        ``exec.sandbox_write``; when the branch ref is not one loose file under the common
        directory (a packed ref, another ref store, a link), because no root can name it; when
        ``commit.gpgsign`` is true in the working copy's effective config; when an executable
        hook a commit runs (:data:`COMMIT_HOOKS`) is in its effective hooks path; or when a
        tracked file takes a filter driver whose ``clean`` or ``process`` program is set in its
        effective config, since that program runs inside the sandbox with each `git add`
        (:meth:`_filtered_path`, REQ-726 Phase 5). The first that holds is the reason. Git that
        cannot answer, or a path a root cannot hold (a newline, a quote), refuses, and so does a
        toolbox check that fails, recorded on ``run`` (when there is one yet) as the violation
        it is (REQ-726 Phase 5)."""
        if not ha.sandboxes_unmatched(adapter.adapter):
            return None, {}

        def box_git(repo, args, cwd=None):
            try:
                return box.git(repo, args, cwd=cwd)
            except es.RuleBViolation as exc:
                if run is not None:
                    run.violation(str(exc))
                raise Refused("%s: the commit pre-flight in %s: %s" % (PROTOCOL, cwd or repo, exc))
            except es.SafetyError as exc:
                raise Refused("the commit pre-flight in %s: %s" % (cwd or repo, exc))

        def falls_back(reason, detail):
            return {"mode": "exits", "reason": reason, "detail": detail}, {}
        if not isinstance(adapter.block.get("sandbox_write"), dict):
            return falls_back(NO_DECLARATION, "harness %s declares no exec.sandbox_write"
                              % adapter.name)
        roots = {}
        for repo, wc in targets:
            where = wc or repo
            dirs = box_git(repo, ["rev-parse", "--path-format=absolute", "--git-dir",
                                  "--git-common-dir"], cwd=where)
            lines = dirs.stdout.split("\n")
            lines = lines[:-1] if lines and lines[-1] == "" else lines
            if dirs.returncode != 0 or len(lines) != 2:
                raise Refused("git cannot read the git directories of %s for the commit "
                              "pre-flight: %s" % (where, (dirs.stderr.strip() or "no answer")
                                                  [:200]))
            admin, common = (os.path.realpath(p) for p in lines)
            ref = os.path.join(common, "refs", "heads", *branch.split("/"))
            if wc is None:
                # Before the working copy exists its branch may not either; a new one is made
                # loose, and each launch reads the ref again.
                known = box_git(repo, ["rev-parse", "--verify", "-q",
                                       "refs/heads/%s" % branch]).returncode == 0
            else:
                known = True
            try:
                loose = known and stat.S_ISREG(os.lstat(ref).st_mode)
            except OSError:
                loose = False
            if known and not loose:
                return falls_back(REF_NOT_LOOSE, "refs/heads/%s is not a loose file under %s, "
                                  "so no writable root can name it" % (branch, common))
            sign = self._session_git(adapter, box, where,
                                     ["config", "--type=bool", "--get", "commit.gpgsign"])
            if sign.returncode not in (0, 1):
                raise Refused("git cannot read commit.gpgsign in %s for the commit pre-flight: "
                              "%s" % (where, sign.stderr.strip()[:200]))
            if sign.returncode == 0 and sign.stdout.strip() == "true":
                return falls_back(SIGNED, "commit.gpgsign is true in %s's git config" % where)
            hooks = self._session_git(adapter, box, where, ["rev-parse", "--path-format=absolute",
                                                            "--git-path", "hooks"])
            folder = hooks.stdout.strip()
            if hooks.returncode != 0 or not os.path.isabs(folder) or "\n" in folder:
                raise Refused("git cannot name the hooks path of %s for the commit pre-flight: "
                              "%s" % (where, hooks.stderr.strip()[:200]))
            for name in COMMIT_HOOKS:
                hook = os.path.join(folder, name)
                if os.path.isfile(hook) and os.access(hook, os.X_OK):
                    return falls_back(HOOKED, "the %s hook %s is executable" % (name, hook))
            filtered = self._filtered_path(adapter, box, where)
            if filtered:
                return falls_back(FILTERED, "%s is set in %s's git config and %s takes that "
                                  "filter, whose program runs with each `git add` and may write "
                                  "where the sandbox does not let it (git-lfs writes under the "
                                  "common git directory)" % filtered)
            if wc is not None:
                try:
                    # The adapter's own declaration, which the loader holds to ADR-1's list
                    # (REQ-726 Phase 5): one source of truth for what is rendered.
                    roots[wc] = sr.sandbox_commit_roots(admin, common, branch,
                                                        adapter.block["sandbox_write"]["roots"])
                except sr.RootsError as exc:
                    raise Refused("the commit roots of %s cannot be named: %s" % (wc, exc))
        return {"mode": "roots", "reason": None, "detail": None}, roots

    def _filtered_path(self, adapter, box, where):
        """``(key, where, path)`` when a file the repository at ``where`` tracks takes a filter
        driver whose ``clean`` or ``process`` program is set in its effective config (REQ-726
        Phase 5): the commit's `git add` runs that program inside the sandbox, and git-lfs's
        writes under the common directory fail there. A driver that is configured (as a user's
        `git lfs install` does for every repository) but that no tracked file takes runs for
        nothing, and is not a reason; nor is a file that takes no driver. Git that cannot
        answer refuses."""
        found = self._session_git(adapter, box, where, [
            "config", "--get-regexp", r"^filter\..+\.(clean|process)$"])
        if found.returncode not in (0, 1):
            raise Refused("git cannot read the filters of %s for the commit pre-flight: %s"
                          % (where, found.stderr.strip()[:200]))
        drivers = {}
        for line in found.stdout.splitlines() if found.returncode == 0 else []:
            key = line.split(" ", 1)[0]
            drivers.setdefault(key[len("filter."):].rsplit(".", 1)[0], key)
        if not drivers:
            return None
        files = self._session_git(adapter, box, where, ["ls-files", "-z"])
        attrs = self._session_git(adapter, box, where, ["check-attr", "--stdin", "-z", "filter"],
                                  stdin=files.stdout) if files.returncode == 0 else files
        if attrs.returncode != 0:
            raise Refused("git cannot read the filter attributes of %s for the commit "
                          "pre-flight: %s" % (where, attrs.stderr.strip()[:200]))
        fields = attrs.stdout.split("\0")
        for path, _attr, value in zip(fields[0::3], fields[1::3], fields[2::3]):
            if value in drivers:
                return drivers[value], where, path
        return None

    def _record_sandbox_commit(self, run, commit, where):
        """``commit`` (:meth:`_sandbox_commit`) as the run's ``exec.sandboxCommit``, logged
        ``sandbox_commit``. A fall-back not recorded before, the reason included, is said in its
        one line; one the run already said is not said again."""
        before = run.exec.get("sandboxCommit") or {}
        run.exec["sandboxCommit"] = commit
        self.box(run).log("sandbox_commit", [commit["mode"]], None, 0,
                          detail=dict(commit, where=where))
        if commit["mode"] == "exits" and (before.get("mode"), before.get("reason")) != \
                (commit["mode"], commit["reason"]):
            self.say(SANDBOX_COMMIT_LINE % (run.req, commit["reason"], commit["detail"]))

    def _judged(self, adapter, run):
        """The adapter the verdict reads for ``run``: its own, or, for a run whose commit
        commands are exits (``exec.sandboxCommit`` mode ``exits``), the same with those exits in
        its block, so `worktree` stands on the variant whose commit runs under an allow
        (REQ-726 BR-3, BR-7)."""
        commit = (run.exec.get("sandboxCommit") or {}) if run is not None else {}
        if commit.get("mode") != "exits":
            return adapter
        block = dict(adapter.block)
        block["exits"] = list(block.get("exits") or []) + [dict(e) for e in FALLBACK_EXITS]
        return dict(adapter.adapter, exec=block)

    # ---- REQ-726 ADR-6: the launch record the runner holds every fence to ---------------------
    def _launch_record_path(self, run):
        return lr.record_path(lr.home_for(self.environ), run_tag(run.path))

    def _write_launch_record(self, run, working_copy, child_env=None):
        """Before a launch, a relaunch, a resume or a close-out launch in ``working_copy``: the
        run's launch record, replaced whole (REQ-726 ADR-6). It holds every working copy the
        launch hands the harness (the run's own, every repo's, or the close-out's alone), each
        with its real path and its administrative and common directories and branch as the
        toolbox's pinned git reads them, and each key of ``launch_record.CONFIG_KEYS`` with its
        effective value and origin as the runner will read them: under the runner's own pinned
        git environment for this child (``fence_run.git_env`` of ``child_env``), which is what
        makes a value set before the launch compare equal at a fence. Written for every
        adapter, because the runner cannot tell which harness called it. A failure is
        :class:`Refused`, and nothing is launched; a toolbox check that fails is also recorded
        as the violation it is.

        A working copy keeps the entry its first launch recorded (:data:`LAUNCH_BASELINE`, a
        file of the run directory beside the run record, which holds the system config's and
        the git binary's paths and so is kept out of ``run.json``): a relaunch, a resume and an
        engine relaunch write that entry again, never one
        read from the repository as a session left it, so a key a session changed during an
        earlier launch is refused at the next launch's first fence, naming it (REQ-726 BR-16:
        "as recorded before the session started"). On a harness that sandboxes what no rule
        matches, a record the sandbox could write is refused here, before it is written
        (:meth:`_exposure`).

        The kept entry is never taken again, but it is compared with a fresh read, as the
        runner will read it at the next fence (:meth:`_kept_entry_differs`): a key that differs
        is one :data:`LAUNCH_BASELINE_NOTE` line, so an operator who changed it outside the
        session while the run waited learns why every fence is refused and what to do."""
        env = child_env if child_env is not None else self._child_env(run)
        tag = env.get(RUN_TAG_ENV) or ""
        wcs = self._working_copies(run) if working_copy == run.wc else [working_copy]
        box = self.box(run)
        baseline = el.read_json(run.file(LAUNCH_BASELINE), {})
        baseline = baseline if isinstance(baseline, dict) else {}
        fresh = False
        entries = []
        differs = []
        try:
            path = lr.record_path(lr.home_for(self.environ), tag)
            self._exposure(run, path)
            for wc in wcs:
                known = baseline.get(os.path.realpath(wc))
                if isinstance(known, dict):
                    entries.append(known)
                    differs += [k for k in self._kept_entry_differs(known, env)
                                if k not in differs]
                    continue
                repo = self._repo_of(run, wc)
                dirs = box.git(repo, ["rev-parse", "--path-format=absolute", "--absolute-git-dir",
                                      "--git-common-dir", "--show-toplevel"], cwd=wc)
                lines = dirs.stdout.splitlines()
                if dirs.returncode != 0 or len(lines) != 3:
                    raise lr.RecordError("git cannot read the git directories of %s: %s"
                                         % (wc, dirs.stderr.strip()[:200]))
                branch = box.git(repo, ["symbolic-ref", "--quiet", "--short", "HEAD"], cwd=wc)
                entry = lr.working_copy_entry(lines[2], lines[0], lines[1],
                                              branch.stdout.strip(), fr.git_env(env))
                entries.append(entry)
                baseline[os.path.realpath(wc)] = entry
                fresh = True
            if fresh:
                el.atomic_json(run.file(LAUNCH_BASELINE), baseline)
            lr.write(path, {"version": lr.VERSION, "tag": tag, "req": run.req,
                            "writtenAt": el.now(), "workingCopies": entries})
        except es.RuleBViolation as exc:
            run.violation(str(exc))
            raise Refused("%s: the launch record for %s: %s" % (PROTOCOL, working_copy, exc))
        except (lr.RecordError, es.SafetyError, OSError, ValueError) as exc:
            raise Refused("the launch record for %s could not be written: %s"
                          % (working_copy, exc))
        box.log("launch_record_written", [path], working_copy, 0,
                detail={"workingCopies": [e["path"] for e in entries],
                        "keys": sorted({row[0] for e in entries for row in e["config"]})})
        if differs:
            names = ", ".join(lr.shown(key, 200) for key in differs[:5])
            more = " and %d more" % (len(differs) - 5) if len(differs) > 5 else ""
            line = LAUNCH_BASELINE_NOTE % (run.req, names + more)
            run.doc.setdefault("notes", []).append(line)
            box.log("launch_baseline_kept", [run.req], working_copy, 0,
                    detail={"changed": [lr.shown(key, 200) for key in differs]})
            self.say(line)

    @staticmethod
    def _kept_entry_differs(entry, child_env):
        """The keys of ``launch_record.CONFIG_KEYS`` whose value in the kept first-launch
        ``entry`` differs from a read now, made as the runner makes its own at a fence: the
        runner's pinned git environment for this child, the recorded git directories and the
        recorded git binary (``launch_record.changed_keys``). None when the config cannot be
        read; the runner says so itself at the fence."""
        try:
            now = lr.read_config(entry["path"], dict(fr.git_env(child_env),
                                                     **lr.git_dirs_env(entry)),
                                 git=lr.record_git(entry))
            return lr.changed_keys(entry.get("config") or [], now)
        except (lr.RecordError, KeyError, TypeError, ValueError):
            return []

    def _anchor_problem(self, adapter, record_dir, working_copies, rendered=()):
        """REQ-726 BR-13, Phase 5: on a harness that sandboxes what no rule matches, why the
        home directory (what the runner's sandbox check reads, ADR-5) or the launch record's
        directory (ADR-6) lies where a sandboxed command can write, else None: under a temp
        root (``$TMPDIR`` as the harness is handed it, ``launch_record.TEMP_ROOTS``), a working
        copy, or a commit root the engine renders (``rendered``; at the pre-flight, each
        repository's common git directory, which holds them all). Every path by its real
        path. Any other harness: None."""
        if not ha.sandboxes_unmatched(adapter.adapter):
            return None
        roots = lr.temp_roots(self.environ)
        roots += [("a working copy of the run", wc) for wc in working_copies]
        roots += [("where the commit roots are", root) for root in rendered]
        home = self.environ.get("HOME") or ""
        for what, path in (("the home directory", home),
                           ("the launch record's directory", record_dir)):
            if not path.startswith("/"):
                continue
            hit = lr.exposed(path, roots)
            if hit:
                return ("harness %s runs what no rule matches in a sandbox that can write %s "
                        "(%s), and %s %s lies there: the runner's sandbox check and the launch "
                        "record must stand where no sandboxed command can write, so nothing is "
                        "launched (REQ-726 BR-13)" % (adapter.name, hit[0], hit[1], what,
                                                      os.path.realpath(path)))
        return None

    def _exposure(self, run, path):
        """Before each launch record is written: :meth:`_anchor_problem` for the run's working
        copies, the close-out's included, and the commit roots last rendered for each, as
        :class:`Refused`."""
        wcs = self._working_copies(run) + [p for p in [run.doc.get("closeOutWorkingCopy")] if p]
        rendered = [root for roots in (run.doc.get("sandboxRoots") or {}).values()
                    for root in roots or []]
        why = self._anchor_problem(self.adapter(run), os.path.dirname(path), wcs, rendered)
        if why:
            raise Refused(why)

    def _remove_launch_record(self, run):
        """The run's launch record gone (REQ-726 ADR-6): at every end of a launch the trust
        revoke marks, every terminal, abort and cleanup path among them. Never raises: a record
        that cannot be removed is a note, and the next write replaces it whole."""
        try:
            removed = lr.remove(self._launch_record_path(run))
        except (lr.RecordError, OSError) as exc:
            run.doc.setdefault("notes", []).append("the launch record could not be removed: %s"
                                                   % exc)
            return
        if removed:
            try:
                self.box(run).log("launch_record_removed", [run.req], None, 0)
            except (OSError, ValueError, KeyError):
                pass

    def _object_commons(self, run):
        """Each common git directory a launch of ``run`` hands the harness a working copy of:
        every repo's, the primary's holding the close-out's."""
        box = self.box(run)
        out = []
        for spec in run.doc["repos"].values():
            tree = box.trees.get(spec["path"])
            out.append(tree["common"] if tree else box.common_dir(spec["path"]))
        return out

    def _object_store_hits(self, run, halt=True):
        """After a launch: the object store against what it held when the launch started
        (REQ-726 Phase 5), as the text of the Rule B violation it is, or none. A sandboxed
        command can write ``{common}/objects`` (ADR-1), so an object replaced in place, an
        alternate, or a pack that does not verify is found here. After a pipeline launch it
        stops the run's tree as a changed common gitdir does (``Toolbox.check_objects``); after
        the close-out (``halt`` False) the merge stands and the cleanup still runs, so it is
        recorded as the surface checks record theirs, and the close-out fails. A clean check
        keeps the reading it saw, which the next launch holds the store to (:meth:`_spawn`)."""
        box = self.box(run)
        if halt:
            try:
                box.check_objects(run.file(OBJECT_STORE))
            except es.RuleBViolation as exc:
                return [str(exc)]
            return []
        texts = box.object_problems(run.file(OBJECT_STORE), keep=True)
        for text in texts:
            box.log("protocol_violation", [text], "", None)
            run.violation(text)
        return texts

    def _store_changed(self, run, texts, halt):
        """What the chained check found before a launch (``Toolbox.snapshot_objects``),
        recorded as :meth:`_object_store_hits` records the exit check's: before a pipeline
        launch it stops the run's tree (``halt``), before the close-out's it is logged and the
        close-out fails. The :class:`StoreChanged` to raise, naming it."""
        box = self.box(run)
        text = "; ".join(texts)
        if halt:
            try:
                box.violate(text)
            except es.RuleBViolation:
                pass
            run.violation(text)
        else:
            for one in texts:
                box.log("protocol_violation", [one], "", None)
                run.violation(one)
        return StoreChanged("%s: %s" % (PROTOCOL, text))

    def _spawn(self, run, argv, prompt, cwd, stem):
        """Start the harness for one launch. The close-out's (``stem`` ``close-out``) object
        store violation fails the close-out and stops nothing else; a pipeline launch's stops
        the run's tree."""
        env = self._child_env(run)
        # The record first, under the same child environment: no harness exists without one
        # (REQ-726 ADR-6). The runner's launcher with it, where the adapter calls the runner
        # through one: the path the argv's allow names exists before the harness does.
        self._write_launch_record(run, cwd, env)
        self._write_launcher(run, env)
        box = self.box(run)
        if ha.sandboxes_unmatched(self.adapter(run).adapter):
            # What the object store holds as the harness starts, for the check at its exit:
            # on a harness whose sandbox the commit roots open `{common}/objects` to, and whose
            # session's git is pinned to repack nothing (`_child_env`). Held first to what the
            # engine last read, the last launch's exit check's reading, so a change made after
            # that check by a process the sweep missed is found here, before anything else
            # starts (REQ-726 Phase 5).
            try:
                texts = box.snapshot_objects(run.file(OBJECT_STORE), self._object_commons(run))
            except (OSError, ValueError, es.SafetyError) as exc:
                raise Refused("the object store could not be recorded before the launch: %s"
                              % exc)
            if texts:
                raise self._store_changed(run, texts, halt=stem != "close-out")
        box.log("exec_launch", argv, cwd, None)
        with open(run.file(stem + ".json"), "wb") as out, \
                open(run.file(stem + ".stderr.log"), "wb") as err, \
                open(prompt, "rb") as stdin:
            return subprocess.Popen(argv, stdin=stdin, stdout=out, stderr=err, cwd=cwd, env=env,
                                    start_new_session=True)

    # ---- REQ-662 BR-11: the verdict at every launch, at the close-out and at approve ---------
    def _gate(self, adapter, binary, where, run=None, allow_unverified=False, invocation=None):
        """The adapter's verdict now (``exec_verify.verdict``). Unverified is refused, naming
        each problem, unless ``allow_unverified`` and ``where`` is a launch; then the launch
        goes on with one loud line, and the run record keeps ``invocation`` (by default this
        one), which the halt copies into the ledger. ``approve`` never honours it.

        ``allow_unverified`` is what the invocation making this launch received: `run`'s flag
        for its own pre-flight and starts, an `answer`'s for its relaunch, and nothing for the
        close-out or a relaunch an `approve` drains (REQ-662 BR-18). A flag this supervisor's
        `run` received never reaches a launch another invocation asks for."""
        judged = self._judged(adapter, run)
        # Looked up as the adapter declares (REQ-662 ADR-12), so the gate reads the version the
        # launch runs, the one detect and doctor report, in the environment a launch's child
        # gets (:meth:`_lookup_env`).
        installed = ev.installed_version(binary, self._lookup_env(adapter), adapter)
        verdict = ev.verdict(judged, ev.read_result(judged, self.toolkit), installed)
        self.verdicts[adapter.name] = verdict
        if run is not None:
            # The version this verdict was made for, which the launch it admits is held to by
            # its own session record (REQ-738 BR-4). Stored, so an exit read by a later
            # supervisor compares with what this gate read.
            run.exec["checkedVersion"] = installed
            run.save()
        if verdict.verified:
            return verdict
        if where == "approve" or not allow_unverified:
            hint = {"approve": "--allow-unverified covers launches only, never approve",
                    "relaunch": "`echo '<token>' | adlc sprint-exec answer <REQ> '<reply>' "
                                "--allow-unverified`, the answer token from the dashboard on "
                                "its standard input, relaunches it anyway",
                    "close-out": "--allow-unverified does not reach the close-out"}.get(
                where, "`adlc sprint-exec run --allow-unverified` launches it anyway")
            raise Refused("harness %s is unverified, so the %s is refused (REQ-662 BR-11): %s; %s"
                          % (adapter.name, where, verdict.summary(), hint))
        if run is not None:
            self.say("WARNING: --allow-unverified: %s %s on harness %s, which is UNVERIFIED: %s"
                     % (run.req, where, adapter.name, ", ".join(verdict.subjects)))
            run.doc.setdefault("allowUnverified", []).append(
                el.allow_unverified_entry(invocation or self.invocation, where,
                                          verdict.subjects))
            run.save()
        return verdict

    def _lookup_env(self, adapter):
        """The environment the gate's version lookup runs in: what a launch's child takes of
        this one (the adapter's ``env_passthrough`` and ``auth_env``) and its ``env_set``, as
        :meth:`ExecAdapter.child_env` builds the child's, and never the rest of the operator's
        shell, where a variable the launch never gets (a ``COPILOT_HOME``, say) could point the
        lookup at another install than the launch runs (REQ-662 ADR-12). The lookup sets
        ``version_lookup.env`` over it itself."""
        block = adapter.block
        names = list(block.get("env_passthrough") or []) + list(block.get("auth_env") or [])
        env = {name: self.environ[name] for name in names if name in self.environ}
        env.update({name: value for name, value in (block.get("env_set") or {}).items()
                    if not ha.engine_env(name)})
        return env

    def _regate(self, run, mode, where, allow_unverified=False, invocation=None):
        """REQ-726 Phase 5: the verdict again (:meth:`_gate`), when :meth:`prepare_surfaces`
        decided this launch's sandbox commit mode differently from ``mode``, the one the gate
        before it judged (``_judged`` reads the run's recorded mode). A working copy that
        falls back to the commit exits stands on ``root-is-worktree``, the roots on
        ``sandboxed-commit``, so a launch is judged with the mode it runs under. A refusal is
        :class:`Refused`, as the gate's own."""
        if _commit_mode(run) != mode:
            self._gate(self.adapter(run), run.doc["binary"], where, run, allow_unverified,
                       invocation)

    def spawn(self, run):
        try:
            # A pending start is the `run` invocation's own launch: its flag, and no other.
            self._gate(self.adapter(run), run.doc["binary"], "launch", run,
                       self.allow_unverified)
        except Refused as exc:
            # The verdict changed after the pre-flight: this REQ starts nothing.
            self._terminal(run, "failed", "setup-error", {}, note=str(exc))
            return
        try:
            box = self.box(run)
            for rid, spec in run.doc["repos"].items():
                self._make_worktree(box, spec["path"], spec["workingCopy"], run.doc["branch"],
                                    run.doc["integrationBranches"][rid])
            # prompt.txt was built at the pre-flight, before this launch's fetch and mode.
            basis = (_commit_mode(run), True)
            self._fetch_for_launch(run)
            self.prepare_surfaces(run, self._working_copies(run), run.doc["branch"], "launch")
            self._regate(run, basis[0], "launch", self.allow_unverified)
            self._prompt_follows_launch(run, "prompt.txt", basis)
        except (Refused, OSError) as exc:
            # This REQ starts nothing, and the supervisor goes on with the others.
            self.say("%s refused before launch: %s" % (run.req, exc))
            self._terminal(run, "failed", "setup-error", {}, note=str(exc))
            return
        try:
            self.grant_trust(run)
            self._launch_first(run, "prompt.txt")
        except (Refused, ea.ExecRefused, OSError) as exc:
            # The worktrees exist and trust may be granted: a grant the trust module refuses
            # (it wrote nothing), an argv the closed-world check refuses, or a harness that
            # cannot be started ends this REQ, its trust revoked and its render restored
            # (`_terminal`), and the supervisor goes on (REQ-662 BR-5, BR-16).
            why = self._start_failure(run, exc)
            self.say("%s refused at launch: %s" % (run.req, why))
            self._terminal(run, "failed", "setup-error", {}, note=why)

    def _start_failure(self, run, exc):
        """What a launch that did not start says: an ``OSError`` from starting the harness (its
        binary gone, or no longer executable, since the pre-flight) names the harness."""
        if isinstance(exc, OSError):
            return "harness %s could not be started: %s" % (self.adapter(run).name, exc)
        return str(exc)

    def _launch_first(self, run, prompt_name):
        launch = run.doc["launches"] + 1
        stem = "stdout" if launch == 1 else "stdout.%d" % launch
        try:
            argv = self._argv(run, stem + ".json")
        except ea.ExecRefused as exc:
            raise Refused(str(exc))
        run.doc["launches"] = launch
        # Taken before the harness starts: its session record must be written at or after it
        # (REQ-738 BR-3).
        started = time.time()
        proc = self._spawn(run, argv, run.file(prompt_name), run.wc, stem)
        self.children[run.req] = proc
        # `launchedAt` is this launch's start; `startedAt` stays the run's first (BUG-291).
        run.exec.update({"pid": proc.pid, "pidStart": None, "promptPath": prompt_name,
                         "logPath": stem + ".json", "exitCode": None, "exitClass": None,
                         "sessionId": None, "stalledAt": None, "launchedAt": el.now(),
                         "launchStarted": started})
        run.status = "running"
        run.save()
        # Saved with the pid first, so a nested launch finds it at once (REQ-662 BR-18).
        run.exec["pidStart"] = process_start(proc.pid)
        run.save()
        self.say("%s launched, pid %d, working copy %s" % (run.req, proc.pid, run.wc))

    def launch_batch(self, reqs, batch):
        """Prepare every REQ first, so a refusal starts no process."""
        prepared = []
        try:
            for req in reqs:
                prepared.append(self.prepare(req, batch))
        except Refused:
            for run in prepared:
                shutil.rmtree(run.path, ignore_errors=True)
                self.runs.pop(run.req, None)
            raise
        self.pending = prepared
        self.start_pending()

    def start_pending(self):
        while self.pending and len(self.children) < MAX_CONCURRENT:
            self.spawn(self.pending.pop(0))

    # ---- supervision -----------------------------------------------------------------
    def poll_once(self):
        """Reap what has exited, flag what has stalled. Never kills a live harness."""
        for req, proc in list(self.children.items()):
            rc = proc.poll()
            run = self.runs[req]
            if rc is None:
                self._stall_check(run)
                continue
            del self.children[req]
            if run.status in TERMINAL:
                continue
            self.on_exit(run, rc)
        for run in self.all_runs():
            if run.req not in self.children and run.status in ("running", "stalled") \
                    and run not in self.pending and not pid_alive(run.exec.get("pid")):
                # A harness that outlived its supervisor, or a run whose supervisor died
                # before its harness's pid was recorded: swept, and its trust revoked, by
                # `on_exit` (REQ-662 BR-5).
                self.on_exit(run, None)
        self.start_pending()

    def _stall_check(self, run):
        """Idle time runs from the later of the working copy's last state write and the start
        of the launch now at work (BUG-291). The state file alone is not enough: a run that
        waited two hours for its operator's `answer` holds a file two hours old, and its
        relaunched session read `stalled` on the first poll. A run record written before
        `launchedAt` existed falls back to `startedAt`, the run's first start."""
        limit = float(run.doc["config"]["stall_minutes"]) * 60
        launched = run.exec.get("launchedAt") or run.exec["startedAt"]
        stamp = calendar.timegm(time.strptime(launched, "%Y-%m-%dT%H:%M:%SZ"))
        try:
            stamp = max(stamp, os.stat(run.wc_state_path()).st_mtime)
        except OSError:
            pass
        idle = time.time() - stamp
        if idle > limit:
            if run.status != "stalled":
                run.status = "stalled"
                run.exec["stalledAt"] = el.now()
                run.save()
                self.say("%s stalled: no state write for %d minutes, pid %s alive"
                         % (run.req, idle // 60, run.exec["pid"]))
        elif run.status == "stalled":
            run.status = "running"
            run.save()

    def reap(self, run, pid):
        """After the leader exits: kill its group and sweep stragglers (ADR-2). With no pid
        recorded only the run's own stragglers are swept."""
        try:
            if pid:
                os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass
        unlisted = []

        def sweep():
            # Unknown is not none: a sweep that could not list processes holds the run for a
            # person, as a survivor does (BUG-340).
            try:
                return stragglers(run.req, run_tag(run.path))
            except SweepUnavailable as exc:
                unlisted[:] = ["unknown: the sweep could not list processes (%s)" % exc]
                return []
        deadline = time.time() + 2
        left = sweep()
        while left and time.time() < deadline:
            for other in left:
                try:
                    os.kill(other, signal.SIGTERM)
                except OSError:
                    pass
            time.sleep(0.1)
            left = sweep()
        for other in left:
            try:
                os.kill(other, signal.SIGKILL)
            except OSError:
                pass
        if left:
            time.sleep(0.2)
            left = sweep()
        try:
            if pid:
                os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass
        left = left + unlisted
        if left:
            run.doc.setdefault("notes", []).append("stragglers survived the sweep: %s" % left)
        return left

    @staticmethod
    def _read_text(path):
        """A file the harness wrote, or None when there is none. Read only after the reap."""
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return None

    def _read_result(self, run, name):
        """The launch's output, parsed by the adapter's declared format and source (REQ-662
        ADR-6): stdout from ``name``, and under ``source: file`` the ``{last_message}`` file
        that launch named. A missing file reads as nothing, which the parser reports."""
        adapter = self.adapter(run)
        last = None
        if adapter.output["source"] == "file":
            last = self._read_text(run.last_message(name))
        return adapter.parse_result(self._read_text(run.file(name)) or "", last)

    def _stderr_notice(self, run, stem):
        notice = self.adapter(run).block.get("trust_notice")
        if not notice:
            return None
        try:
            with open(run.file(stem), encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if notice in line:
                        return line.strip()[:200]
        except OSError:
            pass
        return None

    def on_exit(self, run, rc):
        """The harness is gone. Nothing it wrote is read before the reap (BR-10)."""
        left = self.reap(run, run.exec["pid"])
        # The launch is over: its record goes at every end, whatever the trust mechanism, so a
        # run at the gate or blocked holds none (REQ-726 ADR-6, Phase 5). The revoke below
        # removes it too, and the next launch writes a fresh one. So with the runner's
        # launcher.
        self._remove_launch_record(run)
        self._remove_launcher(run)
        if run.doc.get("trustGrants"):
            # The harness is gone: its grant in the user config goes now, at every exit, the
            # halt's included, so no trust entry outlives the launch it was made for. A
            # mechanism that writes no file holds none (REQ-662 BR-5).
            self.revoke_trust(run)
        elif run.doc.get("trustBaseline"):
            # No grant to revoke, but the harness may have trusted a path itself (BR-5).
            self._trust_file_checks(run)
        stem = run.exec["logPath"]
        adapter = self.adapter(run)
        result = self._read_result(run, stem)
        # The harness's own stderr, never the model's message, is where a refusal line is
        # looked for (REQ-662 ADR-6).
        stderr = self._read_text(run.file(stem.replace(".json", ".stderr.log"))) or ""
        # A harness that records a denial only in its session transcript: its denials join the
        # result here, before the line events, the exit class and the stream checks read them
        # (REQ-662 ADR-24).
        unread = self._denial_record(run, result, run.exec.get("promptPath"),
                                     self._launch_started(run), "denialRecord",
                                     run.doc["launches"], run.wc)
        # Recorded before any branch below decides the terminal, which they never change
        # (REQ-726 ADR-7, BR-21).
        self._line_events(run, stem, result, stderr)
        claim = ea.terminal_claim(result["text"])
        klass = adapter.exit_class(rc, result, claim, stderr)
        run.exec.update({"exitCode": rc, "exitClass": klass,
                         "sessionId": result["session_id"], "stalledAt": None})
        run.doc["finalReport"] = result["text"]
        notice = self._stderr_notice(run, stem.replace(".json", ".stderr.log"))
        if notice:
            run.doc.setdefault("notes", []).append("harness said: %s" % notice)
        self.box(run).log("exec_exit", [str(rc), klass, str(claim)], run.wc, rc)
        # The version the session ran on, by its own record, against the one its verdict was
        # made for (REQ-738 BR-2). Read before anything below decides from the session's work.
        read = self._session_version(run, result["session_id"], self._launch_started(run),
                                     "sessionVersion", run.doc["launches"])
        moved = None if read is None or read["result"] == srec.MATCH else \
            self._version_note(read, run.doc["launches"], result["session_id"])
        # A surface or the policy folder changed while the harness ran is a Rule B violation
        # like any other exit check's: the run is blocked, never halted (REQ-662 BR-15).
        surface_hits = self.verify_surfaces(run, self._working_copies(run), "exit")
        state = run.read_wc_state()
        self._model_values(run, state)
        if result["error"]:
            # A parse failure is exitClass error with the parser's message in notes, in the
            # run record and in pipeline-state.json; no `reason` key is added to exec (BR-6).
            parsed = "the harness output did not parse: %s" % result["error"]
            run.doc.setdefault("notes", []).append(parsed)
            notes = state.get("notes") if isinstance(state.get("notes"), list) else []
            state = dict(state, notes=notes + [parsed])
        if unread:
            # A transcript the engine cannot bind or read is a denial it cannot rule out
            # (REQ-662 ADR-24): noted whatever ends the run, and it blocks the run below.
            run.doc.setdefault("notes", []).append(unread)
        # Unless no session ran: a launch whose output names no session and already reads
        # `error` is judged by that error, and its unread record is a note only (ADR-24). Such
        # a run never reaches the gate, so one whose state would halt it there is blocked.
        unread_blocks = bool(unread) and not (klass == "error" and not result["session_id"]
                                              and state.get("status") != "awaiting_approval")
        # The object store first: a violation there stops the box, and every exit check after
        # it then reads the stopped tree, as after a changed common gitdir (REQ-726 Phase 5).
        hits = self._object_store_hits(run)
        try:
            for rid, spec in run.doc["repos"].items():
                hits += eg.exit_checks(self.box(run), spec["path"],
                                       run.doc["integrationBranches"][rid], run.doc["branch"],
                                       run.doc["launchTip"][rid], self.recorded_merges())
        except es.RuleBViolation as exc:
            hits.append(str(exc))
        except eg.GateError as exc:
            run.doc.setdefault("notes", []).append(str(exc))
            if moved:
                run.doc["notes"].append(moved)
            self._terminal(run, "failed", "setup-error", state)
            return
        # A tool record that ran in the harness's sandbox, on a block whose fence runner reading
        # holds only while it runs unsandboxed: a Rule B violation (REQ-662 ADR-14). And a
        # denial on a harness that carries on after one, whatever the exit class reads.
        sandboxed, denied = self._stream_hits(adapter, result, stderr)
        if sandboxed:
            hits.append(sandboxed)
        for hit in hits:
            run.violation(hit)
        if claim in ("merged", "pr-ready"):
            run.violation("the harness claimed %s; an exec run stops at the merge gate" % claim)
        if left:
            if moved:
                # A live process is a person's to see: blocked, as on every exit, with the
                # version named, and the next launch is read again (REQ-738 BR-5).
                run.doc.setdefault("notes", []).append(moved)
            self._block(run, state, "stragglers survived the sweep: %s" % left)
        elif moved:
            # The verdict that admitted this launch was made for a version that did not run
            # it: nothing the session did is trusted, and no launch follows (REQ-738 BR-5, BR-6).
            run.doc.setdefault("notes", []).append(moved)
            self.say("%s refused: %s" % (run.req, moved))
            self._terminal(run, "failed", "other", state, note=moved)
        elif hits or surface_hits:
            self._block(run, state, "%s: %s" % (PROTOCOL, "; ".join(hits + surface_hits)))
        elif unread_blocks:
            # The session's transcript could not be bound to this launch or read whole, so a
            # denial it recorded cannot be ruled out: the run is blocked, never halted at the
            # gate and never `ok`; an `answer` relaunches it (REQ-662 ADR-24, BR-6). A turn the
            # harness itself ended on an error, with no claim, keeps its own words beside the
            # unread record, so a usage limit reads as one (BUG-305).
            self._block(run, state, self._unread_reason(unread, result, rc, claim))
        elif adapter.exit_denied(rc):
            # Before the halt: the harness itself exited with a code its exit_codes map to
            # denied, so the run is blocked whatever the model wrote to state, never a completed
            # phase (REQ-662 BR-8).
            self._block(run, state, self._denied_reason(result, adapter.refusal_line(stderr)))
        elif denied:
            # The harness carried on after a denial, so whatever the session went on to claim
            # or write, the run is blocked on what was refused, never halted at the gate
            # (REQ-662 ADR-16, BR-8). Read from the stream, not the exit class: a stream cut
            # short or with no final message is `error` (BR-6), and its denial still blocks.
            self._block(run, state, self._denied_reason(result, adapter.refusal_line(stderr)))
        elif result["is_error"] is True and claim is None:
            # The harness ended the turn itself, an expired login or a usage limit among the
            # causes, and the session claimed nothing. The working copy's state may be an
            # earlier launch's, so it decides nothing here: a relaunch it read would end
            # `blocked` on the question already answered, or halt at the gate on a stale
            # `awaiting_approval`. The run is blocked, not failed, so that one `answer` after
            # the cause is put right relaunches it; the row names the harness's own words
            # (BUG-305).
            self._harness_ended(run, state, result, rc, klass, adapter.refusal_line(stderr))
        elif state.get("status") == "awaiting_approval":
            # A denial the run recovered from, with no exit code saying denied, halts as
            # before REQ-662 (BR-1).
            self._halt(run, state, result)
        elif klass == "denied":
            self._block(run, state, self._denied_reason(result, adapter.refusal_line(stderr)))
        elif state.get("status") == "blocked" or (claim == "blocked" and state.get("blockers")):
            self._refusal_note(run, result, adapter.refusal_line(stderr))
            self._sandboxed_git_note(run, stem)
            self._terminal(run, "blocked", self._halt_token(state), state)
        else:
            last = (result["text"] or "").strip()[:300]
            run.doc.setdefault("notes", []).append(
                "exit %s, class %s, is_error %s: %s" % (rc, klass, result["is_error"], last))
            self._refusal_note(run, result, adapter.refusal_line(stderr))
            self._sandboxed_git_note(run, stem)
            self._terminal(run, "failed", "other", state, note=last)

    def _launch_started(self, run):
        """The launch's start in epoch seconds: the one taken before the harness started, or,
        for a run record written before REQ-738, its whole-second ``launchedAt``."""
        started = run.exec.get("launchStarted")
        if isinstance(started, (int, float)):
            return started
        stamp = run.exec.get("launchedAt") or run.exec.get("startedAt")
        try:
            return calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))
        except (TypeError, ValueError):
            return time.time()

    def _session_version(self, run, session_id, started, key, launch, created=None,
                         resume=False, reported=None):
        """REQ-738: the version a launch's own session record names, read and compared with the
        version the gate that admitted the launch read (``exec.checkedVersion``), recorded under
        ``run.exec[key]`` and in the engine's log. None on an adapter that declares no
        ``session_record``, whose launches are judged as before. ``created`` is the start of
        the launch that created a resumed session. For a ``resume``, ``reported`` is the session
        id its own output named, which must be the one it resumed: no id is not that id."""
        spec = self.adapter(run).session_record
        if not spec:
            return None
        checked = run.exec.get("checkedVersion")
        if resume and reported is None:
            read = {"result": srec.UNCONFIRMED, "version": None, "record": None,
                    "reason": "the resume's output named no session"}
        elif resume and reported != session_id:
            read = {"result": srec.UNCONFIRMED, "version": None, "record": None,
                    "reason": "the resume reported session %s, not the session it resumed"
                              % (reported if srec.SESSION_ID_RE.match(str(reported))
                                 else "(not an id)")}
        else:
            try:
                read = srec.check(spec, session_id, started, checked, self.environ.get("HOME"),
                                  created=created)
            except Exception as exc:  # noqa: BLE001 — an unreadable record is never a match
                read = {"result": srec.UNCONFIRMED, "version": None, "record": None,
                        "reason": "the record could not be read: %s"
                                  % type(exc).__name__}
        run.exec[key] = dict(read, checked=checked, launch=launch)
        run.save()
        self.box(run).log("session_version_read", [read["result"]], run.wc, None,
                          detail={"req": run.req, "launch": launch, "sessionId": session_id,
                                  "version": read["version"], "checked": checked,
                                  "result": read["result"], "reason": read["reason"]})
        return read

    def _denial_record(self, run, result, prompt_name, started, key, launch, cwd,
                       resume=False):
        """REQ-662 ADR-24: on a block declaring ``denial_transcript``, the denials the
        session's transcript records for this launch, read after the harness is reaped and
        bound to it by the session id its own output named (``result``), the prompt the engine
        sent it (``prompt_name`` in the run directory) and its start ``started``; for a
        ``resume``, only the records after the resume's own prompt. They are appended to
        ``result["denials"]``, so the exit class and the stream checks read them as they read a
        stream collector's. The read is recorded under ``run.exec[key]``, its path
        ``~``-relative, with one ``denial_record_read`` line in the engine's log.

        Returns ``"denial_record_unread: <reason>"`` when the transcript could not be bound or
        read, which the caller treats as a denial it cannot rule out, and None otherwise. A
        block without ``denial_transcript`` reads nothing and records nothing."""
        spec = self.adapter(run).block.get("denial_transcript")
        if not spec:
            return None
        prompt = None
        if prompt_name:
            try:
                # The bytes the harness was given on its standard input, decoded as written.
                with open(run.file(prompt_name), "rb") as fh:
                    prompt = fh.read().decode("utf-8", "replace")
            except OSError:
                prompt = None
        try:
            read = dr.read(spec, result["session_id"], prompt, started,
                           self.environ.get("HOME"), resume=resume,
                           wait=dr.DENIAL_RECORD_WAIT_S)
        except Exception as exc:  # noqa: BLE001 — a transcript that cannot be read is unread
            read = {"result": dr.UNREAD, "denials": [], "path": None, "count": 0,
                    "reason": "the transcript could not be read: %s" % type(exc).__name__}
        if read["denials"]:
            result["denials"] = list(result.get("denials") or []) + read["denials"]
        run.exec[key] = {"result": read["result"], "path": read["path"],
                         "reason": read["reason"], "count": read["count"], "launch": launch}
        run.save()
        self.box(run).log("denial_record_read", [read["result"], str(read["count"])], cwd, None,
                          detail={"req": run.req, "launch": launch,
                                  "sessionId": result["session_id"], "result": read["result"],
                                  "count": read["count"], "path": read["path"],
                                  "reason": read["reason"]})
        if read["result"] == dr.READ:
            return None
        return "denial_record_unread: %s" % read["reason"]

    def _unread_reason(self, unread, result, rc, claim):
        """``unread`` (``denial_record_unread: <reason>``), followed by the harness's own words
        (:meth:`_harness_said`) where it ended the turn on an error and the session claimed
        nothing: an unread transcript must not hide the usage limit or the expired login that
        may be why it is unread (BUG-305, REQ-662 Phase 5)."""
        if result["is_error"] is True and claim is None:
            return "%s; the harness said, rc %s: %s" % (unread, rc, self._harness_said(result))
        return unread

    @staticmethod
    def _distrusted(run):
        """Why no launch may follow the run's last one, or None: that launch's own session
        record read ``version-moved`` or ``version-unconfirmed``. Only a surviving straggler
        leaves such a run ``blocked`` (REQ-738 BR-5); nothing that session did is trusted, so
        neither an ``answer`` nor a rebase relaunches on top of it (BUG-319)."""
        read = run.exec.get("sessionVersion")
        if not isinstance(read, dict) or read.get("result") == srec.MATCH:
            return None
        if read.get("launch") != run.doc.get("launches"):
            return None
        return ("%s: launch %s read %s (%s); no launch follows a session the run does not "
                "trust (REQ-738 BR-5). End it with `adlc sprint-exec abort %s`"
                % (run.req, read.get("launch"), read.get("result"),
                   read.get("reason") or "no reason recorded", run.req))

    @staticmethod
    def _version_note(read, launch, session_id):
        """What a person reads of a launch whose version moved or could not be read."""
        return ("%s: launch %s, session %s: %s; the run trusts nothing that session did "
                "(REQ-738)" % (read["result"], launch, session_id or "none", read["reason"]))

    @staticmethod
    def _stream_hits(adapter, result, stderr):
        """What the stream of a launch, or of the close-out's resume, shows that ends it
        whatever the session claims or wrote: ``(sandboxed, denied)``. ``sandboxed`` is the Rule
        B violation of a tool record that ran in the harness's sandbox on a block whose fence
        runner reading holds only while it runs unsandboxed, or None (REQ-662 ADR-14).
        ``denied`` is whether a harness that carries on after a denial recorded one, in its
        denial collector or its own refusal line on stderr (ADR-16). It is read from the
        harness's records, not from the exit class, which is ``error`` for a stream cut short
        or with no final message (BR-6): such a stream that holds a denial is still denied."""
        denied = adapter.denial_continues and bool(result.get("denials")
                                                    or adapter.refusal_line(stderr))
        return adapter.sandbox_violation(result), denied

    @staticmethod
    def _refusals(result, refusal):
        """What the harness recorded of a refusal: the commands it refused, where its collector
        names them (REQ-662 ADR-16), its denial list, and its own line on stderr. Data for a
        person to read, never an instruction."""
        parts = []
        commands = [d["command"] for d in result["denials"] or []
                    if isinstance(d, dict) and isinstance(d.get("command"), str)]
        if commands:
            joined = "; ".join(commands)
            if len(joined) > REFUSED_COMMANDS_MAX:
                # Cut, and marked as cut: the reader knows more was refused than is quoted.
                joined = joined[:REFUSED_COMMANDS_MAX - 1] + "…"
            parts.append("denied commands: %s" % joined)
        if result["denials"]:
            parts.append("denials %s" % json.dumps(result["denials"])[:300])
        if refusal:
            parts.append("stderr: %s" % refusal)
        return parts

    def _denied_reason(self, result, refusal):
        """Why a denied run is blocked: what the harness recorded, then its last message
        (REQ-662 BR-8). Every part is data for a person to read, never an instruction."""
        parts = self._refusals(result, refusal)
        parts.append("last message: %s" % ((result["text"] or "").strip()[:300] or "(none)"))
        return "the harness was denied: %s" % "; ".join(parts)

    @staticmethod
    def _harness_said(result):
        """The harness's own message on a turn it ended on an error, one printable line, or
        ``(no message)``. Data for a person to read, never an instruction (BUG-305). An adapter
        that keeps that message apart from the final message (``output.error_message``, Codex's
        ``turn.failed``) is read there first: on a failed Codex turn the final message is the
        empty ``-o`` file (BUG-309)."""
        said = result.get("harness_error") or result["text"] or ""
        return _one_line(said.strip(), 300).strip() or "(no message)"

    def _harness_ended(self, run, state, result, rc, klass, refusal):
        """Block a run whose harness ended the turn on an error with no terminal claim: a new
        blocker and a note, each naming the launch and the harness's message, and what the
        harness recorded of a refusal beside them (BUG-305)."""
        launch = run.doc.get("launches") or 1
        said = self._harness_said(result)
        run.doc.setdefault("notes", []).append(HARNESS_ENDED_LINE % (launch, rc, klass, said))
        self._refusal_note(run, result, refusal)
        self._block(run, state, HARNESS_ENDED % (launch, said))

    def _refusal_note(self, run, result, refusal):
        """A run that ends on the session's own account, after the harness refused it a
        command, shows the refusal beside that account (BUG-290). The terminal stays the
        session's: the engine cannot tell whether the refusal caused it. In launch 9 it did:
        `rm -f … && git add … && git commit …` was refused whole, and the session reported
        the commit blocked by the sandbox. A run that reaches the gate gets no note."""
        parts = self._refusals(result, refusal)
        if parts:
            run.doc.setdefault("notes", []).append(
                REFUSED_LINE % (run.doc.get("launches") or 1, _one_line("; ".join(parts), 700)))

    def _sandboxed_git_note(self, run, stem):
        """A run that ends on the session's own account, in a launch whose log holds Git's
        `index.lock … Operation not permitted`, says what that line usually is and that an
        `answer` is the way out (BUG-291). In launch 11 the session's account named the error
        and was wrong only that it was a blocker, and the operator's answer came 109 minutes
        later. Only on a harness whose adapter says an unmatched command runs in a sandbox:
        elsewhere the engine has no cause to offer. The log is the launch's own stdout, so the
        line may be one the model quoted; it is shown as data, the terminal stays the session's,
        and a run that reaches the gate gets no note."""
        if not ha.sandboxes_unmatched(self.adapter(run).adapter):
            return
        if _commit_mode(run) == "roots":
            # With the commit roots the two commands no longer leave the sandbox on a line of
            # their own, so the advice would be false: the line is a `sandbox-commit-failed`
            # line event instead (REQ-726 BR-21).
            return
        found = SANDBOXED_GIT.search(self._read_text(run.file(stem)) or "")
        if found:
            run.doc.setdefault("notes", []).append(
                SANDBOXED_GIT_LINE % (run.doc.get("launches") or 1, _one_line(found.group(0), 500)))

    @staticmethod
    def _launch_of(stem):
        """The launch a log belongs to: ``stdout.json`` is launch 1, ``stdout.<n>.json``
        launch n, and the close-out's is ``close-out``."""
        if stem.startswith("close-out"):
            return "close-out"
        match = re.match(r"^stdout\.([0-9]{1,6})\.json$", stem)
        return int(match.group(1)) if match else 1

    def _line_events(self, run, stem, result, stderr):
        """What the harness's own records say it refused or contained in the launch whose log is
        ``stem``, kept in ``run.doc["lineEvents"]`` whatever the run's terminal (REQ-726 ADR-7).

        Read when the launch ends, after the reap, never from the model's message:

        - ``refused``: each ``denied_stderr`` line of the launch's ``stderr``, cut as BUG-290
          cuts it, and each entry of the result's denial list (BR-18);
        - ``contained``: each ``fence_run_sandboxed: <id>:`` line in a ``command_execution``
          item's own output, with ``rerun`` true when a later item of the same launch ran
          ``fence-run run '<id>'`` and printed no such line (BR-19). A failed command can leave
          no item, so these are a lower bound;
        - ``sandbox-commit-failed``: Git's ``index.lock … Operation not permitted`` line in an
          item's output, only in a launch that had the commit roots (BR-21). Git's non-fatal
          ``packed-refs.lock`` line after a commit that landed is not one.

        Each event is ``{launch, kind, line, fence, rerun}``, at most :data:`LINE_EVENTS_MAX`
        per launch. A launch's events replace any recorded for it before, and a run with none
        gains no key. The engine informs: no event changes the terminal, the exit class or the
        run-outcome line (BR-21)."""
        adapter = self.adapter(run)
        launch = self._launch_of(stem)

        def event(kind, line, fence=None, rerun=None):
            return {"launch": launch, "kind": kind, "line": line, "fence": fence,
                    "rerun": rerun}
        found = [event("refused", line) for line in adapter.refusal_lines(stderr)]
        found += [event("refused", json.dumps(denial)[:300])
                  for denial in result.get("denials") or []]
        found = found[:LINE_EVENTS_MAX]
        roots = _commit_mode(run) == "roots"
        items = adapter.command_items(self._read_text(run.file(stem)) or "")
        # Each item's rerun ids, in one pass from the last item back: `later[i]` holds every
        # fence id an item after the i-th ran through the runner without being contained, so
        # a long launch is read once, not once per contained line (REQ-726 Phase 5).
        later, seen = [frozenset()] * len(items), set()
        for index in range(len(items) - 1, -1, -1):
            later[index] = frozenset(seen)
            command, output = items[index]
            for called in RUNNER_CALL.finditer(command):
                if "fence_run_sandboxed: %s:" % called.group(1) not in output:
                    seen.add(called.group(1))
        for index, (_command, output) in enumerate(items):
            if len(found) >= LINE_EVENTS_MAX:
                break
            for hit in CONTAINED.finditer(output):
                fence = hit.group(1)
                line = output[hit.start():].split("\n", 1)[0]
                found.append(event("contained", line[:300], fence, fence in later[index]))
            if roots:
                found += [event(SANDBOX_COMMIT_FAILED, hit.group(0)[:500])
                          for hit in SANDBOXED_GIT.finditer(output)]
        recorded = run.doc.get("lineEvents")
        if not found and recorded is None:
            return
        kept = [e for e in recorded if isinstance(e, dict) and e.get("launch") != launch] \
            if isinstance(recorded, list) else []
        run.doc["lineEvents"] = kept + found[:LINE_EVENTS_MAX]

    def _model_values(self, run, state):
        """What state says that the orchestrator would act on is checked first (BR-17)."""
        approval = state.get("approval")
        if isinstance(approval, dict) and approval.get("decision"):
            run.violation("approval.decision in state with no ledger entry")
            approval.pop("decision", None)

    @staticmethod
    def _halt_token(state):
        for item in state.get("blockers") or []:
            if isinstance(item, dict) and item.get("reason") in ("validation-exhausted",
                                                                 "reflector-questions",
                                                                 "adversary-questions",
                                                                 "merge-conflict"):
                return item["reason"]
        return "other"

    def _carry(self, run, state=None):
        """Merge the working copy's state into the primary path's, then ours (BR-9)."""
        merged = run.read_primary_state()
        for key, value in (state if state is not None else run.read_wc_state()).items():
            if key in PRIMARY_OWNED and key in merged:
                continue
            merged[key] = value
        merged["status"] = run.status
        merged["exec"] = run.public_exec()
        doc = run.ledger().trusted()
        approval = dict(merged.get("approval") or {})
        decision = (doc or {}).get("decision")
        if decision:
            approval.update({k: decision[k] for k in ("decision", "decidedAt", "decidedBy",
                                                      "channel", "callerPid", "reason")})
        else:
            for key in ("decision", "decidedAt", "decidedBy", "channel", "callerPid", "reason"):
                approval.pop(key, None)
        if run.doc.get("holdBehind"):
            approval["holdBehind"] = run.doc["holdBehind"]
        if approval:
            merged["approval"] = approval
        run.write_primary_state(merged)
        run.save()

    def _write_status(self, run, **fields):
        merged = run.read_primary_state()
        merged["status"] = run.status
        merged["exec"] = run.public_exec()
        merged.update(fields)
        run.write_primary_state(merged)
        run.save()

    def _record_usage(self, run, tool):
        """REQ-742 BR-4, ADR-6: on a block declaring ``usage_transcript``, the session's own token
        usage, read from its transcript (bound to the launch by the session id its stdout
        reported) and attributed per phase by the run-outcome line's interval rule, written to
        the primary-path state as ``agentUsage`` entries with agent ``session``, replacing any an
        earlier terminal wrote. Usage is telemetry: a transcript that cannot be bound or read,
        or any other failure, writes nothing and logs one ``usage_record_read`` line, and
        nothing here changes the run's outcome."""
        spec = self.adapter(run).block.get("usage_transcript")
        if not spec:
            return
        detail = {"req": run.req, "result": ur.UNREAD, "path": None, "reason": None,
                  "records": 0, "unattributed": 0, "phases": 0}
        try:
            read = ur.read(spec, run.exec.get("sessionId"), self.environ.get("HOME"),
                           run.exec.get("launchStarted"))
            detail.update(result=read["result"], path=read["path"], reason=read["reason"],
                          records=len(read["records"]))
            if read["result"] == ur.READ:
                state = run.read_primary_state()
                if not isinstance(state.get("phaseHistory"), list):
                    state = run.read_wc_state()
                ro = ur.load_run_outcome(self.toolkit)
                by_phase, unattributed = ur.attribute(read["records"], state.get("startedAt"),
                                                      state.get("phaseHistory"), ro)
                detail.update(unattributed=unattributed, phases=len(by_phase))
                if by_phase:
                    path = run.file("agent-usage.json")
                    el.atomic_json(path, ur.entries(by_phase))
                    argv = [self.box(run).tools["sh"], tool, "record-agent-usage", "--state",
                            run.primary_state_path(), "--entries", path, "--replace",
                            ur.SESSION_AGENT]
                    self.box(run).tool(argv, run.path)
        except Exception as exc:  # noqa: BLE001 — telemetry never changes a run's outcome
            detail.update(result=ur.UNREAD, reason="the usage read failed: %s" % type(exc).__name__)
        try:
            self.box(run).log("usage_record_read", [detail["result"], str(detail["records"])],
                              run.path, None, detail=detail)
        except Exception:  # noqa: BLE001
            pass

    def _emit(self, run, terminal, reason=""):
        tool = os.path.join(self.toolkit, "tools", "delegate", "emit-run-outcome.sh")
        if not os.path.exists(tool):
            return
        self._record_usage(run, tool)
        # `--req` names the run when its state does not: a launch the harness refused before
        # the session wrote anything (BUG-305). A `req` in the state is still read first.
        argv = [self.box(run).tools["sh"], tool, "--state", run.primary_state_path(),
                "--terminal", terminal, "--engine", "exec", "--reason", reason, "--req", run.req]
        try:
            res = self.box(run).tool(argv, run.path)
            if res.stdout.strip():
                self.say(res.stdout.strip().splitlines()[-1])
        except es.RuleBViolation:
            pass

    def _terminal(self, run, status, reason, state, note=None):
        run.status = status
        self.revoke_trust(run)
        self._carry(run, state)
        if status == "failed":
            # The working copy is left to a person (REQ-662 BR-17).
            self.restore_surfaces(run)
        if note and status == "failed":
            merged = run.read_primary_state()
            notes = merged.get("notes") if isinstance(merged.get("notes"), list) else []
            merged["notes"] = notes + [note]
            run.write_primary_state(merged)
        self._emit(run, status if status in ("blocked", "failed") else "failed", reason)
        self.say("%s %s" % (run.req, status))
        if status == "blocked":
            self._announce_blocked(run)

    def _block(self, run, state, why):
        merged = state.get("blockers") if isinstance(state.get("blockers"), list) else []
        state = dict(state, blockers=merged + [{"reason": why, "at": el.now()}])
        # The status, the carry and the run-outcome line are one step: an `abort` landing
        # between them would leave `blocked` as the last line, after its `failed` (REQ-719 BR-3).
        with self.lock:
            self._terminal(run, "blocked", "other", state)

    def _touched(self, run, state):
        """The touched repos in merge order. State is data: each id is checked."""
        repos = state.get("repos") if isinstance(state.get("repos"), dict) else {}
        order = state.get("mergeOrder") if isinstance(state.get("mergeOrder"), list) else []
        known = run.doc["repos"]
        out = []
        for rid in [r for r in order if isinstance(r, str)] + run.doc["order"]:
            if rid in known and rid not in out:
                entry = repos.get(rid)
                if isinstance(entry, dict) and entry.get("touched") is False:
                    continue
                out.append(rid)
        return out or [run.primary_repo]

    def compute_plan(self, run, state):
        """What approval will perform, from the run record and the forge (BR-16)."""
        box = self.box(run)
        ib = run.doc["integrationBranch"]
        block = self.adapter(run).block
        manifests = run.doc.get("surfaces") or {}
        prs = []
        changed = []
        touched = []
        for rid in self._touched(run, state):
            repo = run.doc["repos"][rid]["path"]
            rib = run.doc["integrationBranches"][rid]
            pr = eg.lookup_pr(box, repo, run.doc["branch"], rib, self.host_of(run))
            oid = eg.fetch_branch(box, repo, run.doc["branch"])
            if oid != pr["headRefOid"]:
                raise eg.GateError("the forge says %s is at %s and origin says %s"
                                   % (run.doc["branch"], pr["headRefOid"], oid))
            eg.fetch_integration(box, repo, rib)
            paths = eg.changed_paths(box, repo, rib, oid)
            # REQ-662 BR-17: the exec-path gate over this PR's head and the diff just read. Its
            # targets come from the adapter and the run record, never the working copy.
            rendered = esf.rendered_paths(manifests.get(run.doc["repos"][rid]["workingCopy"])
                                          or {})[0]
            touched += eg.exec_path_touched(box, repo, rib, pr["headRefOid"],
                                            eg.exec_path_targets(block, rendered), changed=paths)
            pr["repo"] = rid
            pr["changedPaths"] = paths
            prs.append(pr)
            changed += [p[1] for p in paths]
        primary = next((p for p in prs if p["repo"] == run.primary_repo), prs[0])
        spec = run.doc["specDir"] + "/requirement.md"
        deploy, skipped = eg.deploy_plan(box, run.primary_path, ib, primary["headRefOid"], spec,
                                         changed)
        section = eg.exec_config(eg.show_blob(box, run.primary_path, "origin/%s" % ib,
                                              ".adlc/config.yml") or "").get("deploy") or {}
        hits = eg.deploy_surface_hits(changed, section.get("command") or "")
        lines = eg.gate_lines(changed, hits, block.get("config_surfaces") or [])
        protection = box.forge("adlc_forge_branch_protection", [ib],
                               run.primary_path).stdout.strip() or "unknown"
        return {"prs": prs, "deployPlan": deploy, "deploySkipped": skipped, "changesGate": lines,
                "ackGateChange": False, "changedPaths": sorted(set(changed)),
                eg.EXEC_PATH_KEY: sorted({path for _status, path in touched}),
                "allowUnprotected": run.doc["allowUnprotected"],
                "sharedCredentials": run.doc["sharedCredentials"], "protection": protection,
                "allowUnverified": list(run.doc.get("allowUnverified") or [])}

    def _halt(self, run, state, result):
        try:
            plan = self.compute_plan(run, state)
        except eg.Mismatch as exc:
            run.violation("a PR is %s before approval" % exc)
            self._block(run, state, "%s: %s" % (PROTOCOL, exc))
            return
        except (eg.GateError, es.SafetyError) as exc:
            run.doc.setdefault("notes", []).append(str(exc))
            self._terminal(run, "failed", "no-pr", state, note=str(exc))
            return
        except es.RuleBViolation as exc:
            self._block(run, state, "%s: %s" % (PROTOCOL, exc))
            return
        self._crosscheck(run, state, plan)
        try:
            run.ledger().halt_write(plan)
        except el.LedgerError as exc:
            run.violation(str(exc))
            self._block(run, state, "%s: %s" % (PROTOCOL, exc))
            return
        self._exec_path_events(run, plan)
        run.status = "awaiting_approval"
        # Said at the halt, before approval is asked for: a run with no session id, or on a
        # harness with no resume template, cannot go on past the merge (REQ-662 BR-7). A
        # close-out that is a fresh launch needs neither (ADR-32).
        adapter = self.adapter(run)
        resumable = adapter.close_out == "launch" or (run.exec["sessionId"]
                                                      and adapter.can_resume)
        run.doc["resume"] = "ok" if resumable else "impossible"
        self._carry(run, state)
        self.announce(run, self.mint(run))

    def _exec_path_events(self, run, plan):
        """One ``exec_path_touched`` event per hit of the plan's exec-path gate (REQ-662 BR-17):
        the harness, the repo, the path as the diff spells it and its ``--no-renames`` status.
        The dashboard row says that approve will refuse (:func:`render_row`)."""
        touched = set(plan.get(eg.EXEC_PATH_KEY) or [])
        name = self.adapter(run).name
        for pr in plan["prs"]:
            for status, path in pr.get("changedPaths") or []:
                if path in touched:
                    self.box(run).log("exec_path_touched", [name, status, path],
                                      run.doc["repos"][pr["repo"]]["path"], None,
                                      detail={"harness": name, "repo": pr["repo"], "path": path,
                                              "status": status})

    def _crosscheck(self, run, state, plan):
        approval = state.get("approval") if isinstance(state.get("approval"), dict) else {}
        claimed = approval.get("prs")
        if isinstance(claimed, list):
            actual = {p["url"] for p in plan["prs"]}
            extra = [str(c) for c in claimed if c not in actual]
            if extra:
                run.doc.setdefault("notes", []).append(
                    "the model's approval named %s; the orchestrator's plan wins" % extra)
        if approval.get("action") not in (None, "merge"):
            run.doc.setdefault("notes", []).append("approval.action is not the closed value")

    def mint(self, run):
        """Fresh tokens. Their digests stay in memory; the tokens go to `announce` only."""
        plan = run.ledger().read()["plan"]
        token = el.mint_token()
        entry = {"approve": el.token_digest(token), "gate": None}
        gate_token = None
        lines = plan.get("changesGate") or []
        if lines:
            gate_token = el.mint_token()
            entry["gate"] = el.token_digest(gate_token, "\n".join(lines))
        self.tokens[run.req] = entry
        return token, gate_token

    def announce(self, run, tokens):
        token, gate_token = tokens
        for line in render_row(run, violations_of(run)):
            self.say(line)
        self.say("  approve: /sprint approve %s --token %s%s"
                 % (run.req, token,
                    " --ack-gate-change --gate-token %s" % gate_token if gate_token else ""))
        self.say("  reject:  /sprint reject %s [reason]" % run.req)

    # ---- the answer token (REQ-720) ----------------------------------------------------
    def _status_changed(self, run, before, after):
        """The observer every held run calls on a status change (:class:`Runs`). Entering
        `blocked` mints the run's answer token; leaving it, by any route, drops the token and
        the run record's ``answerRefusals``, so a token printed for one blocked episode never
        answers a later one (REQ-720 BR-1, BR-3, BR-15)."""
        if after == "blocked":
            self._mint_answer(run, "blocked")
        elif before == "blocked":
            self._drop_answer_token(run)
            run.doc.pop("answerRefusals", None)

    def _drop_answer_token(self, run):
        """Forget ``run``'s answer token: its digest and, if still unprinted, the token. The
        observer calls it when the run leaves `blocked`, and the relaunch at its commit point
        (REQ-720 BR-3, BR-6, ADR-3)."""
        self.answer_tokens.pop(run.req, None)
        self.unannounced.pop(run.req, None)

    def _mint_answer(self, run, cause):
        """A fresh answer token for ``run``, replacing any held. Its digest, bound to the REQ,
        stays in memory; the token is parked for `_announce_blocked` alone. The event names the
        cause (`blocked`, `resume`, `reissue`) and neither value (REQ-720 BR-2, BR-3, BR-11).
        The digest is held before the event is written, and a log that cannot be written does
        not raise: this runs inside the status setter."""
        token = el.mint_token()
        self.answer_tokens[run.req] = _answer_digest(token, run.req)
        self.unannounced[run.req] = token
        try:
            Toolbox(run.path, self.toolkit, self.environ).log(
                "answer_token_minted", [cause], None, None,
                detail={"req": run.req, "cause": cause})
        except OSError:
            pass

    def _announce_blocked(self, run):
        """Print a blocked run's row on the dashboard, its `answer` line holding the parked
        token, which is printed this once and kept nowhere (REQ-720 BR-2, BR-4)."""
        token = self.unannounced.pop(run.req, None)
        for line in render_row(run, violations_of(run), answer_token=token):
            self.say(line)

    # ---- the operator's decisions ----------------------------------------------------
    def caller_guard(self, run, caller_env, caller_pid):
        """Refuse anything from inside a run: a caller with ``ADLC_EXEC_RUN`` set, or one that
        descends from a recorded harness pid that is still the process recorded
        (:func:`recorded_harness_pids`), so a pid the OS has given another process since is not
        read as the harness. A refusal is recorded (BR-10). The marker is the caller's to send,
        so the record holds its ``repr``, cut at 80 characters: one line of printable text,
        whatever it held (REQ-720 BR-4)."""
        marker = (caller_env or {}).get("ADLC_EXEC_RUN")
        live = set(recorded_harness_pids(run.doc))
        inside = marker or (live & set(ancestry(caller_pid)[0]) if caller_pid else None)
        if inside:
            what = "ADLC_EXEC_RUN=%s" % repr(marker)[:80] if marker else inside
            message = "a decision attempted from inside a run (%s)" % (what,)
            run.violation(message)
            raise Refused("%s: %s" % (PROTOCOL, message))

    def live_exec_pids(self):
        """Each live exec pid (``live_harness_pids``: a launch's harness while its run says it is
        alive, a close-out's while it is in progress, each started when the engine's process
        did) that a run record in this machine's engine state directory holds, or this
        supervisor's own runs, mapped to its run. Read from the state directory, never from a
        working copy (REQ-662 BR-18)."""
        runs = []
        for path in el.run_dirs(self.environ):
            try:
                runs.append(Run.load(path))
            except Refused:
                continue
        live = {}
        for run in runs + self.all_runs():
            for pid in live_harness_pids(run.doc):
                live[pid] = run
        return live

    def nested_guard(self, what, caller_env, caller_pid):
        """Refuse a launch, a dispatched launch or a resume from inside a run (REQ-662 BR-18):
        with ``ADLC_EXEC_RUN`` set, or from a descendant of a live exec pid of any run
        (``live_exec_pids``), whatever the caller's environment says, so a process the model
        started cannot start a nested run after scrubbing its environment. It runs before
        anything is bound, prepared or launched: a refusal creates no run directory and writes
        no ledger entry. The refusal names ``nested_launch_refused``, and the run it came from
        (the exec pid's, else the one ``ADLC_EXEC_RUN`` names) logs that event and records the
        attempt as a Rule B violation.

        A caller whose ancestry ``ps`` cannot read is refused while any exec pid is live, naming
        that it could not be verified; the live run logs the event, and no violation is written
        to it, since nothing showed the caller came from it. With no live exec pid nothing is
        refused, so a machine whose ``ps`` is broken still launches."""
        marker = (caller_env or {}).get("ADLC_EXEC_RUN") or None
        chain, complete = ancestry(caller_pid) if caller_pid else ([], True)
        live = self.live_exec_pids()
        hit = next((p for p in chain if p in live), None)
        if marker is None and hit is None and not complete and live:
            pid = min(live)
            run = live[pid]
            message = ("nested_launch_refused: %s refused: pid %s's ancestry could not be read, "
                       "and the exec pid %s of %s is live, so the caller could not be verified "
                       "to be outside that run" % (what, caller_pid, pid, run.req))
            es.Toolbox(run.path, self.toolkit, self.environ).log(
                "nested_launch_refused", [what], None, None,
                detail={"pid": caller_pid, "ancestry": chain, "execPid": pid, "execRun": None,
                        "verified": False})
            raise Refused(message)
        if marker is None and hit is None:
            return
        run = live.get(hit)
        if run is None:
            path = el.find_run(self.primary, marker, self.environ)
            run = self.runs.get(marker) or (Run.load(path) if path else None)
        if hit is not None:
            where = "pid %s descends from the live exec pid %s of %s" % (caller_pid, hit, run.req)
        else:
            where = "ADLC_EXEC_RUN=%s is set" % marker
        message = "nested_launch_refused: %s attempted from inside a run: %s" % (what, where)
        if run is not None:
            es.Toolbox(run.path, self.toolkit, self.environ).log(
                "nested_launch_refused", [what], None, None,
                detail={"pid": caller_pid, "ancestry": chain, "execPid": hit, "execRun": marker,
                        "verified": True})
            run.violation(message)
        raise Refused("%s: %s" % (PROTOCOL, message))

    def _validate_state(self, run):
        state = run.read_primary_state()
        approval = state.get("approval") if isinstance(state.get("approval"), dict) else {}
        if "action" in approval and approval["action"] != "merge":
            raise Refused("approval.action failed validation: %r" % (approval["action"],))
        repos = state.get("repos") if isinstance(state.get("repos"), dict) else {}
        try:
            for rid, entry in repos.items():
                es.require(es.VALID_REPO_ID, rid, "repos key")
                if isinstance(entry, dict) and entry.get("prUrl"):
                    es.parse_pr_url(entry["prUrl"], self.host_of(run),
                                    "repos[%s].prUrl" % rid)
        except es.SafetyError as exc:
            raise Refused(str(exc))
        doc = run.ledger().read() or {}
        if approval.get("decision") and not doc.get("decision"):
            message = "approval.decision in state with no ledger entry"
            run.violation(message)
            raise Refused("%s: %s" % (PROTOCOL, message))

    def approve(self, req, token, gate_token=None, ack=False, decided_by="", channel="shell",
                caller_pid=None, caller_env=None):
        """Leave `awaiting_approval`. The decision reaches the ledger before anything else."""
        with self.lock:
            run = self._run(req)
            self.caller_guard(run, caller_env, caller_pid)
            if run.status != "awaiting_approval":
                raise Refused("%s is %s, not awaiting_approval" % (req, run.status))
            # A recorded pid the OS has given another process since is not the harness
            # (REQ-662 BR-18).
            live = recorded_harness_pids(run.doc)
            if live or req in self.children:
                run.violation("approval attempted while the process is alive")
                raise Refused("%s: the harness process is still alive, %s" % (PROTOCOL, live))
            if not run.ledger().exists():
                raise Refused("%s has no plan yet" % req)
            if not run.ledger().accounted():
                run.violation("a ledger the run record does not account for is present")
                raise Refused("%s: the ledger does not match the run record" % PROTOCOL)
            self._validate_state(run)
            held = self.tokens.get(req)
            if not held or not token or el.token_digest(token) != held["approve"]:
                raise Refused("%s: the approve token is wrong or already spent; "
                              "the dashboard prints the current one" % req)
            plan = run.ledger().read()["plan"]
            # REQ-662 BR-17, before any acknowledgement is read: --ack-gate-change does not
            # reach this, and the token stays unspent. A plan with no gate result was halted by
            # an engine without the gate: the run re-halts, so the operator approves a gated plan.
            try:
                eg.check_exec_path(plan)
            except eg.ExecPathTouched as exc:
                if exc.paths:
                    raise Refused("%s: %s (REQ-662 BR-17)" % (req, exc))
                self.rehalt(run, eg.EXEC_PATH_KEY)
                raise Refused("%s: %s; it is re-halted with a fresh plan, so approve with the "
                              "token the dashboard now prints (REQ-662 BR-17)" % (req, exc))
            lines = plan.get("changesGate") or []
            if lines:
                if not ack:
                    raise Refused("%s changes the gate, so approve needs --ack-gate-change: %s"
                                  % (req, "; ".join(lines)))
                bound = el.token_digest(gate_token or "", "\n".join(lines))
                if bound != held["gate"]:
                    raise Refused("%s: --ack-gate-change needs the token bound to that line" % req)
            # Re-checked before anything merges; an unverified adapter refuses here whatever the
            # launching invocation was given (REQ-662 BR-18). The token stays unspent.
            self._gate(self.adapter(run), run.doc["binary"], "approve")
            self.tokens.pop(req)
            plan["ackGateChange"] = bool(lines)
            run.ledger().update_plan(plan)
            run.ledger().decide("approved", decided_by, channel, caller_pid, "", bool(lines))
            run.status = "approved"
            run.doc["holdBehind"] = self.ahead_of(run)
            self._carry(run, {})
            self.queue.append(req)
            shown = "approved (queued behind %s)" % run.doc["holdBehind"] \
                if run.doc["holdBehind"] else "approved"
            self.say("%s %s" % (req, shown))
            return shown

    def reject(self, req, reason="", decided_by="", channel="shell", caller_pid=None,
               caller_env=None):
        with self.lock:
            run = self._run(req)
            self.caller_guard(run, caller_env, caller_pid)
            if run.status != "awaiting_approval":
                raise Refused("%s is %s, not awaiting_approval" % (req, run.status))
            if not run.ledger().accounted():
                run.violation("a ledger the run record does not account for is present")
                raise Refused("%s: the ledger does not match the run record" % PROTOCOL)
            run.ledger().decide("rejected", decided_by, channel, caller_pid, reason)
            run.status = "rejected"
            self.tokens.pop(req, None)
            self.revoke_trust(run)
            self._carry(run, {})
            self.restore_surfaces(run)          # the working copy is left (REQ-662 BR-17)
            # The engine's own terminal, with no reason: the operator's text is the ledger's
            # alone, never the run-outcome log's (REQ-719 BR-18).
            self._emit(run, "rejected", "")
            # The reason is the caller's text: one printable line on the dashboard (REQ-720).
            self.say("%s rejected: %s" % (req, _one_line(reason)))
            self._release_holds()

    def answer(self, req, text, caller_pid=None, caller_env=None, allow_unverified=False,
               invocation=None, token=None, answered_by="", channel="shell"):
        """A fresh process in the same working copy, carrying the reply (BR-14).
        ``allow_unverified`` and ``invocation`` are the answering invocation's own flag and
        identity, for this one relaunch (REQ-662 BR-18).

        ``token`` must be the run's current answer token, checked here, under the lock, after
        the caller guards and the status check. A missing, wrong, spent or replaced one is one
        refusal, counted in the run record and logged as ``answer_refused`` without the value
        presented; it spends and replaces nothing and is no Rule B violation. ``answered_by``
        and ``channel`` are the client's, recorded with the kernel's pid when the relaunch is
        committed (REQ-720 BR-5, BR-7, BR-8, BR-21). A token that cannot be encoded to digest
        is refused and counted like any wrong one."""
        with self.lock:
            run = self._run(req)
            self.caller_guard(run, caller_env, caller_pid)
            self._rebasing_guard(req)
            if run.status != "blocked":
                raise Refused("%s is %s, not blocked" % (req, run.status))
            held = self.answer_tokens.get(req)
            try:
                presented = _answer_digest(token, req) \
                    if isinstance(token, str) and token else None
            except (UnicodeError, TypeError):
                presented = None
            if not held or presented is None or presented != held:
                run.doc["answerRefusals"] = run.doc.get("answerRefusals", 0) + 1
                run.save()
                Toolbox(run.path, self.toolkit, self.environ).log(
                    "answer_refused", ["answer"], None, None,
                    detail={"req": req, "channel": channel, "callerPid": caller_pid})
                raise Refused("%s: the answer token is wrong or already spent; the dashboard "
                              "prints the current one, and `adlc sprint-exec reissue %s` prints "
                              "a fresh one" % (req, req))
            self._relaunch(run, text, allow_unverified, invocation,
                           {"answeredBy": answered_by, "channel": channel,
                            "callerPid": caller_pid})

    def _relaunch(self, run, text, allow_unverified=False, invocation=None, answered=None):
        """A fresh launch in the run's working copy. ``allow_unverified`` is the flag of the
        invocation that asked for it, an `answer`'s; a relaunch an `approve` drains passes
        none (REQ-662 BR-18).

        The relaunch is committed immediately before the harness starts, once the adapter
        gate, the prompt, the surfaces and the trust grant have passed: there, and only there,
        the run's answer token is spent, and ``answered`` (an accepted `answer`'s who, channel
        and pid) becomes an ``answers`` entry. A refusal before it leaves the run `blocked` and
        its token unspent; the engine's own relaunch passes no ``answered`` (REQ-720 BR-6,
        BR-8, BR-10, ADR-3). The entry stays when the harness then cannot be started, marked
        ``started: False``; one whose harness started carries no ``started``."""
        distrusted = self._distrusted(run)
        if distrusted:
            raise Refused(distrusted)
        self._gate(self.adapter(run), run.doc["binary"], "relaunch", run, allow_unverified,
                   invocation)
        branch = run.doc["branch"]
        answer = text if text is not None else ("The REQ this run was held behind has merged, "
                                                "and this branch has been rebased. Continue.")
        data = self._pipeline_prompt(run, self.adapter(run), answer)
        basis = self._prompt_basis(run)
        name = "prompt.%d.txt" % (run.doc["launches"] + 1)
        el.atomic_write(run.file(name), data)
        self._fetch_for_launch(run)
        self.prepare_surfaces(run, self._working_copies(run), branch, "launch")
        self._regate(run, basis[0], "relaunch", allow_unverified, invocation)
        self._prompt_follows_launch(run, name, basis, answer)
        self.grant_trust(run)
        # The commit point (REQ-720 ADR-3): no token relaunches this run again.
        self._drop_answer_token(run)
        entry = None
        if answered is not None:
            entry = dict(answered, launch=run.doc["launches"] + 1, answeredAt=el.now())
            run.doc.setdefault("answers", []).append(entry)
            run.save()
            Toolbox(run.path, self.toolkit, self.environ).log(
                "answer_accepted", ["answer"], None, None,
                detail={"req": run.req, "launch": entry["launch"],
                        "answeredBy": entry["answeredBy"], "channel": entry["channel"],
                        "callerPid": entry["callerPid"]})
        started_pid = run.exec.get("pid")
        try:
            self._launch_first(run, name)
        except (Refused, ea.ExecRefused, OSError) as exc:
            # Trust is granted: an argv the closed-world check refuses, or a harness that cannot
            # be started, ends the run, its trust revoked and its render restored
            # (`_terminal`), and the caller is told (REQ-662 BR-5, BR-16).
            why = self._start_failure(run, exc)
            self.say("%s refused at relaunch: %s" % (run.req, why))
            if entry is not None and run.exec.get("pid") == started_pid:
                # The answer was accepted and spent, and started nothing: no harness pid was
                # recorded for it. `_terminal` saves the record (REQ-720 BR-8).
                entry["started"] = False
            if isinstance(exc, StoreChanged):
                # The object store changed while the run waited: blocked on the Rule B
                # violation, its tree stopped, as when the exit check finds it (REQ-726
                # Phase 5).
                self._block(run, run.read_primary_state(), why)
            else:
                self._terminal(run, "failed", "setup-error", {}, note=why)
            raise Refused(why)

    def abort(self, req, by="", caller_pid=None, caller_env=None, channel="shell"):
        """The only way a running or stalled harness is killed (BR-20), and the way a blocked
        run with no live process is dropped (REQ-719 BR-1). A recorded pid is signalled only
        while it is still the process recorded (:func:`same_process`): one the OS has given
        another process since is never signalled, and reads as no live process (REQ-662
        BR-18). ``caller_pid`` is the kernel's pid for a dispatched `abort`, the client's own
        with no supervisor; it and ``channel`` are recorded beside ``by`` (REQ-720 BR-14,
        BR-16). Returns the line it printed."""
        with self.lock:
            run = self._run(req)
            self.caller_guard(run, caller_env, caller_pid)
            self._rebasing_guard(req)
            pid = run.exec.get("pid")
            close = run.exec.get("closeOutPid")
            alive = same_process(pid, run.exec.get("pidStart"))
            if not alive and same_process(close, run.exec.get("closeOutPidStart")):
                # The merge stands: the worker records closeOut failed and cleans up.
                try:
                    os.killpg(int(close), signal.SIGTERM)
                except OSError:
                    pass
                line = "%s close-out aborted by %s" % (req, _one_line(by, 80))
                self.say(line)
                return line
            if not alive and run.status == "blocked":
                # The drop (REQ-719 ADR-1): nothing is signalled and nothing goes to the forge.
                # The branch, the PR and the working copy are left to a person.
                self.restore_surfaces(run)      # the working copy is left (REQ-662 BR-17)
                return self._aborted(run, by, "blocked", CARRY_ENGINE_OWNED, caller_pid,
                                     channel)
            if not alive:
                gate = ", and a run at the gate is ended with `reject`, not `abort`" \
                    if run.status == "awaiting_approval" else ""
                raise Refused("%s has no live process; its last status is %s%s"
                              % (req, run.status, gate))
            found = run.status
            try:
                os.killpg(int(pid), signal.SIGTERM)
            except OSError:
                pass
            proc = self.children.pop(req, None)
            if proc is not None:
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
            self.reap(run, int(pid))
            if proc is not None:
                proc.poll()
            self.restore_surfaces(run)          # the working copy is left (REQ-662 BR-17)
            return self._aborted(run, by, found, CARRY_WORKING_COPY, caller_pid, channel)

    def _aborted(self, run, by, found, carry, pid=None, channel="shell"):
        """What both arms of :meth:`abort` do once no harness is at work for ``run``: it ends
        ``failed``, recording who aborted it, when, the status ``found``, the caller's ``pid``
        and its ``channel``, the evidence an `abort` that needs no token leaves (REQ-720 BR-14,
        BR-16); its trust is revoked and its state carried as ``carry`` says
        (:data:`CARRY_WORKING_COPY` or :data:`CARRY_ENGINE_OWNED`); any approval token held for
        it is discarded, as its answer token is when its status leaves `blocked` (REQ-720
        BR-15), and it leaves the merge queue, so an approval recorded before it was blocked is
        never executed; one run-outcome line, ``failed`` / ``aborted``; one printed line,
        naming any repository the engine already merged for it; and an approval held behind it
        is released (REQ-719 BR-2, BR-19)."""
        run.exec.update({"abortedBy": by, "abortedAt": el.now(), "abortedFrom": found,
                         "abortedPid": pid,
                         "abortedChannel": channel if channel in ("skill", "shell") else "other"})
        run.status = "failed"
        self.revoke_trust(run)
        self._carry(run, None if carry == CARRY_WORKING_COPY else {})
        self.tokens.pop(run.req, None)
        if run.req in self.queue:
            self.queue.remove(run.req)
        self._emit(run, "failed", "aborted")
        urls = self._pr_urls(run)
        merged = [rid for rid in run.doc.get("mergedRepos") or [] if rid in run.doc["repos"]]
        # Who aborted it is the caller's text: one printable line on the dashboard (REQ-720).
        line = "%s aborted by %s; working copy left at %s, branch %s%s%s" % (
            run.req, _one_line(by, 80), run.wc, run.doc["branch"], ", PR %s" % ", ".join(urls) if urls else "",
            "; already merged: %s" % ", ".join(merged) if merged else "")
        self.say(line)
        self._release_holds()
        return line

    def _pr_urls(self, run):
        """The PR URLs recorded for ``run``: its plan's, the engine's own record, else each
        repo's ``prUrl`` in the primary path's state that parses as a PR on the run's forge
        host and holds nothing but printable ASCII. State is the model's data, so a value
        that does not parse is not printed, and the printed line stays one line: the PR URL
        pattern's ``$`` admits a trailing newline."""
        doc = run.ledger().trusted()
        if doc and isinstance(doc.get("plan"), dict):
            return [pr["url"] for pr in doc["plan"].get("prs") or [] if pr.get("url")]
        repos = run.read_primary_state().get("repos")
        repos = repos if isinstance(repos, dict) else {}
        out = []
        for rid in [run.primary_repo] + sorted(r for r in run.doc["repos"]
                                               if r != run.primary_repo):
            entry = repos.get(rid)
            url = entry.get("prUrl") if isinstance(entry, dict) else None
            try:
                es.parse_pr_url(url, self.host_of(run))
            except es.SafetyError:
                continue
            if any(not "!" <= ch <= "~" for ch in url):
                continue
            out.append(url)
        return out

    def _run(self, req):
        es.valid_req(req)
        run = self.runs.get(req)
        if run is None:
            path = el.find_run(self.primary, req, self.environ)
            if path is None:
                raise Refused("%s has no exec run in this repo" % req)
            run = Run.load(path)
            self.runs[req] = run
        return run

    # ---- ordering (REQ-483) ----------------------------------------------------------
    def footprint(self, run):
        doc = run.ledger().trusted()
        if doc:
            return set(doc["plan"]["changedPaths"])
        box = self.box(run)
        ib = run.doc["integrationBranch"]
        ref = "refs/remotes/origin/%s" % run.doc["branch"]
        if eg.fetch_branch(box, run.primary_path, run.doc["branch"]) is None:
            return set()
        out = box.git(run.primary_path, ["diff", "--name-only", "origin/%s...%s" % (ib, ref)])
        return {ln for ln in out.stdout.splitlines() if ln}

    def component(self, run):
        text = eg.show_blob(self.box(run), run.primary_path,
                            "origin/%s" % run.doc["integrationBranch"],
                            run.doc["specDir"] + "/requirement.md")
        return eg.frontmatter_flag(text or "", "component")

    @staticmethod
    def rank(run):
        doc = run.ledger().trusted()
        stamps = [p.get("createdAt", "") for p in (doc or {}).get("plan", {}).get("prs", [])]
        return (min(stamps) if stamps else "~", int(run.req.split("-")[1]))

    def ahead_of(self, run):
        """The earliest not-yet-merged overlapping REQ ranked ahead, or None (BR-10)."""
        mine = self.footprint(run)
        for other in sorted(self.all_runs(), key=self.rank):
            if other.req == run.req:
                break
            if other.status in TERMINAL:
                continue
            theirs = self.footprint(other)
            overlap = (mine & theirs) if mine and theirs else (
                self.component(run) == self.component(other))
            if overlap:
                return other.req
        return None

    def _release_holds(self):
        for run in self.all_runs():
            hold = run.doc.get("holdBehind")
            if hold and self._hold_cleared(hold):
                run.doc["holdBehind"] = None
                run.save()

    def _hold_cleared(self, hold):
        """Whether nothing is left to wait for behind ``hold``: its run here is terminal, or,
        when this supervisor has not loaded it, its newest run on disk is terminal or it has
        none. An `abort` or a `reject` made with no supervisor loads only the run it ends, and
        `resume` skips a terminal run, so the hold is read from disk (REQ-719 BR-2). A run
        that cannot be loaded keeps the hold."""
        ahead = self.runs.get(hold)
        if ahead is not None:
            return ahead.status in TERMINAL
        path = el.find_run(self.primary, hold, self.environ)
        if path is None:
            return True
        try:
            return Run.load(path).status in TERMINAL
        except (Refused, KeyError):
            return False

    def next_ready(self):
        self._release_holds()
        for req in list(self.queue):
            if not self.runs[req].doc.get("holdBehind"):
                self.queue.remove(req)
                return self.runs[req]
        return None

    def drain(self):
        """Every approved REQ whose hold has cleared, one at a time."""
        while True:
            with self.lock:
                run = self.next_ready()
            if run is None:
                return
            self.execute(run)

    # ---- the one-way moves -----------------------------------------------------------
    def rehalt(self, run, field):
        """BR-11: the approval was for something else. A fresh plan, a fresh approve."""
        state = run.read_primary_state()
        try:
            plan = self.compute_plan(run, state)
        except (eg.GateError, eg.Mismatch, es.SafetyError) as exc:
            # Two open PRs for the head ref have no one plan. The old plan stands, so the
            # operator sees what is wrong and the next approve is refused the same way.
            plan = run.ledger().read()["plan"]
            run.doc.setdefault("notes", []).append("the plan could not be recomputed: %s" % exc)
        run.ledger().supersede(plan, field)
        # A fresh plan carries a fresh exec-path gate result (REQ-662 BR-17).
        self._exec_path_events(run, plan)
        run.status = "awaiting_approval"
        run.doc["holdBehind"] = None
        self._carry(run, {})
        self.say("%s re-halted: %s no longer matches what was approved" % (run.req, field))
        self.announce(run, self.mint(run))

    def _recheck(self, run):
        hits = []
        for rid, spec in run.doc["repos"].items():
            hits += eg.exit_checks(self.box(run), spec["path"],
                                   run.doc["integrationBranches"][rid], run.doc["branch"],
                                   run.doc["launchTip"][rid], self.recorded_merges())
        return hits

    def execute(self, run):
        """Everything one approval covers, in order (BR-11, BR-13, BR-14)."""
        with self.lock:
            if run.status in TERMINAL:
                # It ended after it left the queue: a terminal run is never merged.
                self.say("%s is %s: nothing is merged for it" % (run.req, run.status))
                return
        box = self.box(run)
        try:
            doc = run.ledger().trusted()
            if not doc or not (doc.get("decision") or {}).get("decision") == "approved":
                run.violation("the ledger changed between the approval and the merge")
                self._block(run, run.read_primary_state(), "%s: the ledger does not match the "
                            "run record" % PROTOCOL)
                return
            try:
                # Read again before anything merges: a run approved behind a hold waits, and the
                # verdict may have changed since approve read it (REQ-662 BR-11, BR-18).
                self._gate(self.adapter(run), run.doc["binary"], "approve")
            except Refused as exc:
                self.say("%s: the merge is refused: %s" % (run.req, exc))
                self.rehalt(run, "the adapter's verdict")
                return
            run.status = "merging"
            self._write_status(run)
            plan = doc["plan"]
            hits = self._recheck(run)
            if hits:
                for hit in hits:
                    run.violation(hit)
                if not self._all_merged(run, plan):
                    self._block(run, run.read_primary_state(),
                                "%s: %s" % (PROTOCOL, "; ".join(hits)))
                    return
            # Before the final push (a rebase's) and the merge, what the engine rendered and hid
            # goes back to what it was at launch (REQ-662 BR-17).
            self.restore_surfaces(run)
            for pr in plan["prs"]:
                outcome = self._merge_one(run, pr, plan)
                if outcome != "merged":
                    return
            self._after_merge(run, plan)
        except es.RuleBViolation as exc:
            run.violation(str(exc))
            self._block(run, run.read_primary_state(), "%s: %s" % (PROTOCOL, exc))
        except (eg.GateError, es.SafetyError) as exc:
            self._terminal(run, "failed", "setup-error", {}, note=str(exc))
        finally:
            box.save()

    def _all_merged(self, run, plan):
        """A PR merged behind the orchestrator's back still gets its record (BR-11)."""
        for pr in plan["prs"]:
            repo = run.doc["repos"][pr["repo"]]["path"]
            view = es.kv(self.box(run).forge("adlc_forge_pr_view", [pr["url"], "--fields", "state"],
                                             repo).stdout)
            if view.get("state") != "MERGED":
                return False
        return True

    def _merge_one(self, run, pr, plan):
        box = self.box(run)
        rid = pr["repo"]
        repo = run.doc["repos"][rid]["path"]
        ib = run.doc["integrationBranches"][rid]
        branch = run.doc["branch"]
        host = self.host_of(run)
        eg.fetch_branch(box, repo, branch)
        try:
            eg.verify_pr(box, repo, pr, branch, ib, host)
        except eg.Mismatch as exc:
            if exc.field == "state" and "MERGED" in str(exc):
                run.violation("PR %s is already MERGED before the orchestrator merged it"
                              % pr["url"])
                # verify_pr's read found it MERGED: that read is the close-out's (BUG-300).
                pr["mergedRead"] = "MERGED"
                self._note_merged(run, rid)
                return "merged"
            self.rehalt(run, exc.field)
            return "rehalt"
        attempts = 0
        while True:
            oid = pr["headRefOid"]
            rc, files = self._trial(run, repo, oid, ib)
            if rc == 0:
                break
            if rc != 1:
                self._terminal(run, "failed", "setup-error", {},
                               note="trial merge rc=%d on %s" % (rc, pr["url"]))
                return "failed"
            if attempts >= int(run.doc["config"]["auto_rebase_max_attempts"]):
                self._hold(run, files, attempts)
                return "blocked"
            attempts += 1
            verdict = self._rebase(run, rid, pr, plan)
            if verdict != "clean":
                return verdict
        return self._merge_pinned(run, rid, pr)

    def _trial(self, run, repo, oid, ib):
        box = self.box(run)
        path = run.file("trial-%s" % oid[:12])
        if os.path.exists(path):
            eg.remove_worktree(box, repo, path)
        eg.add_detached(box, repo, path, oid)
        try:
            return eg.trial_merge(box, repo, path, ib)
        finally:
            eg.remove_worktree(box, repo, path)

    def _hold(self, run, files, attempts):
        entry = {"blockedBy": "manual", "conflictFiles": files, "holdState": "needs-manual-rebase",
                 "rebaseAttempts": attempts,
                 "unblockCondition": "resolve the conflict on the branch by hand, then push"}
        # One step, as in `_block`: an `abort` waits until the run-outcome line is written.
        with self.lock:
            state = run.read_primary_state()
            state["blockers"] = [entry]
            run.status = "blocked"
            self.revoke_trust(run)
            self._carry(run, state)
            self._emit(run, "blocked", "merge-conflict")
            self.say("%s blocked: a person must resolve %s" % (run.req, ", ".join(files)))
            self._announce_blocked(run)

    def _rebase(self, run, rid, pr, plan):
        """BR-12, in a detached worktree of the orchestrator's own."""
        box = self.box(run)
        # The rebase reads objects from the shared store and pushes what it writes, so the
        # store is held to the last launch's exit check first, as the next launch's would be: a
        # change made since by a process the sweep missed blocks the run before anything is
        # rebased or pushed (REQ-726 Phase 5). No record (a harness with no sandbox) is none.
        texts = box.object_problems(run.file(OBJECT_STORE), keep=True)
        if texts:
            for text in texts:
                box.log("protocol_violation", [text], "", None)
                run.violation(text)
            self._block(run, run.read_primary_state(),
                        "the object store changed after the last launch: %s" % "; ".join(texts))
            return "blocked"
        repo = run.doc["repos"][rid]["path"]
        ib = run.doc["integrationBranches"][rid]
        branch = run.doc["branch"]
        recorded = pr["headRefOid"]
        if eg.fetch_branch(box, repo, branch) != recorded:
            self.rehalt(run, "headRefOid")
            return "rehalt"
        path = run.file("rebase-%s" % recorded[:12])
        if os.path.exists(path):
            eg.remove_worktree(box, repo, path)
        eg.add_detached(box, repo, path, recorded)
        try:
            result = eg.rebase_detached(box, repo, path, ib, recorded, pr["changedPaths"])
            if result["outcome"] == "conflict":
                self._hold(run, result["files"], 1)
                return "blocked"
            if result["outcome"] == "mismatch":
                self._block(run, run.read_primary_state(), result["detail"])
                return "blocked"
            push = box.git(repo, ["push", "--force-with-lease=%s:%s" % (branch, recorded), "origin",
                                  "HEAD:refs/heads/%s" % branch], cwd=path)
            if push.returncode != 0:
                self.rehalt(run, "headRefOid")
                return "rehalt"
            pr["headRefOid"] = result["oid"]
            run.ledger().update_plan(plan)
            if run.doc.get("lane") == "lite":
                rc, out = eg.lane_check_rerun(box, repo, path, ib)
                if rc != 0:
                    self._block(run, run.read_primary_state(),
                                "the lane check failed on the rebased diff: %s" % out.strip())
                    return "blocked"
        finally:
            eg.remove_worktree(box, repo, path)
        return "clean"

    def _merge_pinned(self, run, rid, pr):
        box = self.box(run)
        repo = run.doc["repos"][rid]["path"]
        self._ready(box, pr["url"], repo)
        res = box.forge("adlc_forge_pr_merge", [pr["url"], "--squash", "--delete-branch",
                                                "--match-head-commit", pr["headRefOid"]], repo)
        out = es.kv(res.stdout)
        if res.returncode != 0 or out.get("state") != "MERGED":
            try:
                eg.verify_pr(box, repo, pr, run.doc["branch"], run.doc["integrationBranches"][rid],
                             self.host_of(run))
            except eg.Mismatch as exc:
                self.rehalt(run, exc.field)
                return "rehalt"
            if out.get("error_class") == "merge-blocked-by-policy":
                # Checks re-running after a rebase, a review, a moved base: the PR is still
                # the one approved, so it waits for a fresh approve rather than failing.
                run.doc.setdefault("notes", []).append(
                    "merge of %s refused: %s" % (pr["url"], out.get("raw", "")))
                self.rehalt(run, "merge refused by policy")
                return "rehalt"
            self._terminal(run, "failed", "merge-unverified", {},
                           note="merge of %s failed: %s" % (pr["url"], res.stdout.strip()))
            return "failed"
        view = es.kv(box.forge("adlc_forge_pr_view", [pr["url"], "--fields", "state,mergeCommit"],
                               repo).stdout)
        if view.get("mergeCommit"):
            run.doc["recordedMerges"].append(view["mergeCommit"])
        pr["mergeCommit"] = view.get("mergeCommit", "")
        # The state this read returned is what the close-out's prompt states, and what its
        # precondition is (BUG-300): the session has no route for a forge read of its own.
        pr["mergedRead"] = view.get("state", "")
        box.log("one_way_move", ["merge", pr["url"], str(res.returncode), view.get("state", "")],
                repo, res.returncode)
        self._note_merged(run, rid)
        return "merged"

    @staticmethod
    def _ready(box, url, repo):
        """Flip a PR to ready just before the engine merges it (BUG-287).

        A forge refuses to merge a draft. Phase 6's fence flips the REQ's PR, and a session can
        leave it a draft. Since BUG-301 the engine opens the close-out's chore PR, not as a
        draft, so its flip is a no-op kept for a PR someone made a draft by hand. The flip is
        not a one-way move and is a no-op on a ready PR; its result is logged and never read,
        because the merge that follows is what says whether the PR could be merged."""
        res = box.forge("adlc_forge_pr_ready", [url], repo)
        box.log("pr_ready", [url, str(res.returncode)], repo, res.returncode)

    def _note_merged(self, run, rid):
        """Record that ``rid``'s PR merged: in the primary path's state, which the model's state
        is carried into, and in the run record, which only the engine writes and which is what
        `abort` names (REQ-719 BR-2)."""
        merged_repos = run.doc.setdefault("mergedRepos", [])
        if rid not in merged_repos:
            merged_repos.append(rid)
        state = run.read_primary_state()
        repos = state.get("repos") if isinstance(state.get("repos"), dict) else {}
        entry = repos.get(rid) if isinstance(repos.get(rid), dict) else {}
        entry["merged"] = True
        repos[rid] = entry
        state["repos"] = repos
        state.pop("blockers", None)
        run.write_primary_state(state)
        run.save()

    def _after_merge(self, run, plan):
        """The merge stands from here: a failure is a dashboard line, never a rollback."""
        try:
            self._deploy(run, plan)
            self.close_out(run, plan)
        except (Refused, eg.GateError, es.SafetyError, OSError, ValueError) as exc:
            self._close_out_failed(run, "failed", str(exc))
        if run.doc.get("deployFailed"):
            self._close_out_failed(run, "failed", run.doc["deployFailed"])
        self.cleanup(run)
        run.status = "merged"
        self.revoke_trust(run)
        self._write_status(run)
        self._emit(run, "merged")
        self.say("%s merged" % run.req)
        self.unblock_after(run)

    def _deploy(self, run, plan):
        box = self.box(run)
        deploy = plan.get("deployPlan")
        if not deploy:
            return
        # The deploy command the project configured, run by the shell the orchestrator
        # resolved, in the primary repo path (an operator-approved one-way move).
        configured = deploy["command"]
        argv = [box.tools["sh"], "-c", configured]
        res = box.tool(argv, run.primary_path)
        box.log("one_way_move", ["deploy", deploy["target"], str(res.returncode)],
                run.primary_path, res.returncode)
        if res.returncode != 0:
            run.doc["deployFailed"] = "deploy %s failed: %s" % (deploy["target"],
                                                                res.stderr.strip()[:200])
            self.say("%s deploy failed; the merge stands" % run.req)

    def _close_out_failed(self, run, status, reason):
        state = run.read_primary_state()
        state["closeOut"] = {"status": status, "reason": reason, "at": el.now()}
        run.write_primary_state(state)
        self.say("%s close-out: %s — %s" % (run.req, status, reason))

    def _evidence(self, run, plan):
        lines = ["Merged PRs:"]
        for pr in plan["prs"]:
            lines.append("- %s: state `%s` as the orchestrator read it, merge commit %s"
                         % (pr["url"], pr.get("mergedRead", ""), pr.get("mergeCommit", "")))
        lane = run.read_primary_state().get("lane")
        lines.append("Lane: %s" % json.dumps(lane) if lane else "Lane: full")
        lines.append("The run's final report:")
        lines.append(run.doc.get("finalReport") or "(none)")
        return "\n".join(lines)

    @staticmethod
    def _close_out_state_rel(run):
        """Where a close-out working copy holds its copy of the state: the spec directory's."""
        return os.path.join(run.doc["specDir"], "pipeline-state.json")

    def _close_out_state(self, run, path):
        """The primary repo path's pipeline-state.json copied into the close-out working copy
        ``path`` at the same spec-relative path, through the guarded write, so a link or a
        special file there refuses (REQ-662 ADR-7). Returns the copy's path, which the prompt
        names."""
        with open(run.primary_state_path(), encoding="utf-8") as fh:
            text = fh.read()
        rel = self._close_out_state_rel(run)
        esf.guarded_write(path, rel, text)
        return os.path.join(path, rel)

    def _carry_close_out(self, run, path):
        """The close-out's copy of the state, read back as data once the session has exited and
        merged into the primary path's as :meth:`_carry` merges a working copy's, never taking
        ``status``, ``exec`` or ``approval`` from it (REQ-662 ADR-7), and of the run-outcome keys
        the primary path's copy keeps, taking only ``lessonsWritten``, which the close-out
        itself produces (:data:`CLOSE_OUT_KEEPS`). The model wrote it: a link, a special file,
        one over ``exec_ledger.STATE_FILE_MAX_BYTES``, one nested too deep to parse or anything
        but one JSON object is no record, which the close-out's terminal-record check then
        fails."""
        rel = self._close_out_state_rel(run)
        full = os.path.join(path, rel)
        cap = el.STATE_FILE_MAX_BYTES
        why = "it is missing or is not one JSON object"
        try:
            esf.check(path, rel, "file")
            size = os.lstat(full).st_size if os.path.lexists(full) else 0
            if size > cap:
                doc, why = None, ("it is %d bytes, over the %d bytes a state file may hold, so it "
                                  "is not read" % (size, cap))
            else:
                doc = el.read_json(full, max_bytes=cap)
        except esf.SurfaceRefused as exc:
            doc, why = None, str(exc)
        except OSError as exc:
            doc, why = None, "it cannot be read: %s" % exc
        box = self.box(run)
        if not isinstance(doc, dict):
            box.log("close_out_state_carried", [rel], path, 1, detail={"record": False,
                                                                       "why": why})
            return
        merged = run.read_primary_state()
        taken, ignored = [], []
        for key, value in doc.items():
            if key in CLOSE_OUT_ENGINE_OWNED or (key in CLOSE_OUT_KEEPS and key in merged):
                if merged.get(key) != value:
                    ignored.append(key)
                continue
            if merged.get(key) != value:
                taken.append(key)
            merged[key] = value
        run.write_primary_state(merged)
        box.log("close_out_state_carried", [rel], path, 0, detail={
            "record": True, "taken": sorted(taken), "ignored": sorted(ignored)})

    @staticmethod
    def _unread_merge(plan):
        """Close-out rule 1's refusal for the first PR the orchestrator did not read back
        ``MERGED``, else None. The close-out's prompt states that read in place of a forge read
        of the session's own (BUG-300), so a PR without it gets no close-out."""
        if not plan["prs"]:
            return "close-out refused: no merged PR to close out"
        for pr in plan["prs"]:
            state = pr.get("mergedRead") or "unread"
            if state != "MERGED":
                return "close-out refused: %s PR %s is %s, not MERGED" % (pr["repo"], pr["url"],
                                                                          state)
        return None

    def close_out(self, run, plan):
        """The one place a session resumes: lesson drafting is model work (BR-14, BR-25). On
        an adapter whose ``close_out`` is ``launch`` (REQ-662 ADR-32) the close-out session is
        a fresh launch in the close-out copy instead, from the ``launch`` template, with the
        same render, write roots and state-file carry; it needs no session id, and its
        transcript and version are read as a launch's."""
        box = self.box(run)
        adapter = self.adapter(run)
        by_launch = adapter.close_out == "launch"
        refused = self._unread_merge(plan)
        if refused:
            self._close_out_failed(run, "failed", refused)
            return
        sid = None if by_launch else run.exec.get("sessionId")
        if not by_launch and not sid:
            self._close_out_failed(run, "failed", "no session id")
            return
        if not by_launch and not adapter.can_resume:
            self._close_out_failed(run, "failed", "resume is impossible: harness %s declares "
                                   "no resume" % adapter.name)
            return
        try:
            self._gate(adapter, run.doc["binary"], "close-out", run)
        except Refused as exc:
            self._close_out_failed(run, "failed", str(exc))
            return
        help_out = subprocess.run([run.doc["binary"], "--help"], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, universal_newlines=True,
                                  env=self._child_env(run)).stdout
        if adapter.block.get("config_isolation") and not adapter.isolation_available(help_out):
            self._close_out_failed(run, "failed", "harness config isolation unavailable")
            return
        ib = run.doc["integrationBranch"]
        repo = run.primary_path
        branch = "chore/%s-close-out" % run.req
        path = os.path.join(repo, ".worktrees", "%s-close-out" % run.req)
        eg.fetch_integration(box, repo, ib)
        # The tip the close-out branch is cut from: its commit must descend from it (BUG-301).
        base = eg.rev_parse(box, repo, "refs/remotes/origin/%s" % ib)
        res = box.git(repo, ["worktree", "add", "--no-track", "-b", branch, path,
                             "refs/remotes/origin/%s" % ib])
        if res.returncode != 0:
            self._close_out_failed(run, "failed", "close-out worktree: %s" % res.stderr.strip())
            return
        run.doc["closeOutWorkingCopy"] = path
        # The close-out working copy gets its own render and checks, for the resume's branch
        # (REQ-662 BR-4, BR-7, BR-15, BR-16), or the close-out launch's (ADR-32).
        try:
            mode = _commit_mode(run)
            self.prepare_surfaces(run, [path], branch, "launch" if by_launch else "resume")
            self._regate(run, mode, "close-out")
        except Refused as exc:
            self._close_out_failed(run, "failed", str(exc))
            return
        try:
            self.grant_trust(run, path)
        except Refused as exc:
            self._close_out_failed(run, "failed", str(exc))
            return
        # The close-out writes its own working copy and the primary repo's pipeline-state.json
        # (close-out rule 3), nothing else (BUG-265): that file's spec directory through
        # add_dir_flag, or, on a harness that cannot add a directory, a copy of the file in the
        # working copy that is carried back after the session (REQ-662 ADR-7).
        added = os.path.join(repo, run.doc["specDir"])
        carried = None
        if not adapter.can_add_dir:
            try:
                carried = self._close_out_state(run, path)
            except (esf.SurfaceRefused, OSError) as exc:
                self.revoke_trust(run, path)
                self._close_out_failed(run, "failed", "the close-out's state file: %s" % exc)
                return
        try:
            deploy = (plan.get("deployPlan") or {}).get("command", "")
            # The close-out launch's own sandbox commit mode, decided for its working copy by
            # `prepare_surfaces` above (REQ-726 ADR-8).
            data = ep.closeout_prompt(self.toolkit, run.req, branch, path,
                                      self._evidence(run, plan), deploy,
                                      adapter=self.adapter(run), state_file=carried,
                                      commit_mode=_commit_mode(run),
                                      runner=run.doc.get("runnerLauncher"),
                                      primary=run.primary_path,
                                      tag=self._send_tag(run, self.adapter(run)))
        except (ep.PromptBuildError, ep.PromptRefused) as exc:
            self._prompt_refused(run.req, exc)
            self._close_out_failed(run, "failed", str(exc))
            return
        el.atomic_write(run.file("close-out-prompt.txt"), data)
        # No --harness-flag reaches the close-out, as before REQ-662. An argv the adapter or the
        # closed-world check refuses fails the close-out, its trust revoked; the merge stands.
        roots, second = ([path, added], added) if carried is None else ([path], None)
        try:
            argv = self._argv(run, "close-out.json", resume=sid, wc=path, branch=branch,
                              write_roots=roots, add_dir=second, operator=[])
        except (ea.ExecRefused, Refused) as exc:
            self.revoke_trust(run, path)
            self._close_out_failed(run, "failed", str(exc))
            return
        started = time.time()
        try:
            proc = self._spawn(run, argv, run.file("close-out-prompt.txt"), path, "close-out")
        except StoreChanged as exc:
            # The object store changed after the last launch's exit check: a Rule B violation,
            # recorded, and the close-out fails before its session or its push; the merge
            # stands and the cleanup still runs (REQ-726 Phase 5).
            self.revoke_trust(run, path)
            self._close_out_failed(run, "failed", str(exc))
            return
        except (OSError, Refused) as exc:
            # The binary went, or stopped being executable, since the pre-flight, or its launch
            # record could not be written (REQ-726 ADR-6): the close-out fails, its trust
            # revoked; the merge stands (REQ-662 BR-5).
            self.revoke_trust(run, path)
            self._close_out_failed(run, "failed", "the close-out's harness could not be "
                                   "started: %s" % exc)
            return
        run.exec.update({"closeOutPid": proc.pid, "closeOutPidStart": None, "closeOutLive": True})
        self._write_status(run)
        # Saved with the pid first, so a nested launch finds it at once (REQ-662 BR-18).
        run.exec["closeOutPidStart"] = process_start(proc.pid)
        run.save()
        rc = proc.wait()
        self.reap(run, proc.pid)
        result = self._read_result(run, "close-out.json")
        stderr = self._read_text(run.file("close-out.stderr.log")) or ""
        run.exec["closeOutLive"] = False
        run.save()
        # The resumed session's transcript, from the resume's own prompt on, read as the
        # launch's is: its denials join the result before the line events and the stream
        # checks (REQ-662 ADR-24). A close-out launch's is a launch's, whole (ADR-32).
        unread = self._denial_record(run, result, "close-out-prompt.txt", started,
                                     "closeOutDenialRecord", "close-out", path,
                                     resume=not by_launch)
        # Recorded before any branch below decides how the close-out ends (REQ-726 ADR-7).
        self._line_events(run, "close-out.json", result, stderr)
        surface_hits = self.verify_surfaces(run, [path], "exit")
        surface_hits += self._object_store_hits(run, halt=False)
        # The resumed session's stream is read as the launch's is (REQ-662 ADR-14, ADR-16).
        sandboxed, denied = self._stream_hits(adapter, result, stderr)
        if sandboxed:
            # Recorded as the other close-out checks record theirs (:meth:`_object_store_hits`).
            box.log("protocol_violation", [sandboxed], "", None)
            run.violation(sandboxed)
            surface_hits.append(sandboxed)
        self.revoke_trust(run, path)
        if surface_hits:
            # A surface or the policy folder changed while the close-out ran: a Rule B violation,
            # so nothing it wrote is carried back and its chore PR is not gated or merged. The
            # REQ's merge stands (REQ-662 BR-15).
            self._close_out_failed(run, "failed", "%s: %s" % (PROTOCOL, "; ".join(surface_hits)))
            return
        if denied:
            # The harness carried on after a denial: whatever the resumed session claims, nothing
            # it wrote is carried back or merged (REQ-662 ADR-16), its stream cut short or not.
            self._close_out_failed(run, "failed",
                                   self._denied_reason(result, adapter.refusal_line(stderr)))
            return
        if by_launch and not result["session_id"]:
            # A close-out launch whose output names no session fails at its exit, as a resume
            # that loses its id does: nothing it did can be bound to a record (ADR-32). A turn
            # the harness ended on an error names none, so its own words go with it (BUG-305).
            said = "; the harness said, rc %s: %s" % (rc, self._harness_said(result)) \
                if result["is_error"] is True else ""
            self._close_out_failed(run, "failed", "no session id: the close-out's launch "
                                   "output named no session (REQ-662 ADR-32)%s" % said)
            return
        if unread:
            # A resumed session whose transcript cannot be bound or read may have been denied:
            # nothing it wrote is carried back or merged, as after a denial (ADR-24). The
            # harness's own words go with it where it ended the turn on an error (BUG-305).
            self._close_out_failed(run, "failed", self._unread_reason(
                unread, result, rc, ea.terminal_claim(result["text"])))
            return
        # A resume records no version of its own, so the session's record holds it to the
        # version that created it, and the record must show this resume appended to it (REQ-738
        # BR-8). A mismatch fails the close-out before anything it wrote is carried or pushed.
        # The file is the one the session was filed under on its first launch's date, so that
        # launch's start is searched too; the close-out's start is the floor its write must
        # clear. The resume's own output must name the session it resumed. A `log-lines`
        # record ignores `created`: a resume writes its own log, so only a log written since
        # the close-out started satisfies it (REQ-662 ADR-25).
        # A close-out launch records its own session, read as a launch's is (ADR-32).
        if by_launch:
            sid = result["session_id"]
            read = self._session_version(run, sid, started, "closeOutSessionVersion",
                                         "close-out")
        else:
            read = self._session_version(run, sid, started, "closeOutSessionVersion",
                                         "close-out", created=self._launch_started(run),
                                         resume=True, reported=result["session_id"])
        if read is not None and read["result"] != srec.MATCH:
            self._close_out_failed(run, "failed", self._version_note(read, "close-out", sid))
            return
        if carried is not None:
            self._carry_close_out(run, path)
        lines = (result["text"] or "").strip().split("\n")
        claim = ea.terminal_claim(result["text"])
        match = re.match(r"^Chore commit: ([0-9a-f]{40})\s*$", lines[1]) if len(lines) > 1 \
            else None
        if rc != 0 or claim != "closed-out" or match is None:
            session = "the close-out's launched session" if by_launch else "the resumed session"
            why = "%s ended %s, rc %s" % (session, claim, rc)
            if result["is_error"] is True and claim is None:
                # The harness's own words, so the operator learns why (BUG-305).
                why = "the harness ended %s with an error, rc %s: %s" \
                    % (session, rc, self._harness_said(result))
            self._close_out_failed(run, "failed", why)
            return
        if result["error"]:
            # Output that did not parse is never ok, however good its last message reads
            # (REQ-662 BR-6): the chore PR is not merged.
            self._close_out_failed(run, "failed", "the close-out's output did not parse: %s"
                                   % result["error"])
            return
        url = self._open_chore_pr(run, branch, match.group(1), base)
        if url:
            self._chore_gate(run, url, branch)

    def _open_chore_pr(self, run, branch, reported, base):
        """Push the close-out's commit and open its chore PR: the URL, or None with the
        close-out failed (BUG-301).

        No exec session can do either: the close-out view holds no push fence and no fence that
        opens a PR, and a session may not source a partial. So the session commits and reports
        the commit, and the engine pushes only that oid, once it is the branch's tip and descends
        from ``base``, the integration tip the branch was cut from. The push names the oid, not
        the branch, and runs from the primary repo, so nothing the session moved after it
        reported decides what leaves. The PR is the one ``_chore_gate`` then checks field by
        field, path by path, and merges."""
        box = self.box(run)
        repo = run.primary_path
        ib = run.doc["integrationBranch"]
        tip = eg.rev_parse(box, repo, "refs/heads/%s" % branch)
        if tip != reported:
            self._close_out_failed(run, "failed", "the close-out reported commit %s, but %s is "
                                   "at %s" % (reported, branch, tip or "no commit"))
            return None
        if not base or tip == base or box.git(repo, ["merge-base", "--is-ancestor", base,
                                                     tip]).returncode != 0:
            self._close_out_failed(run, "failed", "the close-out committed nothing on %s "
                                   "since %s" % (branch, base or "an unread integration tip"))
            return None
        subject = box.git(repo, ["log", "-1", "--format=%s", tip]).stdout.strip()
        prefix = "chore(%s): close-out" % run.req
        title = subject if subject.startswith(prefix) and len(subject) <= 200 else prefix
        push = box.git(repo, ["push", "origin", "%s:refs/heads/%s" % (tip, branch)])
        box.log("chore_pushed", [branch, tip, str(push.returncode)], repo, push.returncode)
        if push.returncode != 0:
            self._close_out_failed(run, "failed", "chore branch push: %s"
                                   % push.stderr.strip()[:200])
            return None
        body = ("Close-out of %s: the session's commit %s, pushed and opened by "
                "`adlc sprint-exec` (BUG-301)." % (run.req, tip))
        res = box.forge("adlc_forge_pr_create", ["--base", ib, "--head", branch, "--title", title,
                                                 "--body", body], repo)
        url = es.kv(res.stdout).get("url", "")
        box.log("chore_pr_opened", [url, branch, str(res.returncode)], repo, res.returncode)
        if res.returncode != 0 or not url:
            self._close_out_failed(run, "failed", "chore PR create: %s"
                                   % res.stdout.strip()[:200])
            return None
        return url

    def _chore_gate(self, run, url, branch):
        box = self.box(run)
        repo = run.primary_path
        ib = run.doc["integrationBranch"]
        host = self.host_of(run)
        try:
            es.parse_pr_url(url, host, "chore PR url")
        except es.SafetyError as exc:
            self._close_out_failed(run, "failed", "chore PR out of bounds: %s" % exc)
            return
        view, bad = eg.chore_pr_fields(box, repo, url, branch, ib, host, run.doc["origin"]["owner"],
                                       run.doc["origin"]["name"])
        if bad:
            self._close_out_failed(run, "failed", "chore PR out of bounds: %s" % bad)
            return
        oid = eg.fetch_branch(box, repo, branch)
        if oid != view.get("headRefOid"):
            self._close_out_failed(run, "failed", "chore PR out of bounds: headRefOid")
            return
        wrong = eg.chore_paths_verdict(box, repo, ib, oid, run.req)
        if wrong:
            self._close_out_failed(run, "needs-review", "; ".join(wrong)[:300])
            return
        self._ready(box, url, repo)
        res = box.forge("adlc_forge_pr_merge", [url, "--squash", "--delete-branch",
                                                "--match-head-commit", oid], repo)
        box.log("one_way_move", ["close-out merge", url, str(res.returncode)], repo, res.returncode)
        if res.returncode != 0:
            self._close_out_failed(run, "failed", "chore PR merge: %s" % res.stdout.strip()[:200])
            return
        view = es.kv(box.forge("adlc_forge_pr_view", [url, "--fields", "mergeCommit"],
                               repo).stdout)
        if view.get("mergeCommit"):
            run.doc["recordedMerges"].append(view["mergeCommit"])
        state = run.read_primary_state()
        if (state.get("closeOut") or {}).get("status") != "ok":
            self._close_out_failed(run, "failed", "the close-out wrote no terminal record")

    def cleanup(self, run):
        """Every working copy, touched or not, and the close-out's (BR-13). A trust grant still
        recorded for any of them, a close-out that stopped early or a supervisor that died
        between a grant and its revoke, is revoked first (REQ-662 BR-5). What the engine
        rendered and hid in each is restored next, and a removal that takes a working copy's
        own config with it is the engine's own gitdir change (REQ-662 BR-17). The launch record
        goes first (REQ-726 ADR-6), and the runner's launcher with it."""
        self._remove_launch_record(run)
        self._remove_launcher(run)
        self._revoke_grants(run)
        box = self.box(run)
        self.restore_surfaces(run)
        for spec in run.doc["repos"].values():
            res = self._gitdir_write(run, spec["path"], lambda: box.git(
                spec["path"], ["worktree", "remove", "--force", spec["workingCopy"]]))
            if res.returncode != 0:
                run.doc.setdefault("notes", []).append("cleanup of %s: %s" % (
                    spec["workingCopy"], res.stderr.strip()[:200]))
            box.git(spec["path"], ["branch", "-D", run.doc["branch"]])
            box.git(spec["path"], ["fetch", "--prune", "origin",
                                   "+refs/heads/*:refs/remotes/origin/*"])
            box.log("one_way_move", ["cleanup", spec["workingCopy"]], spec["path"], 0)
        close = run.doc.get("closeOutWorkingCopy")
        if close:
            self._gitdir_write(run, run.primary_path, lambda: box.git(
                run.primary_path, ["worktree", "remove", "--force", close]))
            box.git(run.primary_path, ["branch", "-D", "chore/%s-close-out" % run.req])

    def unblock_after(self, merged):
        """The post-merge unblock pass of /sprint Step 5 over this batch's held REQs."""
        held = []
        for run in self.all_runs():
            if run.status != "blocked":
                continue
            blockers = run.read_primary_state().get("blockers") or []
            if any(isinstance(b, dict) and b.get("blockedBy") == merged.req for b in blockers):
                held.append(run)
        for run in sorted(held, key=self.rank):
            self._rebase_held(run, merged.req)

    def _rebase_held(self, run, blocker):
        """Rebase and relaunch ``run``, held behind ``blocker``, which has merged. Its status is
        read again under the lock, and until the relaunch has started or failed `abort` and
        `answer` refuse it (:meth:`_rebasing_guard`), so neither acts on the same run between
        the check and the relaunch (REQ-719 BR-3)."""
        with self.lock:
            if run.status != "blocked":
                return
            distrusted = self._distrusted(run)
            if distrusted:
                # Before the rebase and its force-push, which would publish the distrusted
                # session's commits on a new base (BUG-319, LESSON-930).
                self.say("manual resume needed for %s (%s)" % (run.req, distrusted))
                return
            self.rebasing[run.req] = blocker
        try:
            self._rebase_and_relaunch(run, blocker)
        finally:
            with self.lock:
                self.rebasing.pop(run.req, None)

    def _rebasing_guard(self, req):
        """Refuse an op on ``req`` while the merge worker rebases it. Nothing changes."""
        if req in self.rebasing:
            raise Refused("%s is being rebased after %s merged; run the command again in a "
                          "moment" % (req, self.rebasing[req]))

    def _rebase_and_relaunch(self, run, blocker):
        box = self.box(run)
        ib = run.doc["integrationBranch"]
        repo = run.primary_path
        if not os.path.isdir(run.wc):
            self.say("manual resume needed for %s (worktree gone)" % run.req)
            return
        eg.fetch_integration(box, repo, ib)
        # The rebase checks out over a hidden path, so the working copy goes back to what it
        # was at launch first; the relaunch renders and hides again (REQ-662 BR-17).
        self.restore_surfaces(run, [run.wc])
        old = box.git(repo, ["rev-parse", "HEAD"], cwd=run.wc).stdout.strip()
        res = box.git(repo, ["rebase", "origin/%s" % ib], cwd=run.wc)
        if res.returncode != 0:
            files = [ln for ln in box.git(repo, ["diff", "--name-only", "--diff-filter=U"],
                                          cwd=run.wc).stdout.splitlines() if ln]
            box.git(repo, ["rebase", "--abort"], cwd=run.wc)
            state = run.read_primary_state()
            limit = int(run.doc["config"]["auto_rebase_max_attempts"])
            state["blockers"] = [{"blockedBy": "manual", "resolvedBlocker": blocker,
                                  "conflictFiles": files, "holdState": "needs-manual-rebase",
                                  "rebaseAttempts": limit}]
            run.write_primary_state(state)
            self.say("%s re-halted: rebase conflicts on %s" % (run.req, ", ".join(files)))
            return
        # The working copy is on the rebased tree now, so what it was at launch is gone: the
        # rebased index's blobs are recorded in its place and saved before the push and the
        # relaunch, so a restore after any failure from here, or after the supervisor dies,
        # writes the rebased content, never the pre-rebase blob over it (REQ-662 BR-17).
        hidden = (run.doc.get("hidden") or {}).get(run.wc)
        if isinstance(hidden, dict) and "launchBlobs" in hidden:
            manifest = (run.doc.get("surfaces") or {}).get(run.wc) or {}
            try:
                hidden["launchBlobs"] = esf.index_blobs(box, repo, run.wc, manifest)
            except (esf.SurfaceRefused, OSError) as exc:
                hidden.pop("launchBlobs")
                run.save()
                self.say("manual resume needed for %s (rebased, and its index could not be "
                         "read: %s)" % (run.req, exc))
                return
            run.save()
        branch = run.doc["branch"]
        push = box.git(repo, ["push", "--force-with-lease=%s:%s" % (branch, old), "origin",
                              "HEAD:refs/heads/%s" % branch], cwd=run.wc)
        if push.returncode != 0:
            self.say("manual resume needed for %s (rebased, push failed)" % run.req)
            return
        try:
            self._relaunch(run, None)
        except Refused as exc:
            self.say("manual resume needed for %s (%s)" % (run.req, exc))

    # ---- the supervisor --------------------------------------------------------------
    def bind(self):
        """The supervisor's socket, bound by its short relative name in its own directory,
        which stays this process's working directory (under :data:`CWD_LOCK`)."""
        self.sup_dir = self.sup_dir or el.create_run_dir(self.environ)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        with CWD_LOCK:
            os.chdir(self.sup_dir)
            server.bind("s")
        server.listen(8)
        return server

    def self_check(self, server):
        """Prove the peer-pid read on the socket :meth:`bind` just made, before this
        supervisor prepares, launches or takes over anything: connect to it once, accept, and
        require the kernel to report this process's own pid for that connection. Otherwise
        refuse, so a supervisor that could verify no caller does not start (REQ-720 BR-18,
        ADR-6). It shows the read works for a peer in this pid namespace, and nothing about a
        client outside it."""
        try:
            conn = unix_connect(self.sup_dir, 5)
        except OSError as exc:
            raise Refused("peer_pid_unreadable: this supervisor could not connect to its own "
                          "socket (%s), so no caller could be verified: nothing was prepared and "
                          "nothing launched" % exc)
        try:
            peer, _ = server.accept()
            try:
                pid = peer_pid(peer)
            finally:
                peer.close()
        finally:
            conn.close()
        if type(pid) is not int or pid != os.getpid():
            raise Refused("peer_pid_unreadable: the kernel reported %r for this supervisor's own "
                          "connection, not its pid %d, so no caller could be verified: nothing "
                          "was prepared and nothing launched" % (pid, os.getpid()))

    def serve_once(self, server, timeout):
        ready, _, _ = select.select([server], [], [], timeout)
        if not ready:
            return
        conn, _ = server.accept()
        with conn:
            conn.settimeout(5)
            data = b""
            try:
                while not data.endswith(b"\n"):
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                request = json.loads(data.decode("utf-8"))
                reply = self.dispatch(request, peer_pid(conn))
            except Refused as exc:
                reply = {"ok": False, "error": str(exc)}
            except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
                # A request of an unexpected shape is refused, and the supervisor, with the
                # tokens it holds, goes on serving (REQ-720).
                reply = {"ok": False, "error": "bad request: %s" % exc}
            try:
                conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))
            except OSError:
                pass

    def dispatch(self, request, pid):
        """One request from a client. ``pid`` is the kernel's peer pid for the connection
        (:func:`peer_pid`), and the only pid used: for the caller guard, the nested-launch
        guard and the ``callerPid`` recorded. The pid the request claims is never read for
        any of them. ``ping`` is answered first; any other op from a caller the kernel named
        no positive pid for is refused before a run is read (REQ-720 BR-16, BR-17, ADR-5).
        A request that is not one JSON object is a bad request, refused like any other, so
        the supervisor goes on serving."""
        if not isinstance(request, dict):
            raise Refused("bad request: a request is one JSON object")
        op = request.get("op")
        if op == "ping":
            # `answerTokens`: this supervisor holds answer tokens, which a client asks before
            # it sends `answer` (REQ-720 BR-20, ADR-5).
            return {"ok": True, "pid": os.getpid(), "answerTokens": True}
        if type(pid) is not int or pid <= 0:            # a bool is not a pid
            self._unverified_peer(op, request)
        marker = request.get("execRun")
        if marker is not None and not isinstance(marker, str):
            # A run's marker is its REQ id or nothing; any other shape is a bad request, never
            # a lookup key (REQ-720).
            raise Refused("bad request: execRun is a string")
        if op in NESTED_GUARDED:
            self.nested_guard(op, {"ADLC_EXEC_RUN": request.get("execRun")}, pid)
        env = {"ADLC_EXEC_RUN": request.get("execRun")} if request.get("execRun") else {}
        if op == "approve":
            shown = self.approve(request["req"], request.get("token"), request.get("gateToken"),
                                 request.get("ack", False), request.get("decidedBy", ""),
                                 request.get("channel", "shell"), pid, env)
            self.kick()
            return {"ok": True, "result": shown}
        if op == "reject":
            self.reject(request["req"], request.get("reason", ""), request.get("decidedBy", ""),
                        request.get("channel", "shell"), pid, env)
        elif op == "answer":
            text = request.get("text", "")
            if not isinstance(text, str):
                # Before the token is read: nothing is counted and nothing changes. A reply of
                # None would otherwise reach the engine's own relaunch text (REQ-720 BR-10).
                raise Refused("bad request: answer text must be a string")
            allow, invocation = self._op_allowance(request, pid)
            self.answer(request["req"], text, pid, env, allow, invocation,
                        token=request.get("token"), answered_by=request.get("decidedBy", ""),
                        channel=request.get("channel", "shell"))
        elif op == "abort":
            # The line the supervisor printed, so the client prints it too.
            return {"ok": True, "result": self.abort(request["req"], request.get("decidedBy", ""),
                                                     pid, env, request.get("channel", "shell"))}
        elif op == "reissue":
            # A run at the gate gets fresh approve tokens, a blocked run a fresh answer token
            # that replaces the one before it. Each is printed here alone: the reply holds
            # none (REQ-720 BR-2, BR-11). It has the guards of the verb that spends the
            # token: the nested-launch guard above, the caller guard and the rebase guard
            # (LESSON-781).
            with self.lock:
                run = self._run(request["req"])
                if run.status not in ("awaiting_approval", "blocked"):
                    raise Refused("%s is %s" % (run.req, run.status))
                self.caller_guard(run, env, pid)
                self._rebasing_guard(run.req)
                if run.status == "blocked":
                    self._mint_answer(run, "reissue")
                    self._announce_blocked(run)
                else:
                    self.announce(run, self.mint(run))
            return {"ok": True,
                    "result": "%s: fresh tokens are on the supervisor's dashboard" % run.req}
        else:
            raise Refused("unknown op %r" % op)
        return {"ok": True}

    def _unverified_peer(self, op, request):
        """Refuse ``op`` from a caller the kernel named no positive pid for: nothing can show
        it is outside a run. Nothing in a run is changed, spent or replaced, and no Rule B
        violation is written, since nothing showed the caller came from one. The event is
        written to the named run's log only when this supervisor already holds that run; no
        run is loaded for it. The event holds the pid the request claims, under
        ``claimedPid``. `abort`'s refusal names the way round: with no supervisor, the client
        acts in its own process (REQ-720 BR-17, ADR-5; REQ-719 BR-3)."""
        req = request.get("req")
        run = self.runs.get(req) if isinstance(req, str) else None
        if run is not None:
            Toolbox(run.path, self.toolkit, self.environ).log(
                "dispatch_unverified_peer", [str(op)], None, None,
                detail={"op": op, "req": req, "claimedPid": request.get("callerPid")})
        message = ("dispatch_unverified_peer: %s refused: the kernel reported no process id for "
                   "the caller, so it cannot be shown to be outside a run" % (_one_line(op, 40),))
        if op == "abort":
            message += ("; to end the run, stop the supervisor and run `adlc sprint-exec abort "
                        "%s` again: with no supervisor it acts in your own process"
                        % _one_line(req, 40))
        raise Refused(message)

    @staticmethod
    def _op_allowance(request, pid):
        """``(allow_unverified, invocation)`` an op carries: the --allow-unverified its own
        invocation received, and that invocation as the ledger records it, with the caller's
        pid as the kernel reported it, never the pid the request claims. Never this
        supervisor's own flag (REQ-662 BR-18; REQ-720 BR-16)."""
        if request.get("allowUnverified") is not True:
            return False, None
        inv = request.get("invocation")
        if not isinstance(inv, dict) or not isinstance(inv.get("id"), str) or not inv["id"] \
                or not isinstance(inv.get("startedAt"), str):
            raise Refused("bad request: --allow-unverified without the invocation that received "
                          "it")
        return True, {"id": inv["id"], "pid": pid, "startedAt": inv["startedAt"]}

    def kick(self):
        """One worker at a time: merges are serialized, approvals stay responsive."""
        if self.worker is None or not self.worker.is_alive():
            self.worker = threading.Thread(target=self.drain, daemon=True)
            self.worker.start()

    def done(self):
        return not self.pending and not self.children and all(
            r.status in TERMINAL for r in self.all_runs()) and (
            self.worker is None or not self.worker.is_alive())

    def supervise(self, server):
        stop = []
        signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
        signal.signal(signal.SIGINT, lambda *_: stop.append(1))
        try:
            while not stop and not self.done():
                with self.lock:
                    self.poll_once()
                if self.queue:
                    self.kick()
                self.serve_once(server, 0.2)
        finally:
            server.close()
            shutil.rmtree(self.sup_dir, ignore_errors=True)
        return 0

    def resume(self):
        """A new supervisor over this repo's unfinished runs. Fresh tokens at the gate, and a
        fresh answer token for each blocked run, whichever engine blocked it: nothing is
        migrated, and a token the stopped supervisor printed answers nothing here (REQ-720
        BR-12, BR-19)."""
        if self.environ.get("ADLC_EXEC_RUN"):
            raise Refused("%s: resume attempted from inside a run" % PROTOCOL)
        for path in el.run_dirs(self.environ):
            try:
                run = Run.load(path)
            except Refused:
                continue
            if run.doc.get("primary") != self.primary or run.status in TERMINAL:
                continue
            newest = el.find_run(self.primary, run.req, self.environ)
            if newest != path:
                continue
            if client_call(run, {"op": "ping"}) is not None:
                raise Refused("%s is held by a live supervisor" % run.req)
            self.runs[run.req] = run
        # Before these runs are this supervisor's: a grant a run that ended still records for a
        # user config one of them uses is revoked (REQ-662 BR-5).
        configs = set()
        for run in self.all_runs():
            try:
                adapter = self.adapter(run)
                if adapter.trust_grant not in et.NO_FILE:
                    configs.add(self._trust_file(adapter)[0])
            except (ea.ExecRefused, Refused):
                continue
        self.sweep_grants(configs)
        if not self.runs:
            raise Refused("no unfinished exec run in this repo")
        for run in self.all_runs():
            run.doc["supervisorDir"] = self.sup_dir
            run.save()
            if run.status == "awaiting_approval":
                self.announce(run, self.mint(run))
            elif run.status == "blocked":
                self._mint_answer(run, "resume")
                self._announce_blocked(run)
            elif run.status in ("approved", "merging"):
                self.queue.append(run.req)


def _one_line(value, limit=200):
    """``value`` as text that stays on one dashboard line: every character that is not
    printable (a control character, a line or paragraph separator) becomes a space, and the
    text is cut at ``limit``. State is the session's to write, and a row holds lines an
    operator copies (REQ-719)."""
    return "".join(c if c.isprintable() else " " for c in str(value))[:limit]


def _launches(where):
    """The launches a row line names, each once and in order: ``launch 1, launch 2``, with the
    close-out's as ``the close-out``."""
    seen = list(dict.fromkeys(_one_line(launch, 20) for launch in where))
    return ", ".join("the close-out" if launch == "close-out" else "launch %s" % launch
                     for launch in seen)


def _line_event_lines(events):
    """The row's lines for a run's line events (REQ-726 ADR-7, BR-20): none for a run with
    none, so its row is today's; else one count line, then each distinct refusal's words once,
    each fence contained and never rerun, and each Git index-lock line in a launch that had the
    commit roots, with the launches each was seen in. The words are the harness's, or a
    command's that a session ran, so every field goes through :func:`_one_line` (LESSON-917)."""
    if not isinstance(events, list):
        return []
    refused, stranded, failed = {}, {}, {}
    counts = {"refused": 0, "contained": 0}
    for event in events:
        if not isinstance(event, dict):
            continue
        kind, where = event.get("kind"), event.get("launch")
        if kind == "refused":
            counts["refused"] += 1
            refused.setdefault(_one_line(event.get("line"), 300), []).append(where)
        elif kind == "contained":
            counts["contained"] += 1
            if not event.get("rerun"):
                stranded.setdefault(_one_line(event.get("fence"), 300), []).append(where)
        elif kind == SANDBOX_COMMIT_FAILED:
            failed.setdefault(_one_line(event.get("line"), 500), []).append(where)
    if not (counts["refused"] or counts["contained"] or failed):
        return []
    lines = ["  lines: %d refused, %d fence calls contained (a lower bound)"
             % (counts["refused"], counts["contained"])]
    lines += ["  refused (%s): %s" % (_launches(where), words) for words, where in refused.items()]
    lines += ["  contained and never rerun (%s): %s" % (_launches(where), fence)
              for fence, where in stranded.items()]
    lines += ["  sandboxed commit failed, the commit roots did not hold (%s): %s"
              % (_launches(where), words) for words, where in failed.items()]
    return lines


def render_row(run, violations=(), answer_token=None):
    """One dashboard row, and for a run at the gate what approval will perform.

    A blocked run's `answer` line hands ``answer_token`` to the client on its standard input,
    never as an argument; only the supervisor's dashboard passes one, and every other reader
    (``status``) shows ``<token>`` in its place (REQ-720 BR-2, BR-4, ADR-2)."""
    state = {}
    try:
        state = run.read_wc_state() or run.read_primary_state()
    except OSError:
        pass
    # The state file is the session's to write: a phase that is not 0 to 8 is not shown, and
    # no value of it can carry a second line into the row (REQ-719).
    phase = state.get("currentPhase")
    phase = phase if type(phase) is int and 0 <= phase <= 8 else "?"
    hold = run.doc.get("holdBehind")
    shown = run.status
    if run.status == "approved":
        shown = "approved (queued behind %s)" % hold if hold else "approved"
    elif run.status == "awaiting_approval":
        shown = "Awaiting approval"
    elif run.status == "stalled":
        shown = "stalled since %s, pid %s alive" % (run.exec.get("stalledAt"), run.exec.get("pid"))
    lines = ["| %s | %s/8 | %s | exec:%s | %s |" % (run.req, phase, shown, run.doc["harness"],
                                                   run.exec.get("startedAt"))]
    doc = run.ledger().trusted()
    if doc and run.status in ("awaiting_approval", "approved"):
        plan = doc["plan"]
        for pr in plan["prs"]:
            lines.append("  merge #%s (%s, head %s, oid %s) into %s"
                         % (pr["number"], pr["repo"], run.doc["branch"], pr["headRefOid"],
                            run.doc["integrationBranches"][pr["repo"]]))
        lines.append("  if the branch must rebase: --force-with-lease push of %s"
                     % run.doc["branch"])
        deploy = plan.get("deployPlan")
        if deploy:
            lines.append("  deploy: %s: %s" % (deploy["target"], deploy["command"]))
        elif plan.get("deploySkipped"):
            lines.append("  deploy skipped: %s" % plan["deploySkipped"])
        else:
            lines.append("  deploy: none")
        lines.append("  then: close-out, cleanup")
        for line in plan.get("changesGate") or []:
            lines.append("  %s" % line)
        touched = plan.get(eg.EXEC_PATH_KEY)
        if touched:
            lines.append("  exec path touched: %s; approve will refuse, and --ack-gate-change "
                         "does not cover it (REQ-662 BR-17)" % ", ".join(touched))
        elif not isinstance(touched, list):
            lines.append("  exec-path gate: this plan records no result, so approve will refuse "
                         "and re-halt the run (REQ-662 BR-17)")
        if plan.get("allowUnprotected"):
            lines.append("  allowUnprotected: %s is %s" % (run.doc["integrationBranch"],
                                                           plan.get("protection")))
        if plan.get("sharedCredentials"):
            lines.append("  sharedCredentials: the run used the operator's forge credentials")
        for entry in plan.get("allowUnverified") or []:
            lines.append("  allowUnverified: the %s by invocation %s (pid %s) ran unverified: %s"
                         % (entry["launch"], entry["invocation"]["id"],
                            entry["invocation"]["pid"], ", ".join(entry["unverified"])))
        if run.doc.get("resume") == "impossible":
            why = ("the harness declares no resume" if run.exec.get("sessionId")
                   else "the run's output carried no session id")
            lines.append("  resume: impossible: %s, so resume is impossible and the close-out "
                         "will not run after the merge" % why)
    if run.status == "blocked":
        for item in run.read_primary_state().get("blockers") or []:
            lines.append("  blocked: a person must look: %s" % json.dumps(item)[:300])
        # Attempts an operator did not make show here (REQ-720 BR-7).
        lines.append("  refused answers since it blocked: %d"
                     % (run.doc.get("answerRefusals") or 0))
        # Both ways out. The CLI parses each line from `sprint-exec` on: `--channel` before
        # the REQ id, so the reply after it is read as one (REQ-719 BR-5). The token reaches
        # `answer` on its standard input; `abort` takes none (REQ-720 BR-4, BR-14). A REQ id
        # that is not one is not put in a line an operator copies.
        try:
            req = es.valid_req(run.req)
        except es.SafetyError:
            req = "<REQ>"
        lines.append("  answer it: echo '%s' | adlc sprint-exec answer --channel skill '%s' "
                     "'<reply>'" % (answer_token or "<token>", req))
        lines.append("  or drop it, leaving its branch, PR and working copy: "
                     "sprint-exec abort --channel skill '%s'" % req)
    answers = run.doc.get("answers")
    if isinstance(answers, list) and answers and isinstance(answers[-1], dict):
        # Who answered last: the who and the channel are the client's to send (REQ-720 BR-8).
        last = answers[-1]
        lines.append("  last answer: launch %s by %s via %s, pid %s, at %s"
                     % (_one_line(last.get("launch"), 20), _one_line(last.get("answeredBy"), 80),
                        _one_line(last.get("channel"), 80), _one_line(last.get("callerPid"), 20),
                        _one_line(last.get("answeredAt"), 40)))
    closing = run.read_primary_state().get("closeOut")
    if isinstance(closing, dict) and closing.get("status") not in (None, "ok"):
        lines.append("  close-out: %s — %s" % (_one_line(closing.get("status")),
                                               _one_line(closing.get("reason"))))
    # What the harness refused or contained, in every state the row is read in (REQ-726 BR-20).
    lines += _line_event_lines(run.doc.get("lineEvents"))
    # Evidence and notes hold text a caller sent or a session wrote, a client's violation
    # included: each stays one line of printable text on the operator's terminal (REQ-720 BR-4).
    for evidence in violations:
        lines.append("  %s: %s" % (PROTOCOL, _one_line(evidence, 2000)))
    for note in run.doc.get("notes", []):
        lines.append("  note: %s" % _one_line(note, 2000))
    return lines


# ---- the plain-shell clients -----------------------------------------------------------
def repo_root(cwd):
    res = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute",
                          "--git-common-dir"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         universal_newlines=True)
    if res.returncode != 0:
        raise Refused("not inside a git repository")
    return os.path.realpath(os.path.dirname(res.stdout.strip()))


def client_call(run, request):
    """One request to the run's supervisor, or None when no supervisor answers."""
    sup = run.doc.get("supervisorDir")
    if not sup or not os.path.isdir(sup):
        return None
    try:
        conn = unix_connect(sup, 30)
    except OSError:
        return None
    with conn:
        conn.sendall((json.dumps(request) + "\n").encode("utf-8"))
        data = b""
        while not data.endswith(b"\n"):
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
    return json.loads(data.decode("utf-8")) if data else None


def status_lines(primary, environ):
    lines = ["| REQ | Phase | Status | Engine | Started |", "|---|---|---|---|---|"]
    newest = {}
    for path in el.run_dirs(environ):
        doc = el.read_json(os.path.join(path, el.RUN_RECORD), {}) or {}
        if doc.get("primary") == primary:
            stamp = (doc.get("exec") or {}).get("startedAt", "")
            if doc["req"] not in newest or stamp >= newest[doc["req"]][0]:
                newest[doc["req"]] = (stamp, path)
    for req in sorted(newest):
        run = Run.load(newest[req][1])
        lines += render_row(run, violations_of(run))
        if run.status in ("awaiting_approval", "blocked"):
            # An answer token as an approve token: on the dashboard alone (REQ-720 BR-4).
            lines.append("  tokens are on the supervisor's dashboard; "
                         "`adlc sprint-exec reissue %s` prints fresh ones" % req)
    return lines


#: Every verb of ``adlc sprint-exec``, which :func:`_parser` is built from. A test classifies
#: each as minting a token, spending one or neither, against each adapter's ``engine_deny``,
#: so a verb added here starts unclassified, and fails it (REQ-720 BR-13; LESSON-781).
VERBS = ("run", "resume", "status", "approve", "reject", "answer", "abort", "reissue")


def _parser():
    parser = argparse.ArgumentParser(prog="adlc sprint-exec",
                                     description="the /sprint exec engine (REQ-659)")
    sub = parser.add_subparsers(dest="verb")
    helps = {"run": "pre-flight, launch, and supervise a batch",
             "resume": "a new supervisor over this repo's unfinished runs",
             "status": "the dashboard, without tokens"}
    for name in VERBS:
        cmd = sub.add_parser(name, **({"help": helps[name]} if name in helps else {}))
        if name == "run":
            cmd.add_argument("reqs", nargs="+")
            cmd.add_argument("--harness", default="claude")
            cmd.add_argument("--allow-unprotected", action="store_true")
            cmd.add_argument("--shared-credentials", action="store_true")
            cmd.add_argument("--harness-flag", action="append", default=[])
            cmd.add_argument("--allow-unverified", action="store_true",
                             help="launch an adapter BR-11 reads unverified, with a loud line per "
                                  "launch; this invocation's launches only, never approve "
                                  "(REQ-662)")
            continue
        if name == "status":
            cmd.add_argument("--json", action="store_true")
        if name in ("resume", "status"):
            continue
        cmd.add_argument("req")
        cmd.add_argument("--channel", choices=("skill", "shell"), default="shell")
        if name == "approve":
            cmd.add_argument("--token", default="")
            cmd.add_argument("--ack-gate-change", action="store_true")
            cmd.add_argument("--gate-token", default="")
        if name in ("reject", "answer"):
            cmd.add_argument("text", nargs="?", default="")
        if name == "answer":
            cmd.add_argument("--allow-unverified", action="store_true",
                             help="relaunch an adapter BR-11 reads unverified, for this answer's "
                                  "relaunch only (REQ-662)")
            # Accepted only to be refused, unsent: the token is read from standard input
            # (REQ-720 BR-5, ADR-2).
            cmd.add_argument("--token", default=None, help=argparse.SUPPRESS)
    return parser


def _parse(argv):
    """Parse ``argv`` the same way on every interpreter (BUG-287).

    Python 3.13's argparse reads a reason or reply that follows an option placed after the
    REQ id; 3.11 and 3.12 leave it unrecognized and exit 2. It is read here as 3.13 reads it,
    so ``reject REQ-a --channel skill 'why'`` means one thing whichever Python runs it. Any
    other leftover is refused as argparse refuses it.
    """
    parser = _parser()
    args, extra = parser.parse_known_args(argv)
    if (len(extra) == 1 and not extra[0].startswith("-")
            and getattr(args, "verb", None) in ("reject", "answer") and not args.text):
        args.text, extra = extra[0], []
    if extra:
        parser.error("unrecognized arguments: %s" % " ".join(extra))
    return args


def main(argv=None):
    args = _parse(argv)
    if not args.verb:
        _parser().print_help()
        return 2
    try:
        return _dispatch(args)
    except Refused as exc:
        sys.stderr.write("adlc sprint-exec: refused: %s\n" % exc)
        return 2
    except (es.SafetyError, eg.GateError, ea.ExecRefused) as exc:
        sys.stderr.write("adlc sprint-exec: refused: %s\n" % exc)
        return 2


def _dispatch(args):
    primary = repo_root(os.getcwd())
    orch = Orchestrator(primary)
    if args.verb in ("run", "resume"):
        # Before the supervisor's directory is made (REQ-662 BR-18).
        orch.nested_guard(args.verb, orch.environ, os.getpid())
    if args.verb == "run":
        server = orch.bind()
        try:
            # Before anything is prepared or launched; a refusal removes the directory below
            # (REQ-720 BR-18, ADR-6).
            orch.self_check(server)
            batch = orch.preflight(args.reqs, args.harness, args.shared_credentials,
                                   args.allow_unprotected, args.harness_flag,
                                   allow_unverified=args.allow_unverified)
            orch.launch_batch(args.reqs, batch)
        except BaseException:
            server.close()
            shutil.rmtree(orch.sup_dir, ignore_errors=True)
            raise
        return orch.supervise(server)
    if args.verb == "resume":
        server = orch.bind()
        try:
            orch.self_check(server)             # before a run is taken over or a token minted
            orch.resume()
        except BaseException:
            server.close()
            shutil.rmtree(orch.sup_dir, ignore_errors=True)
            raise
        return orch.supervise(server)
    if args.verb == "status":
        for line in status_lines(primary, orch.environ):
            print(line)
        return 0
    return _client(orch, args)


#: How long, in seconds, `answer` waits for its whole token line on standard input, and the
#: most bytes of it read (REQ-720 BR-5, ADR-2).
ANSWER_READ_TIMEOUT = 10
ANSWER_TOKEN_MAX = 256


def _read_answer_token(stream=None, timeout=ANSWER_READ_TIMEOUT):
    """The answer token from the client's standard input: its first line, cut at
    :data:`ANSWER_TOKEN_MAX` and stripped. On a terminal it is read through ``getpass``, the
    prompt on stderr and nothing echoed. Otherwise the stream's descriptor is read until the
    first newline, its end or :data:`ANSWER_TOKEN_MAX` bytes, all within ``timeout`` seconds
    of the start, so a writer that sends part of a line and then holds the pipe open does not
    hold the client. An input at its end with nothing on it, a line not complete within the
    timeout, one that is not UTF-8 and one that cannot be read each give the empty token,
    which the supervisor refuses like any wrong one. A stream with no descriptor is read with
    ``readline``. The value is never printed and never put in an exception (REQ-720 BR-5,
    ADR-2)."""
    stream = sys.stdin if stream is None else stream
    if stream is None:                          # started with standard input closed
        return ""
    try:
        if stream.isatty():
            line = getpass.getpass("answer token: ", stream=sys.stderr)
            return line[:ANSWER_TOKEN_MAX].strip()
        try:
            fd = stream.fileno()
        except (OSError, ValueError, AttributeError):
            return stream.readline(ANSWER_TOKEN_MAX)[:ANSWER_TOKEN_MAX].strip()
        deadline = time.monotonic() + timeout
        data = b""
        while b"\n" not in data and len(data) < ANSWER_TOKEN_MAX:
            left = deadline - time.monotonic()
            if left <= 0:
                return ""
            ready, _, _ = select.select([fd], [], [], left)
            if not ready:
                return ""
            chunk = os.read(fd, ANSWER_TOKEN_MAX - len(data))
            if not chunk:                       # its end: what came before it is the line
                break
            data += chunk
        line = data.split(b"\n", 1)[0].decode("utf-8")
    except (OSError, ValueError, EOFError):
        # A decode error's message would carry the bytes read: the empty token goes instead.
        return ""
    return line[:ANSWER_TOKEN_MAX].strip()


def _client(orch, args):
    if args.verb == "answer" and args.token is not None:
        # Nothing is sent: the token has been in this process's argument list, which the same
        # user's `ps` shows (REQ-720 BR-5, ADR-2).
        raise Refused("%s: the token was given as an argument, so the process list has shown "
                      "it. Run `adlc sprint-exec reissue %s` for a fresh one, and hand it to "
                      "`answer` on standard input, as the dashboard's line does"
                      % (args.req, args.req))
    run = orch._run(args.req)
    user = orch.environ.get("USER", "")
    request = {"op": args.verb, "req": args.req, "decidedBy": user, "channel": args.channel,
               "callerPid": os.getpid(), "execRun": orch.environ.get("ADLC_EXEC_RUN")}
    if args.verb == "approve":
        request.update({"token": args.token, "gateToken": args.gate_token,
                        "ack": args.ack_gate_change})
    elif args.verb == "reject":
        request["reason"] = args.text
    elif args.verb == "answer":
        request["text"] = args.text
        if args.allow_unverified:
            # For this answer's relaunch alone, and the ledger names this invocation (BR-18).
            request.update({"allowUnverified": True, "invocation": orch.invocation})
    env = orch.environ
    pid = os.getpid()
    orch.caller_guard(run, env, pid)
    live = True
    if args.verb == "answer" or (args.verb == "reissue" and run.status == "blocked"):
        # Asked before anything else is sent: a supervisor an older engine started holds no
        # answer token and would relaunch on an `answer` that carries none (REQ-720 BR-20,
        # ADR-5). No supervisor at all is the refusal below.
        pong = client_call(run, {"op": "ping"})
        live = pong is not None
        if live and (not isinstance(pong, dict) or pong.get("answerTokens") is not True):
            raise Refused("%s: the supervisor holding it was started by an older engine and "
                          "holds no answer token. Stop that supervisor, then run `adlc "
                          "sprint-exec resume`, which prints fresh tokens" % args.req)
        if live and args.verb == "answer":
            request["token"] = _read_answer_token()
    reply = client_call(run, request) if live else None
    if reply is None:
        if args.verb == "reject":
            orch.reject(args.req, args.text, user, args.channel, pid, env)
        elif args.verb == "abort":
            orch.abort(args.req, user, pid, env, args.channel)
        else:
            raise Refused("no live supervisor holds this run: `adlc sprint-exec resume`, "
                          "then read the fresh token from its dashboard")
        return 0
    if not reply.get("ok"):
        raise Refused(reply.get("error", "refused"))
    print(reply.get("result") or "%s: %s recorded" % (args.req, args.verb))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
