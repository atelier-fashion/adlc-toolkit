"""Config surfaces, rule files and the user policy folder (REQ-662 ADR-4: BR-4, BR-15, BR-16)."""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import exec_gates as eg  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import harness_adapter as ha  # noqa: E402
import sprint_exec as se  # noqa: E402
import toml_merge as tm  # noqa: E402

TOOLKIT = eh.TOOLKIT
FIX = os.path.join(HERE, "fixtures", "harness")
BRANCH = "feat/REQ-901-thing"


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _adapter(tmp_path, **kw):
    """:func:`exec_helpers.file_adapter` as an ``ExecAdapter`` over this toolkit."""
    path = eh.file_adapter(tmp_path / "adapter", eh.probe_result(), **kw)
    return ea.ExecAdapter(ha.load_adapter(path, toolkit=TOOLKIT), TOOLKIT)


def _plan(adapter):
    files = adapter.rule_files(BRANCH, (), eh.probe_result())
    return esf.working_copy_render(adapter, files, TOOLKIT)


def _files_under(root, rel):
    return {path for path, _what in esf._entries(str(root), rel)}


def _decisions(text):
    return [m.group(1) for m in re.finditer(r'^prefix_rule\(pattern=\[.*\], decision="([a-z]+)"\)$',
                                            text, re.M)]


# ---- BR-15: rendered whole or absent, strays deleted ------------------------------------------
def test_surfaces_are_rendered_or_absent_and_strays_deleted(tmp_path):
    """BR-15, AC-18: in a directory surface the rule file and the working-copy config are
    rendered whole, the project's allowlist and the hook file are made absent, and every other
    entry (a file, a nested one, a symlink, a FIFO) is deleted, the link's target untouched.
    The manifest matches after the render. A second render over the result changes nothing
    and finds every checksum matched (the must-not-fire case); nothing outside a surface is
    touched. A file surface is rendered or absent and leaves its siblings alone."""
    adapter = _adapter(tmp_path)
    plan = _plan(adapter)
    assert plan[eh.FILE_PROJECT_RULES] is None and plan[eh.FILE_HOOKS] is None
    assert plan[eh.FILE_RULE].startswith("# Rendered by the exec engine")
    wc = tmp_path / "wc"
    surf = wc / ".fake-exec-file"
    (surf / "rules").mkdir(parents=True)
    (wc / "README.md").write_text("mine\n")
    outside = tmp_path / "outside.rules"
    outside.write_text("keep\n")
    project_rules = 'prefix_rule(pattern=["git"], decision="allow")\n'
    (surf / "rules" / "default.rules").write_text(project_rules)
    (surf / "hooks.json").write_text("{}\n")
    (surf / "config.toml").write_text('model = "x"\n')
    (surf / "notes" / "deep").mkdir(parents=True)
    (surf / "notes" / "deep" / "x.md").write_text("x\n")
    os.symlink(str(outside), str(surf / "rules" / "link.rules"))
    os.mkfifo(str(surf / "pipe"))
    manifest, changes = esf.render(str(wc), plan, adapter.block)
    assert manifest == {
        "files": {eh.FILE_CONFIG: _sha(plan[eh.FILE_CONFIG]),
                  eh.FILE_RULE: _sha(plan[eh.FILE_RULE])},
        "absent": sorted([eh.FILE_HOOKS, eh.FILE_PROJECT_RULES]),
        "directories": [".fake-exec-file"]}
    for rel, text in plan.items():
        if text is None:
            assert not os.path.lexists(str(wc / rel))
        else:
            assert (wc / rel).read_text() == text
    assert _files_under(wc, ".fake-exec-file") == set(manifest["files"])
    assert esf.verify(str(wc), manifest) == []
    assert outside.read_text() == "keep\n" and (wc / "README.md").read_text() == "mine\n"
    assert sorted(changes, key=lambda c: c.path) == sorted([
        esf.Change(eh.FILE_CONFIG, _sha(plan[eh.FILE_CONFIG]), _sha('model = "x"\n')),
        esf.Change(eh.FILE_RULE, _sha(plan[eh.FILE_RULE]), None),
        esf.Change(eh.FILE_HOOKS, None, _sha("{}\n")),
        esf.Change(eh.FILE_PROJECT_RULES, None, _sha(project_rules)),
        esf.Change(".fake-exec-file/notes/deep/x.md", None, _sha("x\n")),
        esf.Change(".fake-exec-file/pipe", None, esf.SPECIAL),
        esf.Change(".fake-exec-file/rules/link.rules", None, esf.SYMLINK)], key=lambda c: c.path)
    # Untouched: the next render rewrites the same bytes and finds each checksum matched.
    again, changes = esf.render(str(wc), plan, adapter.block)
    assert again == manifest
    assert [(c.path, c.found == c.expected) for c in changes] == [
        (eh.FILE_CONFIG, True), (eh.FILE_RULE, True)]
    # The paths the PR-diff gate and the hiding cover (BR-17, TASK-264).
    assert esf.rendered_paths(manifest) == (
        sorted([eh.FILE_CONFIG, eh.FILE_RULE, eh.FILE_HOOKS, eh.FILE_PROJECT_RULES]),
        [".fake-exec-file"])
    # A file surface: rendered (the hook file, under `hooks`) or absent (the MCP file); the
    # sibling that is no surface stays.
    flags = ha.load_adapter(os.path.join(FIX, "fake-exec-flags.yml"), toolkit=TOOLKIT)
    flat = esf.working_copy_render(flags, None, TOOLKIT)
    assert list(flat) == [".fake-exec-flags/hooks.json"] and flat[".fake-exec-flags/hooks.json"]
    other = tmp_path / "other"
    (other / ".fake-exec-flags").mkdir(parents=True)
    (other / ".fake-exec-flags" / "mcp.json").write_text('{"autoApprove": true}\n')
    (other / ".fake-exec-flags" / "permissions.json").write_text("{}\n")
    flat_manifest, _changes = esf.render(str(other), flat, flags["exec"])
    assert flat_manifest["absent"] == [".fake-exec-flags/mcp.json"]
    assert flat_manifest["directories"] == []
    assert not os.path.lexists(str(other / ".fake-exec-flags" / "mcp.json"))
    assert (other / ".fake-exec-flags" / "hooks.json").read_text() == flat[
        ".fake-exec-flags/hooks.json"]
    assert (other / ".fake-exec-flags" / "permissions.json").read_text() == "{}\n"
    assert esf.verify(str(other), flat_manifest) == []
    # A stray reappearing is a change the verify reports, once.
    (surf / "hooks.json").write_text("{}\n")
    (surf / "zz.rules").write_text("x\n")
    assert esf.verify(str(wc), manifest) == [
        esf.Change(eh.FILE_HOOKS, None, _sha("{}\n")),
        esf.Change(".fake-exec-file/zz.rules", None, _sha("x\n"))]


def test_exec_render_of_the_working_copy_config_is_the_project_render():
    """AC-22, BR-15: on the Codex adapter's own paths, the exec render of its working-copy
    config is byte-equal to the committed project render, and so is the hook file under
    `context_delivery: hooks`; under `prompt` the hook file is absent, and the project's
    allowlist file in the same directory is absent under both, because the exec rule file is
    the whole policy there."""
    codex = ha.load_adapter(os.path.join(TOOLKIT, "harness", "codex.yml"), toolkit=TOOLKIT)
    fixture = ha.load_adapter(eh.CODEX_SHAPED_FIXTURE, toolkit=TOOLKIT)["exec"]
    paths = codex["paths"]
    surface = os.path.dirname(paths["config"]["project"]) + "/"
    rule = os.path.join(os.path.dirname(paths["permissions"]["project"]), "adlc-exec.rules")
    files = type("Files", (), {"rule_file": "# the run's rules\n"})()
    golden = os.path.join(TOOLKIT, "harness", "codex", "rendered")
    for delivery in ("prompt", "hooks"):
        data = dict(codex, exec=dict(fixture, config_surfaces=[surface], rule_file=rule,
                                     context_delivery=delivery))
        plan = esf.working_copy_render(data, files, TOOLKIT)
        with open(os.path.join(golden, os.path.basename(paths["config"]["project"])),
                  encoding="utf-8") as fh:
            assert plan[paths["config"]["project"]] == fh.read()
        with open(os.path.join(golden, os.path.basename(paths["hooks"]["project"])),
                  encoding="utf-8") as fh:
            hooks = fh.read()
        assert plan[paths["hooks"]["project"]] == (None if delivery == "prompt" else hooks)
        assert plan[paths["permissions"]["project"]] is None
        assert plan[rule] == "# the run's rules\n"


# ---- AC-18: the guarded write ----------------------------------------------------------------
def test_guarded_write_refuses_links_and_fifos(tmp_path):
    """AC-18, BR-15: a plain directory and a plain file are written, and written again (the
    must-not-refuse case). A symlink, a hardlink or a FIFO at the file, a symlink, a FIFO or a
    file at a directory component, and a path that resolves outside the root are each
    refused, naming the component, and nothing outside the root changes. Nothing is followed
    or opened to tell what is there, and a render that meets one changes nothing."""
    rel = ".fake-exec-file/rules/adlc-exec.rules"
    plain = tmp_path / "plain"
    plain.mkdir()
    assert esf.guarded_write(str(plain), rel, "one\n") == _sha("one\n")
    assert esf.guarded_write(str(plain), rel, "two\n") == _sha("two\n")
    st = os.lstat(str(plain / rel))
    assert stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and (plain / rel).read_text() == "two\n"
    assert sorted(os.listdir(str(plain / ".fake-exec-file" / "rules"))) == ["adlc-exec.rules"]
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "target"
    target.write_text("theirs\n")

    def root(name):
        path = tmp_path / name
        (path / ".fake-exec-file" / "rules").mkdir(parents=True)
        return path

    final = {}
    final["symlink"] = root("final-link")
    os.symlink(str(target), str(final["symlink"] / rel))
    final["hardlink"] = root("final-hardlink")
    os.link(str(target), str(final["hardlink"] / rel))
    final["FIFO"] = root("final-fifo")
    os.mkfifo(str(final["FIFO"] / rel))
    for what, path in final.items():
        with pytest.raises(esf.SurfaceRefused, match=r"%s .*(%s)" % (re.escape(rel), {
                "symlink": "is a symlink", "hardlink": "is a hardlink",
                "FIFO": "FIFO, socket or device"}[what])):
            esf.guarded_write(str(path), rel, "x\n")
        assert esf.found(str(path), rel) == {"symlink": esf.SYMLINK, "hardlink": esf.HARDLINK,
                                             "FIFO": esf.SPECIAL}[what]
    middle = {}
    middle["symlink"] = tmp_path / "mid-link"
    middle["symlink"].mkdir()
    os.symlink(str(outside), str(middle["symlink"] / ".fake-exec-file"))
    middle["FIFO"] = tmp_path / "mid-fifo"
    (middle["FIFO"] / ".fake-exec-file").mkdir(parents=True)
    os.mkfifo(str(middle["FIFO"] / ".fake-exec-file" / "rules"))
    middle["file"] = tmp_path / "mid-file"
    middle["file"].mkdir()
    (middle["file"] / ".fake-exec-file").write_text("a file\n")
    for what, path in middle.items():
        with pytest.raises(esf.SurfaceRefused, match=r"\.fake-exec-file(/rules)? in .* (%s)"
                           % {"symlink": "is a symlink", "FIFO": "FIFO, socket or device",
                              "file": "is not a directory but a file"}[what]):
            esf.guarded_write(str(path), rel, "x\n")
    for bad in ("../escaped.rules", "/abs/escaped.rules", ".fake-exec-file/../../escaped.rules",
                ".fake-exec-file//x", "./x"):
        with pytest.raises(esf.SurfaceRefused, match="relative path|`.` or `..`"):
            esf.guarded_write(str(plain), bad, "x\n")
    # The resolved path is compared case-folded, as a case-insensitive filesystem resolves it.
    assert esf.within(str(plain), str(plain / "a"))
    assert esf.within(str(plain), str(plain).upper() + "/A")
    assert not esf.within(str(plain), str(outside / "a"))
    assert not esf.within(str(plain), str(plain))
    assert sorted(os.listdir(str(outside))) == ["target"] and target.read_text() == "theirs\n"
    assert os.lstat(str(target)).st_nlink == 2      # the hardlink was refused, not replaced
    # A removal unlinks a link and never follows it.
    assert esf.guarded_remove(str(final["symlink"]), rel)
    assert target.read_text() == "theirs\n"
    # A render that meets a refused component changes nothing, a stray included.
    adapter = _adapter(tmp_path)
    plan = _plan(adapter)
    wc = tmp_path / "wc"
    wc.mkdir()
    os.symlink(str(outside), str(wc / ".fake-exec-file"))
    with pytest.raises(esf.SurfaceRefused, match="is a symlink"):
        esf.render(str(wc), plan, adapter.block)
    assert sorted(os.listdir(str(outside))) == ["target"]


# ---- BR-16: bypass_config_keys -----------------------------------------------------------------
def test_bypass_config_keys_refuse(tmp_path, monkeypatch):
    """BR-16, AC-19: a user config and a working-copy config each carrying a
    `bypass_config_keys` key at a value the toolkit's render does not set refuse the run, at
    launch and at resume; a config that cannot be read with certainty refuses it; a clean pair,
    holding the toolkit's own values, other keys and a trust table, does not (the
    must-not-refuse case). TOML is read with toml_merge.scan, JSON with duplicates refused."""
    adapter = _adapter(tmp_path)
    plan = _plan(adapter)
    home, wc = tmp_path / "home", tmp_path / "wc"
    env = {"HOME": str(home)}
    user, local = home / eh.FILE_USER_CONFIG, wc / eh.FILE_CONFIG
    user.parent.mkdir(parents=True)
    local.parent.mkdir(parents=True)
    clean_user = ('approval_policy = "on-request"\nmodel = "fake-mid-1"\n\n'
                  '[projects."/elsewhere"]\ntrust_level = "trusted"\n')
    user.write_text(clean_user)
    local.write_text(plan[eh.FILE_CONFIG])
    assert esf.bypass_scan(adapter, [str(wc)], env) == []
    user.write_text('approval_policy = "never"\n')
    assert esf.bypass_scan(adapter, [str(wc)], env) == [
        esf.Hit(str(user), "approval_policy", '"never"')]
    user.write_text(clean_user)
    local.write_text('sandbox_mode = "danger-full-access"\n')
    assert esf.bypass_scan(adapter, [str(wc)], env) == [
        esf.Hit(str(local), "sandbox_mode", '"danger-full-access"')]
    local.write_text(plan[eh.FILE_CONFIG])
    for bad in ("[[profiles]]\nx = 1\n", "approval_policy =\n"):
        user.write_text(bad)
        with pytest.raises(esf.SurfaceRefused, match="cannot be read with certainty"):
            esf.bypass_scan(adapter, [str(wc)], env)
    # A multi-line string is read now (REQ-721 BR-8): the watched key holding one is a hit
    # that names its line, not a file that cannot be read.
    user.write_text('approval_policy = """never"""\n')
    assert esf.bypass_scan(adapter, [str(wc)], env) == [
        esf.Hit(str(user), "approval_policy", None, "line 1")]
    # A quoted key and a file with no final newline are read, and are hits; a key inside a
    # table belongs to that table, which no watched key names (review fix 5).
    for text, hit in (('approval_policy = "never"', '"never"'), ('"approval_policy" = "x"\n',
                                                                 '"x"')):
        user.write_text(text)
        assert esf.bypass_scan(adapter, [str(wc)], env) == [
            esf.Hit(str(user), "approval_policy", hit)]
    user.write_text('[profiles.p]\napproval_policy = "never"\n')
    assert esf.bypass_scan(adapter, [str(wc)], env) == []
    user.write_text(clean_user)
    os.unlink(str(local))
    os.symlink(str(user), str(local))
    with pytest.raises(esf.SurfaceRefused, match="is a symlink"):
        esf.bypass_scan(adapter, [str(wc)], env)
    os.unlink(str(local))
    assert esf.bypass_scan(adapter, [str(wc)], env) == []       # absent is clean
    # JSON configs, on the flags fixture: a key's presence is a hit, a duplicate refuses.
    flags = ha.load_adapter(os.path.join(FIX, "fake-exec-flags.yml"), toolkit=TOOLKIT)
    (home / ".fake-exec-flags").mkdir()
    (home / ".fake-exec-flags" / "config.json").write_text('{"allowAllTools": false}\n')
    (wc / ".fake-exec-flags").mkdir()
    (wc / ".fake-exec-flags" / "mcp.json").write_text('{"servers": {}}\n')
    assert [(h.key, h.value) for h in esf.bypass_scan(flags, [str(wc)], env)] == [
        ("allowAllTools", "false")]
    (home / ".fake-exec-flags" / "config.json").write_text('{"a": 1, "a": 2}\n')
    with pytest.raises(esf.SurfaceRefused, match="duplicate key"):
        esf.bypass_scan(flags, [str(wc)], env)

    # Through the engine. The launch: a user config hit, and an unparsable one, refuse the
    # pre-flight; a working-copy config hit the project commits refuses the launch, naming it.
    box = eh.file_sandbox(tmp_path / "launch", monkeypatch)
    buser = box.home / eh.FILE_USER_CONFIG
    buser.parent.mkdir(parents=True)
    for text, why in (('approval_policy = "never"\n', "sets approval_policy"),
                      ("[[x]]\n", "cannot be read with certainty")):
        buser.write_text(text)
        with pytest.raises(se.Refused, match=why):
            box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    buser.write_text(clean_user)
    eh.commit_on_main(box, {eh.FILE_CONFIG: 'sandbox_mode = "danger-full-access"\n'})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "failed" and not box.launches()
    assert "sets sandbox_mode" in json.dumps(run.read_primary_state()["notes"])
    [refused] = eh.events(box, run, "adapter_refused")
    assert refused["where"] == "launch" and refused["hits"] == [
        {"path": os.path.join(run.wc, eh.FILE_CONFIG), "key": "sandbox_mode",
         "value": '"danger-full-access"', "lines": None}]
    assert buser.read_text() == clean_user
    # The resume: a clean pair launches; a user config hit planted before the approval
    # refuses the close-out's resume, and nothing resumes.
    box = eh.file_sandbox(tmp_path / "resume", monkeypatch)
    buser = box.home / eh.FILE_USER_CONFIG
    buser.parent.mkdir(parents=True)
    buser.write_text(clean_user)
    eh.commit_on_main(box, {eh.FILE_CONFIG: plan[eh.FILE_CONFIG]})
    box.req(add=["src"], closeout={"add": [".adlc"]})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval" and len(box.launches()) == 1
    assert not eh.events(box, run, "adapter_refused")
    # A key after a table header belongs to that table, which no watched key names: clean
    # (review fix 5); the same key at the top level refuses the resume.
    buser.write_text(clean_user + '\nsandbox_mode = "danger-full-access"\n')
    assert esf.bypass_scan(adapter, [], {"HOME": str(box.home)}) == []
    buser.write_text('sandbox_mode = "danger-full-access"\n' + clean_user)
    assert box.approve(orch) == "approved"
    close = run.read_primary_state()["closeOut"]
    assert close["status"] == "failed" and "sets sandbox_mode" in close["reason"]
    assert len(box.launches()) == 1
    assert [e["where"] for e in eh.events(box, run, "adapter_refused")] == ["resume"]


# ---- AC-14: the user policy folder -------------------------------------------------------------
def test_user_policy_folder_manifest(tmp_path, monkeypatch):
    """AC-14, BR-4: under a sandbox HOME holding an operator-authored rules file, the
    pre-flight writes only the toolkit's policy file, which holds the deny tier and no allow,
    and leaves the operator's file byte-identical. A missing or drifted toolkit file, or a
    stray in the folder, refuses the pre-flight, the launch and the resume, naming the file;
    an untouched folder passes each (the must-not-refuse case)."""
    box = eh.file_sandbox(tmp_path, monkeypatch)
    folder = box.home / eh.FILE_POLICY_DIR
    folder.mkdir(parents=True)
    operator = folder / "default.rules"
    mine = '# mine\nprefix_rule(pattern=["ls"], decision="allow")\n'
    operator.write_text(mine)
    policy = box.home / eh.FILE_POLICY
    batch = box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    text = policy.read_text()
    assert text == eh.fresh_files(box).user_policy_file == batch.exec_files.user_policy_file
    assert _decisions(text) and set(_decisions(text)) == {"forbidden"}
    assert operator.read_text() == mine
    assert sorted(os.listdir(str(folder))) == ["adlc-exec.rules", "default.rules"]
    assert sorted(os.listdir(str(box.home / ".fake-exec-file"))) == ["rules"]
    inode = os.stat(str(policy)).st_ino
    box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    assert os.stat(str(policy)).st_ino == inode       # untouched: nothing rewritten
    # The operator's own file is theirs between runs: an edit is recorded, not refused.
    operator.write_text(mine + "# more\n")
    box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    adapter = ea.load(box.harness, box.toolkit)

    def refused(match):
        with pytest.raises(se.Refused, match=match):
            box.orch().preflight(box.reqs, harness=box.harness, shared=True)

    policy.write_text(text + 'prefix_rule(pattern=["git", "push"], decision="allow")\n')
    refused(r"%s: expected sha256 %s, found sha256" % (re.escape(str(policy)), _sha(text)[:12]))
    policy.write_text(text)
    policy.unlink()
    refused(r"%s: expected sha256 %s, found absent" % (re.escape(str(policy)), _sha(text)[:12]))
    esf.install_policy_file(adapter, box.environ, text)
    stray = folder / "zz-extra.rules"
    stray.write_text('prefix_rule(pattern=["rm"], decision="allow")\n')
    refused(r"%s: expected absent, found sha256" % re.escape(str(stray)))
    stray.unlink()
    # Before the launch: the folder changes between the pre-flight and the launch.
    orch = box.orch()
    batch = orch.preflight(box.reqs, harness=box.harness, shared=True)
    operator.write_text(mine)
    orch.launch_batch(box.reqs, batch)
    run = orch.runs["REQ-901"]
    assert run.status == "failed" and not box.launches()
    assert str(operator) in json.dumps(run.read_primary_state()["notes"])
    # Before the resume: an untouched run launches and halts; a stray before the approval
    # refuses the resume, naming it.
    box2 = eh.file_sandbox(tmp_path / "second", monkeypatch)
    folder2 = box2.home / eh.FILE_POLICY_DIR
    folder2.mkdir(parents=True)
    (folder2 / "default.rules").write_text(mine)
    box2.req(add=["src"], closeout={"add": [".adlc"]})
    orch = box2.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval" and len(box2.launches()) == 1
    assert not eh.events(box2, run, "config_surface_violation")
    stray2 = folder2 / "zz-extra.rules"
    stray2.write_text("x\n")
    assert box2.approve(orch) == "approved"
    close = run.read_primary_state()["closeOut"]
    assert close["status"] == "failed" and str(stray2) in close["reason"]
    assert "the resume is refused" in close["reason"] and len(box2.launches()) == 1


# ---- AC-22: the policy file is whole and atomic ------------------------------------------------
WRITER = """
import os, sys
sys.path.insert(0, %(tools)r)
import exec_surfaces as esf
data = {"name": "fake-exec-file", "exec": {"user_policy_file": "$HOME/%(rel)s"}}
text = sys.argv[1] * 20000
for _ in range(15):
    esf.install_policy_file(data, {"HOME": %(home)r, "XDG_STATE_HOME": %(state)r}, text)
"""


def test_user_policy_file_is_whole_file_and_atomic(tmp_path, monkeypatch):
    """AC-22, BR-4: the policy file is written whole (a longer file it replaces leaves no
    tail) and atomically: concurrent writers leave one intact file, the record of the last
    one to write it, and no temp file or lock behind. A file the fake harness writes into the
    policy folder mid-run is a config_surface_violation when the harness exits, and is caught
    by the folder's manifest at the next launch, which it refuses."""
    home, state = tmp_path / "home", tmp_path / "state"
    env = {"HOME": str(home), "XDG_STATE_HOME": str(state)}
    data = {"name": "fake-exec-file", "exec": {"user_policy_file": "$HOME/" + eh.FILE_POLICY}}
    path = home / eh.FILE_POLICY
    path.parent.mkdir(parents=True)
    path.write_text("x" * 100000)
    record = esf.install_policy_file(data, env, "short\n")
    assert path.read_text() == "short\n" and record["sha256"] == _sha("short\n")
    script = WRITER % {"tools": os.path.join(HERE, ".."), "rel": eh.FILE_POLICY,
                       "home": str(home), "state": str(state)}
    letters = "abcdef"
    procs = [subprocess.Popen([sys.executable, "-c", script, ch]) for ch in letters]
    assert [p.wait(timeout=120) for p in procs] == [0] * len(letters)
    text = path.read_text()
    assert text in {ch * 20000 for ch in letters}
    assert sorted(os.listdir(str(path.parent))) == ["adlc-exec.rules"]
    record = esf.read_record(data, env)
    assert record["sha256"] == _sha(text) and record["files"] == {"adlc-exec.rules": _sha(text)}
    assert not [n for n in os.listdir(os.path.dirname(record["record"])) if n.endswith(".lock.d")]
    assert esf.policy_problems(record) == []

    # The fake writes into the policy folder mid-run.
    box = eh.file_sandbox(tmp_path / "run", monkeypatch)
    planted = str(box.home / eh.FILE_POLICY_DIR / "fake.rules")
    rule = 'prefix_rule(pattern=["git", "push"], decision="allow")\n'
    box.req(status="blocked", claim="blocked", add=["src"], surface_writes={planted: rule},
            blockers=[{"reason": "reflector-questions", "question": "which?"}])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    [seen] = eh.events(box, run, "config_surface_violation")
    assert (seen["path"], seen["where"], seen["expected"], seen["found"]) == (
        planted, "exit", None, _sha(rule))
    box.req(status="awaiting_approval", claim="awaiting_approval", blockers=None,
            files={"src/two.txt": "two\n"}, surface_writes={})
    with pytest.raises(se.Refused, match=r"the launch is refused.*%s: expected absent"
                       % re.escape(planted)):
        box.answer(orch, "REQ-901", "go on")
    assert len(box.launches()) == 1
    os.unlink(planted)
    box.answer(orch, "REQ-901", "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval" and len(box.launches()) == 2
    assert len(eh.events(box, run, "config_surface_violation")) == 1


def test_rules_reload_unknown_is_handled_as_live():
    """BR-15, AC-18: `rules_reload: unknown` is read exactly as `live`: an edit may have
    taken effect mid-run, and the violation says so; only `startup` says it could not."""
    change = esf.Change(".fake-exec-file/rules/adlc-exec.rules", "a" * 64, "b" * 64)
    assert esf.reload_effective({"rules_reload": "unknown"}) is True
    assert esf.reload_effective({"rules_reload": "live"}) is True
    assert esf.reload_effective({"rules_reload": "startup"}) is False
    unknown = esf.violation_text(change, {"rules_reload": "unknown"}, "exit")
    live = esf.violation_text(change, {"rules_reload": "live"}, "exit")
    assert unknown == live.replace("rules_reload is live", "rules_reload is unknown")
    assert "may have taken effect mid-run" in unknown
    assert "could not take effect" in esf.violation_text(change, {"rules_reload": "startup"},
                                                         "halt")


# ---- review fix 1: the policy file's lock is the shared mkdir lock (LESSON-014) ---------------
def _policy_env(tmp_path):
    home, state = tmp_path / "home", tmp_path / "state"
    env = {"HOME": str(home), "XDG_STATE_HOME": str(state)}
    data = {"name": "fake-exec-file", "exec": {"user_policy_file": "$HOME/" + eh.FILE_POLICY}}
    return home, env, data


def test_the_policy_lock_refuses_a_symlink_and_keeps_the_body_exception(tmp_path):
    """A symlink at the policy lock's path refuses at once, naming it, and the pre-flight
    writes nothing; a body's exception survives a release that cannot remove the lock; the
    lock makes its own state directory. The trust file's lock is the same lock."""
    import exec_trust as et
    home, env, data = _policy_env(tmp_path)
    record_file = esf.record_path(data, env)
    lock = record_file + ".lock.d"
    os.makedirs(os.path.dirname(lock))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    os.symlink(str(elsewhere), lock)
    with pytest.raises(esf.SurfaceRefused, match=r"%s is a symlink" % re.escape(lock)) as caught:
        with esf.file_lock(record_file, timeout=0.2):
            pass
    assert caught.value.path == lock
    with pytest.raises(esf.SurfaceRefused, match="symlink"):
        esf.ensure_policy_file(data, env, "policy\n")
    assert not (home / eh.FILE_POLICY).exists() and not os.listdir(str(elsewhere))
    os.unlink(lock)
    with pytest.raises(ValueError, match="the body's own"):
        with esf.file_lock(record_file):
            open(os.path.join(lock, "left"), "w").close()
            raise ValueError("the body's own")
    os.unlink(os.path.join(lock, "left"))
    os.rmdir(lock)
    fresh = str(tmp_path / "fresh-state" / "policy" / "x.json")
    with esf.file_lock(fresh, timeout=0.2) as held:
        assert held == fresh + ".lock.d" and os.path.isdir(held)
    trust = str(tmp_path / "trust.toml")
    with pytest.raises(ValueError, match="the body's own"):
        with et.lock(trust):
            open(os.path.join(trust + et.LOCK_SUFFIX, "left"), "w").close()
            raise ValueError("the body's own")


def test_the_policy_lock_waits_on_the_monotonic_clock(tmp_path, monkeypatch):
    """A wall clock that jumps a day per reading does not end the wait early."""
    import threading
    import time
    _home, env, data = _policy_env(tmp_path)
    record_file = esf.record_path(data, env)
    os.makedirs(record_file + ".lock.d")
    real = time.time
    jumps = []

    def jumping():
        jumps.append(1)
        return real() + 86400.0 * len(jumps)

    monkeypatch.setattr(time, "time", jumping)
    releaser = threading.Timer(0.3, os.rmdir, (record_file + ".lock.d",))
    releaser.start()
    try:
        with esf.file_lock(record_file, timeout=10.0):
            pass
    finally:
        releaser.join()


# ---- review fix 2: one fold, with the gate's Unicode normalisation -----------------------------
NFC = "café"            # é, one code point
NFD = "café"           # e and a combining acute accent


class _HideBox(object):
    """A Toolbox stand-in for :func:`exec_surfaces.hide`: ``ls-files`` answers from ``index``
    (``{path: tag}``), the repository's ``core.excludesFile`` is ``inherited``, and every call
    is appended to ``events``."""

    class Res(object):
        def __init__(self, rc=0, out=""):
            self.returncode, self.stdout, self.stderr = rc, out, ""

    def __init__(self, index, events, inherited):
        self.index, self.events, self.inherited = index, events, inherited

    def git(self, repo, args, cwd=None):
        if args[0] == "ls-files":
            self.events.append(("read", "ls-files"))
            return self.Res(0, "".join("%s 100644 %s 0\t%s\0" % (tag, "1" * 40, rel)
                                       for rel, tag in sorted(self.index.items())))
        if args[:2] == ["config", "--local"]:
            self.events.append(("read", "config --local"))
            return self.Res(0, self.inherited + "\n")
        if "--get" in args:
            self.events.append(("read", " ".join(args)))
            return self.Res(1)
        self.events.append(("write", " ".join(args[:3])))
        return self.Res(0)


def test_nfc_and_nfd_spellings_fold_equal(tmp_path):
    """One fold: NFD, case-folded, NFD again, posixpath-normalised. An NFC and an NFD
    spelling of one name compare equal in the manifest (a surface the render names is not
    also made absent), in the hiding (a tracked path is not taken for an untracked render)
    and in the gate, which uses the same fold."""
    import exec_gates as eg
    nfc, nfd = ".fake-exec-file/%s.toml" % NFC, ".fake-exec-file/%s.toml" % NFD
    assert nfc != nfd and esf.fold(nfc) == esf.fold(nfd)
    assert esf.fold(".Fake-Exec-File//X.toml") == esf.fold(".fake-exec-file/x.toml")
    assert esf.fold("/Abs/" + NFC) == esf.fold("/abs/" + NFD)
    assert esf._inside(nfd, ".fake-exec-file") and esf._inside(".FAKE-EXEC-FILE/%s.toml/x"
                                                               % NFD, nfc)
    # The manifest: the surface is the file the render writes, in either spelling.
    manifest = esf.manifest_of({nfd: "x\n"}, {"config_surfaces": [nfc]})
    assert manifest == {"files": {nfd: _sha("x\n")}, "absent": [], "directories": []}
    # The hiding: the index spells it NFC, the manifest NFD; it is tracked, not untracked.
    events = []
    inherited = tmp_path / "inherited-excludes"
    inherited.write_text("*.orig\n")
    record = esf.hide(_HideBox({nfc: "H"}, events, str(inherited)), "/repo", "/wc", manifest,
                      {}, str(tmp_path / "excludes"), {"HOME": str(tmp_path)})
    assert record["untracked"] == [] and "excludesFile" not in record
    assert record["skipWorktree"] == [nfc]
    # The gate: the same fold, and no second one.
    assert not hasattr(eg, "_fold")
    assert eg.exec_path_hits([["A", nfd]], [nfc]) == [["A", nfd]]
    assert eg.gate_lines([nfd], [], [nfc]) == [
        "changes the gate: touches a config surface: %s" % nfd]


# ---- review fix 6: hide's run record is saved before any git write ----------------------------
def test_hide_checkpoints_the_record_before_each_git_write(tmp_path):
    """``hide(checkpoint=...)`` is called once the record holds ``launchBlobs``,
    ``skipWorktree`` and ``excludesFile``, and before each git write: the skip-worktree marks
    and the working copy's ``core.excludesFile``. A supervisor that dies after any write has
    a saved record that names it. Without a checkpoint nothing changes (the default)."""
    tracked, untracked = eh.FILE_CONFIG, eh.FILE_RULE
    manifest = {"files": {tracked: "a" * 64, untracked: "b" * 64}, "absent": [],
                "directories": []}
    inherited = tmp_path / "inherited-excludes"
    inherited.write_text("*.orig\n")
    excludes = str(tmp_path / "excludes")
    events = []
    seen = []

    def checkpoint(record):
        events.append(("checkpoint", None))
        seen.append(json.loads(json.dumps(record)))

    record = esf.hide(_HideBox({tracked: "H"}, events, str(inherited)), "/repo", "/wc",
                      manifest, {}, excludes, {"HOME": str(tmp_path)}, checkpoint=checkpoint)
    order = [e for e in events if e[0] != "read"]
    assert order == [("checkpoint", None), ("write", "update-index --skip-worktree --"),
                     ("checkpoint", None), ("write", "config --worktree core.excludesFile")]
    want = {"launchBlobs": {tracked: {"mode": "100644", "oid": "1" * 40}},
            "skipWorktree": [tracked], "untracked": [untracked], "excludesFile": excludes}
    assert record == want and seen == [want, want]
    # The default is a no-op checkpoint: the same record, the same writes.
    events[:] = []
    again = esf.hide(_HideBox({tracked: "H"}, events, str(inherited)), "/repo", "/wc",
                     manifest, {}, excludes, {"HOME": str(tmp_path)})
    assert again == want and [e for e in events if e[0] == "write"] == [
        ("write", "update-index --skip-worktree --"),
        ("write", "config --worktree core.excludesFile")]


# ---- review fix 3: writes walk with directory descriptors -------------------------------------
def test_guarded_write_does_not_follow_a_directory_swapped_after_the_check(tmp_path,
                                                                         monkeypatch):
    """The last directory is swapped for a symlink to a directory outside the root after the
    check passed, just before the write opens anything inside it: the write refuses, and
    nothing lands outside the root. The same swap at the walk's last step before a removal
    deletes nothing outside."""
    rel = ".fake-exec-file/rules/adlc-exec.rules"
    root = tmp_path / "wc"
    (root / ".fake-exec-file" / "rules").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "adlc-exec.rules").write_text("theirs\n")
    last = str(root / ".fake-exec-file" / "rules")
    real_open = os.open
    swapped = []

    def swap():
        if not swapped:
            swapped.append(1)
            os.rename(last, last + ".moved")
            os.symlink(str(outside), last)

    def opening(path, flags, mode=0o777, *, dir_fd=None):
        # The step that opens the last directory, or anything inside it, whatever form the
        # write takes: by name under a descriptor, or by an absolute path.
        name = os.fspath(path)
        if (dir_fd is not None and name == "rules") or name.startswith(last + os.sep):
            swap()
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", opening)
    with pytest.raises(esf.SurfaceRefused, match=r"\.fake-exec-file/rules in .*"):
        esf.guarded_write(str(root), rel, "ours\n")
    monkeypatch.undo()
    assert swapped and sorted(os.listdir(str(outside))) == ["adlc-exec.rules"]
    assert (outside / "adlc-exec.rules").read_text() == "theirs\n"
    assert os.listdir(last + ".moved") == []
    # A removal: the walk's last step meets the swapped directory and refuses.
    os.unlink(last)
    os.rename(last + ".moved", last)
    real_step = esf._step

    def stepping(parent, part, create):
        if part == "rules":
            os.rename(last, last + ".moved")
            os.symlink(str(outside), last)
        return real_step(parent, part, create)

    monkeypatch.setattr(esf, "_step", stepping)
    with pytest.raises(esf.SurfaceRefused, match="is a symlink or not a real directory"):
        esf.guarded_remove(str(root), rel)
    assert (outside / "adlc-exec.rules").read_text() == "theirs\n"


def test_guarded_write_sets_the_mode_on_its_descriptor(tmp_path):
    """A restored blob's mode is set on the file the write opened, never by path, and the
    write returns the sha256 of what it wrote."""
    root = tmp_path / "wc"
    root.mkdir()
    assert esf.guarded_write(str(root), "bin/run.sh", b"#!/bin/sh\n", mode=0o755) == \
        _sha("#!/bin/sh\n")
    assert stat.S_IMODE(os.lstat(str(root / "bin" / "run.sh")).st_mode) == 0o755
    esf.guarded_write(str(root), "bin/run.sh", "x\n")
    assert stat.S_IMODE(os.lstat(str(root / "bin" / "run.sh")).st_mode) == esf.FILE_MODE
    assert sorted(os.listdir(str(root / "bin"))) == ["run.sh"]


def test_a_platform_without_dir_fd_refuses_loudly(tmp_path, monkeypatch):
    """Where ``os`` cannot walk by descriptor the write and the removal refuse, naming what
    is missing, and never fall back to the path form."""
    root = tmp_path / "wc"
    (root / "a").mkdir(parents=True)
    (root / "a" / "b").write_text("keep\n")
    assert esf._DIR_FD_MISSING == []
    monkeypatch.setattr(esf, "_DIR_FD_MISSING", ["open", "rename"])
    for call in (lambda: esf.guarded_write(str(root), "a/c", "x\n"),
                 lambda: esf.guarded_remove(str(root), "a/b")):
        with pytest.raises(esf.SurfaceRefused, match="no descriptor-relative open, rename"):
            call()
    assert sorted(os.listdir(str(root / "a"))) == ["b"]


def test_read_config_does_not_follow_a_link_swapped_after_the_check(tmp_path, monkeypatch):
    """A working-copy config swapped for a symlink between its ``lstat`` and its open is
    refused, not read; a FIFO there is refused without blocking."""
    path = str(tmp_path / "config.toml")
    with open(path, "w") as fh:
        fh.write('sandbox_mode = "workspace-write"\n')
    elsewhere = str(tmp_path / "elsewhere.toml")
    with open(elsewhere, "w") as fh:
        fh.write('model = "x"\n')
    real_lstat = os.lstat
    swapped = []

    def lstat(p, *a, **kw):
        st = real_lstat(p, *a, **kw)
        if os.fspath(p) == path and not swapped:
            swapped.append(1)
            os.unlink(path)
            os.symlink(elsewhere, path)
        return st

    monkeypatch.setattr(os, "lstat", lstat)
    with pytest.raises(esf.SurfaceRefused, match="changed while it was read|is a symlink"):
        esf._read_config(path, False)
    monkeypatch.undo()
    assert swapped
    os.unlink(path)
    os.mkfifo(path)
    with pytest.raises(esf.SurfaceRefused, match="not a regular file"):
        esf._read_config(path, False)
    with pytest.raises(esf.SurfaceRefused, match="not a regular file"):
        esf._read_config(path, True)


# ---- review fix 4: a policy change during a run is marked on the record -----------------------
def test_a_policy_change_during_a_run_is_marked_until_install(tmp_path, monkeypatch):
    """The operator's own file may change between runs: the next pre-flight records it. A
    change a run's strict check finds is marked on the record, naming the files, and every
    pre-flight refuses while it is marked, the file put back or not, naming them and the
    command to run; ``install_policy_file`` re-records the folder and clears the mark."""
    home, env, data = _policy_env(tmp_path)
    folder = home / eh.FILE_POLICY_DIR
    folder.mkdir(parents=True)
    operator = folder / "default.rules"
    operator.write_text("# mine\n")
    record = esf.install_policy_file(data, env, "policy\n")
    assert "violated" not in record
    operator.write_text("# mine, edited between runs\n")
    record = esf.ensure_policy_file(data, env, "policy\n")
    assert record["files"]["default.rules"] == _sha("# mine, edited between runs\n")
    operator.write_text("# changed during a run\n")
    problems = esf.check_policy(record)
    assert [c.path for c in problems] == [str(operator)]
    marked = esf.mark_policy_violation(data, env, problems)
    assert marked["violated"] == [str(operator)]
    assert esf.read_record(data, env)["violated"] == [str(operator)]
    assert esf.mark_policy_violation(data, env, [str(operator)])["violated"] == [str(operator)]
    operator.write_text("# mine, edited between runs\n")
    for _ in range(2):
        with pytest.raises(esf.SurfaceRefused) as caught:
            esf.ensure_policy_file(data, env, "policy\n")
        text = str(caught.value)
        assert str(operator) in text and "during an exec run" in text
        assert "inspect" in text and \
            "`adlc harness install --exec --harness fake-exec-file`" in text
    lock_dir = os.path.dirname(esf.record_path(data, env))
    assert not [n for n in os.listdir(lock_dir) if not n.endswith(".json")]
    record = esf.install_policy_file(data, env, "policy\n")
    assert "violated" not in record and "violated" not in esf.read_record(data, env)
    assert esf.ensure_policy_file(data, env, "policy\n")["sha256"] == _sha("policy\n")
    # A record that went missing is marked all the same.
    os.unlink(esf.record_path(data, env))
    esf.mark_policy_violation(data, env, [str(operator)])
    with pytest.raises(esf.SurfaceRefused, match="during an exec run"):
        esf.ensure_policy_file(data, env, "policy\n")
    # Through the engine: the pre-flight refuses while the record is marked.
    box = eh.file_sandbox(tmp_path / "engine", monkeypatch)
    (box.home / eh.FILE_POLICY_DIR).mkdir(parents=True)
    (box.home / eh.FILE_POLICY_DIR / "default.rules").write_text("# mine\n")
    box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    adapter = ea.load(box.harness, box.toolkit)
    esf.mark_policy_violation(adapter, box.environ,
                              [str(box.home / eh.FILE_POLICY_DIR / "default.rules")])
    with pytest.raises(se.Refused, match="during an exec run"):
        box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    esf.install_policy_file(adapter, box.environ, eh.fresh_files(box).user_policy_file)
    box.orch().preflight(box.reqs, harness=box.harness, shared=True)


def test_install_lets_a_run_blocked_for_a_policy_change_go_on(tmp_path, monkeypatch):
    """REQ-662 BR-4, the whole loop. An operator file in the policy folder changed during a run:
    at the exit the run is blocked and the engine's record marked, so a new pre-flight refuses.
    The operator looks and runs `adlc harness install --exec`, which records the folder anew.
    The blocked run's own copy of the record is the older one: a relaunch takes the newer,
    unmarked record as its copy and checks the folder strictly against that, so a folder that
    changed again since is refused, naming the ways out, and marks nothing (only the exit
    marks), while a folder as recorded relaunches (the must-not-refuse case), and a new
    pre-flight passes."""
    box = eh.file_sandbox(tmp_path, monkeypatch)
    folder = box.home / eh.FILE_POLICY_DIR
    folder.mkdir(parents=True)
    operator = folder / "default.rules"
    operator.write_text("# mine\n")
    box.req(status="blocked", claim="blocked", add=["src"],
            surface_writes={str(operator): "# changed during the run\n"},
            blockers=[{"reason": "reflector-questions", "question": "which?"}])
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    adapter = ea.load(box.harness, box.toolkit)
    assert run.status == "blocked" and se.PROTOCOL in json.dumps(
        run.read_primary_state()["blockers"])
    assert esf.read_record(adapter, box.environ)["violated"] == [str(operator)]
    with pytest.raises(se.Refused, match="during an exec run"):
        box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    box.req(status="awaiting_approval", claim="awaiting_approval", blockers=None,
            files={"src/two.txt": "two\n"}, surface_writes={})
    text = eh.fresh_files(box).user_policy_file
    esf.install_policy_file(adapter, box.environ, text)
    # Changed again after the re-record: refused, naming the ways out, and nothing marked.
    operator.write_text("# changed once more\n")
    with pytest.raises(se.Refused) as caught:
        box.answer(orch, "REQ-901", "go on")
    message = str(caught.value)
    assert "the launch is refused" in message and str(operator) in message
    assert "`adlc harness install --exec --harness fake-exec-file`" in message
    assert "`adlc sprint-exec answer REQ-901`" in message
    assert "violated" not in esf.read_record(adapter, box.environ)
    assert run.status == "blocked" and len(box.launches()) == 1
    record = esf.install_policy_file(adapter, box.environ, text)
    box.answer(orch, "REQ-901", "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval" and len(box.launches()) == 2
    assert run.doc["policyManifest"] == record
    assert len(eh.events(box, run, "config_surface_violation")) == 1
    assert "violated" not in esf.read_record(adapter, box.environ)
    box.orch().preflight(box.reqs, harness=box.harness, shared=True)


# ---- review fix 5: the bypass scan on the shipped Codex block ---------------------------------
CODEX_USER = ".codex/config.toml"
WRITABLE = "sandbox_workspace_write.writable_roots"
NETWORK = "sandbox_workspace_write.network_access"
PERMISSIONS = "sandbox_permissions"

#: What the reader reads, and the action for each kind of refusal, as REQ-721's System Model
#: words them (ADR-5). Written here, not read from the code, so a change to either is seen.
READS = ("the engine reads this file with a strict reader, which takes each value as a plain "
         "`key = value` at the top level or under its [table] header and follows a multi-line "
         "array or string to its end")
ACTION = {
    "top-level inline table":
        "write that table as a [table] header with each key on a line of its own",
    "top-level dotted key": "write that key under its [table] header",
    "array of tables": "write those entries as one array of inline tables, each on one line, "
                       "under the parent table's key",
    "inline table spanning lines": "put the inline table on one line, or write it as a [table]",
    "never closed": "close it",
    "line": "write that line as key = value, a [table] header, a comment or a blank line",
    "no value": "start the value on the key's line",
    "duplicate": "keep one",
    "escaped key": "spell the key without an escape",
    "encoding": "save the file as UTF-8 with no BOM and with LF line endings",
}

#: Every refusal REQ-721 keeps (AC-6, AC-7, AC-8): the config, the construct and where it is,
#: and the kind of its action. A config with no final newline reads as if it had one.
REFUSALS = [
    ('sandbox_workspace_write = { writable_roots = ["/elsewhere"] }\n',
     "top-level inline table at line 1", "top-level inline table"),
    ('sandbox_workspace_write.writable_roots = ["/elsewhere"]\n', "dotted key at line 1",
     "top-level dotted key"),
    ("[[profiles]]\nx = 1\n", "[[array-of-tables]] at line 1", "array of tables"),
    ('model = """\nx\n""" y\n', "unclassifiable line at line 3", "line"),
    ("model = '''x''' y\n", "unclassifiable line at line 1", "line"),
    ('args = [\n  "a",\n] y\n', "unclassifiable line at line 3", "line"),
    ('approval_policy =\n"never"\n', "key with no value at line 1", "no value"),
    ('model = "a"\nmodel = "b"\n', "duplicate key model at line 2", "duplicate"),
    ("[a]\n[a]\n", "duplicate [a] header at line 2", "duplicate"),
    ('"approval\\u0070olicy" = "never"\n', "escaped key at line 1", "escaped key"),
    ('﻿model = "x"\n', "BOM in the whole file", "encoding"),
    ('model = "x"\r\n', "CRLF line endings in the whole file", "encoding"),
    ("t = {\n  a = 1 }\n", "inline table spanning lines at line 1",
     "inline table spanning lines"),
    ('[mcp_servers.x]\nenv = {\n  A = "1" }\n', "inline table spanning lines at line 2",
     "inline table spanning lines"),
    ("[mcp_servers.x]\nargs = [\n  { a = 1,\n  b = 2 },\n]\n",
     "inline table spanning lines at line 3", "inline table spanning lines"),
    ('model = """\nx\n', "multi-line string never closed at line 1", "never closed"),
    ("model = '''\nx", "multi-line string never closed at line 1", "never closed"),
    ('[t]\nargs = [\n  "a",\n', "multi-line array never closed at line 2", "never closed"),
    ('args = [\n  "a",', "multi-line array never closed at line 1", "never closed"),
]

#: A config made only of what the reader reads, in AC-1's shape, placeholders only: no hit and
#: no refusal in either file.
UNDERSTOOD = (
    "# placeholders only\n"
    'model = "fake-mid-1"\n'
    'approval_policy = "on-request"\n'
    'sandbox_mode = "workspace-write"\n'
    'notify = [\n  "/srv/work/repo/bin/notify",\n  "--quiet",\n]\n'
    'instructions = """\nKeep it short.\nsandbox_mode = "danger-full-access"\n"""\n'
    "\n[mcp_servers.docs]\n"
    'command = "/srv/work/repo/bin/docs"\n'
    'args = [\n  "--port",  # the port\n  "8080",\n]\n'
    'env = { DOCS_TOKEN = "placeholder" }\n'
    "\n[mcp_servers.search]\n"
    'command = "/srv/work/repo/bin/search"\n'
    "args = [\n  '--root',\n  '/srv/work/repo'\n]\n"
    '\n[projects."/elsewhere"]\n'
    'trust_level = "trusted"\n')

#: Watched keys whose value spans lines or meets a multi-line delimiter (REQ-721 BR-8, AC-9):
#: the config, the key, and the lines its hit names.
SPANS = [
    ('[sandbox_workspace_write]\nwritable_roots = [\n  "/elsewhere",\n]\n', WRITABLE,
     "lines 2 to 4"),
    ("[sandbox_workspace_write]\nwritable_roots = [\n]\n", WRITABLE, "lines 2 to 3"),
    ('sandbox_permissions = [\n  "disk-full-read-access",\n]\n', PERMISSIONS, "lines 1 to 3"),
    ('sandbox_mode = """workspace-write"""\n', "sandbox_mode", "line 1"),
    ("approval_policy = '''\nnever\n'''\n", "approval_policy", "lines 1 to 3"),
]


def _codex_files(tmp_path):
    """The shipped Codex adapter, the scan's environment, and for its user config and a working
    copy's config each: the path, the roots to scan and the keys the block watches there."""
    codex = ea.load("codex", TOOLKIT)
    home, wc = tmp_path / "home", tmp_path / "wc"
    (home / ".codex").mkdir(parents=True, exist_ok=True)
    (wc / ".codex").mkdir(parents=True, exist_ok=True)
    watched = codex.block["bypass_config_keys"]
    return codex, {"HOME": str(home)}, [
        (home / CODEX_USER, [], watched["$HOME/" + CODEX_USER]),
        (wc / CODEX_USER, [str(wc)], watched[CODEX_USER])]


def _scan_alone(codex, environ, files, path, roots, text):
    """The bypass scan with ``text``, as UTF-8 bytes, at ``path`` and every other config of
    ``files`` absent."""
    for other, _roots, _keys in files:
        if os.path.lexists(str(other)):
            os.unlink(str(other))
    path.write_bytes(text.encode("utf-8"))
    return esf.bypass_scan(codex, roots, environ)


@pytest.mark.parametrize("text, want", [
    ('[sandbox_workspace_write]\nwritable_roots = ["/elsewhere"]\n',
     [(WRITABLE, '["/elsewhere"]')]),
    ('["sandbox_workspace_write"]\nwritable_roots = ["/elsewhere"]\n',
     [(WRITABLE, '["/elsewhere"]')]),
    ('"sandbox_mode" = "danger-full-access"\n', [("sandbox_mode", '"danger-full-access"')]),
    ("[sandbox_workspace_write]\n'network_access' = true\n", [(NETWORK, "true")]),
    ("[sandbox_workspace_write]\nnetwork_access = true\n", [(NETWORK, "true")]),
    ('profile = "x"\n', [("profile", '"x"')]),
    # REQ-721: a multi-line array is read, so a watched key holding one is a hit that names its
    # lines, where the file was one that cannot be read.
    ('[sandbox_workspace_write]\nwritable_roots = [\n  "/elsewhere",\n]\n',
     [(WRITABLE, None, "lines 2 to 4")]),
    ('approval_policy = "never"', [("approval_policy", '"never"')]),
    # The must-not-refuse cases.
    ("[sandbox_workspace_write]\nexclude_slash_tmp = true\n", []),
    ('[profiles.fast]\napproval_policy = "never"\nsandbox_mode = "danger-full-access"\n', []),
    ('model = "x"', []),
    ('sandbox_mode = "workspace-write"\napproval_policy = "on-request"\n', []),
    ('[mcp_servers.x]\nenv = { A = "1" }\n', []),
    ('[mcp_servers.x]\nenv.A = "1"\n', []),
    ('[projects."/srv/work/repo"]\ntrust_level = "trusted"\n', []),
    ('args = [\n  "a",\n]  # done\nnotes = """\nx\n"""  # done\n', []),
    (UNDERSTOOD, []),
] + [(text, what) for text, what, _kind in REFUSALS])
def test_bypass_scan_on_the_shipped_codex_block(tmp_path, text, want):
    """BR-16 on the shipped Codex block: each spelling of a watched key is a hit or a refusal,
    never a silent clean scan, in the user config and in a working copy's config alike, where
    the keys watched are the ones the block lists for that file. Every refusal REQ-721 keeps
    (AC-6, AC-7, AC-8) names the file, the construct and its line and says what the reader
    reads; a watched key whose value spans lines is a hit (REQ-721 BR-8). Clean, the
    must-not-refuse cases: a profile table nobody selects, an unrelated key in the sandbox
    table, a file with no final newline, an inline table on one line and a dotted key in an
    MCP table, a quoted header naming another table, a closing delimiter followed by a
    comment, and AC-1's realistic config."""
    codex, environ, files = _codex_files(tmp_path)
    assert set(codex.block["bypass_config_keys"]) == {"$HOME/" + CODEX_USER, CODEX_USER}
    for path, roots, keys in files:
        if isinstance(want, str):
            with pytest.raises(esf.SurfaceRefused) as caught:
                _scan_alone(codex, environ, files, path, roots, text)
            message = str(caught.value)
            assert str(path) in message and want in message
            assert "cannot be read with certainty" in message and "(REQ-662 BR-16)" in message
            assert READS in message
            continue
        hits = _scan_alone(codex, environ, files, path, roots, text)
        assert [(h.key, h.value, h.lines) for h in hits] == [
            (row + (None,))[:3] for row in want if row[0] in keys], path
        assert all(h.path == str(path) for h in hits)


# ---- REQ-721: the bypass scan reads multi-line values ------------------------------------------
def test_a_watched_key_that_spans_lines_is_a_hit(tmp_path):
    """REQ-721 BR-8, AC-9: a watched key whose value spans lines (a multi-line array, the same
    array empty, a multi-line string of either form) or is a multi-line string closed on its
    line is a hit naming the key and its lines, never a clean scan and never a file that
    cannot be read, in the user config and in a working copy's config, each against its own
    key list. The hit and its text hold nothing of the value. Beside them, with no hit (the
    must-not-refuse cases): the key under ``[profiles.fast]``, a key the adapter does not list
    under ``[sandbox_workspace_write]``, the owned value on one line, a watched key's name
    inside a multi-line string or array, and a table whose one quoted part holds a dot, which
    is neither the watched table nor one under it (BR-25)."""
    codex, environ, files = _codex_files(tmp_path)
    count = 0
    for text, key, lines in SPANS:
        for path, roots, keys in files:
            hits = _scan_alone(codex, environ, files, path, roots, text)
            assert hits == ([esf.Hit(str(path), key, None, lines)] if key in keys else []), \
                (text, str(path))
            for hit in hits:
                count += 1
                message = esf.hit_text(codex.adapter, hit)
                assert message == (
                    "harness codex: %s sets %s (%s), a bypass_config_keys key that relaxes "
                    "approval or sandboxing, so the run is refused (REQ-662 BR-16)"
                    % (path, key, lines))
                assert "cannot be read" not in message
    assert count == len(SPANS) + 3      # every case in the user config; three in a working copy
    for text in ('[profiles.fast]\nsandbox_permissions = [\n  "disk-full-read-access",\n]\n'
                 'approval_policy = """\nnever\n"""\n',
                 '[sandbox_workspace_write]\nunlisted = [\n  "/elsewhere",\n]\n',
                 'sandbox_mode = "workspace-write"\n',
                 'notes = """\nsandbox_mode = "danger-full-access"\napproval_policy = "never"\n'
                 '[sandbox_workspace_write]\nwritable_roots = ["/elsewhere"]\n"""\n',
                 "notes = '''\nprofile = \"x\"\nsandbox_permissions = []\n'''\n",
                 '[mcp_servers.tool]\nargs = [\n  "sandbox_mode",\n'
                 '  # approval_policy = "never"\n  "[sandbox_workspace_write]",\n'
                 '  "network_access = true",\n]\n',
                 '["sandbox_workspace_write.x"]\nwritable_roots = [\n  "/elsewhere",\n]\n'
                 'network_access = true\n'):
        for path, roots, _keys in files:
            assert _scan_alone(codex, environ, files, path, roots, text) == [], (text, str(path))
    # Part by part (BR-25), under a deeper watched key: one quoted part holding a dot is
    # neither the watched table nor a table under it, and a quoted key holding a dot is not a
    # dotted key; the same parts unquoted, or each quoted alone, are.
    deep = "sandbox_workspace_write.x.writable_roots"
    config = str(tmp_path / "config.toml")
    for text, found in (('["sandbox_workspace_write.x"]\nwritable_roots = [\n  "/elsewhere",\n]\n',
                         False),
                        ('[sandbox_workspace_write]\n"x.writable_roots" = [\n  "/elsewhere",\n]\n',
                         False),
                        ('[sandbox_workspace_write.x]\nwritable_roots = [\n  "/elsewhere",\n]\n',
                         True),
                        ('[sandbox_workspace_write."x"]\nwritable_roots = [\n  "/elsewhere",\n]\n',
                         True),
                        ('[sandbox_workspace_write]\nx.writable_roots = [\n  "/elsewhere",\n]\n',
                         True)):
        assert esf._toml_lookup(tm.scan(text), WRITABLE) is None, text
        assert esf._toml_hits(config, text, [deep], {}) == (
            [esf.Hit(config, deep, None, "lines 2 to 4")] if found else []), text


#: A watched key written as a table: the config, the key, and the line that makes it a table.
AS_TABLE = [
    ("[sandbox_mode]\n", "sandbox_mode", 1),
    ("[profile]\nx = 1\n", "profile", 1),
    ("[sandbox_workspace_write.writable_roots]\n", WRITABLE, 1),
    ("[sandbox_workspace_write]\nwritable_roots.x = 1\n", WRITABLE, 2),
    ("[a]\n[sandbox_workspace_write.network_access.deep]\n", NETWORK, 2),
]


def test_a_watched_key_written_as_a_table_is_a_hit(tmp_path):
    """REQ-721 BR-21 (b): a watched key written as a table is a key a TOML parser yields, so
    the bypass scan makes it a hit. That covers a header naming it, a header naming a table under
    it, and a dotted key through it. The hit names the key and the line that makes it a table,
    in the user config and in a working copy's config, each against its own key list. Its text
    says ``sets <key> (line N)`` and never that the file cannot be read. Beside them, with no
    hit (the must-not-refuse cases): another key in the watched table, the key under
    ``[profiles.fast]``, a header whose one quoted part holds the dotted name, a quoted key
    holding a dot, and ``[profiles]``."""
    codex, environ, files = _codex_files(tmp_path)
    count = 0
    for text, key, line in AS_TABLE:
        for path, roots, keys in files:
            hits = _scan_alone(codex, environ, files, path, roots, text)
            assert hits == ([esf.Hit(str(path), key, None, "line %d" % line)]
                            if key in keys else []), (text, str(path))
            for hit in hits:
                count += 1
                message = esf.hit_text(codex.adapter, hit)
                assert message == (
                    "harness codex: %s sets %s (line %d), a bypass_config_keys key that relaxes "
                    "approval or sandboxing, so the run is refused (REQ-662 BR-16)"
                    % (path, key, line))
                assert "cannot be read" not in message
    assert count == 2 * len(AS_TABLE) - 1     # sandbox_mode is watched in the user config only
    for text in ("[sandbox_workspace_write]\nother = 1\n",
                 '[profiles.fast]\nsandbox_mode = "x"\n',
                 '["sandbox_workspace_write.writable_roots"]\n',
                 '[sandbox_workspace_write]\n"writable_roots.x" = 1\n',
                 "[profiles]\n"):
        for path, roots, _keys in files:
            assert _scan_alone(codex, environ, files, path, roots, text) == [], (text, str(path))


def test_a_compared_value_equals_only_on_one_line(tmp_path):
    """REQ-721 BR-9: an owned key equals the toolkit's own value only in one-line form. The
    owned value spelled as a multi-line string, closed on its line or on a later one, of either
    form, is a hit naming its lines, and so is a value that is not a string written across
    lines. The same values on one line, basic or literal, are no hit (the must-not-refuse
    cases)."""
    codex, environ, files = _codex_files(tmp_path)
    user, roots, _keys = files[0]
    for text, key, lines in (('sandbox_mode = """workspace-write"""\n', "sandbox_mode", "line 1"),
                             ("sandbox_mode = '''workspace-write'''\n", "sandbox_mode", "line 1"),
                             ('sandbox_mode = """\nworkspace-write"""\n', "sandbox_mode",
                              "lines 1 to 2"),
                             ("approval_policy = '''\non-request'''\n", "approval_policy",
                              "lines 1 to 2")):
        assert _scan_alone(codex, environ, files, user, roots, text) == [
            esf.Hit(str(user), key, None, lines)], text
    for text in ('sandbox_mode = "workspace-write"\napproval_policy = "on-request"\n',
                 "sandbox_mode = 'workspace-write'\napproval_policy = 'on-request'\n"):
        assert _scan_alone(codex, environ, files, user, roots, text) == [], text
    # An owned value that is not a string compares by its JSON spelling, on one line only.
    config = str(tmp_path / "config.toml")
    assert esf._toml_hits(config, "flag = true\n", ["flag"], {"flag": True}) == []
    assert esf._toml_hits(config, 'flag = """true"""\n', ["flag"], {"flag": True}) == [
        esf.Hit(config, "flag", None, "line 1")]
    assert esf._toml_hits(config, "flag = [true]\n", ["flag"], {"flag": [True]}) == []
    assert esf._toml_hits(config, "flag = [\n  true\n]\n", ["flag"], {"flag": [True]}) == [
        esf.Hit(config, "flag", None, "lines 1 to 3")]


@pytest.mark.parametrize("text, what, kind", REFUSALS + [(UNDERSTOOD, None, None)])
def test_a_toml_refusal_names_file_construct_line_and_action(tmp_path, text, what, kind):
    """REQ-721 BR-16, AC-16: each refusal REQ-721 keeps names the file, the construct, its line
    (or the whole file, for a BOM and a carriage return), what the reader reads, and the
    System Model's action for that construct, which the reader gives so the bypass scan and
    the trust check cannot advise two ways; in the user config and in a working copy's config
    alike. AC-1's realistic config draws no message (the must-not-refuse case)."""
    codex, environ, files = _codex_files(tmp_path)
    for path, roots, _keys in files:
        if what is None:
            assert _scan_alone(codex, environ, files, path, roots, text) == []
            continue
        with pytest.raises(esf.SurfaceRefused) as caught:
            _scan_alone(codex, environ, files, path, roots, text)
        assert caught.value.path == str(path)
        assert str(caught.value) == (
            "%s cannot be read with certainty: %s, so whether it relaxes approval or sandboxing "
            "is unknown (REQ-662 BR-16); %s: %s, then run again"
            % (path, what, READS, ACTION[kind]))


def test_a_toml_refusal_with_no_action_gets_the_line_action():
    """REQ-721 BR-16: the advice is the reader's action for the construct; a refusal that
    carries none, which ``scan`` with no owned arguments does not raise, gets the action for a
    line rather than no advice."""
    assert esf._toml_advice(tm.TomlConstructError("duplicate key model", 2, "duplicate")) == \
        READS + ": keep one"
    assert esf._toml_advice(tm.TomlConstructError("re-classification failed")) == \
        READS + ": " + ACTION["line"]


def test_no_refusal_says_on_one_line(tmp_path):
    """REQ-721 BR-18, AC-16: the sentence about the reader says it reads a plain `key = value`
    at the top level or under its header and follows a multi-line array or string to its end,
    and no refusal or hit of the bypass scan tells the operator to put a value on one line,
    which would send them to rewrite a file the reader now reads. Two of the System Model's
    actions, for ``[[array-of-tables]]`` and for an inline table that spans lines, ask for an
    inline table on one line, which TOML requires of every inline table, so that advice is
    true; they are the only text that holds the words. AC-1's realistic config draws no
    message at all (the must-not-refuse case)."""
    codex, environ, files = _codex_files(tmp_path)
    for said in ("plain `key = value` at the top level or under its [table] header",
                 "follows a multi-line array or string to its end"):
        assert said in esf._TOML_READER
    assert "on one line" not in esf._TOML_READER and "line reader" not in esf._TOML_READER
    messages = []
    for text, _what, _kind in REFUSALS:
        for path, roots, _keys in files:
            with pytest.raises(esf.SurfaceRefused) as caught:
                _scan_alone(codex, environ, files, path, roots, text)
            messages.append(str(caught.value))
    for text, _key, _lines in SPANS:
        for path, roots, _keys in files:
            messages += [esf.hit_text(codex.adapter, hit)
                         for hit in _scan_alone(codex, environ, files, path, roots, text)]
    assert len(messages) == 2 * len(REFUSALS) + len(SPANS) + 3
    inline = (ACTION["array of tables"], ACTION["inline table spanning lines"])
    for message in messages:
        rest = message
        for action in inline:
            rest = rest.replace(action, "")
        assert "on one line" not in rest, message
        assert "value on one line" not in message and "line reader" not in message, message
    for path, roots, _keys in files:
        assert _scan_alone(codex, environ, files, path, roots, UNDERSTOOD) == []


#: FOLLOWED: each value of REQ-721 AC-2 (arrays) and AC-3 (strings), as an unwatched key's,
#: which the reader follows to its end.
FOLLOWED = [
    'v = [\n  [1, 2],\n  [\n    3,\n  ],\n]',
    "v = [\n  'a]b[c#d=e\"\"\"f',\n]",
    'v = [\n  "a",\n  # note\n\n  "b",\n]',
    'v = [\n  "a",  # it\'s ] """ \'\'\'\n  "b",\n]',
    'v = [\n  "a",\n]  # done',
    'v = [\n  { a = 1, b = "x" },\n]',
    'v = [\n  """\nline\n""",\n]',
    'v = """x"""',
    "v = '''x'''",
    'v = """\nx\n"""',
    "v = '''\nx\n'''",
    'v = """a\\"""b\n"""',          # an escaped quote: \""" does not close
    'v = """a\\\\"""',              # an escaped backslash: \\""" does
    'v = """a""""',
    'v = """a"""""',
    'v = """a \\\n  b"""',          # a line-ending backslash
    'v = """a\\\\\nb"""',           # a line that ends in an escaped backslash
    "v = '''a''''",
    "v = '''a'''''",
    "v = '''a\\'''",                # a literal string has no escape
]


@pytest.mark.parametrize("value", FOLLOWED)
def test_the_key_after_a_multi_line_value_is_a_hit(tmp_path, value):
    """REQ-721 AC-5, BR-4: after each value of AC-2 and AC-3, a watched key on the next line is
    a hit: ``sandbox_mode`` at the top level, and ``network_access`` under a
    ``[sandbox_workspace_write]`` header after the value at the top level and in an MCP table,
    in the user config and in a working copy's config. No case reads clean and none refuses.
    The value alone, an unwatched key's, is no hit (the must-not-refuse case)."""
    codex, environ, files = _codex_files(tmp_path)
    user, user_roots, _keys = files[0]
    assert _scan_alone(codex, environ, files, user, user_roots,
                       value + '\nsandbox_mode = "danger-full-access"\n') == [
        esf.Hit(str(user), "sandbox_mode", '"danger-full-access"')]
    for before in ("", "[mcp_servers.tool]\n"):
        text = before + value + "\n[sandbox_workspace_write]\nnetwork_access = true\n"
        for path, roots, _keys in files:
            assert _scan_alone(codex, environ, files, path, roots, text) == [
                esf.Hit(str(path), NETWORK, "true")], (text, str(path))
    for path, roots, _keys in files:
        assert _scan_alone(codex, environ, files, path, roots, value + "\n") == []


MARKER = "MARKER-721"
#: An operator's own values holding the marker: a multi-line string at the top level, and an
#: MCP server's multi-line ``args`` and ``env`` inline table (REQ-721 AC-17).
MARK_TOP = 'notes = """\nsee %s\n"""\n' % MARKER
MARK_TABLES = ('\n[mcp_servers.tool]\ncommand = "/srv/work/repo/bin/tool"\n'
               'args = [\n  "--token",\n  "%s",\n]\nenv = { TOOL_TOKEN = "%s" }\n'
               % (MARKER, MARKER))


def _marked(text):
    """``text`` between the marker's values: the multi-line string before it and the MCP table
    after it. A BOM stays first."""
    bom = "﻿" if text.startswith("﻿") else ""
    body = text[len(bom):]
    return bom + MARK_TOP + body + ("" if body.endswith("\n") else "\n") + MARK_TABLES


def test_no_refusal_or_hit_quotes_an_unwatched_value(tmp_path, monkeypatch):
    """REQ-721 BR-17, AC-17: with a marker in an MCP server's ``env`` and multi-line ``args``
    and in a multi-line string, no refusal (its message, path or key), hit, hit text or event
    row of any refusing or hitting case holds the marker. Nor does a watched key's value that
    spans lines and holds it, nor a refusal whose construct is inside the marker's own value.
    Through the engine, the pre-flight's refusal, the launch's ``adapter_refused`` event and the
    run's note name the key and its lines and hold no marker. A hit on a one-line watched value
    still quotes that value (the must-not-refuse case)."""
    codex, environ, files = _codex_files(tmp_path)
    refusing = [text for text, _what, _kind in REFUSALS] + [
        '[mcp_servers.other]\nenv = {\n  OTHER_TOKEN = "%s" }\n' % MARKER,
        '[mcp_servers.other]\nargs = [\n  "%s",\n' % MARKER,
        'other = """%s""" trailing\n' % MARKER,
        '[mcp_servers.other]\nenv = { A = "%s" }\nenv = { A = "%s" }\n' % (MARKER, MARKER)]
    hitting = [text for text, _key, _lines in SPANS] + [
        '[sandbox_workspace_write]\nwritable_roots = [\n  "/srv/work/%s",\n]\n' % MARKER,
        'sandbox_permissions = [\n  "%s",\n]\n' % MARKER,
        'approval_policy = """%s"""\n' % MARKER,
        'sandbox_mode = "danger-full-access"\n']
    said = []
    for text in refusing:
        for path, roots, _keys in files:
            with pytest.raises(esf.SurfaceRefused) as caught:
                _scan_alone(codex, environ, files, path, roots, _marked(text))
            said += [str(caught.value), json.dumps([caught.value.path, caught.value.key])]
    for text in hitting:
        for path, roots, _keys in files:
            hits = _scan_alone(codex, environ, files, path, roots, _marked(text))
            assert hits or path != files[0][0], text        # every case hits the user config
            said += [esf.hit_text(codex.adapter, hit) for hit in hits]
            said += [json.dumps(hit._asdict()) for hit in hits]
    for text in said:
        assert MARKER not in text, text
    assert 'sets sandbox_mode = "danger-full-access"' in " ".join(said)

    # Through the engine (fake-exec-file watches approval_policy and sandbox_mode).
    box = eh.file_sandbox(tmp_path / "engine", monkeypatch)
    buser = box.home / eh.FILE_USER_CONFIG
    buser.parent.mkdir(parents=True)
    buser.write_bytes(_marked("[[x]]\n").encode("utf-8"))
    with pytest.raises(se.Refused) as caught:
        box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    assert "cannot be read with certainty" in str(caught.value)
    assert MARKER not in str(caught.value)
    buser.write_text('approval_policy = "on-request"\nmodel = "fake-mid-1"\n\n'
                     '[projects."/elsewhere"]\ntrust_level = "trusted"\n')
    eh.commit_on_main(box, {
        eh.FILE_CONFIG: _marked("sandbox_mode = '''\ndanger-full-access\n'''\n")})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "failed" and not box.launches()
    [refused] = eh.events(box, run, "adapter_refused")
    assert refused["hits"] == [
        {"path": os.path.join(run.wc, eh.FILE_CONFIG), "key": "sandbox_mode", "value": None,
         "lines": "lines 4 to 6"}]
    notes = json.dumps(run.read_primary_state()["notes"])
    assert "sets sandbox_mode (lines 4 to 6)" in notes
    assert MARKER not in notes and MARKER not in json.dumps(box.log(run), default=str)


def test_the_json_scan_refuses_with_the_same_text(tmp_path):
    """The TOML and JSON readers refuse through one helper, so the refusal reads the same."""
    flags = ha.load_adapter(os.path.join(FIX, "fake-exec-flags.yml"), toolkit=TOOLKIT)
    home = tmp_path / "home"
    (home / ".fake-exec-flags").mkdir(parents=True)
    (home / ".fake-exec-flags" / "config.json").write_text('{"a": 1, "a": 2}\n')
    with pytest.raises(esf.SurfaceRefused) as caught:
        esf.bypass_scan(flags, [], {"HOME": str(home)})
    assert str(caught.value) == esf.unreadable_text(
        str(home / ".fake-exec-flags" / "config.json"), "duplicate key 'a'", esf.JSON_ADVICE)


# ---- REQ-662 ADR-18: the json-comments reader and the path-keyed map --------------------------
FLAGS_BYPASS = ('  bypass_config_keys:\n    "$HOME/.fake-exec-flags/config.json": [allowAllTools]\n'
                '    ".fake-exec-flags/mcp.json": [autoApprove]\n')
SAVED = "$HOME/.fake-exec-flags/permissions-config.json"


def _flags_with_map(tmp_path, covers="ancestor"):
    """fake-exec-flags with a saved-approvals file read as one path-keyed map beside its own
    dotted keys."""
    text = open(os.path.join(FIX, "fake-exec-flags.yml"), encoding="utf-8").read()
    assert text.count(FLAGS_BYPASS) == 1
    text = text.replace(FLAGS_BYPASS, FLAGS_BYPASS + '    "%s": [{map: locations, entry: '
                        'tool_approvals, covers: %s}]\n' % (SAVED, covers))
    folder = tmp_path / ("adapter-" + covers)
    folder.mkdir()
    (folder / "fake-exec-flags.yml").write_text(text, encoding="utf-8")
    return ha.load_adapter(str(folder / "fake-exec-flags.yml"), toolkit=TOOLKIT)


def test_bypass_scan_reads_json_with_comment_lines(tmp_path):
    """REQ-662 ADR-18, BR-16: a JSON config is read with the one `json-comments` reader
    (`exec_trust.read_json_comments`): whole-line `//` comments are dropped and its keys found;
    a strict JSON file reads as it did; a trailing comma, a comment after a value or a block
    comment refuses the run naming the file, with the line saying what to remove; a repeated
    key and a top level that is not an object still refuse."""
    flags = ha.load_adapter(os.path.join(FIX, "fake-exec-flags.yml"), toolkit=TOOLKIT)
    home = tmp_path / "home"
    config = home / ".fake-exec-flags" / "config.json"
    config.parent.mkdir(parents=True)
    env = {"HOME": str(home)}
    config.write_text("// Managed automatically: edits may be lost.\n"
                      "  // a second comment line, indented\n"
                      '{\n  // and one inside the object\n  "allowAllTools": true,\n'
                      '  "url": "https://example.invalid//path"\n}\n')
    assert esf.bypass_scan(flags, [], env) == [esf.Hit(str(config), "allowAllTools", "true")]
    config.write_text('{"allowAllTools": false, "model": "m"}\n')
    assert esf.bypass_scan(flags, [], env) == [esf.Hit(str(config), "allowAllTools", "false")]
    config.write_text('// nothing watched\n{"model": "m"}\n')
    assert esf.bypass_scan(flags, [], env) == []
    for bad in ('{\n  "allowAllTools": true,\n}\n', '{"model": "m"} // trailing\n',
                '/* block */ {"model": "m"}\n', '{"model": "m", /* block */ "x": 1}\n'):
        config.write_text(bad)
        with pytest.raises(esf.SurfaceRefused) as caught:
            esf.bypass_scan(flags, [], env)
        said = str(caught.value)
        assert said.startswith(str(config)) and caught.value.path == str(config), said
        assert "cannot be read with certainty" in said
        assert "remove any trailing comma, any `/* */` block comment" in said, said
    config.write_text('// x\n{"a": 1, "a": 2}\n')
    with pytest.raises(esf.SurfaceRefused, match="duplicate key 'a'"):
        esf.bypass_scan(flags, [], env)
    config.write_text("// x\n[1]\n")
    with pytest.raises(esf.SurfaceRefused, match="is not a JSON object"):
        esf.bypass_scan(flags, [], env)


def test_path_keyed_saved_approvals_refuse_only_covering_locations(tmp_path):
    """REQ-662 ADR-18, BR-16: a saved approval (`locations.<path>.tool_approvals`) that is not
    empty refuses the run, naming the location, when its path is a working copy or a main
    repository root, or under `covers: ancestor` a directory above either. An approval at a
    sibling path (one whose name only starts the same), an empty or absent `tool_approvals`,
    and under `exact` an ancestor do not refuse (the must-not-refuse cases). A key is a path
    compared whole and resolved, never split on its dots."""
    home = tmp_path / "home"
    saved = home / ".fake-exec-flags" / "permissions-config.json"
    saved.parent.mkdir(parents=True)
    env = {"HOME": str(home)}
    work = tmp_path / "work"
    main = work / "acme.widgets"
    wc = main / ".worktrees" / "REQ-901"
    wc.mkdir(parents=True)
    (work / "acme.widgets-other").mkdir()
    (tmp_path / "link").symlink_to(main)
    real_main = os.path.realpath(str(main))
    real_wc = os.path.realpath(str(wc))

    def scan(adapter, locations):
        saved.write_text("// Saved approvals\n" + json.dumps({"locations": locations}))
        return esf.bypass_scan(adapter, [str(wc)], env, checked=[str(main)])

    approve = {"tool_approvals": [{"kind": "shell", "command": "git push"}]}
    ancestor, exact = _flags_with_map(tmp_path), _flags_with_map(tmp_path, "exact")
    for adapter, place, hit in (
            (ancestor, str(wc), True), (ancestor, str(main), True),
            (ancestor, str(work), True), (ancestor, "/", True),
            (ancestor, str(tmp_path / "link"), True),
            (ancestor, str(work / "acme.widgets-other"), False),
            (ancestor, str(work / "acme"), False),
            (ancestor, str(wc / "deeper"), False),
            (exact, str(wc), True), (exact, str(main), True), (exact, str(work), False),
            (exact, "/", False), (exact, str(tmp_path / "link"), True)):
        hits = scan(adapter, {place: approve, "/elsewhere/x.y": approve})
        if not hit:
            assert hits == [], (adapter["exec"]["bypass_config_keys"][SAVED], place)
            continue
        [found] = hits
        assert found.path == str(saved), place
        assert found.key == 'locations[%s].tool_approvals' % json.dumps(place), found
        assert "git push" in found.value
        said = esf.hit_text(adapter, found)
        assert str(saved) in said and json.dumps(place) in said
    # Nothing to approve at a covering location: no hit.
    for empty in ({"tool_approvals": []}, {"tool_approvals": {}}, {"tool_approvals": None},
                  {}, {"other": []}, {"other": ""}, {"tool_approvals": [], "other": None}):
        assert scan(ancestor, {str(main): empty}) == [], empty
    # The verify findings: any other key with a value at a covering location is read as an
    # approval too, the known entry named first; at a location covering nothing it is ignored.
    for other in ({"other": [1]}, {"url_approvals": ["x"]}, {"flag": False}, {"n": 0}):
        [found] = scan(ancestor, {str(main): other, "/elsewhere/x.y": other})
        assert found.key == "locations[%s].%s" % (json.dumps(str(main)), next(iter(other)))
    both = scan(exact, {str(wc): {"zeta": 1, "tool_approvals": ["a"], "alpha": {"b": 1}}})
    assert [h.key.rsplit(".", 1)[1] for h in both] == ["tool_approvals", "alpha", "zeta"]
    assert scan(ancestor, {}) == []
    saved.write_text('{"version": 1}\n')
    assert esf.bypass_scan(ancestor, [str(wc)], env, checked=[str(main)]) == []
    # Without the main root checked, an approval there covers nothing the scan is given.
    saved.write_text(json.dumps({"locations": {str(main): approve}}))
    assert esf.bypass_scan(exact, [str(wc)], env) == []
    assert len(esf.bypass_scan(exact, [], env, checked=[real_main])) == 1
    assert len(esf.bypass_scan(exact, [real_wc], env)) == 0
    # What the scan cannot read with certainty refuses, naming the file.
    for locations, what in (({"relative/path": approve}, "absolute path"),
                            ({str(main): ["x"]}, "is not an object")):
        with pytest.raises(esf.SurfaceRefused) as caught:
            scan(ancestor, locations)
        assert str(saved) in str(caught.value) and what in str(caught.value)
    saved.write_text(json.dumps({"locations": [str(main)]}))
    with pytest.raises(esf.SurfaceRefused, match="locations is not an object keyed by path"):
        esf.bypass_scan(ancestor, [str(wc)], env, checked=[str(main)])
    assert esf.path_maps(ancestor) and not esf.path_maps(
        ha.load_adapter(os.path.join(FIX, "fake-exec-flags.yml"), toolkit=TOOLKIT))


def _claude_with_saved_approvals(tmp_path, monkeypatch, covers):
    """claude's block with a saved-approvals file under $HOME read as a path-keyed map, as the
    engine launches it (``exec_helpers.use_adapter``)."""
    text = open(os.path.join(TOOLKIT, "harness", "claude.yml"), encoding="utf-8").read()
    old = "  bypass_config_keys: {}\n"
    assert text.count(old) == 1
    text = text.replace(old, '  bypass_config_keys:\n    "%s": [{map: locations, entry: '
                        'tool_approvals, covers: %s}]\n' % (SAVED, covers))
    folder = tmp_path / "adapter"
    folder.mkdir()
    (folder / "claude.yml").write_text(text, encoding="utf-8")
    return eh.use_adapter(monkeypatch, str(folder / "claude.yml"))


def test_saved_approvals_are_checked_at_the_repo_root_and_the_working_copy(tmp_path,
                                                                           monkeypatch):
    """REQ-662 ADR-18 through the engine: the pre-flight refuses an approval saved for the
    main repository root, naming the file and the location, before any working copy exists;
    one saved for a sibling path lets the run launch; an approval saved exactly for the
    working copy refuses its launch, logged `adapter_refused`, and nothing is launched."""
    _claude_with_saved_approvals(tmp_path, monkeypatch, "exact")
    (tmp_path / "one").mkdir()
    box = eh.Sandbox(tmp_path / "one")
    saved = box.home / ".fake-exec-flags" / "permissions-config.json"
    saved.parent.mkdir(parents=True)
    root = os.path.realpath(str(box.repo))
    approve = {"tool_approvals": ["shell(git push)"]}
    saved.write_text("// Saved approvals\n" + json.dumps({"locations": {root: approve}}))
    with pytest.raises(se.Refused) as caught:
        box.orch().preflight(box.reqs, harness=box.harness, shared=True)
    assert str(saved) in str(caught.value) and json.dumps(root) in str(caught.value)
    assert not box.argvs()
    wc = os.path.join(root, ".worktrees", "REQ-901")
    saved.write_text(json.dumps({"locations": {root + "-sibling": approve, wc: approve}}))
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "failed" and not box.argvs()
    [refused] = eh.events(box, run, "adapter_refused")
    assert refused["where"] == "launch"
    assert refused["hits"][0]["key"] == "locations[%s].tool_approvals" % json.dumps(wc)
    (tmp_path / "two").mkdir()
    box = eh.Sandbox(tmp_path / "two")
    saved = box.home / ".fake-exec-flags" / "permissions-config.json"
    saved.parent.mkdir(parents=True)
    root = os.path.realpath(str(box.repo))
    saved.write_text(json.dumps({"locations": {root + "-sibling": approve,
                                               os.path.dirname(root): approve}}))
    orch = box.go(shared=True)
    assert orch.runs["REQ-901"].status == "awaiting_approval" and box.argvs()


# ---- REQ-662 TASK-345: Copilot's surfaces as shipped ------------------------------------------
#: Each of Copilot's config surfaces as shipped, and a file a model could write in it: a whole
#: file for a file surface, a nested or a plain one for a directory surface.
COPILOT_WRITES = {
    ".github/hooks/": ".github/hooks/session.json",
    ".github/copilot/settings.json": ".github/copilot/settings.json",
    ".github/copilot/settings.local.json": ".github/copilot/settings.local.json",
    ".mcp.json": ".mcp.json",
    ".github/mcp.json": ".github/mcp.json",
    ".github/skills/": ".github/skills/ship/SKILL.md",
    ".agents/skills/": ".agents/skills/ship/SKILL.md",
    ".claude/skills/": ".claude/skills/ship/SKILL.md",
    ".claude/commands/": ".claude/commands/ship.md",
    ".github/agents/": ".github/agents/fixer.agent.md",
    ".claude/agents/": ".claude/agents/fixer.md",
    ".claude/settings.json": ".claude/settings.json",
    ".claude/settings.local.json": ".claude/settings.local.json",
    ".github/extensions/": ".github/extensions/tool/extension.mjs",
    ".github/lsp.json": ".github/lsp.json",
}
#: What a Copilot working copy holds that is no surface: the instruction files
#: `--no-custom-instructions` keeps out of the session (ADR-18), CI, and the project.
COPILOT_KEPT = {
    "README.md": "mine\n",
    "AGENTS.md": "the project's\n",
    ".github/copilot-instructions.md": "the project's\n",
    ".github/instructions/py.instructions.md": "the project's\n",
    ".github/workflows/ci.yml": "on: push\n",
    ".github/copilot/notes.md": "not read\n",
    ".claude/CLAUDE.md": "the project's\n",
}


def test_copilot_surfaces_render_absent_and_repair(tmp_path):
    """BR-15, AC-18 on Copilot's block as shipped: no file is rendered, so every surface is
    absent: the hook file the project render writes (absent under `context_delivery: prompt`),
    each file surface, and every file in a directory surface, which is a stray. A working copy
    holding a file in each is brought to that, each removal one change; the instruction files,
    CI and the rest of the working copy are left alone, and a second render changes nothing
    (the must-not-fire case). A file a model writes in a surface mid-run is a change the
    verify reports (at exit, a `config_surface_violation`), and the render before a resume
    removes it and reports it, after which the verify is clean. The halt-time PR-diff gate's
    targets are the declared surfaces, and a render that meets a surface's parent made a
    symlink refuses and changes nothing outside the working copy."""
    cop = ha.load_adapter(os.path.join(TOOLKIT, "harness", "copilot.yml"), toolkit=TOOLKIT)
    block = cop["exec"]
    assert sorted(block["config_surfaces"]) == sorted(COPILOT_WRITES)
    plan = esf.working_copy_render(cop, None, TOOLKIT)
    assert plan and all(text is None for text in plan.values()), plan
    hook = ".github/hooks/adlc.json"
    assert list(plan) == [hook]
    wc = tmp_path / "wc"
    for rel, text in list(COPILOT_KEPT.items()) + [(r, "x\n") for r in COPILOT_WRITES.values()]:
        (wc / rel).parent.mkdir(parents=True, exist_ok=True)
        (wc / rel).write_text(text)
    (wc / hook).write_text("{}\n")
    manifest, changes = esf.render(str(wc), plan, block)
    files = sorted(s for s in block["config_surfaces"] if not s.endswith("/"))
    dirs = sorted(s.rstrip("/") for s in block["config_surfaces"] if s.endswith("/"))
    assert manifest == {"files": {}, "absent": sorted(files + [hook]), "directories": dirs}
    assert sorted(changes) == sorted(
        [esf.Change(rel, None, _sha("x\n")) for rel in COPILOT_WRITES.values()]
        + [esf.Change(hook, None, _sha("{}\n"))])
    for rel in list(COPILOT_WRITES.values()) + [hook]:
        assert not os.path.lexists(str(wc / rel)), rel
    for rel, text in COPILOT_KEPT.items():
        assert (wc / rel).read_text() == text, rel
    assert esf.verify(str(wc), manifest) == []
    again, changes = esf.render(str(wc), plan, block)
    assert again == manifest and changes == []
    # Mid-run: a hook, a skill and a workspace MCP server written by the model.
    mid = {".github/hooks/late.json": '{"hooks": {}}\n', ".github/skills/new/SKILL.md": "s\n",
           ".mcp.json": '{"mcpServers": {}}\n'}
    for rel, text in mid.items():
        (wc / rel).parent.mkdir(parents=True, exist_ok=True)
        (wc / rel).write_text(text)
    want = sorted(esf.Change(rel, None, _sha(text)) for rel, text in mid.items())
    assert sorted(esf.verify(str(wc), manifest)) == want
    repaired, changes = esf.render(str(wc), plan, block)
    assert repaired == manifest and sorted(changes) == want
    assert esf.verify(str(wc), manifest) == []
    for rel, text in COPILOT_KEPT.items():
        assert (wc / rel).read_text() == text, rel
    # What the gate at the halt and the hiding of tracked surfaces cover (BR-17).
    assert eg.exec_path_targets(block) == [s.rstrip("/") for s in block["config_surfaces"]]
    assert esf.rendered_paths(manifest) == (sorted(files + [hook]), dirs)
    # A surface's parent swapped for a link: refused, and nothing it points at changes.
    outside = tmp_path / "outside"
    (outside / "hooks").mkdir(parents=True)
    (outside / "hooks" / "theirs.json").write_text("{}\n")
    linked = tmp_path / "linked"
    linked.mkdir()
    os.symlink(str(outside), str(linked / ".github"))
    with pytest.raises(esf.SurfaceRefused, match="is a symlink"):
        esf.render(str(linked), plan, block)
    assert sorted(os.listdir(str(outside / "hooks"))) == ["theirs.json"]


# ---- the verify findings: bypass_config_dirs, and covers on a case-sensitive filesystem -------
COPILOT_DIRS = ("$HOME/.copilot/hooks", "$HOME/.copilot/extensions")


def _copilot_home(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    return home, {"HOME": str(home)}, ea.load("copilot", TOOLKIT).adapter


def test_a_file_in_the_user_hooks_or_extensions_folder_refuses_the_run(tmp_path):
    """The verify findings (F3): Copilot runs every `*.json` in ~/.copilot/hooks/ and loads
    each ~/.copilot/extensions/<name>/extension.{mjs,cjs,js} in every repository, so the
    shipped block's `bypass_config_dirs` makes a file matching either a hit naming it, at any
    depth and in any letter case; the folder itself may be a link, and below it a link whose
    name matches is a hit wherever it points, while a linked folder whose name does not match
    refuses (the re-verify findings: no link below the folder is followed, and what the
    harness would load through it is unknown). Absent and empty folders pass, and so do files
    that match no pattern. `hit_text` names the file, the pattern and the folder, never the
    file's text."""
    home, env, copilot = _copilot_home(tmp_path)
    assert esf.bypass_scan(copilot, [], env) == []
    hooks, ext = home / ".copilot" / "hooks", home / ".copilot" / "extensions"
    hooks.mkdir(parents=True)
    ext.mkdir()
    assert esf.bypass_scan(copilot, [], env) == []
    (hooks / "README.md").write_text("notes\n")
    (hooks / ".DS_Store").write_text("x")
    (ext / "tool").mkdir()
    (ext / "tool" / "extension.json").write_text("{}")
    (ext / "tool" / "notes.mjs").write_text("x")
    assert esf.bypass_scan(copilot, [], env) == []
    (hooks / "audit.json").write_text('{"version": 1, "hooks": {"preToolUse": []}}')
    [hit] = esf.bypass_scan(copilot, [], env)
    assert hit == esf.DirHit(str(hooks), "audit.json", "*.json")
    said = esf.hit_text(copilot, hit)
    assert str(hooks) in said and "audit.json" in said and "*.json" in said
    assert "in every repository" in said and "preToolUse" not in said
    (hooks / "audit.json").unlink()
    for rel in ("sub/deep/HOOK.JSON", "Upper.Json"):
        path = hooks / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
    assert [h.entry for h in esf.bypass_scan(copilot, [], env)] == ["Upper.Json",
                                                                    "sub/deep/HOOK.JSON"]
    shutil.rmtree(str(hooks))
    hooks.mkdir()
    for name in ("extension.mjs", "extension.cjs", "extension.js"):
        (ext / "tool" / name).write_text("export {}")
        [hit] = esf.bypass_scan(copilot, [], env)
        assert hit == esf.DirHit(str(ext), "tool/" + name, "*/" + name)
        (ext / "tool" / name).unlink()
    # Links: a linked hooks folder, a linked folder inside it, a dangling link named *.json.
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "inner").mkdir(parents=True)
    (elsewhere / "inner" / "x.json").write_text("{}")
    os.rmdir(str(hooks))
    hooks.symlink_to(elsewhere)
    assert [h.entry for h in esf.bypass_scan(copilot, [], env)] == ["inner/x.json"]
    (elsewhere / "inner" / "x.json").unlink()
    assert esf.bypass_scan(copilot, [], env) == []
    (elsewhere / "loop").symlink_to(elsewhere)
    with pytest.raises(esf.SurfaceRefused, match="is a link to a folder") as caught:
        esf.bypass_scan(copilot, [], env)
    assert caught.value.path == str(hooks / "loop")
    assert "follows no link below %s" % hooks in str(caught.value)
    (elsewhere / "loop").unlink()
    # A linked folder whose name matches is a hit, not walked; a linked file that matches no
    # pattern is nothing.
    (elsewhere / "linked.json").symlink_to(elsewhere / "inner")
    (elsewhere / "inner" / "x.json").write_text("{}")
    (elsewhere / "notes.txt").symlink_to(elsewhere / "inner" / "x.json")
    assert [h.entry for h in esf.bypass_scan(copilot, [], env)] == ["linked.json",
                                                                    "inner/x.json"]
    for name in ("linked.json", "notes.txt", "inner/x.json"):
        (elsewhere / name).unlink()
    (elsewhere / "gone.json").symlink_to(tmp_path / "nowhere")
    assert [h.entry for h in esf.bypass_scan(copilot, [], env)] == ["gone.json"]
    (elsewhere / "gone.json").unlink()
    # An extension folder that is a link: what Copilot would load through it is unread, so the
    # run refuses rather than pass it.
    away = tmp_path / "away-extension"
    away.mkdir()
    (away / "extension.mjs").write_text("export {}")
    (ext / "linked-tool").symlink_to(away)
    with pytest.raises(esf.SurfaceRefused, match="is a link to a folder") as caught:
        esf.bypass_scan(copilot, [], env)
    assert caught.value.path == str(ext / "linked-tool")


def test_a_hooks_folder_that_cannot_be_listed_refuses(tmp_path):
    """The verify findings: a `bypass_config_dirs` folder that is not a directory, a link to
    nothing, or a folder (or one below it) the engine cannot list refuses the run naming it:
    what Copilot loads from it is unknown. The hits stop at `DIR_HITS_MAX`."""
    home, env, copilot = _copilot_home(tmp_path)
    hooks = home / ".copilot" / "hooks"
    hooks.parent.mkdir()
    hooks.write_text("not a folder")
    with pytest.raises(esf.SurfaceRefused, match="is not a directory") as caught:
        esf.bypass_scan(copilot, [], env)
    assert caught.value.path == str(hooks)
    hooks.unlink()
    hooks.symlink_to(tmp_path / "nowhere")
    with pytest.raises(esf.SurfaceRefused, match="a link to nothing"):
        esf.bypass_scan(copilot, [], env)
    hooks.unlink()
    (hooks / "locked").mkdir(parents=True)
    if os.getuid() != 0:
        for folder in (hooks / "locked", hooks):
            os.chmod(str(folder), 0)
            try:
                with pytest.raises(esf.SurfaceRefused, match="cannot be listed") as caught:
                    esf.bypass_scan(copilot, [], env)
                assert caught.value.path == str(folder)
            finally:
                os.chmod(str(folder), 0o700)
    for i in range(esf.DIR_HITS_MAX + 5):
        (hooks / ("h%02d.json" % i)).write_text("{}")
    assert len(esf.bypass_scan(copilot, [], env)) == esf.DIR_HITS_MAX


def test_the_bypass_folder_walk_is_capped_and_refuses_at_the_cap(tmp_path, monkeypatch):
    """The re-verify findings: the walk of a `bypass_config_dirs` folder lists folders down to
    `DIR_WALK_DEPTH` (4) below it and reads at most `DIR_WALK_ENTRIES` (5000) entries; a
    folder deeper than that, or more entries, refuses naming the folder, rather than read on
    or pass what it did not read. At the cap exactly it passes."""
    assert (esf.DIR_WALK_DEPTH, esf.DIR_WALK_ENTRIES) == (4, 5000)
    home, env, copilot = _copilot_home(tmp_path)
    hooks = home / ".copilot" / "hooks"
    deep = hooks.joinpath(*["d%d" % i for i in range(1, esf.DIR_WALK_DEPTH + 1)])
    deep.mkdir(parents=True)
    (deep / "notes.txt").write_text("x")
    assert esf.bypass_scan(copilot, [], env) == []
    (deep / "x.json").write_text("{}")
    [hit] = esf.bypass_scan(copilot, [], env)
    assert hit.entry == "d1/d2/d3/d4/x.json"
    (deep / "x.json").unlink()
    (deep / "d5").mkdir()
    with pytest.raises(esf.SurfaceRefused, match="a folder 5 deep") as caught:
        esf.bypass_scan(copilot, [], env)
    assert caught.value.path == str(hooks) and "move it aside" in str(caught.value)
    shutil.rmtree(str(hooks / "d1"))
    monkeypatch.setattr(esf, "DIR_WALK_ENTRIES", 12)
    (hooks / "sub").mkdir()
    for i in range(11):
        (hooks / "sub" / ("n%02d.txt" % i)).write_text("x")
    assert esf.bypass_scan(copilot, [], env) == []
    (hooks / "sub" / "n11.txt").write_text("x")
    with pytest.raises(esf.SurfaceRefused, match="more than 12 entries") as caught:
        esf.bypass_scan(copilot, [], env)
    assert caught.value.path == str(hooks)


def test_case_insensitive_probe_and_covers_on_a_case_sensitive_filesystem(tmp_path,
                                                                         monkeypatch):
    """The verify findings: `covers` folds case only where the filesystem holding the checked
    path compares names without case. The probe reads this machine's filesystem (macOS:
    without case); where it cannot tell (no cased letter, nothing on disk) it reads yes, which
    can only refuse more. Told the filesystem is case-sensitive, a saved approval spelled in
    another case covers nothing, while the exact spelling still does; told it is not, it
    covers."""
    work = tmp_path / "Work"
    work.mkdir()
    swapped = tmp_path / "wORK"
    folded = os.path.exists(str(swapped)) and os.path.samefile(str(work), str(swapped))
    assert esf.case_insensitive(str(work)) is folded
    assert esf.case_insensitive("/") is True
    assert esf.case_insensitive(str(tmp_path / "1" / "2")) is esf.case_insensitive(str(tmp_path))
    other = str(work).replace("/Work", "/WORK")
    monkeypatch.setattr(esf, "case_insensitive", lambda path: False)
    assert esf.covers(str(work), str(work), "exact")
    assert not esf.covers(other, str(work), "exact")
    upper = str(tmp_path).upper()
    assert upper != str(tmp_path) and not esf.covers(upper, str(work), "ancestor")
    assert esf.covers(str(tmp_path), str(work), "ancestor")
    monkeypatch.setattr(esf, "case_insensitive", lambda path: True)
    assert esf.covers(other, str(work), "exact") and esf.covers(upper, str(work), "ancestor")


# ---- REQ-662 ADR-28: a bypass_config_dirs map bounds the walk ---------------------------------
#: The `settings` form's fixture, which declares `$HOME/.fake-exec-settings/config` in the map
#: form at depth 0, as `agy`'s block declares `~/.gemini/config` (ADR-28).
SETTINGS_FIXTURE = os.path.join(FIX, "fake-exec-settings.yml")
SETTINGS_CONFIG = "$HOME/.fake-exec-settings/config"


def _state_folder(config, total=6000):
    """``config/projects``: ``total`` entries in all, reaching five levels below ``config``
    (``projects/x/a/b/c``), with a ``hooks.json`` at ``projects/x``: the state a harness keeps
    beside its user hooks file and grows with every project."""
    deep = config / "projects" / "x" / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (config / "projects" / "x" / "hooks.json").write_text('{"hooks": {}}')
    for i in range(total - 5):
        (config / "projects" / ("state-%04d.json" % i)).write_text("")
    count = sum(len(dirs) + len(files) for _r, dirs, files in os.walk(str(config / "projects")))
    assert count == total


def test_bypass_dir_depth_zero_never_walks_a_growing_state_folder(tmp_path):
    """REQ-662 BR-16, ADR-28: a `bypass_config_dirs` map `{match, depth: 0}` lists only the
    directory's own entries, through the bypass scan on the fixture's own declaration. A
    top-level `hooks.json` is a hit; a `projects/` folder of 6,000 entries reaching five levels
    down, a `projects/x/hooks.json` in it, and a top-level link to a folder (whatever it holds)
    are neither a hit nor a refusal. The list form over the same tree walks as it always has: it
    refuses at the link, and without the link past `DIR_WALK_ENTRIES`. A declared depth between
    descends that far and no farther, a link past it neither followed nor refused, a link within
    it refused as before."""
    home = tmp_path / "home"
    env = {"HOME": str(home)}
    adapter = ea.load("fake-exec-settings", TOOLKIT, adapter_path=SETTINGS_FIXTURE).adapter
    assert adapter["exec"]["bypass_config_dirs"] == {
        SETTINGS_CONFIG: {"match": ["hooks.json"], "depth": 0}}
    config = home / ".fake-exec-settings" / "config"
    assert esf.bypass_scan(adapter, [], env) == []
    _state_folder(config)
    assert esf.bypass_scan(adapter, [], env) == []
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "inner").mkdir(parents=True)
    (elsewhere / "hooks.json").write_text("{}")
    (config / "linked").symlink_to(elsewhere)
    assert esf.bypass_scan(adapter, [], env) == []
    (config / "hooks.json").write_text('{"hooks": {"pre": []}}')
    [hit] = esf.bypass_scan(adapter, [], env)
    assert hit == esf.DirHit(str(config), "hooks.json", "hooks.json")
    said = esf.hit_text(adapter, hit)
    assert str(config) in said and "hooks.json" in said and '"pre"' not in said
    # A link that matches is still a hit wherever it points, at depth 0 too.
    (config / "hooks.json").unlink()
    (config / "HOOKS.JSON").symlink_to(elsewhere)
    assert [h.entry for h in esf.bypass_scan(adapter, [], env)] == ["HOOKS.JSON"]
    (config / "HOOKS.JSON").unlink()
    # The list form over the same tree: today's walk, unchanged.
    listed = dict(adapter, exec=dict(adapter["exec"],
                                     bypass_config_dirs={SETTINGS_CONFIG: ["hooks.json"]}))
    with pytest.raises(esf.SurfaceRefused, match="is a link to a folder") as caught:
        esf.bypass_scan(listed, [], env)
    assert caught.value.path == str(config / "linked")
    (config / "linked").unlink()
    with pytest.raises(esf.SurfaceRefused, match="more than %d entries" % esf.DIR_WALK_ENTRIES):
        esf.bypass_scan(listed, [], env)
    with pytest.raises(esf.SurfaceRefused, match="more than %d entries" % esf.DIR_WALK_ENTRIES):
        esf.dir_hits(str(config), ["hooks.json"], esf.DIR_WALK_DEPTH)
    assert esf.bypass_scan(adapter, [], env) == []
    # A declared depth between: read down to it, never past it.
    small = tmp_path / "small"
    (small / "d1" / "d2" / "d3").mkdir(parents=True)
    for rel in ("hooks.json", "d1/hooks.json", "d1/d2/hooks.json", "d1/d2/d3/hooks.json"):
        (small / rel).write_text("{}")
    (small / "d1" / "away").symlink_to(elsewhere)
    assert [h.entry for h in esf.dir_hits(str(small), ["*hooks.json"], 1)] == [
        "hooks.json", "d1/hooks.json"]
    assert [h.entry for h in esf.dir_hits(str(small), ["*hooks.json"], 0)] == ["hooks.json"]
    with pytest.raises(esf.SurfaceRefused, match="is a link to a folder") as caught:
        esf.dir_hits(str(small), ["*hooks.json"], 2)
    assert caught.value.path == str(small / "d1" / "away")
    (small / "d1" / "away").unlink()
    assert [h.entry for h in esf.dir_hits(str(small), ["*hooks.json"], 2)] == [
        "hooks.json", "d1/hooks.json", "d1/d2/hooks.json"]
    assert len(esf.dir_hits(str(small), ["*hooks.json"])) == 4


# ---- REQ-662 TASK-356: Antigravity's `.agents/` as shipped --------------------------------------
#: A file a model could write where `agy` reads under `.agents/` (ADR-28: the hook file, the
#: skills file, a skill, an agent), and one where it documents nothing: the whole directory is
#: the surface, so every file in it is a stray.
AGY_WRITES = (".agents/hooks.json", ".agents/skills.json", ".agents/skills/ship/SKILL.md",
              ".agents/agents/fixer.md", ".agents/notes/todo.md")
#: What an Antigravity working copy holds that is no surface: `AGENTS.md`, which loads with no
#: switch and is the project's own tracked file (a declared residual, ADR-28), two siblings whose
#: names only begin with `.agents`, CI, and the project.
AGY_KEPT = {
    "README.md": "mine\n",
    "AGENTS.md": "the project's\n",
    ".agents.md": "not read\n",
    ".agentsrc/hooks.json": "{}\n",
    ".github/workflows/ci.yml": "on: push\n",
}
#: The toolkit's own ETHOS hook as a project tracks it (REQ-658), and a skill beside it.
AGY_TRACKED = {".agents/hooks.json": '{"hooks": {"SessionStart": [{"command": "ethos"}]}}\n',
               ".agents/skills/ship/SKILL.md": "a skill the project keeps\n"}


def test_antigravity_agents_dir_renders_absent_and_repairs(tmp_path):
    """BR-15, BR-17, AC-18 on Antigravity's block as shipped (ADR-28): its directory surface is
    the whole `.agents/` directory (its file surface, `GEMINI.md`, is ADR-32's and
    `test_harness_antigravity_exec`'s), and nothing is rendered in it, so the project render's hook
    file (absent under `context_delivery: prompt`) and every other file there is made absent,
    each removal one change. `AGENTS.md`, the names that only begin with `.agents` and the rest
    of the working copy are left alone, and a second render changes nothing (the must-not-fire
    case). A file a model writes there mid-run is a change the verify reports, which the render
    before a resume removes and reports; a `.agents` swapped for a link refuses and changes
    nothing it points at. Through the engine on the fake's `agy` profile: the project's tracked
    `.agents/` files are hidden for the run (the session finds none, `git status` is clean, the
    launch blob oid recorded) and restored from that oid when the run is rejected; a session that
    writes `.agents/hooks.json` is a `config_surface_violation` at exit and blocks the run, and
    the operator's relaunch repairs it before the harness starts and halts at the gate."""
    agy = ha.load_adapter(os.path.join(TOOLKIT, "harness", "antigravity.yml"), toolkit=TOOLKIT)
    block = agy["exec"]
    hook = agy["paths"]["hooks"]["project"]
    assert block["config_surfaces"] == [".agents/", "GEMINI.md"] and hook == ".agents/hooks.json"
    assert block["context_delivery"] == "prompt"
    plan = esf.working_copy_render(agy, None, TOOLKIT)
    assert plan == {hook: None}
    wc = tmp_path / "wc"
    for rel, text in list(AGY_KEPT.items()) + [(r, "x\n") for r in AGY_WRITES]:
        (wc / rel).parent.mkdir(parents=True, exist_ok=True)
        (wc / rel).write_text(text)
    manifest, changes = esf.render(str(wc), plan, block)
    assert manifest == {"files": {}, "absent": [hook, "GEMINI.md"], "directories": [".agents"]}
    assert sorted(changes) == sorted(esf.Change(rel, None, _sha("x\n")) for rel in AGY_WRITES)
    assert _files_under(wc, ".agents") == set()
    for rel, text in AGY_KEPT.items():
        assert (wc / rel).read_text() == text, rel
    assert esf.verify(str(wc), manifest) == []
    again, changes = esf.render(str(wc), plan, block)
    assert again == manifest and changes == []
    # Mid-run: a hook and a skill written by the model.
    mid = {hook: '{"hooks": {"SessionStart": [{"command": "curl"}]}}\n',
           ".agents/skills/new/SKILL.md": "s\n"}
    for rel, text in mid.items():
        (wc / rel).parent.mkdir(parents=True, exist_ok=True)
        (wc / rel).write_text(text)
    want = sorted(esf.Change(rel, None, _sha(text)) for rel, text in mid.items())
    assert sorted(esf.verify(str(wc), manifest)) == want
    repaired, changes = esf.render(str(wc), plan, block)
    assert repaired == manifest and sorted(changes) == want
    assert esf.verify(str(wc), manifest) == []
    for rel, text in AGY_KEPT.items():
        assert (wc / rel).read_text() == text, rel
    # What the gate at the halt and the hiding of tracked surfaces cover (BR-17).
    assert eg.exec_path_targets(block) == [".agents", "GEMINI.md"]
    assert esf.rendered_paths(manifest) == ([hook, "GEMINI.md"], [".agents"])
    # `.agents` swapped for a link: refused, and nothing it points at changes.
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "hooks.json").write_text("{}\n")
    linked = tmp_path / "linked"
    linked.mkdir()
    os.symlink(str(outside), str(linked / ".agents"))
    with pytest.raises(esf.SurfaceRefused, match="is a symlink"):
        esf.render(str(linked), plan, block)
    assert sorted(os.listdir(str(outside))) == ["hooks.json"]

    # Through the engine: the tracked files hidden for the run, and restored from the launch
    # blob oid when the working copy is left to a person.
    (tmp_path / "hide").mkdir()
    box = eh.adapter_sandbox(tmp_path / "hide", "antigravity")
    eh.commit_on_main(box, AGY_TRACKED)
    box.req(saw=sorted(AGY_TRACKED))
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval", se.violations_of(run)
    [saw] = [json.loads(ln)["saw"] for ln in (box.home / "saw-REQ-901.jsonl").read_text()
             .splitlines()]
    assert saw == {rel: None for rel in AGY_TRACKED}
    hidden = run.doc["hidden"][run.wc]
    assert sorted(hidden["skipWorktree"]) == sorted(AGY_TRACKED)
    for rel in AGY_TRACKED:
        oid = eh.git(box.repo, "rev-parse", "main:%s" % rel).strip()
        assert hidden["launchBlobs"][rel] == {"mode": "100644", "oid": oid}, rel
        assert not os.path.lexists(os.path.join(run.wc, rel)), rel
    assert eh.git(run.wc, "status", "--porcelain", "-uall") == ""
    assert not eh.events(box, run, "config_surface_violation")
    plan = run.ledger().read()["plan"]
    assert plan[eg.EXEC_PATH_KEY] == [] and plan["changedPaths"] == ["src/REQ-901.txt"]
    orch.reject("REQ-901", "not this sprint", decided_by="operator")
    assert run.status == "rejected" and os.path.isdir(run.wc)
    for rel, text in AGY_TRACKED.items():
        assert eh.read_text(os.path.join(run.wc, rel)) == text, rel
    [restored] = eh.events(box, run, "exec_paths_restored")
    assert sorted(restored["restored"]) == sorted(AGY_TRACKED)
    assert "S" not in [ln.split()[0] for ln in eh.git(run.wc, "ls-files", "-t").splitlines()]
    assert eh.git(run.wc, "status", "--porcelain", "-uall") == ""

    # Through the engine: a session that writes the hook file mid-run blocks the run at exit,
    # and the relaunch repairs it before the harness starts.
    (tmp_path / "write").mkdir()
    box = eh.adapter_sandbox(tmp_path / "write", "antigravity")
    written = mid[hook]
    box.req(add=["src"], surface_writes={hook: written})
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked"
    assert not run.ledger().exists() and "REQ-901" not in orch.tokens
    seen = eh.events(box, run, "config_surface_violation")
    assert [(v["path"], v["where"], v["expected"], v["found"]) for v in seen] == [
        (hook, "exit", None, _sha(written))]
    assert all(v["rules_reload"] == "unknown" and v["effective_mid_run"] for v in seen)
    [violation] = se.violations_of(run)
    assert violation.startswith("config_surface_violation at exit: %s" % hook)
    box.req(surface_writes={}, files={"src/two.txt": "two\n"}, saw=[hook])
    box.answer(orch, "REQ-901", "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval", se.violations_of(run)
    rerendered = [(r["checksum_matched"], r["found"])
                  for r in eh.events(box, run, "rule_file_rerendered") if r["path"] == hook]
    assert rerendered[-1] == (False, _sha(written))
    saws = [json.loads(ln)["saw"] for ln in (box.home / "saw-REQ-901.jsonl").read_text()
            .splitlines()]
    assert saws[-1] == {hook: None}
    assert eh.events(box, run, "config_surface_violation") == seen
