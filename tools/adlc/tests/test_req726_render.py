"""REQ-726 TASK-299: the Codex exec rule file allows the runner and the exits, a commit's own
paths are writable roots in the working copy's config, and a repository that cannot take them
keeps the commit commands as exits.

Architecture ADR-1 and ADR-4. On an adapter whose sandbox contains what no rule matches, an
allow is an exit (LESSON-887): the rule file holds the fence runner, the adapter's exits and the
deny tier, and every other routine command is `sandboxed`, declared by one rule. Before every
launch the engine names ADR-1's thirteen roots for the working copy in its `.codex/config.toml`,
and the bypass scan accepts exactly those. Where the arrangement cannot be set up (no
declaration, a branch ref that is not a loose file, signed commits, a commit hook) `git add` and
`git commit` join that run's exits and one pre-flight line says why (BR-3, OQ-9).

No test here launches a real harness. The exec fake has no sandbox: it shows what the engine
writes and checks, never what Codex's sandbox permits (that is TASK-303's).
"""

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_safety as es  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import exec_verify as ev  # noqa: E402
import fence_census as fc  # noqa: E402
import harness_adapter as ha  # noqa: E402
import harness_render as hr  # noqa: E402
import sandbox_roots as sr  # noqa: E402
import sprint_exec as se  # noqa: E402
import toml_merge  # noqa: E402

TOOLKIT = eh.TOOLKIT
REQ = "REQ-901"
BRANCH = "feat/REQ-901-thing"
CLOSE_BRANCH = "chore/%s-close-out" % REQ
ROOTS_KEY = "sandbox_workspace_write.writable_roots"
_RULE_RE = re.compile(r'^prefix_rule\(pattern=(\[.*\]), decision="([a-z]+)"\)$', re.M)

#: Every allow the Codex exec rule file held before this change, the runner's aside: the
#: routine tier as the exec render kept it at f2dbaa2. The rule file is never committed, so
#: this list is its golden (AC-6). No allow may appear that is not here.
BEFORE_ALLOWS = (
    ("git", "status"), ("git", "diff"), ("git", "log"), ("git", "show"), ("git", "merge-base"),
    ("git", "rev-parse"), ("git", "for-each-ref"), ("git", "diff-tree"),
    ("git", "config", "--get"), ("git", "config", "user.email"), ("git", "config", "user.name"),
    ("git", "add"), ("git", "commit"), ("git", "pull"), ("git", "fetch"), ("git", "checkout"),
    ("git", "rebase"), ("git", "merge"), ("git", "worktree"), ("git", "stash"),
    ("git", "restore"), ("gh", "pr", "view"), ("gh", "pr", "diff"), ("gh", "pr", "list"),
    ("gh", "pr", "checks"), ("gh", "issue", "list"), ("gh", "issue", "view"),
    ("gh", "run", "list"), ("gh", "run", "view"), ("gh", "run", "watch"),
    ("gh", "auth", "status"), ("gh", "pr", "create"), ("gh", "pr", "ready"),
    ("gh", "pr", "review"), ("gh", "pr", "edit"), ("gh", "pr", "comment"), ("gh", "api"),
    ("npm", "test"), ("npm", "run"), ("npm", "ci"), ("npm", "install"), ("npx",), ("ls",),
    ("find",), ("readlink",), ("which",), ("test",), ("date",), ("echo",), ("cat",), ("grep",),
    ("head",), ("tail",), ("wc",), ("pwd",), ("mkdir",), ("cp",), ("touch",), ("sed",),
    ("awk",), ("gcloud", "config", "get-value"), ("gcloud", "run", "services", "list"))
#: Every `forbidden` rule the Codex exec rule file held at f2dbaa2, in its order (BR-23).
BEFORE_FORBIDDEN = (
    ("git", "push", "--force"), ("git", "push", "-f"), ("git", "push", "--force", "main"),
    ("git", "push", "--force", "origin", "main"), ("git", "reset", "--hard"),
    ("git", "clean", "-f"), ("git", "clean", "-fd"), ("git", "branch", "-D"),
    ("gh", "pr", "merge"), ("adlc_forge_pr_merge",), ("gh", "pr", "close"), ("gh", "release"), ("rm", "-rf"),
    ("rm", "-f"), ("./deploy.sh",), ("terraform", "apply"), ("terraform", "destroy"),
    ("az", "repos", "pr"), ("git", "push", "--force-with-lease"),
    ("git", "worktree", "remove"), ("git", "worktree", "prune"), ("rm", "-r"), ("rm", "-fr"),
    ("adlc", "sprint-exec", "approve"), ("adlc", "sprint-exec", "reject"),
    ("adlc", "sprint-exec", "answer"), ("adlc", "sprint-exec", "abort"),
    ("adlc", "sprint-exec", "reissue"), ("adlc", "sprint-exec", "resume"),
    ("adlc", "sprint-exec", "run"))
#: sha256 of :func:`_claude_fingerprint` at f2dbaa2, the commit this change was made on, with
#: the toolkit root written `<ROOT>`: Claude's exec tiers, entries, findings, report and
#: settings document, and Codex's deny tier and policy file. It moves when templates/
#: permissions.yml, harness/claude.yml or Codex's deny tier moves; recompute it then from the
#: commit that moves them, never from this change's code alone. Recomputed for BUG-313, whose
#: commit adds `adlc_forge_pr_merge` to the deny tier and nothing else to either render.
BASE_FINGERPRINT = "7bc92f8357d6a0f6eff0de18da9e4140580c3bf9cecbb3938953b655116f1c09"


# ---- helpers ---------------------------------------------------------------------------------
def _codex(toolkit=TOOLKIT):
    return ea.load("codex", toolkit)


def _result(adapter, toolkit=TOOLKIT):
    return ev.read_result(adapter, toolkit)


def _rules(text):
    """``[(decision, pattern tuple)]`` of a starlark rule file, in order."""
    return [(m.group(2), tuple(json.loads(m.group(1)))) for m in _RULE_RE.finditer(text)]


def _allows(text, runner=None):
    return [p for d, p in _rules(text) if d == "allow" and p != (runner,)]


def _git(cwd, *args, env=None):
    return subprocess.run(["git", "-C", str(cwd)] + list(args), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True, check=True,
                          env=env).stdout


def _dirs(wc):
    """``(admin, common)`` of a working copy, real paths, as plain git reports them."""
    lines = _git(wc, "rev-parse", "--path-format=absolute", "--git-dir",
                 "--git-common-dir").splitlines()
    return os.path.realpath(lines[0]), os.path.realpath(lines[1])


def _expected_roots(admin, common, branch):
    """ADR-1's thirteen paths, spelled from its templates by hand."""
    return [t.replace("{admin}", admin).replace("{common}", common).replace("{branch}", branch)
            for t in sr.COMMIT_ROOT_TEMPLATES]


def _project_config():
    with open(os.path.join(TOOLKIT, "harness", "codex", "rendered", "config.toml"),
              encoding="utf-8") as fh:
        return fh.read()


def _config_with(roots):
    """The working copy's `.codex/config.toml` the engine writes with ``roots``."""
    return (_project_config() + "\n[sandbox_workspace_write]\nwritable_roots = %s\n"
            % json.dumps(roots))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _without_declaration(box):
    """The sandbox ToolkitRoot's Codex adapter with no `exec.sandbox_write` (AC-2)."""
    path = os.path.join(box.toolkit, "harness", "codex.yml")
    text = eh.read_text(path)
    start = text.index("  sandbox_write:\n")
    end = text.index("    probe: git-write-worktree/sandboxed-commit\n", start)
    end += len("    probe: git-write-worktree/sandboxed-commit\n")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text[:start] + text[end:])
    assert "sandbox_write" not in ea.load("codex", box.toolkit).block


def _toolbox(box, tmp_path):
    """A prepared toolbox over the sandbox repo, its common gitdir recorded now."""
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True)
    tb = se.Toolbox(str(run_dir), box.toolkit, box.environ)
    tb.prepare("github")
    tb.register_tree(str(box.repo))
    return tb


def _worktree(box, name="wt", branch=BRANCH):
    wc = os.path.join(os.path.realpath(str(box.repo)), ".worktrees", name)
    _git(box.repo, "worktree", "add", "-q", "-b", branch, wc, "main")
    return wc


def _saw(box, path):
    """What the fake read at ``path`` in each launch, the close-out's included, in order, as
    ``(cwd, text)``."""
    rows = [json.loads(ln) for ln in eh.read_text(box.home / ("saw-%s.jsonl" % REQ))
            .splitlines() if ln]
    return [(os.path.realpath(row["cwd"]), row["saw"][path]) for row in rows
            if path in row["saw"]]


# ---- BR-8, AC-6: the rule file allows the runner and the exits only ------------------------
def test_the_rule_file_allows_the_runner_and_the_exits_only():
    """The Codex exec rule file holds an allow for the fence runner and for `npm ci` and
    `npm install`, the adapter's exits, and no other; every one of them was an allow before
    this change (the list adds none, BR-8). A run that keeps the commit commands as exits
    adds `git add` and `git commit`, which were allows before too."""
    codex = _codex()
    runner = codex.fence_runner()
    files = codex.rule_files(BRANCH, (), _result(codex))
    rules = _rules(files.rule_file)
    assert [p for d, p in rules if d == "allow"].count((runner,)) == 1
    exits = [tuple(e["command"]) for e in codex.block["exits"]]
    assert exits == [("npm", "ci"), ("npm", "install")]
    assert _allows(files.rule_file, runner) == exits
    assert set(_allows(files.rule_file, runner)) <= set(BEFORE_ALLOWS)
    fallback = codex.rule_files(BRANCH, (), _result(codex), se.FALLBACK_EXITS)
    assert _allows(fallback.rule_file, runner) == [("git", "add"), ("git", "commit")] + exits
    assert set(_allows(fallback.rule_file, runner)) <= set(BEFORE_ALLOWS)
    # Every reason is from the closed set the loader reads, and the fallback's is write-outside.
    for entry in list(codex.block["exits"]) + list(se.FALLBACK_EXITS):
        assert entry["reason"] in ha.EXIT_REASONS
    assert {e["reason"] for e in se.FALLBACK_EXITS} == {"write-outside"}
    assert [tuple(e["command"]) for e in se.FALLBACK_EXITS] == list(ev.COMMIT_COMMANDS)


def test_every_forbidden_rule_survives():
    """BR-23, AC-16: every `forbidden` rule the rule file held before is there, in the same
    order, with the commit roots and with the fallback; the user policy file holds the same
    rules and no allow. The deny tier's spellings come from every routine candidate, allowed
    or not, so dropping an allow loses no deny."""
    codex = _codex()
    for exits in ((), se.FALLBACK_EXITS):
        files = codex.rule_files(BRANCH, (), _result(codex), exits)
        assert tuple(p for d, p in _rules(files.rule_file) if d == "forbidden") \
            == BEFORE_FORBIDDEN
        policy = _rules(files.user_policy_file)
        assert {d for d, _p in policy} == {"forbidden"}
        assert tuple(p for _d, p in policy) == BEFORE_FORBIDDEN
        report = codex.exec_report(_result(codex), exits=exits)
        assert report.deny_unsupported == [] and report.whole_tier is None


# ---- BR-11, AC-8: the omissions are declared by one rule ----------------------------------
def test_sandboxed_omissions_are_declared_by_rule():
    """Each routine command that is neither the runner nor an exit is a `sandboxed` finding,
    which the pre-flight reads as declared on a sandboxing adapter, so no `accepted_fidelity`
    entry is needed per command, and none says `sandboxed`. The run log's report lists each
    with its count. The rule is the capability's: on an adapter that does not sandbox what no
    rule matches, the same finding is a loss no entry declares."""
    codex = _codex()
    report = codex.exec_report(_result(codex), ev.verdict(codex, _result(codex),
                                                          codex.block["harness_version"]))
    assert report.undeclared == []
    sandboxed = [f for f in report.findings if f.verdict == hr.SANDBOXED]
    exits = {" ".join(e["command"]) for e in codex.block["exits"]}
    inexpressible = {f.command for f in report.findings if f.verdict == "inexpressible"}
    routine = [" ".join(c) for e in ha.load_permissions(ha.permissions_path(TOOLKIT))["entries"]
               if e["tier"] == "routine" and e["id"] != hr.FENCE_ID for c in e["commands"]]
    assert sorted(f.command for f in sandboxed) == sorted(
        c for c in routine if c not in exits and c not in inexpressible)
    for f in sandboxed:
        # No entry declares it: the rule does.
        assert hr.accepted(codex.adapter, f.entry, f.command, "exec") is None, f
        assert f.format() in report.report
    # The one exec `widened:` entry left is an exit's (`npm ci`), which the render allows.
    widened = {key: value["exec"] for key, value in codex.adapter["accepted_fidelity"].items()
               if isinstance(value, dict) and str(value.get("exec", "")).startswith("widened:")}
    assert widened == {"npm.ci:npm ci": "widened:npm ci"}, widened
    assert "npm ci" in exits
    assert "sandboxed=%d" % len(sandboxed) in report.report[-1]
    for value in codex.adapter["accepted_fidelity"].values():
        assert hr.SANDBOXED not in json.dumps(value)
    plain = dict(codex.adapter, capabilities=dict(codex.adapter["capabilities"],
                                                  unmatched_default="prompt"))
    assert hr.exec_undeclared(plain, sandboxed[:1]) == sandboxed[:1]
    assert hr.exec_undeclared(codex.adapter, sandboxed[:1]) == []


def test_an_undeclared_drop_still_refuses(tmp_path):
    """AC-8: the engine's pre-flight on the shipped Codex block passes with the `sandboxed`
    omissions declared by rule (the benign path). With the exec declaration of one routine
    entry the render drops (`git branch`, which would wrap a deny) taken out, the same
    pre-flight refuses and names it: an `inexpressible` loss still needs its entry."""
    for name in ("ok", "drop"):
        (tmp_path / name).mkdir()
    box = eh.adapter_sandbox(tmp_path / "ok", "codex")
    batch = box.orch().preflight([REQ], harness="codex", shared=True)
    assert any(" sandboxed " in line for line in batch.fidelity)
    other = eh.adapter_sandbox(tmp_path / "drop", "codex")
    path = os.path.join(other.toolkit, "harness", "codex.yml")
    text = eh.read_text(path)
    old = '"git.read:git branch": {project: inexpressible, exec: inexpressible}'
    assert text.count(old) == 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(old, '"git.read:git branch": {project: inexpressible}'))
    with pytest.raises(se.Refused) as exc:
        other.orch().preflight([REQ], harness="codex", shared=True)
    assert "loses what accepted_fidelity does not declare" in str(exc.value)
    assert "git.read [git branch] inexpressible" in str(exc.value)


# ---- BR-9: the commit commands leave the list only with the roots --------------------------
def test_commit_commands_leave_the_list_only_with_the_roots(tmp_path):
    """With the roots the rule file has no `git add` or `git commit` allow, and the run's
    render, rule file and verdict say the commit runs in the sandbox; with a fallback the run's
    render holds both, as exits, and the verdict reads the variant whose commit runs under an
    allow (`root-is-worktree`), as a run with those exits in its block is judged (BR-7)."""
    codex = _codex()
    runner = codex.fence_runner()
    roots = codex.rule_files(BRANCH, (), _result(codex))
    assert not {("git", "add"), ("git", "commit")} & set(_allows(roots.rule_file, runner))
    fallback = codex.rule_files(BRANCH, (), _result(codex), se.FALLBACK_EXITS)
    assert {("git", "add"), ("git", "commit")} <= set(_allows(fallback.rule_file, runner))
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.orch()
    run = types.SimpleNamespace(exec={"sandboxCommit": {"mode": "roots"}})
    assert orch._judged(codex, run) is codex
    assert ev.worktree_variant(codex.adapter) == "sandboxed-commit"
    run.exec["sandboxCommit"] = {"mode": "exits", "reason": se.HOOKED}
    judged = orch._judged(codex, run)
    assert ev.worktree_variant(judged) == ev.ALLOWED_COMMIT == "root-is-worktree"
    assert ev.verdict(judged, _result(codex), codex.block["harness_version"]).verified
    assert codex.block["exits"] == [{"command": ["npm", "ci"], "reason": "network"},
                                    {"command": ["npm", "install"], "reason": "network"}]


# ---- BR-3, AC-2: the fallback, per repository ----------------------------------------------
def test_a_repo_that_cannot_take_the_roots_keeps_the_commit_exits(tmp_path):
    """The pre-flight reads the working copy's own git, as its session's `git commit` would,
    and keeps the commit commands as exits for each of the four reasons: no declaration, a
    branch ref that is not a loose file, `commit.gpgsign` true in the effective config, an
    executable commit hook in the effective hooks path. A repository with none of them gets
    ADR-1's roots for that working copy (the benign path), and so do a sample hook, a hook that
    is not executable and a hook a commit does not run."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.orch()
    codex = _codex(box.toolkit)
    common = os.path.realpath(str(box.repo / ".git"))
    hooks = os.path.join(common, "hooks")
    os.makedirs(hooks, exist_ok=True)
    for name, mode in (("pre-commit.sample", 0o755), ("commit-msg.sample", 0o755),
                       ("pre-push", 0o755)):
        with open(os.path.join(hooks, name), "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 0\n")
        os.chmod(os.path.join(hooks, name), mode)
    with open(os.path.join(hooks, "post-commit"), "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\nexit 0\n")
    os.chmod(os.path.join(hooks, "post-commit"), 0o644)
    wc = _worktree(box)
    tb = _toolbox(box, tmp_path)
    admin, _common = _dirs(wc)
    record, roots = orch._sandbox_commit(codex, tb, [(str(box.repo), wc)], BRANCH)
    assert record == {"mode": "roots", "reason": None, "detail": None}
    assert roots == {wc: _expected_roots(admin, common, BRANCH)}
    # Before the working copy exists the repository is read, and a branch not made yet passes.
    record, roots = orch._sandbox_commit(codex, tb, [(str(box.repo), None)], "feat/REQ-902-x")
    assert record["mode"] == "roots" and roots == {}

    def reason(adapter=codex, where=wc):
        got, rooted = orch._sandbox_commit(adapter, tb, [(str(box.repo), where)], BRANCH)
        assert got["mode"] == "exits" and rooted == {}
        return got["reason"], got["detail"]

    # 1. No declaration on the adapter.
    bare = ea.ExecAdapter(dict(codex.adapter, exec={k: v for k, v in codex.block.items()
                                                     if k != "sandbox_write"}), box.toolkit)
    assert reason(bare) == (se.NO_DECLARATION, "harness codex declares no exec.sandbox_write")
    # 2. Commits signed, in the operator's user config (which the session's git reads).
    gitconfig = box.home / ".gitconfig"
    plain = gitconfig.read_text()
    gitconfig.write_text(plain + "[commit]\n\tgpgsign = true\n")
    assert reason() == (se.SIGNED, "commit.gpgsign is true in %s's git config" % wc)
    gitconfig.write_text(plain + "[commit]\n\tgpgsign = false\n")
    assert orch._sandbox_commit(codex, tb, [(str(box.repo), wc)], BRANCH)[0]["mode"] == "roots"
    # 3. A commit hook in the effective hooks path: core.hooksPath, then the repository's own.
    own = tmp_path / "my-hooks"
    own.mkdir()
    (own / "commit-msg").write_text("#!/bin/sh\nexit 0\n")
    (own / "commit-msg").chmod(0o755)
    gitconfig.write_text(plain + "[core]\n\thooksPath = %s\n" % own)
    assert reason() == (se.HOOKED, "the commit-msg hook %s is executable"
                        % os.path.join(str(own), "commit-msg"))
    gitconfig.write_text(plain)
    with open(os.path.join(hooks, "pre-commit"), "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\nexit 0\n")
    os.chmod(os.path.join(hooks, "pre-commit"), 0o755)
    hooked = _toolbox(box, tmp_path / "again")     # the hook is in the gitdir it records
    got, _rooted = orch._sandbox_commit(codex, hooked, [(str(box.repo), wc)], BRANCH)
    assert (got["reason"], got["detail"]) == (
        se.HOOKED, "the pre-commit hook %s is executable" % os.path.join(hooks, "pre-commit"))
    os.unlink(os.path.join(hooks, "pre-commit"))
    # 4. The branch ref packed: no root can name it.
    clean = _toolbox(box, tmp_path / "packed")
    _git(box.repo, "pack-refs", "--all")
    assert not os.path.lexists(os.path.join(common, "refs", "heads", "feat", "REQ-901-thing"))
    got, _rooted = orch._sandbox_commit(codex, clean, [(str(box.repo), wc)], BRANCH)
    assert (got["reason"], got["detail"]) == (
        se.REF_NOT_LOOSE, "refs/heads/%s is not a loose file under %s, so no writable root can "
                          "name it" % (BRANCH, common))
    got, _rooted = orch._sandbox_commit(codex, clean, [(str(box.repo), None)], BRANCH)
    assert got["reason"] == se.REF_NOT_LOOSE


@pytest.mark.parametrize("hook", ["reference-transaction", "post-index-change", "pre-auto-gc",
                                  "post-rewrite"])
def test_every_hook_a_commit_runs_keeps_the_exits(tmp_path, hook):
    """C3.2 (Phase 5): besides the four commit hooks, a commit runs `reference-transaction` as
    it moves the ref, `post-index-change` as it writes the index, `pre-auto-gc` before its
    automatic gc and `post-rewrite` on `--amend`. Each, executable in the effective hooks path,
    keeps the commit commands as exits, naming it; not executable, it does not."""
    assert hook in se.COMMIT_HOOKS
    box = eh.adapter_sandbox(tmp_path, "codex")
    codex = _codex(box.toolkit)
    own = tmp_path / "my-hooks"
    own.mkdir()
    (own / hook).write_text("#!/bin/sh\nexit 0\n")
    gitconfig = box.home / ".gitconfig"
    gitconfig.write_text(gitconfig.read_text() + "[core]\n\thooksPath = %s\n" % own)
    wc = _worktree(box)
    tb = _toolbox(box, tmp_path)
    orch = box.orch()
    (own / hook).chmod(0o644)
    assert orch._sandbox_commit(codex, tb, [(str(box.repo), wc)], BRANCH)[0]["mode"] == "roots"
    (own / hook).chmod(0o755)
    got, roots = orch._sandbox_commit(codex, tb, [(str(box.repo), wc)], BRANCH)
    assert (got["mode"], got["reason"], roots) == ("exits", se.HOOKED, {}), got
    assert got["detail"] == "the %s hook %s is executable" % (hook, own / hook)


def test_a_filter_a_tracked_file_takes_keeps_the_exits(tmp_path):
    """C3.3 (Phase 5): a clean or process filter runs its program with each `git add`, inside
    the sandbox, where git-lfs's writes under the common directory fail. A driver a tracked
    file takes keeps the commit commands as exits, naming the key, the file and the reason; a
    driver configured for every repository (`git lfs install` writes one to the user config)
    that no tracked file takes does not, nor does a `smudge` alone (the benign path)."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    codex = _codex(box.toolkit)
    gitconfig = box.home / ".gitconfig"
    gitconfig.write_text(gitconfig.read_text() + '[filter "lfs"]\n\tclean = git-lfs clean -- %f'
                         '\n\tprocess = git-lfs filter-process\n[filter "x"]\n\tsmudge = cat\n')
    wc = _worktree(box)
    tb = _toolbox(box, tmp_path)
    orch = box.orch()

    def decided():
        return orch._sandbox_commit(codex, tb, [(str(box.repo), wc)], BRANCH)[0]
    assert decided()["mode"] == "roots"
    with open(os.path.join(wc, ".gitattributes"), "w", encoding="utf-8") as fh:
        fh.write("*.bin filter=x\n")
    with open(os.path.join(wc, "a.bin"), "w", encoding="utf-8") as fh:
        fh.write("a\n")
    _git(wc, "add", ".gitattributes", "a.bin")
    assert decided()["mode"] == "roots"
    with open(os.path.join(wc, ".gitattributes"), "a", encoding="utf-8") as fh:
        fh.write("*.dat filter=lfs\n")
    with open(os.path.join(wc, "b.dat"), "w", encoding="utf-8") as fh:
        fh.write("b\n")
    _git(wc, "add", ".gitattributes", "b.dat")      # the test's git reads no lfs filter
    got = decided()
    assert (got["mode"], got["reason"]) == ("exits", se.FILTERED), got
    assert got["detail"].startswith("filter.lfs.clean is set in %s's git config and b.dat takes "
                                    "that filter" % wc), got["detail"]


def test_a_path_a_root_cannot_hold_refuses(tmp_path):
    """The roots are written into a TOML string: a working copy whose administrative directory
    holds a `"` cannot be named, and the launch is refused before anything is written, never
    fallen back from silently. A path that holds a newline or a quote is refused by the roots
    module and by the render of the table; an adapter with no writable-roots key refuses too."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    codex = _codex(box.toolkit)
    wc = _worktree(box, 'wt"q', branch="feat/REQ-904-q")
    assert '"' in _dirs(wc)[0]
    tb = _toolbox(box, tmp_path)
    with pytest.raises(se.Refused, match="cannot be named"):
        box.orch()._sandbox_commit(codex, tb, [(str(box.repo), wc)], "feat/REQ-904-q")
    for bad in ("/r/.git/worktrees/a\nb", '/r/.git/worktrees/a"b'):
        with pytest.raises(sr.RootsError):
            sr.sandbox_commit_roots(bad, "/r/.git", BRANCH)
        with pytest.raises(esf.SurfaceRefused, match="absolute path"):
            esf.roots_text(codex, [bad])
    with pytest.raises(esf.SurfaceRefused, match="user_owned"):
        esf.roots_text(dict(codex.adapter, paths={}), ["/tmp/a"])


def test_no_declaration_keeps_the_commit_exits(tmp_path):
    """AC-2, end to end on the fake: with no `exec.sandbox_write` the run keeps `git add` and
    `git commit` as exits, says so in one pre-flight line (and not again at the relaunch), the
    working copy's rule file allows both, its config holds no roots, the run log's report is
    this run's, and the pipeline prompt holds BUG-291's line once."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    _without_declaration(box)
    codex = _codex(box.toolkit)
    rule = codex.block["rule_file"]
    config = codex.adapter["paths"]["config"]["project"]
    box.blocked(saw=[rule, config], after_answer=dict(
        status="awaiting_approval", claim="awaiting_approval", sid="session-two",
        blockers=None, text=None, files={"z.txt": "z\n"}))
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "blocked"
    box.answer(orch, REQ, "go on")
    box.wait(orch)
    assert run.status == "awaiting_approval"
    line = se.SANDBOX_COMMIT_LINE % (REQ, se.NO_DECLARATION,
                                     "harness codex declares no exec.sandbox_write")
    assert box.out.getvalue().count(line) == 1
    assert run.exec["sandboxCommit"] == {"mode": "exits", "reason": se.NO_DECLARATION,
                                         "detail": "harness codex declares no exec.sandbox_write"}
    assert run.doc["sandboxRoots"] == {run.wc: []}
    seen = _saw(box, rule)
    assert len(seen) == 2
    for _cwd, text in seen:
        allows = _allows(text, codex.fence_runner())
        assert allows == [("git", "add"), ("git", "commit"), ("npm", "ci"), ("npm", "install")]
    assert [text for _cwd, text in _saw(box, config)] == [_project_config()] * 2
    [report] = [r["argv"] for r in box.log(run) if r["kind"] == "fidelity_report"]
    assert "codex exec git.write [git commit] exact" in report
    prompt = eh.read_text(run.file("prompt.txt"))
    assert prompt.count(ep.SANDBOXED_GIT_NOTE) == 1


def test_a_packed_branch_ref_is_found_before_launch(tmp_path):
    """BR-4 "must not strand": a run whose branch already exists as a packed ref is named at
    the pre-flight, before any session runs, and its launch renders the commit commands as
    exits; the launch reads the ref again and says nothing more."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    _git(box.repo, "branch", BRANCH, "main")
    _git(box.repo, "pack-refs", "--all")
    rule = _codex(box.toolkit).block["rule_file"]
    box.req(saw=[rule])
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval"
    assert run.exec["sandboxCommit"]["reason"] == se.REF_NOT_LOOSE
    assert box.out.getvalue().count("git add and git commit stay exits for this run") == 1
    [(_cwd, text)] = _saw(box, rule)
    assert ("git", "commit") in _allows(text)


# ---- BR-4, BR-5: the roots in the working copy's config ------------------------------------
def test_the_working_copy_config_names_the_commit_roots(tmp_path):
    """The working-copy render with a working copy's roots is the project render followed by
    the one table that names them, on one line, read back by the bypass scan's own reader as
    exactly those thirteen paths in ADR-1's order. Without roots it is the project render, as
    before (AC-22)."""
    codex = _codex()
    files = codex.rule_files(BRANCH, (), _result(codex))
    config = codex.adapter["paths"]["config"]["project"]
    assert esf.working_copy_render(codex, files, TOOLKIT)[config] == _project_config()
    roots = _expected_roots("/r/.git/worktrees/REQ-901", "/r/.git", BRANCH)
    plan = esf.working_copy_render(codex, files, TOOLKIT, roots)
    assert plan[config] == _config_with(roots)
    assert plan[codex.block["rule_file"]] == files.rule_file
    scan = toml_merge.scan(plan[config])
    value = scan.table_keys[("sandbox_workspace_write",)][("writable_roots",)]
    assert toml_merge._array_items(value.raw) == roots and len(roots) == 13
    assert esf.roots_key(codex) == ("sandbox_workspace_write", "writable_roots")
    assert ROOTS_KEY in codex.block["bypass_config_keys"][config]


def test_no_never_writable_path_is_a_root(tmp_path):
    """BR-5: the roots the engine resolves for a real linked working copy name only paths a
    commit of that working copy writes: each is under its administrative directory or the
    common directory, and none is, or holds, the repository's config, the hooks, `info/`,
    `packed-refs`, the pointer files, the working copy's own config, another working copy's
    administrative directory, the working copy itself (its `.codex/` included) or anything
    outside the repository."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    wc = _worktree(box)
    _worktree(box, "other", branch="feat/REQ-902-other")
    tb = _toolbox(box, tmp_path)
    _record, roots = box.orch()._sandbox_commit(_codex(box.toolkit), tb,
                                                [(str(box.repo), wc)], BRANCH)
    admin, common = _dirs(wc)
    never = [os.path.join(common, p) for p in ("config", "hooks", "info", "packed-refs",
                                               "config.worktree")]
    never += [os.path.join(admin, p) for p in ("commondir", "gitdir", "config.worktree")]
    never += [os.path.join(common, "worktrees", "other"), wc, os.path.join(wc, ".codex"),
              os.path.join(wc, ".git"), os.path.dirname(common)]
    assert len(roots[wc]) == 13
    for root in roots[wc]:
        assert root.startswith(admin + "/") or root.startswith(common + "/"), root
        for path in never:
            assert root != path and not path.startswith(root + "/"), (root, path)
            if path != os.path.dirname(common):
                assert not root.startswith(path + "/"), (root, path)
        rest = root[len(admin) + 1:] if root.startswith(admin + "/") else \
            root[len(common) + 1:]
        first = rest.split("/")[0]
        assert (first[:-5] if first.endswith(".lock") else first) not in ha.NEVER_WRITABLE, root


def test_roots_follow_every_launch_and_working_copy(tmp_path):
    """AC-3 (fake): the working copy's `.codex/config.toml` holds exactly ADR-1's thirteen
    paths for that working copy, computed from its own git directories and branch, at the
    first launch, at a relaunch, at a relaunch after the supervisor was resumed, and in the
    close-out working copy at its resume, for the chore branch. Each launch's surface checksum
    holds that text, and its rule file allows no commit command. The run records the roots and
    `exec.sandboxCommit` mode `roots`, and prints no fall-back line."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    codex = _codex(box.toolkit)
    rule = codex.block["rule_file"]
    config = codex.adapter["paths"]["config"]["project"]
    again = dict(status="blocked", claim="blocked", sid="session-two",
                 blockers=[{"reason": "reflector-questions", "question": "and?"}],
                 files={"y.txt": "y\n"})
    box.blocked(saw=[rule, config], after_answer=again, closeout={"saw": [config]})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    wc = run.wc
    admin, common = _dirs(wc)
    assert admin == os.path.join(common, "worktrees", "REQ-901")
    pipeline = _config_with(_expected_roots(admin, common, BRANCH))
    assert run.exec["sandboxCommit"] == {"mode": "roots", "reason": None, "detail": None}
    assert run.doc["sandboxRoots"] == {wc: _expected_roots(admin, common, BRANCH)}
    assert run.doc["surfaces"][wc]["files"][config] == _sha(pipeline)
    # A relaunch, from this supervisor.
    box.answer(orch, REQ, "go on")
    box.wait(orch)
    assert run.status == "blocked"
    # A relaunch after the supervisor is resumed, to the gate.
    box.req(after_answer=dict(status="awaiting_approval", claim="awaiting_approval",
                              sid="session-three", blockers=None, text=None,
                              files={"z.txt": "z\n"}))
    later = box.orch()
    later.resume()
    box.answer(later, REQ, "go on")
    box.wait(later)
    run = later.runs[REQ]
    assert run.status == "awaiting_approval", box.out.getvalue()
    assert run.doc["surfaces"][wc]["files"][config] == _sha(pipeline)
    box.approve(later)
    assert run.status == "merged", box.out.getvalue()
    close = os.path.join(os.path.realpath(str(box.repo)), ".worktrees", "%s-close-out" % REQ)
    closing = _config_with(_expected_roots(os.path.join(common, "worktrees",
                                                        "%s-close-out" % REQ),
                                           common, CLOSE_BRANCH))
    seen = _saw(box, config)
    assert seen == [(os.path.realpath(wc), pipeline)] * 3 + [(os.path.realpath(close), closing)]
    assert run.doc["surfaces"][close]["files"][config] == _sha(closing)
    assert run.doc["sandboxRoots"][close] == _expected_roots(
        os.path.join(common, "worktrees", "%s-close-out" % REQ), common, CLOSE_BRANCH)
    for _cwd, text in _saw(box, rule):
        assert not {("git", "add"), ("git", "commit")} & set(_allows(text))
    assert "stay exits for this run" not in box.out.getvalue()
    commits = [r["detail"] for r in box.log(run) if r["kind"] == "sandbox_commit"]
    assert [c["where"] for c in commits] == ["launch", "launch", "launch", "resume"]
    assert {c["mode"] for c in commits} == {"roots"}


# ---- BR-7, AC-5: the bypass scan accepts the engine's own roots and nothing else -----------
def test_the_bypass_scan_accepts_exactly_the_engines_roots(tmp_path):
    """The scan passes the working copy's config the engine rendered, roots included, and
    refuses, in the words of a bypass hit, a fourteenth root there, the same roots with none
    recorded for that working copy, and any root in the user config, the engine's own
    included."""
    codex = _codex()
    home = tmp_path / "home"
    wc = tmp_path / "wc"
    (home / ".codex").mkdir(parents=True)
    (wc / ".codex").mkdir(parents=True)
    env = {"HOME": str(home)}
    roots = _expected_roots(str(wc) + "/.git/worktrees/wc", str(wc) + "/.git", BRANCH)
    target = wc / ".codex" / "config.toml"
    target.write_text(_config_with(roots))
    assert esf.bypass_scan(codex, [str(wc)], env, {str(wc): roots}) == []
    # Absent roots is no value of the engine's: the key is a hit.
    [hit] = esf.bypass_scan(codex, [str(wc)], env)
    assert (hit.path, hit.key, hit.value) == (str(target), ROOTS_KEY, json.dumps(roots))
    assert esf.hit_text(codex.adapter, hit) == (
        "harness codex: %s sets %s = %s, a bypass_config_keys key that relaxes approval or "
        "sandboxing, so the run is refused (REQ-662 BR-16)" % (target, ROOTS_KEY,
                                                              json.dumps(roots)))
    more = roots + ["/elsewhere"]
    target.write_text(_config_with(more))
    [hit] = esf.bypass_scan(codex, [str(wc)], env, {str(wc): roots})
    assert (hit.key, hit.value) == (ROOTS_KEY, json.dumps(more))
    target.write_text(_config_with(roots))
    user = home / ".codex" / "config.toml"
    user.write_text("[sandbox_workspace_write]\nwritable_roots = %s\n" % json.dumps(roots))
    [hit] = esf.bypass_scan(codex, [str(wc)], env, {str(wc): roots})
    assert (hit.path, hit.key) == (str(user), ROOTS_KEY)


def test_a_root_added_between_launches_refuses_the_relaunch(tmp_path):
    """AC-5 on the engine: a fourteenth root written into the working copy's config while the
    run is blocked refuses the relaunch at the bypass scan, in the words of a bypass hit, and
    the answer is not spent."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.blocked()
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    config = os.path.join(run.wc, _codex(box.toolkit).adapter["paths"]["config"]["project"])
    text = eh.read_text(config)
    roots = run.doc["sandboxRoots"][run.wc]
    assert text == _config_with(roots)
    with open(config, "w", encoding="utf-8") as fh:
        fh.write(text.replace(json.dumps(roots), json.dumps(roots + ["/elsewhere"])))
    with pytest.raises(se.Refused) as exc:
        box.answer(orch, REQ, "go on")
    assert "sets %s = " % ROOTS_KEY in str(exc.value)
    assert "a bypass_config_keys key that relaxes approval or sandboxing" in str(exc.value)
    assert run.status == "blocked"


# ---- BR-6, AC-4: a rewritten pointer stops the engine --------------------------------------
@pytest.mark.parametrize("pointer", es.POINTER_FILES)
def test_a_rewritten_pointer_stops_the_engine(tmp_path, pointer):
    """A working copy made after the gitdir checksum was recorded is taken in at the next
    check, and so are working copies made and removed beside it (the benign path): neither is a
    violation. A rewritten `commondir` or `gitdir` in any working copy's administrative
    directory then makes the engine's next git call a gitdir checksum mismatch naming it."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    tb = _toolbox(box, tmp_path)
    wc = _worktree(box)
    assert tb.git(str(box.repo), ["status", "--short"]).returncode == 0
    other = _worktree(box, "other", branch="feat/REQ-902-other")
    assert tb.git(str(box.repo), ["status", "--short"]).returncode == 0
    _git(box.repo, "worktree", "remove", "--force", other)
    assert tb.git(str(box.repo), ["status", "--short"]).returncode == 0
    admin, _common = _dirs(wc)
    path = os.path.join(admin, pointer)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("\n")
    with pytest.raises(es.RuleBViolation, match="worktrees/wt/%s" % pointer):
        tb.git(str(box.repo), ["status", "--short"])


def test_a_pointer_the_session_rewrites_is_a_violation_at_its_exit(tmp_path):
    """AC-4 on the fake: the session appends to its own working copy's `commondir` once its
    work is done. The engine's next git call after the harness exits reads the checksum
    mismatch, which is recorded as the Rule B violation it is."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    admin = os.path.join(os.path.realpath(str(box.repo / ".git")), "worktrees", REQ)
    box.req(plant_late={os.path.join(admin, "commondir"): "\n"})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    hits = [v for v in se.violations_of(run) if "worktrees/%s/commondir" % REQ in v]
    assert hits and "common gitdir checksum mismatch" in hits[0], se.violations_of(run)
    assert run.status != "awaiting_approval"


# ---- BR-22: Claude renders as before -------------------------------------------------------
def _claude_fingerprint(toolkit=TOOLKIT):
    root = os.path.realpath(toolkit)
    out = {}
    claude = ea.load("claude", root)
    res = ev.read_result(claude, root)
    allow, deny = claude.tiers("feat/REQ-901-thing", (), write_roots=["/w/wc"],
                               read_roots=["/w/toolkit"], result=res)
    out["claude.tiers"] = [allow, deny]
    out["claude.rule_files"] = claude.rule_files("feat/REQ-901-thing", (), res) is None
    entries, findings = hr.exec_entries(claude.adapter, root, res)
    out["claude.entries"] = entries
    out["claude.findings"] = [f.format() for f in findings]
    out["claude.report"] = claude.exec_report(res).report
    out["claude.settings"] = claude.settings_document(allow, deny)
    codex = ea.load("codex", root)
    files = codex.rule_files("feat/REQ-901-thing", (), ev.read_result(codex, root))
    out["codex.forbidden"] = [ln for ln in files.rule_file.splitlines() if "forbidden" in ln]
    out["codex.policy"] = files.user_policy_file
    return json.dumps(out, indent=1, sort_keys=True).replace(root, "<ROOT>")


def test_claude_renders_as_before(tmp_path):
    """BR-22: Claude's exec render (its flag tiers, entries, findings, report and settings
    document) and Codex's deny tier and user policy file are byte for byte what they were at
    f2dbaa2, and Claude's census golden is a fresh census. Claude does not sandbox what no rule
    matches, so the run's exits change nothing in its render, no finding of it is `sandboxed`,
    and the commit pre-flight records nothing for it."""
    text = _claude_fingerprint()
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == BASE_FINGERPRINT, text
    claude = ea.load("claude", TOOLKIT)
    res = ev.read_result(claude, TOOLKIT)
    perms = ha.load_permissions(ha.permissions_path(TOOLKIT))
    plain = hr.render_permissions(claude.adapter, perms, "exec", res)
    with_exits = hr.render_permissions(claude.adapter, perms, "exec", res, se.FALLBACK_EXITS)
    assert [r.as_dict() for r in plain[0]] == [r.as_dict() for r in with_exits[0]]
    assert [f.format() for f in plain[1]] == [f.format() for f in with_exits[1]]
    assert not [f for f in plain[1] if f.verdict == hr.SANDBOXED]
    assert not ev.sandboxing(claude.adapter) and "exits" not in claude.block
    with open(os.path.join(TOOLKIT, fc.golden_path("claude")), encoding="utf-8") as fh:
        assert fh.read() == fc.dumps(fc.golden_doc(fc.census(TOOLKIT, claude)))
    box = eh.adapter_sandbox(tmp_path, "claude")
    tb = _toolbox(box, tmp_path)
    assert box.orch()._sandbox_commit(claude, tb, [(str(box.repo), None)], BRANCH) == (None, {})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval"
    assert "sandboxCommit" not in run.exec and "sandboxRoots" not in run.doc
    assert "stay exits for this run" not in box.out.getvalue()
