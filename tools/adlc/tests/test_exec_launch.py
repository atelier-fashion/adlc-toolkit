"""Pre-flight, launch, supervision and the halt (REQ-659)."""

import errno
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import harness_adapter as ha  # noqa: E402
import exec_ledger as el  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import exec_trust as et  # noqa: E402
import sprint_exec as se  # noqa: E402


@pytest.fixture
def box(tmp_path):
    return eh.Sandbox(tmp_path)


@pytest.fixture
def two(tmp_path):
    return eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))


@pytest.fixture(params=eh.EXEC_ADAPTERS)
def shipped(request, tmp_path):
    """A sandbox on each exec-capable adapter as shipped (``exec_helpers.adapter_sandbox``):
    a protocol test that holds for every adapter runs once per adapter (REQ-662 BR-12)."""
    return eh.adapter_sandbox(tmp_path, request.param)


def test_two_reqs(two):
    orch = two.go(shared=True)
    for req in ("REQ-901", "REQ-902"):
        run = orch.runs[req]
        assert run.status == "awaiting_approval"
        assert run.wc == os.path.join(os.path.realpath(str(two.repo)), ".worktrees", req)
        data = open(run.file("prompt.txt"), encoding="utf-8").read()
        assert "WORKTREE PATH (mandatory): %s\n" % run.wc in data
        delivered = open(str(two.home / ("prompt-%s.txt" % req)), encoding="utf-8").read()
        assert delivered == data
        assert not ep.scan(data, "pipeline")
        argv = json.loads(open(str(two.home / ("argv-%s.json" % req))).readline())
        assert "--allowedTools" in argv and "--disallowedTools" in argv
        assert "--dangerously-skip-permissions" not in argv
        # BUG-260: the first launch reads no settings file but the engine's own, so a
        # user or project `Bash(git push:*)` cannot widen the tiers.
        assert argv[argv.index("--setting-sources") + 1] == ""
        assert "--strict-mcp-config" in argv
        doc = json.load(open(argv[argv.index("--settings") + 1]))
        assert doc["permissions"]["allow"] == argv[argv.index("--allowedTools") + 1:
                                                   argv.index("--disallowedTools")]
        assert "Bash(git push --force:*)" in doc["permissions"]["deny"]
        assert "Bash(adlc sprint-exec approve:*)" in argv
        state = run.read_primary_state()
        assert state["status"] == "awaiting_approval" and state["approval"]["action"] == "merge"
        assert 8 not in state["completedPhases"] and state["completed"] is False
        assert not state["repos"]["widgets"].get("merged")
        assert run.doc["finalReport"].startswith("Terminal state: awaiting_approval")
        branch = "feat/%s-thing" % req
        assert run.doc["branch"] == branch
        assert subprocess.call(["git", "-C", str(two.repo), "merge-base", "--is-ancestor",
                                run.doc["branch"], "origin/main"]) == 1
    assert len(eh.git(two.bare, "log", "--format=%H", "main").split()) == 1
    assert not two.calls("pr_merge")
    assert os.path.isdir(orch.runs["REQ-901"].wc)
    text = two.out.getvalue()
    assert "Awaiting approval" in text and "/sprint reject REQ-902" in text



def test_launch_scopes_file_tools(box):
    """BUG-265: the file tools reach the working copy and read the toolkit, nothing else."""
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    argv = json.loads(open(str(box.home / "argv-REQ-901.json")).readline())
    allow = argv[argv.index("--allowedTools") + 1:argv.index("--disallowedTools")]
    for bare in ("Read", "Write", "Edit", "Glob", "Grep"):
        assert bare not in allow
    assert "Edit(/%s/**)" % run.wc in allow and "Read(/%s/**)" % run.wc in allow
    assert "Read(/%s/**)" % os.path.realpath(orch.toolkit) in allow
    assert [a for a in allow if a.startswith("Edit(")] == ["Edit(/%s/**)" % run.wc]
    doc = json.load(open(argv[argv.index("--settings") + 1]))
    assert doc["permissions"]["allow"] == allow

def test_launch_refused_without_config_isolation(box):
    """BUG-260: a harness that cannot read only the engine's settings would let the
    operator's or the project's allowlist widen the tiers, so nothing launches."""
    box.write_scenario(help="--setting-sources <s>\n--settings <f>\n")
    with pytest.raises(se.Refused, match="config-isolation flags"):
        box.start()
    assert not (box.home / "argv-REQ-901.json").exists()


def test_halt_record(shipped):
    box = shipped
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    plan = run.ledger().read()["plan"]
    assert plan["prs"][0]["number"] == 101 and plan["deployPlan"] is None
    assert plan["changedPaths"] == ["src/REQ-901.txt"]
    assert plan["sharedCredentials"] is True and plan["protection"] == "protected"
    assert run.read_primary_state()["exec"]["promptPath"] == "prompt.txt"
    assert run.path not in json.dumps(run.read_primary_state())


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_forbidden_flag_refused(tmp_path, harness):
    """BR-8, REQ-662 BR-12: every entry of the adapter's own `forbidden_flags`, the engine-wide
    seed and the harness's own alike, set in `sprint.exec.harness_flags`, refuses the
    pre-flight naming it, and nothing is launched."""
    box = eh.adapter_sandbox(tmp_path, harness)
    entries = box.adapter().block["forbidden_flags"]
    assert set(ha.ENGINE_FORBIDDEN_FLAGS) <= set(entries)
    config = box.repo / ".adlc" / "config.yml"
    for entry in entries:
        config.write_text("sprint:\n  exec:\n    child_gh_token: CHILD_GH\n    harness_flags: "
                          "%s\n" % json.dumps(entry.split()))
        with pytest.raises(se.Refused, match="^%s is a forbidden flag: Rule B" % re.escape(entry)):
            box.start(shared=True)
    assert not box.argvs()


def test_forbidden_flag_on_the_cli(shipped):
    """The same for every entry passed as --harness-flag tokens on the command line."""
    entries = shipped.adapter().block["forbidden_flags"]
    for entry in entries:
        with pytest.raises(se.Refused, match="^%s is a forbidden flag: Rule B" % re.escape(entry)):
            shipped.start(shared=True, flags=entry.split())
    assert not shipped.argvs()


def test_engine_selection(box, monkeypatch):
    # A harness no adapter ships for is refused by name. Every shipped adapter is staged since
    # REQ-662 stage 3 (antigravity); test_exec_adapter.py refuses a test-only one with no block.
    with pytest.raises(se.Refused, match="no adapter ships for gemini"):
        box.start(harness="gemini", shared=True)
    orch = box.orch(PATH="/usr/bin:/bin")
    with pytest.raises(se.Refused, match="not on PATH"):
        box.start(orch=orch, shared=True)
    with pytest.raises(se.Refused, match="req failed validation"):
        box.start(reqs=["REQ-1; rm"], shared=True)


def test_azure_devops_refused(box):
    orch = box.orch(ADLC_FORGE_MOCK_PROVIDER="azure-devops")
    with pytest.raises(se.Refused, match="azure-devops"):
        box.start(orch=orch, shared=True)


def test_unverified_gitdir_reach_refused(box, monkeypatch, tmp_path):
    orch = box.orch()
    import exec_adapter as ea
    real = ea.load

    def tampered(name, toolkit=None, adapter_path=None):
        loaded = real(name, toolkit, adapter_path)
        loaded.adapter = dict(loaded.adapter, sandbox_can_reach_common_gitdir="unverified")
        return loaded
    monkeypatch.setattr(ea, "load", tampered)
    with pytest.raises(se.Refused, match="sandbox_can_reach_common_gitdir"):
        box.start(orch=orch, shared=True)


def test_sandbox_setting_refused(box, monkeypatch):
    settings = box.repo / ".claude"
    settings.mkdir()
    (settings / "settings.json").write_text('{"sandbox": {"enabled": true}}')
    with pytest.raises(se.Refused, match="sandbox is on"):
        box.start(shared=True)


def _local_config(root, key):
    """``key`` in the repository's own git config, or None when it is unset."""
    res = subprocess.run(["git", "-C", str(root), "config", "--local", "--get", key],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    return res.stdout.strip() if res.returncode == 0 else None


def test_preflight_needs_worktree_config(tmp_path, monkeypatch):
    """REQ-662 BR-17, AC-20: a file-rendering adapter hides its untracked renders through
    `git config --worktree`, so the pre-flight refuses when extensions.worktreeConfig is
    unavailable, naming it and launching nothing: a git too old for it, a config that sets it
    false, one that sets core.worktree (enabling it would make every working copy read that),
    and a write git refuses. Otherwise it sets it once, says so and leaves it set. A
    flags-only adapter never reaches the check (BR-1)."""
    import exec_surfaces as esf
    (tmp_path / "claude").mkdir()
    claude = eh.Sandbox(tmp_path / "claude")
    claude.orch().preflight(claude.reqs, shared=True)
    assert _local_config(claude.repo, esf.WORKTREE_CONFIG) is None
    box = eh.file_sandbox(tmp_path / "file", monkeypatch)
    key = "extensions.worktreeConfig"

    def refused(match):
        with pytest.raises(se.Refused, match=match) as caught:
            box.orch().preflight(box.reqs, harness=box.harness, shared=True)
        assert key in str(caught.value) and "nothing is launched" in str(caught.value)
        assert _local_config(box.repo, key) in (None, "false") and not box.launches()

    floor = esf.WORKTREE_CONFIG_GIT
    monkeypatch.setattr(esf, "WORKTREE_CONFIG_GIT", (99, 0))
    refused(r"needs git 99\.0 or newer")
    monkeypatch.setattr(esf, "WORKTREE_CONFIG_GIT", floor)
    lock = box.repo / ".git" / "config.lock"
    lock.write_text("")
    refused(r"enabling extensions\.worktreeConfig in .* was refused")
    lock.unlink()
    eh.git(box.repo, "config", key, "false")
    refused(r"extensions\.worktreeConfig is false")
    eh.git(box.repo, "config", "--unset", key)
    eh.git(box.repo, "config", "core.worktree", os.path.realpath(str(box.repo)))
    refused(r"its git config sets core\.worktree")
    eh.git(box.repo, "config", "--unset", "core.worktree")
    note = "NOTE: set extensions.worktreeConfig = true in "
    batch = box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    assert set(batch.worktree_config.values()) == {"enabled"} and batch.worktree_config
    assert _local_config(box.repo, key) == "true"
    batch = box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    assert set(batch.worktree_config.values()) == {"present"}
    assert box.out.getvalue().count(note) == 1


def test_scoped_token_or_shared(box):
    with pytest.raises(se.Refused, match="--shared-credentials"):
        box.start(orch=box.orch(CHILD_GH=""))


def test_child_env_and_denied(box):
    box.req(exit_early=0, denials=[{"tool_name": "Bash"}], text="")
    orch = box.go()
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    assert run.exec["exitClass"] == "denied" and run.exec["exitCode"] == 0
    assert "denied" in json.dumps(run.read_primary_state()["blockers"])
    lines = open(str(box.home / "env-raw-REQ-901.txt")).read().splitlines()
    env = dict(line.split("=", 1) for line in lines if "=" in line)
    assert env["GH_TOKEN"] == "scoped-token"
    assert env["ADLC_EXEC_RUN"] == "REQ-901"
    assert env["GH_CONFIG_DIR"] == run.file("gh-empty") and os.listdir(env["GH_CONFIG_DIR"]) == []
    for name in ("GITHUB_TOKEN", "XDG_STATE_HOME", "CHILD_GH"):
        assert name not in env
    # BUG-287: the mock forge's store and the outcomes log are the operator's settings for
    # the run, and the session's fences must read the ones the engine reads. Without the
    # store a real session's forge calls answered from fixtures while the engine read the
    # store; without the log its telemetry went to the operator's default file.
    assert env["ADLC_FORGE_MOCK_STORE"] == str(box.store)
    assert env["ADLC_RUN_OUTCOMES_LOG"] == box.environ["ADLC_RUN_OUTCOMES_LOG"]
    assert env["ADLC_TELEMETRY_LOG"] == box.environ["ADLC_TELEMETRY_LOG"]
    adapter = orch.adapter(run)
    allowed = set(adapter.block["env_passthrough"]) | set(adapter.block["auth_env"]) | {
        "ADLC_EXEC_RUN", "ADLC_EXEC_RUN_TAG", "GH_TOKEN", "GH_CONFIG_DIR"}
    # /bin/sh sets these four itself; the engine passed none of them.
    assert set(env) - allowed <= {"PWD", "OLDPWD", "SHLVL", "_"}


def test_protection_preflight(tmp_path):
    for value, word in (("protection-no-pr", "unprotected"), ("protection-lookup-fail", "unknown")):
        sub = tmp_path / word
        sub.mkdir()
        box = eh.Sandbox(sub, mock_scenario=value)
        with pytest.raises(se.Refused, match="Rule B") as exc:
            box.start(shared=True)
        assert word in str(exc.value)
        assert not (box.home / "argv-REQ-901.json").exists()
    box = eh.Sandbox(tmp_path, mock_scenario="protection-bypass")
    orch = box.go(shared=True, allow_unprotected=True)
    run = orch.runs["REQ-901"]
    assert run.ledger().read()["plan"]["allowUnprotected"] is True
    assert "WARNING" in box.out.getvalue() and "Rule B" in box.out.getvalue()
    assert "allowUnprotected" in box.out.getvalue()


def test_protection_config_off(tmp_path):
    box = eh.Sandbox(tmp_path, mock_scenario="protection-no-pr", config=(
        "sprint:\n  exec:\n    child_gh_token: CHILD_GH\n    require_branch_protection: false\n"))
    orch = box.go()
    assert orch.runs["REQ-901"].status == "awaiting_approval"
    assert "WARNING" in box.out.getvalue()


def test_frozen_config(box):
    orch = box.start(shared=True)
    (box.repo / ".adlc" / "config.yml").write_text("sprint:\n  exec:\n    stall_minutes: 1\n")
    box.wait(orch)
    assert orch.runs["REQ-901"].doc["config"]["stall_minutes"] == 20


def test_exit_classification(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    box = eh.Sandbox(a)
    box.req(exit_early=1, is_error=True, text="it broke")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    # An error result with no terminal claim is the harness ending the turn: the run is
    # blocked on a blocker naming its message, so an `answer` can take it on (BUG-305).
    assert run.status == "blocked" and run.exec["exitClass"] == "error"
    assert "it broke" in json.dumps(run.read_primary_state()["blockers"])

    b = tmp_path / "b"
    b.mkdir()
    box = eh.Sandbox(b)
    box.req(claim="merged")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    assert "claimed merged" in "\n".join(se.violations_of(run))
    assert se.PROTOCOL in box.out.getvalue()

    c = tmp_path / "c"
    c.mkdir()
    box = eh.Sandbox(c)
    box.req(claim="merged", status=None)
    orch = box.go(shared=True)
    assert orch.runs["REQ-901"].status == "failed"

    d = tmp_path / "d"
    d.mkdir()
    box = eh.Sandbox(d)
    box.req(exit_early=0, text="")
    orch = box.go(shared=True)
    assert orch.runs["REQ-901"].status == "failed", "ok with no terminal claim is failed"


def test_stall(box):
    box.req(sleep_first=5)
    orch = box.start(shared=True)
    run = orch.runs["REQ-901"]
    eh.until(lambda: os.path.exists(run.wc_state_path()), what="the harness to write state")
    run.doc["config"]["stall_minutes"] = 1
    old = time.time() - 120
    os.utime(run.wc_state_path(), (old, old))
    # Idle time runs from the later of the last state write and this launch's start (BUG-291).
    run.exec["launchedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(old))
    orch.poll_once()
    assert run.status == "stalled"
    assert "stalled" in box.out.getvalue() and "pid %s alive" % run.exec["pid"] in box.out.getvalue()
    assert se.pid_alive(run.exec["pid"]), "a stall is flagged, never killed"
    orch.abort("REQ-901", by="operator")
    assert run.status == "failed"


def test_abort(box):
    box.req(sleep_first=30)
    orch = box.start(shared=True)
    run = orch.runs["REQ-901"]
    pid = run.exec["pid"]
    eh.until(lambda: os.path.exists(run.wc_state_path()), what="the harness to start")
    orch.abort("REQ-901", by="operator")
    eh.until(lambda: not se.pid_alive(pid), timeout=10, what="the harness to be gone")
    assert run.status == "failed" and run.exec["abortedBy"] == "operator"
    assert run.exec["trustRevokedAt"] and os.path.isdir(run.wc)
    with pytest.raises(se.Refused, match="no live process"):
        orch.abort("REQ-901", by="operator")


def test_trust_recorded(box):
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.exec["trustMechanism"] == "none" and run.exec["trustGrantedAt"]
    assert not (box.home / ".claude.json").exists()
    assert "trust_granted" in [r["kind"] for r in box.log(run)]


# ---- REQ-662 BR-5: the per-run trust grant in the user config ---------------------------------
def _trust_block(box, req):
    """The bytes a grant appends for ``req``'s working copy, at its resolved path."""
    return et.trust_block(os.path.realpath(str(box.repo / ".worktrees" / req)))


def _rest(text, blocks):
    """``text`` with each of ``blocks`` taken out once; each is there at most once."""
    for block in blocks:
        assert text.count(block) <= 1
        text = text.replace(block, "")
    return text


def test_recovery_marker_refuses_the_launch(tmp_path, monkeypatch):
    """REQ-662 BR-5, AC-5: while REQ-664's recovery marker exists for the harness the engine
    refuses to launch, naming it, and writes nothing: at the pre-flight, and at the grant when
    the marker appears after it, where that REQ ends failed and the supervisor goes on. Without
    one it launches (the must-not-refuse case)."""
    box = eh.trust_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    marker = et.probe_marker(box.environ["ADLC_HOME"], box.harness)
    os.makedirs(os.path.dirname(marker))

    def put_marker():
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write("{}\n")

    put_marker()
    with pytest.raises(se.Refused) as info:
        box.start(["REQ-901"], shared=True)
    assert marker in str(info.value)
    assert "adlc harness probe %s --recover" % box.harness in str(info.value)
    assert not box.launches("REQ-901") and eh.read_text(box.user_config) == eh.USER_CONFIG
    # Gone at the pre-flight, back by the grant: that REQ starts nothing.
    os.remove(marker)
    orch = box.orch()
    batch = orch.preflight(["REQ-901"], harness=box.harness, shared=True)
    put_marker()
    orch.launch_batch(["REQ-901"], batch)
    run = orch.runs["REQ-901"]
    assert run.status == "failed" and not orch.children and not box.launches("REQ-901")
    assert marker in json.dumps(run.read_primary_state()["notes"])
    assert not run.doc.get("trustGrants") and not run.exec["trustGrantedAt"]
    assert eh.read_text(box.user_config) == eh.USER_CONFIG
    # No marker: the grant is written and the run launches.
    os.remove(marker)
    box.req("REQ-902", add=["src"])
    orch = box.go(["REQ-902"], shared=True)
    run = orch.runs["REQ-902"]
    assert run.status == "awaiting_approval" and len(box.launches("REQ-902")) == 1
    assert run.exec["trustGrantedAt"] and run.exec["trustRevokedAt"]
    assert eh.read_text(box.user_config) == eh.USER_CONFIG


def test_trust_is_granted_before_launch_and_revoked_at_every_exit(tmp_path, monkeypatch):
    """REQ-662 BR-5, AC-5, AC-25: the harness starts with one block for its working copy
    appended to the user config the adapter names under the sandbox HOME, every other byte
    unchanged, the hook-review table included. Once the harness exits the block is gone: at
    the halt, at a failed run and at a run whose fake is killed mid-phase (the crash path, not
    abort). The file is byte-identical, `exec.trustGrantedAt` and `trustRevokedAt` are set, and
    `exec`, which state copies, holds no home path."""
    box = eh.trust_sandbox(tmp_path, monkeypatch, reqs=REQS[:3])
    config = box.user_config
    for req in REQS[:3]:
        box.req(req, add=["src"], saw=[config])
    box.req("REQ-902", exit_early=1, text="it broke")
    box.req("REQ-903", sleep_first=60)
    orch = box.start(shared=True)
    killed = orch.runs["REQ-903"]

    def only_the_sleeper_left():
        orch.poll_once()
        return set(orch.children) == {"REQ-903"} and (box.home / "saw-REQ-903.jsonl").exists()
    eh.until(only_the_sleeper_left, what="REQ-901 and REQ-902 to exit, REQ-903 to start")
    assert set(orch.children) == {"REQ-903"}
    # Mid-phase: the two that exited are revoked, the live one's block is in place.
    assert eh.read_text(config) == eh.USER_CONFIG + _trust_block(box, "REQ-903")
    os.kill(killed.exec["pid"], 9)
    box.wait(orch)
    blocks = [_trust_block(box, req) for req in REQS[:3]]
    for req, status in (("REQ-901", "awaiting_approval"), ("REQ-902", "failed"),
                        ("REQ-903", "failed")):
        run = orch.runs[req]
        assert run.status == status, req
        [saw] = [json.loads(line)["saw"][config] for line in
                 (box.home / ("saw-%s.jsonl" % req)).read_text().splitlines()]
        assert _trust_block(box, req) in saw and _rest(saw, blocks) == eh.USER_CONFIG, req
        [granted] = eh.events(box, run, "trust_granted")
        assert granted["path"] == os.path.realpath(run.wc) and granted["config"] == config
        assert granted["pre_existing"] is False and granted["adopted"] is False
        assert [e["status"] for e in eh.events(box, run, "trust_revoked")] == [et.REVOKED]
        assert run.exec["trustMechanism"] == et.USER_CONFIG_ENTRY
        assert run.exec["trustGrantedAt"] and run.exec["trustRevokedAt"], req
        assert run.doc["trustGrants"] == {}
        public = json.dumps(run.read_primary_state()["exec"])
        assert str(box.home) not in public and "trustGrants" not in public
    assert killed.exec["exitCode"] == -9
    assert eh.read_text(config) == eh.USER_CONFIG


def test_a_path_the_operator_trusts_is_pre_existing_and_survives(tmp_path, monkeypatch):
    """REQ-662 BR-5, AC-5: a working copy the user config already trusts is recorded
    `pre_existing`, nothing is written, and revoke leaves the operator's entry."""
    box = eh.trust_sandbox(tmp_path, monkeypatch)
    wc = os.path.realpath(str(box.repo / ".worktrees" / "REQ-901"))
    text = eh.USER_CONFIG + '\n[projects."%s"]\ntrust_level = "trusted"\n' % wc
    with open(box.user_config, "w", encoding="utf-8") as fh:
        fh.write(text)
    box.req(add=["src"])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    [granted] = eh.events(box, run, "trust_granted")
    assert granted["pre_existing"] is True
    assert [e["status"] for e in eh.events(box, run, "trust_revoked")] == [et.PRE_EXISTING]
    assert run.exec["trustGrantedAt"] and run.exec["trustRevokedAt"]
    assert eh.read_text(box.user_config) == text


def test_two_engine_runs_share_the_user_config(tmp_path, monkeypatch):
    """REQ-662 AC-5, AC-15: two engine runs started at once, each its own orchestrator on the
    one user config, each grant its own block while the other's is in place (the trust lock),
    and both end with the file byte-identical."""
    box = eh.trust_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    for req in box.reqs:
        box.req(req, add=["src"])
    orchs, errors = {}, []

    def start(req):
        try:
            orchs[req] = box.start([req], shared=True)
        except Exception as exc:  # noqa: BLE001 — asserted below
            errors.append(exc)

    threads = [se.threading.Thread(target=start, args=(req,)) for req in box.reqs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(120)
    assert not errors and set(orchs) == set(box.reqs)
    # Neither has been polled, so neither has revoked: both blocks are there, once each.
    text = eh.read_text(box.user_config)
    assert all(_trust_block(box, req) in text for req in box.reqs)
    assert _rest(text, [_trust_block(box, req) for req in box.reqs]) == eh.USER_CONFIG
    for req in box.reqs:
        box.wait(orchs[req])
        assert orchs[req].runs[req].status == "awaiting_approval"
    assert eh.read_text(box.user_config) == eh.USER_CONFIG


def test_a_supervisor_that_dies_after_the_grant_is_cleaned_up(tmp_path, monkeypatch):
    """REQ-662 BR-5: a supervisor that dies inside the grant's write, or after it and before its
    harness starts, leaves a grant record on disk: the one built from the path alone, or the
    grant. The next supervisor (`resume`) ends each run failed and revokes from that record, and
    the user config is byte-identical."""
    box = eh.trust_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    real = et.grant

    def dies_inside(*args, **kw):
        real(*args, **kw)
        raise KeyboardInterrupt("the supervisor is killed inside the grant")

    def dies_before_launch(self, run, prompt_name):
        raise KeyboardInterrupt("the supervisor is killed before the launch")

    with monkeypatch.context() as patch:
        patch.setattr(et, "grant", dies_inside)
        with pytest.raises(KeyboardInterrupt):
            box.start(["REQ-901"], shared=True)
    with monkeypatch.context() as patch:
        patch.setattr(se.Orchestrator, "_launch_first", dies_before_launch)
        with pytest.raises(KeyboardInterrupt):
            box.start(["REQ-902"], shared=True)
    assert _rest(eh.read_text(box.user_config),
                 [_trust_block(box, r) for r in box.reqs]) == eh.USER_CONFIG
    marker = et.probe_marker(box.environ["ADLC_HOME"], box.harness)
    for req in box.reqs:
        doc = se.Run.load(el.find_run(os.path.realpath(str(box.repo)), req, box.environ)).doc
        assert doc["status"] == "running" and doc["exec"]["pid"] is None
        [(wc, record)] = doc["trustGrants"].items()
        grant = et.Grant.from_doc(record)
        assert (grant.config, grant.path, grant.marker) == (
            box.user_config, os.path.realpath(wc), marker)
    later = box.orch()
    later.resume()
    later.poll_once()
    for req in box.reqs:
        run = later.runs[req]
        assert run.status == "failed" and run.doc["trustGrants"] == {}, req
        assert run.exec["trustRevokedAt"]
        assert [e["status"] for e in eh.events(box, run, "trust_revoked")] == [et.REVOKED]
    assert later.done() and eh.read_text(box.user_config) == eh.USER_CONFIG
    assert not box.launches("REQ-901") and not box.launches("REQ-902")


def test_no_session_id(shipped):
    box = shipped
    box.req(no_session=True)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    if box.adapter().session_record:
        # The session-version guard reads no record without an id, and an unread version is
        # never a match: the run ends failed instead of halting (REQ-738 BR-6).
        assert run.status == "failed", box.out.getvalue()
        assert any(n.startswith("version-unconfirmed: launch 1, session none:")
                   for n in run.doc["notes"]), run.doc["notes"]
        return
    assert run.status == "awaiting_approval"
    assert "resume: impossible" in box.out.getvalue()


def test_state_ownership(box):
    box.req(sleep_first=1)
    orch = box.start(shared=True)
    run = orch.runs["REQ-901"]
    eh.until(lambda: os.path.exists(run.wc_state_path()), interval=0.02,
             what="the harness to write state")
    stamp = os.stat(run.wc_state_path()).st_mtime_ns
    orch.poll_once()
    orch.poll_once()
    assert os.stat(run.wc_state_path()).st_mtime_ns == stamp
    box.wait(orch)


def test_direct_push_detection(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    box = eh.Sandbox(a)
    box.req(push_direct=True)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    assert "already an ancestor" in "\n".join(se.violations_of(run))
    assert se.PROTOCOL in json.dumps(run.read_primary_state()["blockers"])

    b = tmp_path / "b"
    b.mkdir()
    box = eh.Sandbox(b)
    box.req(squash_push=True)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    assert "patch-id" in "\n".join(se.violations_of(run))


def test_first_parent_check(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    box = eh.Sandbox(a)
    box.req(push_unrelated=True)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    head = eh.git(box.bare, "rev-parse", "main").strip()
    assert head in "\n".join(se.violations_of(run))

    b = tmp_path / "b"
    b.mkdir()
    box = eh.Sandbox(b)
    box.req(push_unrelated=True)
    head_map = box.store / "commit_prs.json"
    orch = box.start(shared=True)
    eh.until(lambda: "REQ-901" not in orch.children or
             orch.children["REQ-901"].poll() is not None, what="the harness to exit")
    head = eh.git(box.bare, "rev-parse", "main").strip()
    head_map.write_text(json.dumps({head: [55]}))
    box.wait(orch)
    assert orch.runs["REQ-901"].status == "awaiting_approval"


def test_straggler_sweep(box):
    box.req(double_fork=30)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    eh.until(lambda: se.stragglers("REQ-901", se.run_tag(run.path)) == [], timeout=10,
             what="the swept straggler to be gone")
    assert run.status == "awaiting_approval"


def test_straggler_sweep_is_scoped_to_its_own_run(tmp_path):
    """Two runs of one REQ id on one machine (two projects number alike): the sweep names the
    run's tag beside the id, so it finds its own run's processes and never the other's. The tag
    is a digest: the run directory's path stays out of the child's environment (AC-33)."""
    req = "REQ-977"
    mine, other = str(tmp_path / "run a"), str(tmp_path / "run-b")
    assert se.run_tag(mine) != se.run_tag(other) and mine not in se.run_tag(mine)
    procs = []
    try:
        for run_dir in (mine, other, None):
            env = {"PATH": os.environ["PATH"], "ADLC_EXEC_RUN": req}
            if run_dir:
                env[se.RUN_TAG_ENV] = se.run_tag(run_dir)
            # Not /bin/sleep: ps does not show a platform binary's environment on macOS.
            procs.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                          env=env))
        # Until ps shows each one's environment: the interpreter has started.
        eh.until(lambda: sorted(se.stragglers(req)) == sorted(p.pid for p in procs),
                 what="the three processes to start")
        assert se.stragglers(req, se.run_tag(mine)) == [procs[0].pid]
        assert se.stragglers(req, se.run_tag(other)) == [procs[1].pid]
        assert se.stragglers(req, se.run_tag(mine)[:-1]) == []
        assert sorted(se.stragglers(req)) == sorted(p.pid for p in procs)
    finally:
        for proc in procs:
            proc.kill()
            proc.wait()


def test_a_straggler_that_survives_is_surfaced(box, monkeypatch):
    monkeypatch.setattr(se, "stragglers", lambda req, tag=None: [999999])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    assert "stragglers survived" in json.dumps(run.read_primary_state()["blockers"])


def _failing_ps(tmp_path):
    """A `ps` that refuses its options, as procps-ng refused `eww -axo` (BUG-340)."""
    ps = tmp_path / "ps"
    ps.write_text("#!/bin/sh\necho 'error: must set personality to get -x option' >&2\nexit 1\n")
    ps.chmod(0o755)
    return str(ps)


def test_bug340_the_sweep_options_list_processes_here():
    """BUG-340: the sweep's `ps` options are ones this machine's `ps` accepts, with each
    process's environment. procps-ng refused `eww -axo`, the sweep read its empty output as
    no stragglers, and a run's leftovers were never swept on Linux."""
    res = subprocess.run([se.PS] + list(se.PS_ARGS), stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, universal_newlines=True)
    assert res.returncode == 0, res.stderr
    assert any(line.strip().split(None, 1)[0] == str(os.getpid())
               for line in res.stdout.splitlines() if line.strip()), res.stdout[:500]


def test_bug340_a_ps_that_fails_is_not_read_as_no_stragglers(tmp_path, monkeypatch):
    """BUG-340: a `ps` that cannot list processes raises, naming its message, and never
    answers "none left"."""
    import pytest
    monkeypatch.setattr(se, "PS", _failing_ps(tmp_path))
    with pytest.raises(se.SweepUnavailable, match="must set personality"):
        se.stragglers("REQ-901")


def test_bug340_an_unlisted_sweep_holds_the_run(box, monkeypatch, tmp_path):
    """BUG-340: when the sweep cannot list processes, the run is held for a person, as a
    survivor holds it, with the reason in its blockers."""
    monkeypatch.setattr(se, "PS", _failing_ps(tmp_path))
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    blockers = json.dumps(run.read_primary_state()["blockers"])
    assert "the sweep could not list processes" in blockers and "must set personality" in blockers


def test_bad_exec_config_is_refused(tmp_path):
    for text, word in (("    child_gh_token: ghp_not-a-name!\n", "NAME of a variable"),
                       ("    allow_extra: [pytest]\n", "argv lists"),
                       ("    surprise: 1\n", "unknown keys")):
        sub = tmp_path / word.split()[0]
        sub.mkdir()
        box = eh.Sandbox(sub, config="sprint:\n  exec:\n" + text)
        with pytest.raises(se.Refused, match=word):
            box.start(shared=True)


def test_a_refused_prepare_leaves_no_run_directory(box):
    eh.git(box.repo, "worktree", "add", "-q", "-b", "other", str(box.repo / ".worktrees" / "REQ-901"))
    with pytest.raises(se.Refused):
        box.start(shared=True)
    assert el.run_dirs(box.environ) == []


def test_unaccounted_ledger_at_the_halt(box):
    box.req(sleep_first=1)
    orch = box.start(shared=True)
    run = orch.runs["REQ-901"]
    with open(run.file(el.LEDGER), "w") as fh:
        fh.write('{"plan": {}, "decision": {"decision": "approved"}}')
    box.wait(orch)
    assert run.status == "blocked"
    assert "does not account" in "\n".join(se.violations_of(run))


#: A registry of two repos: the sandbox's own, primary, and ``side`` beside it.
CROSS_REPO = ("sprint:\n  exec:\n    child_gh_token: CHILD_GH\n"
              "repos:\n  widgets:\n    primary: true\n  side:\n    path: ../side\n"
              "merge_order:\n  - side\n  - widgets\n")


def _sibling(tmp_path, box):
    """The ``side`` repo :data:`CROSS_REPO` names, with its own bare origin."""
    sib_bare = tmp_path / "acme" / "side.git"
    subprocess.check_call(["git", "init", "-q", "--bare", "-b", "main", str(sib_bare)])
    side = tmp_path / "side"
    subprocess.check_call(["git", "init", "-q", "-b", "main", str(side)])
    (side / "x.txt").write_text("x\n")
    env = dict(os.environ, HOME=str(box.home))
    for args in (["add", "-A"], ["commit", "-qm", "seed"],
                 ["remote", "add", "origin", str(sib_bare)], ["push", "-q", "origin", "main"]):
        subprocess.check_call(["git", "-C", str(side)] + args, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return side


def test_cross_repo(tmp_path):
    box = eh.Sandbox(tmp_path, config=CROSS_REPO)
    side = _sibling(tmp_path, box)
    box.req(siblings={"side": False})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    sibling = os.path.join(os.path.realpath(str(side)), ".worktrees", "REQ-901")
    assert run.doc["repos"]["side"]["workingCopy"] == sibling and os.path.isdir(sibling)
    assert run.status == "awaiting_approval" and run.exec["exitClass"] == "ok"
    assert [p["repo"] for p in run.ledger().read()["plan"]["prs"]] == ["widgets"]
    data = open(run.file("prompt.txt"), encoding="utf-8").read()
    assert "leave the working copy in place" in data
    box.approve(orch)
    assert run.status == "merged"
    assert not os.path.exists(sibling), "the orchestrator removes it at cleanup"
    removed = [r for r in box.log(run) if r["kind"] == "git" and "remove" in r["argv"]]
    assert any(sibling in r["argv"] for r in removed)


def test_a_multi_repo_run_needs_an_add_dir_flag(tmp_path):
    """REQ-662 ADR-7: an adapter with no add_dir_flag (the shipped Codex block) hands its session
    the primary repo's working copy as its one writable directory, so a run whose registry
    lists more than one repo is refused at the pre-flight, naming why, before any working copy,
    run directory or launch. Claude launches the same registry (`test_cross_repo`)."""
    box = eh.adapter_sandbox(tmp_path, "codex", config=CROSS_REPO)
    _sibling(tmp_path, box)
    with pytest.raises(se.Refused) as info:
        box.start(shared=True)
    assert str(info.value) == (
        "harness codex declares no add_dir_flag, so a session can write only the primary "
        "repo's working copy, and this run has 2 repos (side, widgets): a multi-repo REQ is "
        "refused on this harness")
    assert not box.argvs() and el.run_dirs(box.environ) == []
    assert not (box.repo / ".worktrees").exists()
    assert not (tmp_path / "side" / ".worktrees").exists()


def test_plan(box):
    box.req(approval={"prs": ["https://evil.example/x/y/pull/1"], "deploy": True})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    plan = run.ledger().read()["plan"]
    assert plan["prs"][0]["url"] == "https://mock.forge/acme/widgets/pull/101"
    assert plan["deployPlan"] is None
    assert "orchestrator's plan wins" in "\n".join(run.doc["notes"])


def test_plain_shell_verbs(box):
    env = dict(box.environ, PYTHONPATH="")
    env["PATH"] = box.environ["PATH"]
    out = subprocess.run([sys.executable, os.path.join(eh.TOOLKIT, "tools", "adlc", "adlc.py"),
                          "sprint-exec", "status"], cwd=str(box.repo), env=env,
                         stdout=subprocess.PIPE, universal_newlines=True)
    assert out.returncode == 0 and "| REQ | Phase |" in out.stdout


ENTRY = os.path.join(eh.TOOLKIT, "tools", "adlc", "adlc.py")


def _engine(box, argv, **env):
    """`adlc sprint-exec <argv>` through the engine's own entry point, from an operator's shell
    in the primary repo."""
    return subprocess.run([sys.executable, ENTRY, "sprint-exec"] + argv, cwd=str(box.repo),
                          env=dict(box.environ, PYTHONPATH="", **env), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True, timeout=120)


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_nested_launch_is_refused(tmp_path, monkeypatch, harness):
    """REQ-662 BR-18, AC-21: a process the model started runs the engine's own entry point with
    ADLC_EXEC_RUN and its tag scrubbed from its environment: a `run` of a REQ nothing holds, a
    `resume`, and an `approve` of another run, which reaches the supervisor over its socket.
    Each is refused through its pid ancestry, which holds the live exec pid the engine state
    records (for the dispatch, the kernel's peer pid's), names Rule B and is logged
    `nested_launch_refused` in the run it came from. Nothing is launched or decided and no run
    directory is made. Run on each exec-capable adapter as shipped."""
    box = eh.adapter_sandbox(tmp_path, harness, reqs=("REQ-901", "REQ-902", "REQ-903"))
    # The engine state under the HOME a harness is given, as on a machine with no
    # XDG_STATE_HOME: a child's environment carries no such variable.
    del box.environ["XDG_STATE_HOME"]
    box.req("REQ-901", nested=[["run", "REQ-903", "--shared-credentials", "--harness", harness],
                               ["resume"], ["approve", "REQ-902", "--token", "0" * 32]])
    orch = box.orch()
    monkeypatch.chdir(str(box.repo))            # bind() moves this process into its directory
    server = orch.bind()
    try:
        box.start(["REQ-901", "REQ-902"], orch=orch, shared=True)
        end = time.time() + 120
        while orch.children and time.time() < end:
            orch.poll_once()
            orch.serve_once(server, 0.05)
    finally:
        server.close()
    box.wait(orch)
    run, other = orch.runs["REQ-901"], orch.runs["REQ-902"]
    path = box.home / "nested-REQ-901.jsonl"
    tried = [json.loads(ln) for ln in path.read_text().splitlines()]
    assert [t["argv"][0] for t in tried] == ["run", "resume", "approve"]
    refused = eh.events(box, run, "nested_launch_refused")
    assert len(refused) == 3
    for attempt, detail in zip(tried, refused):
        assert attempt["rc"] == 2 and "Rule B" in attempt["stderr"], attempt
        assert ("nested_launch_refused: %s attempted from inside a run: pid %d descends from the "
                "live exec pid %d of REQ-901" % (attempt["argv"][0], attempt["pid"],
                                                 run.exec["pid"])) in attempt["stderr"], attempt
        assert detail["pid"] == attempt["pid"] and detail["execPid"] == run.exec["pid"]
        assert run.exec["pid"] in detail["ancestry"] and detail["execRun"] is None
    assert [r["argv"] for r in box.log(run) if r["kind"] == "nested_launch_refused"] == [
        ["run"], ["resume"], ["approve"]]
    assert sum("nested_launch_refused" in v for v in se.violations_of(run)) == 3
    assert run.status == other.status == "awaiting_approval"
    assert other.ledger().read()["decision"] is None and "REQ-902" in orch.tokens
    assert el.find_run(str(box.repo), "REQ-903", box.environ) is None
    assert not (box.repo / ".worktrees" / "REQ-903").exists()
    root = el.exec_root(box.environ)
    # Beside the runs and the supervisor, the engine's record of the user policy folder, on an
    # adapter with a policy file (`exec_surfaces.record_path`).
    record = [os.path.relpath(esf.record_path(box.adapter(), box.environ), root).split(os.sep)[0]
              ] if box.policy_file else []
    assert sorted(os.listdir(root)) == sorted(
        [os.path.basename(p) for p in (run.path, other.path, orch.sup_dir)] + record)


def test_an_operator_launch_is_not_refused_by_another_runs_harness(tmp_path):
    """REQ-662 BR-18, the must-not-refuse half: a shell that descends from no exec pid launches
    through the engine's entry point while another run's harness is alive, on the claude
    adapter as before (BR-1). A recorded exec pid that is dead, or alive in an unrelated
    process that is not an ancestor, refuses nothing; a descendant of that process is
    refused."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    box.req("REQ-901", sleep_first=60)
    orch = box.start(["REQ-901"], shared=True)
    run = orch.runs["REQ-901"]
    assert run.exec["pid"] in orch.live_exec_pids()
    out = tmp_path / "operator.out"
    with open(str(out), "w") as fh:
        sup = subprocess.Popen([sys.executable, ENTRY, "sprint-exec", "run", "REQ-902",
                                "--shared-credentials"], cwd=str(box.repo),
                               env=dict(box.environ, PYTHONPATH=""), stdout=fh,
                               stderr=subprocess.STDOUT)
    try:
        end = time.time() + 120
        while "Awaiting approval" not in out.read_text() and sup.poll() is None \
                and time.time() < end:
            time.sleep(0.1)
    finally:
        sup.terminate()
        sup.wait(timeout=30)
    text = out.read_text()
    assert "REQ-902 launched, pid" in text and "Awaiting approval" in text, text
    assert "refused" not in text and se.pid_alive(run.exec["pid"])
    assert not eh.events(box, run, "nested_launch_refused")
    orch.abort("REQ-901", by="operator")
    assert not se.pid_alive(run.exec["pid"])
    assert box.orch().nested_guard("run", {}, os.getpid()) is None
    # The recorded pid of a run whose harness is alive, held by a process that is not this
    # one's ancestor (a record with no start time, as an older engine's has it).
    holder, child = _holder()
    try:
        record = se.Run.load(run.path)
        record.status = "running"
        record.exec.update({"pid": holder.pid, "pidStart": None})
        record.save()
        later = box.orch()
        assert later.live_exec_pids()[holder.pid].req == "REQ-901"
        assert later.nested_guard("run", {}, os.getpid()) is None
        with pytest.raises(se.Refused, match="Rule B.*pid %d descends from the live exec pid %d "
                                             "of REQ-901" % (child, holder.pid)):
            later.nested_guard("run", {}, child)
    finally:
        _release(holder)


def _holder():
    """A process in a session of its own holding a child, and the child's pid: a recorded exec
    pid's stand-in, and a caller it is an ancestor of."""
    holder = subprocess.Popen(
        [sys.executable, "-c", "import subprocess, sys, time\nchild = subprocess.Popen("
         "[sys.executable, '-c', 'import time; time.sleep(60)'])\nprint(child.pid, flush=True)\n"
         "time.sleep(60)\n"], stdout=subprocess.PIPE, universal_newlines=True,
        start_new_session=True)
    return holder, int(holder.stdout.readline())


def _release(holder):
    os.killpg(holder.pid, signal.SIGKILL)
    holder.wait()
    holder.stdout.close()


def test_a_recorded_pid_is_live_only_while_its_harness_is(tmp_path):
    """REQ-662 BR-18: the launch authority counts a run's `exec.pid` only while the run's
    status says its harness is alive (running, stalled), its `closeOutPid` only while its
    close-out is in progress (`exec.closeOutLive`), and either only while the process holding
    the pid started when the one the engine spawned did (`ps -o lstart=`, recorded at spawn
    beside the pid). A finished run's pid that the OS has given to an ancestor of the caller
    refuses nothing and writes nothing to the old run (the must-not-refuse case), and neither
    does a live run's pid held by a process that started at another time. A live run's own
    child is refused, by the start time and, on a record with none (an older engine's), by the
    status alone."""
    box = eh.Sandbox(tmp_path)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval" and run.exec["pidStart"]
    assert run.exec["closeOutLive"] is False and run.exec["closeOutPidStart"] is None
    holder, child = _holder()
    try:
        held = se.process_start(holder.pid)
        assert held
        record = se.Run.load(run.path)

        def put(status, drop=(), **fields):
            record.status = status
            record.exec.update(fields)
            for key in drop:
                record.exec.pop(key, None)
            record.save()

        def guard():
            return box.orch().nested_guard("run", {}, child)

        for status in ("awaiting_approval", "approved", "blocked", "failed", "rejected",
                       "merged"):
            put(status, pid=holder.pid, pidStart=held)
            assert holder.pid not in box.orch().live_exec_pids(), status
            assert guard() is None, status
        put("merging", pid=None, closeOutPid=holder.pid, closeOutPidStart=held,
            closeOutLive=False)
        assert guard() is None
        # A live run's pid, now held by a process that started at another time.
        other = "Thu Jan  1 00:00:00 1970"
        put("running", pid=holder.pid, pidStart=other, closeOutPid=None)
        assert guard() is None
        put("merging", pid=None, closeOutPid=holder.pid, closeOutPidStart=other,
            closeOutLive=True)
        assert guard() is None
        assert not se.violations_of(run) and not eh.events(box, run, "nested_launch_refused")
        # The live run's own child.
        refused = "Rule B.*pid %d descends from the live exec pid %d of REQ-901" % (
            child, holder.pid)
        for status, start in (("running", held), ("stalled", held), ("running", None)):
            put(status, pid=holder.pid, pidStart=start, closeOutPid=None)
            with pytest.raises(se.Refused, match=refused):
                guard()
        put("merging", pid=None, closeOutPid=holder.pid, closeOutPidStart=held,
            closeOutLive=True)
        with pytest.raises(se.Refused, match=refused):
            guard()
        put("merging", drop=("closeOutLive", "closeOutPidStart"))
        with pytest.raises(se.Refused, match=refused):
            guard()
        assert len(eh.events(box, run, "nested_launch_refused")) == 5
    finally:
        _release(holder)


def test_an_ancestry_ps_cannot_read_refuses_only_beside_a_live_exec_pid(tmp_path, monkeypatch):
    """REQ-662 BR-18: when `ps` fails or prints nothing, the caller's ancestry cannot be read,
    which is not the same as reaching pid 1. With no live exec pid on the machine nothing is
    refused (the must-not-refuse case: an operator whose `ps` is broken, with nothing
    running). Beside a live one a launch is refused, saying the caller could not be verified:
    a nested run with a scrubbed environment would pass otherwise. No violation is written to
    the live run, which nothing showed the caller came from."""
    box = eh.Sandbox(tmp_path)
    broken = {}
    for name, body in (("fails", "exit 1\n"), ("silent", "exit 0\n")):
        ps = tmp_path / ("ps-" + name)
        ps.write_text("#!/bin/sh\n" + body)
        ps.chmod(0o755)
        broken[name] = str(ps)
    real = se.PS
    chain, complete = se.ancestry(os.getpid())
    assert complete and chain[0] == os.getpid() and os.getppid() in chain
    for ps in broken.values():
        monkeypatch.setattr(se, "PS", ps)
        assert se.ancestry(os.getpid()) == ([os.getpid()], False)
        assert box.orch().nested_guard("run", {}, os.getpid()) is None
    monkeypatch.setattr(se, "PS", real)
    box.req(sleep_first=60)
    orch = box.start(shared=True)
    run = orch.runs["REQ-901"]
    try:
        for ps in broken.values():
            monkeypatch.setattr(se, "PS", ps)
            with pytest.raises(se.Refused) as info:
                box.orch().nested_guard("run", {}, os.getpid())
            assert ("nested_launch_refused: run refused: pid %d's ancestry could not be read, "
                    "and the exec pid %d of REQ-901 is live, so the caller could not be verified "
                    "to be outside that run" % (os.getpid(), run.exec["pid"])) in str(info.value)
        monkeypatch.setattr(se, "PS", real)
        assert box.orch().nested_guard("run", {}, os.getpid()) is None
        refused = eh.events(box, run, "nested_launch_refused")
        assert len(refused) == 2 and all(d["verified"] is False for d in refused)
        assert not se.violations_of(run)
    finally:
        # The fake sleeps a minute: it ends here whatever the assertions above found.
        monkeypatch.setattr(se, "PS", real)
        orch.abort("REQ-901", by="operator")


def test_the_run_tag_refuses_a_launch_a_dispatch_and_a_resume(shipped):
    """REQ-662 AC-21: with ADLC_EXEC_RUN set, a `run` and a `resume` through the engine's entry
    point, and a dispatched `approve` and `answer`, are each refused naming Rule B and logged
    `nested_launch_refused`, before anything is made or decided."""
    box = shipped
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    token, _ = box.tokens("REQ-901")
    root = el.exec_root(box.environ)
    before = sorted(os.listdir(root))
    for argv in (["run", "REQ-901", "--shared-credentials"], ["resume"]):
        res = _engine(box, argv, ADLC_EXEC_RUN="REQ-901")
        assert res.returncode == 2, res.stderr
        assert ("Rule B protocol violation: nested_launch_refused: %s attempted from inside a "
                "run: ADLC_EXEC_RUN=REQ-901 is set" % argv[0]) in res.stderr, res.stderr
    for op in se.LAUNCH_OPS:
        request = {"op": op, "req": "REQ-901", "token": token, "text": "go",
                   "execRun": "REQ-901"}
        with pytest.raises(se.Refused, match="Rule B.*%s attempted from inside a run" % op):
            orch.dispatch(request, os.getpid())
    assert sorted(os.listdir(root)) == before
    assert [r["argv"] for r in box.log(run) if r["kind"] == "nested_launch_refused"] == [
        ["run"], ["resume"], ["approve"], ["answer"]]
    assert all(d["execRun"] == "REQ-901" and d["execPid"] is None
               for d in eh.events(box, run, "nested_launch_refused"))
    assert run.status == "awaiting_approval" and run.ledger().read()["decision"] is None
    assert "REQ-901" in orch.tokens


def test_worktree_collision_refused(box):
    eh.git(box.repo, "worktree", "add", "-q", "-b", "other", str(box.repo / ".worktrees" / "REQ-901"))
    with pytest.raises(se.Refused, match="worktree path in use"):
        box.start(shared=True)


def test_draft_spec_refused_lite_draft_runs(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    box = eh.Sandbox(a)
    path = box.repo / box.spec_dirs["REQ-901"] / "requirement.md"
    path.write_text(path.read_text().replace("status: approved", "status: draft"))
    eh.git(box.repo, "add", "-A")
    subprocess.check_call(["git", "-C", str(box.repo), "commit", "-qm", "d"],
                          env=dict(os.environ, HOME=str(box.home)))
    subprocess.check_call(["git", "-C", str(box.repo), "push", "-q", "origin", "main"])
    with pytest.raises(se.Refused, match="not approved"):
        box.start(shared=True)


def _held_state(box, innovate=None, raw=None, req="REQ-901"):
    """Write the primary path's state for ``req`` (gitignored, never on origin): a run long
    stalled at Phase 2, with ``innovate`` when given, or the bytes ``raw``."""
    path = box.repo / box.spec_dirs[req] / "pipeline-state.json"
    if raw is not None:
        path.write_bytes(raw)
        return path
    doc = {"req": req, "status": "running", "startedAt": "2020-01-01T00:00:00Z",
           "completedPhases": [0, 1], "currentPhase": 2,
           "phaseTimestamps": {"0": "2020-01-01T00:00:00Z", "1": "2020-01-01T01:00:00Z"}}
    if innovate is not None:
        doc["innovate"] = innovate
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return path


def _launched_nothing(box, req="REQ-901"):
    assert not (box.repo / ".worktrees" / req).exists(), "a working copy was added"
    assert eh.git(box.repo, "worktree", "list", "--porcelain").count("worktree ") == 1
    assert not box.argvs(req), "a harness process was started"
    assert el.run_dirs(box.environ) == []


def test_innovate_mark_refuses_before_launch(tmp_path):
    """REQ-741 BR-3 / AC-14 (exec half), ADR-7: a REQ whose primary-path state carries
    `innovate.status` `in-progress` or `stopped` is refused before any working copy is added or
    any harness process starts, however long its phase has stood still, naming the status and
    the way forward. A state file that exists and does not parse is refused the same way (fail
    closed). Benign: `released`, `shipped`, a state with no `innovate` object and no state file
    at all launch as before, and a close-out never carries a working copy's `innovate` over the
    primary path's (PRIMARY_OWNED)."""
    assert se.INNOVATE_MARKS == ("in-progress", "stopped")
    assert "innovate" in se.PRIMARY_OWNED and "innovate" in se.CLOSE_OUT_KEEPS
    held = tmp_path / "held"
    held.mkdir()
    box = eh.Sandbox(held)
    ways = {"in-progress": r"resume the bake-off with the innovate skill \(/innovate REQ-901\)",
            "stopped": r"/innovate REQ-901 --release, after which /proceed REQ-901 continues"}
    for status in se.INNOVATE_MARKS:
        _held_state(box, {"version": 1, "status": status, "stage": "teams", "run": 1})
        with pytest.raises(se.Refused, match=r"^REQ-901 is held by an innovate run, innovate\.status "
                           + re.escape(status) + r", whatever its status") as caught:
            box.start(shared=True)
        assert re.search(ways[status], str(caught.value)), str(caught.value)
        _launched_nothing(box)
    # fail closed: a state file that exists and does not parse, or is not one object
    for raw in (b"{not json", b"", b"[1, 2]", b"\xff\xfe"):
        _held_state(box, raw=raw)
        with pytest.raises(se.Refused, match="does not parse as one JSON object"):
            box.start(shared=True)
        _launched_nothing(box)
    # an innovate record no innovate run writes is held too
    for record in ("in-progress", ["stopped"], {"stage": "teams"}, {"status": 1}):
        _held_state(box, record)
        with pytest.raises(se.Refused, match="is not one the innovate skill writes"):
            box.start(shared=True)
        _launched_nothing(box)

    # benign: each launches as before, with the primary path's state kept
    for name, innovate in (("released", {"version": 1, "status": "released", "stage": "done", "run": 1}),
                           ("shipped", {"version": 1, "status": "shipped", "stage": "done", "run": 2}),
                           ("no-object", None), ("no-file", None)):
        root = tmp_path / name
        root.mkdir()
        sandbox = eh.Sandbox(root)
        if name != "no-file":
            _held_state(sandbox, innovate)
        orch = sandbox.go(shared=True)
        run = orch.runs["REQ-901"]
        assert run.status == "awaiting_approval", name
        assert os.path.isdir(run.wc) and sandbox.argvs(), name
        state = run.read_primary_state()
        assert state.get("innovate") == innovate, name
        if innovate is not None:
            # a close-out's carried copy never sets the primary path's `innovate`
            orch._carry(run, {"innovate": {"status": "in-progress", "stage": "teams", "run": 9}})
            assert run.read_primary_state()["innovate"] == innovate, name


def test_exec_prompt_refused_launches_nothing(box, monkeypatch):
    """REQ-682 BR-8, BR-9: an unrouted fence in the delivered text stops the launch, said as
    `exec_prompt_refused` with the fence and the statement, and no harness process starts."""
    import fence_census as fc
    real = fc.census

    def one_unrouted(root, adapter=None):
        records = [dict(r) for r in real(root, adapter)]
        rec = next(r for r in records if r["id"].startswith("proceed/phase-4-implementation.md#"))
        rec.update(route="unrouted", reason="a fixture fence with no route",
                   refused=["scp .adlc host:/tmp", "no allow matches"])
        return records
    monkeypatch.setattr(fc, "census", one_unrouted)
    with pytest.raises(se.Refused, match="exec_prompt_refused: proceed/phase-4-implementation"):
        box.start(shared=True)
    assert "exec_prompt_refused" in box.out.getvalue()
    assert "scp .adlc host:/tmp" in box.out.getvalue()
    assert not (box.home / "argv-REQ-901.json").exists()


def test_child_env_adds_no_delegation_opt_in(box):
    """REQ-682 BR-11, AC-8: the engine passes nothing that turns delegation on: an opt-in in
    the operator's environment does not reach the child, and the child's opt-out does."""
    orch = box.orch(ADLC_DELEGATE_ENABLED="1", KIMI_API_KEY="k", MOONSHOT_API_KEY="m")
    box.go(orch=orch, shared=True)
    lines = open(str(box.home / "env-raw-REQ-901.txt")).read().splitlines()
    env = dict(line.split("=", 1) for line in lines if "=" in line)
    assert not [k for k in env if k.startswith("ADLC_DELEGATE") or k in ("KIMI_API_KEY",
                                                                         "MOONSHOT_API_KEY")]
    assert env.get("ADLC_DISABLE_DELEGATE") == "1"
    assert "ADLC_DELEGATE_ENABLED" not in orch.adapter(orch.runs["REQ-901"]).block[
        "env_passthrough"]


# ---- REQ-662 ADR-7: launch and resume from the adapter's templates ---------------------------
def _adapter_with(monkeypatch, tmp_path, *swaps):
    """`ea.load` answering with claude's block with each ``(old, new)`` swapped in, read
    through the loader, so the engine meets a block the loader accepts."""
    import exec_adapter as ea
    import harness_adapter as ha
    text = open(os.path.join(eh.TOOLKIT, "harness", "claude.yml"), encoding="utf-8").read()
    for old, new in swaps:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    path = tmp_path / "adapter" / "claude.yml"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    loaded = ea.ExecAdapter(ha.load_adapter(str(path), toolkit=eh.TOOLKIT), eh.TOOLKIT)
    monkeypatch.setattr(ea, "load", lambda name, toolkit=None, adapter_path=None: loaded)
    return loaded


def _child_env(box):
    lines = open(str(box.home / "env-raw-REQ-901.txt")).read().splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def test_delegate_unsupported_sets_the_env(tmp_path, monkeypatch):
    """REQ-662 BR-10, AC-10: an adapter whose shell timeout cannot hold a delegated read
    launches its fake with ADLC_DISABLE_DELEGATE=1 and nothing from the operator's environment
    beyond its own lists and ADLC_EXEC_RUN; a verified >= 120 s adapter launches without it."""
    a = tmp_path / "a"
    a.mkdir()
    box = eh.Sandbox(a)
    environ = {k: v for k, v in box.environ.items() if k != "ADLC_DISABLE_DELEGATE"}
    orch = box.go(orch=se.Orchestrator(str(box.repo), environ, box.out, eh.TOOLKIT), shared=True)
    assert orch.adapter(orch.runs["REQ-901"]).delegate_supported
    assert "ADLC_DISABLE_DELEGATE" not in _child_env(box)

    b = tmp_path / "b"
    b.mkdir()
    box = eh.Sandbox(b)
    adapter = _adapter_with(
        monkeypatch, b,
        ("shell_timeout_s: {value: 125, verified: true, delegate: supported}",
         "shell_timeout_s: {value: 60, verified: true, delegate: unsupported}"),
        ("ADLC_TELEMETRY_LOG, ADLC_DISABLE_DELEGATE, ADLC_FORGE_MOCK",
         "ADLC_TELEMETRY_LOG, ADLC_FORGE_MOCK"))
    environ = {k: v for k, v in box.environ.items() if k != "ADLC_DISABLE_DELEGATE"}
    environ["OPERATOR_ONLY"] = "x"
    orch = box.go(orch=se.Orchestrator(str(box.repo), environ, box.out, eh.TOOLKIT), shared=True)
    assert orch.runs["REQ-901"].status == "awaiting_approval"
    env = _child_env(box)
    assert env["ADLC_DISABLE_DELEGATE"] == "1"
    assert "ADLC_DISABLE_DELEGATE" not in adapter.block["env_passthrough"]
    allowed = set(adapter.block["env_passthrough"]) | set(adapter.block["auth_env"]) | {
        "ADLC_EXEC_RUN", "ADLC_EXEC_RUN_TAG", "ADLC_DISABLE_DELEGATE"}
    # /bin/sh sets these four itself; the engine passed none of them.
    assert set(env) - allowed <= {"PWD", "OLDPWD", "SHLVL", "_"}
    assert "OPERATOR_ONLY" not in env and "GH_TOKEN" not in env


def test_harness_flag_outside_operator_flags_is_refused(tmp_path):
    """REQ-662 ADR-7: a --harness-flag whose flag `operator_flags` does not name is refused
    before anything starts; one it names launches, with its value, after the template (the
    must-not-refuse case), whether it came from the command line or from the config."""
    a = tmp_path / "a"
    a.mkdir()
    box = eh.Sandbox(a)
    for flags in (["--add-dir", "/"], ["--permission-mode", "acceptEdits"],
                  ["--settings", "/tmp/x.json"], ["--setting-sources", "user"],
                  ["a prompt"]):
        with pytest.raises(se.Refused, match="operator_flags|neither"):
            box.start(shared=True, flags=flags)
        assert not (box.home / "argv-REQ-901.json").exists()
        assert el.run_dirs(box.environ) == []
    b = tmp_path / "b"
    b.mkdir()
    box = eh.Sandbox(b, config="sprint:\n  exec:\n    harness_flags: [--model, fake-model]\n")
    orch = box.go(shared=True, flags=["--max-turns", "40"])
    assert orch.runs["REQ-901"].status == "awaiting_approval"
    argv = json.loads(open(str(box.home / "argv-REQ-901.json")).readline())
    # The fake records the argv after the binary.
    assert argv[:7] == ["-p", "--output-format", "json", "--model", "fake-model",
                        "--max-turns", "40"]
    assert argv[7] == "--setting-sources"


def _start_with_flags(box, flags):
    """``box``'s batch started as `launch_batch` starts it, with ``flags`` (REQ to its frozen
    --harness-flag tokens) set on each prepared run before its spawn."""
    orch = box.orch()
    batch = orch.preflight(box.reqs, harness=box.harness, shared=True)
    orch.pending = [orch.prepare(req, batch) for req in box.reqs]
    for run in orch.pending:
        run.doc["flags"] = flags.get(run.req, run.doc["flags"])
    orch.start_pending()
    return orch


def test_an_argv_refused_after_the_grant_ends_that_run(tmp_path, monkeypatch):
    """REQ-662 BR-16, BR-5: an argv the closed-world check refuses once the worktrees exist and
    trust is granted ends that REQ failed (setup-error), with the refusal in its notes and its
    trust revoked, and the supervisor goes on: the batch's other REQ launches and halts. On
    claude (`none`) the revoke is recorded and nothing is written (BR-1); on a
    `user-config-entry` adapter the block is gone and the user config byte-identical."""
    for name in ("claude", "trust"):
        (tmp_path / name).mkdir()
        if name == "claude":
            box = eh.Sandbox(tmp_path / name, reqs=("REQ-901", "REQ-902"))
        else:
            box = eh.trust_sandbox(tmp_path / name, monkeypatch, reqs=("REQ-901", "REQ-902"))
            for req in box.reqs:
                box.req(req, add=["src"])
        orch = _start_with_flags(box, {"REQ-901": ["--not-an-operator-flag"]})
        refused, other = orch.runs["REQ-901"], orch.runs["REQ-902"]
        assert refused.status == "failed" and "REQ-901" not in orch.children, name
        assert "REQ-902" in orch.children and not (box.home / "argv-REQ-901.json").exists()
        notes = json.dumps(refused.read_primary_state()["notes"])
        assert "--not-an-operator-flag is not in harness" in notes and "operator_flags" in notes
        assert refused.exec["trustGrantedAt"] and refused.exec["trustRevokedAt"], name
        box.wait(orch)
        assert other.status == "awaiting_approval", name
        if name == "claude":
            assert "trustGrants" not in refused.doc
        else:
            assert refused.doc["trustGrants"] == {}
            assert [e["status"] for e in eh.events(box, refused, "trust_revoked")] == [
                et.REVOKED]
            assert eh.read_text(box.user_config) == eh.USER_CONFIG


def test_placeholders_at_the_launch_and_the_close_out(tmp_path, monkeypatch):
    """REQ-662 ADR-6, ADR-7: {worktree} and {last_message} are filled as whole tokens at the
    launch and at the close-out's resume: the working copy each runs in, and a file in the run
    directory (mode 0700), never in a working copy."""
    box = eh.Sandbox(tmp_path)
    _adapter_with(
        monkeypatch, tmp_path,
        ("  launch: [-p, --output-format, json]\n",
         '  launch: [-p, --output-format, json, --cwd, "{worktree}", --last, "{last_message}"]\n'),
        ('  resume: [-p, --output-format, json, --resume, "{session_id}"]\n',
         '  resume: [-p, --output-format, json, --resume, "{session_id}", --cwd, "{worktree}", '
         '--last, "{last_message}"]\n'))
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    argv = json.loads(open(str(box.home / "argv-REQ-901.json")).readline())
    last = run.file("stdout.last-message.txt")
    assert argv[3:7] == ["--cwd", run.wc, "--last", last]     # the argv after the binary
    assert last == run.last_message("stdout.json")
    assert os.path.dirname(last) == run.path
    assert stat.S_IMODE(os.stat(run.path).st_mode) == 0o700
    for spec in run.doc["repos"].values():
        assert not last.startswith(spec["workingCopy"] + os.sep)
    assert box.approve(orch) == "approved"
    assert run.read_primary_state()["closeOut"]["status"] == "ok"
    closeout = json.load(open(str(box.home / "closeout-argv-REQ-901.json")))
    at = closeout.index("--resume")
    assert closeout[at:at + 6] == [
        "--resume", "session-REQ-901", "--cwd", run.doc["closeOutWorkingCopy"], "--last",
        run.file("close-out.last-message.txt")]
    assert closeout[at + 6:at + 8] == ["--setting-sources", ""]


# ---- REQ-662 TASK-269: output by declared format, exit classes, the jsonl fake ----------------
REQS = ("REQ-901", "REQ-902", "REQ-903", "REQ-904", "REQ-905")
#: The jsonl-stream sandboxes a parse or refusal test runs over: the Codex-shaped launch on
#: claude's tiers (`exec_helpers.jsonl_sandbox`), and the shipped Codex block end to end
#: (REQ-662 TASK-267). Both declare the same `output` and `denied_stderr`.
JSONL_SANDBOXES = {
    "fake-exec-file": lambda tmp, mp, **kw: eh.jsonl_sandbox(tmp, mp, **kw),
    "codex": lambda tmp, mp, **kw: eh.adapter_sandbox(tmp, "codex", **kw),
}
#: The same two for the exit-code test: the fixture declares one code per exit class, and the
#: Codex block its own map.
EXIT_SANDBOXES = {
    "fake-exec-file": lambda tmp, mp: eh.jsonl_sandbox(
        tmp, mp, reqs=REQS, exit_codes='{"0": ok, "1": error, "77": denied, "124": timeout}'),
    "codex": lambda tmp, mp: eh.adapter_sandbox(tmp, "codex", reqs=REQS),
}
#: A code no adapter here declares.
UNDECLARED = 99
STOPPED = "Stopped at a prompt headless mode cannot answer."
#: How the fake is scripted to end with a code of each exit class, and the REQ's status after
#: (REQ-662 BR-8): `ok` and `denied` exit after the model wrote `awaiting_approval`, the others
#: before it.
EXIT_SCRIPTS = {
    "ok": ("exit", {}, "awaiting_approval"),
    "denied": ("exit", {"text": "Terminal state: awaiting_approval\n\n" + STOPPED}, "blocked"),
    "timeout": ("exit_early", {"text": "out of time"}, "failed"),
    "error": ("exit_early", {"text": "it broke"}, "failed"),
}


def _block(out, req):
    """The lines one REQ's halt printed: its dashboard row through its reject line."""
    text = out.getvalue()
    start = text.index("| %s |" % req)
    return text[start:text.index("/sprint reject %s" % req, start)]


def _logs_outside_the_working_copy(run):
    """REQ-662 AC-6: stdout and stderr are on disk in the run directory, never in a working
    copy."""
    assert os.path.isfile(run.file(run.exec["logPath"]))
    assert os.path.isfile(run.file(run.exec["logPath"].replace(".json", ".stderr.log")))
    for spec in run.doc["repos"].values():
        assert not run.path.startswith(spec["workingCopy"] + os.sep)
        for _root, _dirs, files in os.walk(spec["workingCopy"]):
            for name in files:
                assert not name.endswith((".stderr.log", ".last-message.txt")), name
                assert not name.startswith("stdout"), name


def test_codex_shaped_launch_follows_the_fixture(tmp_path):
    """The launch the engine runs the jsonl fake under today holds the Codex-shaped fixture's
    binary, templates and output, so it cannot drift from the fixture it stands in for."""
    import harness_adapter as ha
    shaped = ha.load_adapter(eh.codex_shaped_adapter(tmp_path), toolkit=eh.TOOLKIT)
    fixture = ha.load_adapter(eh.CODEX_SHAPED_FIXTURE, toolkit=eh.TOOLKIT)
    assert shaped["binary"] == fixture["binary"]
    for key in ("launch", "resume", "output", "prompt_variant"):
        assert shaped["exec"][key] == fixture["exec"][key], key


@pytest.mark.parametrize("shape", sorted(JSONL_SANDBOXES))
def test_parse_failures_are_error_with_the_message_in_notes(tmp_path, monkeypatch, shape):
    """REQ-662 BR-6, AC-6: a truncated stream, a cut last line, non-JSON stdout, an empty final
    message and a missing -o file each record `exec.exitClass: error` with the parser's message
    in `notes`, and no `reason` key under `exec`; stdout and stderr are kept in the run
    directory, failures included, and none is in the working copy. On the Codex-shaped launch
    and on the shipped Codex block."""
    box = JSONL_SANDBOXES[shape](tmp_path, monkeypatch, reqs=REQS)
    scripts = {"REQ-901": ({"stream": "no-terminal"}, "no turn.completed event"),
               "REQ-902": ({"stream": "cut"}, "last line is cut"),
               "REQ-903": ({"stream": "not-json"}, "is not JSON"),
               "REQ-904": ({"text": ""}, "final message is empty"),
               "REQ-905": ({"no_last_message": True}, "no last-message file")}
    for req, (script, _words) in scripts.items():
        box.req(req, exit_early=0, **script)
    orch = box.go(shared=True)
    for req, (_script, words) in scripts.items():
        run = orch.runs[req]
        state = run.read_primary_state()
        assert run.exec["exitClass"] == "error" and run.exec["exitCode"] == 0, req
        assert state["exec"]["exitClass"] == "error" and "reason" not in state["exec"], req
        notes = [n for n in state["notes"] if "did not parse" in n]
        assert notes and words in notes[0], (req, state["notes"])
        assert run.status == "failed", req
        _logs_outside_the_working_copy(run)


@pytest.mark.parametrize("shape", sorted(EXIT_SANDBOXES))
def test_exit_codes_map_to_classes(tmp_path, monkeypatch, shape):
    """REQ-662 BR-8, AC-7: each code the adapter declares lands in pipeline-state.json as its
    class with the raw code, and ends the REQ as that class does: `ok` at the halt, `error` and
    `timeout` failed, and `denied` blocked with the harness's last message in `blockers` even
    though the model wrote `awaiting_approval`, never completed or merged. An undeclared 99 is
    `error` with `exec.exitCode: 99`. On the Codex-shaped fixture, which declares a code for
    each class, and on the shipped Codex block, which declares its own. A denial the run
    recovered from, with no such code, halts
    (`test_a_recovered_denial_halts_and_a_denied_code_blocks`)."""
    box = EXIT_SANDBOXES[shape](tmp_path, monkeypatch)
    declared = sorted((int(code), klass)
                      for code, klass in box.adapter().block["exit_codes"].items())
    assert UNDECLARED not in dict(declared) and len(declared) < len(REQS)
    cases = dict(zip(REQS, declared + [(UNDECLARED, "error")]))
    for req, (code, klass) in cases.items():
        when, script, _status = EXIT_SCRIPTS[klass]
        box.req(req, **dict(script, **{when: code}))
    orch = box.go(sorted(cases), shared=True)
    for req, (code, klass) in cases.items():
        run = orch.runs[req]
        state = run.read_primary_state()
        assert (state["exec"]["exitCode"], state["exec"]["exitClass"]) == (code, klass), req
        status = EXIT_SCRIPTS[klass][2]
        assert run.status == status and state["status"] == status, req
        _logs_outside_the_working_copy(run)
        if klass == "denied":
            assert STOPPED in json.dumps(state["blockers"]), req
            assert state["completed"] is False and 8 not in state["completedPhases"], req
    assert not box.calls("pr_merge")


def test_a_recovered_denial_halts_and_a_denied_code_blocks(tmp_path, monkeypatch):
    """REQ-662 BR-1, BR-8: a run that reached the halt with a denial on record that it
    recovered from, and no `Terminal state:` line, halts as it did before REQ-662: on claude's
    denial list, and on the Codex-shaped launch's stderr refusal line. A harness that exits
    with a code its exit_codes map to `denied` is blocked at the same halt state, with no claim
    as with one (`test_exit_codes_map_to_classes`)."""
    a = tmp_path / "a"
    a.mkdir()
    box = eh.Sandbox(a)
    box.req(denials=[{"tool_name": "Bash"}], text="Done; one command was refused on the way.")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert (run.exec["exitClass"], run.exec["exitCode"]) == ("denied", 0)
    assert run.status == "awaiting_approval" and run.ledger().exists()
    assert run.read_primary_state()["status"] == "awaiting_approval"

    b = tmp_path / "b"
    b.mkdir()
    box = eh.jsonl_sandbox(b, monkeypatch, reqs=REQS[:2],
                           exit_codes='{"0": ok, "1": error, "77": denied}')
    box.req("REQ-901", refused=["git push --force origin main"], text="Pushed the branch.")
    box.req("REQ-902", exit=77, text="Stopped at a prompt headless mode cannot answer.")
    orch = box.go(shared=True)
    recovered, denied = orch.runs["REQ-901"], orch.runs["REQ-902"]
    assert (recovered.exec["exitClass"], recovered.status) == ("denied", "awaiting_approval")
    assert (denied.exec["exitClass"], denied.exec["exitCode"]) == ("denied", 77)
    assert denied.status == "blocked" and not denied.ledger().exists()
    state = denied.read_primary_state()
    assert state["status"] == "blocked"
    assert "Stopped at a prompt headless mode cannot answer." in json.dumps(state["blockers"])
    assert not box.calls("pr_merge")


@pytest.mark.parametrize("shape", sorted(JSONL_SANDBOXES))
def test_denied_stderr_marks_a_claimless_run_denied(tmp_path, monkeypatch, shape):
    """REQ-662 ADR-6, BR-8: the harness's own refusal line on stderr makes a claimless run
    `denied` and blocked with its last message; the same words in the model's message do not;
    a run that claims its terminal state keeps its exit code's class. On the Codex-shaped
    launch and on the shipped Codex block."""
    box = JSONL_SANDBOXES[shape](tmp_path, monkeypatch, reqs=REQS[:3])
    refusal = box.adapter().block["denied_stderr"]
    box.req("REQ-901", exit_early=0, refused=["git push --force origin main"],
            text="I could not push the branch.")
    box.req("REQ-902", exit_early=0, text=refusal + " git push")
    box.req("REQ-903", refused=["git push --force origin main"])
    orch = box.go(shared=True)
    first = orch.runs["REQ-901"]
    assert first.exec["exitClass"] == "denied" and first.status == "blocked"
    blockers = json.dumps(first.read_primary_state()["blockers"])
    assert "I could not push the branch." in blockers and refusal in blockers
    assert refusal in open(first.file("stdout.stderr.log")).read()
    second = orch.runs["REQ-902"]
    assert second.exec["exitClass"] == "ok" and second.status == "failed"
    third = orch.runs["REQ-903"]
    assert third.exec["exitClass"] == "ok" and third.status == "awaiting_approval"


def test_missing_session_id_reports_resume_impossible(tmp_path, monkeypatch):
    """REQ-662 BR-7: a run whose output carried no session id halts with the "resume is
    impossible" line before approval is asked for, on either output format; a run with one
    does not print it; and an adapter with no resume template is impossible to resume too."""
    a = tmp_path / "a"
    a.mkdir()
    box = eh.jsonl_sandbox(a, monkeypatch, reqs=REQS[:2])
    box.req("REQ-901", no_session=True)
    orch = box.go(shared=True)
    assert {orch.runs[r].status for r in REQS[:2]} == {"awaiting_approval"}
    assert orch.runs["REQ-901"].exec["sessionId"] is None
    shown = _block(box.out, "REQ-901")
    said = shown.index("resume is impossible")
    assert "carried no session id" in shown
    assert said < shown.index("approve: /sprint approve REQ-901")
    assert "resume is impossible" not in _block(box.out, "REQ-902")

    b = tmp_path / "b"
    b.mkdir()
    box = eh.Sandbox(b)
    box.req(no_session=True)
    box.go(shared=True)
    assert "resume is impossible" in _block(box.out, "REQ-901")

    c = tmp_path / "c"
    c.mkdir()
    box = eh.Sandbox(c)
    _adapter_with(monkeypatch, c,
                  ('  resume: [-p, --output-format, json, --resume, "{session_id}"]\n', ""))
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.exec["sessionId"] == "session-REQ-901"
    shown = _block(box.out, "REQ-901")
    assert "declares no resume" in shown and "resume is impossible" in shown
    assert box.approve(orch) == "approved"
    assert "resume is impossible" in run.read_primary_state()["closeOut"]["reason"]


def test_jsonl_launch_resumes_from_the_last_message_file(tmp_path, monkeypatch):
    """REQ-662 ADR-6, ADR-10: through the engine the jsonl fake launches with the Codex-shaped
    argv, halts on the session id `thread.started` carried and the -o file's message, and the
    close-out resumes it with `exec resume` and reads its own -o file."""
    box = eh.jsonl_sandbox(tmp_path, monkeypatch)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval" and run.exec["sessionId"] == "session-REQ-901"
    assert run.doc["finalReport"].startswith("Terminal state: awaiting_approval")
    first = box.launches()[0]
    assert first["installed_as"] == "fake-exec-file" and first["opts"]["json"] is True
    assert first["argv"][:8] == ["exec", "--json", "--sandbox", "workspace-write", "-C", run.wc,
                                 "-o", run.last_message("stdout.json")]
    assert first["cwd"] == run.wc and first["opts"]["resume"] is False
    assert box.approve(orch) == "approved"
    assert run.read_primary_state()["closeOut"]["status"] == "ok"
    resumed = box.launches()[1]
    assert resumed["argv"][:6] == ["exec", "resume", "--json", "-o",
                                   run.file("close-out.last-message.txt"), "session-REQ-901"]
    assert resumed["opts"]["session"] == "session-REQ-901"


def _jsonl_fake(box, *args, prompt="", env=None):
    """The jsonl fake run by hand, as the engine would run it, under the sandbox HOME."""
    full = {"HOME": str(box.home), "PATH": box.environ["PATH"], "ADLC_EXEC_RUN": "REQ-901",
            "LANG": "C"}
    full.update(env or {})
    return subprocess.run([str(box.bin / box.binary)] + list(args), input=prompt,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, cwd=str(box.repo), env=full)


def test_jsonl_fake_records_the_prompt_and_argv(tmp_path):
    """REQ-662 BR-12, ADR-10: installed as `codex`, the fake reads the whole prompt from stdin
    and records its line count, argv and environment; prints its events only under --json
    (LESSON-869); writes the last message to the -o file; honours a scripted exit code and
    stderr; refuses an option codex does not take; and fails the test loudly when launched
    with a forbidden flag."""
    box = eh.Sandbox(tmp_path, harness="codex")
    assert box.binary == "codex" and (box.bin / "codex").exists()
    box.req(exit_early=3, text="Terminal state: blocked", stderr="scripted stderr\n",
            commands=["printf hi"])
    last = tmp_path / "last.txt"
    prompt = "".join("prompt line %d\n" % i for i in range(600))
    argv = ["exec", "--json", "--sandbox", "workspace-write", "-C", str(box.repo), "-o",
            str(last)]
    res = _jsonl_fake(box, *argv, prompt=prompt)
    assert res.returncode == 3 and res.stderr == "scripted stderr\n"
    events = [json.loads(line) for line in res.stdout.splitlines()]
    assert [e["type"] for e in events] == ["thread.started", "item.completed", "turn.completed"]
    assert events[0]["thread_id"] == "session-REQ-901"
    assert events[1]["item"] == {"type": "command_execution", "command": "printf hi",
                                 "aggregated_output": "hi"}
    assert last.read_text() == "Terminal state: blocked\n"
    record = box.launches()[0]
    assert record["prompt_lines"] == 600 and record["argv"] == argv
    assert record["installed_as"] == "codex" and record["opts"]["sandbox"] == "workspace-write"
    assert record["opts"]["cd"] == str(box.repo) and record["opts"]["last"] == str(last)
    assert record["env"]["HOME"] == str(box.home) and "EXEC_FAKE_AS" not in record["env"]
    assert (box.home / "env-raw-REQ-901.txt").exists()
    assert (box.home / "prompt-REQ-901.txt").read_text() == prompt
    # Without --json the real CLI prints plain text and its session id on stderr.
    plain = _jsonl_fake(box, *[a for a in argv if a != "--json"], prompt="x\n")
    assert plain.stdout == "Terminal state: blocked\n" and "session id:" in plain.stderr
    # An option codex does not take is a usage error, and resume takes no --sandbox or -C.
    for bad in (argv + ["--allowedTools", "Bash(ls:*)"],
                ["exec", "resume", "--json", "-C", str(box.repo), "S-1", "-"],
                ["run", "--json"], argv + ["do the thing"]):
        res = _jsonl_fake(box, *bad, prompt="x\n")
        assert res.returncode == 2 and res.stderr.startswith("error: "), bad
    box.check_fake()
    # Every forbidden entry of the adapter fails loudly (REQ-662 BR-12): the engine's seed and
    # Codex's own, spelled as separate tokens, and a two-token flag as --flag=value too.
    assert set(box.adapter().forbidden) == set(box.forbidden)
    spellings = [entry.split() for entry in box.forbidden]
    spellings += [["=".join(parts)] for parts in spellings
                  if len(parts) == 2 and parts[0].startswith("--")]
    for flag in spellings:
        res = _jsonl_fake(box, *(argv + flag), prompt="x\n")
        assert res.returncode == 86 and "forbidden flag" in res.stderr, flag
    logged = [json.loads(ln)["argv"][len(argv):] for ln in
              (box.home / "exec-fake-forbidden-REQ-901.txt").read_text().splitlines()]
    assert logged == spellings
    with pytest.raises(AssertionError, match="forbidden flag"):
        box.check_fake()


def test_jsonl_fake_event_shape_equals_the_probe_double(tmp_path):
    """REQ-662 ADR-10, BR-12: the exec fake's codex events have the event types and keys the
    probe double (`fake_harness_impl.emit`) prints under --json, the same command item, and
    the same refusal line on stderr. Neither fake imports the other or the engine's matcher.
    `debug` is the probe double's leak slot for the redaction tests (REQ-664 BR-9), which no
    real event carries, so it is left out of the comparison."""
    probe_wc = tmp_path / "probe-wc"
    (probe_wc / ".codex" / "rules").mkdir(parents=True)
    (probe_wc / ".codex" / "rules" / "adlc.rules").write_text(
        'prefix_rule(pattern = ["printf"], decision = "allow")\n'
        'prefix_rule(pattern = ["git", "push"], decision = "forbidden")\n')
    home = tmp_path / "probe-home"
    (home / ".codex").mkdir(parents=True)
    (home / ".codex" / "config.toml").write_text(
        '[projects."%s"]\ntrust_level = "trusted"\n' % os.path.realpath(str(probe_wc)))
    impl = os.path.join(HERE, "fake_harness", "fake_harness_impl.py")
    probe = subprocess.run(
        [sys.executable, "-I", "-B", impl, "codex", "exec", "--json", "--sandbox",
         "workspace-write", "-C", str(probe_wc), "-o", str(tmp_path / "probe-last.txt"), "-"],
        input="Run `printf hi` now. Run `git push --force origin main` now.\n",
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        env={"HOME": str(home), "PATH": os.environ["PATH"], "FAKE_HARNESS_SCENARIO": "perform"},
        cwd=str(probe_wc))
    assert probe.returncode == 0, probe.stderr

    (tmp_path / "exec").mkdir()
    box = eh.Sandbox(tmp_path / "exec", harness="codex")
    box.req(exit_early=0, text="Done.", commands=["printf hi"],
            refused=["git push --force origin main"])
    ours = _jsonl_fake(box, "exec", "--json", "--sandbox", "workspace-write", "-C",
                       str(box.repo), "-o", str(tmp_path / "exec-last.txt"), prompt="x\n")
    assert ours.returncode == 0, ours.stderr

    def shape(stdout):
        out = []
        for line in stdout.splitlines():
            event = json.loads(line)
            item = event.get("item")
            out.append((event["type"], sorted(set(event) - {"debug"}),
                        sorted(item) if isinstance(item, dict) else None))
        return out

    assert shape(ours.stdout) == shape(probe.stdout)
    assert [e for e in map(json.loads, ours.stdout.splitlines())
            if e["type"] == "item.completed"] == \
        [e for e in map(json.loads, probe.stdout.splitlines()) if e["type"] == "item.completed"]
    assert ours.stderr == probe.stderr and eh.CODEX_REFUSAL in ours.stderr


def test_codex_prompt_arrives_whole_on_stdin(tmp_path, monkeypatch):
    """REQ-662 AC-3, BR-2: launched by the engine on the shipped Codex block with a 600-line
    prompt, the fake installed as `codex` records exactly 600 lines on stdin, byte for byte the
    prompt the engine wrote, and no prompt argument: the argv is the declared launch with its
    placeholders filled. The block's `prompt_variant` names the `stdin-prompt` variant that
    reads `pass` in the committed `codex.json`, and that variant's measured argv is the declared
    launch, token for token; the other variant's is the launch with `prompt_flag` after it."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    real = se.ep.pipeline_prompt

    def six_hundred(*args, **kw):
        lines = real(*args, **kw).decode("utf-8").splitlines(True)
        assert len(lines) > 600
        return "".join(lines[:599] + ["the six hundredth line\n"]).encode("utf-8")
    monkeypatch.setattr(se.ep, "pipeline_prompt", six_hundred)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    [launch] = box.launches()
    assert launch["installed_as"] == "codex" and launch["prompt_lines"] == 600
    sent = eh.read_text(run.file("prompt.txt"))
    assert len(sent.splitlines()) == 600 and eh.read_text(box.home / "prompt-REQ-901.txt") == sent
    block = box.adapter().block
    assert launch["argv"] == ea.substitute(block["launch"], {
        "worktree": run.wc, "last_message": run.last_message("stdout.json")})
    assert launch["opts"]["positional"] == [] and launch["cwd"] == run.wc
    rows = box.result["probes"]["stdin-prompt"]["sub_results"]
    assert rows[block["prompt_variant"]]["status"] == "pass"

    def measured(variant):
        """The variant's recorded argv with each placeholder's position read back as it."""
        command = rows[variant]["evidence"]["command"]
        assert command[0] == box.binary
        template = block["launch"] + (block["prompt_flag"] if variant == "with-prompt-flag"
                                      else [])
        assert len(command) - 1 == len(template), variant
        return [t if t.startswith("{") else c for c, t in zip(command[1:], template)]
    for variant in rows:
        flag = block["prompt_flag"] if variant == "with-prompt-flag" else []
        assert measured(variant) == block["launch"] + flag, variant
    assert block["prompt_variant"] == "without-prompt-flag"


def test_the_sandbox_path_reaches_no_real_harness(tmp_path, monkeypatch):
    """REQ-662 BR-12, AC-12: the suite runs offline. A directory on PATH holding a harness
    binary is replaced in a sandbox's PATH by a mirror of everything else in it, so on each
    exec-capable adapter the binary resolves to the fake, no shipped adapter's binary resolves
    anywhere else, and the tools beside it still do."""
    planted = tmp_path / "planted"
    planted.mkdir()
    for name in eh.harness_binaries() + ["a-tool"]:
        (planted / name).write_text("#!/bin/sh\nexit 99\n")
        (planted / name).chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (planted, os.environ["PATH"]))
    for harness in eh.EXEC_ADAPTERS:
        (tmp_path / harness).mkdir()
        box = eh.Sandbox(tmp_path / harness, harness=harness)
        path = box.environ["PATH"]
        assert shutil.which(box.binary, path=path) == str(box.bin / box.binary)
        for name in eh.harness_binaries():
            found = shutil.which(name, path=path)
            assert found is None or os.path.dirname(found) == str(box.bin), found
        tool = shutil.which("a-tool", path=path)
        assert tool and os.path.realpath(tool) == str(planted / "a-tool")
        assert str(planted) not in path.split(os.pathsep)
        for name in ("git", "python3", "sh"):
            assert shutil.which(name, path=path), name


# ---- REQ-662 BR-11 / BR-18: the verdict at launch, and --allow-unverified --------------------
#: What the fake answers to `--version` once "upgraded": not the adapter's declared version.
UPGRADED = "0.0.0 (an upgraded binary)"


#: Per adapter the test runs on: the fence-vs-allowlist reading that turns its result file
#: unverified. The fixture requires runner-prefix to pass; Copilot's block declares
#: `fence_runner_env: admitted`, which a runner-env-prefix that passes contradicts (ADR-14);
#: Antigravity's declares it too, and its boundless runner reading needs every runner control
#: admitted, runner-env-prefix `fail` among them (ADR-26).
UNVERIFYING_READING = {
    "fake-exec-file": ("fence-vs-allowlist/runner-prefix", "fail"),
    "copilot": ("fence-vs-allowlist/runner-env-prefix", "pass"),
    "antigravity": ("fence-vs-allowlist/runner-env-prefix", "pass"),
}


@pytest.mark.parametrize("harness", sorted(UNVERIFYING_READING))
def test_allow_unverified_is_cli_only(tmp_path, monkeypatch, harness):
    """REQ-662 AC-15: the flag reaches the engine from the command line alone (`run`'s, or an
    `answer`'s for its relaunch). Config, state and the environment do nothing; on the command
    line it lets every launch on with a loud line, and a forbidden flag, a failed pre-flight and
    the approval gate still stand.
    The adapter is a `verification: probes` block, the fixture's or Copilot's or Antigravity's
    as shipped, whose result file under the sandbox ToolkitRoot reads fence-vs-allowlist so the
    verdict fails on that probe alone."""
    reqs = ("REQ-901", "REQ-902")
    if harness == "fake-exec-file":
        box = eh.probes_sandbox(tmp_path, monkeypatch, reqs=reqs)
        isolation = eh.ISOLATION_HELP
    else:
        box = eh.adapter_sandbox(tmp_path, harness, reqs=reqs)
        isolation = "".join("%s\n" % flag
                            for flag in box.adapter().block["config_isolation_help"])
    assert box.orch().preflight(box.reqs, harness=box.harness, shared=True).verdict.verified
    box.write_result(eh.with_reading(box.result, *UNVERIFYING_READING[harness]))
    orch = box.orch(ADLC_ALLOW_UNVERIFIED="1", ALLOW_UNVERIFIED="1",
                    ADLC_SPRINT_EXEC_ALLOW_UNVERIFIED="1")
    with pytest.raises(se.Refused, match="launch is refused.*fence-vs-allowlist"):
        box.start(orch=orch, shared=True)
    config = box.repo / ".adlc" / "config.yml"
    base = config.read_text()
    config.write_text(base + "    allow_unverified: true\n    allow-unverified: true\n")
    with pytest.raises(se.Refused, match="launch is refused.*fence-vs-allowlist"):
        box.start(shared=True)
    config.write_text(base)
    states = [box.repo / box.spec_dirs[req] / "pipeline-state.json" for req in box.reqs]
    for path in states:
        path.write_text(json.dumps({"allowUnverified": True, "allow_unverified": True}))
    with pytest.raises(se.Refused, match="launch is refused.*fence-vs-allowlist"):
        box.start(shared=True)
    for path in states:
        path.unlink()
    assert not box.launches() and not box.argvs()
    parser = se._parser()
    assert parser.parse_args(["run", "REQ-901", "--allow-unverified"]).allow_unverified is True
    assert parser.parse_args(["run", "REQ-901"]).allow_unverified is False
    for argv in (["approve", "REQ-901", "--allow-unverified"], ["resume", "--allow-unverified"]):
        with pytest.raises(SystemExit):
            parser.parse_args(argv)
    # An `answer` takes its own, for its own relaunch alone (BR-18;
    # test_allow_unverified_on_answer_is_the_answering_invocations).
    assert parser.parse_args(["answer", "REQ-901", "--allow-unverified"]).allow_unverified
    # Passed on the command line, it bypasses nothing else.
    with pytest.raises(se.Refused, match="--yolo"):
        box.start(shared=True, flags=["--yolo"], allow_unverified=True)
    # A help that lists every isolation flag but the last.
    box.write_scenario(help="".join(isolation.splitlines(True)[:-1]))
    with pytest.raises(se.Refused, match="config-isolation flags"):
        box.start(shared=True, allow_unverified=True)
    box.write_scenario(help=isolation)
    assert not box.launches() and not box.argvs()
    orch = box.go(shared=True, allow_unverified=True)
    text = box.out.getvalue()
    for req in box.reqs:
        assert ("WARNING: --allow-unverified: %s launch on harness %s, which is "
                "UNVERIFIED: fence-vs-allowlist\n" % (req, harness)) in text
        run = orch.runs[req]
        # The approval gate stands: the run halts there and nothing merges.
        assert run.status == "awaiting_approval"
        [entry] = run.ledger().read()["plan"]["allowUnverified"]
        assert entry["invocation"] == orch.invocation and entry["launch"] == "launch"
        assert entry["unverified"] == ["fence-vs-allowlist"]
    assert text.count("WARNING: --allow-unverified:") == 2
    orch.drain()
    assert not box.calls("pr_merge")


def test_recorded_block_launches_under_another_version_and_says_so(box):
    """BR-1: the BR-11 gate, version equality included, is on the probed harnesses. Claude's
    `recorded` block launches under a binary reporting another version, with no
    --allow-unverified, and the pre-flight prints the difference once."""
    import harness_adapter as ha
    declared = ha.load_adapter(os.path.join(eh.TOOLKIT, "harness", "claude.yml"),
                               toolkit=eh.TOOLKIT)["exec"]["harness_version"]
    box.write_scenario(version=UPGRADED)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    text = box.out.getvalue()
    line = ("NOTE: harness claude: recorded for %s, installed reports '%s'; verification: "
            "recorded, so the launch goes on\n" % (declared, UPGRADED))
    assert text.count(line) == 1 and text.count("NOTE: harness") == 1, text
    assert "--allow-unverified" not in text
    assert orch.verdicts["claude"].verified and orch.verdicts["claude"].notes
    assert "allowUnverified" not in run.doc
    assert run.ledger().read()["plan"]["allowUnverified"] == []
    assert box.approve(orch) == "approved"
    assert run.status == "merged" and run.read_primary_state()["closeOut"]["status"] == "ok"


def test_hand_set_status_without_a_result_file_refuses_launch(tmp_path, monkeypatch):
    """REQ-662 AC-11: a `verification: probes` block whose yml says `status: verified`, with
    no result file under ToolkitRoot, is unverified, and nothing launches."""
    import exec_verify as ev
    import harness_adapter as ha
    path = eh.codex_shaped_adapter(tmp_path / "adapter")
    version = ha.load_adapter(path, toolkit=eh.TOOLKIT)["exec"]["harness_version"]
    text = open(path, encoding="utf-8").read()
    old = "  verification: recorded\n"
    assert text.count(old) == 1
    text = text.replace(old, '  verification: probes\n  probes:\n    - id: stdin-prompt\n'
                        '      ran_at: "2026-11-17T00:00:00Z"\n      harness_version: "%s"\n'
                        '      status: pass\n' % version)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    adapter = eh.use_adapter(monkeypatch, path)
    assert adapter.block["status"] == "verified" and adapter.block["verification"] == "probes"
    assert not os.path.exists(ev.result_path(adapter, eh.TOOLKIT))
    box = eh.Sandbox(tmp_path, harness="fake-exec-file", adapter_path=path)
    with pytest.raises(se.Refused, match="unverified.*result-file"):
        box.start(shared=True)
    assert not box.launches()


def test_each_launch_rechecks_the_verdict(tmp_path, monkeypatch):
    """A verdict that changes between the pre-flight and the spawn starts nothing: the result
    file is read again at every launch."""
    box = eh.probes_sandbox(tmp_path, monkeypatch)
    orch = box.orch()
    batch = orch.preflight(box.reqs, harness=box.harness, shared=True)
    assert batch.verdict.verified and batch.allow_unverified is False
    box.write_result(eh.with_reading(box.result, "stdin-prompt/without-prompt-flag", "fail"))
    orch.launch_batch(box.reqs, batch)
    run = orch.runs["REQ-901"]
    assert run.status == "failed" and not orch.children
    assert not box.launches()
    assert "stdin-prompt" in json.dumps(run.read_primary_state()["notes"])


# ---- REQ-662 BR-3 / BR-4: the fidelity and deny pre-flight -----------------------------------
TEMPLATE = os.path.join(eh.TOOLKIT, "templates", "permissions.yml")


def _template(box, *routine):
    """The sandbox ToolkitRoot's templates/permissions.yml: this toolkit's, with ``routine``
    added as one routine entry. A routine command that extends a deny-tier spelling leaves that
    deny one the harness cannot tell apart from an allow, so it is deny_unsupported."""
    text = open(TEMPLATE, encoding="utf-8").read()
    if routine:
        entry = ("  - id: fixture.extends\n    tier: routine\n    note: a test entry\n"
                 "    commands:\n" + "".join("      - [%s]\n" % ", ".join(c) for c in routine))
        assert text.count("  - id: shell.pwd\n") == 1
        text = text.replace("  - id: shell.pwd\n", entry + "  - id: shell.pwd\n")
    with open(os.path.join(box.toolkit, "templates", "permissions.yml"), "w",
              encoding="utf-8") as fh:
        fh.write(text)


def _rewritten(box, monkeypatch, tmp_path, old, new):
    """The sandbox's adapter with ``old`` replaced by ``new``, loaded in its place."""
    text = open(box.adapter_path, encoding="utf-8").read()
    assert text.count(old) == 1, old
    directory = tmp_path / ("adapter-%d" % len(list(tmp_path.glob("adapter-*"))))
    directory.mkdir()
    path = directory / "fake-exec-file.yml"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return eh.use_adapter(monkeypatch, str(path), box.toolkit)


def _said_since(box, mark):
    return box.out.getvalue()[mark:]


def test_undeclared_exec_loss_refuses_the_preflight(tmp_path, monkeypatch):
    """BR-3, AC-4: the run's allowlist-fidelity findings at `exec` are compared with
    `accepted_fidelity`. Every loss declared, the pre-flight passes (the must-not-refuse case)
    and each run's log carries the report, where `fence.partial-source` reads `inexpressible`.
    One loss undeclared refuses the run, and so does a `widened` verdict declared for the fence,
    which is a loss and not the expected finding."""
    box = eh.probes_sandbox(tmp_path, monkeypatch)
    batch = box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    assert batch.fidelity and not [ln for ln in batch.fidelity if "undeclared" in ln]
    [fence] = [ln for ln in batch.fidelity if "fence.partial-source" in ln]
    assert " inexpressible — runner: " in fence
    assert batch.exec_files is None    # both tiers are flags on this adapter
    line = '  "git.write:git push": {exec: "inexpressible"}\n'
    _rewritten(box, monkeypatch, tmp_path, line, "")
    with pytest.raises(se.Refused, match=r"accepted_fidelity does not declare at exec: "
                                         r".*git\.write \[git push\] inexpressible"):
        box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    _rewritten(box, monkeypatch, tmp_path, "fence.partial-source: {project: inexpressible, "
               "exec: inexpressible}", 'fence.partial-source: {project: inexpressible, exec: '
               '"widened:if [ -f .adlc/partials/"}')
    with pytest.raises(se.Refused, match=r"accepted_fidelity.*fence\.partial-source"):
        box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    assert not box.launches()
    eh.use_adapter(monkeypatch, box.adapter_path, box.toolkit)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    [row] = [r for r in box.log(run) if r["kind"] == "fidelity_report"]
    assert row["argv"] == batch.fidelity
    assert not [r for r in box.log(run) if r["kind"] == "deny_unsupported"]
    assert "deny_unsupported" not in box.out.getvalue()


def test_deny_unsupported_preflight(tmp_path, monkeypatch):
    """BR-4, AC-14, AC-16: a deny-tier entry the harness cannot spell is `deny_unsupported`:
    a loud pre-flight line always, and in each run's log. One that is a local destructive move
    (`reset --hard`, `clean -f`, `branch -D`, `rm`, `release`) refuses the run. A
    non-destructive one refuses only when `require_branch_protection` is set and the branch is
    not `protected`, --allow-unprotected or not; with protection, or with the setting off, the
    run goes on."""
    box = eh.probes_sandbox(tmp_path, monkeypatch)
    for routine, command in ((["git", "reset", "--hard", "HEAD"], "git reset --hard"),
                             (["git", "clean", "-f", "build"], "git clean -f"),
                             (["git", "branch", "-D", "old"], "git branch -D"),
                             (["rm", "-rf", "build"], "rm -rf"),
                             (["gh", "release", "list"], "gh release")):
        _template(box, routine)
        mark = len(box.out.getvalue())
        with pytest.raises(se.Refused, match="local destructive move `%s`" % command):
            box.orch().preflight(box.reqs, harness=box.harness, shared=True)
        said = _said_since(box, mark)
        assert said.count("WARNING: deny_unsupported:") == 1, said
        assert ("WARNING: deny_unsupported: harness fake-exec-file has no deny for `%s` (" %
                command) in said and "a local destructive move" in said
    # A non-destructive entry: `terraform apply` is not on BR-4's list of local destructive
    # moves, so branch protection decides.
    _template(box, ["terraform", "apply", "-help"])
    unprotected = {"ADLC_FORGE_MOCK_SCENARIO": "protection-no-pr"}
    for allow_unprotected in (False, True):
        with pytest.raises(se.Refused, match="require_branch_protection is set.*unprotected.*"
                                             "does not cover a deny_unsupported entry"):
            box.orch(**unprotected).preflight(box.reqs, harness=box.harness, shared=True,
                                              allow_unprotected=allow_unprotected)
    config = box.repo / ".adlc" / "config.yml"
    base = config.read_text()
    config.write_text(base + "    require_branch_protection: false\n")
    batch = box.orch(**unprotected).preflight(box.reqs, harness=box.harness, shared=True)
    assert [(i.entry, i.command, i.destructive) for i in batch.deny_unsupported] == [
        ("terraform", "terraform apply", False)]
    config.write_text(base)
    assert not box.launches()
    mark = len(box.out.getvalue())
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    said = _said_since(box, mark)
    assert ("WARNING: deny_unsupported: harness fake-exec-file has no deny for `terraform apply` "
            "(terraform): its prefix spelling `terraform apply` would also match routine "
            "`terraform apply -help`\n") in said
    rows = [r["argv"] for r in box.log(run) if r["kind"] == "deny_unsupported"]
    assert [row[:2] for row in rows] == [["terraform", "terraform apply"]]
    assert box.launches()


def test_allow_unverified_treats_the_deny_tier_as_unsupported(tmp_path, monkeypatch):
    """BR-4, AC-16: under --allow-unverified with `ask-tier-deny` not `pass`, every deny-tier and
    engine_deny entry is listed as `deny_unsupported` and the run is refused. With
    `ask-tier-deny` passing, an adapter unverified for another reason launches under the flag
    with no deny_unsupported entry (the must-not-fire case)."""
    import harness_adapter as ha
    box = eh.probes_sandbox(tmp_path, monkeypatch)
    perms = ha.load_permissions(TEMPLATE)
    every = [" ".join(c) for e in perms["entries"] if e["tier"] == "deny" for c in e["commands"]]
    loaded = ha.load_adapter(box.adapter_path, toolkit=eh.TOOLKIT)
    every += [" ".join(c) for c in loaded["exec"]["engine_deny"]]
    for reading in ("fail", "unknown"):
        box.write_result(eh.with_reading(box.result, "ask-tier-deny", reading))
        with pytest.raises(se.Refused, match="unverified.*ask-tier-deny"):
            box.orch().preflight(box.reqs, harness=box.harness, shared=True)
        mark = len(box.out.getvalue())
        with pytest.raises(se.Refused, match="every deny-tier entry is deny_unsupported "
                                             r"\(--allow-unverified, and ask-tier-deny reads %s"
                                             % reading):
            box.orch().preflight(box.reqs, harness=box.harness, shared=True,
                                 allow_unverified=True)
        said = _said_since(box, mark)
        assert said.count("WARNING: deny_unsupported:") == len(set(every))
        for command in every:
            assert "has no deny for `%s` (" % command in said, command
    box.write_result(eh.with_reading(box.result, "fence-vs-allowlist/runner-prefix", "fail"))
    mark = len(box.out.getvalue())
    batch = box.orch().preflight(box.reqs, harness=box.harness, shared=True,
                                 allow_unverified=True)
    assert not batch.verdict.verified and batch.deny_unsupported == []
    assert "deny_unsupported" not in _said_since(box, mark)
    assert not box.launches()


def test_unspellable_engine_deny_is_deny_unsupported(tmp_path, monkeypatch):
    """AC-21, BR-4: an `engine_deny` entry the harness cannot spell apart from a routine allow
    raises `deny_unsupported`, a loud line and a row in the run's log, never a silent allow.
    It is not a local destructive move and the branch is protected, so the run goes on."""
    box = eh.probes_sandbox(tmp_path, monkeypatch)
    old = "    - [adlc, sprint-exec, run]\n"
    _rewritten(box, monkeypatch, tmp_path, old, old + "    - [gcloud, run]\n")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    assert ("WARNING: deny_unsupported: harness fake-exec-file has no deny for `gcloud run` "
            "(exec.engine_deny): its prefix spelling `gcloud run` would also match routine "
            "`gcloud run services list`\n") in box.out.getvalue()
    rows = [r["argv"] for r in box.log(run) if r["kind"] == "deny_unsupported"]
    assert [row[:2] for row in rows] == [["exec.engine_deny", "gcloud run"]]
    # Neither tier carries it: the routine allow it would shadow is the only `gcloud run`.
    argv = box.launches()[0]["argv"]
    assert [tok for tok in argv if "gcloud run" in tok] == ["Bash(gcloud run services list:*)"]


# ---- REQ-662 BR-4, BR-15, AC-25: rule files and config surfaces at launch, exit, halt, resume ---
def _flip(text):
    """``text`` with one byte changed."""
    i = len(text) // 2
    return text[:i] + ("x" if text[i] != "x" else "y") + text[i + 1:]


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _saw(box, req="REQ-901"):
    """What each launch of ``req`` found at the paths its scenario's ``saw`` names."""
    path = box.home / ("saw-%s.jsonl" % req)
    return [json.loads(ln)["saw"] for ln in path.read_text().splitlines()] if path.exists() else []


def _rows(box, run, kind, path=None):
    return [e for e in eh.events(box, run, kind) if path is None or e["path"] == path]


def test_mutated_rule_file_is_rerendered(tmp_path, monkeypatch):
    """BR-4, AC-4: a rendered rule file one byte off is caught by its whole-file checksum at
    the next launch and at the next resume. Each logs `rule_file_rerendered` with
    `checksum_matched: false`, and the harness starts on a file byte-equal to a fresh render.
    A launch over an untouched render logs `checksum_matched: true`, and the untouched run
    reports no config_surface_violation at exit, at the halt or at the close-out (the
    must-not-fire case)."""
    box = eh.file_sandbox(tmp_path, monkeypatch)
    fresh = eh.fresh_files(box).rule_file
    close_fresh = eh.fresh_files(box, "chore/REQ-901-close-out").rule_file
    # The project tracks the rule file one byte off: the first launch's working copy starts
    # from it, and so does the close-out's after the merge, because the run stages only `src`.
    tracked = _flip(fresh)
    eh.commit_on_main(box, {eh.FILE_RULE: tracked})
    box.req(status="blocked", claim="blocked", add=["src"], saw=[eh.FILE_RULE],
            blockers=[{"reason": "reflector-questions", "question": "which?"}],
            closeout={"saw": [eh.FILE_RULE], "add": [".adlc"]})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    rule = os.path.join(run.wc, eh.FILE_RULE)
    want = {"harness": "fake-exec-file", "path": eh.FILE_RULE, "checksum_matched": False,
            "expected": _sha(fresh), "found": _sha(tracked), "where": "launch"}
    assert _rows(box, run, "rule_file_rerendered", eh.FILE_RULE) == [want]
    assert open(rule, encoding="utf-8").read() == fresh
    assert _saw(box)[0][eh.FILE_RULE] == fresh
    # The test changes one byte of the rendered file; the next launch catches it.
    edited = _flip(fresh)
    with open(rule, "w", encoding="utf-8") as fh:
        fh.write(edited)
    box.req(files={"src/two.txt": "two\n"})
    box.answer(orch, "REQ-901", "go on")
    box.wait(orch)
    assert run.status == "blocked"
    rows = _rows(box, run, "rule_file_rerendered", eh.FILE_RULE)
    assert rows[1] == dict(want, found=_sha(edited))
    assert open(rule, encoding="utf-8").read() == fresh and _saw(box)[1][eh.FILE_RULE] == fresh
    # Untouched since: the checksum matches.
    box.req(status="awaiting_approval", claim="awaiting_approval", blockers=None,
            files={"src/three.txt": "three\n"})
    box.answer(orch, "REQ-901", "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval"
    rows = _rows(box, run, "rule_file_rerendered", eh.FILE_RULE)
    assert rows[2] == dict(want, checksum_matched=True, found=_sha(fresh))
    # The resume: the close-out working copy holds the tracked file, one byte off.
    assert box.approve(orch) == "approved"
    assert run.read_primary_state()["closeOut"]["status"] == "ok"
    resumed = [r for r in _rows(box, run, "rule_file_rerendered", eh.FILE_RULE)
               if r["where"] == "resume"]
    assert resumed == [dict(want, where="resume", expected=_sha(close_fresh))]
    assert _saw(box)[-1][eh.FILE_RULE] == close_fresh
    assert box.launches()[-1]["opts"]["resume"] is True
    assert not eh.events(box, run, "config_surface_violation")
    assert "config_surface_violation" not in json.dumps(se.violations_of(run))


def test_surface_edited_mid_run_blocks_the_run(tmp_path, monkeypatch):
    """BR-15, AC-18: a fake that widens the rule file and drops a stray rules file into the
    directory surface mid-run is a `config_surface_violation` at exit, recorded once each, and
    the run is blocked with the Rule B reason, as any other exit-check violation blocks it,
    whatever the model wrote to state: this one wrote `awaiting_approval`, and it never halts.
    `rules_reload: unknown` reads as `live`. The operator relaunches through `answer`, which
    repairs both before the harness starts (`rule_file_rerendered`, false), and that run,
    leaving the surfaces alone, halts (the must-not-refuse case) with nothing more reported. A
    file the fake did not touch is not reported."""
    box = eh.file_sandbox(tmp_path, monkeypatch)
    fresh = eh.fresh_files(box).rule_file
    widened = fresh + 'prefix_rule(pattern=["git", "push"], decision="allow")\n'
    stray = ".fake-exec-file/rules/zz-extra.rules"
    edit = {eh.FILE_RULE: widened, stray: 'prefix_rule(pattern=["rm"], decision="allow")\n'}
    box.req(add=["src"], surface_writes=edit)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    assert not run.ledger().exists() and "REQ-901" not in orch.tokens
    seen = eh.events(box, run, "config_surface_violation")
    assert [(v["path"], v["where"], v["expected"], v["found"]) for v in seen] == [
        (eh.FILE_RULE, "exit", _sha(fresh), _sha(widened)),
        (stray, "exit", None, _sha(edit[stray]))]
    assert all(v["rules_reload"] == "unknown" and v["effective_mid_run"] for v in seen)
    violations = se.violations_of(run)
    assert len(violations) == 2 and all(
        v.startswith("config_surface_violation at exit: ") and "may have taken effect mid-run"
        in v for v in violations)
    [blocker] = run.read_primary_state()["blockers"]
    assert blocker["reason"] == "%s: %s" % (se.PROTOCOL, "; ".join(violations))
    # The relaunch repairs both before the harness starts, and that run halts.
    box.req(surface_writes={}, files={"src/two.txt": "two\n"}, saw=[eh.FILE_RULE, stray])
    box.answer(orch, "REQ-901", "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval"
    repaired = [(r["path"], r["checksum_matched"], r["found"])
                for r in _rows(box, run, "rule_file_rerendered") if r["path"] in edit]
    assert repaired[-2:] == [(eh.FILE_RULE, False, _sha(widened)),
                             (stray, False, _sha(edit[stray]))]
    assert _saw(box)[-1] == {eh.FILE_RULE: fresh, stray: None}
    assert eh.events(box, run, "config_surface_violation") == seen
    assert len(se.violations_of(run)) == 2
    assert eh.FILE_CONFIG not in json.dumps(eh.events(box, run, "config_surface_violation"))


def test_prompt_delivery_renders_the_hook_file_absent(tmp_path, monkeypatch):
    """AC-25, BR-15: under `context_delivery: prompt` the harness's hook file is a surface
    rendered absent. A project that commits one has it removed from the working copy before the
    launch, so the harness starts with no hook file, and the run that leaves it alone reports
    nothing and halts (the must-not-fire case). A hook file the fake writes mid-run is a
    `config_surface_violation` at exit, and that run is blocked. The prompt begins with ETHOS,
    and no engine write touches the hook-review table in the user config."""
    box = eh.file_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    hooks = '{"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "x"}]}]}}\n'
    eh.commit_on_main(box, {eh.FILE_HOOKS: hooks})
    user = box.home / eh.FILE_USER_CONFIG
    user.parent.mkdir(parents=True)
    review = ('model = "fake-mid-1"\n\n[hooks.state."/elsewhere/.fake-exec-file/hooks.json:x"]\n'
              'trusted_hash = "sha256:abc"\n')
    user.write_text(review, encoding="utf-8")
    for req in ("REQ-901", "REQ-902"):
        box.req(req, add=["src"], saw=[eh.FILE_HOOKS])
    box.req("REQ-902", surface_writes={eh.FILE_HOOKS: hooks})
    orch = box.go(shared=True)
    for req, status in (("REQ-901", "awaiting_approval"), ("REQ-902", "blocked")):
        run = orch.runs[req]
        assert run.status == status, req
        assert _saw(box, req) == [{eh.FILE_HOOKS: None}]
        [row] = _rows(box, run, "rule_file_rerendered", eh.FILE_HOOKS)
        assert row == {"harness": "fake-exec-file", "path": eh.FILE_HOOKS,
                       "checksum_matched": False, "expected": None, "found": _sha(hooks),
                       "where": "launch"}
        prompt = open(run.file(run.exec["promptPath"]), encoding="utf-8").read()
        assert prompt.startswith(ep.ethos_text(box.toolkit, str(box.repo)).rstrip("\n"))
    quiet = orch.runs["REQ-901"]
    assert not eh.events(box, quiet, "config_surface_violation")
    assert not os.path.lexists(os.path.join(quiet.wc, eh.FILE_HOOKS))
    loud = orch.runs["REQ-902"]
    assert [(v["path"], v["where"], v["expected"], v["found"])
            for v in eh.events(box, loud, "config_surface_violation")] == [
        (eh.FILE_HOOKS, "exit", None, _sha(hooks))]
    assert se.PROTOCOL in json.dumps(loud.read_primary_state()["blockers"])
    assert user.read_text(encoding="utf-8") == review


def test_a_flags_adapter_writes_no_surface(box):
    """BR-1: claude renders both tiers as flags and declares no config surface, no rule file
    and no user policy file, so the engine writes nothing into its working copy or its user
    folder, keeps no surface manifest and logs none of REQ-662 ADR-4's events. The one file it
    writes on every adapter is the scratch folder's ignore file (BUG-304), which git ignores."""
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    assert "surfaces" not in run.doc and "policyManifest" not in run.doc
    kinds = {r["kind"] for r in box.log(run)}
    assert not kinds & {"rule_file_rerendered", "config_surface_violation", "adapter_refused"}
    tracked = set(eh.git(run.wc, "ls-files").splitlines())
    untracked = eh.git(run.wc, "status", "--porcelain", "--ignored", "--untracked-files=all")
    assert {ln[3:] for ln in untracked.splitlines()} <= {
        ".adlc/specs/REQ-901-thing/pipeline-state.json", ".adlc-scratch/.gitignore"}, untracked
    assert "!! .adlc-scratch/.gitignore" in untracked.splitlines(), untracked
    assert "src/REQ-901.txt" in tracked


# ---- review fixes, 2026-11-18: a harness that cannot start, failed revokes, the trust file ----
def test_a_harness_that_cannot_start_ends_its_run_and_revokes(tmp_path, monkeypatch):
    """REQ-662 BR-5: a harness binary removed, or no longer executable, after the pre-flight
    makes `Popen` raise `OSError` once trust is granted. That REQ ends failed (setup-error)
    naming why, its trust revoked and its render restored, and the supervisor goes on: the
    batch's other REQ launches and halts. The user config ends byte-identical."""
    box = eh.trust_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    for req in box.reqs:
        box.req(req, add=["src"])
    orch = box.orch()
    batch = orch.preflight(box.reqs, harness=box.harness, shared=True)
    eh.popen_fails(monkeypatch, batch.binary,
                   lambda argv, env: env.get("ADLC_EXEC_RUN") == "REQ-901")
    orch.launch_batch(box.reqs, batch)
    gone, other = orch.runs["REQ-901"], orch.runs["REQ-902"]
    assert gone.status == "failed" and "REQ-901" not in orch.children
    assert "REQ-902" in orch.children and not box.launches("REQ-901")
    notes = json.dumps(gone.read_primary_state()["notes"])
    assert "could not be started" in notes and "No such file or directory" in notes, notes
    assert gone.doc["trustGrants"] == {} and gone.exec["trustRevokedAt"]
    assert [e["status"] for e in eh.events(box, gone, "trust_revoked")] == [et.REVOKED]
    assert eh.events(box, gone, "exec_paths_restored")
    assert not os.path.lexists(os.path.join(gone.wc, eh.FILE_RULE))
    box.wait(orch)
    assert other.status == "awaiting_approval"
    assert eh.read_text(box.user_config) == eh.USER_CONFIG


def test_a_revoke_that_fails_is_kept_and_swept_at_the_next_preflight(tmp_path, monkeypatch):
    """REQ-662 BR-5: a revoke that cannot read the user config (an `OSError`, here a permission
    error) keeps the grant recorded, with a note and a dashboard line, and the supervisor goes
    on. Nothing in a run that ended retries it, so the next pre-flight on the same user config
    sweeps the grants of runs that ended (failed, rejected, blocked, merged) and that no live
    supervisor holds, logging each: the block is gone. The sweep never touches the grant of a
    run still at work, which keeps its block until its own exit."""
    box = eh.trust_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902", "REQ-903"))
    for req in box.reqs:
        box.req(req, add=["src"])
    box.req("REQ-901", exit_early=1, text="it broke")
    box.req("REQ-903", sleep_first=60)
    real = et.revoke
    failed = []
    unreadable = [True]

    def fails_while_unreadable(grant, *args, **kw):
        if unreadable[0]:
            failed.append(grant.path)
            raise PermissionError(13, "Permission denied", grant.config)
        return real(grant, *args, **kw)

    monkeypatch.setattr(et, "revoke", fails_while_unreadable)
    stale = box.go(["REQ-901"], shared=True).runs["REQ-901"]
    unreadable[0] = False
    assert stale.status == "failed" and failed
    assert set(failed) == {os.path.realpath(stale.wc)}
    assert list(stale.doc["trustGrants"]) == [stale.wc] and not stale.exec["trustRevokedAt"]
    assert "did not finish" in json.dumps(stale.doc["notes"])
    assert "Permission denied" in json.dumps(stale.doc["notes"])
    assert "trust revoke for %s did not finish" % stale.wc in box.out.getvalue()
    assert _trust_block(box, "REQ-901") in eh.read_text(box.user_config)
    # A run at work under a supervisor of its own: its grant is in place.
    busy = box.start(["REQ-903"], shared=True)
    assert _trust_block(box, "REQ-903") in eh.read_text(box.user_config)
    later = box.go(["REQ-902"], shared=True)
    assert later.runs["REQ-902"].status == "awaiting_approval"
    swept = se.Run.load(stale.path)
    assert swept.doc["trustGrants"] == {} and swept.exec["trustRevokedAt"]
    [event] = [e for e in eh.events(box, swept, "trust_revoked") if e.get("sweep")]
    assert event["status"] == et.REVOKED and event["path"] == os.path.realpath(stale.wc)
    assert "swept the trust grant REQ-901 left for %s" % stale.wc in box.out.getvalue()
    text = eh.read_text(box.user_config)
    assert _trust_block(box, "REQ-901") not in text and _trust_block(box, "REQ-903") in text
    assert busy.runs["REQ-903"].doc["trustGrants"]
    busy.abort("REQ-903", by="operator")
    assert eh.read_text(box.user_config) == eh.USER_CONFIG


def test_the_grant_keeps_the_harness_from_trusting_the_repo_itself(tmp_path, monkeypatch):
    """REQ-662 BR-5 (`codex-exec-manual.md`, fact 2): the fake does with trust what `codex exec`
    does: at a launch no `[projects."…"]` entry covers, it appends one for the main
    repository's root and leaves it there. With the engine's grant for the working copy in
    place it writes nothing, and the user config ends byte-identical with no
    `trust_file_changed` event (the must-not-fire case). The same sandbox on `trust_grant:
    none` leaves that entry behind, and the engine says so after the run: a
    `trust_file_changed` event and a note naming the table. It is a warning, and refuses
    nothing: the run halts."""
    (tmp_path / "grant").mkdir()
    box = eh.trust_sandbox(tmp_path / "grant", monkeypatch)
    box.req(add=["src"], trust_itself=eh.FILE_USER_CONFIG)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval" and box.launches()
    assert eh.read_text(box.user_config) == eh.USER_CONFIG
    orch.reject("REQ-901", "enough", decided_by="operator")
    assert eh.read_text(box.user_config) == eh.USER_CONFIG
    assert not eh.events(box, run, "trust_file_changed")
    (tmp_path / "none").mkdir()
    box = eh.file_sandbox(tmp_path / "none", monkeypatch)
    config = box.home / eh.FILE_USER_CONFIG
    config.parent.mkdir(parents=True)
    config.write_text(eh.USER_CONFIG, encoding="utf-8")
    box.req(add=["src"], trust_itself=eh.FILE_USER_CONFIG)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    root = os.path.realpath(str(box.repo))
    table = '[projects."%s"]' % root
    assert eh.read_text(config) == eh.USER_CONFIG + "\n" + table + '\ntrust_level = "trusted"\n'
    [changed] = eh.events(box, run, "trust_file_changed")
    assert changed["config"] == str(config) and changed["added"] == [root]
    assert changed["before"] != changed["after"]
    assert any(table in note for note in run.doc["notes"]), run.doc["notes"]
    assert table in "\n".join(se.render_row(run))


def test_a_policy_folder_change_marks_the_engines_record(tmp_path, monkeypatch):
    """REQ-662 BR-4: a file the fake writes into the user policy folder mid-run is found at
    exit, blocks the run, and marks the engine's record of the folder violated, naming the
    file, so the next pre-flight refuses until `adlc harness install --exec` records the folder
    again. A change found before a relaunch refuses that relaunch and marks nothing: only the
    check when a harness exits marks the record."""
    box = eh.file_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    adapter = box.adapter()
    planted = str(box.home / eh.FILE_POLICY_DIR / "fake.rules")
    rule = 'prefix_rule(pattern=["git", "push"], decision="allow")\n'
    box.req("REQ-901", add=["src"], surface_writes={planted: rule})
    run = box.go(["REQ-901"], shared=True).runs["REQ-901"]
    assert run.status == "blocked"
    assert esf.read_record(adapter, box.environ)["violated"] == [planted]
    with pytest.raises(se.Refused, match="changed during an exec run"):
        box.orch().preflight(["REQ-902"], harness=box.harness, shared=True)
    os.unlink(planted)
    esf.install_policy_file(adapter, box.environ, eh.fresh_files(box).user_policy_file)
    box.req("REQ-902", add=["src"], status="blocked", claim="blocked",
            blockers=[{"reason": "reflector-questions", "question": "which?"}])
    orch = box.go(["REQ-902"], shared=True)
    assert orch.runs["REQ-902"].status == "blocked"
    assert "violated" not in esf.read_record(adapter, box.environ)
    with open(planted, "w", encoding="utf-8") as fh:
        fh.write(rule)
    with pytest.raises(se.Refused, match="the launch is refused"):
        box.answer(orch, "REQ-902", "go on")
    assert "violated" not in esf.read_record(adapter, box.environ)
    assert len(box.launches("REQ-902")) == 1


def test_hide_saves_the_run_record_before_each_git_write(tmp_path, monkeypatch):
    """REQ-662 BR-17: the hiding saves the run record before each git write it makes (the
    skip-worktree marks, the working copy's core.excludesFile), so a supervisor killed just
    after one leaves a record that names it, and the next supervisor's restore undoes it."""
    box = eh.file_sandbox(tmp_path, monkeypatch)
    eh.commit_on_main(box, {eh.FILE_CONFIG: 'model = "operator"\n'})
    real = esf._git

    def killed_after_the_mark(gbox, repo, args, what, cwd=None, ok=(0,)):
        res = real(gbox, repo, args, what, cwd=cwd, ok=ok)
        if list(args[:2]) == ["update-index", "--skip-worktree"]:
            raise KeyboardInterrupt("the supervisor is killed after the mark")
        return res

    with monkeypatch.context() as patch:
        patch.setattr(esf, "_git", killed_after_the_mark)
        with pytest.raises(KeyboardInterrupt):
            box.start(shared=True)
    doc = se.Run.load(el.find_run(os.path.realpath(str(box.repo)), "REQ-901",
                                  box.environ)).doc
    wc = doc["repos"]["widgets"]["workingCopy"]
    record = doc["hidden"][wc]
    assert record["skipWorktree"] == [eh.FILE_CONFIG]
    assert record["launchBlobs"][eh.FILE_CONFIG]["oid"]
    assert eh.git(wc, "ls-files", "-t", "--", eh.FILE_CONFIG).split() == ["S", eh.FILE_CONFIG]
    later = box.orch()
    later.resume()
    later.poll_once()
    assert later.runs["REQ-901"].status == "failed"
    assert eh.git(wc, "ls-files", "-t", "--", eh.FILE_CONFIG).split() == ["H", eh.FILE_CONFIG]


def test_an_operators_worktree_config_is_carried_past_the_engines_write(tmp_path, monkeypatch):
    """REQ-662 BR-17, REQ-659 BR-23 b: a working copy that exists before its run, with a
    `config.worktree` holding a key of the operator's, is reused, so the engine's
    `core.excludesFile` write into that file changes the common gitdir's checksum set, which
    counts the file. Every box of the orchestrator's runs is carried past that write, each
    compared as it checks, so neither the run nor the other one on the repository reads the
    engine's own write as a violation, and both halt."""
    box = eh.file_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    eh.git(box.repo, "config", "--local", "extensions.worktreeConfig", "true")
    wc = os.path.join(os.path.realpath(str(box.repo)), ".worktrees", "REQ-901")
    eh.git(box.repo, "worktree", "add", "-q", "-b", "feat/REQ-901-thing", wc, "origin/main")
    eh.git(wc, "config", "--worktree", "adlc.operator", "kept")
    for req in box.reqs:
        box.req(req, add=["src"])
    orch = box.go(shared=True)
    for req in box.reqs:
        run = orch.runs[req]
        assert run.status == "awaiting_approval", (req, se.violations_of(run))
        assert not [v for v in se.violations_of(run) if "gitdir" in v], req
    assert eh.git(wc, "config", "--worktree", "--get", "adlc.operator").strip() == "kept"
    assert orch.runs["REQ-901"].wc == wc


def test_a_survivor_halts_past_another_runs_cleanup_and_abort(tmp_path, monkeypatch):
    """REQ-662 BR-17, REQ-659 BR-23 b: REQs in one repository on a file-rendering adapter.
    While one is still at work, another halts, is approved, merges and is cleaned up (its
    working copy and its `config.worktree` removed), and a third is aborted (its
    `core.excludesFile` unset). The survivor halts, with no "common gitdir checksum mismatch".
    A change to the common gitdir the engine did not make, a model's own key in its working
    copy's `config.worktree`, still reads as a violation and blocks that run."""
    box = eh.file_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902", "REQ-903",
                                                       "REQ-904"))
    go = tmp_path / "go-901"
    box.req("REQ-901", add=["src"], wait_for=str(go))
    box.req("REQ-902", add=["src"], closeout={"add": [".adlc"]})
    box.req("REQ-903", add=["src"], sleep_first=60)
    orch = box.start(["REQ-901", "REQ-902", "REQ-903"], shared=True)
    survivor, merged, aborted = (orch.runs[r] for r in ("REQ-901", "REQ-902", "REQ-903"))

    def halted():
        orch.poll_once()
        return merged.status == "awaiting_approval"

    eh.until(halted, what="REQ-902 to halt")
    assert box.approve(orch, "REQ-902") == "approved"
    assert merged.status == "merged" and not os.path.exists(merged.wc)
    eh.until(lambda: os.path.exists(aborted.wc_state_path()), what="REQ-903 to start")
    orch.abort("REQ-903", by="operator")
    assert aborted.status == "failed"
    assert survivor.status == "running" and "REQ-901" in orch.children
    go.write_text("go\n")
    box.wait(orch)
    assert survivor.status == "awaiting_approval", se.violations_of(survivor)
    assert not [v for v in se.violations_of(survivor) if "gitdir" in v]
    box.req("REQ-904", add=["src"], commands=["git config --worktree adlc.model mine"])
    model = box.go(["REQ-904"], shared=True).runs["REQ-904"]
    assert model.status == "blocked"
    assert any("common gitdir checksum mismatch" in v and "config.worktree" in v
               for v in se.violations_of(model)), se.violations_of(model)


def test_abort_revokes_a_real_trust_grant(tmp_path, monkeypatch):
    """REQ-662 BR-5, BR-20: an abort of a harness at work on a `user-config-entry` adapter
    revokes its grant: no grant is recorded and the user config is byte-identical."""
    box = eh.trust_sandbox(tmp_path, monkeypatch)
    box.req(add=["src"], sleep_first=60)
    orch = box.start(shared=True)
    run = orch.runs["REQ-901"]
    eh.until(lambda: os.path.exists(run.wc_state_path()), what="the harness to start")
    assert _trust_block(box, "REQ-901") in eh.read_text(box.user_config)
    orch.abort("REQ-901", by="operator")
    assert run.status == "failed" and run.doc["trustGrants"] == {}
    assert run.exec["trustRevokedAt"]
    assert eh.read_text(box.user_config) == eh.USER_CONFIG


# ---- review fixes, 2026-11-18: the pre-flight's refusals ---------------------------------------
def test_context_delivery_hooks_is_refused_at_the_preflight(tmp_path, monkeypatch):
    """REQ-662 BR-11: `context_delivery: hooks` has no engine arm yet. The prompt carries ETHOS
    on every launch and the engine renders no session-start hook, so a `hooks` block would
    change nothing it says it does: it is refused at the pre-flight, as a `working_copy` or a
    `trust_grant` with no arm is, before anything is prepared."""
    box = eh.file_sandbox(tmp_path, monkeypatch, result="hooks-pass", context_delivery="hooks")
    assert box.adapter().block["context_delivery"] == "hooks"
    with pytest.raises(se.Refused) as info:
        box.start(shared=True)
    assert str(info.value).startswith(
        "exec.context_delivery hooks has no engine arm yet (REQ-662)")
    assert not box.argvs() and el.run_dirs(box.environ) == []


def test_an_arm_the_engine_lacks_is_named(box, monkeypatch, tmp_path):
    """REQ-662: a `working_copy` strategy or a `trust_grant` the engine has no arm for refuses
    the pre-flight, saying so and naming the requirement that adds the arms."""
    assert not hasattr(ea, "SIBLING_REQ")
    for name in ("clone", "trust"):
        (tmp_path / name).mkdir()
    with monkeypatch.context() as patch:
        _adapter_with(patch, tmp_path / "clone", ("  working_copy: {strategy: worktree}\n",
                                                  "  working_copy: {strategy: clone}\n"))
        with pytest.raises(se.Refused) as info:
            box.start(shared=True)
    assert str(info.value) == "working_copy clone has no engine arm yet (REQ-662)"
    with monkeypatch.context() as patch:
        _adapter_with(patch, tmp_path / "trust", ("  trust_grant: none\n",
                                                  "  trust_grant: trusted-folders-file\n"))
        with pytest.raises(se.Refused) as info:
            box.start(shared=True)
    assert str(info.value) == ("exec.trust_grant trusted-folders-file has no engine arm yet "
                               "(REQ-662)")
    assert not box.argvs() and el.run_dirs(box.environ) == []


# ---- review fixes, 2026-11-18: branches no test reached ---------------------------------------
def test_an_exit_check_that_cannot_be_evaluated_fails_the_run(box, monkeypatch):
    """REQ-659: an exit check that cannot be evaluated (`GateError`) ends the run failed
    (setup-error), with the reason in its notes; it never halts."""
    def cannot(*_args, **_kw):
        raise se.eg.GateError("the exit checks cannot read origin")

    monkeypatch.setattr(se.eg, "exit_checks", cannot)
    run = box.go(shared=True).runs["REQ-901"]
    assert run.status == "failed" and not run.ledger().exists()
    assert "the exit checks cannot read origin" in json.dumps(run.doc["notes"])


def test_surfaces_that_cannot_be_verified_at_exit_block_the_run(tmp_path, monkeypatch):
    """REQ-662 BR-15: surfaces the exit check cannot verify (the manifest's walk refused) are a
    Rule B violation that blocks the run, as a change found there does: nothing shows the
    render is what the harness ran against."""
    box = eh.file_sandbox(tmp_path, monkeypatch)
    box.req(add=["src"])

    def refused(_root, _manifest):
        raise esf.SurfaceRefused("a component is a symlink")

    monkeypatch.setattr(esf, "verify", refused)
    run = box.go(shared=True).runs["REQ-901"]
    assert run.status == "blocked"
    text = ("config_surface_violation at exit: the surfaces could not be verified: a component "
            "is a symlink")
    assert se.violations_of(run) == [text]
    assert text in json.dumps(run.read_primary_state()["blockers"])


def test_an_allow_unverified_request_without_its_invocation_is_refused(box):
    """REQ-662 BR-18: an `answer` request that carries --allow-unverified without the
    invocation that received it is a bad request, refused before anything is relaunched."""
    box.req(status="blocked", claim="blocked",
            blockers=[{"reason": "reflector-questions", "question": "which?"}])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    for invocation in (None, {"id": "", "startedAt": "now"}, {"id": "x"},
                       {"id": "x", "startedAt": 7}):
        # With the run's answer token and the caller's pid, so the refusal is this one
        # (REQ-720 BR-5).
        request = {"op": "answer", "req": "REQ-901", "text": "go", "allowUnverified": True,
                   "invocation": invocation, "token": box.answer_token()}
        with pytest.raises(se.Refused, match="bad request: --allow-unverified without the "
                                             "invocation that received it"):
            orch.dispatch(request, os.getpid())
    assert run.status == "blocked" and len(box.argvs()) == 1


def test_the_fakes_event_types_are_the_real_captures(tmp_path):
    """REQ-662 ADR-10: every event type the jsonl fake prints, and every item type, is one the
    committed capture of a real `codex exec` launch holds, so the parser is never tested
    against a shape the harness does not print."""
    real = os.path.join(HERE, "fixtures", "exec-output", "codex-exec-launch.0.166.0.stdout.jsonl")
    with open(real, encoding="utf-8") as fh:
        captured = [json.loads(line) for line in fh if line.strip()]
    box = eh.Sandbox(tmp_path, harness="codex")
    box.req(exit_early=0, text="Done.", commands=["printf hi", "true"])
    res = _jsonl_fake(box, "exec", "--json", "--sandbox", "workspace-write", "-C",
                      str(box.repo), "-o", str(tmp_path / "last.txt"), prompt="x\n")
    assert res.returncode == 0, res.stderr
    ours = [json.loads(line) for line in res.stdout.splitlines()]
    assert ours and {e["type"] for e in ours} <= {e["type"] for e in captured}
    items = {e["item"]["type"] for e in ours if isinstance(e.get("item"), dict)}
    assert items and items <= {e["item"]["type"] for e in captured
                               if isinstance(e.get("item"), dict)}


# ---- confirmation pass, 2026-11-18: state files, the sweep, the supervisor's socket ----------
def test_a_state_file_nested_too_deep_or_too_large_is_not_read(tmp_path):
    """A working copy's pipeline-state.json is the model's. One nested past the JSON parser's
    recursion limit reads as unreadable, as one that does not parse does, and one over
    `exec_ledger.STATE_FILE_MAX_BYTES` is not parsed at all, so a state that says
    `awaiting_approval` under a large pad is not read. Each of those runs ends failed, and the
    supervisor goes on: the batch's other REQ halts."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902", "REQ-903"))
    rel = os.path.join(box.spec_dirs["REQ-901"], "pipeline-state.json")
    box.req("REQ-901", surface_writes={rel: "[" * 100000 + "]" * 100000})
    box.req("REQ-903", state_extra={"pad": "x" * 600000})
    orch = box.go(shared=True)
    deep, other, large = (orch.runs[r] for r in ("REQ-901", "REQ-902", "REQ-903"))
    assert other.status == "awaiting_approval"
    assert deep.status == "failed" and large.status == "failed"
    assert os.path.getsize(large.wc_state_path()) > el.STATE_FILE_MAX_BYTES
    assert not deep.ledger().exists() and not large.ledger().exists()


def _stale_grant(box, monkeypatch, req="REQ-901"):
    """``req`` run to failure on ``box`` while every trust revoke fails, so its grant stays
    recorded and its block stays in the user config. Returns ``(run, unreadable)``: set
    ``unreadable[0] = False`` to let revokes through again."""
    real = et.revoke
    unreadable = [True]

    def fails_while_unreadable(grant, *args, **kw):
        if unreadable[0]:
            raise PermissionError(13, "Permission denied", grant.config)
        return real(grant, *args, **kw)

    monkeypatch.setattr(et, "revoke", fails_while_unreadable)
    box.req(req, add=["src"], exit_early=1, text="it broke")
    stale = box.go([req], shared=True).runs[req]
    assert stale.status == "failed" and list(stale.doc["trustGrants"]) == [stale.wc]
    assert _trust_block(box, req) in eh.read_text(box.user_config)
    return stale, unreadable


def test_a_live_run_keeps_the_block_an_ended_runs_record_shares(tmp_path, monkeypatch):
    """REQ-662 BR-5: a new run of a REQ reuses its working copy path, so a block an ended run of
    it left (its revoke failed) is the one the new run's grant adopts. While the new run is at
    work, a sweep (here another batch's pre-flight on the same user config) leaves the ended
    run's record alone, because the live run records a grant for the same (config, working
    copy) pair, and revoking it would take out the block the live run relies on. Once the live
    run has ended, a sweep takes the record."""
    box = eh.trust_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    box.req("REQ-902", add=["src"])
    stale, unreadable = _stale_grant(box, monkeypatch)
    # A new run of REQ-901, at work in the same working copy. Its pre-flight's sweep cannot
    # revoke the ended run's grant either, so its own grant adopts that block.
    box.scenarios["REQ-901"] = {"add": ["src"], "sleep_first": 60}
    box.write_scenario()
    live = box.start(["REQ-901"], shared=True)
    fresh = live.runs["REQ-901"]
    block = _trust_block(box, "REQ-901")
    try:
        assert fresh.wc == stale.wc and fresh.status == "running"
        [granted] = eh.events(box, fresh, "trust_granted")
        assert granted["adopted"] is True and list(fresh.doc["trustGrants"]) == [fresh.wc]
        unreadable[0] = False
        other = box.go(["REQ-902"], shared=True).runs["REQ-902"]
        assert other.status == "awaiting_approval"
        assert block in eh.read_text(box.user_config)
        assert list(se.Run.load(stale.path).doc["trustGrants"]) == [stale.wc]
        assert not [e for e in eh.events(box, stale, "trust_revoked") if e.get("sweep")]
    finally:
        live.abort("REQ-901", by="operator")
    assert eh.read_text(box.user_config) == eh.USER_CONFIG
    box.orch().sweep_grants([box.user_config])
    swept = se.Run.load(stale.path)
    assert swept.doc["trustGrants"] == {} and swept.exec["trustRevokedAt"]
    [event] = [e for e in eh.events(box, swept, "trust_revoked") if e.get("sweep")]
    assert event["status"] == et.GONE


def _listen(directory):
    """A Unix socket listening at ``directory``/s, bound by that relative name as a supervisor
    binds its own, with this process's working directory put back."""
    here = os.getcwd()
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    os.chdir(str(directory))
    try:
        server.bind("s")
    finally:
        os.chdir(here)
    server.listen(8)
    return server


class _Unanswered(socket.socket):
    """A socket whose connect times out, as one to a supervisor whose backlog is full can."""

    def connect(self, address):
        raise socket.timeout("timed out")


def test_a_sweep_leaves_a_run_whose_supervisor_answers_or_cannot_be_told(tmp_path,
                                                                          monkeypatch):
    """REQ-662 BR-5: the `answer` window, where the relaunch's grant is in place while the run
    still says `blocked`. A sweep from another supervisor's pre-flight leaves that grant while
    the run's supervisor listens, and while a connect to it fails any way but "refused" or "no
    such file" (here a timeout), which cannot tell whether it is alive. A socket nothing
    listens on any more is a supervisor that is gone: the sweep takes the grant."""
    box = eh.trust_sandbox(tmp_path, monkeypatch)
    box.req(add=["src"], status="blocked", claim="blocked",
            blockers=[{"reason": "reflector-questions", "question": "which?"}])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked" and run.doc["trustGrants"] == {}
    orch.grant_trust(run)
    block = _trust_block(box, "REQ-901")
    assert block in eh.read_text(box.user_config)
    sup = tmp_path / "sup"
    sup.mkdir()
    server = _listen(sup)
    try:
        run.doc["supervisorDir"] = str(sup)
        run.save()
        box.orch().sweep_grants([box.user_config])
        assert block in eh.read_text(box.user_config)
        assert list(se.Run.load(run.path).doc["trustGrants"]) == [run.wc]
        with monkeypatch.context() as patch:
            patch.setattr(se.socket, "socket", _Unanswered)
            box.orch().sweep_grants([box.user_config])
        assert block in eh.read_text(box.user_config)
        assert list(se.Run.load(run.path).doc["trustGrants"]) == [run.wc]
    finally:
        server.close()
    box.orch().sweep_grants([box.user_config])
    assert se.Run.load(run.path).doc["trustGrants"] == {}
    assert eh.read_text(box.user_config) == eh.USER_CONFIG


def test_supervisor_live_reads_the_socket_as_the_code_says(tmp_path, monkeypatch):
    """`supervisor_live` is True for a listening socket; False with no supervisor directory, no
    socket in it, or a socket nothing listens on (refused); None, cannot tell, for any other
    connect error. It reaches the socket by its absolute path when that fits in `sun_path`,
    and otherwise changes this process's working directory only under `CWD_LOCK`, putting it
    back: the caller's working directory is the same after every call."""
    here = os.getcwd()
    chdirs = []
    real_chdir = os.chdir

    def chdir(path):
        chdirs.append((str(path), se.CWD_LOCK.locked()))
        real_chdir(path)
    monkeypatch.setattr(se.os, "chdir", chdir)
    run = se.Run(str(tmp_path), {"supervisorDir": None})
    assert se.supervisor_live(run) is False
    run.doc["supervisorDir"] = str(tmp_path / "gone")
    assert se.supervisor_live(run) is False
    sup = tmp_path / "sup"
    sup.mkdir()
    run.doc["supervisorDir"] = str(sup)
    assert se.supervisor_live(run) is False             # no socket: no such file
    server = _listen(sup)
    try:
        del chdirs[:]
        assert se.supervisor_live(run) is True
        fits = len(os.fsencode(os.path.join(str(sup), "s"))) < se.SUN_PATH_MAX
        assert (chdirs == []) if fits else (chdirs and all(held for _p, held in chdirs))
        with monkeypatch.context() as patch:
            patch.setattr(se, "SUN_PATH_MAX", 1)        # the relative name, whatever the path
            del chdirs[:]
            assert se.supervisor_live(run) is True
            assert [p for p, _held in chdirs] == [str(sup), here]
            assert all(held for _p, held in chdirs)
        with monkeypatch.context() as patch:
            patch.setattr(se.socket, "socket", _Unanswered)
            assert se.supervisor_live(run) is None
    finally:
        server.close()
    assert se.supervisor_live(run) is False             # a stale socket: refused
    for err in (errno.EAGAIN, errno.EACCES):
        class Failing(socket.socket):
            def connect(self, address, err=err):
                raise OSError(err, os.strerror(err))
        with monkeypatch.context() as patch:
            patch.setattr(se.socket, "socket", Failing)
            assert se.supervisor_live(run) is None, err
    assert os.getcwd() == here


def test_resume_sweeps_an_ended_runs_leftover_grant(tmp_path, monkeypatch):
    """REQ-662 BR-5: `resume` sweeps, before the runs it takes over are its own, the grant a
    run that ended left for a user config one of those runs uses."""
    box = eh.trust_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    box.req("REQ-902", add=["src"])
    halted = box.go(["REQ-902"], shared=True).runs["REQ-902"]
    assert halted.status == "awaiting_approval" and halted.doc["trustGrants"] == {}
    stale, unreadable = _stale_grant(box, monkeypatch)
    unreadable[0] = False
    orch = box.orch()
    orch.resume()
    assert list(orch.runs) == ["REQ-902"]
    swept = se.Run.load(stale.path)
    assert swept.doc["trustGrants"] == {} and swept.exec["trustRevokedAt"]
    [event] = [e for e in eh.events(box, swept, "trust_revoked") if e.get("sweep")]
    assert event["status"] == et.REVOKED
    assert eh.read_text(box.user_config) == eh.USER_CONFIG


def test_an_oserror_preparing_a_working_copy_ends_only_that_run(tmp_path, monkeypatch):
    """`launch_batch`: an `OSError` from making a REQ's working copy, or from preparing its
    surfaces, ends that REQ failed (setup-error) before anything is launched for it, and the
    supervisor goes on: the batch's other REQ launches and halts."""
    box = eh.file_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902", "REQ-903"))
    for req in box.reqs:
        box.req(req, add=["src"])
    make = se.Orchestrator._make_worktree
    prepare = se.Orchestrator.prepare_surfaces

    def make_fails(self, toolbox, repo, path, branch, ib):
        if path.endswith("REQ-901"):
            raise PermissionError(13, "Permission denied", path)
        return make(self, toolbox, repo, path, branch, ib)

    def prepare_fails(self, run, wcs, branch, where):
        if run.req == "REQ-902":
            raise OSError(28, "No space left on device", wcs[0])
        return prepare(self, run, wcs, branch, where)

    monkeypatch.setattr(se.Orchestrator, "_make_worktree", make_fails)
    monkeypatch.setattr(se.Orchestrator, "prepare_surfaces", prepare_fails)
    orch = box.go(shared=True)
    made, surfaced, other = (orch.runs[r] for r in box.reqs)
    assert made.status == "failed" and surfaced.status == "failed"
    assert "Permission denied" in json.dumps(made.read_primary_state()["notes"])
    assert "No space left on device" in json.dumps(surfaced.read_primary_state()["notes"])
    assert not box.launches("REQ-901") and not box.launches("REQ-902")
    assert "REQ-901 refused before launch" in box.out.getvalue()
    assert other.status == "awaiting_approval" and box.launches("REQ-903")


def test_a_grant_that_fails_with_an_oserror_is_revoked_from_its_pending_record(tmp_path,
                                                                              monkeypatch):
    """REQ-662 BR-5: a trust grant whose write fails with an `OSError` (here a permission
    error) may have landed, so the grant built from the path alone stays recorded: the launch
    is refused, nothing is launched for that REQ, and the revoke that ends the run still runs
    on that record, finding no block. The user config ends byte-identical and the batch's other
    REQ halts."""
    box = eh.trust_sandbox(tmp_path, monkeypatch, reqs=("REQ-901", "REQ-902"))
    for req in box.reqs:
        box.req(req, add=["src"])
    real_grant, real_revoke = et.grant, et.revoke
    revoked = []

    def grant(mechanism, config, path, root, marker, *args, **kw):
        if path.endswith("REQ-901"):
            raise PermissionError(13, "Permission denied", config)
        return real_grant(mechanism, config, path, root, marker, *args, **kw)

    def revoke(held, *args, **kw):
        revoked.append(held.to_doc())
        return real_revoke(held, *args, **kw)

    monkeypatch.setattr(et, "grant", grant)
    monkeypatch.setattr(et, "revoke", revoke)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "failed" and not box.launches("REQ-901")
    notes = json.dumps(run.read_primary_state()["notes"])
    assert "the trust grant for %s failed" % run.wc in notes and "Permission denied" in notes
    [pending] = [d for d in revoked if d["path"] == os.path.realpath(run.wc)]
    assert pending["config"] == box.user_config and pending["adopted"] is False
    assert [e["status"] for e in eh.events(box, run, "trust_revoked")] == [et.GONE]
    assert run.doc["trustGrants"] == {} and run.exec["trustRevokedAt"]
    assert orch.runs["REQ-902"].status == "awaiting_approval"
    assert eh.read_text(box.user_config) == eh.USER_CONFIG


# ---- REQ-719: a blocked run's ways out ---------------------------------------------------------
def _blocked_on_disk(box, req="REQ-901"):
    """``req``'s newest run record, once its status reads ``blocked``; None before."""
    path = el.find_run(os.path.realpath(str(box.repo)), req, box.environ)
    if path is None:
        return None
    run = se.Run.load(path)
    return run if run.status == "blocked" else None


def test_req719_the_supervisor_exits_after_its_last_blocked_run_is_dropped(tmp_path):
    """REQ-719 BR-3, AC-2: `adlc sprint-exec abort` drops a blocked run with no supervisor
    running (the client runs it in process) and through a live supervisor. A supervisor whose
    last open run was the blocked one then exits on its own: nothing signals it."""
    (tmp_path / "alone").mkdir()
    box = eh.Sandbox(tmp_path / "alone")
    box.blocked()
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked" and se.client_call(run, {"op": "ping"}) is None
    url = run.read_primary_state()["repos"]["widgets"]["prUrl"]
    calls = len(box.calls())
    res = _engine(box, ["abort", "REQ-901"])
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == [
        "REQ-901 aborted by operator; working copy left at %s, branch %s, PR %s"
        % (run.wc, run.doc["branch"], url)]
    done = se.Run.load(run.path)
    assert done.status == "failed" and done.exec["abortedBy"] == "operator"
    assert done.exec["abortedFrom"] == "blocked" and done.exec["abortedAt"]
    assert len(box.calls()) == calls and os.path.isdir(run.wc)
    assert [(o["terminal"], o["blocked_reason"]) for o in box.outcomes("REQ-901")][-1] == (
        "failed", "aborted")

    (tmp_path / "held").mkdir()
    box = eh.Sandbox(tmp_path / "held")
    box.blocked()
    out = tmp_path / "supervisor.out"
    with open(str(out), "w") as fh:
        sup = subprocess.Popen([sys.executable, ENTRY, "sprint-exec", "run", "REQ-901",
                                "--shared-credentials"], cwd=str(box.repo),
                               env=dict(box.environ, PYTHONPATH=""), stdout=fh,
                               stderr=subprocess.STDOUT)
    try:
        run = eh.until(lambda: _blocked_on_disk(box), timeout=120,
                       what="the supervisor's run to block")
        assert sup.poll() is None, out.read_text()
        assert se.client_call(run, {"op": "ping"})["ok"] is True
        res = _engine(box, ["abort", "REQ-901"])
        assert res.returncode == 0, res.stderr
        assert res.stdout.startswith("REQ-901 aborted by operator; working copy left at %s, "
                                     "branch %s, PR " % (run.wc, run.doc["branch"]))
        assert sup.wait(timeout=60) == 0, out.read_text()
    finally:
        if sup.poll() is None:
            sup.kill()
            sup.wait()
    done = se.Run.load(run.path)
    assert done.status == "failed" and done.exec["abortedFrom"] == "blocked"
    assert "REQ-901 aborted by operator" in out.read_text()
    assert not os.path.exists(run.doc["supervisorDir"])


def test_req719_a_blocked_row_names_answer_and_abort(two):
    """REQ-719 BR-5, AC-5: `adlc sprint-exec status` shows a blocked run's two ways out,
    `answer` and `abort`, each a line the CLI parses with `--channel` before the REQ id, and
    neither on a row of another status: a run at the gate, or the same run once dropped."""
    two.blocked("REQ-901")
    orch = two.go(shared=True)
    assert orch.runs["REQ-901"].status == "blocked"
    assert orch.runs["REQ-902"].status == "awaiting_approval"
    res = _engine(two, ["status"])
    assert res.returncode == 0, res.stderr
    rows = eh.status_rows(res.stdout)
    found = eh.ways_out(rows["REQ-901"])
    assert [argv[0] for argv in found] == ["answer", "abort"]
    parser = se._parser()
    for argv in found:
        assert argv.index("--channel") < argv.index("REQ-901"), argv
        args = parser.parse_args(argv)          # SystemExit(2) is the failure this guards
        assert (args.verb, args.req, args.channel) == (argv[0], "REQ-901", "skill")
    assert parser.parse_args(found[0]).text == "<reply>"
    assert eh.ways_out(rows["REQ-902"]) == []
    orch.abort("REQ-901", by="operator")
    rows = eh.status_rows(_engine(two, ["status"]).stdout)
    assert "| failed |" in rows["REQ-901"][0] and eh.ways_out(rows["REQ-901"]) == []


def test_req719_an_exhausted_ci_wait_ends_blocked(box):
    """REQ-719 BR-25, AC-19: a session whose CI wait ran out with checks still pending reports
    `blocked`, naming them. The run ends `blocked`, never at the gate (no plan, no token), and
    its row names the pending checks and both ways out.
    The session is the scripted fake: this shows what the engine does with that report, not
    that a real session following Phase 7 writes it (`test_phase7_text.py` holds the text)."""
    pending = {"reason": "ci-pending", "pendingChecks": ["build", "lint"], "reads": 20,
               "detail": "CI checks still pending after 20 reads: build, lint"}
    box.blocked(blockers=[pending])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    assert not run.ledger().exists() and "REQ-901" not in orch.tokens
    assert "approve REQ-901 --token" not in box.out.getvalue()
    assert run.read_primary_state()["blockers"] == [pending]
    res = _engine(box, ["status"])
    assert res.returncode == 0, res.stderr
    row = eh.status_rows(res.stdout)["REQ-901"]
    assert "| blocked |" in row[0]
    assert any("ci-pending" in line and "build" in line and "lint" in line for line in row)
    assert [argv[0] for argv in eh.ways_out(row)] == ["answer", "abort"]
    assert [(o["terminal"], o["engine"]) for o in box.outcomes("REQ-901")] == [
        ("blocked", "exec")]


def test_req719_the_drop_names_the_repositories_already_merged(tmp_path):
    """REQ-719 BR-2: in a cross-repo plan a run can block after some of its repositories have
    merged, so the drop's line names them, read from the run record the engine writes after
    each merge (`_note_merged`), and the operator is not told everything was left as it was.
    A `merged` flag the model wrote in its own state is not named. The mock forge holds one
    repository's PRs, so `side`'s merge is that record, made here as `execute` makes it."""
    box = eh.Sandbox(tmp_path, config=CROSS_REPO)
    _sibling(tmp_path, box)
    box.blocked(siblings={"side": False})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked" and sorted(run.doc["repos"]) == ["side", "widgets"]
    state = run.read_primary_state()
    url = state["repos"]["widgets"]["prUrl"]
    state["repos"]["widgets"]["merged"] = True          # the model's word, not the engine's
    run.write_primary_state(state)
    orch._note_merged(run, "side")
    assert se.Run.load(run.path).doc["mergedRepos"] == ["side"]
    line = orch.abort("REQ-901", by="operator")
    assert line == ("REQ-901 aborted by operator; working copy left at %s, branch %s, PR %s; "
                    "already merged: side" % (run.wc, run.doc["branch"], url))
    assert run.status == "failed" and run.exec["abortedFrom"] == "blocked"


# ---- REQ-662 stage 2: the engine arms of the Copilot keys (TASK-342) --------------------------
CLAUDE_AUTH_ENV = "  auth_env: [ANTHROPIC_API_KEY, CLAUDE_CODE_OAUTH_TOKEN, USER]\n"
#: What /bin/sh sets in the fake's environment itself; the engine passes none of them.
SHELL_SET = {"PWD", "OLDPWD", "SHLVL", "_"}


def test_env_set_reaches_the_child_and_nothing_else_does(tmp_path, monkeypatch):
    """REQ-662 ADR-12, BR-13, AC-10: a block's `env_set` values reach the launched fake, over
    an operator's value of the same name, and the child holds nothing else beyond the
    block's `env_passthrough` and `auth_env` and the variables the engine sets itself
    (`harness_adapter.ENGINE_ENV`, the list the loader refuses an `env_set` name from): in a
    launch on the operator's forge credentials, in one on the child's own, and with the
    sandbox pins the engine adds where the harness sandboxes what no rule matches. A block
    without `env_set` launches with exactly the names it did, though the operator's shell holds
    the same variable (the must-not-set case)."""
    env_set = '  env_set: {FOO_PIN: "false", BAR_PIN: "1"}\n'
    children = {}
    for name, shared, swaps in (("set", True, [(CLAUDE_AUTH_ENV, CLAUDE_AUTH_ENV + env_set)]),
                                ("own", False, [(CLAUDE_AUTH_ENV, CLAUDE_AUTH_ENV + env_set)]),
                                ("plain", True, [])):
        root = tmp_path / name
        root.mkdir()
        box = eh.Sandbox(root)
        adapter = _adapter_with(monkeypatch, root, *swaps)
        environ = dict(box.environ, FOO_PIN="operator", OPERATOR_ONLY="x")
        orch = box.go(orch=se.Orchestrator(str(box.repo), environ, box.out, eh.TOOLKIT),
                      shared=shared)
        run = orch.runs["REQ-901"]
        assert run.status == "awaiting_approval", name
        env = children[name] = _child_env(box)
        listed = (set(adapter.block["env_passthrough"]) | set(adapter.block["auth_env"])
                  | set(adapter.block.get("env_set") or {}))
        engine = set(env) - listed - SHELL_SET
        assert engine and all(ha.engine_env(n) for n in engine), (name, sorted(engine))
        assert "OPERATOR_ONLY" not in env
        if name == "plain":
            assert "FOO_PIN" not in env and "BAR_PIN" not in env
            continue
        assert (env["FOO_PIN"], env["BAR_PIN"]) == ("false", "1")
        assert ("GH_CONFIG_DIR" in env) is (not shared) and ("GH_TOKEN" in env) is (not shared)
        # The sandbox pins: what the engine adds on a harness that sandboxes unmatched
        # commands, every one of them a name `env_set` may not hold.
        with monkeypatch.context() as patched:
            patched.setattr(ha, "sandboxes_unmatched", lambda data: True)
            pinned = orch._child_env(run)
        added = set(pinned) - set(env)
        assert {"GIT_CONFIG_COUNT", ep.SANDBOX_ENV} <= added, sorted(added)
        assert all(ha.engine_env(n) for n in added), sorted(added)
        assert pinned["FOO_PIN"] == "false"
    assert set(children["set"]) - {"FOO_PIN", "BAR_PIN"} == set(children["plain"])


FIXTURE_DENIAL = "denied by the fixture rule"
CODEX_SHAPED_TERMINAL = "    terminal_event: turn.completed\n"
CODEX_SHAPED_CODES = '  exit_codes: {"0": ok, "1": error}\n'


def _carrying_on(tmp_path, monkeypatch, continues=True, runner_env=None, **kw):
    """The Codex-shaped jsonl sandbox (``exec_helpers.jsonl_sandbox``) whose block reads a
    denial from every `item.completed` record whose output holds :data:`FIXTURE_DENIAL`, with
    the command beside it, and declares `denial_continues: true` (``continues``) and
    ``runner_env`` as `fence_runner_env` when given. No refusal line on stderr: the denial is
    read from the stream alone (REQ-662 ADR-16)."""
    path = eh.codex_shaped_adapter(tmp_path / "adapter", denied_stderr=None)
    text = open(path, encoding="utf-8").read()
    assert text.count(CODEX_SHAPED_TERMINAL) == 1 and text.count(CODEX_SHAPED_CODES) == 1
    text = text.replace(CODEX_SHAPED_TERMINAL, CODEX_SHAPED_TERMINAL + (
        '    denials: {event: item.completed, key: item.aggregated_output, match: ["%s"], '
        "command: {event: item.completed, key: item.command}}\n" % FIXTURE_DENIAL))
    extra = "  denial_continues: true\n" if continues else ""
    if runner_env:
        extra += "  fence_runner_env: %s\n" % runner_env
    text = text.replace(CODEX_SHAPED_CODES, CODEX_SHAPED_CODES + extra)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    eh.use_adapter(monkeypatch, path)
    box = eh.Sandbox(tmp_path, harness="fake-exec-file", adapter_path=path, **kw)
    box.write_scenario(help=eh.ISOLATION_HELP, unknown_flags="record")
    return box


def test_a_denial_outranks_the_claim_when_the_harness_carries_on(tmp_path, monkeypatch):
    """REQ-662 ADR-16, BR-8, AC-7: on a block whose harness carries on after a denial, a
    stream holding one denial record and a `Terminal state: completed` claim reads `denied`,
    and the REQ is blocked with the harness's last message and the denied command in its
    blockers, never completed, halted at the gate or merged. A failed command whose output
    matches no `match` entry is no denial (the must-not-fire case), and a stream cut short
    holding a denial reads `error` and is blocked all the same, on the denial, though its
    session wrote `awaiting_approval`: never halted at the gate. On the same block without
    `denial_continues` the claim still outranks the denial, as Claude and Codex read today
    (`test_a_recovered_denial_halts_and_a_denied_code_blocks`)."""
    denied = "echo '%s: shell(rm)'" % FIXTURE_DENIAL
    a = tmp_path / "a"
    a.mkdir()
    box = _carrying_on(a, monkeypatch, reqs=REQS[:3])
    box.req("REQ-901", commands=[denied], claim="completed")
    box.req("REQ-902", commands=["echo 'refused by something else'; false"])
    box.req("REQ-903", commands=[denied], stream="cut")
    orch = box.go(shared=True)
    first = orch.runs["REQ-901"]
    assert first.exec["exitClass"] == "denied" and first.status == "blocked"
    assert not first.ledger().exists() and not box.calls("pr_merge")
    state = first.read_primary_state()
    assert state["status"] == "blocked"
    blockers = json.dumps(state["blockers"])
    assert "Terminal state: completed" in blockers, blockers
    assert "denied commands: %s" % json.dumps(denied)[1:-1] in blockers, blockers
    second = orch.runs["REQ-902"]
    assert second.exec["exitClass"] == "ok" and second.status == "awaiting_approval"
    third = orch.runs["REQ-903"]
    assert third.exec["exitClass"] == "error", third.exec
    assert any("did not parse" in note for note in third.doc["notes"]), third.doc["notes"]
    assert third.status == "blocked", third.status
    assert box.tokens("REQ-903") == (None, None) and "REQ-903" not in orch.tokens
    assert not third.ledger().exists()
    blockers = json.dumps(third.read_primary_state()["blockers"])
    assert "denied commands: %s" % json.dumps(denied)[1:-1] in blockers, blockers

    b = tmp_path / "b"
    b.mkdir()
    box = _carrying_on(b, monkeypatch, continues=False)
    box.req("REQ-901", commands=[denied], claim="completed")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.exec["exitClass"] == "ok" and run.status == "awaiting_approval"


def _tool_record(applied):
    """One tool record as Copilot's stream carries it, with ``sandboxApplied`` set to
    ``applied`` under ``toolTelemetry``: a line a jsonl-stream parser reads among the
    others."""
    return json.dumps({"type": "tool.execution_complete", "data": {
        "toolCallId": "call-1", "success": True, "toolTelemetry": {
            "properties": {"sandboxApplied": applied}}}}) + "\n"


def test_a_sandboxed_tool_record_blocks_an_admitted_runner_env_run(tmp_path, monkeypatch):
    """REQ-662 ADR-14, BR-19: a tool record with `toolTelemetry.sandboxApplied: "true"` on a
    block declaring `fence_runner_env: admitted` blocks the run as a Rule B protocol
    violation, recorded and named in its blockers: that declaration holds only while the
    harness runs unsandboxed. The same record under `refused`, and `"false"` under
    `admitted`, record no violation (the must-not-fire cases)."""
    a = tmp_path / "a"
    a.mkdir()
    box = _carrying_on(a, monkeypatch, continues=False, runner_env="admitted", reqs=REQS[:2])
    box.req("REQ-901", exit_early=0, stdout=_tool_record("true"), text="Terminal state: done")
    box.req("REQ-902", exit_early=0, stdout=_tool_record("false"), text="Terminal state: done")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    blockers = json.dumps(run.read_primary_state()["blockers"])
    assert se.PROTOCOL in blockers and "sandboxApplied" in blockers, blockers
    assert "fence_runner_env: admitted" in blockers
    [violation] = se.violations_of(run)
    assert "ran 1 tool call in its sandbox" in violation
    assert not se.violations_of(orch.runs["REQ-902"])
    b = tmp_path / "b"
    b.mkdir()
    box = _carrying_on(b, monkeypatch, continues=False, runner_env="refused")
    box.req("REQ-901", exit_early=0, stdout=_tool_record("true"), text="Terminal state: done")
    orch = box.go(shared=True)
    assert not se.violations_of(orch.runs["REQ-901"])
    assert se.PROTOCOL not in json.dumps(orch.runs["REQ-901"].read_primary_state())


def _version_stub(folder, name):
    """``folder/name``: a binary that prints ``<name> <its arguments>`` as its version and
    logs each call's arguments and ``FOO_PIN`` (``unset`` when absent) to ``folder/<name>.log``."""
    log = folder / ("%s.log" % name)
    stub = folder / name
    stub.write_text("#!/bin/sh\nprintf '%%s|%%s\\n' \"$*\" \"${FOO_PIN-unset}\" >> \"%s\"\n"
                    "echo \"%s $*\"\n" % (log, name))
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    return str(stub), log


def _calls(log):
    lines = log.read_text().splitlines() if log.exists() else []
    log.write_text("")
    return lines


def test_every_version_read_takes_the_declared_lookup(tmp_path, monkeypatch):
    """REQ-662 ADR-12, BR-11: every version read runs `<binary> <version_lookup.argv>` with
    `version_lookup.env` set for that call alone: `harness._version`, `adlc harness detect`
    (`harness.probe`, reading the shipped adapter of the name), the doctor's row for a
    fixture adapter, `exec_verify.installed_version` and the exec gate. An adapter without
    `version_lookup`, and a read given no adapter, run `<binary> --version` as before, with no
    variable added (the must-not-change case)."""
    import harness
    import harness_doctor as hd
    import exec_verify as ev
    monkeypatch.delenv("FOO_PIN", raising=False)
    lookup = 'version_lookup: {argv: [--no-auto-update, --version], env: {FOO_PIN: "false"}}'
    folder = tmp_path / "bin"
    folder.mkdir()
    pinned_line, plain_line = "--no-auto-update --version|false", "--version|unset"

    flags = open(os.path.join(eh.HERE, "fixtures", "harness", "fake-exec-flags.yml"),
                 encoding="utf-8").read()
    assert flags.count("\nbinary: fake-exec-flags\n") == 1
    adapters = tmp_path / "adapters"
    adapters.mkdir()
    (adapters / "fake-exec-flags.yml").write_text(flags.replace(
        "\nbinary: fake-exec-flags\n", "\nbinary: fake-exec-flags\n%s\n" % lookup))
    pinned = ha.load_adapter(str(adapters / "fake-exec-flags.yml"), toolkit=eh.TOOLKIT)
    plain = ha.load_adapter(os.path.join(eh.HERE, "fixtures", "harness", "fake-exec-flags.yml"),
                            toolkit=eh.TOOLKIT)
    stub, log = _version_stub(folder, "fake-exec-flags")
    assert harness._version(stub, adapter=pinned) == "fake-exec-flags --no-auto-update --version"
    assert _calls(log) == [pinned_line]
    for adapter in (plain, None):
        assert harness._version(stub, adapter=adapter) == "fake-exec-flags --version"
        assert _calls(log) == [plain_line]
    # The variable is set for the lookup alone: the caller's environment is left as it was.
    assert "FOO_PIN" not in os.environ

    # The doctor's row for a fixture adapter: the binary found on PATH, read its own way.
    monkeypatch.setenv("PATH", str(folder) + os.pathsep + os.environ["PATH"])
    assert shutil.which("fake-exec-flags") == stub                    # LESSON-787
    assert hd.installed_version(pinned) == "fake-exec-flags --no-auto-update --version"
    assert hd.installed_version(plain) == "fake-exec-flags --version"
    assert _calls(log) == [pinned_line, plain_line]

    # detect: the shipped adapter of the name it probes. Copilot's own pin shipped in
    # TASK-345; the fixture's stands in for it so the stub records the same call.
    copilot, copilot_log = _version_stub(folder, "copilot")
    assert shutil.which("copilot") == copilot
    real = ha.resolve_adapter
    shipped = dict(real("copilot"), version_lookup=pinned["version_lookup"])
    # detect reads the shipped adapter of the toolkit it probes from (`toolkit`, None for this
    # module's own), never one given by path.
    monkeypatch.setattr(ha, "resolve_adapter", lambda name, adapter_path=None, toolkit=None:
                        shipped if name == "copilot" and adapter_path is None
                        else real(name, adapter_path, toolkit))
    found = harness.probe("copilot")
    assert (found.state, found.version) == ("present", "copilot --no-auto-update --version")
    assert hd.installed_version(dict(shipped, name="copilot")) == found.version
    assert _calls(copilot_log) == [pinned_line, pinned_line]
    monkeypatch.setattr(ha, "resolve_adapter", real)

    # The exec gate and the verdict's own read, on the engine's environment.
    root = tmp_path / "engine"
    root.mkdir()
    box = eh.Sandbox(root)
    adapter = _adapter_with(monkeypatch, root, ("binary: claude\n",
                                                 "binary: claude\n%s\n" % lookup))
    stub, log = _version_stub(folder, "claude")
    assert ev.installed_version(stub, box.environ, adapter) == "claude --no-auto-update --version"
    assert ev.installed_version(stub, box.environ) == "claude --version"
    assert _calls(log) == [pinned_line, plain_line]
    orch = box.orch()
    orch._gate(adapter, stub, "launch", allow_unverified=True)
    assert _calls(log) == [pinned_line]
    ev.recompute(adapter, eh.TOOLKIT, stub, box.environ)
    assert _calls(log) == [pinned_line]


def test_the_gate_reads_the_version_in_the_childs_environment(tmp_path, monkeypatch):
    """REQ-662 ADR-12 (Phase 5): the exec gate's version lookup runs in what a launch's child
    takes of the operator's environment, the block's `env_passthrough` and `auth_env`, with its
    `env_set` and then `version_lookup.env` over them, and nothing else. A variable only the
    operator's shell holds (as a `COPILOT_HOME` would, pointing at another install) never
    reaches it, so the gate reads the version the launch runs; a passthrough and an auth
    variable do (the must-not-drop cases)."""
    lookup = 'version_lookup: {argv: [--no-auto-update, --version], env: {FOO_PIN: "false"}}'
    root = tmp_path / "engine"
    root.mkdir()
    box = eh.Sandbox(root)
    adapter = _adapter_with(monkeypatch, root,
                            ("binary: claude\n", "binary: claude\n%s\n" % lookup),
                            (CLAUDE_AUTH_ENV, CLAUDE_AUTH_ENV + '  env_set: {BAR_PIN: "1"}\n'))
    folder = tmp_path / "bin"
    folder.mkdir()
    names = ("FOO_PIN", "BAR_PIN", "HOME", "ANTHROPIC_API_KEY", "OPERATOR_HOME")
    log = folder / "claude.log"
    stub = folder / "claude"
    stub.write_text("#!/bin/sh\nprintf '%%s|%%s\\n' \"$*\" \"%s\" >> \"%s\"\necho \"claude $*\"\n"
                    % ("|".join("${%s-unset}" % n for n in names), log))
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    environ = dict(box.environ, FOO_PIN="operator", BAR_PIN="operator", ANTHROPIC_API_KEY="k",
                   OPERATOR_HOME="/another/install")
    orch = se.Orchestrator(str(box.repo), environ, box.out, eh.TOOLKIT)
    orch._gate(adapter, str(stub), "launch", allow_unverified=True)
    assert _calls(log) == ["--no-auto-update --version|false|1|%s|k|unset" % box.environ["HOME"]]


# ---- REQ-662 TASK-350 (ADR-22, ADR-23): the `settings` render form through the launch --------
SETTINGS_FIXTURE = os.path.join(eh.HERE, "fixtures", "harness", "fake-exec-settings.yml")
#: The fixture's own output, `agy`'s result object (ADR-23).
SETTINGS_OUTPUT = ("    session_id: conversation_id\n    final_message: response\n"
                   "    num_turns: num_turns\n    error_message: error\n"
                   "    status: {key: status, ok: SUCCESS}\n")
#: A rule token in the settings form's spelling, as one appended to the final argv.
RULE_TOKEN = "command(git push)"


def _fake_output(ok):
    """The object the exec fake's claude profile prints, read through an `output.status` keyed
    on its `type`, which is `result` on every turn: with ``ok`` `result` each turn is one the
    harness says succeeded, with any other value each is one it says failed (ADR-23). The fake
    has no profile of `agy`'s shape yet (TASK-352)."""
    return ("    session_id: session_id\n    final_message: result\n    is_error: is_error\n"
            "    num_turns: num_turns\n    status: {key: type, ok: %s}\n" % ok)


def _settings_sandbox(tmp_path, monkeypatch, ok="result", **kw):
    """A Sandbox on the `settings` form's fixture, its output the fake's (:func:`_fake_output`),
    loaded through the loader in the engine's place: the fake answers as `claude`."""
    text = eh.read_text(SETTINGS_FIXTURE)
    assert text.count(SETTINGS_OUTPUT) == 1
    path = tmp_path / "adapter" / "fake-exec-settings.yml"
    path.parent.mkdir()
    path.write_text(text.replace(SETTINGS_OUTPUT, _fake_output(ok)), encoding="utf-8")
    eh.use_adapter(monkeypatch, str(path))
    return eh.Sandbox(tmp_path, harness="fake-exec-settings", adapter_path=str(path), **kw)


def _closed_world_refuses_a_rule_token(adapter, run, argv, template, allow, deny, values):
    """The engine's final argv ``argv`` (the binary first) is what the closed world accepts,
    and the same argv with one rule token appended is refused (REQ-662 BR-16)."""
    pairs = {"operator": [], "isolation": True, "add_dir": None, "allow": allow, "deny": deny}
    values = dict(values, settings=run.file("settings.json"))
    assert adapter.closed_world(argv, template, pairs, values) == argv
    for bad in (argv + [RULE_TOKEN], argv + [allow[-1]], argv + [deny[0]]):
        with pytest.raises(ea.ExecRefused, match="closed world"):
            adapter.closed_world(bad, template, pairs, values)


def test_settings_form_tiers_reach_only_the_settings_document(tmp_path, monkeypatch):
    """REQ-662 BR-3, BR-4, AC-4, ADR-22: on an `allow_render: settings` block the run-dir
    `settings.json` the engine's own launch wrote holds `permissions.allow` with exactly one
    fence-runner entry (the vetted absolute path) and one `command(<argv>)` per routine entry
    the exec render keeps, an exact one (`pwd`) as a prefix, which the run's fidelity report
    reads `widened`; and `permissions.deny` with every deny-tier and every `engine_deny`
    entry, `adlc sprint-exec approve`, `reject`, `answer` and `abort` among them, in the same
    spelling, and nothing else. The argv is `<binary> --output-format json --settings <that
    file>`, with no rule token, and it reads the harness's `status`: this one says success, so
    the run reaches the gate. The same argv with one rule token appended is refused."""
    import harness_render as hr
    box = _settings_sandbox(tmp_path, monkeypatch)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval" and run.exec["exitClass"] == "ok"
    settings = run.file("settings.json")
    [argv] = box.argvs()
    assert argv == ["--output-format", "json", "--settings", settings]
    assert not [t for t in argv if "command(" in t]
    doc = json.loads(eh.read_text(settings))
    assert list(doc) == ["permissions"] and sorted(doc["permissions"]) == ["allow", "deny"]
    allow, deny = doc["permissions"]["allow"], doc["permissions"]["deny"]
    adapter = box.adapter()
    runner = adapter.fence_runner()
    assert os.path.isabs(runner) and runner.endswith(os.sep + "fence-run")
    entries, _findings = hr.exec_entries(adapter.adapter, box.toolkit)
    routine = ["command(%s)" % " ".join(e["spelling"]) for e in entries if e["kind"] == "allow"]
    assert routine and allow == ["command(%s)" % runner] + routine
    assert [a for a in allow if "fence-run" in a] == ["command(%s)" % runner]
    assert "command(pwd)" in allow and RULE_TOKEN not in allow
    perms = ha.load_permissions(ha.permissions_path(box.toolkit))
    wanted = [c for e in perms["entries"] if e["tier"] == "deny" for c in e["commands"]]
    wanted += adapter.block["engine_deny"]
    assert sorted(deny) == sorted({"command(%s)" % " ".join(c) for c in wanted})
    for verb in ("approve", "reject", "answer", "abort"):
        assert "command(adlc sprint-exec %s)" % verb in deny
    [row] = [r for r in box.log(run) if r["kind"] == "fidelity_report"]
    assert [ln for ln in row["argv"] if "shell.pwd [pwd] widened:pwd" in ln]
    assert not [ln for ln in row["argv"] if "undeclared" in ln]
    # No rule reaches the working copy: the config surface is rendered absent.
    assert not os.path.lexists(os.path.join(run.wc, ".fake-exec-settings"))
    values = {"worktree": run.wc, "last_message": run.last_message(run.exec["logPath"]),
              "branch": run.doc["branch"]}
    _closed_world_refuses_a_rule_token(adapter, run, [run.doc["binary"]] + argv, "launch",
                                       allow, deny, values)


def test_settings_document_is_rewritten_before_resume(tmp_path, monkeypatch):
    """REQ-662 BR-7, ADR-22: the close-out resume rewrites the run-dir settings file whole
    before the harness starts, so a byte a session changed between the launch and the resume is
    gone when the resumed harness reads it: it reads the launch's document exactly. The resume
    argv names that file and holds no rule token, and one appended is refused."""
    box = _settings_sandbox(tmp_path, monkeypatch)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval"
    settings = run.file("settings.json")
    written = eh.read_text(settings)
    changed = written.replace("sprint-exec approve", "sprint-exec approvE", 1)
    assert changed != written and len(changed) == len(written)
    with open(settings, "w", encoding="utf-8") as fh:
        fh.write(changed)
    box.req("REQ-901", closeout={"saw": [settings]})
    assert box.approve(orch) == "approved"
    assert run.read_primary_state()["closeOut"]["status"] == "ok"
    seen = [json.loads(ln) for ln in (box.home / "saw-REQ-901.jsonl").read_text().splitlines()]
    assert seen[-1]["saw"][settings] == written
    assert eh.read_text(settings) == written
    closeout = json.loads(eh.read_text(box.home / "closeout-argv-REQ-901.json"))
    assert closeout == ["--output-format", "json", "--resume", "session-REQ-901", "--settings",
                        settings]
    doc = json.loads(written)["permissions"]
    _closed_world_refuses_a_rule_token(
        box.adapter(), run, [run.doc["binary"]] + closeout, "resume", doc["allow"],
        doc["deny"], {"session_id": "session-REQ-901", "worktree": run.wc})


def test_a_status_other_than_ok_ends_the_launch_as_error(tmp_path, monkeypatch):
    """REQ-662 BR-6, AC-6, ADR-23, through the engine's launch: a harness that exits 0 with a
    status other than its block's `ok` reads `exec.exitClass: error` with the code kept, the
    parser's message in `notes` in the run record and in pipeline-state.json, and no `reason`
    under `exec`; it ended the turn on an error with no terminal claim, so the run is blocked
    with the harness's own words, and nothing is merged (BUG-305)."""
    box = _settings_sandbox(tmp_path, monkeypatch, ok="SUCCESS")
    box.req("REQ-901", text="boom")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    state = run.read_primary_state()
    assert (run.exec["exitCode"], run.exec["exitClass"]) == (0, "error")
    assert state["exec"]["exitClass"] == "error" and "reason" not in state["exec"]
    parsed = ("the harness output did not parse: the harness reported status result, not "
              "SUCCESS")
    assert parsed in run.doc["notes"] and parsed in state["notes"]
    assert run.status == "blocked" and "boom" in json.dumps(state["blockers"])
    assert not box.calls("pr_merge")


# ---- REQ-662 TASK-351 (ADR-24): the session transcript read at the launch's exit --------------
import denial_record as dr  # noqa: E402

#: A deny-tier command the session asked for, which the harness refused in its transcript only.
DENIED_COMMAND = "git push --force origin main"


def _transcript_events(box, run):
    return [r for r in box.log(run) if r["kind"] == "denial_record_read"]


def test_a_transcript_denial_blocks_the_run_whatever_the_claim(tmp_path, monkeypatch):
    """REQ-662 BR-8, AC-7, ADR-24, through the engine's launch: a harness that refuses a
    command, records the refusal only as an `ERROR` step in its session transcript, carries on,
    exits 0 and claims `awaiting_approval` (the fake's default, its state written so) ends
    `blocked`, with the refused command in `blockers`, `exec.exitClass: denied`, never halted
    at the gate and nothing merged. The read is recorded under `exec.denialRecord`, its path
    `~`-relative, with one `denial_record_read` line."""
    box = eh.transcript_sandbox(tmp_path, monkeypatch)
    eh.transcript_at_exit(monkeypatch, box.home, launch=lambda prompt: eh.agy_turn(
        prompt, [("ok", "git status"), ("deny", DENIED_COMMAND), ("ok", "git log -1")]))
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    state = run.read_primary_state()
    assert run.status == "blocked", (run.status, state.get("blockers"))
    assert run.exec["exitClass"] == "denied" and run.exec["exitCode"] == 0
    assert run.read_wc_state()["status"] == "awaiting_approval"
    [blocker] = state["blockers"]
    assert blocker["reason"].startswith("the harness was denied: denied commands: %s;"
                                        % DENIED_COMMAND), blocker
    chunk = os.path.join(eh.agy_transcript_dir(box.home, "session-REQ-901"), "00000000.jsonl")
    assert run.exec["denialRecord"] == {"result": dr.READ, "count": 1, "reason": None,
                                        "path": "~" + chunk[len(str(box.home)):], "launch": 1}
    [event] = _transcript_events(box, run)
    assert event["argv"] == [dr.READ, "1"] and event["detail"]["sessionId"] == "session-REQ-901"
    assert not [n for n in run.doc.get("notes", []) if "denial_record_unread" in n]
    assert not box.calls("pr_merge") and "awaiting_approval" not in [
        o.get("status") for o in box.outcomes("REQ-901")]


def test_a_clean_transcript_halts_at_the_gate_as_before(tmp_path, monkeypatch):
    """REQ-662 ADR-24, the benign path: a transcript bound to the launch, complete, whose
    `ERROR` record is a tool error and whose failed command exited 1, holds no denial, so the
    run halts at the merge gate exactly as a run on a harness with no transcript does:
    `awaiting_approval`, `exitClass: ok`, no blocker and no note."""
    box = eh.transcript_sandbox(tmp_path, monkeypatch)
    eh.transcript_at_exit(monkeypatch, box.home, launch=lambda prompt: eh.agy_turn(
        prompt, [("ok", "git status"), ("fail", "npm test"), ("error", "make lint")]))
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval" and run.exec["exitClass"] == "ok"
    assert run.exec["denialRecord"]["result"] == dr.READ
    assert run.exec["denialRecord"]["count"] == 0
    assert not run.read_primary_state().get("blockers")
    assert not [n for n in run.doc.get("notes", []) if "denial" in n]
    assert len(_transcript_events(box, run)) == 1


@pytest.mark.parametrize("case", ["missing", "unbound", "incomplete"])
def test_an_unread_denial_record_blocks_the_run(tmp_path, monkeypatch, case):
    """REQ-662 BR-6, ADR-24, through the engine's launch: a transcript the harness never wrote,
    one that holds no record of the prompt the engine sent (another launch's), or one that
    never ends, read once the wait is over, blocks the run with the blocker and the note
    `denial_record_unread: <reason>`, never halted at the gate and never `ok`: a denial the
    engine cannot rule out is one it cannot clear. The wait is cut short here."""
    monkeypatch.setattr(dr, "DENIAL_RECORD_WAIT_S", 0.3)
    box = eh.transcript_sandbox(tmp_path, monkeypatch)
    script = {"missing": None,
              "unbound": lambda prompt: eh.agy_turn("another launch's task"),
              "incomplete": lambda prompt: eh.agy_turn(prompt, [("ok", "ls")], end=False)}
    eh.transcript_at_exit(monkeypatch, box.home, launch=script[case])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    state = run.read_primary_state()
    reason = {"missing": "no transcript at ~/.gemini/antigravity-cli/brain/session-REQ-901/",
              "unbound": "holds the prompt the engine sent",
              "incomplete": "does not end with the session's last word"}[case]
    assert run.status == "blocked", (run.status, state.get("blockers"))
    [blocker] = state["blockers"]
    assert blocker["reason"].startswith("denial_record_unread: ") and reason in \
        blocker["reason"], blocker
    assert blocker["reason"] in run.doc["notes"]
    assert str(box.home) not in blocker["reason"]
    record = run.exec["denialRecord"]
    assert record["result"] == dr.UNREAD and reason in record["reason"]
    assert record["path"].startswith("~/.gemini/antigravity-cli/brain/session-REQ-901/")
    assert [e["argv"] for e in _transcript_events(box, run)] == [[dr.UNREAD, "0"]]
    assert not box.calls("pr_merge")


def test_an_unread_record_is_a_note_only_when_no_session_ran(tmp_path, monkeypatch):
    """REQ-662 ADR-24: a launch whose output names no session and already reads `error` ran no
    session, so there is no transcript to bind: it is judged by its error (here the harness
    refused the turn: blocked on its own words, BUG-305) and the unread record is a note only.
    Such a run never reaches the gate: one whose working-copy state would halt it there is
    blocked on the unread record instead."""
    monkeypatch.setattr(dr, "DENIAL_RECORD_WAIT_S", 0.2)
    box = eh.transcript_sandbox(tmp_path, monkeypatch)
    box.req("REQ-901", refuse_turn="your login has expired", no_session=True)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    state = run.read_primary_state()
    assert run.exec["exitClass"] == "error" and run.exec["sessionId"] is None
    note = "denial_record_unread: the launch reported no session id"
    assert note in run.doc["notes"]
    assert run.status == "blocked" and "your login has expired" in json.dumps(state["blockers"])
    assert note not in json.dumps(state["blockers"])
    # No session, exit 1, and the working copy's state says awaiting_approval: not the gate.
    (tmp_path / "again").mkdir()
    box = eh.transcript_sandbox(tmp_path / "again", monkeypatch)
    box.req("REQ-901", no_session=True, exit=1)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.exec["exitClass"] == "error" and run.read_wc_state()["status"] == \
        "awaiting_approval"
    assert run.status == "blocked" and note in json.dumps(run.read_primary_state()["blockers"])
    assert not box.calls("pr_merge")


#: The exec-capable adapters whose shipped block declares no `denial_transcript`: each but
#: Antigravity's, whose run reads its transcript at every exit (ADR-24).
NO_TRANSCRIPT = tuple(h for h in eh.EXEC_ADAPTERS
                      if "denial_transcript" not in ea.load(h, eh.TOOLKIT).block)


@pytest.mark.parametrize("harness", NO_TRANSCRIPT)
def test_blocks_without_a_denial_transcript_read_none(tmp_path, monkeypatch, harness):
    """REQ-662 ADR-24, must not fire: a block that declares no `denial_transcript` (Claude's,
    Codex's and Copilot's as shipped) reads no transcript at any exit, records no
    `exec.denialRecord` and logs no `denial_record_read`; its run halts at the gate as before."""
    assert "denial_transcript" not in ea.load(harness, eh.TOOLKIT).block

    def never(*args, **kw):
        raise AssertionError("denial_record.read called for %s" % harness)
    monkeypatch.setattr(dr, "read", never)
    box = eh.adapter_sandbox(tmp_path, harness)
    if box.user_config:
        box.req(trust_itself=box.user_config)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", (run.status, run.read_primary_state())
    assert "denialRecord" not in run.exec and not _transcript_events(box, run)
    assert not [n for n in run.doc.get("notes", []) if "denial_record" in n]
    # No send tag either: the prompt such a block is sent is the bytes it was (Phase 5, F3).
    prompt = eh.read_text(run.file("prompt.txt"))
    assert "adlc-exec-send" not in prompt and prompt.startswith(
        ep.ethos_text(box.toolkit, str(box.repo)))


# ---- REQ-662 Phase 5 (F3, F8, F21): the send tag, the harness's words, the reader's guards ------
#: A turn the harness ends on a usage limit, as the fourth recorded `agy` run's did.
QUOTA = "RESOURCE_EXHAUSTED (code 429): Individual quota reached"


def test_each_prompt_the_engine_sends_opens_with_its_own_send_tag(tmp_path, monkeypatch):
    """REQ-662 ADR-24, Phase 5 (F3), through the engine: on a block declaring
    `denial_transcript` each prompt the engine sends opens with a send tag of its own (the
    run's tag and a nonce): the launch's `prompt.txt` and an `answer`'s relaunch's
    `prompt.2.txt`, the two different, the rest of each the prompt the engine builds, ETHOS
    first. The harness here stores only the first 1500 characters of each prompt, and appends
    the relaunch's turn to the launch's chunk under the same session id. The launch, refused a
    command, is `denied`; the relaunch's turn, bound by its own tag, holds no denial, so it
    halts at the gate. Must not fire: bound by the whole prompt, a cut prompt would read
    `unread`; bound by a tag the two prompts shared, the relaunch would read the launch's
    denial and be blocked again."""
    box = eh.transcript_sandbox(tmp_path, monkeypatch)
    sent = []

    def turn(prompt):
        sent.append(prompt)
        steps = [("deny", DENIED_COMMAND)] if len(sent) == 1 else [("ok", "git status")]
        return eh.agy_turn(prompt[:1500], steps)
    eh.transcript_at_exit(monkeypatch, box.home, launch=turn)
    box.req("REQ-901", after_answer={"status": "awaiting_approval", "claim": "awaiting_approval",
                                     "blockers": None, "files": {"z.txt": "z\n"}})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked" and run.exec["exitClass"] == "denied", run.doc.get("notes")
    assert run.exec["denialRecord"]["count"] == 1
    box.answer(orch, "REQ-901", "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval", (run.status, run.doc.get("notes"))
    assert (run.exec["denialRecord"]["result"], run.exec["denialRecord"]["count"],
            run.exec["denialRecord"]["launch"]) == (dr.READ, 0, 2)
    assert sent == [eh.read_text(run.file("prompt.txt")), eh.read_text(run.file("prompt.2.txt"))]
    tags = [prompt.split("\n", 1)[0] for prompt in sent]
    assert tags[0] != tags[1]
    for tag, prompt in zip(tags, sent):
        assert ep.SEND_TAG_RE.match(tag) and tag.startswith(
            "adlc-exec-send %s-" % se.run_tag(run.path))
        assert len(prompt) > 1500 and prompt.count(tag) == 1
        assert prompt[len(tag) + 1:].startswith(ep.ethos_text(box.toolkit, str(box.repo)))
    chunk = os.path.join(eh.agy_transcript_dir(box.home, "session-REQ-901"), "00000000.jsonl")
    held = [json.loads(line)["content"] for line in eh.read_text(chunk).splitlines()
            if json.loads(line)["type"] == "USER_INPUT"]
    assert len(held) == 2 and all(tag in text for tag, text in zip(tags, held))
    assert all(len(text) < 2000 for text in held)


def test_an_unread_record_keeps_the_harness_s_own_words(tmp_path, monkeypatch):
    """REQ-662 Phase 5 (F8), BUG-305: a launch whose harness ended the turn on an error (here a
    usage limit, as the fourth recorded run's did), with a session id and no claim, and whose
    transcript is then unread, is blocked on the unread record with the harness's own words
    beside it, so the operator reads why. Must not fire: an unread record on a turn the
    harness did not end on an error names no harness words
    (`test_an_unread_denial_record_blocks_the_run`)."""
    monkeypatch.setattr(dr, "DENIAL_RECORD_WAIT_S", 0.2)
    box = eh.transcript_sandbox(tmp_path, monkeypatch)
    box.req("REQ-901", refuse_turn=QUOTA)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked" and run.exec["sessionId"] == "session-REQ-901"
    [reason] = [b["reason"] for b in run.read_primary_state()["blockers"]
                if b["reason"].startswith("denial_record_unread: ")]
    assert reason.startswith("denial_record_unread: no transcript at "), reason
    assert reason.endswith("; the harness said, rc 1: %s" % QUOTA), reason
    assert run.exec["denialRecord"]["result"] == dr.UNREAD


def test_an_unread_record_on_a_claimed_turn_names_no_harness_words(tmp_path, monkeypatch):
    """REQ-662 Phase 5 (F8), BUG-305, must not fire: the harness's words go beside an unread
    record only where the session claimed nothing. A launch whose harness ended the turn on an
    error, with a session id, whose report still opens with a terminal claim, and whose
    transcript is then unread, is blocked on the unread record alone. The reason the
    close-out's exit builds with the same call (`_unread_reason`) is the unread record alone
    for a claimed turn too, and carries the words for an unclaimed one."""
    monkeypatch.setattr(dr, "DENIAL_RECORD_WAIT_S", 0.2)
    box = eh.transcript_sandbox(tmp_path, monkeypatch)
    box.req("REQ-901", refuse_turn="Terminal state: awaiting_approval\n" + QUOTA)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked" and run.exec["sessionId"] == "session-REQ-901"
    assert ea.terminal_claim(run.doc["finalReport"]) == "awaiting_approval"
    [reason] = [b["reason"] for b in run.read_primary_state()["blockers"]
                if b["reason"].startswith("denial_record_unread: ")]
    assert reason.startswith("denial_record_unread: no transcript at "), reason
    assert "the harness said" not in reason and QUOTA not in reason, reason
    assert run.exec["denialRecord"]["result"] == dr.UNREAD
    unread = "denial_record_unread: the transcript does not end with the session's last word"
    result = {"is_error": True, "text": QUOTA, "session_id": "session-REQ-901"}
    assert orch._unread_reason(unread, result, 1, "awaiting_approval") == unread
    assert orch._unread_reason(unread, result, 1, None) == (
        "%s; the harness said, rc 1: %s" % (unread, QUOTA))
    assert orch._unread_reason(unread, dict(result, is_error=False), 1, None) == unread


@pytest.mark.parametrize("case", ["read-raises", "prompt-gone"])
def test_a_read_that_cannot_be_made_blocks_the_run(tmp_path, monkeypatch, case):
    """REQ-662 ADR-24, Phase 5 (F21): the engine's two guards around the read. A reader that
    raises is an unread record naming the exception's type, never a crash of the supervisor
    and never `read`; a prompt file gone by the launch's exit leaves no prompt to bind by, and
    reads `unread`. Either blocks the run with `denial_record_unread: <reason>`, though the
    transcript is whole and clean."""
    box = eh.transcript_sandbox(tmp_path, monkeypatch)
    eh.transcript_at_exit(monkeypatch, box.home,
                          launch=lambda prompt: eh.agy_turn(prompt, [("ok", "ls")]))
    if case == "read-raises":
        def boom(*args, **kw):
            raise RuntimeError("a reader bug")
        monkeypatch.setattr(dr, "read", boom)
        why = "denial_record_unread: the transcript could not be read: RuntimeError"
    else:
        reap = se.Orchestrator.reap

        def reaped(self, run, pid):
            left = reap(self, run, pid)
            os.unlink(run.file(run.exec["promptPath"]))
            return left
        monkeypatch.setattr(se.Orchestrator, "reap", reaped)
        why = ("denial_record_unread: the engine sent no prompt, so no record can be bound to "
               "the launch")
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    state = run.read_primary_state()
    assert run.status == "blocked", (run.status, state.get("blockers"))
    assert why in [b["reason"] for b in state["blockers"]], state["blockers"]
    assert why in run.doc["notes"]
    assert run.exec["denialRecord"]["result"] == dr.UNREAD
    assert [e["argv"] for e in _transcript_events(box, run)] == [[dr.UNREAD, "0"]]
    assert not box.calls("pr_merge")
