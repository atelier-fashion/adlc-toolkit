"""REQ-662 BR-5, ADR-5: the per-run trust grant — additive, surgical, serialized.

Every case runs under conftest's sandbox ``HOME``; the user config is the one the real
adapter names (``paths.config.user``), so the file under test is the file the harness
reads (LESSON-777), never the operator's own. No credential file is read.
"""

import io
import json
import os
import re
import stat
import subprocess
import sys

import pytest

import adlc_home
import exec_trust as et
import harness_adapter as ha
import harness_probe as hp
import toml_merge as tm
from conftest import TOOLKIT

ADLC_DIR = os.path.join(TOOLKIT, "tools", "adlc")
M = et.USER_CONFIG_ENTRY

HOOK_TABLE = ('[hooks.state."/srv/other/hooks.json:session_start:0"]\n'
              'trusted_hash = "sha256:%s"\n' % ("0" * 64))
FIXTURE = ('# the operator\'s own config\n'
           'model = "some-model"\n'
           'approval_policy = "on-request"\n'
           '\n'
           '[tui]\n'
           'theme = "dark"   # a trailing comment\n'
           '\n'
           '[projects."/srv/other"]\n'
           'trust_level = "trusted"\n'
           '\n' + HOOK_TABLE)


@pytest.fixture
def adapter():
    return ha.load_adapter(os.path.join(TOOLKIT, "harness", "codex.yml"))


@pytest.fixture
def env(tmp_path, monkeypatch, adapter):
    """The adapter's user config under the sandbox HOME, a working-copy root holding
    a working copy, and the probe marker path under a sandbox ADLC_HOME."""
    monkeypatch.setenv("ADLC_HOME", str(tmp_path / "adlc-home"))
    root = tmp_path / "primary" / ".worktrees"
    wc = root / "REQ-001"
    wc.mkdir(parents=True)
    config = et.user_config_path(adapter)
    assert config.startswith(os.environ["HOME"] + os.sep)
    marker = et.probe_marker(adlc_home.adlc_home(), adapter["name"])

    class Env(object):
        pass

    e = Env()
    e.root, e.wc, e.config, e.marker = str(root), str(wc), config, marker
    e.real_wc = os.path.realpath(str(wc))
    e.lock = config + et.LOCK_SUFFIX
    return e


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(text.encode("utf-8"))


def read(path):
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8")


def grant(e, path=None, **kw):
    return et.grant(M, e.config, path or e.wc, e.root, e.marker, **kw)


# --------------------------------------------------------------------------- BR-5, AC-5
def test_grant_is_additive_and_revoke_is_surgical(env):
    put(env.config, FIXTURE)
    os.chmod(env.config, 0o644)
    g = grant(env)
    after = read(env.config)
    # Exactly one block, appended; every byte of the original unchanged.
    assert after == FIXTURE + et.trust_block(env.real_wc)
    assert after.count("[projects.") == FIXTURE.count("[projects.") + 1
    found = tm.scan(after)
    assert found.headers == tm.scan(FIXTURE).headers + [("projects", env.real_wc)]
    keys = found.table_keys[("projects", env.real_wc)]
    assert list(keys) == [("trust_level",)] and keys[("trust_level",)].raw == '"trusted"'
    assert (g.path, g.pre_existing, g.adopted, g.created, g.newline_added) == (
        env.real_wc, False, False, False, False)
    assert g.written and g.granted_at
    assert not os.path.lexists(env.lock), "the lock is released"
    # Surgical: the original bytes come back, and so does the mode.
    r = et.revoke(g)
    assert (r.status, r.warning) == (et.REVOKED, "") and r.revoked_at
    assert read(env.config) == FIXTURE
    assert stat.S_IMODE(os.stat(env.config).st_mode) == 0o644
    assert not os.path.lexists(env.lock)


def test_a_file_with_no_final_newline_gets_its_bytes_back(env):
    text = FIXTURE.rstrip("\n")
    put(env.config, text)
    g = grant(env)
    assert g.newline_added
    assert read(env.config) == text + "\n" + et.trust_block(env.real_wc)
    et.revoke(g)
    assert read(env.config) == text


def test_an_absent_config_is_created_and_revoke_removes_it(env):
    assert not os.path.lexists(env.config)
    g = grant(env)
    assert g.created and read(env.config) == et.trust_block(env.real_wc)
    assert et.revoke(g).status == et.REVOKED
    assert not os.path.lexists(env.config)


# --------------------------------------------------------------------------- pre_existing
@pytest.mark.parametrize("entry", [
    '[projects."{p}"]\ntrust_level = "trusted"\n',
    '[projects]\n"{p}".trust_level = "trusted"\n',
])
def test_pre_existing_is_reported_and_survives_revoke(env, entry):
    text = FIXTURE + "\n" + entry.format(p=env.real_wc)
    put(env.config, text)
    g = grant(env)
    assert g.pre_existing and not g.adopted and not g.written
    assert read(env.config) == text, "a pre-existing entry is not written again"
    assert et.revoke(g).status == et.PRE_EXISTING
    assert read(env.config) == text, "and survives revoke"


@pytest.mark.parametrize("entry", [
    '[projects."{p}"]\ntrust_level = "untrusted"\n',
    '[projects."{p}"]\nnote = "the operator\'s"\n',
])
def test_an_operator_entry_that_does_not_trust_is_left_and_refused(env, entry):
    text = FIXTURE + "\n" + entry.format(p=env.real_wc)
    put(env.config, text)
    with pytest.raises(et.TrustRefused, match="does not edit an operator's entry"):
        grant(env)
    assert read(env.config) == text


# --------------------------------------------------------------------------- crash path
def test_revoke_after_a_kill_is_idempotent(env):
    put(env.config, FIXTURE)
    g = grant(env)
    # The engine is killed; the next process reads the grant back from its run record.
    record = json.loads(json.dumps(g.to_doc()))
    back = et.Grant.from_doc(record)
    assert back.to_doc() == g.to_doc()
    assert et.revoke(back).status == et.REVOKED
    assert read(env.config) == FIXTURE
    again = et.revoke(back)
    assert again.status == et.GONE and "already gone" in again.warning
    assert read(env.config) == FIXTURE


def test_a_kill_before_the_record_is_written_is_still_revocable(env):
    put(env.config, FIXTURE)
    grant(env)
    # No record survived: a grant built from the path alone finds the same block.
    rebuilt = et.Grant(M, env.config, env.real_wc, marker=env.marker)
    assert et.revoke(rebuilt).status == et.REVOKED
    assert read(env.config) == FIXTURE


def test_a_killed_runs_block_is_adopted_and_removed(env):
    put(env.config, FIXTURE + et.trust_block(env.real_wc))   # left by a killed run
    g = grant(env)
    assert g.adopted and not g.pre_existing and g.written
    assert read(env.config) == FIXTURE + et.trust_block(env.real_wc)
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == FIXTURE


@pytest.mark.parametrize("change", [
    lambda d: {k: v for k, v in d.items() if k != "created"},
    lambda d: dict(d, created="no"),
    lambda d: dict(d, path='/srv/a"b'),
    lambda d: dict(d, config="relative/config.toml"),
])
def test_a_grant_record_is_checked_when_read_back(env, change):
    put(env.config, FIXTURE)
    doc = grant(env).to_doc()
    with pytest.raises(et.TrustRefused):
        et.Grant.from_doc(change(doc))


# --------------------------------------------------------------------------- the operator's edits
def test_revoke_keeps_the_operators_edits(env):
    put(env.config, FIXTURE)
    g = grant(env)
    edited = read(env.config).replace('theme = "dark"', 'theme = "light"')
    put(env.config, edited + '\n[later]\nadded = "by the operator"\n')
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == (FIXTURE.replace('theme = "dark"', 'theme = "light"')
                                + '\n[later]\nadded = "by the operator"\n')


def test_a_key_added_to_the_blocks_table_is_left_with_a_warning(env):
    put(env.config, FIXTURE)
    g = grant(env)
    # Below the block's blank line, but still inside its table: removing the header
    # would move the key into the table above.
    text = read(env.config) + 'model_override = "x"\n'
    put(env.config, text)
    r = et.revoke(g)
    assert r.status == et.EDITED
    assert '[projects."%s"]' % env.real_wc in r.warning and "by hand" in r.warning
    assert read(env.config) == text


def test_a_block_the_operator_removed_is_a_warning(env):
    put(env.config, FIXTURE)
    g = grant(env)
    put(env.config, FIXTURE)
    r = et.revoke(g)
    assert r.status == et.GONE and r.warning
    assert read(env.config) == FIXTURE


# --------------------------------------------------------------------------- AC-15: the lock
_WORKER = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
import exec_trust as et
config, path, root, marker, rounds = sys.argv[2:7]
for _ in range(int(rounds)):
    g = et.grant(et.USER_CONFIG_ENTRY, config, path, root, marker)
    with open(config, encoding="utf-8") as fh:
        assert et.trust_block(g.path) in fh.read()
    r = et.revoke(g)
    assert r.status == et.REVOKED, (r.status, r.warning)
print(json.dumps(et.grant(et.USER_CONFIG_ENTRY, config, path, root, marker).to_doc()))
"""


def test_trust_file_writes_are_serialized(env):
    """Two processes, each grant-and-revoke in a loop on one file: neither loses the
    other's block, and both revoke to the original bytes."""
    put(env.config, FIXTURE)
    other = os.path.join(env.root, "REQ-002")
    os.mkdir(other)
    procs = [subprocess.Popen([sys.executable, "-c", _WORKER, ADLC_DIR, env.config, wc,
                               env.root, env.marker, "25"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True)
             for wc in (env.wc, other)]
    docs = []
    for proc in procs:
        out, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err
        docs.append(json.loads(out))
    text = read(env.config)
    blocks = [et.trust_block(d["path"]) for d in docs]
    assert [text.count(b) for b in blocks] == [1, 1]
    rest = text
    for b in blocks:
        rest = rest.replace(b, "")
    assert rest == FIXTURE
    assert not os.path.lexists(env.lock)
    for d in docs:
        assert et.revoke(et.Grant.from_doc(d)).status == et.REVOKED
    assert read(env.config) == FIXTURE


def test_a_held_lock_refuses_and_writes_nothing(env):
    put(env.config, FIXTURE)
    os.mkdir(env.lock)
    try:
        with pytest.raises(et.TrustRefused, match=re.escape(env.lock)):
            grant(env, timeout=0.2)
        assert read(env.config) == FIXTURE
    finally:
        os.rmdir(env.lock)
    assert grant(env).written, "once released, the grant goes on"
    # The trust file's lock is the engine's one mkdir lock, with its one poll interval.
    assert not hasattr(et, "LOCK_POLL_S")


def test_a_symlinked_lock_is_refused(env, tmp_path):
    put(env.config, FIXTURE)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    os.symlink(str(elsewhere), env.lock)
    with pytest.raises(et.TrustRefused, match="symlink"):
        grant(env)
    assert read(env.config) == FIXTURE
    assert os.path.islink(env.lock) and elsewhere.is_dir()


# --------------------------------------------------------------------------- AC-22: install --exec
def _home_files():
    out = []
    for root, _dirs, files in os.walk(os.environ["HOME"]):
        out += [os.path.join(root, name) for name in files]
    return sorted(out)


def test_install_exec_writes_the_policy_file(tmp_path, monkeypatch, capsys):
    """REQ-662 BR-4, AC-22: `adlc harness install --exec --harness <name>` writes the adapter's
    user policy file under the sandbox HOME whole and atomically (a longer stale copy leaves no
    tail, and the file is replaced, not edited), its text the deny tier the engine renders, and
    records the folder; the operator's own file beside it is untouched, and a second run leaves
    the same bytes in the same file. An adapter that declares no policy file has nothing to
    install and exits 0, writing nothing."""
    import exec_adapter as ea
    import exec_surfaces as esf
    import exec_verify as ev
    import harness_cli
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    adapter = ea.load("codex", TOOLKIT)
    want = adapter.rule_files("feat/x", (), ev.read_result(adapter, TOOLKIT)).user_policy_file
    assert want and "decision" in want
    path = esf.policy_path(adapter.adapter, os.environ)
    assert path.startswith(os.environ["HOME"] + os.sep)
    folder = os.path.dirname(path)
    put(os.path.join(folder, "default.rules"), "# the operator's own rules\n")
    put(path, want + "# a longer, stale copy\n" * 20)
    stale = os.stat(path).st_ino
    command = ["install", "--exec", "--harness", "codex"]
    assert harness_cli.main(command) == 0
    assert "written %s" % path in capsys.readouterr().out
    assert read(path) == want and os.stat(path).st_ino != stale
    assert sorted(os.listdir(folder)) == ["adlc-exec.rules", "default.rules"]
    assert read(os.path.join(folder, "default.rules")) == "# the operator's own rules\n"
    record = esf.read_record(adapter.adapter, os.environ)
    assert record["path"] == path and record["sha256"] == esf.sha256_text(want)
    assert record["record"].startswith(str(tmp_path / "state") + os.sep)
    assert esf.policy_problems(record) == []
    # A second run: nothing to rewrite.
    inode = os.stat(path).st_ino
    assert harness_cli.main(command) == 0
    assert "unchanged %s" % path in capsys.readouterr().out
    assert os.stat(path).st_ino == inode and read(path) == want
    # `user_policy_file: none`: nothing to install, and nothing written.
    before = _home_files()
    assert harness_cli.main(["install", "--exec", "--harness", "claude"]) == 0
    assert "claude: nothing to install" in capsys.readouterr().out
    assert _home_files() == before
    assert harness_cli.main(["install", "--exec", "--all"]) == 2
    assert "--exec names one harness" in capsys.readouterr().err


def test_harness_cli_writes_to_the_streams_of_its_call(monkeypatch):
    """`harness_cli`'s commands write to `sys.stdout` and `sys.stderr` as they are when each is
    called, never as they were when the module was first imported, so a caller that redirects
    them (a test's `capsys` among them) reads what the command said, whichever module imported
    `harness_cli` first."""
    import harness_cli
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    assert harness_cli.main(["install", "--exec", "--harness", "claude"]) == 0
    assert harness_cli.main(["install", "--exec", "--all"]) == 2
    assert "claude: nothing to install" in out.getvalue()
    assert "--exec names one harness" in err.getvalue()


# --------------------------------------------------------------------------- BR-5: the probe's marker
def test_recovery_marker_refuses_and_its_absence_does_not(env, adapter):
    put(env.marker, "{}\n")
    for call in (lambda: et.preflight(M, env.config, env.marker), lambda: grant(env)):
        with pytest.raises(et.TrustRefused) as info:
            call()
        assert env.marker in str(info.value)
        assert "adlc harness probe %s --recover" % adapter["name"] in str(info.value)
    assert not os.path.lexists(os.path.dirname(env.config)), "nothing was written"
    # The must-not-refuse case: no marker, so pre-flight passes and the grant writes.
    os.remove(env.marker)
    assert et.preflight(M, env.config, env.marker) is None
    assert grant(env).written
    # Another harness's marker is another probe's file, not this one's.
    other = et.probe_marker(adlc_home.adlc_home(), "another-harness")
    put(other, "{}\n")
    assert et.preflight(M, env.config, env.marker) is None


def test_a_marker_that_appears_mid_run_is_named_at_revoke(env):
    put(env.config, FIXTURE)
    g = grant(env)
    put(env.marker, "{}\n")
    r = et.revoke(g)
    assert r.status == et.REVOKED and env.marker in r.warning
    assert read(env.config) == FIXTURE


# --------------------------------------------------------------------------- refused paths
def _shapes(e, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    escape = os.path.join(e.root, "escape")
    os.symlink(str(outside), escape)
    quoted = os.path.join(e.root, 'a"b')
    os.mkdir(quoted)
    to_quoted = os.path.join(e.root, "to-quoted")
    os.symlink(quoted, to_quoted)
    return {
        "relative": "primary/.worktrees/REQ-001",
        "empty": "",
        "none": None,
        "quote": quoted,
        "backslash": os.path.join(e.root, "a\\b"),
        "newline": os.path.join(e.root, "a\nb"),
        "symlink-escapes-root": escape,
        "symlink-to-a-quote": to_quoted,
        "missing": os.path.join(e.root, "REQ-404"),
        "dotdot-escapes-root": os.path.join(e.root, "..", ".."),
    }


@pytest.mark.parametrize("shape", ["relative", "empty", "none", "quote", "backslash",
                                   "newline", "symlink-escapes-root", "symlink-to-a-quote",
                                   "missing", "dotdot-escapes-root"])
@pytest.mark.parametrize("config_exists", [True, False])
def test_refused_path_shapes_write_nothing(env, tmp_path, shape, config_exists):
    path = _shapes(env, tmp_path)[shape]
    if config_exists:
        put(env.config, FIXTURE)
    with pytest.raises(et.TrustRefused):
        et.grant(M, env.config, path, env.root, env.marker)
    if config_exists:
        assert read(env.config) == FIXTURE
        assert not os.path.lexists(env.lock)
    else:
        assert not os.path.lexists(os.path.dirname(env.config)), "not even its directory"


@pytest.mark.parametrize("root,why", [("", "is empty"), ("relative/root", "is relative"),
                                      ("/", "is the filesystem root")])
def test_a_bad_working_copy_root_is_refused(env, root, why):
    with pytest.raises(et.TrustRefused, match=why):
        et.grant(M, env.config, env.wc, root, env.marker)
    assert not os.path.lexists(os.path.dirname(env.config))


def test_a_symlink_inside_the_root_is_trusted_at_its_resolved_path(env):
    link = os.path.join(env.root, "link")
    os.symlink(env.wc, link)
    g = grant(env, path=link)
    assert g.path == env.real_wc
    assert read(env.config) == et.trust_block(env.real_wc)


# --------------------------------------------------------------------------- AC-25
def test_no_write_touches_hook_review_state(env):
    """The hook-review table is the file's last, so the block lands right after it."""
    put(env.config, FIXTURE)
    assert FIXTURE.endswith(HOOK_TABLE)
    name = ("hooks", "state", "/srv/other/hooks.json:session_start:0")
    before = tm.scan(FIXTURE).table_keys[name]
    g = grant(env)
    after = read(env.config)
    assert after[:len(FIXTURE)] == FIXTURE and HOOK_TABLE in after
    assert tm.scan(after).table_keys[name] == before
    et.revoke(g)
    assert read(env.config) == FIXTURE


# --------------------------------------------------------------------------- held equal to the probe
def test_spelling_equals_the_probes_trust_edit(env):
    edit = hp.codex_trust_edit(os.environ["HOME"], "run-1", [env.real_wc])
    probe = edit.added["text"]
    assert et.trust_table(env.real_wc) in probe

    def uncommented(text):
        return [ln for ln in text.split("\n") if not ln.startswith("#")]

    assert uncommented(probe) == uncommented(et.trust_block(env.real_wc))
    # Both append to the end of the file the adapter names.
    assert edit.path == env.config
    assert edit.build(FIXTURE.encode("utf-8")).decode("utf-8") == FIXTURE + probe
    put(env.config, FIXTURE)
    grant(env)
    assert read(env.config) == FIXTURE + et.trust_block(env.real_wc)


def test_marker_location_equals_the_probes(env):
    assert et.PROBE_STATE_SUBDIR == hp.STATE_SUBDIR
    home = adlc_home.adlc_home()
    for name in ("one", "another-harness"):
        assert et.probe_marker(home, name) == hp.marker_path(home, name)


# --------------------------------------------------------------------------- mechanisms, pre-flight
@pytest.mark.parametrize("mechanism", ["none", "flag"])
def test_a_mechanism_with_no_file_writes_nothing(env, mechanism):
    g = et.grant(mechanism, None, env.wc, env.root, env.marker)
    assert g.config is None and not g.written and g.path == env.real_wc
    assert et.revoke(g).status == et.NO_FILE_STATUS
    assert et.preflight(mechanism, None, env.marker) is None
    assert not os.path.lexists(os.path.dirname(env.config))


@pytest.mark.parametrize("mechanism", ["trusted-folders-file", "bogus"])
def test_a_mechanism_with_no_arm_is_refused(env, mechanism):
    with pytest.raises(et.TrustRefused, match="no engine arm"):
        et.grant(mechanism, env.config, env.wc, env.root, env.marker)
    with pytest.raises(et.TrustRefused, match="no engine arm"):
        et.preflight(mechanism, env.config, env.marker)
    assert not os.path.lexists(os.path.dirname(env.config))


def test_preflight_refuses_a_file_the_grant_could_not_edit(env, tmp_path):
    # REQ-721: a closed multi-line string now reads; one never closed still refuses.
    put(env.config, 'x = """\nmulti\n')
    with pytest.raises(et.TrustRefused, match="multi-line string never closed"):
        et.preflight(M, env.config, env.marker)
    with pytest.raises(et.TrustRefused, match="multi-line string never closed"):
        grant(env)
    assert read(env.config) == 'x = """\nmulti\n'
    # The reading beside it: the same string closed passes pre-flight, and the grant writes.
    put(env.config, 'x = """\nmulti\n"""\n')
    assert et.preflight(M, env.config, env.marker) is None
    g = grant(env)
    assert read(env.config) == 'x = """\nmulti\n"""\n' + et.trust_block(env.real_wc)
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == 'x = """\nmulti\n"""\n'
    os.remove(env.config)
    target = tmp_path / "dotfiles-config.toml"
    target.write_text(FIXTURE)
    os.symlink(str(target), env.config)
    with pytest.raises(et.TrustRefused, match="symlink"):
        et.preflight(M, env.config, env.marker)
    with pytest.raises(et.TrustRefused, match="symlink"):
        grant(env)
    assert target.read_text() == FIXTURE and os.path.islink(env.config)
    # The benign case: a classifiable file, and an absent one, pass.
    os.remove(env.config)
    assert et.preflight(M, env.config, env.marker) is None
    put(env.config, FIXTURE)
    assert et.preflight(M, env.config, env.marker) is None
    assert read(env.config) == FIXTURE


def test_the_user_config_comes_from_the_adapter(env, adapter):
    assert env.config == os.path.join(os.environ["HOME"], ".codex", "config.toml")
    fake = {"name": "test-only", "paths": {"config": {"user": "$HOME/elsewhere/c.toml"}}}
    assert et.user_config_path(fake) == os.path.join(os.environ["HOME"], "elsewhere", "c.toml")
    with pytest.raises(et.TrustRefused, match="paths.config.user"):
        et.user_config_path({"name": "test-only", "paths": {}})


def test_the_module_names_no_harness():
    with open(os.path.join(ADLC_DIR, "exec_trust.py"), encoding="utf-8") as fh:
        source = fh.read()
    assert not re.search(r"(?i)claude|codex|gemini|copilot|cursor|antigravity|\bagy\b",
                         source)
    assert not re.search(r"~/\.codex|\.codex/|~/\.agents", source)


# =========================================================================== REQ-721
# The reader follows multi-line arrays and strings; the grant, the revoke and the check
# after it tell the block from a copy of it inside a value. Every refusing case has its
# must-not-refuse case beside it (LESSON-440).

#: Each of the three constructs the reader follows, with no final newline. Their content
#: spells structure (a projects table, a trust line, a header) that is not structure.
CONSTRUCTS = {
    "array": ('args = [\n'
              '  "--one",   # a comment, with a trailing comma below\n'
              '  "--two",\n'
              ']'),
    "basic string": ('notes = """\n'
                     '[projects."/elsewhere"]\n'
                     'trust_level = "trusted"\n'
                     'a \\""" escaped delimiter\n'
                     '"""'),
    "literal string": ("notes = '''\n"
                       "[tui]\n"
                       "C:\\no\\escapes\\here\n"
                       "'''"),
}


def _placed(construct, placement):
    """A config holding ``construct`` where ``placement`` says."""
    if placement == "top-level":
        return construct + "\n" + FIXTURE
    if placement == "in a table":
        return FIXTURE + "\n[mcp_servers.one]\n" + construct + '\nafter = "it"\n\n[later]\nk = 1\n'
    if placement == "last, final newline":
        return FIXTURE + "\n[mcp_servers.one]\n" + construct + "\n"
    if placement == "last, no final newline":
        return FIXTURE + "\n[mcp_servers.one]\n" + construct
    assert placement == "between projects entries"
    return ('[projects."/srv/before"]\ntrust_level = "trusted"\n\n[mcp_servers.one]\n'
            + construct + '\n\n[projects."/srv/after"]\ntrust_level = "untrusted"\n')


# --------------------------------------------------------------------------- BR-10, AC-12
@pytest.mark.parametrize("placement", ["top-level", "in a table", "last, final newline",
                                       "last, no final newline", "between projects entries"])
@pytest.mark.parametrize("kind", sorted(CONSTRUCTS))
def test_grant_and_revoke_are_byte_exact_around_multi_line_values(env, kind, placement):
    text = _placed(CONSTRUCTS[kind], placement)
    put(env.config, text)
    os.chmod(env.config, 0o640)
    assert et.preflight(M, env.config, env.marker) is None
    g = grant(env)
    missing = not text.endswith("\n")
    assert (g.written, g.pre_existing, g.adopted, g.newline_added) == (True, False, False, missing)
    assert read(env.config) == text + ("\n" if missing else "") + et.trust_block(env.real_wc)
    r = et.revoke(g)
    assert (r.status, r.warning) == (et.REVOKED, "")
    assert read(env.config) == text
    assert stat.S_IMODE(os.stat(env.config).st_mode) == 0o640


# --------------------------------------------------------------------------- BR-11, AC-8
@pytest.mark.parametrize("opener,construct", [
    ('x = """\nopen MARKER-721\n', "multi-line string never closed"),
    ("x = '''\nopen MARKER-721\n", "multi-line string never closed"),
    ('x = [\n  "MARKER-721",\n', "multi-line array never closed"),
])
@pytest.mark.parametrize("final_newline", [True, False])
def test_a_file_that_ends_inside_a_value_is_refused_unwritten(env, opener, construct,
                                                              final_newline):
    text = FIXTURE + "\n[later]\n" + (opener if final_newline else opener.rstrip("\n"))
    line = (FIXTURE + "\n[later]\n").count("\n") + 1
    put(env.config, text)
    for call in (lambda: et.preflight(M, env.config, env.marker), lambda: grant(env)):
        with pytest.raises(et.TrustRefused) as info:
            call()
        msg = str(info.value)
        assert "%s at line %d" % (construct, line) in msg
        assert tm.ACTIONS["never closed"] in msg and "MARKER-721" not in msg
    assert read(env.config) == text, "not a byte written"
    assert not os.path.lexists(env.lock)
    # Must not refuse: the same value closed on the file's last line, with no final newline.
    closer = {"x = [": "]", 'x = """': '"""', "x = '''": "'''"}[opener.split("\n")[0]]
    closed = FIXTURE + "\n[later]\n" + opener + closer
    put(env.config, closed)
    g = grant(env)
    assert g.newline_added
    assert read(env.config) == closed + "\n" + et.trust_block(env.real_wc)
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == closed


# --------------------------------------------------------------------------- BR-9, AC-10
@pytest.mark.parametrize("value", [
    '"""trusted"""',
    "'''trusted'''",
    '"""\ntrusted"""',
    "'''\nMARKER-721 trusted\n'''",
    '[\n  "trusted",\n]',
])
@pytest.mark.parametrize("form", ["table", "dotted key under [projects]"])
def test_a_trust_level_that_spans_lines_is_not_trusted(env, value, form):
    if form == "table":
        entry = '[projects."%s"]\ntrust_level = %s\n' % (env.real_wc, value)
    else:
        entry = '[projects]\n"%s".trust_level = %s\n' % (env.real_wc, value)
    text = FIXTURE + "\n" + entry
    line = (FIXTURE + "\n").count("\n") + 2
    end = line + value.count("\n")
    put(env.config, text)
    with pytest.raises(et.TrustRefused) as info:
        grant(env)
    msg = str(info.value)
    assert "does not edit an operator's entry" in msg
    assert ("line %d" % line if end == line else "lines %d to %d" % (line, end)) in msg
    if form == "table":
        assert '[projects."%s"]' % env.real_wc in msg
    else:
        assert '[projects] as "%s".trust_level' % env.real_wc in msg
    # Nothing from inside the value is quoted.
    bare = msg.replace(env.real_wc, "<path>").replace(env.config, "<config>")
    for fragment in ("trusted", '"""', "'''", "MARKER-721"):
        assert fragment not in bare
    assert read(env.config) == text and not os.path.lexists(env.lock)
    # Must not refuse: the same entry on one line is the operator's, recorded and left.
    one_line = FIXTURE + "\n" + entry.replace(value, '"trusted"')
    put(env.config, one_line)
    g = grant(env)
    assert g.pre_existing and not g.adopted and not g.written
    assert et.revoke(g).status == et.PRE_EXISTING
    assert read(env.config) == one_line


# --------------------------------------------------------------------------- BR-12, AC-13
@pytest.mark.parametrize("quote", ['"""', "'''"])
def test_a_copy_of_the_block_inside_a_string_is_content(env, quote):
    block = et.trust_block(env.real_wc)
    copy = "doc = %s%s%s\n" % (quote, block, quote)
    text = copy + FIXTURE
    assert text.count(block) == 1
    put(env.config, text)
    # The grant appends the real block; the copy is neither the operator's entry nor a
    # block a killed run left.
    g = grant(env)
    assert g.written and not g.pre_existing and not g.adopted
    assert read(env.config) == text + block
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == text
    # A revoke built from the path alone after a kill removes the real block only.
    grant(env)
    rebuilt = et.Grant(M, env.config, env.real_wc, marker=env.marker)
    assert (rebuilt.created, rebuilt.newline_added) == (False, False)
    assert et.revoke(rebuilt).status == et.REVOKED
    assert read(env.config) == text
    # A copy written after the block during the run is left, byte for byte.
    g = grant(env)
    later = "\n[later]\n" + copy
    put(env.config, read(env.config) + later)
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == text + later
    # A killed run's real block beside the copy is the one block: adopted, then removed.
    put(env.config, text + block)
    g = grant(env)
    assert g.adopted and not g.pre_existing
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == text


@pytest.mark.parametrize("quote", ['"""', "'''"])
def test_a_comment_and_header_inside_a_string_are_not_an_edited_block(env, quote):
    header = '[projects."%s"]' % env.real_wc
    text = "doc = %s\n%s%s\n%s\n" % (quote, et.BLOCK_COMMENT, header, quote) + FIXTURE
    put(env.config, text)
    r = et.revoke(et.Grant(M, env.config, env.real_wc, marker=env.marker))
    assert r.status == et.GONE and "already gone" in r.warning
    assert read(env.config) == text
    # Beside it: the same two lines as real lines, the block's trust_level changed, are an
    # edited block, left with a warning naming the header.
    edited = FIXTURE + "\n" + et.BLOCK_COMMENT + header + '\ntrust_level = "untrusted"\n'
    put(env.config, edited)
    r = et.revoke(et.Grant(M, env.config, env.real_wc, marker=env.marker))
    assert r.status == et.EDITED and header in r.warning
    assert read(env.config) == edited


# --------------------------------------------------------------------------- BR-13, AC-14
def test_revoke_does_not_wait_for_the_whole_file_to_read(env):
    # An [[array-of-tables]] header appended after the block: the strict reader refuses
    # the file, and the block is removed.
    put(env.config, FIXTURE)
    g = grant(env)
    appended = '[[servers]]\nname = "x"\n'
    put(env.config, read(env.config) + appended)
    with pytest.raises(tm.TomlConstructError):
        tm.scan(read(env.config))
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == FIXTURE + appended
    # A top-level inline table inserted before the first header.
    put(env.config, FIXTURE)
    g = grant(env)
    at = FIXTURE.index("[tui]")
    inline = 'inline = { a = 1 }\n'
    granted = read(env.config)
    put(env.config, granted[:at] + inline + granted[at:])
    with pytest.raises(tm.TomlConstructError, match="top-level inline table"):
        tm.scan(read(env.config))
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == FIXTURE[:at] + inline + FIXTURE[at:]
    # A value opened after the block and never closed does not stop the removal.
    put(env.config, FIXTURE)
    g = grant(env)
    tail = '[later]\nnote = """\nnever closed\n'
    put(env.config, read(env.config) + tail)
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == FIXTURE + tail
    # REQ-662's rule, kept: a key appended directly after the block is in its table.
    put(env.config, FIXTURE)
    g = grant(env)
    keyed = read(env.config) + 'k = "v"\n'
    put(env.config, keyed)
    assert et.revoke(g).status == et.EDITED
    assert read(env.config) == keyed


@pytest.mark.parametrize("blank", ["\x0c", "\xa0", "\u2028"])
def test_what_follows_the_block_is_split_and_stripped_as_the_reader_does(env, blank):
    """A form feed, a no-break space or a line separator is not a blank to the reader, and
    none of them ends a line. A line after the block that opens with one is therefore no
    header: it is text in the block's table, and the block is left as edited."""
    put(env.config, FIXTURE)
    g = grant(env)
    after = read(env.config) + blank + "[later]\n"
    put(env.config, after)
    assert et.revoke(g).status == et.EDITED
    assert read(env.config) == after
    # Must remove: the same header after a space and a tab, which are blanks.
    put(env.config, FIXTURE)
    g = grant(env)
    put(env.config, read(env.config) + " \t[later]\n")
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == FIXTURE + " \t[later]\n"


def test_revoke_leaves_the_newline_that_ends_the_line_above_the_block(env):
    """A block whose blank line above was deleted by hand is still this run's block (the
    bytes match, outside every value), and adopted. Its first byte now ends the line
    before it, so the revoke leaves that byte: no two lines are joined."""
    block = et.trust_block(env.real_wc)
    text = FIXTURE.rstrip("\n") + block + "[later]\nx = 1\n"
    assert "\n\n" + et.BLOCK_COMMENT not in text
    put(env.config, text)
    g = grant(env)
    assert g.adopted and not g.pre_existing
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == FIXTURE.rstrip("\n") + "\n[later]\nx = 1\n"
    tm.scan(read(env.config))
    # A file that had no final newline, the block last in it: the newline the grant added
    # goes with the block, as it does when the blank line is still there.
    bare = FIXTURE.rstrip("\n")
    put(env.config, bare)
    g = grant(env)
    assert g.newline_added and read(env.config) == bare + "\n" + block
    put(env.config, bare + block)
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == bare


@pytest.mark.parametrize("opener", ['note = """MARKER-721\n', "note = '''MARKER-721\n",
                                    'note = [\n  "MARKER-721",\n'])
def test_revoke_that_cannot_know_writes_nothing_and_names_the_header(env, opener):
    header = '[projects."%s"]' % env.real_wc
    put(env.config, FIXTURE)
    g = grant(env)
    at = FIXTURE.index("[tui]")
    granted = read(env.config)
    text = granted[:at] + opener + granted[at:]
    put(env.config, text)
    r = et.revoke(g)
    assert r.status == et.EDITED
    assert header in r.warning and "by hand" in r.warning
    assert "line %d" % (FIXTURE[:at].count("\n") + 1) in r.warning
    assert "MARKER-721" not in r.warning
    assert read(env.config) == text, "nothing written"
    assert not os.path.lexists(env.lock)
    # Beside it: with the block already gone, there is nothing to warn about by hand.
    gone = FIXTURE[:at] + opener + FIXTURE[at:]
    put(env.config, gone)
    assert et.revoke(g).status == et.GONE
    assert read(env.config) == gone


# --------------------------------------------------------------------------- BR-16
#: The line just past FIXTURE.
NEXT = FIXTURE.count("\n") + 1


@pytest.mark.parametrize("text,construct,line,kind", [
    ("inline = { a = 1 }\n" + FIXTURE, "top-level inline table", 1, "top-level inline table"),
    ("a.b = 1\n" + FIXTURE, "dotted key", 1, "top-level dotted key"),
    (FIXTURE + '[[servers]]\nname = "x"\n', "[[array-of-tables]]", NEXT, "array of tables"),
    (FIXTURE + "[t]\nenv = { a = 1,\n  b = 2 }\n", "inline table spanning lines", NEXT + 1,
     "inline table spanning lines"),
    (FIXTURE + 'x = """\nMARKER-721\n', "multi-line string never closed", NEXT, "never closed"),
    (FIXTURE + "x = [\n  1,\n", "multi-line array never closed", NEXT, "never closed"),
    (FIXTURE + "not toml at all\n", "unclassifiable line", NEXT, "line"),
    (FIXTURE + "k =\n", "key with no value", NEXT, "no value"),
    ('[tui]\ntheme = "a"\ntheme = "b"\n', "duplicate key theme", 3, "duplicate"),
    ("\ufeff" + FIXTURE, "BOM", None, "encoding"),
    (FIXTURE.replace("\n", "\r\n"), "CRLF line endings", None, "encoding"),
], ids=["inline-table", "dotted-key", "array-of-tables", "inline-table-spanning",
        "string-never-closed", "array-never-closed", "unclassifiable", "no-value",
        "duplicate", "bom", "crlf"])
def test_a_trust_refusal_names_file_construct_line_and_action(env, text, construct, line, kind):
    # The reader's own construct and action, which the bypass scan gives too.
    with pytest.raises(tm.TomlConstructError) as reader:
        tm.scan(text)
    exc = reader.value
    assert (exc.construct, exc.line, exc.kind) == (construct, line, kind)
    put(env.config, text)
    for call in (lambda: et.preflight(M, env.config, env.marker), lambda: grant(env)):
        with pytest.raises(et.TrustRefused) as info:
            call()
        msg = str(info.value)
        where = "at line %d" % line if line else "in the whole file"
        assert msg == ("%s holds a construct the trust grant will not edit around: %s %s; %s"
                       % (env.config, construct, where, tm.ACTIONS[kind]))
        # BR-18: the old false advice is gone; the reader's own actions say what is true.
        assert "MARKER-721" not in msg and "put that value on one line" not in msg
    assert read(env.config) == text
    # Must not refuse: the config with only understood constructs.
    put(env.config, _placed(CONSTRUCTS["basic string"], "in a table"))
    assert et.preflight(M, env.config, env.marker) is None


# --------------------------------------------------------------------------- BR-25, AC-26
def test_a_header_part_is_not_joined_into_the_path(env):
    dotted = os.path.join(env.root, "wc.b")
    os.mkdir(dotted)
    path = os.path.realpath(dotted)
    stem = path[:-len(".b")]

    def run(text):
        put(env.config, text)
        return et.grant(M, env.config, dotted, env.root, env.marker)

    # [projects."<stem>".b] and the dotted key "<stem>".b.trust_level say nothing about
    # the path <stem>.b: the grant appends, and the revoke restores the file byte for byte.
    for text in (FIXTURE + '\n[projects."%s".b]\ntrust_level = "trusted"\n' % stem,
                 FIXTURE + '\n[projects]\n"%s".b.trust_level = "trusted"\n' % stem):
        g = run(text)
        assert g.written and not g.pre_existing and not g.adopted
        assert read(env.config) == text + et.trust_block(path)
        assert et.revoke(g).status == et.REVOKED
        assert read(env.config) == text
    # Must not change: a quoted part that holds a dot is still the entry for the path, and
    # beside the other header it is a second table, not a duplicate.
    same = '\n[projects."%s"]\ntrust_level = "trusted"\n' % path
    other = '\n[projects."%s".b]\ntrust_level = "trusted"\n' % stem
    for text in (FIXTURE + same, FIXTURE + other + same):
        g = run(text)
        assert g.pre_existing and not g.written
        assert read(env.config) == text
    # Under [projects], any key for the path but its trust_level is the operator's own
    # entry: an inline table, or another dotted key. Refused, naming it; nothing written.
    for text in (FIXTURE + '\n[projects]\n"%s" = { trust_level = "trusted" }\n' % path,
                 FIXTURE + '\n[projects]\n"%s".note = "the operator\'s"\n' % path):
        with pytest.raises(et.TrustRefused, match="does not edit an operator's entry") as info:
            run(text)
        assert '"%s"' % path in str(info.value) and "in [projects]" in str(info.value)
        assert read(env.config) == text
    # trust_level written as a table, or a table under it, with no table for the path: a
    # parser yields a trust_level for the path, so it is the operator's own entry. Refused
    # naming the operator's line, not a line of the grant's own block; nothing written.
    for header in ('[projects."%s".trust_level]' % path,
                   '[projects."%s".trust_level.deep]' % path):
        text = FIXTURE + "\n%s\n" % header
        line = text[:text.index(header)].count("\n") + 1
        with pytest.raises(et.TrustRefused) as info:
            run(text)
        assert str(info.value) == (
            "%s already holds trust_level written as a table on line %d for %s: the grant "
            "does not edit an operator's entry" % (env.config, line, path))
        assert read(env.config) == text
    # Must not change: any other table under the path leaves room for the block.
    text = FIXTURE + '\n[projects."%s".notes]\nwhy = "the operator\'s"\n' % path
    g = run(text)
    assert g.written and not g.pre_existing and not g.adopted
    assert read(env.config) == text + et.trust_block(path)
    assert et.revoke(g).status == et.REVOKED
    assert read(env.config) == text


# --------------------------------------------------------------------------- BR-21 (c)
def test_a_path_defined_as_a_key_and_a_table_is_refused_not_pre_existing(env):
    """REQ-721 BR-21 (c): under ``[projects]``, the run's path as a key, then a
    ``[projects."<path>"]`` table that trusts it, defines one name two ways. A TOML parser
    rejects the file, so the harness would not read that trust. The pre-flight and the grant
    refuse it as a duplicate header naming the line and the action, rather than recording the
    path ``pre_existing``. Nothing is written. Beside it (the must-not-refuse case): the table
    first and ``[projects]`` after it with a key for another path, which is the operator's own
    trust, recorded ``pre_existing`` and left by the revoke."""
    header = '[projects."%s"]' % env.real_wc
    text = (FIXTURE + '\n[projects]\n"%s" = 1\n%s\ntrust_level = "trusted"\n'
            % (env.real_wc, header))
    line = text[:text.index(header)].count("\n") + 1
    put(env.config, text)
    for call in (lambda: et.preflight(M, env.config, env.marker), lambda: grant(env)):
        with pytest.raises(et.TrustRefused) as info:
            call()
        assert str(info.value) == (
            "%s holds a construct the trust grant will not edit around: duplicate %s header at "
            "line %d; keep one" % (env.config, header, line))
    assert read(env.config) == text and not os.path.lexists(env.lock)
    once = (FIXTURE + '\n%s\ntrust_level = "trusted"\n\n[projects]\n'
            '"/elsewhere".trust_level = "trusted"\n' % header)
    put(env.config, once)
    g = grant(env)
    assert g.pre_existing and not g.written and not g.adopted
    assert et.revoke(g).status == et.PRE_EXISTING
    assert read(env.config) == once


# ---- REQ-662 ADR-15: a harness trusted by a flag, its trust key watched ----------------------
#: The watched user config as a harness keeps it: a comment line above strict JSON, one other
#: project already trusted.
WATCHED = ("// Managed by the harness; edits may be lost.\n"
           '{\n  "model": "m-1",\n  "trustedFolders": ["/srv/other"]\n}\n')


def _flag_sandbox(root, monkeypatch, body=WATCHED):
    """An exec Sandbox under ``root`` launching claude's block trusted by a flag
    (`trust_grant: flag`), whose `trust_watch` is `trustedFolders` in a `json-comments` file
    under the sandbox HOME (``box.user_config``), seeded with ``body``."""
    import exec_helpers as eh
    root.mkdir()
    text = open(os.path.join(TOOLKIT, "harness", "claude.yml"), encoding="utf-8").read()
    old = "  trust_grant: none\n"
    assert text.count(old) == 1
    text = text.replace(old, "  trust_grant: flag\n  trust_watch: {path: $HOME/.fake-watch/"
                             "config.json, format: json-comments, key: trustedFolders}\n")
    folder = root / "adapter"
    folder.mkdir()
    (folder / "claude.yml").write_text(text, encoding="utf-8")
    eh.use_adapter(monkeypatch, str(folder / "claude.yml"))
    box = eh.Sandbox(root)
    box.user_config = str(box.home / ".fake-watch" / "config.json")
    os.makedirs(os.path.dirname(box.user_config))
    with open(box.user_config, "w", encoding="utf-8") as fh:
        fh.write(body)
    return box


def test_flag_trust_writes_nothing_and_watches_the_trust_key(tmp_path, monkeypatch):
    """REQ-662 ADR-15, BR-5, AC-5: the pre-flight accepts `trust_grant: flag`; its grant and
    its revoke write nothing, so the watched file ends byte-identical and no
    `trust_file_changed` is logged. A change elsewhere in that file logs nothing either (the
    must-not-fire cases). An entry the harness adds under the watched key logs
    `trust_file_changed` naming it, with a note, and blocks nothing: the run halts at the
    gate. A file that no longer reads once its `//` lines are dropped (a trailing comma) is
    logged with `unreadable` in place of its snapshot, never read as empty."""
    import exec_helpers as eh
    import sprint_exec as se
    box = _flag_sandbox(tmp_path / "quiet", monkeypatch)
    orch = box.go(shared=True)
    run = orch.runs["REQ-901"]
    assert run.status == "awaiting_approval" and run.exec["trustMechanism"] == "flag"
    kinds = [r["kind"] for r in box.log(run)]
    assert "trust_granted" in kinds and "trust_revoked" not in kinds
    assert eh.read_text(box.user_config) == WATCHED
    orch.reject("REQ-901", "enough", decided_by="operator")
    assert eh.read_text(box.user_config) == WATCHED
    assert "trust_revoked" in [r["kind"] for r in box.log(run)]
    assert not eh.events(box, run, "trust_file_changed")

    elsewhere = WATCHED.replace('"m-1"', '"m-2"').replace("// Managed", "// Rewritten")
    box = _flag_sandbox(tmp_path / "elsewhere", monkeypatch)
    box.req(surface_writes={box.user_config: elsewhere})
    run = box.go(shared=True).runs["REQ-901"]
    assert run.status == "awaiting_approval" and eh.read_text(box.user_config) == elsewhere
    assert not eh.events(box, run, "trust_file_changed")

    box = _flag_sandbox(tmp_path / "added", monkeypatch)
    root = os.path.realpath(str(box.repo))
    box.req(surface_writes={box.user_config: WATCHED.replace(
        '["/srv/other"]', '["/srv/other", %s]' % json.dumps(root))})
    run = box.go(shared=True).runs["REQ-901"]
    assert run.status == "awaiting_approval"
    [changed] = eh.events(box, run, "trust_file_changed")
    assert changed["config"] == box.user_config and changed["added"] == [root]
    assert changed["before"] != changed["after"] != se.UNREADABLE
    said = [n for n in run.doc["notes"] if box.user_config in n]
    assert said and root in said[0] and "trustedFolders" in said[0], run.doc["notes"]

    box = _flag_sandbox(tmp_path / "unreadable", monkeypatch)
    box.req(surface_writes={box.user_config: WATCHED.replace('"/srv/other"]', '"/srv/other",]')})
    run = box.go(shared=True).runs["REQ-901"]
    assert run.status == "awaiting_approval"
    [changed] = eh.events(box, run, "trust_file_changed")
    assert changed["after"] == se.UNREADABLE and changed["before"] != se.UNREADABLE
    assert changed["added"] == []
    assert any("did not read as JSON" in n for n in run.doc["notes"]), run.doc["notes"]
