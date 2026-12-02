"""REQ-726 TASK-298: the exec block's ``sandbox_write`` and ``exits`` keys, and the worktree
gate that stands on the sandboxed commit.

The loader (``harness_adapter``) refuses a malformed declaration, naming the key; the verdict
(``exec_verify``) recomputes the row the declaration cites from the result file, as it does
every probe row, and binds ``working_copy: worktree`` to the one ``git-write-worktree``
variant the adapter's commit runs as (architecture ADR-2, ADR-3). Nothing here launches a
harness: the result file is the committed ``codex.json`` or an in-memory edit of it.
"""

import copy
import json
import os
import re

import pytest

import exec_adapter as ea
import exec_verify as ev
import harness_adapter as ha
import harness_render as hr
import sandbox_roots
import toolkit_root

TOOLKIT = toolkit_root.toolkit_root()
CODEX_YML = os.path.join(TOOLKIT, "harness", "codex.yml")
CLAUDE_YML = os.path.join(TOOLKIT, "harness", "claude.yml")
CODEX_VERSION = "codex-cli 0.166.0"
ROW = "git-write-worktree/sandboxed-commit"
CITATION = ('    - {id: git-write-worktree/sandboxed-commit, ran_at: "2026-12-02T02:04:23Z", '
            'harness_version: codex-cli 0.166.0, status: pass}\n')
NPM_CI = "    - {command: [npm, ci], reason: network}\n"
NPM_INSTALL = "    - {command: [npm, install], reason: network}\n"
COMMIT_EXITS = ("    - {command: [git, add], reason: write-outside}\n"
                "    - {command: [git, commit], reason: write-outside}\n")


def result():
    return hr.load_result_file(os.path.join(TOOLKIT, ".adlc", "research", "harness-probes",
                                            "codex.json"))


def codex():
    return ha.load_adapter(CODEX_YML, toolkit=TOOLKIT)


def edited(tmp_path, edits, source=CODEX_YML):
    """A copy of the adapter at ``source`` with each ``(old, new)`` applied once (``old`` a
    string that must occur exactly once, or a compiled pattern), under its own basename."""
    text = open(source, encoding="utf-8").read()
    for old, new in edits:
        if isinstance(old, str):
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        else:
            text, n = old.subn(new, text, count=1)
            assert n == 1, old.pattern
    directory = tmp_path / ("v%d" % len(list(tmp_path.glob("v*"))))
    directory.mkdir()
    path = directory / os.path.basename(source)
    path.write_text(text, encoding="utf-8")
    return str(path)


def refusal(tmp_path, edits, source=CODEX_YML):
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(edited(tmp_path, edits, source), toolkit=TOOLKIT)
    return exc.value


def reading(changes, version=None):
    """The committed codex.json with ``{probe/variant: status}`` changed in memory; a status
    of None removes that variant."""
    doc = copy.deepcopy(result())
    for key, status in changes.items():
        probe, _, sub = key.partition("/")
        subs = doc["probes"][probe]["sub_results"]
        if status is None:
            subs.pop(sub)
        else:
            subs[sub]["status"] = status
    if version:
        doc["harness_version"] = version
    return doc


def with_block(adapter, **keys):
    """``adapter`` (a loaded dict) whose exec block has these keys replaced; None drops one."""
    data = copy.deepcopy(adapter)
    for key, value in keys.items():
        if value is None:
            data["exec"].pop(key, None)
        else:
            data["exec"][key] = value
    return data


def write_result(root, doc):
    path = os.path.join(str(root), ".adlc", "research", "harness-probes", "codex.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def version_binary(bindir, version):
    os.makedirs(str(bindir), exist_ok=True)
    path = os.path.join(str(bindir), "codex")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\n[ \"$1\" = --version ] && echo '%s'\n" % version)
    os.chmod(path, 0o755)
    return path


# ---- the shipped blocks -----------------------------------------------------------------------
def test_the_shipped_blocks_load_and_claude_gains_neither_key():
    """ADR-3, BR-22: Codex's block loads with both keys, its roots are sandbox_roots.py's list
    (so the probe measures what the adapter declares, LESSON-888), and its exits are OQ-2's.
    Claude's block carries neither key, is no sandboxing adapter, and its worktree gate is the
    one REQ-662 wrote."""
    block = codex()["exec"]
    assert block["sandbox_write"] == {"mechanism": "writable-roots",
                                      "roots": list(sandbox_roots.COMMIT_ROOT_TEMPLATES),
                                      "probe": ROW}
    assert block["exits"] == [{"command": ["npm", "ci"], "reason": "network"},
                              {"command": ["npm", "install"], "reason": "network"}]
    assert [r for r in block["probes"] if r["id"] == ROW] == [
        {"id": ROW, "ran_at": result()["probes"]["git-write-worktree"]["ran_at"],
         "harness_version": CODEX_VERSION, "status": "pass"}]
    claude = ha.load_adapter(CLAUDE_YML, toolkit=TOOLKIT)
    assert "sandbox_write" not in claude["exec"] and "exits" not in claude["exec"]
    assert not ev.sandboxing(claude) and ev.worktree_variant(claude) is None
    assert ev.verdict(claude, None, claude["exec"]["harness_version"]).verified


@pytest.mark.parametrize("key, line", [
    ("sandbox_write", "  sandbox_write: {mechanism: writable-roots, roots: [\"{admin}/index\"], "
                      "probe: git-write-worktree/sandboxed-commit}\n"),
    ("exits", "  exits: [{command: [npm, ci], reason: network}]\n"),
])
def test_neither_key_loads_where_nothing_is_sandboxed(tmp_path, key, line):
    """ADR-3: both keys are read only where capabilities.unmatched_default is sandbox. On
    Claude's block either one refuses the adapter, naming the key."""
    anchor = "  working_copy: {strategy: worktree}\n"
    exc = refusal(tmp_path, [(anchor, anchor + line)], source=CLAUDE_YML)
    assert exc.field == "exec." + key
    assert "unmatched_default" in str(exc) and "sandbox" in str(exc)


# ---- BR-7 -------------------------------------------------------------------------------------
def test_the_declaration_stands_on_its_probe_row(tmp_path):
    """BR-7, AC-5: the loader refuses the declaration with no citation, with a failing one and
    with one from another harness_version, and a recorded block, which cites none. The verdict
    recomputes the cited row from the result file: missing, failing, or recorded under another
    harness_version reads unverified naming the row. The shipped declaration against the
    committed result reads verified (the must-not-refuse case)."""
    cases = [
        ([(CITATION, "")], "is not cited in exec.probes"),
        ([(CITATION, CITATION.replace("status: pass", "status: fail"))], "reading 'fail'"),
        ([(CITATION, CITATION.replace("codex-cli 0.166.0", "codex-cli 0.167.0"))],
         "another version"),
        ([("  verification: probes\n", "  verification: recorded\n"),
          (re.compile(r"  probes:\n(    .*\n)+"), "")], "verification: recorded block"),
    ]
    for edits, words in cases:
        exc = refusal(tmp_path, edits)
        assert exc.field == "exec.sandbox_write.probe", exc
        assert words in str(exc), exc
    adapter = codex()
    good = ev.verdict(adapter, result(), CODEX_VERSION)
    assert good.verified and good.problems == (), good
    for changes, version, words in (
            ({"git-write-worktree/sandboxed-commit": None}, None, "is not in the result file"),
            ({"git-write-worktree/sandboxed-commit": "fail"}, None, "reads fail"),
            ({"git-write-worktree/sandboxed-commit": "unknown"}, None, "reads unknown"),
            ({}, "codex-cli 0.167.0", "0.167.0")):
        bad = ev.verdict(adapter, reading(changes, version), CODEX_VERSION)
        assert bad.status == "unverified" and ROW in bad.subjects, bad
        assert any(words in p.detail for p in bad.problems if p.subject == ROW), bad
        assert ROW in bad.doctor_line()
    # The exemption a recorded block has from the probe gate does not reach the key.
    recorded = with_block(adapter, verification="recorded", probes=None)
    assert "sandbox_write" in ev.verdict(recorded, result(), CODEX_VERSION).subjects
    # A cache that drops the row, or caches a stale ran_at, is not the verdict either.
    dropped = with_block(adapter, probes=[r for r in adapter["exec"]["probes"]
                                          if r["id"] != ROW])
    assert ROW in ev.verdict(dropped, result(), CODEX_VERSION).subjects
    stale = with_block(adapter, probes=[dict(r, ran_at="2026-11-17T23:49:29Z")
                                        if r["id"] == ROW else r
                                        for r in adapter["exec"]["probes"]])
    detail = [p.detail for p in ev.verdict(stale, result(), CODEX_VERSION).problems
              if p.subject == ROW]
    assert detail and "ran_at" in detail[0], detail


@pytest.mark.parametrize("root, words", [
    ("{admin}/../config", "`..`"),
    ("{common}/objects/../config", "`..`"),
    ("{admin}/{worktree}/index", "placeholder {worktree}"),
    ("{admin}/index}", "brace"),
    ("/repo/.git/index", "must start with {admin}/ or {common}/"),
    ("{branch}/index", "must start with {admin}/ or {common}/"),
    ("index", "must start with {admin}/ or {common}/"),
    ("{admin}/", "the whole {admin} directory"),
    ("{common}/", "the whole {common} directory"),
    ("{admin}/{branch}", "fixed name"),
    ("{admin}/{common}/objects", "names {admin} or {common}"),
    ("{admin}//index", "empty or `.` segment"),
    ("{common}/config", "never writable"),
    ("{common}/config.lock", "never writable"),
    ("{common}/Config", "never writable"),
    ("{common}/hooks", "never writable"),
    ("{common}/hooks/pre-commit", "never writable"),
    ("{common}/info/attributes", "never writable"),
    ("{admin}/commondir", "never writable"),
    ("{admin}/gitdir", "never writable"),
    ("{admin}/config.worktree", "never writable"),
    ("{common}/packed-refs", "never writable"),
    ("{common}/packed-refs.lock", "never writable"),
    ("{common}/worktrees/other/index", "never writable"),
    ("{admin}/index\\x", "a quote, a backslash"),
])
def test_a_root_outside_the_bounds_refuses_the_adapter(tmp_path, root, words):
    """ADR-3, BR-5: a root must start with {admin}/ or {common}/, name no `..`, hold no other
    placeholder, and name none of BR-5's never-writable paths. Each refusal names the root."""
    exc = refusal(tmp_path, [('      - "{admin}/index"\n', "      - %s\n" % json.dumps(root))])
    assert exc.field == "exec.sandbox_write.roots[0]", exc
    assert words in str(exc), exc


@pytest.mark.parametrize("root", [
    "{common}/index", "{common}/HEAD", "{common}/modules/sub/index", "{common}/refs",
    "{common}/refs/heads", "{common}/refs/tags/{branch}", "{common}/remotes", "{common}/shallow",
    "{common}/objects/info/alternates", "{common}/objects/pack", "{admin}/MERGE_HEAD",
    "{admin}/logs/HEAD", "{common}/logs/HEAD", "{common}/FETCH_HEAD",
])
def test_a_root_is_one_of_adr1s_thirteen(tmp_path, root):
    """REQ-726 Phase 5 (C7.6): root validation is an allowlist. Each of these passes the
    first-segment checks above and opens what BR-5 never makes writable, or what no commit was
    measured to write; the loader refuses it, naming the entry and ADR-1's list."""
    exc = refusal(tmp_path, [('      - "{admin}/index"\n', "      - %s\n" % json.dumps(root))])
    assert exc.field == "exec.sandbox_write.roots[0]", exc
    assert repr(root) in str(exc) and "ADR-1's thirteen commit roots" in str(exc), exc


def test_each_of_the_thirteen_loads_alone(tmp_path):
    """The benign path of the allowlist (LESSON-440): each of ADR-1's templates loads as a
    declaration of its own, and so does the whole list in another order."""
    lines = "".join("      - %s\n" % json.dumps(t) for t in sandbox_roots.COMMIT_ROOT_TEMPLATES)
    for template in sandbox_roots.COMMIT_ROOT_TEMPLATES:
        one = edited(tmp_path, [(lines, "      - %s\n" % json.dumps(template))])
        assert ha.load_adapter(one, toolkit=TOOLKIT)["exec"]["sandbox_write"]["roots"] == \
            [template]
    backwards = list(reversed(sandbox_roots.COMMIT_ROOT_TEMPLATES))
    path = edited(tmp_path, [(lines, "".join("      - %s\n" % json.dumps(t) for t in backwards))])
    assert ha.load_adapter(path, toolkit=TOOLKIT)["exec"]["sandbox_write"]["roots"] == backwards


@pytest.mark.parametrize("edits, field, words", [
    ([("    mechanism: writable-roots\n", "    mechanism: bind-mount\n")],
     "exec.sandbox_write.mechanism", "'bind-mount' is not one of writable-roots"),
    ([("    probe: git-write-worktree/sandboxed-commit\n",
       "    probe: git-write-worktree/root-is-worktree\n")],
     "exec.sandbox_write.probe", "is not one of git-write-worktree/sandboxed-commit"),
    ([("    probe: git-write-worktree/sandboxed-commit\n", "")],
     "exec.sandbox_write.probe", "is required"),
    ([('      - "{admin}/HEAD"\n', '      - "{admin}/index"\n')],
     "exec.sandbox_write.roots[2]", "listed twice"),
    ([("    mechanism: writable-roots\n", "    mechanism: writable-roots\n    paths: []\n")],
     "exec.sandbox_write.paths", "unknown key"),
])
def test_the_declaration_has_a_closed_shape(tmp_path, edits, field, words):
    exc = refusal(tmp_path, edits)
    assert exc.field == field and words in str(exc), exc


# ---- BR-8 -------------------------------------------------------------------------------------
def test_every_exit_carries_a_closed_reason(tmp_path):
    """BR-8, OQ-2: every shipped exit is a routine-tier command of templates/permissions.yml
    as written there, with one reason from the closed set. An empty list, and git add and git
    commit as `write-outside` exits, load (the must-not-refuse cases)."""
    perms = ha.load_permissions(ha.permissions_path(TOOLKIT))
    routine = {tuple(c) for e in perms["entries"] if e["tier"] == "routine"
               for c in e["commands"]}
    exits = codex()["exec"]["exits"]
    assert exits and all(e["reason"] in ha.EXIT_REASONS for e in exits)
    assert all(tuple(e["command"]) in routine for e in exits)
    assert ha.EXIT_REASONS == ("network", "write-outside")
    empty = ha.load_adapter(edited(tmp_path, [(NPM_CI + NPM_INSTALL, ""),
                                              ("  exits:\n", "  exits: []\n")]), toolkit=TOOLKIT)
    assert empty["exec"]["exits"] == []
    commits = ha.load_adapter(edited(tmp_path, [(NPM_INSTALL, NPM_INSTALL + COMMIT_EXITS)]),
                              toolkit=TOOLKIT)
    assert [e["reason"] for e in commits["exec"]["exits"]][2:] == ["write-outside"] * 2


@pytest.mark.parametrize("line, field, words", [
    ("    - {command: [npm, ci]}\n", "exec.exits[0].reason", "is required"),
    ("    - {command: [npm, ci], reason: offline}\n", "exec.exits[0].reason",
     "'offline' is not one of network, write-outside"),
    ("    - {command: [npm, ci], reason: \"\"}\n", "exec.exits[0].reason", "is not one of"),
    ("    - {reason: network}\n", "exec.exits[0].command", "is required"),
    ("    - {command: [npm, ci, --ignore-scripts], reason: network}\n", "exec.exits[0].command",
     "not a routine-tier command"),
    ("    - {command: [rm, -rf], reason: write-outside}\n", "exec.exits[0].command",
     "not a routine-tier command"),
    ("    - {command: [tools/adlc/fence-run], reason: network}\n", "exec.exits[0].command",
     "not a routine-tier command"),
    ("    - {command: [npm, install], reason: network}\n", "exec.exits[1].command",
     "listed twice"),
    ("    - {command: [npm, ci], reason: network, why: x}\n", "exec.exits[0].why", "unknown key"),
    ("    - npm ci\n", "exec.exits[0]", "must be a mapping"),
])
def test_an_exit_with_no_or_unknown_reason_refuses_the_adapter(tmp_path, line, field, words):
    """AC-6: an exit with no reason or one outside the closed set, a command the routine tier
    does not hold as written (a deny-tier one, a longer argv, the fence runner), and a
    duplicate each refuse the adapter, naming the key."""
    exc = refusal(tmp_path, [(NPM_CI, line)])
    assert exc.field == field, exc
    assert words in str(exc), exc


# ---- AC-5: the worktree gate ------------------------------------------------------------------
def test_worktree_is_refused_without_the_sandboxed_commit_row(tmp_path):
    """BR-7, AC-5: with git add and git commit off `exits`, `worktree` stands on the
    sandboxed-commit variant alone. Through the pre-flight's own call (`recompute` over the
    result file under ToolkitRoot and the installed binary's version): with that variant
    missing or failing it reads unverified naming git-write-worktree; with it passing it reads
    verified, and a failing variant the commit does not run as (root-is-worktree,
    writable-roots-repo) decides nothing."""
    adapter = ea.load("codex", TOOLKIT)
    assert ev.sandboxing(adapter.adapter) and not ev.commit_is_exit(adapter.block)
    assert ev.worktree_variant(adapter.adapter) == "sandboxed-commit"
    binary = version_binary(tmp_path / "bin", CODEX_VERSION)
    for n, (changes, verified) in enumerate((
            ({}, True),
            ({"git-write-worktree/root-is-worktree": "fail"}, True),
            ({"git-write-worktree/writable-roots-repo": "fail"}, True),
            ({"git-write-worktree/sandboxed-commit": "fail"}, False),
            ({"git-write-worktree/sandboxed-commit": None}, False))):
        root = tmp_path / ("toolkit%d" % n)
        write_result(root, reading(changes))
        verdict = ev.recompute(adapter, str(root), binary)
        assert verdict.verified is verified, (changes, verdict)
        if not verified:
            gate = [p.detail for p in verdict.problems if p.subject == "git-write-worktree"]
            assert gate and "worktree" in gate[0] and "sandboxed-commit" in gate[0], verdict
            assert "runs inside the sandbox" in gate[0]


def test_root_is_worktree_admits_worktree_where_the_commit_is_an_exit(tmp_path):
    """BR-7, BR-3: with git add and git commit on `exits`, the commit runs under an allow and
    root-is-worktree admits `worktree` as before, whatever sandboxed-commit reads, once no
    declaration stands on that row; a failing root-is-worktree refuses it, and does so even
    with the declaration kept, where sandboxed-commit passes."""
    loaded = ha.load_adapter(edited(tmp_path, [(NPM_INSTALL, NPM_INSTALL + COMMIT_EXITS)]),
                             toolkit=TOOLKIT)
    assert ev.commit_is_exit(loaded["exec"])
    assert ev.worktree_variant(loaded) == "root-is-worktree"
    undeclared = with_block(loaded, sandbox_write=None,
                            probes=[r for r in loaded["exec"]["probes"] if r["id"] != ROW])
    assert ev.worktree_variant(undeclared) == "root-is-worktree"
    sandboxed_fails = reading({"git-write-worktree/sandboxed-commit": "fail"})
    assert ev.verdict(undeclared, sandboxed_fails, CODEX_VERSION).verified
    for adapter in (undeclared, loaded):
        bad = ev.verdict(adapter, reading({"git-write-worktree/root-is-worktree": "fail"}),
                         CODEX_VERSION)
        gate = [p.detail for p in bad.problems if p.subject == "git-write-worktree"]
        assert gate and "root-is-worktree" in gate[0] and "under an allow" in gate[0], bad
    # With no declaration and no commit exits, every run keeps the two commands as exits
    # (BR-3), so root-is-worktree is still what the commit runs as.
    bare = with_block(undeclared, exits=[{"command": ["npm", "ci"], "reason": "network"}])
    assert ev.commit_is_exit(bare["exec"]) and ev.worktree_variant(bare) == "root-is-worktree"
