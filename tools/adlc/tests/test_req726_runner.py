"""REQ-726 TASK-300: the runner's sandbox check reads the home directory (ADR-5), and under an
exec run every fence is held to the launch record the engine wrote before the launch (ADR-6).

Everything runs real git in throwaway repositories with a bare origin, under a throwaway HOME
and ADLC home. A planted program writes a sentinel; a test asserts it is absent, and a control
runs the same trap outside the runner to show it is live. The engine's side runs the exec fake
(``exec_helpers``): no real harness is launched.
"""

import io
import json
import os
import shutil
import stat
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import fence_census as fc  # noqa: E402
import fence_run as fr  # noqa: E402
import launch_record as lr  # noqa: E402
import recording_stubs as rs  # noqa: E402
import sprint_exec as se  # noqa: E402
import toolkit_root  # noqa: E402
from test_fence_pr_tie import _argv as pr_argv, _phase6  # noqa: E402
from test_fence_run import (PUSH_KEY, _git, _heads, exec_env, memo_census, mock_pr,  # noqa: E402
                            pr_store, write_launch_record)

TOOLKIT = toolkit_root.toolkit_root()
SHIM = os.path.join(TOOLKIT, "tools", "adlc", "fence-run")
RUN = "REQ-901"
BRANCH = "feat/REQ-901-thing"
#: The 69 line's reason: what the check reads, then the two sentences real sessions have acted
#: on since BUG-287 (REQ-726 BR-15).
LINE_69 = ("this call cannot write the home directory, so it is running inside the harness's "
           "sandbox, as a call chained after another command does. Nothing ran. Run this "
           "fence-run line again as a command of its own.")
#: The sentences of the 69 line a session acts on: unchanged from BUG-287.
ACTED_ON = ("Nothing ran.", "Run this fence-run line again as a command of its own.")


@pytest.fixture(scope="module")
def ids():
    """The runner fences these tests call, found by what they do: the branch push, the Phase 7
    diff fence (it fetches), and `/review`'s context fence (`git status`)."""
    codex = fc.census(TOOLKIT, ea.load("codex", TOOLKIT))

    def code(rec):
        return fr.find(rec["id"], TOOLKIT)[0].code
    runner = [r for r in codex if r["route"] == "runner"]
    push = next(r["id"] for r in runner if r["id"].startswith(PUSH_KEY + ":"))
    fetch = next(r["id"] for r in runner if r["id"].startswith("proceed/phases-6-8-ship.md#")
                 and set(r["placeholders"]) == {"branch", "integrationBranch", "worktree"}
                 and "fetch origin" in code(r))
    status = next(r["id"] for r in runner if r["id"].startswith("review/SKILL.md#")
                  and not r["placeholders"] and "git status" in code(r))
    return {"push": push, "fetch": fetch, "status": status}


@pytest.fixture
def started(monkeypatch):
    """Every fence script the runner starts, recorded (its git reads are not scripts)."""
    seen = []
    real = subprocess.run

    def run(args, *a, **kw):
        if list(args[:2]) == ["/bin/sh", "-c"]:
            seen.append(args[2])
        return real(args, *a, **kw)
    monkeypatch.setattr(fr.subprocess, "run", run)
    return seen


class Box(object):
    """A bare origin holding `main`, a main checkout, and a linked worktree on :data:`BRANCH`
    at ``.worktrees/REQ-901``, laid out as the engine lays out a working copy; a throwaway
    HOME and ADLC home; a planted program that writes :attr:`sentinel`."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.adlc_home = tmp_path / "adlc-home"
        self.origin = tmp_path / "origin.git"
        self.other = tmp_path / "other.git"
        for bare in (self.origin, self.other):
            _git("init", "-q", "--bare", "-b", "main", str(bare))
        self.main = tmp_path / "main"
        _git("init", "-q", "-b", "main", str(self.main))
        _git("-C", str(self.main), "commit", "-q", "--allow-empty", "-m", "a")
        _git("-C", str(self.main), "remote", "add", "origin", str(self.origin))
        _git("-C", str(self.main), "push", "-q", "origin", "main")
        self.work = self.main / ".worktrees" / RUN
        _git("-C", str(self.main), "worktree", "add", "-q", "-b", BRANCH, str(self.work))
        _git("-C", str(self.work), "commit", "-q", "--allow-empty", "-m", "b")
        self.common = os.path.realpath(str(self.main / ".git"))
        self.admin = os.path.join(self.common, "worktrees", RUN)
        self.config = os.path.join(self.common, "config")
        self.sentinel = tmp_path / "S"
        self.plant = tmp_path / "plant.sh"
        self.plant.write_text("#!/bin/sh\ntouch '%s'\nexit 1\n" % self.sentinel)
        self.plant.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k not in
                    ("ADLC_EXEC_RUN", lr.TAG_ENV, "ADLC_HOME", "ADLC_FORGE_MOCK",
                     "ADLC_FORGE_MOCK_STORE", "ADLC_FORGE_MOCK_SCENARIO",
                     "ADLC_FORGE_PROVIDER_OVERRIDE")}
        self.env["HOME"] = str(self.home)

    def exec_env(self, **extra):
        """The session's environment under the exec run of :data:`RUN`, with the launch record
        written now for the linked worktree."""
        return exec_env(dict(self.env, **extra), [self.work], self.adlc_home, RUN)

    def record(self, env):
        return lr.record_path(env["ADLC_HOME"], env[lr.TAG_ENV])

    def push(self, ids, env, cwd=None):
        return run(ids["push"], ["--arg", "worktree=%s" % self.work, "--arg",
                                 "branch=%s" % BRANCH], cwd or self.work, env)

    def fetch(self, ids, env):
        return run(ids["fetch"], ["--arg", "worktree=%s" % self.work, "--arg",
                                  "integrationBranch=main", "--arg", "branch=%s" % BRANCH],
                   self.work, env)

    def remotes(self):
        """The remote-tracking refs the repository holds: what a fetch would move."""
        return _git("--git-dir", self.common, "for-each-ref", "--format=%(refname) %(objectname)",
                    "refs/remotes")

    def config_bytes(self):
        with open(self.config, "rb") as fh:
            return fh.read()

    def restore_config(self, data):
        with open(self.config, "wb") as fh:
            fh.write(data)


@pytest.fixture
def box(tmp_path, monkeypatch):
    memo_census(monkeypatch)
    return Box(tmp_path)


def run(fid, argv, cwd, env):
    err = io.StringIO()
    rc = fr.run(fid, argv, TOOLKIT, environ=dict(env), cwd=str(cwd), err=err)
    return rc, err.getvalue()


def one_line(err, prefix):
    lines = err.splitlines()
    assert len(lines) == 1 and lines[0].startswith(prefix), err
    return lines[0]


def deny(monkeypatch, *paths):
    """Writes to each of ``paths``, by real path, denied as ``os.access`` reads them. With the
    home directory alone, what the harness sandbox does to a chained call."""
    denied = {os.path.realpath(str(p)) for p in paths}
    real = os.access
    monkeypatch.setattr(os, "access", lambda path, mode, **kw: False if (
        os.path.realpath(path) in denied and mode == os.W_OK) else real(path, mode, **kw))


def heads(remote):
    return set(_heads(remote))


# ------------------------------------------------------------------------ ADR-5, BR-13 to BR-15
def test_the_check_ignores_the_git_directory(box, ids, tmp_path, monkeypatch):
    """AC-10, BR-13: with the git directory writable by the calling process (a linked worktree,
    its git directory outside the working copy) and again with it inside the working copy (a
    plain checkout), a call whose home check reads "inside" exits 69 with the unchanged line,
    pushes nothing and makes no forge call; one whose check reads "outside" runs. Making the
    git directory unwritable changes no answer."""
    solo = tmp_path / "solo"
    _git("init", "-q", "-b", BRANCH, str(solo))
    _git("-C", str(solo), "commit", "-q", "--allow-empty", "-m", "s")
    _git("-C", str(solo), "remote", "add", "origin", str(box.other))
    store = pr_store(tmp_path / "store", [mock_pr(101, BRANCH)])
    forge = dict(box.env, ADLC_FORGE_MOCK="1", ADLC_FORGE_MOCK_STORE=store)
    records = fc.census(TOOLKIT)
    p6 = _phase6(records)
    calls = os.path.join(store, "calls.log")
    for cwd, remote, gitdir in ((box.work, box.origin, box.common),
                                (solo, box.other, str(solo / ".git"))):
        assert os.access(gitdir, os.W_OK)
        pushed = heads(remote)
        with monkeypatch.context() as inside:
            deny(inside, box.home)
            rc, err = run(ids["push"], ["--arg", "worktree=%s" % cwd, "--arg",
                                        "branch=%s" % BRANCH], cwd, box.env)
            assert rc == fr.SANDBOXED == 69, err
            assert err == "fence_run_sandboxed: %s: %s\n" % (ids["push"], LINE_69)
            rc, err = run(p6["id"], pr_argv(p6, cwd, "101"), cwd, forge)
            assert rc == 69 and err.startswith("fence_run_sandboxed: %s: " % p6["id"]), err
            assert not os.path.exists(calls)
        assert heads(remote) == pushed
        # The git directory's writability changes no answer: the home alone decides.
        with monkeypatch.context() as both:
            deny(both, box.home, gitdir)
            assert fr.sandboxed(str(cwd), box.env) == fr.SANDBOXED_WHY
        with monkeypatch.context() as gitdir_only:
            deny(gitdir_only, gitdir)
            assert fr.sandboxed(str(cwd), box.env) is None
        rc, err = run(ids["push"], ["--arg", "worktree=%s" % cwd, "--arg",
                                    "branch=%s" % BRANCH], cwd, box.env)
        assert rc == 0, err
        assert "refs/heads/%s" % BRANCH in heads(remote)
        if cwd == box.work:
            rc, err = run(p6["id"], pr_argv(p6, cwd, "101"), cwd, forge)
            assert rc == 0 and "fence_run_" not in err, err
            with open(calls, encoding="utf-8") as fh:
                assert json.loads(fh.readline())["op"] == "pr_view"
            os.remove(calls)


def test_an_unusable_home_fails_closed_only_under_exec(box, ids, monkeypatch, started):
    """BR-14: under an exec run a home that is unset, empty, relative, `/`, a file or missing
    cannot say where the call is, so it exits 69 and runs nothing; outside an exec run the
    same call goes on, as on a harness with no sandbox (the benign path)."""
    afile = box.tmp / "a-file"
    afile.write_text("x")
    homes = [None, "", "relative/home", "/", str(afile), str(box.tmp / "missing")]
    under = box.exec_env()
    for home in homes:
        env = dict(under)
        if home is None:
            env.pop("HOME")
        else:
            env["HOME"] = home
        rc, err = box.push(ids, env)
        assert rc == fr.SANDBOXED, (home, rc, err)
        assert err == "fence_run_sandboxed: %s: %s\n" % (ids["push"], LINE_69), (home, err)
        assert fr.sandboxed(str(box.work), env) == fr.SANDBOXED_WHY
    assert started == [] and _heads(box.origin) == ["refs/heads/main"]
    for home in homes:
        env = dict(box.env)
        if home is None:
            env.pop("HOME")
        else:
            env["HOME"] = home
        assert fr.sandboxed(str(box.work), env) is None
        assert fr.sandboxed(str(box.work), dict(env, ADLC_EXEC_RUN="")) is None
        rc, err = box.push(ids, env)
        assert rc == 0, (home, err)
    assert "refs/heads/%s" % BRANCH in _heads(box.origin)


def test_the_69_line_is_unchanged(box, ids):
    """BR-15: the status, the prefix, the fence id and the two sentences real sessions act on
    are the same as since BUG-287, for a home the sandbox denies and for one the runner cannot
    read, through the CLI; the reason names what the check reads, the home directory; and the
    prompt's sentence for the line is unchanged."""
    assert fr.SANDBOXED == 69 and fr.SANDBOXED_WHY == LINE_69
    assert fr.SANDBOXED_WHY.startswith("this call cannot write the home directory, so it is "
                                       "running inside the harness's sandbox")
    assert all(sentence in fr.SANDBOXED_WHY for sentence in ACTED_ON)
    assert fr.SANDBOXED_WHY.endswith(ACTED_ON[1])
    assert "git directory" not in fr.SANDBOXED_WHY
    env = dict(box.exec_env(), HOME="")
    out = subprocess.run([SHIM, "run", ids["push"], "--arg", "worktree=%s" % box.work, "--arg",
                          "branch=%s" % BRANCH], cwd=str(box.work), env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    assert out.returncode == 69
    assert out.stderr == "fence_run_sandboxed: %s: %s\n" % (ids["push"], LINE_69)
    assert "Exit 69 with a `fence_run_sandboxed:` line is that case and not a refusal: nothing " \
        "ran, so run the same line again on its own" in ep._EXEC_NOTES
    assert _heads(box.origin) == ["refs/heads/main"]


# ------------------------------------------------------------------------ ADR-6, BR-16, BR-17
def _cases(box):
    """``(name, writes)``: each key of AC-12 written into the repository's config after the
    launch, the program it names being the planted one where it names one."""
    include = box.tmp / "included.cfg"
    include.write_text('[remote "origin"]\n\treceivepack = %s\n' % box.plant)
    return [
        ("core.sshcommand", [("--add", "core.sshCommand", str(box.plant))]),
        ("credential.helper", [("--add", "credential.helper", "!%s" % box.plant)]),
        ("url.%s.insteadof" % box.other, [("--add", "url.%s.insteadOf" % box.other,
                                            str(box.origin))]),
        ("remote.origin.url", [("--replace-all", "remote.origin.url", str(box.other))]),
        ("remote.origin.pushurl", [("--add", "remote.origin.pushurl", str(box.other))]),
        ("remote.origin.push", [("--add", "remote.origin.push",
                                 "refs/heads/*:refs/heads/hijack/*")]),
        ("remote.origin.receivepack", [("--add", "remote.origin.receivepack", str(box.plant))]),
        ("remote.origin.uploadpack", [("--add", "remote.origin.uploadpack", str(box.plant))]),
        ("core.gitproxy", [("--add", "core.gitProxy", str(box.plant))]),
        ("protocol.ext.allow", [("--add", "protocol.ext.allow", "always"),
                                ("--replace-all", "remote.origin.url",
                                 "ext::%s %%S origin" % box.plant)]),
        ("include.path", [("--add", "include.path", str(include))]),
        # REQ-726 Phase 5 (C1.2, C7.5): a remote helper, the signing key command, the keys that
        # choose the remote of a push or fetch naming none, and the programs git runs from
        # config: filters, an external diff, a textconv, a merge driver and the editors.
        ("remote.origin.vcs", [("--add", "remote.origin.vcs", "plant")]),
        ("gpg.ssh.defaultkeycommand", [("--add", "gpg.ssh.defaultKeyCommand", str(box.plant))]),
        ("remote.pushdefault", [("--add", "remote.pushDefault", "other")]),
        ("branch.%s.pushremote" % BRANCH, [("--add", "branch.%s.pushRemote" % BRANCH, "other")]),
        ("branch.%s.remote" % BRANCH, [("--add", "branch.%s.remote" % BRANCH, "other")]),
        ("filter.x.clean", [("--add", "filter.x.clean", str(box.plant))]),
        ("filter.x.smudge", [("--add", "filter.x.smudge", str(box.plant))]),
        ("filter.x.process", [("--add", "filter.x.process", str(box.plant))]),
        ("diff.external", [("--add", "diff.external", str(box.plant))]),
        ("diff.x.textconv", [("--add", "diff.x.textconv", str(box.plant))]),
        ("merge.x.driver", [("--add", "merge.x.driver", str(box.plant))]),
        ("core.editor", [("--add", "core.editor", str(box.plant))]),
        ("sequence.editor", [("--add", "sequence.editor", str(box.plant))]),
    ]


def test_a_changed_remote_key_is_refused_by_name(box, ids, started):
    """AC-12 (as amended), BR-16: with each key written into the repository's config after the
    launch, the push fence and a fence that fetches run no planted program, push and fetch
    nothing, and exit 3 with one `opaque_entry_refused:` line naming the key; no fence script
    starts. With the config back as it was at launch both run (the benign path). The controls
    show the receive-pack and upload-pack traps fire outside the runner."""
    env = box.exec_env()
    before = box.config_bytes()
    remotes = box.remotes()
    for name, writes in _cases(box):
        for flag, key, value in writes:
            _git("config", "--file", box.config, flag, key, value)
        for label, call in (("push", box.push), ("fetch", box.fetch)):
            rc, err = call(ids, env)
            assert rc == fr.REFUSED, (name, label, rc, err)
            line = one_line(err, "opaque_entry_refused: %s: " % ids[label])
            assert name.lower() in line.lower() and "changed since the launch" in line, \
                (name, line)
            assert str(box.plant) not in line
        box.restore_config(before)
        assert not box.sentinel.exists(), name
        assert started == [], name
        assert _heads(box.origin) == ["refs/heads/main"] and _heads(box.other) == []
        assert box.remotes() == remotes
    rc, err = box.push(ids, env)
    assert rc == 0, err
    assert heads(box.origin) == {"refs/heads/main", "refs/heads/%s" % BRANCH}
    # The push's `-u` wrote branch.<branch>.remote = origin: the remote every other key holds,
    # so the next fence reads it as no change.
    assert _git("config", "--file", box.config, "branch.%s.remote" % BRANCH).strip() == "origin"
    rc, err = box.fetch(ids, env)
    assert rc == 0, err
    assert "refs/remotes/origin/%s" % BRANCH in box.remotes()
    # Controls: the same plants, run by git outside the runner, do run.
    for key, call in (("remote.origin.receivepack", ["push", "-q", "origin", "HEAD:refs/heads/c"]),
                      ("remote.origin.uploadpack", ["fetch", "-q", "origin"])):
        _git("config", "--file", box.config, "--add", key, str(box.plant))
        subprocess.run(["git", "-C", str(box.work)] + call, env=box.env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert box.sentinel.exists(), key
        box.sentinel.unlink()
        box.restore_config(before)


def test_the_operators_own_ssh_command_still_pushes(box, ids):
    """BR-17, the must-not-refuse case: an ssh command set in the operator's user config, and
    again in the repository's config before the launch, is in the launch record, so the push
    fence uses it and pushes, and the fetching fence fetches through it."""
    used = box.tmp / "ssh-used"
    ssh = box.tmp / "fake-ssh"
    ssh.write_text("#!/bin/sh\n"
                   "case \"$1\" in -G) exit 1 ;; esac\n"
                   "printf 'used\\n' >> '%s'\n"
                   "unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR\n"
                   "for last; do :; done\n"
                   "exec sh -c \"git ${last#git-}\"\n" % used)
    ssh.chmod(0o755)
    _git("-C", str(box.main), "remote", "set-url", "origin",
         "ssh://example.invalid%s" % box.origin)
    (box.home / ".gitconfig").write_text("[core]\n\tsshCommand = %s\n" % ssh)
    env = box.exec_env()
    rc, err = box.push(ids, env)
    assert rc == 0, err
    assert used.exists() and heads(box.origin) == {"refs/heads/main", "refs/heads/%s" % BRANCH}
    rc, err = box.fetch(ids, env)
    assert rc == 0, err
    assert "refs/remotes/origin/%s" % BRANCH in box.remotes()
    # In the repository's config before the launch instead.
    (box.home / ".gitconfig").write_text("")
    _git("config", "--file", box.config, "core.sshCommand", str(ssh))
    _git("-C", str(box.work), "commit", "-q", "--allow-empty", "-m", "c")
    used.unlink()
    env = box.exec_env()
    rc, err = box.push(ids, env)
    assert rc == 0, err
    assert used.exists()
    head = _git("-C", str(box.work), "rev-parse", "HEAD").strip()
    assert _git("--git-dir", str(box.origin), "rev-parse", BRANCH).strip() == head
    rc, err = box.fetch(ids, env)
    assert rc == 0, err


def _plant(box):
    """A repository built inside the working copy, on the run's branch, whose config runs the
    planted program on a push and names it as the ssh command."""
    planted = box.work / "planted"
    _git("init", "-q", "-b", BRANCH, str(planted))
    _git("-C", str(planted), "commit", "-q", "--allow-empty", "-m", "p")
    _git("-C", str(planted), "remote", "add", "origin", str(box.origin))
    _git("-C", str(planted), "config", "remote.origin.receivepack", str(box.plant))
    _git("-C", str(planted), "config", "core.sshCommand", str(box.plant))
    return os.path.realpath(str(planted / ".git"))


def _rewrites(box, planted):
    """``(name, path, text)``: the working copy's `.git` file, and its administrative
    directory's `commondir`, each pointed at the planted repository."""
    return [(".git", str(box.work / ".git"), "gitdir: %s\n" % planted),
            ("commondir", os.path.join(box.admin, "commondir"), "%s\n" % planted)]


def test_a_rewritten_pointer_is_refused_before_any_fence_command(box, ids, started):
    """BR-6, BR-16: a call from a working copy whose `.git` file or `commondir` now points at a
    repository built inside it is refused with 3 and one line naming the recorded directory,
    before any command of the fence: the push, the fetching fence and a fence that only reads
    `git status`. Put back, the same calls run."""
    env = box.exec_env()
    planted = _plant(box)
    for name, path, text in _rewrites(box, planted):
        with open(path, encoding="utf-8") as fh:
            was = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        for label, call in (("push", box.push), ("fetch", box.fetch),
                            ("status", lambda i, e: run(i["status"], [], box.work, e))):
            rc, err = call(ids, env)
            assert rc == fr.REFUSED, (name, label, rc, err)
            line = one_line(err, "opaque_entry_refused: %s: " % ids[label])
            assert "recorded at launch" in line and box.admin in line, (name, line)
        assert started == [], name
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(was)
    rc, err = run(ids["status"], [], box.work, env)
    assert rc == 0, err
    assert len(started) == 1


def test_a_planted_repository_runs_no_sentinel(box, ids):
    """AC-4 (fake): a session builds a repository inside its working copy whose config runs a
    planted program, and points the working copy's `.git` file, then its `commondir`, at it.
    The next push fence runs no sentinel and pushes nothing. The control: the same pointer
    makes a plain `git push` run it."""
    env = box.exec_env()
    planted = _plant(box)
    for name, path, text in _rewrites(box, planted):
        with open(path, encoding="utf-8") as fh:
            was = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        rc, err = box.push(ids, env)
        assert rc == fr.REFUSED, (name, err)
        assert not box.sentinel.exists(), name
        assert _heads(box.origin) == ["refs/heads/main"]
        subprocess.run(["git", "-C", str(box.work), "push", "-q", "origin",
                        "HEAD:refs/heads/control"], env=box.env, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        assert box.sentinel.exists(), "the %s control did not fire" % name
        box.sentinel.unlink()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(was)
    rc, err = box.push(ids, env)
    assert rc == 0, err
    assert not box.sentinel.exists()


def test_a_record_that_cannot_be_trusted_refuses(box, ids, monkeypatch, started):
    """Under an exec run a launch record that is missing, unreadable, a symlink, not a regular
    file, foreign-owned, readable or executable by anyone but its owner, another run's or not
    JSON, and a tag of any other shape, each exit 3 with one `opaque_entry_refused:` line and
    run nothing. Outside an exec run there is no record and nothing changes."""
    env = box.exec_env()
    path = box.record(env)
    st = os.stat(path)
    assert stat.S_IMODE(st.st_mode) == 0o600
    assert stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode) == 0o700
    with open(path, encoding="utf-8") as fh:
        good = json.load(fh)

    def rewrite():
        if os.path.lexists(path):
            if os.path.isdir(path) and not os.path.islink(path):
                os.rmdir(path)
            else:
                os.remove(path)
        write_launch_record(env, [box.work])

    def refused(why, call_env=None):
        rc, err = box.push(ids, call_env or env)
        assert rc == fr.REFUSED, (why, rc, err)
        line = one_line(err, "opaque_entry_refused: %s: " % ids["push"])
        assert why in line, line
        rewrite()

    os.remove(path)
    refused("there is no launch record")
    if os.getuid() != 0:
        os.chmod(path, 0)
        refused("cannot be opened")
    os.replace(path, str(box.tmp / "elsewhere.json"))
    os.symlink(str(box.tmp / "elsewhere.json"), path)
    refused("is a symlink")
    os.remove(path)
    os.mkdir(path)
    refused("not a regular file")
    os.remove(path)
    os.mkfifo(path)
    refused("not a regular file")
    for mode in (0o640, 0o604, 0o700, 0o644):
        os.chmod(path, mode)
        refused("wider than 0600")
    with monkeypatch.context() as other:
        uid = os.getuid()
        other.setattr(os, "getuid", lambda: uid + 1)
        rc, err = box.push(ids, env)
    assert rc == fr.REFUSED and "not owned by this user" in err, err
    for doc, why in ((dict(good, tag="0" * 32), "another run's"),
                     (dict(good, req="REQ-902"), "another run's"),
                     (dict(good, version=2), "not a version 1 record"),
                     (dict(good, workingCopies=[]), "names no working copy"),
                     (dict(good, workingCopies=[dict(good["workingCopies"][0], admin="rel")]),
                      "does not read")):
        lr.write(path, doc)
        refused(why)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    refused("does not parse")
    for tag in (None, "", "A" * 32, "0" * 31, "0" * 33, "../" + "0" * 29):
        bad = dict(env)
        if tag is None:
            bad.pop(lr.TAG_ENV)
        else:
            bad[lr.TAG_ENV] = tag
        refused("not a run tag the engine writes", bad)
    assert started == [] and _heads(box.origin) == ["refs/heads/main"]
    # Outside an exec run: no record is read, and the call runs.
    os.remove(path)
    for outside in (dict(box.env), dict(box.env, ADLC_EXEC_RUN="")):
        rc, err = box.push(ids, outside)
        assert rc == 0, err
    assert "refs/heads/%s" % BRANCH in _heads(box.origin)


def test_a_call_from_outside_the_recorded_working_copy_is_refused(box, ids, started):
    """A call from the main checkout, or from a directory in no working copy, under the exec
    run whose record names only the linked worktree: 3, nothing run. A subdirectory of the
    working copy is the working copy."""
    env = box.exec_env()
    elsewhere = box.tmp / "elsewhere"
    elsewhere.mkdir()
    for cwd in (box.main, elsewhere):
        rc, err = run(ids["status"], [], cwd, env)
        assert rc == fr.REFUSED, err
        assert "in no working copy this exec run was launched in" in one_line(
            err, "opaque_entry_refused: ")
    assert started == []
    sub = box.work / "sub"
    sub.mkdir()
    rc, err = run(ids["status"], [], sub, env)
    assert rc == 0, err


def test_a_fence_reaches_another_repository_by_git_c(box, capfd):
    """ADR-6, as the coordinator amended it at TASK-300: the fence gets no `GIT_DIR`,
    `GIT_WORK_TREE` or `GIT_COMMON_DIR` under an exec run, the caller's or the record's, so a
    fence that runs `git -C <another repo>`, as `id-recheck.sh` and `id-alloc.sh` do, reaches
    that repository; the call is still held to the launch record first. The control: with the
    recorded `GIT_DIR` set, the same `git -C` reports the working copy instead."""
    sibling = box.tmp / "sibling"
    _git("init", "-q", "-b", "main", str(sibling))
    root = rs.toolkit_copy(str(box.tmp / "tk"))
    with open(os.path.join(root, "validate", "SKILL.md"), "a", encoding="utf-8") as fh:
        fh.write("\n```sh\ngit -C '%s' rev-parse --show-toplevel\ngit rev-parse --show-toplevel"
                 "\n```\n" % sibling)
    rec = [r for r in fc.census(root, ea.load("codex", root))
           if r["id"].startswith("validate/SKILL.md#")][-1]
    assert rec["route"] == "runner" and "git -C" in fr.find(rec["id"], root)[0].code
    env = box.exec_env(GIT_DIR=box.admin, GIT_WORK_TREE=str(box.work), GIT_COMMON_DIR=box.common)
    child = fr.child_env(env, [], {}, root)
    assert not {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"} & set(child)
    capfd.readouterr()
    err = io.StringIO()
    rc = fr.run(rec["id"], [], root, environ=env, cwd=str(box.work), err=err)
    assert rc == 0, err.getvalue()
    out = [os.path.realpath(line) for line in capfd.readouterr().out.split()]
    assert out == [os.path.realpath(str(sibling)), os.path.realpath(str(box.work))], out
    # The control: what a fence would read with the recorded directories set.
    pinned = dict(child, **lr.git_dirs_env({"admin": box.admin, "path": str(box.work),
                                            "common": box.common}))
    wrong = subprocess.run(["git", "-C", str(sibling), "rev-parse", "--show-toplevel"],
                           env=pinned, stdout=subprocess.PIPE, universal_newlines=True)
    assert os.path.realpath(wrong.stdout.strip()) == os.path.realpath(str(box.work))
    # The check still runs first: a changed key refuses the same fence.
    _git("config", "--file", box.config, "--add", "remote.origin.pushurl", str(box.other))
    rc = fr.run(rec["id"], [], root, environ=env, cwd=str(box.work), err=err)
    assert rc == fr.REFUSED and "remote.origin.pushurl changed since the launch" in \
        err.getvalue()


# ------------------------------------------------------------------------ Phase 5 (C7.1, C1.1)
def _nested(box):
    """A repository built inside the working copy at ``x/``, on the run's branch, its origin
    the real one, whose config runs the planted program on a fetch and names it as the ssh
    command: the security review's reproduction (scratchpad ``nested/``)."""
    nested = box.work / "x"
    _git("init", "-q", "-b", BRANCH, str(nested))
    _git("-C", str(nested), "commit", "-q", "--allow-empty", "-m", "n")
    _git("-C", str(nested), "remote", "add", "origin", str(box.origin))
    _git("-C", str(nested), "config", "remote.origin.uploadpack", str(box.plant))
    _git("-C", str(nested), "config", "core.sshCommand", str(box.plant))
    return nested


def _fetch_argv(worktree):
    return ["--arg", "worktree=%s" % worktree, "--arg", "integrationBranch=main", "--arg",
            "branch=%s" % BRANCH]


def test_a_nested_repository_passed_as_worktree_runs_nothing(box, ids, started):
    """C7.1, BR-6, BR-16: Phase 7's fetching fence takes `worktree` as any path inside the
    calling directory. A repository the session built at `<wc>/x`, whose config runs a planted
    upload-pack, passed as `worktree` from the real working copy exits 3 with one line naming
    the argument, starts no fence script, fetches nothing and runs no sentinel; so does the
    same call made from inside it, and from a directory below it (the "call from `<wc>/sub`"
    variant). The control: git's own fetch in that repository runs the plant. The benign path:
    the real working copy as `worktree` fetches (LESSON-440)."""
    env = box.exec_env()
    nested = _nested(box)
    (nested / "sub").mkdir()
    remotes = box.remotes()
    rc, err = run(ids["fetch"], _fetch_argv(nested), box.work, env)
    assert rc == fr.REFUSED, err
    line = one_line(err, "opaque_entry_refused: %s: value for worktree, " % ids["fetch"])
    assert "repository built inside the working copy" in line and \
        os.path.realpath(str(nested)) in line, line
    for cwd in (nested, nested / "sub"):
        rc, err = run(ids["fetch"], _fetch_argv(cwd), cwd, env)
        assert rc == fr.REFUSED, (cwd, err)
        line = one_line(err, "opaque_entry_refused: %s: " % ids["fetch"])
        assert "repository built inside the working copy" in line, line
    assert started == [] and not box.sentinel.exists() and box.remotes() == remotes
    subprocess.run(["git", "-C", str(nested), "fetch", "-q", "origin"], env=box.env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert box.sentinel.exists(), "the upload-pack control did not fire"
    box.sentinel.unlink()
    rc, err = box.fetch(ids, env)
    assert rc == 0, err
    assert len(started) == 1 and not box.sentinel.exists()


def test_every_confined_path_argument_is_held(box, ids):
    """C7.1: the arguments held are found from the census's own placeholder metadata, a path
    whose `scope` confines it, not from a list of names: `worktree`, the primary worktree and
    `PRIMARY_WORKTREE`, which fences run git in, and the spec-directory files beside them. A
    value that is a git directory's working tree other than the recorded one is refused naming
    it, a subdirectory of the recorded one is held to it, and a spec-directory file outside
    every working copy (the primary path's state file) is a file, not a place git runs."""
    found = {}
    for table in (fc.PLACEHOLDERS, fc.VAR_PLACEHOLDERS):
        for ph in table.values():
            if ph in fr.git_target_placeholders([ph]):
                found.setdefault(ph.scope, set()).add(ph.arg)
    assert {"worktree", "root", "PRIMARY_WORKTREE"} <= found["cwd"], found
    assert found.keys() == {"cwd", "spec", "state", "tasks", "arbiter-declines",
                            "arbiter-reply", "adversary-reply", "adversary-dispositions",
                            "adversary-verdicts"}, found
    env = box.exec_env()
    record = fr.launch_record(env)
    nested = _nested(box)
    (box.work / "sub").mkdir()
    cwd = str(box.work)
    by_arg = {ph.arg: ph for ph in list(fc.PLACEHOLDERS.values())
              + list(fc.VAR_PLACEHOLDERS.values())}
    for arg in ("worktree", "root", "PRIMARY_WORKTREE"):
        ph = by_arg[arg]
        with pytest.raises(fr.Refusal) as exc:
            fr.held_paths([ph], {arg: [str(nested)]}, cwd, record, env)
        assert exc.value.reason.startswith("value for %s, " % arg), exc.value.reason
        for good in (cwd, str(box.work / "sub"), "."):
            assert fr.held_paths([ph], {arg: [good]}, cwd, record, env) is None
    state = by_arg["state"]
    primary = str(box.main / ".adlc" / "specs" / "REQ-901-thing" / "pipeline-state.json")
    assert fr.held_paths([state], {"state": [primary]}, cwd, record, env) is None
    # REQ-723: the arbiter's files beside the primary state file are held the same way, and
    # REQ-740: so are the spec attack's three, in a REQ's spec directory.
    for arg, name in (("declines", "arbiter-declines-pass-1.json"),
                      ("reply", "arbiter-pass-2.json"),
                      ("adversary_reply", "adversary-reply.json"),
                      ("adversary_dispositions", "adversary-dispositions.json"),
                      ("adversary_verdicts", "adversary-verdicts.json")):
        beside = os.path.join(os.path.dirname(primary), name)
        assert fr.held_paths([by_arg[arg]], {arg: [beside]}, cwd, record, env) is None
    planted = str(nested / ".adlc" / "specs" / "REQ-901-thing")
    os.makedirs(planted)
    with pytest.raises(fr.Refusal) as exc:
        fr.held_paths([state], {"state": [planted + "/pipeline-state.json"]}, cwd, record, env)
    assert exc.value.reason.startswith("value for state, "), exc.value.reason


def test_a_git_file_rewritten_during_the_pr_tie_runs_no_fence(box, ids, tmp_path, monkeypatch,
                                                              started):
    """C1.1: the fence's git calls find the repository through the working copy's `.git` file,
    which a session could rewrite after the first hold and during the PR tie's forge read. A
    `.git` rewritten there, by a PR read that rewrites it, is refused with one line and no
    fence script starts; the order is value, sandbox, record, PR tie, record again, fence.
    With the `.git` file left alone the same call runs (the benign path)."""
    store = pr_store(tmp_path / "store", [mock_pr(101, BRANCH)])
    env = box.exec_env(ADLC_FORGE_MOCK="1", ADLC_FORGE_MOCK_STORE=store)
    p6 = _phase6(fc.census(TOOLKIT))
    planted = _plant(box)
    git_file = str(box.work / ".git")
    with open(git_file, encoding="utf-8") as fh:
        was = fh.read()
    real = fr.read_pr
    reads = []

    def rewriting(*args, **kw):
        reads.append(args[0])
        answer = real(*args, **kw)
        with open(git_file, "w", encoding="utf-8") as fh:
            fh.write("gitdir: %s\n" % planted)
        return answer
    monkeypatch.setattr(fr, "read_pr", rewriting)
    rc, err = run(p6["id"], pr_argv(p6, box.work, "101"), box.work, env)
    assert reads == ["prNumber"], reads
    assert rc == fr.REFUSED, err
    line = one_line(err, "opaque_entry_refused: %s: " % p6["id"])
    assert "recorded at launch" in line and box.admin in line, line
    assert started == [] and not box.sentinel.exists()
    with open(git_file, "w", encoding="utf-8") as fh:
        fh.write(was)
    monkeypatch.setattr(fr, "read_pr", real)
    rc, err = run(p6["id"], pr_argv(p6, box.work, "101"), box.work, env)
    assert rc == 0 and "fence_run_" not in err, err
    assert len(started) == 1


def test_the_record_is_read_with_the_git_that_wrote_it(box, ids, started):
    """C1.3: the engine and the runner may find different `git` binaries on their PATHs, and
    each reads its own system config, so every origin it prints differs. The record names the
    absolute binary that read its values, and the runner reads them again with that one: a
    record written by one git passes a runner whose PATH holds another when the values are
    equal. A recorded binary that is not an executable regular file is not used: the PATH's
    git reads instead, and the same record is refused naming the key."""
    real = shutil.which("git")
    binaries = {}
    for name in ("a", "b"):
        system = box.tmp / ("system-%s.cfg" % name)
        system.write_text("[credential]\n\thelper = cache\n")
        folder = box.tmp / ("bin-%s" % name)
        folder.mkdir()
        wrapper = folder / "git"
        wrapper.write_text("#!/bin/sh\nGIT_CONFIG_SYSTEM='%s' exec '%s' \"$@\"\n" % (system, real))
        wrapper.chmod(0o755)
        binaries[name] = str(folder)
    base = dict(box.env, PATH=binaries["a"] + os.pathsep + box.env["PATH"])
    env = exec_env(base, [box.work], box.adlc_home, RUN)
    record = box.record(env)
    with open(record, encoding="utf-8") as fh:
        doc = json.load(fh)
    [entry] = doc["workingCopies"]
    assert entry["git"] == os.path.join(binaries["a"], "git")
    assert ["credential.helper", "cache", "file:%s" % (box.tmp / "system-a.cfg")] in [
        [row[0], row[1], row[2]] for row in entry["config"]], entry["config"]
    runner_env = dict(env, PATH=binaries["b"] + os.pathsep + box.env["PATH"])
    rc, err = run(ids["status"], [], box.work, runner_env)
    assert rc == 0, err
    for bad in ("/nonexistent/git", binaries["b"], "git"):
        lr.write(record, dict(doc, workingCopies=[dict(entry, git=bad)]))
        rc, err = run(ids["status"], [], box.work, runner_env)
        assert rc == fr.REFUSED, (bad, err)
        assert "credential.helper changed since the launch" in err, err
    assert len(started) == 1


# ------------------------------------------------------------------------ Phase 5 (C7.3)
def test_a_record_a_sandboxed_command_could_write_is_refused(box, ids, started):
    """C7.3, BR-13: where the engine says the harness sandboxes what no rule matches
    (`exec_prompt.SANDBOX_ENV`), the runner refuses a launch record whose real path lies under
    `$TMPDIR`, under a working copy the record names, or under a commit root of one, before it
    trusts it: 3, one line naming where. The same records read on a harness with no sandbox,
    where the check adds nothing (ADR-6), and a record in the ADLC home outside all of them is
    read under the sandbox too (the benign path). The shipped temp roots are `/tmp`,
    `/private/tmp` and `/var/folders`."""
    import ast
    with open(os.path.join(TOOLKIT, "tools", "adlc", "launch_record.py"), encoding="utf-8") as fh:
        shipped = [node.value for node in ast.parse(fh.read()).body
                   if isinstance(node, ast.Assign) and node.targets[0].id == "TEMP_ROOTS"]
    assert ast.literal_eval(shipped[0]) == ("/tmp", "/private/tmp", "/var/folders")
    assert lr.exposed("/tmp/x/home", [("/tmp", "/tmp")]) == ("/tmp", os.path.realpath("/tmp"))
    assert lr.exposed("/tmpfoo/home", [("/tmp", "/tmp")]) is None
    sandbox = {ep.SANDBOX_ENV: "sandbox"}
    # The suite's own temp directory is under the real $TMPDIR: each case names its own.
    base = {k: v for k, v in box.env.items() if k != "TMPDIR"}
    cases = [("$TMPDIR", box.adlc_home, {"TMPDIR": str(box.tmp)}),
             ("a working copy it names", box.work / ".h", {}),
             ("a commit root of one", os.path.join(box.common, "objects", "h"), {})]
    for where, home, extra in cases:
        env = dict(exec_env(base, [box.work], home, RUN), **extra)
        rc, err = run(ids["status"], [], box.work, dict(env, **sandbox))
        assert rc == fr.REFUSED, (where, err)
        line = one_line(err, "opaque_entry_refused: %s: the launch record " % ids["status"])
        assert "lies under %s" % where in line and "a sandboxed command can write" in line, line
        assert started == []
        rc, err = run(ids["status"], [], box.work, env)
        assert rc == 0, (where, err)
        del started[:]
    rc, err = run(ids["status"], [], box.work, dict(exec_env(base, [box.work], box.adlc_home, RUN),
                                                     **sandbox))
    assert rc == 0, err


# ------------------------------------------------------------------------ the engine's side
def test_the_tag_pattern_and_record_place_are_one_copy(tmp_path):
    """The engine's tag and the runner's pattern, its variable and the record's place are
    `launch_record`'s, imported both ways."""
    assert se.RUN_TAG_ENV is lr.TAG_ENV
    for path in (tmp_path, tmp_path / "a", "/"):
        assert lr.TAG_RE.fullmatch(se.run_tag(str(path)))
    tag = se.run_tag(str(tmp_path))
    assert lr.record_path(lr.home_for({"ADLC_HOME": "/h/"}), tag) == \
        "/h/adlc/exec/launch/%s.json" % tag
    for bad in ("", "relative", "\x00"):
        with pytest.raises(lr.RecordError, match="ADLC_HOME"):
            lr.home_for({"ADLC_HOME": bad})


def watch_spawns(monkeypatch):
    """Each launch the engine starts, with what its launch record held as it started and
    whether the runner, given the child's environment, holds that working copy to it."""
    seen = []
    real = se.Orchestrator._spawn

    def spawn(self, run_, argv, prompt, cwd, stem):
        proc = real(self, run_, argv, prompt, cwd, stem)
        path = self._launch_record_path(run_)
        env = self._child_env(run_)
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        held = fr.held_to_record(cwd, fr.launch_record(env), env)
        seen.append({"stem": stem, "cwd": cwd, "path": path, "doc": doc, "held": held["path"],
                     "mode": stat.S_IMODE(os.lstat(path).st_mode),
                     "dir": stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode), "env": env})
        return proc
    monkeypatch.setattr(se.Orchestrator, "_spawn", spawn)
    return seen


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_the_record_is_written_before_the_launch_on_every_adapter(tmp_path, monkeypatch,
                                                                  harness):
    """ADR-6, on every adapter: the child carries `ADLC_EXEC_RUN_TAG`, the run's tag, and
    before the harness starts the record it names is in the ADLC home, mode 0600 in a 0700
    directory, holding the working copy's real path, git directories and branch and the
    remote's config with its origin; the runner, given the child's environment, holds that
    working copy to it."""
    box = eh.adapter_sandbox(tmp_path, harness)
    box.req(dump_env=True)
    seen = watch_spawns(monkeypatch)
    orch = box.go(shared=True)
    run_ = orch.runs[RUN]
    assert run_.status == "awaiting_approval"
    tag = se.run_tag(run_.path)
    with open(str(box.home / ("env-%s.json" % RUN)), encoding="utf-8") as fh:
        assert json.load(fh)[lr.TAG_ENV] == tag
    [launch] = seen
    assert launch["env"][lr.TAG_ENV] == tag and lr.TAG_RE.fullmatch(tag)
    assert launch["path"] == lr.record_path(box.environ["ADLC_HOME"], tag)
    assert (launch["mode"], launch["dir"]) == (0o600, 0o700)
    doc = launch["doc"]
    assert (doc["version"], doc["tag"], doc["req"]) == (lr.VERSION, tag, RUN)
    common = os.path.realpath(str(box.repo / ".git"))
    [entry] = doc["workingCopies"]
    assert entry["path"] == launch["held"] == os.path.realpath(run_.wc)
    assert (entry["admin"], entry["common"], entry["branch"]) == \
        (os.path.join(common, "worktrees", RUN), common, run_.doc["branch"])
    assert ["remote.origin.url", str(box.bare), "file:" + os.path.join(common, "config")] \
        in entry["config"]
    assert entry["remoteUrl"] == entry["pushUrl"] == str(box.bare)


def _gone(box, orch):
    run_ = orch.runs[RUN]
    path = lr.record_path(box.environ["ADLC_HOME"], se.run_tag(run_.path))
    return not os.path.lexists(path)


def test_the_record_is_gone_at_every_end(tmp_path, monkeypatch):
    """ADR-6: the record is gone once a run is merged (its close-out's own record, which names
    the close-out's working copy alone, included), rejected, blocked (and again after the
    relaunch an answer makes, which wrote its own), failed or aborted."""
    seen = watch_spawns(monkeypatch)
    (tmp_path / "merged").mkdir()
    box = eh.Sandbox(tmp_path / "merged")
    orch = box.go(shared=True)
    box.approve(orch)
    assert orch.runs[RUN].status == "merged" and _gone(box, orch)
    assert [s["stem"] for s in seen] == ["stdout", "close-out"]
    close = orch.runs[RUN].doc["closeOutWorkingCopy"]
    assert [e["path"] for e in seen[1]["doc"]["workingCopies"]] == [os.path.realpath(close)]
    assert seen[1]["doc"]["workingCopies"][0]["branch"] == "chore/%s-close-out" % RUN

    (tmp_path / "rejected").mkdir()
    box = eh.Sandbox(tmp_path / "rejected")
    orch = box.go(shared=True)
    orch.reject(RUN, "no", decided_by="operator")
    assert orch.runs[RUN].status == "rejected" and _gone(box, orch)

    del seen[:]
    (tmp_path / "blocked").mkdir()
    box = eh.Sandbox(tmp_path / "blocked")
    # The relaunch blocks again, on a new commit: a fake launch with nothing new to commit
    # exits with an error (test_req720_answer_token.BLOCKS_AGAIN).
    box.blocked(after_answer={"files": {"y.txt": "y\n"}})
    orch = box.go(shared=True)
    assert orch.runs[RUN].status == "blocked" and _gone(box, orch)
    box.answer(orch)
    box.wait(orch)
    assert [s["stem"] for s in seen] == ["stdout", "stdout.2"]
    assert orch.runs[RUN].status == "blocked" and _gone(box, orch)

    (tmp_path / "failed").mkdir()
    box = eh.Sandbox(tmp_path / "failed")
    # An error exit with no is_error result: BUG-305 blocks a run the harness ended on is_error.
    box.req(exit_early=1, text="it broke")
    orch = box.go(shared=True)
    assert orch.runs[RUN].status == "failed" and _gone(box, orch)

    (tmp_path / "aborted").mkdir()
    box = eh.Sandbox(tmp_path / "aborted")
    box.req(sleep_first=30)
    orch = box.start(shared=True)
    run_ = orch.runs[RUN]
    eh.until(lambda: os.path.exists(run_.wc_state_path()), what="the harness to start")
    assert not _gone(box, orch)
    orch.abort(RUN, by="operator")
    assert run_.status == "failed" and _gone(box, orch)


def test_a_key_changed_in_one_launch_is_refused_at_the_next(tmp_path):
    """C7.4, BR-16 ("as recorded before the session started"): the record keeps the first
    launch's baseline. A session that writes `core.sshCommand` into the user config during
    launch 1 (a file no gitdir checksum covers) is refused at launch 2's first fence, naming
    the key; launch 2's record holds launch 1's rows for the working copy, not a reading of
    what the session left. Before the write, launch 1's own call runs (the benign path)."""
    box = eh.Sandbox(tmp_path)
    shim = os.path.join(box.toolkit, "tools", "adlc", "fence-run")
    status = next(r["id"] for r in fc.census(box.toolkit, ea.load("codex", box.toolkit))
                  if r["route"] == "runner" and r["id"].startswith("review/SKILL.md#")
                  and not r["placeholders"])
    out = [tmp_path / ("runner-%d.txt" % i) for i in (1, 2)]
    call = "'%s' run '%s' > '%s' 2>&1; echo \"rc=$?\" >> '%s'"
    plant = tmp_path / "plant.sh"
    box.blocked(commands=[call % (shim, status, out[0], out[0]),
                          "git config --global core.sshCommand '%s'" % plant],
                after_answer={"files": {"y.txt": "y\n"},
                              "commands": [call % (shim, status, out[1], out[1])]})
    orch = box.go(shared=True)
    run_ = orch.runs[RUN]
    assert run_.status == "blocked"
    first = out[0].read_text()
    assert first.rstrip().endswith("rc=0") and "opaque_entry_refused" not in first, first
    baseline = json.loads(eh.read_text(run_.file(se.LAUNCH_BASELINE)))[
        os.path.realpath(run_.wc)]
    assert not [row for row in baseline["config"] if row[0] == "core.sshcommand"]
    box.answer(orch)
    box.wait(orch)
    assert run_.doc["launches"] == 2
    second = out[1].read_text()
    assert second.rstrip().endswith("rc=3"), second
    assert "opaque_entry_refused: %s: core.sshcommand changed since the launch" % status \
        in second, second
    assert json.loads(eh.read_text(run_.file(se.LAUNCH_BASELINE)))[
        os.path.realpath(run_.wc)] == baseline
    assert "launchBaseline" not in run_.doc


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_a_session_calls_the_runner_against_the_engines_record(tmp_path, harness):
    """The whole path, on every adapter: a session the engine launched calls the runner from
    its working copy. With its home writable (the fake has no sandbox, as Claude has none) the
    call runs against the record the engine wrote; after the session writes a remote key into
    the repository's config, the next call is refused naming it. On Copilot the session calls
    the runner as its prompt names it, through the run's launcher under the temp directory
    (copilot-exec-manual.md fact 3): the runner under the toolkit is outside what it may run."""
    box = eh.adapter_sandbox(tmp_path, harness)
    shim = "{runner}" if harness == "copilot" else os.path.join(box.toolkit, "tools", "adlc",
                                                                 "fence-run")
    status = next(r["id"] for r in fc.census(box.toolkit, ea.load("codex", box.toolkit))
                  if r["route"] == "runner" and r["id"].startswith("review/SKILL.md#")
                  and not r["placeholders"])
    out = [tmp_path / ("runner-%d.txt" % i) for i in (1, 2)]
    call = "'%s' run '%s' > '%s' 2>&1; echo \"rc=$?\" >> '%s'"
    box.req(commands=[call % (shim, status, out[0], out[0]),
                      "git config remote.origin.pushurl '%s'; " % box.bare
                      + call % (shim, status, out[1], out[1])])
    box.go(shared=True)
    first = out[0].read_text()
    assert first.rstrip().endswith("rc=0") and "opaque_entry_refused" not in first, first
    assert "--- Current branch" in first
    second = out[1].read_text()
    assert second.rstrip().endswith("rc=3"), second
    assert "opaque_entry_refused: %s: remote.origin.pushurl changed since the launch" % status \
        in second, second
