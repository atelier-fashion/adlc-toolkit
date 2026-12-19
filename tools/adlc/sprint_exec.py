#!/usr/bin/env python3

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

import denial_record as dr
import exec_adapter as ea
import exec_gates as eg
import exec_ledger as el
import exec_prompt as ep
import exec_safety as es
import exec_surfaces as esf
import exec_trust as et
import exec_verify as ev
import fence_run as fr
import harness_adapter as ha
import launch_record as lr
import sandbox_roots as sr
import session_record as srec
import usage_record as ur
import toolkit_root

MAX_CONCURRENT = 5
FALLBACK_EXITS = tuple({"command": list(c), "reason": "write-outside"}
                       for c in ev.COMMIT_COMMANDS)
COMMIT_HOOKS = ("pre-commit", "prepare-commit-msg", "commit-msg", "post-commit",
                "reference-transaction", "post-index-change", "pre-auto-gc", "post-rewrite")
NO_DECLARATION = "no-declaration"
REF_NOT_LOOSE = "branch-ref-not-loose"
SIGNED = "commit-gpgsign"
HOOKED = "commit-hook"
FILTERED = "commit-filter"
SANDBOX_COMMIT_LINE = ("NOTE: %s: git add and git commit stay exits for this run (%s: %s), so "
                       "its commits run outside the harness's sandbox, and whether one lands "
                       "depends on how the session composes its line (REQ-726 BR-3)")
SESSION_GIT_TIMEOUT = 30
OBJECT_STORE = "object-store.json"
LAUNCH_BASELINE = "launch-baseline.json"
LAUNCH_BASELINE_NOTE = (
    "NOTE: %s: %s changed after this run's first launch recorded the repository and remote "
    "config, and every later launch holds its fences to that first record (REQ-726 BR-16), so "
    "each fence is refused naming it. A change made outside the session after the first "
    "launch (`gh auth setup-git` writes a credential helper, say) is not taken into a run "
    "that has started: start the run over to take it")


def _forge_repo(origin):
    origin = origin or {}
    if origin.get("owner") and origin.get("name"):
        return "%s/%s" % (origin["owner"], origin["name"])
    return None


def _commit_mode(run):
    return (run.exec.get("sandboxCommit") or {}).get("mode")


MOCK_HOST = "mock.forge"
TERMINAL = ("merged", "rejected", "failed")
PRIMARY_OWNED = ("lessons", "harness", "validateAttempts", "verify", "lessonsWritten",
                 "crossFamilyReview", "arbiter", "specAttack", "innovate")
CLOSE_OUT_ENGINE_OWNED = ("status", "exec", "approval")
CLOSE_OUT_KEEPS = tuple(key for key in PRIMARY_OWNED if key != "lessonsWritten")
STATES = ("running", "awaiting_approval", "approved", "merging", "merged", "blocked", "failed",
          "rejected", "stalled")
PROTOCOL = "Rule B protocol violation"
REFUSED_LINE = ("launch %d: the harness refused a command, and a refused line runs none of its "
                "commands, so the session's account may follow from the refusal: %s")
REFUSED_COMMANDS_MAX = 600
SANDBOXED_GIT = re.compile(r"Unable to create '[^'\n]{1,400}index\.lock': Operation not permitted")
SANDBOXED_GIT_LINE = ("launch %d: the session's log holds Git's `%s`. A `git add` or a `git "
                      "commit` chained after a command with no allow runs in the harness's "
                      "sandbox, where Git cannot write its index, so the session's account may "
                      "follow from the chaining and not from a real blocker: an `answer` naming "
                      "the two commands, each on a line of its own, is usually enough")
HARNESS_ENDED = "launch %d: the harness ended the turn with an error: %s"
HARNESS_ENDED_LINE = ("launch %d: the harness ended the turn itself (exit %s, class %s, is_error "
                      "true) and the session claimed no terminal state, so any blocker above "
                      "this launch's may be an earlier launch's. The harness said: %s. If that "
                      "names the login, the plan or a usage limit, put it right, then answer "
                      "again: the reply the launch carried reached no session")
LINE_EVENTS_MAX = 50
CONTAINED = re.compile(r"^fence_run_sandboxed: "
                       r"([A-Za-z0-9_./-]{1,300}#[0-9]{1,4}:[0-9a-f]{8}): ", re.M)
RUNNER_CALL = re.compile(r"fence-run['\"]?\s+run\s+['\"]?"
                         r"([A-Za-z0-9_./-]{1,300}#[0-9]{1,4}:[0-9a-f]{8})(?![A-Za-z0-9_./#:-])")
SANDBOX_COMMIT_FAILED = "sandbox-commit-failed"
HARNESS_LIVE = ("running", "stalled")
SWEPT = TERMINAL + ("blocked",)
CARRY_WORKING_COPY = "working-copy"
CARRY_ENGINE_OWNED = "engine-owned"
INNOVATE_MARKS = ("in-progress", "stopped")


class Refused(Exception):
    pass


class StoreChanged(Refused):
    pass


def _commands(items):
    return ", ".join("`%s`" % item.command for item in items)


GITDIR_LOCK = threading.RLock()


class Toolbox(es.Toolbox):

    def check_gitdir(self, repo):
        with GITDIR_LOCK:
            return es.Toolbox.check_gitdir(self, repo)


class Run(object):

    def __init__(self, path, doc):
        self.path = path
        self.doc = doc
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
        return dict(self.exec)

    def violation(self, message):
        record = {"at": el.now(), "rule": "B", "evidence": message}
        with open(self.file("violations.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")


def violations_of(run):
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
PS_ARGS = ("axeww", "-o", "pid=,command=")

RUN_TAG_ENV = lr.TAG_ENV


def run_tag(run_dir):
    return hashlib.sha256(os.path.realpath(run_dir).encode("utf-8")).hexdigest()[:32]


PS_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"}


def process_start(pid):
    try:
        res = subprocess.run([PS, "-o", "lstart=", "-p", str(int(pid))],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, env=PS_ENV)
    except (OSError, TypeError, ValueError):
        return None
    text = " ".join(res.stdout.split())
    return text if res.returncode == 0 and text else None


def same_process(pid, started):
    if not pid_alive(pid):
        return False
    if not started:
        return True
    now = process_start(pid)
    return now is None or now == started


def parent_of(pid):
    try:
        res = subprocess.run([PS, "-o", "ppid=", "-p", str(pid)], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True)
    except OSError:
        return None
    text = res.stdout.strip()
    return int(text) if res.returncode == 0 and text.isdigit() else None


def ancestry(pid):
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
    record = doc.get("exec") if isinstance(doc.get("exec"), dict) else {}
    return [int(record[key]) for key, start_key in (("pid", "pidStart"),
                                                     ("closeOutPid", "closeOutPidStart"))
            if same_process(record.get(key), record.get(start_key))]


SUN_PATH_MAX = 108 if sys.platform.startswith("linux") else 104
CWD_LOCK = threading.Lock()


def unix_connect(sup, timeout):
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


_SUPERVISOR_GONE = (errno.ECONNREFUSED, errno.ENOENT)


def supervisor_live(run):
    sup = run.doc.get("supervisorDir")
    if not sup or not os.path.isdir(sup):
        return False
    try:
        conn = unix_connect(sup, 2)
    except OSError as exc:
        return False if exc.errno in _SUPERVISOR_GONE else None
    conn.close()
    return True


_ENGINE_BLOCK_RE = re.compile(r"\n" + re.escape(et.BLOCK_COMMENT)
                              + r'\[projects\."[^"\n]*"\]\ntrust_level = "trusted"\n\n')


UNREADABLE = "unreadable"


def _watched_entries(doc, key):
    node = doc
    for part in key.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    if node is None:
        return []
    items = list(node) if isinstance(node, (list, dict)) else [node]
    return sorted(item if isinstance(item, str) else json.dumps(item, sort_keys=True)
                  for item in items)


def trust_snapshot(path, fmt=None, key=None):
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
    pairs = [("the primary repository", doc.get("primary"))]
    for rid, spec in sorted((doc.get("repos") or {}).items()):
        spec = spec if isinstance(spec, dict) else {}
        pairs.append(("repository %s" % rid, spec.get("path")))
        pairs.append(("the working copy of %s" % rid, spec.get("workingCopy")))
    pairs.append(("the close-out working copy", doc.get("closeOutWorkingCopy")))
    pairs.append(("the toolkit root", toolkit))
    return [(name, path) for name, path in pairs if path]


def login_token_refusal(adapter, token, var):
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


UNPLACED_WHY = "this run's environment cannot place it"
OPEN_FAILED_WHY = "it could not be opened"
JSON_UNREAD_WHY = "it did not read as JSON once its `//` comment lines were dropped"


def _declared_user_config(data):
    user = ((data.get("paths") or {}).get("config") or {}).get("user")
    if isinstance(user, str) and user:
        return user
    watch = et.trust_watch(data)
    path = watch.get("path") if watch else None
    return path if isinstance(path, str) and path else None


def _trust_reading(path, fmt=None, key=None, unplaced=None):
    if path is None:
        return UNREADABLE, [], unplaced or UNPLACED_WHY
    snap = trust_snapshot(path, fmt, key)
    if snap is None:
        return UNREADABLE, [], OPEN_FAILED_WHY
    if snap[0] == UNREADABLE:
        return UNREADABLE, [], JSON_UNREAD_WHY
    return snap[0], snap[1], None


class SweepUnavailable(RuntimeError):
    pass


def stragglers(req, tag=None):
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
    try:
        if sys.platform == "darwin":
            return struct.unpack("i", conn.getsockopt(0, 2, 4))[0]
        return struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                                   12))[0]
    except (OSError, AttributeError, struct.error):
        return None


LAUNCH_OPS = ("approve", "answer")
NESTED_GUARDED = LAUNCH_OPS + ("reissue",)


def _answer_digest(token, req):
    return el.token_digest(token, "answer:" + req)


class Batch(object):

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
        self.verdict = None
        self.allow_unverified = False
        self.result = None
        self.exec_files = None
        self.fidelity = []
        self.deny_unsupported = []
        self.policy = None
        self.worktree_config = {}


class Runs(dict):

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
        self.answer_tokens = {}
        self.unannounced = {}
        self.queue = []
        self.pending = []
        self.batch = None
        self.lock = threading.RLock()
        self.rebasing = {}
        self.worker = None
        self.sup_dir = None
        self.allow_unverified = False
        self.invocation = el.invocation()
        self.verdicts = {}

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

    def read_config_text(self, repo=None):
        path = os.path.join(repo or self.primary, ".adlc", "config.yml")
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            return ""

    def integration_branch(self, repo, box):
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
        if adapter.trust_grant not in et.NO_FILE + (et.USER_CONFIG_ENTRY,):
            raise Refused("exec.trust_grant %s has no engine arm yet (%s)"
                          % (adapter.trust_grant, ea.EXEC_ADAPTERS_REQ))
        if adapter.block.get("context_delivery") == "hooks":
            raise Refused("exec.context_delivery hooks has no engine arm yet (%s): every launch "
                          "carries ETHOS in its prompt, so harness %s's `hooks` would change "
                          "nothing; declare `prompt`" % (ea.EXEC_ADAPTERS_REQ, adapter.name))
        if adapter.trust_grant not in et.NO_FILE:
            config, marker = self._trust_file(adapter)
            try:
                et.preflight(adapter.trust_grant, config, marker)
            except et.TrustRefused as exc:
                raise Refused("harness %s: %s" % (adapter.name, exc))
            self.sweep_grants([config])
        batch.binary = shutil.which(adapter.binary, path=self.environ.get("PATH", ""))
        if not batch.binary:
            raise Refused("%s is not on PATH" % adapter.binary)
        batch.verdict = self._gate(adapter, batch.binary, "launch",
                                   allow_unverified=self.allow_unverified)
        batch.allow_unverified = self.allow_unverified
        if batch.verdict.notes:
            self.say("NOTE: harness %s: %s; verification: recorded, so the launch goes on"
                     % (adapter.name, "; ".join(batch.verdict.notes)))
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
            raise Refused("harness %s declares no add_dir_flag, so a session can write only the "
                          "primary repo's working copy, and this run has %d repos (%s): a "
                          "multi-repo REQ is refused on this harness"
                          % (adapter.name, len(batch.repos), ", ".join(batch.order)))
        self._anchors_preflight(adapter, reqs, batch.repos)
        batch.flags = [str(f) for f in batch.config["harness_flags"]] + list(flags)
        batch.result = ev.read_result(adapter, self.toolkit)
        try:
            ea.refuse_forbidden(batch.flags, adapter.forbidden)
            adapter.operator_tokens(batch.flags)
            adapter.check_templates()
            adapter.tiers("feat/preflight", batch.config["allow_extra"], result=batch.result)
            batch.exec_files = adapter.rule_files("feat/preflight", batch.config["allow_extra"],
                                                  batch.result)
            report = adapter.exec_report(batch.result, batch.verdict, batch.allow_unverified)
        except ea.ExecRefused as exc:
            raise Refused(str(exc))
        self._judge_render(adapter, batch, report)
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
            if esf.renders_files(adapter.block):
                for rid, spec in sorted(batch.repos.items()):
                    try:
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
        if batch.exec_files is not None and batch.exec_files.user_policy_file is not None:
            try:
                batch.policy = esf.ensure_policy_file(adapter, self.environ,
                                                      batch.exec_files.user_policy_file)
            except esf.SurfaceRefused as exc:
                raise Refused(str(exc))
        self.batch = batch
        return batch

    def _home_preflight(self):
        home = self.environ.get("HOME") or ""
        real = os.path.realpath(home) if home.startswith("/") and "\x00" not in home else ""
        if not real or real == "/" or not os.path.isdir(real) or not os.access(real, os.W_OK):
            raise Refused("HOME is %r, not a directory this user can write: under an exec run "
                          "the fence runner reads that as running inside a harness sandbox and "
                          "answers 69 to every fence (REQ-726 ADR-5), so nothing is launched"
                          % home[:200])

    def _anchors_preflight(self, adapter, reqs, repos):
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
        box.log("fidelity_report", batch.fidelity if fidelity is None else fidelity, None, 0)
        for item in batch.deny_unsupported:
            box.log("deny_unsupported", [item.entry, item.command, item.reason], None, 0)

    def prepare(self, req, batch):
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
                        "pidStart": None, "closeOutPid": None, "closeOutPidStart": None,
                        "closeOutLive": False, "sessionId": None, "startedAt": el.now(),
                        "promptPath": "prompt.txt", "logPath": "stdout.json", "stalledAt": None,
                        "trustMechanism": batch.adapter.trust_grant, "trustGrantedAt": None,
                        "trustRevokedAt": None, "exitCode": None, "exitClass": None,
                        "abortedBy": None, "abortedAt": None, "abortedFrom": None,
                        "abortedPid": None, "abortedChannel": None}}
        if batch.policy is not None:
            doc["policyManifest"] = batch.policy
        if batch.worktree_config:
            doc["worktreeConfig"] = dict(batch.worktree_config)
        commit, _roots = self._sandbox_commit(
            batch.adapter, box, [(spec["path"], None) for spec in repos.values()], branch)
        fidelity = None
        if commit is not None:
            doc["exec"]["sandboxCommit"] = commit
            if commit["mode"] == "exits":
                self.say(SANDBOX_COMMIT_LINE % (req, commit["reason"], commit["detail"]))
                try:
                    fidelity = batch.adapter.exec_report(batch.result, batch.verdict,
                                                         batch.allow_unverified,
                                                         FALLBACK_EXITS).report
                except ea.ExecRefused as exc:
                    raise Refused(str(exc))
        if batch.adapter.fence_runner_launcher == "temp":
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
        if isinstance(exc, ep.ExecPromptRefused):
            self.say("%s %s" % (req, exc))

    def _pipeline_prompt(self, run, adapter, answer=None):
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
        if not adapter.block.get("denial_transcript"):
            return None
        return ep.send_tag(run_tag(run.path))

    def _prompt_basis(self, run):
        return _commit_mode(run), self._fetched(run)

    def _prompt_follows_launch(self, run, name, basis, answer=None):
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
        try:
            config = et.user_config_path(adapter.adapter, self.environ)
            home = esf.user_path("$ADLC_HOME", self.environ)
        except (et.TrustRefused, esf.SurfaceRefused) as exc:
            raise Refused("harness %s: %s" % (adapter.name, exc))
        return config, et.probe_marker(home, adapter.name)

    def grant_trust(self, run, wc=None):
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

    def _user_config(self, adapter):
        try:
            return et.user_config_path(adapter.adapter, self.environ), None
        except et.TrustRefused as exc:
            declared = _declared_user_config(adapter.adapter)
            return (declared, str(exc)) if declared else (None, None)

    def _trust_baseline(self, run, wc, adapter):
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
        baselines = run.doc.get("trustBaseline") or {}
        grants = run.doc.get("trustGrants") or {}
        targets = [w for w in ([only] if only else sorted(baselines))
                   if w in baselines and w not in grants]
        for wc in targets:
            self._trust_file_check(run, wc)
        if targets:
            run.save()

    def sweep_grants(self, configs):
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

    @staticmethod
    def _working_copies(run):
        return [spec["workingCopy"] for spec in run.doc["repos"].values()]

    def _bypass_check(self, adapter, roots, where, run=None, commit_roots=None):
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
        shared = esf.read_record(adapter, self.environ)
        if shared is None or shared.get("violated") or shared == record \
                or shared.get("path") != record.get("path") \
                or (shared.get("recordedAt") or "") < (record.get("recordedAt") or ""):
            return record
        run.doc["policyManifest"] = shared
        run.save()
        return shared

    def prepare_surfaces(self, run, wcs, branch, where):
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

    @staticmethod
    def _repo_of(run, wc):
        for spec in run.doc["repos"].values():
            if spec["workingCopy"] == wc:
                return spec["path"]
        return run.primary_path

    def _gitdir_write(self, run, repo, write):
        mine = self.box(run)
        tree = mine.trees.get(repo)
        if tree is None:
            return write()
        with GITDIR_LOCK:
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
                            continue
                        held = [t for t in box.trees.values()
                                if t["common"] == tree["common"]
                                and not es.gitdir_changes(t["digest"], before)]
                        for entry in held:
                            entry["digest"] = after
                        if held:
                            box.save()

    def _hide(self, run, wc, manifest, where):
        box = self.box(run)
        repo = self._repo_of(run, wc)
        record = run.doc.setdefault("hidden", {}).setdefault(wc, {})
        excludes = run.file("excludes-%s" % hashlib.sha256(wc.encode("utf-8")).hexdigest()[:12])
        try:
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
        settings = run.file("settings.json")
        el.atomic_json(settings, adapter.settings_document(allow, deny))
        last = run.last_message(log_name)
        if os.path.lexists(last):
            os.unlink(last)
        values = {"worktree": wc or run.wc, "last_message": last, "branch": branch}
        return adapter.launch_argv(run.doc["binary"], allow, deny, resume=resume,
                                   extra=run.doc["flags"] if operator is None else operator,
                                   add_dir=add_dir, settings=settings, values=values)

    @staticmethod
    def _launcher(run, adapter):
        if adapter.fence_runner_launcher != "temp":
            return None
        path = run.doc.get("runnerLauncher")
        if not path:
            raise ea.ExecRefused("harness %s reaches the fence runner through a launcher under "
                                 "the temp directory, and this run's record names none: nothing "
                                 "is launched" % adapter.name)
        return path

    def _write_launcher(self, run, child_env):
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
            why = login_token_refusal(adapter, token, var)
            if why:
                raise Refused(why)
        env = adapter.child_env(self.environ, run.req, token, run.file("gh-empty"),
                                run.doc["sharedCredentials"])
        env[RUN_TAG_ENV] = run_tag(run.path)
        if ha.sandboxes_unmatched(adapter.adapter):
            env[ep.SANDBOX_ENV] = "sandbox"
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
        return run.doc.get("integrationFetch") != "failed"

    def _fetch_for_launch(self, run):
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

    def _session_git(self, adapter, box, cwd, args, stdin=None):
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
                    roots[wc] = sr.sandbox_commit_roots(admin, common, branch,
                                                        adapter.block["sandbox_write"]["roots"])
                except sr.RootsError as exc:
                    raise Refused("the commit roots of %s cannot be named: %s" % (wc, exc))
        return {"mode": "roots", "reason": None, "detail": None}, roots

    def _filtered_path(self, adapter, box, where):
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
        before = run.exec.get("sandboxCommit") or {}
        run.exec["sandboxCommit"] = commit
        self.box(run).log("sandbox_commit", [commit["mode"]], None, 0,
                          detail=dict(commit, where=where))
        if commit["mode"] == "exits" and (before.get("mode"), before.get("reason")) != \
                (commit["mode"], commit["reason"]):
            self.say(SANDBOX_COMMIT_LINE % (run.req, commit["reason"], commit["detail"]))

    def _judged(self, adapter, run):
        commit = (run.exec.get("sandboxCommit") or {}) if run is not None else {}
        if commit.get("mode") != "exits":
            return adapter
        block = dict(adapter.block)
        block["exits"] = list(block.get("exits") or []) + [dict(e) for e in FALLBACK_EXITS]
        return dict(adapter.adapter, exec=block)

    def _launch_record_path(self, run):
        return lr.record_path(lr.home_for(self.environ), run_tag(run.path))

    def _write_launch_record(self, run, working_copy, child_env=None):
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
        try:
            now = lr.read_config(entry["path"], dict(fr.git_env(child_env),
                                                     **lr.git_dirs_env(entry)),
                                 git=lr.record_git(entry))
            return lr.changed_keys(entry.get("config") or [], now)
        except (lr.RecordError, KeyError, TypeError, ValueError):
            return []

    def _anchor_problem(self, adapter, record_dir, working_copies, rendered=()):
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
        wcs = self._working_copies(run) + [p for p in [run.doc.get("closeOutWorkingCopy")] if p]
        rendered = [root for roots in (run.doc.get("sandboxRoots") or {}).values()
                    for root in roots or []]
        why = self._anchor_problem(self.adapter(run), os.path.dirname(path), wcs, rendered)
        if why:
            raise Refused(why)

    def _remove_launch_record(self, run):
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
        box = self.box(run)
        out = []
        for spec in run.doc["repos"].values():
            tree = box.trees.get(spec["path"])
            out.append(tree["common"] if tree else box.common_dir(spec["path"]))
        return out

    def _object_store_hits(self, run, halt=True):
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
        env = self._child_env(run)
        self._write_launch_record(run, cwd, env)
        self._write_launcher(run, env)
        box = self.box(run)
        if ha.sandboxes_unmatched(self.adapter(run).adapter):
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

    def _gate(self, adapter, binary, where, run=None, allow_unverified=False, invocation=None):
        judged = self._judged(adapter, run)
        installed = ev.installed_version(binary, self._lookup_env(adapter), adapter)
        verdict = ev.verdict(judged, ev.read_result(judged, self.toolkit), installed)
        self.verdicts[adapter.name] = verdict
        if run is not None:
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
        block = adapter.block
        names = list(block.get("env_passthrough") or []) + list(block.get("auth_env") or [])
        env = {name: self.environ[name] for name in names if name in self.environ}
        env.update({name: value for name, value in (block.get("env_set") or {}).items()
                    if not ha.engine_env(name)})
        return env

    def _regate(self, run, mode, where, allow_unverified=False, invocation=None):
        if _commit_mode(run) != mode:
            self._gate(self.adapter(run), run.doc["binary"], where, run, allow_unverified,
                       invocation)

    def spawn(self, run):
        try:
            self._gate(self.adapter(run), run.doc["binary"], "launch", run,
                       self.allow_unverified)
        except Refused as exc:
            self._terminal(run, "failed", "setup-error", {}, note=str(exc))
            return
        try:
            box = self.box(run)
            for rid, spec in run.doc["repos"].items():
                self._make_worktree(box, spec["path"], spec["workingCopy"], run.doc["branch"],
                                    run.doc["integrationBranches"][rid])
            basis = (_commit_mode(run), True)
            self._fetch_for_launch(run)
            self.prepare_surfaces(run, self._working_copies(run), run.doc["branch"], "launch")
            self._regate(run, basis[0], "launch", self.allow_unverified)
            self._prompt_follows_launch(run, "prompt.txt", basis)
        except (Refused, OSError) as exc:
            self.say("%s refused before launch: %s" % (run.req, exc))
            self._terminal(run, "failed", "setup-error", {}, note=str(exc))
            return
        try:
            self.grant_trust(run)
            self._launch_first(run, "prompt.txt")
        except (Refused, ea.ExecRefused, OSError) as exc:
            why = self._start_failure(run, exc)
            self.say("%s refused at launch: %s" % (run.req, why))
            self._terminal(run, "failed", "setup-error", {}, note=why)

    def _start_failure(self, run, exc):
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
        started = time.time()
        proc = self._spawn(run, argv, run.file(prompt_name), run.wc, stem)
        self.children[run.req] = proc
        run.exec.update({"pid": proc.pid, "pidStart": None, "promptPath": prompt_name,
                         "logPath": stem + ".json", "exitCode": None, "exitClass": None,
                         "sessionId": None, "stalledAt": None, "launchedAt": el.now(),
                         "launchStarted": started})
        run.status = "running"
        run.save()
        run.exec["pidStart"] = process_start(proc.pid)
        run.save()
        self.say("%s launched, pid %d, working copy %s" % (run.req, proc.pid, run.wc))

    def launch_batch(self, reqs, batch):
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

    def poll_once(self):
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
                self.on_exit(run, None)
        self.start_pending()

    def _stall_check(self, run):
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
        try:
            if pid:
                os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass
        unlisted = []

        def sweep():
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
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return None

    def _read_result(self, run, name):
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
        left = self.reap(run, run.exec["pid"])
        self._remove_launch_record(run)
        self._remove_launcher(run)
        if run.doc.get("trustGrants"):
            self.revoke_trust(run)
        elif run.doc.get("trustBaseline"):
            self._trust_file_checks(run)
        stem = run.exec["logPath"]
        adapter = self.adapter(run)
        result = self._read_result(run, stem)
        stderr = self._read_text(run.file(stem.replace(".json", ".stderr.log"))) or ""
        unread = self._denial_record(run, result, run.exec.get("promptPath"),
                                     self._launch_started(run), "denialRecord",
                                     run.doc["launches"], run.wc)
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
        read = self._session_version(run, result["session_id"], self._launch_started(run),
                                     "sessionVersion", run.doc["launches"])
        moved = None if read is None or read["result"] == srec.MATCH else \
            self._version_note(read, run.doc["launches"], result["session_id"])
        surface_hits = self.verify_surfaces(run, self._working_copies(run), "exit")
        state = run.read_wc_state()
        self._model_values(run, state)
        if result["error"]:
            parsed = "the harness output did not parse: %s" % result["error"]
            run.doc.setdefault("notes", []).append(parsed)
            notes = state.get("notes") if isinstance(state.get("notes"), list) else []
            state = dict(state, notes=notes + [parsed])
        if unread:
            run.doc.setdefault("notes", []).append(unread)
        unread_blocks = bool(unread) and not (klass == "error" and not result["session_id"]
                                              and state.get("status") != "awaiting_approval")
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
        sandboxed, denied = self._stream_hits(adapter, result, stderr)
        if sandboxed:
            hits.append(sandboxed)
        for hit in hits:
            run.violation(hit)
        if claim in ("merged", "pr-ready"):
            run.violation("the harness claimed %s; an exec run stops at the merge gate" % claim)
        if left:
            if moved:
                run.doc.setdefault("notes", []).append(moved)
            self._block(run, state, "stragglers survived the sweep: %s" % left)
        elif moved:
            run.doc.setdefault("notes", []).append(moved)
            self.say("%s refused: %s" % (run.req, moved))
            self._terminal(run, "failed", "other", state, note=moved)
        elif hits or surface_hits:
            self._block(run, state, "%s: %s" % (PROTOCOL, "; ".join(hits + surface_hits)))
        elif unread_blocks:
            self._block(run, state, self._unread_reason(unread, result, rc, claim))
        elif adapter.exit_denied(rc):
            self._block(run, state, self._denied_reason(result, adapter.refusal_line(stderr)))
        elif denied:
            self._block(run, state, self._denied_reason(result, adapter.refusal_line(stderr)))
        elif result["is_error"] is True and claim is None:
            self._harness_ended(run, state, result, rc, klass, adapter.refusal_line(stderr))
        elif state.get("status") == "awaiting_approval":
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
            except Exception as exc:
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
        spec = self.adapter(run).block.get("denial_transcript")
        if not spec:
            return None
        prompt = None
        if prompt_name:
            try:
                with open(run.file(prompt_name), "rb") as fh:
                    prompt = fh.read().decode("utf-8", "replace")
            except OSError:
                prompt = None
        try:
            read = dr.read(spec, result["session_id"], prompt, started,
                           self.environ.get("HOME"), resume=resume,
                           wait=dr.DENIAL_RECORD_WAIT_S)
        except Exception as exc:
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
        if result["is_error"] is True and claim is None:
            return "%s; the harness said, rc %s: %s" % (unread, rc, self._harness_said(result))
        return unread

    @staticmethod
    def _distrusted(run):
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
        return ("%s: launch %s, session %s: %s; the run trusts nothing that session did "
                "(REQ-738)" % (read["result"], launch, session_id or "none", read["reason"]))

    @staticmethod
    def _stream_hits(adapter, result, stderr):
        denied = adapter.denial_continues and bool(result.get("denials")
                                                    or adapter.refusal_line(stderr))
        return adapter.sandbox_violation(result), denied

    @staticmethod
    def _refusals(result, refusal):
        parts = []
        commands = [d["command"] for d in result["denials"] or []
                    if isinstance(d, dict) and isinstance(d.get("command"), str)]
        if commands:
            joined = "; ".join(commands)
            if len(joined) > REFUSED_COMMANDS_MAX:
                joined = joined[:REFUSED_COMMANDS_MAX - 1] + "…"
            parts.append("denied commands: %s" % joined)
        if result["denials"]:
            parts.append("denials %s" % json.dumps(result["denials"])[:300])
        if refusal:
            parts.append("stderr: %s" % refusal)
        return parts

    def _denied_reason(self, result, refusal):
        parts = self._refusals(result, refusal)
        parts.append("last message: %s" % ((result["text"] or "").strip()[:300] or "(none)"))
        return "the harness was denied: %s" % "; ".join(parts)

    @staticmethod
    def _harness_said(result):
        said = result.get("harness_error") or result["text"] or ""
        return _one_line(said.strip(), 300).strip() or "(no message)"

    def _harness_ended(self, run, state, result, rc, klass, refusal):
        launch = run.doc.get("launches") or 1
        said = self._harness_said(result)
        run.doc.setdefault("notes", []).append(HARNESS_ENDED_LINE % (launch, rc, klass, said))
        self._refusal_note(run, result, refusal)
        self._block(run, state, HARNESS_ENDED % (launch, said))

    def _refusal_note(self, run, result, refusal):
        parts = self._refusals(result, refusal)
        if parts:
            run.doc.setdefault("notes", []).append(
                REFUSED_LINE % (run.doc.get("launches") or 1, _one_line("; ".join(parts), 700)))

    def _sandboxed_git_note(self, run, stem):
        if not ha.sandboxes_unmatched(self.adapter(run).adapter):
            return
        if _commit_mode(run) == "roots":
            return
        found = SANDBOXED_GIT.search(self._read_text(run.file(stem)) or "")
        if found:
            run.doc.setdefault("notes", []).append(
                SANDBOXED_GIT_LINE % (run.doc.get("launches") or 1, _one_line(found.group(0), 500)))

    @staticmethod
    def _launch_of(stem):
        if stem.startswith("close-out"):
            return "close-out"
        match = re.match(r"^stdout\.([0-9]{1,6})\.json$", stem)
        return int(match.group(1)) if match else 1

    def _line_events(self, run, stem, result, stderr):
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
        except Exception as exc:
            detail.update(result=ur.UNREAD, reason="the usage read failed: %s" % type(exc).__name__)
        try:
            self.box(run).log("usage_record_read", [detail["result"], str(detail["records"])],
                              run.path, None, detail=detail)
        except Exception:
            pass

    def _emit(self, run, terminal, reason=""):
        tool = os.path.join(self.toolkit, "tools", "delegate", "emit-run-outcome.sh")
        if not os.path.exists(tool):
            return
        self._record_usage(run, tool)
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
        with self.lock:
            self._terminal(run, "blocked", "other", state)

    def _touched(self, run, state):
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
        adapter = self.adapter(run)
        resumable = adapter.close_out == "launch" or (run.exec["sessionId"]
                                                      and adapter.can_resume)
        run.doc["resume"] = "ok" if resumable else "impossible"
        self._carry(run, state)
        self.announce(run, self.mint(run))

    def _exec_path_events(self, run, plan):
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

    def _status_changed(self, run, before, after):
        if after == "blocked":
            self._mint_answer(run, "blocked")
        elif before == "blocked":
            self._drop_answer_token(run)
            run.doc.pop("answerRefusals", None)

    def _drop_answer_token(self, run):
        self.answer_tokens.pop(run.req, None)
        self.unannounced.pop(run.req, None)

    def _mint_answer(self, run, cause):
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
        token = self.unannounced.pop(run.req, None)
        for line in render_row(run, violations_of(run), answer_token=token):
            self.say(line)

    def caller_guard(self, run, caller_env, caller_pid):
        marker = (caller_env or {}).get("ADLC_EXEC_RUN")
        live = set(recorded_harness_pids(run.doc))
        inside = marker or (live & set(ancestry(caller_pid)[0]) if caller_pid else None)
        if inside:
            what = "ADLC_EXEC_RUN=%s" % repr(marker)[:80] if marker else inside
            message = "a decision attempted from inside a run (%s)" % (what,)
            run.violation(message)
            raise Refused("%s: %s" % (PROTOCOL, message))

    def live_exec_pids(self):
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
        with self.lock:
            run = self._run(req)
            self.caller_guard(run, caller_env, caller_pid)
            if run.status != "awaiting_approval":
                raise Refused("%s is %s, not awaiting_approval" % (req, run.status))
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
            self.restore_surfaces(run)
            self._emit(run, "rejected", "")
            self.say("%s rejected: %s" % (req, _one_line(reason)))
            self._release_holds()

    def answer(self, req, text, caller_pid=None, caller_env=None, allow_unverified=False,
               invocation=None, token=None, answered_by="", channel="shell"):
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
            why = self._start_failure(run, exc)
            self.say("%s refused at relaunch: %s" % (run.req, why))
            if entry is not None and run.exec.get("pid") == started_pid:
                entry["started"] = False
            if isinstance(exc, StoreChanged):
                self._block(run, run.read_primary_state(), why)
            else:
                self._terminal(run, "failed", "setup-error", {}, note=why)
            raise Refused(why)

    def abort(self, req, by="", caller_pid=None, caller_env=None, channel="shell"):
        with self.lock:
            run = self._run(req)
            self.caller_guard(run, caller_env, caller_pid)
            self._rebasing_guard(req)
            pid = run.exec.get("pid")
            close = run.exec.get("closeOutPid")
            alive = same_process(pid, run.exec.get("pidStart"))
            if not alive and same_process(close, run.exec.get("closeOutPidStart")):
                try:
                    os.killpg(int(close), signal.SIGTERM)
                except OSError:
                    pass
                line = "%s close-out aborted by %s" % (req, _one_line(by, 80))
                self.say(line)
                return line
            if not alive and run.status == "blocked":
                self.restore_surfaces(run)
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
            self.restore_surfaces(run)
            return self._aborted(run, by, found, CARRY_WORKING_COPY, caller_pid, channel)

    def _aborted(self, run, by, found, carry, pid=None, channel="shell"):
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
        line = "%s aborted by %s; working copy left at %s, branch %s%s%s" % (
            run.req, _one_line(by, 80), run.wc, run.doc["branch"], ", PR %s" % ", ".join(urls) if urls else "",
            "; already merged: %s" % ", ".join(merged) if merged else "")
        self.say(line)
        self._release_holds()
        return line

    def _pr_urls(self, run):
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
        while True:
            with self.lock:
                run = self.next_ready()
            if run is None:
                return
            self.execute(run)

    def rehalt(self, run, field):
        state = run.read_primary_state()
        try:
            plan = self.compute_plan(run, state)
        except (eg.GateError, eg.Mismatch, es.SafetyError) as exc:
            plan = run.ledger().read()["plan"]
            run.doc.setdefault("notes", []).append("the plan could not be recomputed: %s" % exc)
        run.ledger().supersede(plan, field)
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
        with self.lock:
            if run.status in TERMINAL:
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
        box = self.box(run)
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
        pr["mergedRead"] = view.get("state", "")
        box.log("one_way_move", ["merge", pr["url"], str(res.returncode), view.get("state", "")],
                repo, res.returncode)
        self._note_merged(run, rid)
        return "merged"

    @staticmethod
    def _ready(box, url, repo):
        res = box.forge("adlc_forge_pr_ready", [url], repo)
        box.log("pr_ready", [url, str(res.returncode)], repo, res.returncode)

    def _note_merged(self, run, rid):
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
        return os.path.join(run.doc["specDir"], "pipeline-state.json")

    def _close_out_state(self, run, path):
        with open(run.primary_state_path(), encoding="utf-8") as fh:
            text = fh.read()
        rel = self._close_out_state_rel(run)
        esf.guarded_write(path, rel, text)
        return os.path.join(path, rel)

    def _carry_close_out(self, run, path):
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
        if not plan["prs"]:
            return "close-out refused: no merged PR to close out"
        for pr in plan["prs"]:
            state = pr.get("mergedRead") or "unread"
            if state != "MERGED":
                return "close-out refused: %s PR %s is %s, not MERGED" % (pr["repo"], pr["url"],
                                                                          state)
        return None

    def close_out(self, run, plan):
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
        base = eg.rev_parse(box, repo, "refs/remotes/origin/%s" % ib)
        res = box.git(repo, ["worktree", "add", "--no-track", "-b", branch, path,
                             "refs/remotes/origin/%s" % ib])
        if res.returncode != 0:
            self._close_out_failed(run, "failed", "close-out worktree: %s" % res.stderr.strip())
            return
        run.doc["closeOutWorkingCopy"] = path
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
            self.revoke_trust(run, path)
            self._close_out_failed(run, "failed", str(exc))
            return
        except (OSError, Refused) as exc:
            self.revoke_trust(run, path)
            self._close_out_failed(run, "failed", "the close-out's harness could not be "
                                   "started: %s" % exc)
            return
        run.exec.update({"closeOutPid": proc.pid, "closeOutPidStart": None, "closeOutLive": True})
        self._write_status(run)
        run.exec["closeOutPidStart"] = process_start(proc.pid)
        run.save()
        rc = proc.wait()
        self.reap(run, proc.pid)
        result = self._read_result(run, "close-out.json")
        stderr = self._read_text(run.file("close-out.stderr.log")) or ""
        run.exec["closeOutLive"] = False
        run.save()
        unread = self._denial_record(run, result, "close-out-prompt.txt", started,
                                     "closeOutDenialRecord", "close-out", path,
                                     resume=not by_launch)
        self._line_events(run, "close-out.json", result, stderr)
        surface_hits = self.verify_surfaces(run, [path], "exit")
        surface_hits += self._object_store_hits(run, halt=False)
        sandboxed, denied = self._stream_hits(adapter, result, stderr)
        if sandboxed:
            box.log("protocol_violation", [sandboxed], "", None)
            run.violation(sandboxed)
            surface_hits.append(sandboxed)
        self.revoke_trust(run, path)
        if surface_hits:
            self._close_out_failed(run, "failed", "%s: %s" % (PROTOCOL, "; ".join(surface_hits)))
            return
        if denied:
            self._close_out_failed(run, "failed",
                                   self._denied_reason(result, adapter.refusal_line(stderr)))
            return
        if by_launch and not result["session_id"]:
            said = "; the harness said, rc %s: %s" % (rc, self._harness_said(result)) \
                if result["is_error"] is True else ""
            self._close_out_failed(run, "failed", "no session id: the close-out's launch "
                                   "output named no session (REQ-662 ADR-32)%s" % said)
            return
        if unread:
            self._close_out_failed(run, "failed", self._unread_reason(
                unread, result, rc, ea.terminal_claim(result["text"])))
            return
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
                why = "the harness ended %s with an error, rc %s: %s" \
                    % (session, rc, self._harness_said(result))
            self._close_out_failed(run, "failed", why)
            return
        if result["error"]:
            self._close_out_failed(run, "failed", "the close-out's output did not parse: %s"
                                   % result["error"])
            return
        url = self._open_chore_pr(run, branch, match.group(1), base)
        if url:
            self._chore_gate(run, url, branch)

    def _open_chore_pr(self, run, branch, reported, base):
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
        with self.lock:
            if run.status != "blocked":
                return
            distrusted = self._distrusted(run)
            if distrusted:
                self.say("manual resume needed for %s (%s)" % (run.req, distrusted))
                return
            self.rebasing[run.req] = blocker
        try:
            self._rebase_and_relaunch(run, blocker)
        finally:
            with self.lock:
                self.rebasing.pop(run.req, None)

    def _rebasing_guard(self, req):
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

    def bind(self):
        self.sup_dir = self.sup_dir or el.create_run_dir(self.environ)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        with CWD_LOCK:
            os.chdir(self.sup_dir)
            server.bind("s")
        server.listen(8)
        return server

    def self_check(self, server):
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
                reply = {"ok": False, "error": "bad request: %s" % exc}
            try:
                conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))
            except OSError:
                pass

    def dispatch(self, request, pid):
        if not isinstance(request, dict):
            raise Refused("bad request: a request is one JSON object")
        op = request.get("op")
        if op == "ping":
            return {"ok": True, "pid": os.getpid(), "answerTokens": True}
        if type(pid) is not int or pid <= 0:
            self._unverified_peer(op, request)
        marker = request.get("execRun")
        if marker is not None and not isinstance(marker, str):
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
                raise Refused("bad request: answer text must be a string")
            allow, invocation = self._op_allowance(request, pid)
            self.answer(request["req"], text, pid, env, allow, invocation,
                        token=request.get("token"), answered_by=request.get("decidedBy", ""),
                        channel=request.get("channel", "shell"))
        elif op == "abort":
            return {"ok": True, "result": self.abort(request["req"], request.get("decidedBy", ""),
                                                     pid, env, request.get("channel", "shell"))}
        elif op == "reissue":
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
        if request.get("allowUnverified") is not True:
            return False, None
        inv = request.get("invocation")
        if not isinstance(inv, dict) or not isinstance(inv.get("id"), str) or not inv["id"] \
                or not isinstance(inv.get("startedAt"), str):
            raise Refused("bad request: --allow-unverified without the invocation that received "
                          "it")
        return True, {"id": inv["id"], "pid": pid, "startedAt": inv["startedAt"]}

    def kick(self):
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
    return "".join(c if c.isprintable() else " " for c in str(value))[:limit]


def _launches(where):
    seen = list(dict.fromkeys(_one_line(launch, 20) for launch in where))
    return ", ".join("the close-out" if launch == "close-out" else "launch %s" % launch
                     for launch in seen)


def _line_event_lines(events):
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
    state = {}
    try:
        state = run.read_wc_state() or run.read_primary_state()
    except OSError:
        pass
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
        lines.append("  refused answers since it blocked: %d"
                     % (run.doc.get("answerRefusals") or 0))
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
        last = answers[-1]
        lines.append("  last answer: launch %s by %s via %s, pid %s, at %s"
                     % (_one_line(last.get("launch"), 20), _one_line(last.get("answeredBy"), 80),
                        _one_line(last.get("channel"), 80), _one_line(last.get("callerPid"), 20),
                        _one_line(last.get("answeredAt"), 40)))
    closing = run.read_primary_state().get("closeOut")
    if isinstance(closing, dict) and closing.get("status") not in (None, "ok"):
        lines.append("  close-out: %s — %s" % (_one_line(closing.get("status")),
                                               _one_line(closing.get("reason"))))
    lines += _line_event_lines(run.doc.get("lineEvents"))
    for evidence in violations:
        lines.append("  %s: %s" % (PROTOCOL, _one_line(evidence, 2000)))
    for note in run.doc.get("notes", []):
        lines.append("  note: %s" % _one_line(note, 2000))
    return lines


def repo_root(cwd):
    res = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute",
                          "--git-common-dir"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         universal_newlines=True)
    if res.returncode != 0:
        raise Refused("not inside a git repository")
    return os.path.realpath(os.path.dirname(res.stdout.strip()))


def client_call(run, request):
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
            lines.append("  tokens are on the supervisor's dashboard; "
                         "`adlc sprint-exec reissue %s` prints fresh ones" % req)
    return lines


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
            cmd.add_argument("--token", default=None, help=argparse.SUPPRESS)
    return parser


def _parse(argv):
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
        orch.nested_guard(args.verb, orch.environ, os.getpid())
    if args.verb == "run":
        server = orch.bind()
        try:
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
            orch.self_check(server)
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


ANSWER_READ_TIMEOUT = 10
ANSWER_TOKEN_MAX = 256


def _read_answer_token(stream=None, timeout=ANSWER_READ_TIMEOUT):
    stream = sys.stdin if stream is None else stream
    if stream is None:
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
            if not chunk:
                break
            data += chunk
        line = data.split(b"\n", 1)[0].decode("utf-8")
    except (OSError, ValueError, EOFError):
        return ""
    return line[:ANSWER_TOKEN_MAX].strip()


def _client(orch, args):
    if args.verb == "answer" and args.token is not None:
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
            request.update({"allowUnverified": True, "invocation": orch.invocation})
    env = orch.environ
    pid = os.getpid()
    orch.caller_guard(run, env, pid)
    live = True
    if args.verb == "answer" or (args.verb == "reissue" and run.status == "blocked"):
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
