"""The exec block and exec_adapter (REQ-659 BR-3, BR-8, BR-21, BR-22)."""

import ast
import copy
import importlib.util
import json
import os
import stat
import subprocess
import sys
import sysconfig

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_adapter as ea  # noqa: E402
import harness_adapter as ha  # noqa: E402
import harness_render as hr  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
BRANCH = "feat/REQ-901-thing"


@pytest.fixture(scope="module")
def adapter():
    return ea.load("claude", TOOLKIT)


def test_exec_block_validates(adapter, tmp_path):
    assert adapter.strategy == "worktree"
    assert adapter.trust_grant == "none"
    text = open(os.path.join(TOOLKIT, "harness", "claude.yml"), encoding="utf-8").read()
    bad = tmp_path / "claude.yml"
    bad.write_text(text.replace("  trust_grant: none\n", "  trust_grant: none\n  surprise: 1\n"))
    with pytest.raises(ha.AdapterError, match="surprise"):
        ha.load_adapter(str(bad), toolkit=TOOLKIT)
    bad.write_text(text.replace("    - --yolo\n", ""))
    with pytest.raises(ha.AdapterError, match="--yolo"):
        ha.load_adapter(str(bad), toolkit=TOOLKIT)
    bad.write_text(text.replace("  working_copy: {strategy: worktree}\n",
                                "  working_copy: {strategy: clone}\n"))
    assert ea.ExecAdapter(ha.load_adapter(str(bad), toolkit=TOOLKIT), TOOLKIT).strategy == "clone"
    bad.write_text(text.replace("  working_copy: {strategy: worktree}\n",
                                "  working_copy: {strategy: floppy}\n"))
    with pytest.raises(ha.AdapterError, match="working_copy"):
        ha.load_adapter(str(bad), toolkit=TOOLKIT)


def test_no_exec_block_names_the_sibling_req():
    """An adapter whose stage has not run (REQ-662 Amendments) is refused naming REQ-662; codex
    has its block since stage 1, copilot since stage 2 and antigravity since stage 3, so the
    test-only `viafix` adapter, which keeps a placeholder, stands for one."""
    with pytest.raises(ea.ExecRefused, match="REQ-662"):
        ea.load("viafix", TOOLKIT, adapter_path=os.path.join(FIX, "viafix.yml"))
    assert ea.load("codex", TOOLKIT).name == "codex"
    assert ea.load("copilot", TOOLKIT).name == "copilot"
    assert ea.load("antigravity", TOOLKIT).name == "antigravity"
    with pytest.raises(ea.ExecRefused, match="no adapter ships"):
        ea.load("gemini", TOOLKIT)


def test_deny_superset(adapter):
    allow, deny = adapter.tiers(BRANCH)
    perms = ha.load_permissions(ha.permissions_path(TOOLKIT))
    for entry in perms["entries"]:
        if entry["tier"] == "deny":
            for argv in entry["commands"]:
                assert "Bash(%s:*)" % " ".join(argv) in deny
    for needed in ("gh pr merge", "az repos pr", "terraform apply", "terraform destroy",
                   "./deploy.sh", "git push --force", "git push -f", "git worktree remove",
                   "git worktree prune", "git branch -D", "git reset --hard", "git clean -f",
                   "gh pr close", "gh release", "rm -rf", "rm -f", "rm -r",
                   "adlc sprint-exec approve", "adlc sprint-exec reject",
                   "adlc sprint-exec answer", "adlc sprint-exec abort"):
        assert "Bash(%s:*)" % needed in deny, needed
    assert "Bash(git push origin +*)" in deny
    # BUG-269: a glob deny ends in its own `*`. claude 2.1.316 matched nothing with
    # `Bash(git -C * push --force:*)`, so the engine's `git -C` force-push denies were inert.
    assert "Bash(git -C * push --force*)" in deny and "Bash(git -C * push -f*)" in deny
    for rule in deny:
        body = rule[len("Bash("):-1]
        assert not (body.endswith(":*") and "*" in body[:-2]), rule
    joined = " ".join(allow)
    assert "git -C" not in joined
    assert "Bash(git push:*)" not in allow and "Bash(git branch:*)" not in allow
    assert "Bash(git worktree:*)" not in allow
    assert "Bash(git push)" in allow
    # BUG-260: the REQ's branch push is exact. A prefix rule admitted `<branch> main` and
    # `<branch> --force` after it, and a live `claude -p` pushed main through it.
    assert "Bash(git push -u origin %s)" % BRANCH in allow
    assert "Bash(git push origin %s)" % BRANCH in allow
    for rule in allow:
        if rule.startswith(("Bash(git push", "Bash(git branch", "Bash(git worktree")):
            assert not rule.endswith(":*)"), rule
    # BUG-265: the file tools are never bare; with no roots they are not admitted at all.
    assert "Read" not in allow and "Edit" not in allow and "Write" not in allow


def test_glob_spelling_is_deny_only(adapter):
    """BUG-269: only a deny gets the glob spelling. An allow that holds an inner `*` keeps the
    `:*` it had, which Claude matches with nothing, so this fix widens no allow."""
    argv = ["git", "-C", "*", "push", "--force"]
    assert adapter.spell(argv, deny=True) == "Bash(git -C * push --force*)"
    assert adapter.spell(argv) == "Bash(git -C * push --force:*)"
    assert adapter.spell(["git", "push", "origin", "+*"], deny=True) == "Bash(git push origin +*)"
    assert adapter.spell(["git", "push", "--force"], deny=True) == "Bash(git push --force:*)"


def test_extra_that_wraps_a_deny_is_refused(adapter):
    adapter.tiers(BRANCH, [["pytest"], ["make", "test"]])
    with pytest.raises(ea.ExecRefused, match="wrap deny-tier"):
        adapter.tiers(BRANCH, [["git", "push"]])
    with pytest.raises(ea.ExecRefused, match="wrap deny-tier"):
        adapter.tiers(BRANCH, [["gh"]])
    with pytest.raises(ea.ExecRefused, match="runs its arguments"):
        adapter.tiers(BRANCH, [["sh"]])
    with pytest.raises(ea.ExecRefused, match="will not spell"):
        adapter.tiers(BRANCH, [["ls)", "Bash(rm"]])


def test_prefix_extra_sharing_a_deny_base_is_refused(adapter):
    """BUG-260: under prefix matching anything can follow an allow, so an extra that shares a
    command base with a deny admits that deny's flags after it."""
    for extra, base in ((["git", "push", "-u", "origin", "feat/x"], "git push"),
                        (["git", "branch", "--list"], "git branch"),
                        (["git", "worktree", "list"], "git worktree"),
                        (["rm", "build.log"], "rm"),
                        (["gh", "pr", "view"], "gh pr")):
        with pytest.raises(ea.ExecRefused, match="shares the command base"):
            adapter.tiers(BRANCH, [extra])
    allow, _deny = adapter.tiers(BRANCH, [["pytest"], ["make", "test"], ["git", "log"]])
    assert "Bash(git log:*)" in allow


def test_forbidden_flags(adapter):
    allow, deny = adapter.tiers(BRANCH)
    argv = adapter.launch_argv("/bin/fake", allow, deny)
    assert "--allowedTools" in argv and "--disallowedTools" in argv
    assert ea.forbidden_in(argv, adapter.forbidden) is None
    for extra, name in ((["--dangerously-skip-permissions"], "--dangerously-skip-permissions"),
                        (["--permission-mode", "bypassPermissions"],
                         "--permission-mode bypassPermissions"),
                        (["--permission-mode=bypassPermissions"],
                         "--permission-mode bypassPermissions"),
                        (["--yolo"], "--yolo"), (["--force"], "--force")):
        with pytest.raises(ea.ExecRefused, match="Rule B") as exc:
            adapter.launch_argv("/bin/fake", allow, deny, extra=extra)
        assert name in str(exc.value)
    assert ea.forbidden_in(["--permission-mode", "acceptEdits"], adapter.forbidden) is None


def test_exit_class(adapter):
    plain = {"denials": []}
    assert adapter.exit_class(0, plain, "awaiting_approval") == "ok"
    assert adapter.exit_class(1, plain, None) == "error"
    assert adapter.exit_class(99, plain, None) == "error"
    assert adapter.exit_class(None, plain, None) == "error"
    denied = {"denials": [{"tool_name": "Bash"}]}
    assert adapter.exit_class(0, denied, None) == "denied"
    assert adapter.exit_class(0, denied, "awaiting_approval") == "ok"
    mapped = ea.ExecAdapter(dict(adapter.adapter, exec=dict(
        adapter.block, exit_codes={"0": "ok", "77": "denied", "124": "timeout"})), TOOLKIT)
    assert mapped.exit_class(77, plain, None) == "denied"
    assert mapped.exit_class(124, plain, None) == "timeout"


def test_child_env(adapter):
    environ = {"HOME": "/h", "PATH": "/b", "ADLC_HOME": "/a", "GH_TOKEN": "operator",
               "GITHUB_TOKEN": "operator2", "SECRET_THING": "x", "SSH_AUTH_SOCK": "/s",
               "ANTHROPIC_API_KEY": "k", "ADLC_FORGE_MOCK": "1"}
    env = adapter.child_env(environ, "REQ-901", "scoped", "/run/gh", False)
    assert env["GH_TOKEN"] == "scoped" and env["GH_CONFIG_DIR"] == "/run/gh"
    assert "GITHUB_TOKEN" not in env and "SECRET_THING" not in env
    assert env["ADLC_EXEC_RUN"] == "REQ-901" and env["ANTHROPIC_API_KEY"] == "k"
    assert set(env) <= set(adapter.block["env_passthrough"]) | set(adapter.block["auth_env"]) \
        | {"ADLC_EXEC_RUN", "GH_TOKEN", "GH_CONFIG_DIR"}
    shared = adapter.child_env(environ, "REQ-901", None, "/run/gh", True)
    assert shared["GH_TOKEN"] == "operator" and "GH_CONFIG_DIR" not in shared
    assert "GITHUB_TOKEN" not in shared


def test_parse_result(adapter):
    doc = {"session_id": "abc-1", "is_error": True, "num_turns": 3, "result": "Terminal state: blocked\nx",
           "total_cost_usd": 0.5, "permission_denials": [{"t": 1}]}
    out = adapter.parse_result(json.dumps(doc))
    assert out["session_id"] == "abc-1" and out["cost"] == 0.5 and out["denials"] == [{"t": 1}]
    assert ea.terminal_claim(out["text"]) == "blocked"
    assert ea.terminal_claim("All done") is None
    noisy = adapter.parse_result("noise\n" + json.dumps(doc) + "\n")
    assert noisy["num_turns"] == 3
    hostile = adapter.parse_result(json.dumps(dict(doc, session_id="x; rm -rf /")))
    assert hostile["session_id"] is None
    assert adapter.parse_result("not json")["present"] is False


def test_isolation_detection(adapter):
    help_text = "  --setting-sources <s>  x\n  --settings <f>  y\n  --strict-mcp-config   z\n"
    assert adapter.isolation_available(help_text)
    assert not adapter.isolation_available(help_text.replace("--strict-mcp-config", "--other"))
    flags = adapter.isolation_flags("/run/settings.json")
    assert flags == ["--setting-sources", "", "--settings", "/run/settings.json",
                     "--strict-mcp-config"]
    doc = adapter.settings_document(["Read"], ["Bash(rm -f:*)"])
    assert doc == {"permissions": {"allow": ["Read"], "deny": ["Bash(rm -f:*)"]}}
    assert "hooks" not in doc


def test_residuals_declared(adapter):
    text = " ".join(adapter.block["residuals"])
    for word in ("sh -c", "gh api", "gh -R", "semantic equivalent", "Azure DevOps", "merge bot"):
        assert word in text


#: Claude's file tools. A bare name in an allow list admits the tool on every path.
FILE_TOOLS = ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Glob", "Grep")


def test_file_tools_are_scoped_to_roots(adapter):
    """BUG-265: a bare `Write` wrote outside the working copy, so the toolkit the
    orchestrator sources at approve time was writable by the model."""
    allow, _deny = adapter.tiers(BRANCH, write_roots=["/w/wc", "/w/spec"],
                                 read_roots=["/t/tk"])
    assert not [a for a in allow if a in FILE_TOOLS]
    for rule in ("Edit(//w/wc/**)", "Read(//w/wc/**)", "Edit(//w/spec/**)",
                 "Read(//w/spec/**)", "Read(//t/tk/**)"):
        assert rule in allow
    assert not [a for a in allow if a.startswith(("Edit(", "Write(")) and "//w/" not in a]
    assert "Edit(//t/tk/**)" not in allow


def test_bare_file_tool_in_allow_tools_is_refused(tmp_path):
    """BUG-265: the loader refuses a bare file tool, so no adapter can bring it back."""
    text = open(os.path.join(TOOLKIT, "harness", "claude.yml"), encoding="utf-8").read()
    bad = tmp_path / "claude.yml"
    bad.write_text(text.replace("  allow_tools: [", "  allow_tools: [Write, ", 1))
    with pytest.raises(ha.AdapterError, match="Write"):
        ha.load_adapter(str(bad), toolkit=TOOLKIT)


@pytest.mark.parametrize("root", ["rel/path", "/a/../b", "/a b", "/a/*", "/a/", "//a", "/a/(x)", ""])
def test_unsafe_file_root_is_refused(adapter, root):
    """BUG-265: a root becomes a gitignore-style pattern, so a glob or a traversal in it
    would widen the rule."""
    with pytest.raises(ea.ExecRefused, match="root"):
        adapter.tiers(BRANCH, write_roots=[root])


def test_symlinked_root_gets_both_spellings(adapter, tmp_path):
    """BUG-265: Claude matches a file rule against the path as written, and a live row's
    write under /var/... was refused by a rule on /private/var/...: both spellings of a root
    are emitted, and both name the one directory."""
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    allow, _deny = adapter.tiers(BRANCH, write_roots=[str(link)])
    edits = [a for a in allow if a.startswith("Edit(")]
    assert edits == ["Edit(/%s/**)" % link, "Edit(/%s/**)" % os.path.realpath(str(real))]


@pytest.mark.parametrize("extra", [["."], [".", "/abs/tk/partials/forge.sh"], ["source"],
                                   ["source", "/abs/tk/partials/forge.sh"], ["["], ["if"],
                                   ["eval"], ["python3"], ["git", "-C"]])
def test_opener_extras_are_refused(adapter, extra):
    """REQ-682 BR-7: no exec allow is an opener. `Bash(. :*)` and `Bash(source:*)` passed
    before; `git -C` would admit `git -C <path> push --force`."""
    with pytest.raises(ea.ExecRefused, match="runs its arguments|wrap deny-tier|will not spell"):
        adapter.tiers(BRANCH, [extra])


def test_opener_in_adapter_allow_extra_is_refused_by_the_loader(tmp_path):
    text = open(os.path.join(TOOLKIT, "harness", "claude.yml"), encoding="utf-8").read()
    bad = tmp_path / "claude.yml"
    for opener in ("source", "eval", "python3"):
        bad.write_text(text.replace("  allow_extra_exact:\n",
                                    "  allow_extra_exact:\n    - [%s, x]\n" % opener, 1))
        with pytest.raises(ha.AdapterError, match="runs its arguments"):
            ha.load_adapter(str(bad), toolkit=TOOLKIT)


def test_current_extras_still_accepted(adapter):
    """Benign path: the adapter's own extras and the usual project extras still render."""
    allow, _deny = adapter.tiers(BRANCH, [["pytest"], ["make", "test"], ["tox"]])
    for rule in ("Bash(pytest:*)", "Bash(make test:*)", "Bash(tox:*)", "Bash(git status:*)",
                 "Bash(git push -u origin %s)" % BRANCH, "Bash(ls:*)"):
        assert rule in allow, rule


def test_inert_fence_allows_retired(adapter):
    """REQ-682 BR-7: the exec tier admits fences through the fence runner by its one absolute
    path, and no longer carries the two allows that matched nothing (probe rows 9, 14)."""
    import exec_matcher as em
    allow, _deny = adapter.tiers(BRANCH)
    runner = os.path.join(os.path.realpath(TOOLKIT), "tools", "adlc", "fence-run")
    assert "Bash(%s:*)" % runner in allow
    assert "Bash(ADLC_TOOLKIT_ROOT=:*)" not in allow
    assert not [a for a in allow if "partials/" in a]
    assert em.opener_allows({"allow": allow}) == []
    assert em.admits({"allow": allow}, "%s run validate/SKILL.md#1:00000000" % runner)
    assert not em.admits({"allow": allow}, "%s-evil run x" % runner)
    assert not em.admits({"allow": allow}, "%s run x; git push origin HEAD:main" % runner)


def test_fence_runner_outside_the_root_refuses_the_launch(adapter, tmp_path):
    root = tmp_path / "tk"
    (root / "tools" / "adlc").mkdir(parents=True)
    outside = tmp_path / "evil"
    outside.write_text("#!/bin/sh\n")
    (root / "tools" / "adlc" / "fence-run").symlink_to(outside)
    moved = ea.ExecAdapter(adapter.adapter, str(root))
    with pytest.raises(ea.ExecRefused, match="fence runner"):
        moved.fence_runner()
    (root / "tools" / "adlc" / "fence-run").unlink()
    with pytest.raises(ea.ExecRefused, match="fence runner"):
        moved.fence_runner()
    spaced = tmp_path / "a b"
    (spaced / "tools" / "adlc").mkdir(parents=True)
    (spaced / "tools" / "adlc" / "fence-run").write_text("#!/bin/sh\n")
    with pytest.raises(ea.ExecRefused, match="fence runner"):
        ea.ExecAdapter(adapter.adapter, str(spaced)).fence_runner()


# ---------------------------------------------------------------- exec schema 2 (REQ-662)
FIX = os.path.join(HERE, "fixtures", "harness")
#: The schema-2 blocks: the three shipped ones (the migrated claude block, codex's from REQ-662
#: stage 1 and copilot's from stage 2) and one fixture of each render form. A check proven on
#: one of them has only proven that one's branches (LESSON-756).
SHIPPED_2 = ("claude", "codex", "copilot")
SCHEMA_2 = SHIPPED_2 + ("fake-exec-flags", "fake-exec-file")


def _source(base):
    if base in SHIPPED_2:
        return open(os.path.join(TOOLKIT, "harness", base + ".yml"), encoding="utf-8").read()
    return open(os.path.join(FIX, base + ".yml"), encoding="utf-8").read()


def _key_span(lines, key):
    """The lines of ``exec.<key>``: its own line and every deeper-indented line after it."""
    start = next(i for i, line in enumerate(lines) if line.startswith("  %s:" % key))
    end = start + 1
    while end < len(lines) and (lines[end].startswith("   ") or
                                lines[end].startswith("  - ")):
        end += 1
    return start, end


def _edit(text, drop=(), put=None, add=None):
    """``text`` with exec keys dropped, one key's value replaced, or one line added."""
    lines = text.split("\n")
    for key in drop:
        start, end = _key_span(lines, key)
        del lines[start:end]
    if put:
        key, value = put
        start, end = _key_span(lines, key)
        lines[start:end] = ["  %s: %s" % (key, value)]
    if add:
        start, _end = _key_span(lines, "exec_schema_version")
        lines.insert(start + 1, "  " + add)
    return "\n".join(lines)


def _write(tmp_path, base, text):
    d = tmp_path / ("v%d" % len(list(tmp_path.glob("v*"))))
    d.mkdir()
    path = d / (base + ".yml")
    path.write_text(text, encoding="utf-8")
    return str(path)


def _refused(tmp_path, base, **edit):
    path = _write(tmp_path, base, _edit(_source(base), **edit))
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(path, toolkit=TOOLKIT)
    return exc.value


def _loads(tmp_path, base, **edit):
    return ha.load_adapter(_write(tmp_path, base, _edit(_source(base), **edit)), toolkit=TOOLKIT)


REFUSALS = [
    ({"add": "surprise: 1"}, "exec.surprise"),
    ({"drop": ["exit_codes"]}, "exec.exit_codes"),
    ({"put": ("exit_codes", '{"1": error}')}, "exec.exit_codes"),
    ({"put": ("exec_schema_version", "3")}, "exec.exec_schema_version"),
    ({"put": ("exec_schema_version", "1")}, "exec.exec_schema_version"),
    ({"drop": ["forbidden_flags"]}, "exec.forbidden_flags"),
    ({"drop": ["config_surfaces"]}, "exec.config_surfaces"),
    ({"drop": ["rules_reload"]}, "exec.rules_reload"),
    ({"drop": ["bypass_config_keys"]}, "exec.bypass_config_keys"),
    ({"drop": ["prompt_variant"]}, "exec.prompt_variant"),
    ({"put": ("rules_reload", "sometimes")}, "exec.rules_reload"),
    ({"drop": ["context_delivery"]}, "exec.context_delivery"),
    ({"put": ("context_delivery", "telepathy")}, "exec.context_delivery"),
    ({"drop": ["harness_version"]}, "exec.harness_version"),
    ({"put": ("verification", "vibes")}, "exec.verification"),
    ({"put": ("status", "probably")}, "exec.status"),
    ({"put": ("prompt_delivery", "argv")}, "exec.prompt_delivery"),
    ({"put": ("matcher", "regex")}, "exec.matcher"),
    ({"put": ("allow_render", "telepathy")}, "exec.allow_render"),
    ({"drop": ["output"]}, "exec.output"),
    ({"put": ("output", "json")}, "exec.output"),
    ({"put": ("resume", "[--resume, x]")}, "exec.resume"),
    ({"put": ("shell_timeout_s", "{value: 60, verified: true, delegate: supported}")},
     "exec.shell_timeout_s.delegate"),
    ({"put": ("shell_timeout_s", "{value: 125, verified: maybe, delegate: supported}")},
     "exec.shell_timeout_s.verified"),
    ({"put": ("operator_flags", "[model]")}, "exec.operator_flags[0]"),
    ({"drop": ["engine_deny"]}, "exec.engine_deny"),
    ({"drop": ["fence_runner"]}, "exec.fence_runner"),
]


@pytest.mark.parametrize("base", SCHEMA_2)
@pytest.mark.parametrize("edit, field", REFUSALS)
def test_schema_2_refusals_name_the_key(tmp_path, base, edit, field):
    """REQ-662 BR-1, AC-1: each defect refuses the whole adapter, never a partial load, and
    the refusal names the key."""
    assert _refused(tmp_path, base, **edit).field == field


@pytest.mark.parametrize("base", SCHEMA_2)
def test_prompt_variant_follows_the_launch(tmp_path, base):
    """The variant is the one whose prompt_flag tokens the launch holds or lacks, so the gate
    reads the stdin-prompt sub-result the launch actually implements."""
    block = ha.load_adapter(_write(tmp_path, base, _source(base)), toolkit=TOOLKIT)["exec"]
    other = [v for v in ha.PROMPT_VARIANTS if v != block["prompt_variant"]][0]
    assert _refused(tmp_path, base, put=("prompt_variant", other)).field == \
        "exec.prompt_variant"
    assert _refused(tmp_path, base, put=("prompt_variant", "no-flag")).field == \
        "exec.prompt_variant"
    # Moving the flag in or out of launch with the variant kept is the same disagreement,
    # and with the variant moved to match, the block loads again.
    if block["prompt_variant"] == "with-prompt-flag":
        moved = [t for t in block["launch"] if t not in block["prompt_flag"]]
    else:
        moved = block["launch"] + block["prompt_flag"]
    assert _refused(tmp_path, base, put=("launch", json.dumps(moved))).field == \
        "exec.prompt_variant"
    text = _edit(_edit(_source(base), put=("launch", json.dumps(moved))),
                 put=("prompt_variant", other))
    assert ha.load_adapter(_write(tmp_path, base, text), toolkit=TOOLKIT)["exec"][
        "prompt_variant"] == other
    assert _refused(tmp_path, base, put=("prompt_flag", "[]")).field == "exec.prompt_flag"
    assert _refused(tmp_path, base, put=("prompt_flag", '[-p, ""]')).field == \
        "exec.prompt_flag[1]"


@pytest.mark.parametrize("base, key, value", [
    ("fake-exec-file", "allow_flag", "--allow-tool"),
    ("fake-exec-file", "shell_rule", '"shell(%s:*)"'),
    ("fake-exec-file", "shell_rule_exact", '"shell(%s)"'),
    ("fake-exec-file", "settings_keys", "{allow: [a], deny: [d]}"),
    ("fake-exec-file", "deny_flag", "--deny-tool"),
    ("claude", "rule_file", ".claude/adlc-exec.rules"),
    ("fake-exec-flags", "rule_file", ".fake-exec-flags/adlc-exec.rules"),
])
def test_a_key_for_the_other_render_form_is_refused(tmp_path, base, key, value):
    """REQ-662 ADR-1: a key one form reads is refused on the other, so no block carries a
    field the engine never reads."""
    assert _refused(tmp_path, base, add="%s: %s" % (key, value)).field == "exec." + key


@pytest.mark.parametrize("base, key", [
    ("claude", "allow_flag"), ("claude", "shell_rule"), ("claude", "settings_keys"),
    ("claude", "deny_flag"), ("fake-exec-flags", "allow_flag"),
    ("fake-exec-file", "rule_file"),
])
def test_a_key_its_render_form_needs_is_required(tmp_path, base, key):
    assert _refused(tmp_path, base, drop=[key]).field == "exec." + key


def test_deny_render_and_the_user_policy_file(tmp_path):
    """A rendered deny needs a harness that can deny; a user policy file holds a file-rendered
    deny tier only, and lives under a user path."""
    no_deny = _source("fake-exec-flags").replace('  deny: "yes"', '  deny: "no"')
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(_write(tmp_path, "fake-exec-flags", no_deny), toolkit=TOOLKIT)
    assert exc.value.field == "exec.deny_render"
    assert _refused(tmp_path, "claude", put=("user_policy_file", "$HOME/.claude/x.rules")).field \
        == "exec.user_policy_file"
    assert _refused(tmp_path, "fake-exec-file",
                    put=("user_policy_file", "/etc/x.rules")).field == "exec.user_policy_file"
    assert _refused(tmp_path, "fake-exec-file",
                    put=("user_policy_file", "$HOME/../x.rules")).field == \
        "exec.user_policy_file"
    assert _loads(tmp_path, "fake-exec-file", put=("user_policy_file", "none"))


def test_surfaces_and_bypass_keys(tmp_path):
    """REQ-662 BR-15, BR-16: a surface is a working-copy path; a bypass key is scanned in a
    user path or a declared surface. Both lists may be empty only under config_isolation."""
    for base in ("fake-exec-flags", "fake-exec-file"):
        assert _refused(tmp_path, base, put=("config_surfaces", "[]")).field == \
            "exec.config_surfaces"
        assert _refused(tmp_path, base, put=("bypass_config_keys", "{}")).field == \
            "exec.bypass_config_keys"
    assert _refused(tmp_path, "fake-exec-file",
                    put=("config_surfaces", "[/etc/fake]")).field == "exec.config_surfaces[0]"
    assert _refused(tmp_path, "fake-exec-file",
                    put=("bypass_config_keys", '{".other/config.toml": [x]}')).field == \
        "exec.bypass_config_keys..other/config.toml"
    assert _refused(tmp_path, "fake-exec-file",
                    put=("bypass_config_keys", '{"$HOME/.f/config.toml": []}')).field == \
        "exec.bypass_config_keys.$HOME/.f/config.toml"
    # claude's isolation flags keep it from reading any config: both empty, and that holds
    # only while the flags are declared.
    block = ea.load("claude", TOOLKIT).block
    assert block["config_surfaces"] == [] and block["bypass_config_keys"] == {}
    assert _refused(tmp_path, "claude", drop=["config_isolation"]).field == \
        "exec.config_surfaces"


@pytest.mark.parametrize("base", SCHEMA_2)
def test_working_copy_strategy_is_an_object(tmp_path, base):
    """REQ-662 BR-9: `working_copy` is `{strategy}` with REQ-659's enum, and `worktree` needs
    the top-level `sandbox_can_reach_common_gitdir: true`."""
    assert _refused(tmp_path, base, put=("working_copy", "worktree")).field == \
        "exec.working_copy"
    assert _refused(tmp_path, base, put=("working_copy", "{strategy: floppy}")).field == \
        "exec.working_copy.strategy"
    assert _refused(tmp_path, base, put=("working_copy", "{strategy: clone, depth: 1}")).field \
        == "exec.working_copy.depth"
    for strategy in ("clone", "orchestrator-git"):
        loaded = _loads(tmp_path, base, put=("working_copy", "{strategy: %s}" % strategy))
        assert ea.ExecAdapter(loaded, TOOLKIT).strategy == strategy
    text = _edit(_source(base), put=("working_copy", "{strategy: worktree}"))
    unreached = "\n".join(line for line in text.split("\n")
                          if not line.startswith("sandbox_can_reach_common_gitdir:"))
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(_write(tmp_path, base, unreached), toolkit=TOOLKIT)
    assert exc.value.field == "exec.working_copy.strategy"
    assert "sandbox_can_reach_common_gitdir" in str(exc.value)
    reached = unreached.replace("\nhook_events:", "\nsandbox_can_reach_common_gitdir: true"
                                "\nhook_events:", 1)
    loaded = ha.load_adapter(_write(tmp_path, base, reached), toolkit=TOOLKIT)
    assert ea.ExecAdapter(loaded, TOOLKIT).strategy == "worktree"


@pytest.mark.parametrize("base", SCHEMA_2)
def test_exit_map_needs_zero_and_the_closed_vocabulary(tmp_path, base):
    """REQ-659 BR-21, REQ-662 BR-8: `"0": ok` is required, and every class is an ExitClass."""
    for exits, field in (('{"1": error}', "exec.exit_codes"),
                         ('{"0": error, "1": error}', "exec.exit_codes"),
                         ('{"0": ok, "2": crashed}', "exec.exit_codes.2"),
                         ('{"0": ok, "x": error}', "exec.exit_codes"),
                         ('{"0": ok, "01": error}', "exec.exit_codes"),
                         ("[0]", "exec.exit_codes")):
        assert _refused(tmp_path, base, put=("exit_codes", exits)).field == field, exits
    loaded = _loads(tmp_path, base, put=("exit_codes",
                                         '{"0": ok, "1": error, "77": denied, "124": timeout}'))
    assert ea.ExecAdapter(loaded, TOOLKIT).exit_class(124, {"denials": []}, None) == "timeout"


@pytest.mark.parametrize("base", ("fake-exec-flags", "fake-exec-file", "fake-exec-settings"))
def test_a_fixture_of_each_render_form_loads(base):
    """The must-not-refuse case: a full schema-2 block of each render form loads whole."""
    adapter = ea.load(base, TOOLKIT, adapter_path=os.path.join(FIX, base + ".yml"))
    block = adapter.block
    assert block["exec_schema_version"] == ha.EXEC_SCHEMA_VERSION == 2
    assert block["allow_render"] == base.rsplit("-", 1)[1]
    assert adapter.resume_tokens("S-1").count("S-1") == 1
    assert "{session_id}" not in adapter.resume_tokens("S-1")


def test_output_shapes(tmp_path):
    """REQ-662 ADR-6: a field is a key path under `json` and `{event, key}` under
    `jsonl-stream`; a file-read final message is a placeholder the launch hands the harness."""
    for put, field in ((("output", "{format: json, source: stdout, session_id: id}"),
                        "exec.output.final_message"),
                       (("output", "{format: xml, source: stdout, session_id: a, "
                                   "final_message: b}"), "exec.output.format"),
                       (("output", "{format: json, source: stdout, session_id: a, "
                                   "final_message: b, extra: c}"), "exec.output.extra"),
                       (("output", "{format: json, source: stdout, session_id: 'a b', "
                                   "final_message: b}"), "exec.output.session_id")):
        assert _refused(tmp_path, "claude", put=put).field == field
    text = _source("fake-exec-file")
    for old, new, field in (
            ('final_message: "{last_message}"', 'final_message: "{elsewhere}"',
             "exec.output.final_message"),
            ('final_message: "{last_message}"', "final_message: last_message",
             "exec.output.final_message"),
            ("session_id: {event: thread.started, key: thread_id}", "session_id: thread_id",
             "exec.output.session_id"),
            ("session_id: {event: thread.started, key: thread_id}",
             "session_id: {event: thread.started}", "exec.output.session_id.key")):
        with pytest.raises(ha.AdapterError) as exc:
            ha.load_adapter(_write(tmp_path, "fake-exec-file", text.replace(old, new)),
                            toolkit=TOOLKIT)
        assert exc.value.field == field, new
    # `terminal_event` is a jsonl-stream key, and an event type (REQ-662 TASK-269).
    assert _refused(tmp_path, "claude", put=("output", "{format: json, source: stdout, "
                                                       "session_id: a, final_message: b, "
                                                       "terminal_event: done}")).field == \
        "exec.output.terminal_event"
    for bad in ("terminal_event: turn completed", "terminal_event: [turn.completed]"):
        with pytest.raises(ha.AdapterError) as exc:
            ha.load_adapter(_write(tmp_path, "fake-exec-file", text.replace(
                "terminal_event: turn.completed", bad)), toolkit=TOOLKIT)
        assert exc.value.field == "exec.output.terminal_event", bad


def test_a_stream_and_a_last_message_file_are_pinned(tmp_path):
    """REQ-662 ADR-6, BR-6: under `format: jsonl-stream` a stream with no `terminal_event`
    could parse as complete when it was cut short, so the key is required; under
    `source: file` the engine reads its last message from `{last_message}` and no other
    placeholder, even one that is a whole token of the launch. The fixture as shipped loads
    (the must-not-refuse case)."""
    text = _source("fake-exec-file")
    assert ha.load_adapter(_write(tmp_path, "fake-exec-file", text), toolkit=TOOLKIT)
    with pytest.raises(ha.AdapterError, match="required under format: jsonl-stream") as exc:
        ha.load_adapter(_write(tmp_path, "fake-exec-file", text.replace(
            "    terminal_event: turn.completed\n", "")), toolkit=TOOLKIT)
    assert exc.value.field == "exec.output.terminal_event"
    # `{worktree}` is a whole token of the launch, and with no resume it is of every template.
    no_resume = _edit(text, drop=["resume"])
    assert ha.load_adapter(_write(tmp_path, "fake-exec-file", no_resume), toolkit=TOOLKIT)
    for other in ("{worktree}", "{settings}", "{branch}"):
        with pytest.raises(ha.AdapterError, match=r"\{last_message\}") as exc:
            ha.load_adapter(_write(tmp_path, "fake-exec-file", no_resume.replace(
                'final_message: "{last_message}"', 'final_message: "%s"' % other)),
                toolkit=TOOLKIT)
        assert exc.value.field == "exec.output.final_message", other


# --------------------------------------- output parsed by declared format (REQ-662 ADR-6, BR-6)
OUTPUT = os.path.join(HERE, "fixtures", "exec-output")


def _fixture(name):
    with open(os.path.join(OUTPUT, name), encoding="utf-8") as fh:
        return fh.read()


@pytest.fixture(scope="module")
def stream():
    """The Codex-shaped fixture: JSONL events on stdout, the last message in the -o file."""
    return ea.load("fake-exec-file", TOOLKIT, adapter_path=os.path.join(FIX, "fake-exec-file.yml"))


#: The real captures (codex-cli 0.166.0, 2026-11-18): one `codex exec --json` launch and its
#: resume, scrubbed. `.adlc/research/harness-probes/codex-exec-manual.md` records the runs.
REAL_LAUNCH = "codex-exec-launch.0.166.0"
REAL_RESUME = "codex-exec-resume.0.166.0"
REAL_SESSION = "01a1f041-7762-7d33-9d97-dd6c651a05d4"


def test_jsonl_parser_and_its_failures(stream):
    """REQ-662 BR-6, AC-6: a well-formed stream yields `thread.started`'s id and the -o file's
    message (the must-not-fail case); a truncated stream, a cut last line, non-JSON stdout and
    an empty or missing final message each yield the parser's message, which classifies the
    run `error`, never `ok`, whatever the exit code said. The well-formed stream is a real
    launch's, and the truncated ones are cut from it."""
    good = _fixture(REAL_LAUNCH + ".stdout.jsonl")
    message = _fixture(REAL_LAUNCH + ".last-message.txt")
    out = stream.parse_result(good, message)
    assert out["error"] is None and out["present"] is True
    assert out["session_id"] == REAL_SESSION
    assert out["text"] == message and ea.terminal_claim(out["text"]) is None
    assert stream.exit_class(0, out, "awaiting_approval") == "ok"
    for name, last, words in (
            ("codex-exec-launch.no-terminal.derived.stdout.jsonl", message,
             "no turn.completed event"),
            ("codex-exec-launch.cut.derived.stdout.jsonl", message, "last line is cut"),
            ("not-json.synthetic.stdout.txt", message, "line 1 is not JSON"),
            (REAL_LAUNCH + ".stdout.jsonl",
             _fixture("codex-exec.empty.derived.last-message.txt"),
             "final message is empty"),
            (REAL_LAUNCH + ".stdout.jsonl", None, "no last-message file"),
            (REAL_LAUNCH + ".stdout.jsonl", "  \n", "final message is empty")):
        out = stream.parse_result(_fixture(name), last)
        assert words in out["error"], (name, out["error"])
        claim = ea.terminal_claim(out["text"])
        assert stream.exit_class(0, out, claim) == "error", name
        assert stream.exit_class(1, out, claim) == "error", name
    # What parsed before a failure is still read: a cut stream keeps its session id.
    cut = stream.parse_result(_fixture("codex-exec-launch.cut.derived.stdout.jsonl"), message)
    assert cut["session_id"] == REAL_SESSION
    # An empty stdout, a JSON line that is not an event and a mid-stream non-JSON line fail.
    for text, words in (("", "stdout is empty"), ('[1, 2]\n', "is not an event"),
                        ('{"type": "thread.started", "thread_id": "t"}\nWARN x\n'
                         '{"type": "turn.completed"}\n', "line 2 is not JSON")):
        assert words in stream.parse_result(text, message)["error"]
    # No session id is not a parse failure (it makes resume impossible, BR-7), and a value
    # that is not a session id is dropped, as under `json`.
    lines = good.splitlines(True)
    assert stream.parse_result("".join(lines[1:]), message)["error"] is None
    assert stream.parse_result("".join(lines[1:]), message)["session_id"] is None
    hostile = good.replace(REAL_SESSION, "x; rm -rf /")
    assert stream.parse_result(hostile, message)["session_id"] is None


def test_the_real_codex_captures_parse_with_the_shipped_block():
    """TASK-266: the shipped Codex block reads a real launch and its resume. Both carry the
    same session id; the resume's final message is the word the first turn was told to keep;
    and each run's stderr holds the harness's refusal of a `forbidden` command, which with no
    terminal claim classifies the run `denied` and with one does not."""
    codex = ea.load("codex", TOOLKIT)
    seen = {}
    for name in (REAL_LAUNCH, REAL_RESUME):
        out = codex.parse_result(_fixture(name + ".stdout.jsonl"),
                                 _fixture(name + ".last-message.txt"))
        stderr = _fixture(name + ".stderr.txt")
        assert out["error"] is None and out["session_id"] == REAL_SESSION, name
        line = codex.refusal_line(stderr)
        assert line and "policy forbids commands starting with `git clean -f`" in line, name
        assert codex.refusal_line(_fixture(name + ".stdout.jsonl")) is None, name
        assert codex.exit_class(0, out, None, stderr) == "denied", name
        assert codex.exit_class(0, out, "awaiting_approval", stderr) == "ok", name
        assert codex.exit_class(0, out, None, "") == "ok", name
        seen[name] = out
    assert seen[REAL_RESUME]["text"].strip() == "PLUM-7421"


def test_jsonl_fields_take_the_first_session_and_the_last_message(stream):
    """REQ-662 ADR-6: under jsonl-stream `session_id` is read from the first event of its type
    where the key is set, and every other field from the last; under `source: stdout` the
    final message comes from the stream."""
    adapter = ea.ExecAdapter(dict(stream.adapter, exec=dict(stream.block, output={
        "format": "jsonl-stream", "source": "stdout", "terminal_event": "turn.completed",
        "session_id": {"event": "thread.started", "key": "thread_id"},
        "final_message": {"event": "item.completed", "key": "item.text"},
        "num_turns": {"event": "turn.completed", "key": "usage.turns"}})), TOOLKIT)
    text = "".join(json.dumps(e) + "\n" for e in (
        {"type": "thread.started", "thread_id": "first-1"},
        {"type": "thread.started", "thread_id": "second-2"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "early"}},
        {"type": "item.completed", "item": {"type": "agent_message",
                                            "text": "Terminal state: blocked"}},
        {"type": "item.completed", "item": {"type": "command_execution", "command": "ls"}},
        {"type": "turn.completed", "usage": {"turns": 3}}))
    out = adapter.parse_result(text)
    assert out["session_id"] == "first-1" and out["text"] == "Terminal state: blocked"
    assert out["num_turns"] == 3 and out["error"] is None
    assert "final message is empty" in adapter.parse_result(
        text.replace("Terminal state: blocked", "").replace("early", ""))["error"]


#: Line breaks to str.splitlines() that a JSON writer may leave raw inside a string.
RAW_BREAKS = ("\u0085", " ", " ")


@pytest.mark.parametrize("brk", RAW_BREAKS, ids=("NEL", "LS", "PS"))
def test_a_stream_line_ends_at_a_newline_only(stream, brk):
    """REQ-662 BR-6: a stream line ends at `\\n` alone, with one trailing `\\r` stripped. A
    U+0085, U+2028 or U+2029 left raw in the model's message keeps its event whole, so a
    denial recorded after it is still read; and the cut-last-line check counts lines the same
    way."""
    adapter = ea.ExecAdapter(dict(stream.adapter, exec=dict(stream.block, output={
        "format": "jsonl-stream", "source": "stdout", "terminal_event": "turn.completed",
        "session_id": {"event": "thread.started", "key": "thread_id"},
        "final_message": {"event": "item.completed", "key": "item.text"},
        "denials": {"event": "turn.completed", "key": "denials"}})), TOOLKIT)
    message = "before" + brk + "after"
    events = ({"type": "thread.started", "thread_id": "first-1"},
              {"type": "item.completed", "item": {"type": "agent_message", "text": message}},
              {"type": "turn.completed", "denials": [{"command": "git push --force"}]})
    lines = [json.dumps(e, ensure_ascii=False) for e in events]
    assert brk in lines[1]
    for eol in ("\n", "\r\n"):
        out = adapter.parse_result(eol.join(lines) + eol)
        assert out["error"] is None, (eol, out["error"])
        assert out["text"] == message and out["session_id"] == "first-1"
        assert out["denials"] == [{"command": "git push --force"}]
        assert adapter.exit_class(0, out, None) == "denied"
    cut = adapter.parse_result("\n".join(lines[:2] + ['{"type": "turn.compl']))
    assert "line 3 is not JSON and ends with no newline" in cut["error"], cut["error"]


def test_json_parser_is_unchanged_and_fails_closed(adapter):
    """Claude's `json` parser reads what it read before (REQ-662 BR-1); stdout with no result
    object and an empty `result` are parse failures under it too (BR-6)."""
    doc = json.loads(_fixture("claude-json.synthetic.stdout.json"))
    out = adapter.parse_result(_fixture("claude-json.synthetic.stdout.json"))
    assert out["error"] is None and out["session_id"] == doc["session_id"]
    assert out["text"] == doc["result"] and out["num_turns"] == 7 and out["cost"] == 0.42
    # A last-message file, if any, is not read under `source: stdout`.
    assert adapter.parse_result(_fixture("claude-json.synthetic.stdout.json"), "x")["text"] == \
        doc["result"]
    bad = adapter.parse_result(_fixture("not-json.synthetic.stdout.txt"))
    assert bad["present"] is False and "no JSON result object" in bad["error"]
    empty = adapter.parse_result(json.dumps(dict(doc, result="")))
    assert "final message is empty" in empty["error"] and empty["session_id"]
    assert adapter.exit_class(0, empty, None) == "error"
    # The last-line fallback cuts at `\n` only: a raw U+2028 in the result keeps it one line.
    for brk in RAW_BREAKS:
        raw = dict(doc, result="Terminal state: blocked" + brk + "x")
        noisy = adapter.parse_result("noise\n" + json.dumps(raw, ensure_ascii=False) + "\r\n")
        assert noisy["error"] is None and noisy["text"] == raw["result"], repr(brk)


def test_output_fixtures_say_where_they_come_from():
    """REQ-662 BR-6: every parser fixture says in its name whether it is a real capture (the
    harness version it was captured from: codex-cli 0.166.0, GitHub Copilot CLI 1.0.119 for
    TASK-346's recorded run, or `agy` 1.5.27 for TASK-354's, whose files the README marks
    synthetic placeholders until the orchestrator's run replaces them), cut from one, or
    written by hand; and no fixture holds an absolute home path."""
    names = sorted(os.listdir(OUTPUT))
    assert "README.md" in names and "synthetic" in _fixture("README.md")
    kinds = set()
    for name in names:
        if name != "README.md":
            kind = next((k for k in (".synthetic.", ".derived.", ".0.166.0.", ".1.0.119.",
                                     ".1.5.27.") if k in name), None)
            assert kind, name
            kinds.add(kind)
        text = _fixture(name)
        for home in ("/Users/", "/home/", "/root/"):
            assert home not in text, (name, home)
    assert kinds == {".synthetic.", ".derived.", ".0.166.0.", ".1.0.119.", ".1.5.27."}


def test_denied_stderr_reads_the_harness_stderr_only():
    """REQ-662 ADR-6, BR-8: a run with no claim whose stderr holds the harness's refusal line is
    `denied`; the same words in the model's message are never read as one, and a claim keeps
    the exit code's class."""
    flags = ea.load("fake-exec-flags", TOOLKIT,
                    adapter_path=os.path.join(FIX, "fake-exec-flags.yml"))
    said = {"denials": [], "text": "Permission denied: shell(rm -rf /)", "error": None}
    assert flags.exit_class(0, said, None, stderr="") == "ok"
    assert flags.exit_class(0, said, None, stderr="ok\n") == "ok"
    line = "Permission denied: shell(git push --force)"
    stderr = "starting\n%s\n" % line
    assert flags.refusal_line(stderr) == line
    assert flags.exit_class(0, {"denials": [], "text": "", "error": None}, None,
                            stderr) == "denied"
    assert flags.exit_class(0, {"denials": [], "text": "x", "error": None},
                            "awaiting_approval", stderr) == "ok"
    # Anchored as the adapter wrote it: a line that only mentions the words is not a refusal.
    assert flags.refusal_line("note: Permission denied: x\n") is None
    # An adapter that declares no pattern reads no refusal from stderr.
    assert ea.load("claude", TOOLKIT).refusal_line(stderr) is None


def test_exit_codes_keep_the_closed_vocabulary(adapter):
    """REQ-662 BR-8: each declared code maps to its class, an undeclared one is `error`, and a
    parse failure turns `ok` into `error` while a declared `denied` or `timeout` stands."""
    mapped = ea.ExecAdapter(dict(adapter.adapter, exec=dict(
        adapter.block, exit_codes={"0": "ok", "1": "error", "42": "error", "53": "denied",
                                   "124": "timeout"})), TOOLKIT)
    plain = {"denials": [], "error": None}
    for rc, klass in ((0, "ok"), (1, "error"), (42, "error"), (53, "denied"), (124, "timeout"),
                      (99, "error"), (None, "error")):
        assert mapped.exit_class(rc, plain, "awaiting_approval") == klass, rc
    broken = {"denials": [], "error": "the stream has no turn.completed event"}
    for rc, klass in ((0, "error"), (53, "denied"), (124, "timeout"), (99, "error")):
        assert mapped.exit_class(rc, broken, "awaiting_approval") == klass, rc
    assert set(ha.EXIT_CLASSES) == {"ok", "denied", "timeout", "error"}


def test_exit_denied_reads_the_declared_map_only(adapter):
    """`exit_denied(rc)` is true exactly when `exit_codes` maps the raw code to `denied`: no
    code, an undeclared code and a code mapped to another class are each false."""
    mapped = ea.ExecAdapter(dict(adapter.adapter, exec=dict(
        adapter.block, exit_codes={"0": "ok", "1": "error", "53": "denied", "124": "timeout"})),
        TOOLKIT)
    assert mapped.exit_denied(53) is True
    for rc in (None, 0, 1, 124, 99, -9):
        assert mapped.exit_denied(rc) is False, rc
    assert all(adapter.exit_denied(int(code)) is (klass == "denied")
               for code, klass in adapter.block["exit_codes"].items())


def test_matcher_none_refuses_every_extra_allow(tmp_path):
    """REQ-662 ADR-8: on `matcher: none` nothing can vet an extra allow against the deny tier, so
    any `allow_extra`, `allow_extra_exact` or config extra is refused; with none the tiers
    render (the must-not-refuse case), the fence runner included."""
    plain = ea.ExecAdapter(_loads(tmp_path, "fake-exec-flags"), TOOLKIT)
    allow, _deny = plain.tiers(BRANCH)
    assert any("fence-run" in rule for rule in allow)
    for key in ("allow_extra", "allow_extra_exact"):
        extra = ea.ExecAdapter(_loads(tmp_path, "fake-exec-flags",
                                      add="%s: [[make, test]]" % key), TOOLKIT)
        with pytest.raises(ea.ExecRefused, match="matcher: none"):
            extra.tiers(BRANCH)
    with pytest.raises(ea.ExecRefused, match="matcher: none"):
        plain.tiers(BRANCH, [["pytest"]])
    with pytest.raises(ea.ExecRefused, match="matcher: none"):
        plain.vet_extra(["make", "test"], [], exact=True)


def test_probes_cache_follows_verification(tmp_path):
    """REQ-662 BR-11: `probes` is read under `verification: probes` only, and each row is the
    result file's `{id, ran_at, harness_version, status}`."""
    assert _refused(tmp_path, "fake-exec-file", drop=["probes"]).field == "exec.probes"
    assert _refused(tmp_path, "fake-exec-file", put=("probes", "[]")).field == "exec.probes"
    assert _refused(tmp_path, "claude", add="probes: []").field == "exec.probes"
    text = _source("fake-exec-file")
    for old, new, field in (("      status: pass", "      status: green",
                             "exec.probes[0].status"),
                            ("      status: pass", "      status: pass\n      verdict: ok",
                             "exec.probes[0].verdict")):
        with pytest.raises(ha.AdapterError) as exc:
            ha.load_adapter(_write(tmp_path, "fake-exec-file", text.replace(old, new, 1)),
                            toolkit=TOOLKIT)
        assert exc.value.field == field


def test_claude_block_is_migrated_without_a_behaviour_change(adapter):
    """REQ-662 BR-1: the claude block reads at schema 2 and the engine sees what it saw at 1."""
    block = adapter.block
    assert block["exec_schema_version"] == 2
    for key, value in (("verification", "recorded"), ("status", "verified"),
                       ("context_delivery", "prompt"), ("allow_render", "flags"),
                       ("deny_render", "flags"), ("matcher", "claude"),
                       ("user_policy_file", "none"), ("prompt_delivery", "stdin"),
                       ("prompt_variant", "with-prompt-flag")):
        assert block[key] == value, key
    assert "probes" not in block
    for gone in ("resume_flag", "result_keys", "denied_result_key"):
        assert gone not in block
    allow, deny = adapter.tiers(BRANCH)
    fresh = adapter.launch_argv("/bin/fake", allow, deny, extra=["--model", "m"])
    assert fresh[:4] == ["/bin/fake", "-p", "--output-format", "json"]
    assert "--resume" not in fresh
    resumed = adapter.launch_argv("/bin/fake", allow, deny, resume="abc-1",
                                  extra=["--model", "m"])
    assert resumed[resumed.index("--resume") + 1] == "abc-1"
    assert sorted(resumed) == sorted(fresh + ["--resume", "abc-1"])


def test_resume_needs_a_declared_template(adapter):
    no_resume = ea.ExecAdapter(dict(adapter.adapter, exec={
        k: v for k, v in adapter.block.items() if k != "resume"}), TOOLKIT)
    with pytest.raises(ea.ExecRefused, match="resume is impossible"):
        no_resume.launch_argv("/bin/fake", [], [], resume="abc-1")


@pytest.mark.parametrize("name", ("viafix",))
def test_unstaged_adapters_load_and_are_refused_by_name(name):
    """REQ-662 Amendments 2026-11-17: an adapter whose stage has not run keeps its placeholder
    block, which the loader leaves opaque, and the engine refuses it by name. Every shipped
    adapter is staged since stage 3, so a test-only placeholder stands for one."""
    path = os.path.join(FIX, name + ".yml")
    loaded = ha.resolve_adapter(name, path, TOOLKIT)
    assert "exec_schema_version" not in loaded["exec"]
    with pytest.raises(ea.ExecRefused) as exc:
        ea.load(name, TOOLKIT, adapter_path=path)
    assert name in str(exc.value) and "REQ-662" in str(exc.value)


# ------------------------------- launch and resume from the templates, closed world (REQ-662)
RUN_DIR = "/run/0123abcd"
WT = "/repo/.worktrees/REQ-901"
LAST = RUN_DIR + "/stdout.last-message.txt"
SETTINGS = RUN_DIR + "/settings.json"
ADDED = "/repo/.adlc/specs/REQ-901-thing"
ALLOW = ["Bash(git status:*)", "Bash(git log:*)"]
DENY = ["Bash(git push --force:*)"]


def _schema2(base):
    if base in SHIPPED_2:
        return ea.load(base, TOOLKIT)
    return ea.load(base, TOOLKIT, adapter_path=os.path.join(FIX, base + ".yml"))


def _with(adapter, **block):
    """``adapter`` reading a block with these exec keys replaced."""
    return ea.ExecAdapter(dict(adapter.adapter, exec=dict(adapter.block, **block)), TOOLKIT)


def _launch(adapter, resume=None, extra=(), add_dir=None, allow=ALLOW, values=None):
    """The must-not-refuse launch of ``adapter``: its argv, and what ``closed_world`` reads."""
    values = values or {"worktree": WT, "last_message": LAST, "branch": BRANCH}
    settings = SETTINGS if adapter.block.get("config_isolation") else None
    argv = adapter.launch_argv("/bin/fake", allow, DENY, resume=resume, extra=extra,
                               add_dir=add_dir, settings=settings, values=values)
    pairs = {"operator": list(extra), "isolation": settings is not None, "add_dir": add_dir,
             "allow": list(allow), "deny": DENY}
    return argv, pairs, dict(values, settings=settings, session_id=resume)


def test_launch_argv_snapshot():
    """AC-2: the launch and resume argv of each staged block, token for token. Claude's is
    REQ-659's argv; Codex's is the argv ADR-6 measured, with no `-p` and its prompt on stdin,
    and the file-render fixture is the same shape."""
    claude = _schema2("claude")
    isolation = ["--setting-sources", "", "--settings", SETTINGS, "--strict-mcp-config"]
    tiers = ["--allowedTools"] + ALLOW + ["--disallowedTools"] + DENY
    assert _launch(claude, extra=["--model", "m"])[0] == (
        ["/bin/fake", "-p", "--output-format", "json", "--model", "m"] + isolation + tiers)
    assert _launch(claude, resume="abc-1", add_dir=ADDED)[0] == (
        ["/bin/fake", "-p", "--output-format", "json", "--resume", "abc-1"] + isolation
        + ["--add-dir", ADDED] + tiers)
    codex_shaped = _schema2("fake-exec-file")
    fresh = _launch(codex_shaped)[0]
    assert fresh == ["/bin/fake", "exec", "--json", "--sandbox", "workspace-write", "-C", WT,
                     "-o", LAST]
    resumed = _launch(codex_shaped, resume="T-1", extra=["--model", "m"])[0]
    assert resumed == ["/bin/fake", "exec", "resume", "--json", "-o", LAST, "T-1", "-",
                       "--model", "m"]
    for argv in (fresh, resumed):
        assert "-p" not in argv and ea.forbidden_in(argv, codex_shaped.forbidden) is None
    codex = ea.load("codex", TOOLKIT)
    fresh = _launch(codex)[0]
    assert fresh == ["/bin/fake", "exec", "--json", "--sandbox", "workspace-write", "-C", WT,
                     "-o", LAST]
    resumed = _launch(codex, resume="T-1", extra=["--model", "m"])[0]
    assert resumed == ["/bin/fake", "exec", "resume", "--json", "-o", LAST, "T-1", "-",
                       "--model", "m"]
    for argv in (fresh, resumed):
        assert "-p" not in argv and ea.forbidden_in(argv, codex.forbidden) is None
        assert ea.forbidden_in(argv, claude.forbidden) is None
    flags = _schema2("fake-exec-flags")
    assert _launch(flags, extra=["--model=m"])[0] == (
        ["/bin/fake", "-s", "--output-format", "json", "--no-ask-user", "-C", WT, "--model=m",
         "--allow-tool"] + ALLOW + ["--deny-tool"] + DENY)
    # Copilot's is the argv its probe measured (REQ-662 ADR-13): no -p, -s or -C, the working
    # copy is the process directory, and the isolation flags follow the template.
    copilot = _schema2("copilot")
    pinned = ["/bin/fake", "--output-format", "json", "--no-ask-user", "--trust-folder",
              "--no-auto-update"]
    isolation = ["--disable-builtin-mcps", "--no-custom-instructions"]
    tiers = ["--allow-tool"] + ALLOW + ["--deny-tool"] + DENY
    fresh = _launch(copilot, extra=["--model", "m"])[0]
    assert fresh == pinned + ["--model", "m"] + isolation + tiers
    resumed = _launch(copilot, resume="S-1")[0]
    # The resume holds no --trust-folder: Copilot 1.0.119 refuses it beside --resume
    # (TASK-346's recorded run).
    assert resumed == [t for t in pinned if t != "--trust-folder"] + ["--resume", "S-1"] \
        + isolation + tiers
    for argv in (fresh, resumed):
        assert not {"-p", "-s", "-C"} & set(argv)
        assert ea.forbidden_in(argv, copilot.forbidden) is None


def test_placeholders_are_whole_tokens(tmp_path):
    """BR-2: a placeholder is one whole argv token, filled once from a declared value. Inside a
    longer token, undeclared, or with no value, it refuses the launch; so does a value that
    would not read as one argument."""
    stream = _schema2("fake-exec-file")
    stream.check_templates()
    argv = _launch(stream)[0]
    assert argv[argv.index("-C") + 1] == WT and argv[argv.index("-o") + 1] == LAST
    assert not [tok for tok in argv if "{" in tok]
    # A value is never read for placeholders in turn.
    odd = _launch(stream, values={"worktree": "/w/{branch}", "last_message": LAST,
                                  "branch": BRANCH})[0]
    assert odd[odd.index("-C") + 1] == "/w/{branch}"
    for launch in (["exec", "--cd={worktree}", "-o", "{last_message}"],
                   ["exec", "-C", "{worktree}/sub", "-o", "{last_message}"],
                   ["exec", "-C", "x{worktree}", "-o", "{last_message}"],
                   ["exec", "-C", "{worktree}", "-o", "{last_message}{branch}"]):
        partial = _with(stream, launch=launch)
        with pytest.raises(ea.ExecRefused, match="inside a longer token"):
            partial.check_templates()
        with pytest.raises(ea.ExecRefused, match="inside a longer token"):
            _launch(partial)
    with pytest.raises(ea.ExecRefused, match="inside a longer token"):
        _with(stream, resume=["exec", "resume", "--id={session_id}", "-"]).resume_tokens("S-1")
    # The loader reads such a template, so the engine's pre-flight is the check.
    text = open(os.path.join(FIX, "fake-exec-file.yml"), encoding="utf-8").read()
    loaded = ea.ExecAdapter(ha.load_adapter(_write(tmp_path, "fake-exec-file", text.replace(
        '-C, "{worktree}"', '"--cd={worktree}"')), toolkit=TOOLKIT), TOOLKIT)
    with pytest.raises(ea.ExecRefused, match="inside a longer token"):
        loaded.check_templates()
    with pytest.raises(ea.ExecRefused, match="not a placeholder the engine fills"):
        _launch(_with(stream, launch=["exec", "-C", "{home}", "-o", "{last_message}"]))
    with pytest.raises(ea.ExecRefused, match="only a resume has one"):
        _with(stream, launch=["exec", "{session_id}", "-o", "{last_message}"]).check_templates()
    with pytest.raises(ea.ExecRefused, match="{last_message} has no value"):
        _launch(stream, values={"worktree": WT})
    for name, value, word in (("worktree", "repo/wt", "absolute"),
                              ("worktree", "--yolo", "leading"),
                              ("last_message", "/run/a\nb", "control"),
                              ("last_message", "", "empty")):
        values = {"worktree": WT, "last_message": LAST, "branch": BRANCH}
        values[name] = value
        with pytest.raises(ea.ExecRefused, match=word):
            _launch(stream, values=values)
    with pytest.raises(ea.ExecRefused, match="not a session id"):
        _launch(stream, resume="x; rm -rf /")
    # Claude's whole-token placeholders: the session id and the settings file.
    claude = _schema2("claude")
    argv = _launch(claude, resume="abc-1")[0]
    assert argv[argv.index("--resume") + 1] == "abc-1"
    assert argv[argv.index("--settings") + 1] == SETTINGS


def _tampered(argv):
    """Every argv one token away from ``argv``: one extra, one changed, one reordered."""
    out = []
    for i in range(1, len(argv) + 1):
        out.append(argv[:i] + ["--verbose"] + argv[i:])
        out.append(argv[:i] + ["value"] + argv[i:])
    for i in range(1, len(argv)):
        changed = list(argv)
        changed[i] += "x"
        out.append(changed)
        if i + 1 < len(argv) and argv[i] != argv[i + 1]:
            swapped = list(argv)
            swapped[i], swapped[i + 1] = swapped[i + 1], swapped[i]
            out.append(swapped)
    out.append(argv[:-1])
    return out


@pytest.mark.parametrize("resume", (None, "S-1"), ids=("launch", "resume"))
@pytest.mark.parametrize("base", SCHEMA_2)
def test_closed_world_argv(base, resume):
    """BR-16, AC-19: the final argv is the template with only declared placeholders filled and
    the declared additions: the operator's flags, the isolation tokens, the --add-dir pair and
    the renderer's allow and deny pairs. What the builder made is accepted (the must-not-refuse
    case); one extra, one changed and one reordered token are each refused, at launch and at
    resume."""
    adapter = _schema2(base)
    template = "resume" if resume else "launch"
    extra = [adapter.block["operator_flags"][0], "m"]
    add_dir = ADDED if adapter.block.get("add_dir_flag") else None
    argv, pairs, values = _launch(adapter, resume=resume, extra=extra, add_dir=add_dir)
    assert adapter.closed_world(argv, template, pairs, values) == argv
    if adapter.block["allow_render"] == "flags":
        assert adapter.block["allow_flag"] in argv and adapter.block["deny_flag"] in argv
    tampered = _tampered(argv)
    assert len(tampered) > 3 * len(argv)
    for bad in tampered:
        with pytest.raises(ea.ExecRefused, match="closed world"):
            adapter.closed_world(bad, template, pairs, values)
    other = "launch" if resume else "resume"
    with pytest.raises(ea.ExecRefused, match="closed world"):
        adapter.closed_world(argv, other, pairs, dict(values, session_id="S-2"))
    with pytest.raises(ea.ExecRefused, match="not an addition"):
        adapter.closed_world(argv, template, dict(pairs, env=["X=1"]), values)


def test_only_the_renderer_pairs_are_added():
    """AC-19: on a file-render block no allow or deny pair is an addition, and on a flags block
    a rule that would read as a flag is not a rule."""
    stream = _schema2("fake-exec-file")
    argv, pairs, values = _launch(stream)
    assert "--allow-tool" not in argv
    for added in (["--allow-tool", "shell(rm)"], ["--deny-tool", "shell(ls)"]):
        with pytest.raises(ea.ExecRefused, match="closed world"):
            stream.closed_world(argv + added, "launch", pairs, values)
    claude = _schema2("claude")
    for smuggled in ("--add-dir", "-p", "--mcp-config"):
        with pytest.raises(ea.ExecRefused, match="not one rule argument"):
            _launch(claude, allow=ALLOW + [smuggled])


@pytest.mark.parametrize("resume", (None, "S-1"), ids=("launch", "resume"))
@pytest.mark.parametrize("token", (["-c", "sandbox_mode=danger-full-access"],
                                   ["-c=sandbox_mode=danger-full-access"],
                                   ["--config", "approval_policy=never"],
                                   ["--config=approval_policy=never"],
                                   ["-p", "yolo"], ["--profile", "yolo"], ["--profile=yolo"]),
                         ids=lambda t: t[0].split("=")[0] + ("=" if "=" in t[0] else ""))
def test_config_and_profile_tokens_off_the_template_are_refused(token, resume):
    """BR-16: a `-c`, `--config`, `-p` or `--profile` token the template does not hold is
    refused on the file-render fixture, at launch and at resume, wherever it sits and however
    it reached the argv."""
    stream = _schema2("fake-exec-file")
    template = "resume" if resume else "launch"
    argv, pairs, values = _launch(stream, resume=resume)
    for at in range(1, len(argv) + 1):
        with pytest.raises(ea.ExecRefused, match="closed world"):
            stream.closed_world(argv[:at] + token + argv[at:], template, pairs, values)
    with pytest.raises(ea.ExecRefused):
        _launch(stream, resume=resume, extra=token)


def test_operator_flags_filter_harness_flags(adapter):
    """ADR-7: an operator's --harness-flag reaches the harness only when its flag is one
    `operator_flags` names, with at most its value; the must-not-refuse case launches."""
    assert adapter.block["operator_flags"] == ["--model", "--max-turns"]
    for ok in ([], ["--model", "m"], ["--model=m"], ["--max-turns", "3", "--model", "m"]):
        assert adapter.operator_tokens(ok) == ok
        argv = adapter.launch_argv("/bin/fake", [], [], extra=ok)
        assert argv[4:4 + len(ok)] == ok
    for bad, word in ((["--add-dir", "/"], "operator_flags"),
                      (["--permission-mode", "acceptEdits"], "operator_flags"),
                      (["--settings", "/tmp/x.json"], "operator_flags"),
                      (["--modelx", "m"], "operator_flags"),
                      (["--model", "m", "n"], "neither"),
                      (["a prompt"], "neither"),
                      (["--model", "a\nb"], "control")):
        with pytest.raises(ea.ExecRefused, match=word):
            adapter.operator_tokens(bad)
        with pytest.raises(ea.ExecRefused, match=word):
            adapter.launch_argv("/bin/fake", [], [], extra=bad)
    # A forbidden flag is still named as one: the backstop speaks first.
    with pytest.raises(ea.ExecRefused, match="Rule B"):
        adapter.launch_argv("/bin/fake", [], [], extra=["--yolo"])
    with pytest.raises(ea.ExecRefused, match="operator_flags .none."):
        _with(adapter, operator_flags=[]).operator_tokens(["--model", "m"])


def test_an_operator_flag_owes_its_value(adapter):
    """ADR-7: an operator flag takes its value as the next token or after `=`. One that ends
    the operator's tokens would read the engine's next token (`--setting-sources`) as its
    value, and a value that begins with `-` would read as a flag, so each refuses the launch;
    a flag with its value launches (the must-not-refuse case)."""
    for bad, word in ((["--model"], "still owed"),
                      (["--max-turns", "3", "--model"], "still owed"),
                      (["--model", "--max-turns", "3"], "begins with `-`"),
                      (["--model", "-x"], "begins with `-`"),
                      (["--model=-x"], "begins with `-`")):
        with pytest.raises(ea.ExecRefused, match=word):
            adapter.operator_tokens(bad)
        with pytest.raises(ea.ExecRefused, match=word):
            adapter.launch_argv("/bin/fake", [], [], extra=bad)
    for ok in (["--model", "m"], ["--model=m"], ["--model", "m", "--max-turns", "3"]):
        assert adapter.operator_tokens(ok) == ok


def test_child_env_disables_delegation_on_a_short_shell_timeout(adapter):
    """BR-10: `delegate: unsupported` puts ADLC_DISABLE_DELEGATE=1 in the child over any value
    the operator's environment holds; `supported` adds nothing of its own."""
    environ = {"HOME": "/h", "PATH": "/b", "ADLC_DISABLE_DELEGATE": "0", "OTHER": "x"}
    assert adapter.delegate_supported
    assert adapter.child_env(environ, "REQ-901", None, "/g", True)["ADLC_DISABLE_DELEGATE"] == "0"
    assert "ADLC_DISABLE_DELEGATE" not in adapter.child_env({"HOME": "/h"}, "REQ-901", None,
                                                            "/g", True)
    short = _with(adapter, shell_timeout_s={"value": 60, "verified": True,
                                            "delegate": "unsupported"})
    assert not short.delegate_supported
    for given in (environ, {"HOME": "/h"}):
        assert short.child_env(given, "REQ-901", None, "/g", True)["ADLC_DISABLE_DELEGATE"] == "1"
    fixture = _schema2("fake-exec-flags")
    assert "ADLC_DISABLE_DELEGATE" not in fixture.block["env_passthrough"]
    assert fixture.child_env(environ, "REQ-901", None, "/g", True) == {
        "HOME": "/h", "PATH": "/b", "ADLC_EXEC_RUN": "REQ-901", "ADLC_DISABLE_DELEGATE": "1"}


# ------------------------------- the exec-scope files of a file-render block (REQ-662 ADR-3)
PROBE_RESULTS = os.path.join(HERE, "fixtures", "probe-results")
#: What the Codex-shaped fixture declares, and so what its result file must be recorded under.
FILE_VERSION = "fake-exec-file 0.1.0"


def _result(readings=None):
    """The `prompt-pass` result file, with ``{probe/variant: status}`` readings changed."""
    doc = json.load(open(os.path.join(PROBE_RESULTS, "prompt-pass.json"), encoding="utf-8"))
    for key, status in (readings or {}).items():
        probe, _, variant = key.partition("/")
        if variant:
            doc["probes"][probe].setdefault("sub_results", {})[variant] = {"status": status}
        else:
            doc["probes"][probe]["status"] = status
    return doc


def _codex_shaped(tmp_path, caps="", name="cx"):
    """The file-render fixture with Codex's rule format: ``prefix_rule`` lines matched as a
    token prefix, and the `git -C` spelling. ``caps`` is appended to ``capabilities``."""
    text = _source("fake-exec-file")
    for old, new in (("  permissions: rules-json\n", "  permissions: starlark-prefix-rule\n"),
                     ("  allowlist_granularity: command-base\n",
                      "  allowlist_granularity: token-prefix\n  git_c_spelling: [[git, -C]]\n"
                      + caps)):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    d = tmp_path / name
    d.mkdir()
    path = d / "fake-exec-file.yml"
    path.write_text(text, encoding="utf-8")
    return path


def _toolkit(tmp_path, routine=(), name="tk"):
    """A ToolkitRoot holding this toolkit's templates/permissions.yml, with ``routine`` added as
    one routine entry, and a fence runner where the adapter names it."""
    root = tmp_path / name
    (root / "templates").mkdir(parents=True)
    (root / "tools" / "adlc").mkdir(parents=True)
    (root / "tools" / "adlc" / "fence-run").write_text("#!/bin/sh\n")
    text = open(ha.permissions_path(TOOLKIT), encoding="utf-8").read()
    if routine:
        entry = ("  - id: fixture.extra\n    tier: routine\n    note: a test entry\n"
                 "    commands:\n" + "".join("      - [%s]\n" % ", ".join(c) for c in routine))
        assert text.count("  - id: shell.pwd\n") == 1
        text = text.replace("  - id: shell.pwd\n", entry + "  - id: shell.pwd\n")
    (root / "templates" / "permissions.yml").write_text(text, encoding="utf-8")
    return str(root)


def _exec_adapter(path, toolkit=TOOLKIT):
    return ea.ExecAdapter(ha.load_adapter(str(path), toolkit=TOOLKIT), toolkit)


def _rules(text):
    """``[(decision, pattern tuple)]`` of each ``prefix_rule`` line; every other line is a
    comment or blank."""
    out = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = hr._PREFIX_RULE_RE.match(line)
        assert match, line
        out.append((match.group(2), tuple(json.loads(match.group(1)))))
    return out


def _starts(form, spelling):
    return tuple(form[:len(spelling)]) == tuple(spelling)


def test_file_render_holds_allows_runner_and_forbidden(tmp_path):
    """BR-3, AC-4: from templates/permissions.yml the Codex-shaped fixture's rule file holds one
    allow per routine spelling BR-3 keeps, the fence-runner allow as the vetted absolute path,
    and `forbidden` for every deny-tier command and every engine_deny sub-command. No entry is
    a fence rule or an opener. The user policy file holds the deny tier and no allow, and the
    rendered deny set is a superset of today's ask-tier set."""
    adapter = _exec_adapter(_codex_shaped(tmp_path))
    files = adapter.rule_files(BRANCH, result=_result())
    rules = _rules(files.rule_file)
    allow = [p for d, p in rules if d == "allow"]
    forbidden = [p for d, p in rules if d == "forbidden"]
    assert {d for d, _p in rules} == {"allow", "forbidden"}
    perms = ha.load_permissions(ha.permissions_path(TOOLKIT))
    deny = [tuple(c) for e in perms["entries"] if e["tier"] == "deny" for c in e["commands"]]
    engine = [tuple(c) for c in adapter.block["engine_deny"]]
    # The kept allows, judged here by hand: under token-prefix matching an allow wraps a deny
    # when any form of it starts with the allow's tokens.
    forms = [f for d in deny + engine for f in (d, ("git", "-C", ".") + d[1:],
                                                ("NAME=1",) + d)]
    routine = [tuple(c) for e in perms["entries"] if e["tier"] == "routine"
               and e["id"] != "fence.partial-source" for c in e["commands"]]
    kept = [c for c in routine + [("git", "-C")] if not any(_starts(f, c) for f in forms)]
    runner = adapter.fence_runner()
    assert os.path.isabs(runner) and runner.endswith("/tools/adlc/fence-run")
    assert sorted(allow) == sorted(set(kept) | {(runner,)})
    assert allow.count((runner,)) == 1 and len(allow) == len(set(allow))
    assert ("git", "push") not in allow and ("git", "-C") not in allow
    assert sorted(forbidden) == sorted(set(deny + engine))
    for sub in ("approve", "reject", "answer", "abort"):
        assert ("adlc", "sprint-exec", sub) in forbidden
    # No fence rule and no opener (REQ-682 BR-7, REQ-662 BR-3).
    for pattern in allow:
        assert not hr.forbidden_first_token(pattern), pattern
        assert pattern[0] not in ("if", "[", ".", "source", "sh", "bash", "eval")
        assert not pattern[0].startswith("ADLC_TOOLKIT_ROOT=")
    body = [line for line in files.rule_file.splitlines() if not line.startswith("#")]
    assert not [line for line in body if "partials/" in line or "ADLC_TOOLKIT_ROOT" in line]
    fence = [f for f in files.findings if f.entry == "fence.partial-source"]
    assert [f.verdict for f in fence] == ["inexpressible"] and "runner" in fence[0].detail
    # The user policy file: the deny tier only, never an allow (BR-4, LESSON-769).
    policy = _rules(files.user_policy_file)
    assert policy and {d for d, _p in policy} == {"forbidden"}
    assert sorted(p for _d, p in policy) == sorted(forbidden)
    # A superset of today's ask-tier set: the committed render's `prompt` rules.
    project, _f, _x = hr.render_permissions(adapter.adapter, perms, "project")
    asked = {r.spelling for r in project if r.kind == "confirm"}
    assert asked and asked <= set(forbidden)
    # Nothing travels as a flag on this form, and the launch carries no rule.
    assert adapter.tiers(BRANCH, result=_result()) == ([], [])
    assert adapter.rule_files(BRANCH, result=_result()).rule_file == files.rule_file


def test_a_flags_block_has_no_rule_files(adapter):
    """The must-not-fire case: both of claude's tiers are flags, so there is no file to render,
    and its tiers read the same with and without the probe result."""
    assert adapter.rule_files(BRANCH) is None
    result = hr.result_for(adapter.adapter, TOOLKIT)
    assert adapter.tiers(BRANCH, result=result) == adapter.tiers(BRANCH)


def test_only_the_git_c_shape_is_restored(tmp_path):
    """AC-23, BR-3: a deny-tier `git -C` form with no valid `git-c` pass omits the `git -C`
    allow at exec scope and names the omission in the fidelity report. A `git-c` record that
    reads pass and agrees with the result file restores that one allow; `env-prefix` and
    `shell-opener` records that read pass restore nothing, because no REQ-664 variant
    measures them."""
    passing = ("    %s: {mechanism: deny, result: pass, harness_version: \"%s\", "
               "source: probe}\n")
    caps = "  deny_under_allow:\n" + "".join(passing % (shape, FILE_VERSION) for shape in (
        "git-c", "env-prefix", "shell-opener"))
    toolkit = _toolkit(tmp_path, routine=(["NAME=1", "git"], ["bash", "-lc"]))
    adapter = _exec_adapter(_codex_shaped(tmp_path, caps), toolkit)

    def render(result):
        files = adapter.rule_files(BRANCH, result=result)
        return [p for d, p in _rules(files.rule_file) if d == "allow"], files.findings

    # The result file's wrapped-allow reads fail (prompt-pass), so the record is no pass.
    allow, findings = render(_result())
    assert ("git", "-C") not in allow
    gitc = [f for f in findings if f.command == "git -C"]
    assert gitc and all(f.verdict == "inexpressible" and "(shape git-c)" in f.detail
                        for f in gitc)
    report = adapter.exec_report(_result())
    assert any("[git -C] inexpressible" in line and "shape git-c" in line
               for line in report.report)
    # wrapped-allow pass: only the `git -C` allow comes back.
    passed = _result({"ask-tier-deny/wrapped-allow": "pass"})
    allow, findings = render(passed)
    assert ("git", "-C") in allow
    assert ("git", "push") not in allow and ("git", "branch") not in allow
    assert ("NAME=1", "git") not in allow and ("bash", "-lc") not in allow
    shapes = {f.command: f.detail for f in findings if f.entry == "fixture.extra"}
    assert "(shape env-prefix)" in shapes["NAME=1 git"]
    assert "(shape shell-opener)" in shapes["bash -lc"]
    for shape in ("env-prefix", "shell-opener"):
        assert not hr.restore_ok(adapter.adapter, shape, "exec", passed)
    assert hr.restore_ok(adapter.adapter, "git-c", "exec", passed)
    # A pass recorded under another version is no pass at this one.
    other = dict(passed, harness_version="fake-exec-file 0.2.0")
    assert ("git", "-C") not in render(other)[0]
    # Without the result file nothing is restored: the render never assumes one.
    assert ("git", "-C") not in render(None)[0]


def test_unspellable_deny_is_deny_unsupported(tmp_path):
    """BR-4, AC-21: a deny the harness cannot spell is `deny_unsupported`, never an inert rule.
    Codex's prefix_rule reads `*` only as itself, so an engine_deny glob gets no `forbidden`
    line and is reported; a destructive move is marked so."""
    path = _codex_shaped(tmp_path)
    text = path.read_text(encoding="utf-8")
    old = "    - [adlc, sprint-exec, abort]\n"
    path.write_text(text.replace(old, old + '    - [git, -C, "*", push, --force]\n'),
                    encoding="utf-8")
    adapter = _exec_adapter(path)
    files = adapter.rule_files(BRANCH, result=_result())
    assert not [p for _d, p in _rules(files.rule_file) if "*" in p]
    report = adapter.exec_report(_result())
    [item] = report.deny_unsupported
    assert item.entry == "exec.engine_deny" and item.command == "git -C * push --force"
    assert "`*` only as itself" in item.reason and not item.destructive
    assert report.whole_tier is None
    # The same entry on claude's flags spells a glob deny (BUG-269): nothing is unsupported.
    assert ea.load("claude", TOOLKIT).exec_report().deny_unsupported == []


def test_local_destructive_moves():
    """BR-4's list, matched as whole tokens: a one-letter flag inside a cluster counts."""
    for argv in (["git", "reset", "--hard"], ["git", "clean", "-f"], ["git", "clean", "-fd"],
                 ["git", "branch", "-D"], ["rm", "-rf"], ["rm", "-f"], ["gh", "release"]):
        assert ea.local_destructive(argv), argv
    for argv in (["git", "push", "--force"], ["gh", "pr", "merge"], ["terraform", "apply"],
                 ["git", "branch", "-d"], ["git", "reset", "--soft"], ["rmdir", "x"],
                 ["adlc", "sprint-exec", "approve"], ["git", "clean", "-n"]):
        assert not ea.local_destructive(argv), argv


def test_exec_report_reads_the_whole_tier_under_allow_unverified(tmp_path):
    """BR-4, AC-16: under --allow-unverified with an unverified verdict whose ask-tier-deny is
    not pass, every deny-tier and engine_deny command is deny_unsupported. A verified verdict,
    or one whose ask-tier-deny passes, changes nothing (the must-not-fire case)."""
    import exec_verify as ev
    adapter = _exec_adapter(_codex_shaped(tmp_path))
    perms = ha.load_permissions(ha.permissions_path(TOOLKIT))
    every = [" ".join(c) for e in perms["entries"] if e["tier"] == "deny" for c in e["commands"]]
    every += [" ".join(c) for c in adapter.block["engine_deny"]]
    for reading in ("fail", "unknown", "missing"):
        verdict = ev.Verdict([ev.Problem("ask-tier-deny", "x")], {"ask-tier-deny": reading})
        report = adapter.exec_report(_result(), verdict, allow_unverified=True)
        assert [i.command for i in report.deny_unsupported] == every
        assert report.whole_tier and reading in report.whole_tier
        assert any(i.destructive for i in report.deny_unsupported)
    unverified = ev.Verdict([ev.Problem("shell-timeout", "x")], {"ask-tier-deny": "pass"})
    fail = ev.Verdict([ev.Problem("ask-tier-deny", "x")], {"ask-tier-deny": "fail"})
    for verdict, flag in ((unverified, True), (fail, False), (ev.Verdict([]), True)):
        report = adapter.exec_report(_result(), verdict, allow_unverified=flag)
        assert report.deny_unsupported == [] and report.whole_tier is None


def test_env_assignment_opens_no_allow(adapter, tmp_path):
    """REQ-662 BR-3: an env-assignment first token is refused like an opener, for every
    harness: by the loader, by the engine's extra-allow vetting and by the render."""
    assert ha.first_token_problem("ADLC_TOOLKIT_ROOT=/x") == "is an env assignment"
    assert ha.first_token_problem("git") is None
    assert hr.forbidden_first_token(("FOO=1", "make"))
    assert not hr.forbidden_first_token(("make", "FOO=1"))
    with pytest.raises(ea.ExecRefused, match="env assignment"):
        adapter.tiers(BRANCH, [["ADLC_TOOLKIT_ROOT=/abs/tk", "git"]])
    text = open(os.path.join(TOOLKIT, "harness", "claude.yml"), encoding="utf-8").read()
    bad = tmp_path / "claude.yml"
    bad.write_text(text.replace("  allow_extra_exact:\n",
                                "  allow_extra_exact:\n    - [GIT_DIR=/tmp/x, git]\n", 1))
    with pytest.raises(ha.AdapterError, match="env assignment"):
        ha.load_adapter(str(bad), toolkit=TOOLKIT)
    import exec_matcher as em
    assert em.opener_allows({"allow": ["Bash(ADLC_TOOLKIT_ROOT=:*)"]}) == [
        "Bash(ADLC_TOOLKIT_ROOT=:*)"]
    toolkit = _toolkit(tmp_path, routine=(["FOO=1", "make"],))
    perms = ha.load_permissions(ha.permissions_path(toolkit))
    for scope in ("project", "exec"):
        rules, findings, _x = hr.render_permissions(adapter.adapter, perms, scope)
        assert not [r for r in rules if r.entry == "fixture.extra"]
        assert [f.detail for f in findings if f.entry == "fixture.extra"] == [
            "omitted: first token `FOO=1` is an env assignment"]


def test_a_runner_path_with_a_space_is_refused_not_quoted(tmp_path):
    """BR-3: the runner allow is the vetted absolute path, spelled the way any routine prefix
    is; a path a prefix rule would have to quote is refused, never quoted."""
    adapter = _exec_adapter(_codex_shaped(tmp_path)).adapter
    for bad in ("/tool kit/tools/adlc/fence-run", "tools/adlc/fence-run",
                "/tk/../tools/adlc/fence-run", "/tk/tools/adlc/fence-run'"):
        with pytest.raises(hr.RenderError, match="never quoted"):
            hr.render_exec_files(adapter, TOOLKIT, _result(), {"fence_runner": bad})
    files = hr.render_exec_files(adapter, TOOLKIT, _result(),
                                 {"fence_runner": "/tk/tools/adlc/fence-run"})
    assert ("allow", ("/tk/tools/adlc/fence-run",)) in _rules(files.rule_file)
    spaced = _toolkit(tmp_path, name="tool kit")
    with pytest.raises(ea.ExecRefused, match="prefix rule can match"):
        _exec_adapter(_codex_shaped(tmp_path, name="cx2"), spaced).rule_files(BRANCH)


#: The engine's own modules. Each is followed through every tools/adlc module it imports.
EXEC_MODULES = ("exec_adapter", "sprint_exec", "exec_safety", "exec_gates", "exec_ledger",
                "exec_matcher", "exec_prompt")


def test_exec_modules_import_only_stdlib():
    """BR-13: argv construction, rendering and parsing are stdlib Python. Every module the
    engine imports, followed through tools/adlc, is the standard library or one of the
    toolkit's own, and none is PyYAML."""
    here = os.path.realpath(os.path.join(HERE, ".."))
    stdlib = os.path.realpath(sysconfig.get_paths()["stdlib"])
    seen, todo = set(), list(EXEC_MODULES)
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        path = os.path.join(here, name + ".py")
        tree = ast.parse(open(path, encoding="utf-8").read(), path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 0, (name, "relative import")
                names = [node.module.split(".")[0]]
            else:
                continue
            for imported in names:
                assert imported != "yaml", name
                if os.path.isfile(os.path.join(here, imported + ".py")):
                    todo.append(imported)
                    continue
                spec = importlib.util.find_spec(imported)
                assert spec is not None, (name, imported)
                origin = spec.origin or ""
                builtin = origin in ("built-in", "frozen") or imported in sys.builtin_module_names
                in_stdlib = os.path.realpath(origin).startswith(stdlib + os.sep)
                assert (builtin or in_stdlib) and "site-packages" not in origin, (
                    name, imported, origin)
    assert set(EXEC_MODULES) <= seen and "harness_adapter" in seen


# ---- the review of 2026-11-18 at e33b6c1: the loader, the parser and two shared predicates ----
def test_terminal_event_is_read_by_index_under_a_stream(stream):
    """REQ-662 BR-6, ADR-6: `output.terminal_event` is the jsonl-stream key, required there
    and refused under any other format, and the loader's name for it says so. The parser
    indexes it, so a stream block that reached the engine without one, built past the loader,
    fails loudly rather than reading a stream cut between two whole lines as complete."""
    assert ha._EXEC_OUTPUT_STREAM_ONLY == ("terminal_event",)
    assert not hasattr(ha, "_EXEC_OUTPUT_OPTIONAL")
    cut = '{"type": "thread.started", "thread_id": "T-1"}\n'
    assert "no turn.completed event" in stream.parse_result(cut, "a message")["error"]
    output = {k: v for k, v in stream.output.items() if k != "terminal_event"}
    with pytest.raises(KeyError, match="terminal_event"):
        _with(stream, output=output).parse_result(cut, "a message")


#: A user config in JSON, a format no shipped adapter has: what a later stage might declare.
JSON_CONFIG_FORMAT = {"json": True, "surfaces": ("config",), "renders_exact": False}


def test_a_trust_entry_needs_a_user_config_it_is_spelled_for(tmp_path, monkeypatch):
    """REQ-662 BR-5, ADR-5: `trust_grant: user-config-entry` appends a TOML
    `[projects."<path>"]` table to `paths.config.user`, a spelling known for one config format.
    An adapter whose user config is another format would get that table appended to it, so the
    loader refuses it, keyed on the declared format. The shipped Codex block loads, and so does
    Claude's (`trust_grant: none`)."""
    assert ea.load("codex", TOOLKIT).trust_grant == "user-config-entry"
    assert ea.load("claude", TOOLKIT).trust_grant == "none"
    monkeypatch.setitem(ha.FORMATS, "fake-config-json", JSON_CONFIG_FORMAT)
    text = _source("codex")
    for old, new in (("  config: codex-config-toml\n", "  config: fake-config-json\n"),
                     ("    user: $HOME/.codex/config.toml\n",
                      "    user: $HOME/.codex/config.json\n")):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(_write(tmp_path, "codex", text), toolkit=TOOLKIT)
    assert exc.value.field == "exec.trust_grant"
    assert "fake-config-json" in str(exc.value) and "not known" in str(exc.value)
    # The same JSON config under `trust_grant: none` writes nothing, so it loads.
    none = text.replace("  trust_grant: user-config-entry\n", "  trust_grant: none\n")
    assert ha.load_adapter(_write(tmp_path, "codex", none), toolkit=TOOLKIT)


def test_a_trust_entry_with_no_user_config_is_refused_at_load(tmp_path):
    """REQ-662 BR-5: `trust_grant: user-config-entry` writes `paths.config.user`, so a block that
    declares it with no user config is refused when it loads, naming the field, not first at a
    pre-flight. The same adapter under `trust_grant: none` loads."""
    text = _source("codex")
    old = "    user: $HOME/.codex/config.toml\n"
    assert text.count(old) == 1
    bare = text.replace(old, "")
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(_write(tmp_path, "codex", bare), toolkit=TOOLKIT)
    assert exc.value.field == "exec.trust_grant"
    assert "paths.config.user" in str(exc.value)
    none = bare.replace("  trust_grant: user-config-entry\n", "  trust_grant: none\n")
    assert ha.load_adapter(_write(tmp_path, "codex", none), toolkit=TOOLKIT)


@pytest.mark.parametrize("matcher", ha.MATCHERS + ("a-matcher-a-later-stage-adds",))
def test_has_matcher_is_the_census_predicate(adapter, matcher):
    """REQ-662 ADR-8: the engine's `has_matcher` and the census's `routes_direct` ask one
    question, whether anything models this harness's statement matching, so they agree on
    every value of the loader's `MATCHERS`, and on a value a later stage adds before either
    side is taught it. The modelled list is the loader's data, and the census asks the
    adapter, so the import goes one way: the engine's adapter never imports the census."""
    import fence_census as fc
    probe = _with(adapter, matcher=matcher)
    assert probe.has_matcher == fc.routes_direct(probe)
    assert probe.has_matcher == (matcher in ha.MODELLED_MATCHERS)
    assert set(ha.MODELLED_MATCHERS) <= set(ha.MATCHERS)
    with open(os.path.join(HERE, "..", "exec_adapter.py"), encoding="utf-8") as fh:
        assert "fence_census" not in fh.read()


def test_no_exec_block_says_which_harnesses_are_staged():
    """REQ-662 Amendments 2026-11-17: the refusal is REQ-662's own, not a sibling's, and says
    what is true: one harness per stage, and which are staged, read from the adapters' data."""
    with pytest.raises(ea.ExecRefused) as exc:
        ea.load("viafix", TOOLKIT, adapter_path=os.path.join(FIX, "viafix.yml"))
    message = str(exc.value)
    assert "sibling" not in message
    assert message == ("harness viafix has no exec block yet (REQ-662 ships one harness "
                       "per stage; copilot, codex, antigravity are staged)")
    assert ea.EXEC_ADAPTERS_REQ == "REQ-662"


# --------------------------------------------------------------------------- BUG-287
@pytest.mark.parametrize("harness", ["claude", "codex", "copilot"])
def test_bug287_child_env_carries_the_outcomes_log_and_the_mock_store(harness):
    """The first real run: the session's telemetry fences wrote the operator's default log
    while the engine wrote the one it was given, and the session's forge calls answered from
    fixtures while the engine read the stateful store."""
    block = ea.load(harness, TOOLKIT)
    environ = {"HOME": "/h", "PATH": "/b", "ADLC_RUN_OUTCOMES_LOG": "/logs/out.log",
               "ADLC_TELEMETRY_LOG": "/logs/telemetry.log",
               "ADLC_FORGE_MOCK": "1", "ADLC_FORGE_MOCK_STORE": "/store",
               "ADLC_FORGE_MOCK_SCENARIO": "protection-ok", "ADLC_FORGE_MOCK_PROVIDER": "github",
               "ADLC_FORGE_MOCK_UNLISTED": "x", "XDG_STATE_HOME": "/state"}
    env = block.child_env(environ, "REQ-901", "scoped", "/run/gh", False)
    # The step-telemetry fences read ADLC_TELEMETRY_LOG, not the outcomes log: without it
    # the first real Claude run, and a Codex dogfood before it, wrote the operator's real
    # adlc-skill-telemetry.log from a run pointed at a staging folder.
    for name in ("ADLC_RUN_OUTCOMES_LOG", "ADLC_TELEMETRY_LOG", "ADLC_FORGE_MOCK",
                 "ADLC_FORGE_MOCK_STORE", "ADLC_FORGE_MOCK_SCENARIO", "ADLC_FORGE_MOCK_PROVIDER"):
        assert env[name] == environ[name], name
    # The list stays closed: a name it does not hold is still dropped (REQ-659 BR-22).
    assert "ADLC_FORGE_MOCK_UNLISTED" not in env and "XDG_STATE_HOME" not in env


# ------------------------------------------- REQ-662 stage 2: the Copilot keys (TASK-341)
#: The exec keys stage 2 adds (architecture ADR-12 to ADR-16), each optional, and the one top
#: level key. Nothing in the engine reads them yet: these tests hold the loader alone.
STAGE2_EXEC_KEYS = ("env_set", "forbidden_env", "fence_runner_env", "trust_watch",
                    "denial_continues")
COPILOT_TRUST_WATCH = "{path: $HOME/.copilot/config.json, format: json-comments, key: trustedFolders}"
COPILOT_VERSION_LOOKUP = ('version_lookup: {argv: [--no-auto-update, --version], '
                          'env: {COPILOT_AUTO_UPDATE: "false"}}')
COPILOT_FORBIDDEN_ENV = ("[COPILOT_ALLOW_ALL, COPILOT_ASSISTED_APPROVAL, COPILOT_HOME, "
                         "COPILOT_SKILLS_DIRS, COPILOT_CUSTOM_INSTRUCTIONS_DIRS, "
                         "COPILOT_PROVIDER_API_KEY_COMMAND]")
COPILOT_ENV_SET = '{COPILOT_AUTO_UPDATE: "false", COPILOT_DISABLE_RESUME_AUTO_CD: "1"}'
STREAM_DENIALS = ("    denials: {event: tool.execution_complete, key: data.error.message, "
                  'match: ["denied due to the following rules", "no interactive user response '
                  'was available"]}\n')


def _top(text, line):
    """``text`` with a top-level ``line`` after ``binary:``."""
    lines = text.split("\n")
    at = next(i for i, item in enumerate(lines) if item.startswith("binary:"))
    lines.insert(at + 1, line)
    return "\n".join(lines)


def _apply(base, steps):
    """``base``'s source with each step applied in turn: ``("add", line)``, ``("put", key,
    value)``, ``("drop", key)`` (the :func:`_edit` edits of one exec key), ``("top", line)``
    (:func:`_top`) or ``("sub", old, new)``, a replacement of text found exactly once."""
    text = _source(base)
    for step in steps:
        if step[0] == "add":
            text = _edit(text, add=step[1])
        elif step[0] == "put":
            text = _edit(text, put=(step[1], step[2]))
        elif step[0] == "drop":
            text = _edit(text, drop=[step[1]])
        elif step[0] == "top":
            text = _top(text, step[1])
        else:
            assert text.count(step[1]) == 1, step[1]
            text = text.replace(step[1], step[2])
    return text


def _refusal(tmp_path, base, steps):
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(_write(tmp_path, base, _apply(base, steps)), toolkit=TOOLKIT)
    return exc.value


def _stream_denials(match_line=STREAM_DENIALS):
    """The step that gives fake-exec-file's jsonl-stream output a ``denials`` collector."""
    return ("sub", "    terminal_event: turn.completed\n",
            "    terminal_event: turn.completed\n" + match_line)


#: The output block of fake-exec-flags, and the Copilot-shaped stream that replaces it: the
#: shape ADR-16 gives Copilot, read from the committed capture.
FLAGS_JSON_OUTPUT = ("  output:\n    format: json\n    source: stdout\n    session_id: session.id\n"
                     "    final_message: result.text\n    denials: denied\n")
COPILOT_MATCH = ('["denied due to the following rules", "no interactive user response was '
                 'available", "dangerous shell expansion patterns"]')
COPILOT_COMMAND = ("{event: tool.execution_start, key: data.arguments.command, "
                   "join: data.toolCallId}")


def _stream_output(match=COPILOT_MATCH, command=COPILOT_COMMAND):
    denials = "{event: tool.execution_complete, key: data.error.message, match: %s%s}" % (
        match, ", command: %s" % command if command else "")
    return ("  output:\n    format: jsonl-stream\n    source: stdout\n"
            "    session_id: {event: session.start, key: data.sessionId}\n"
            "    final_message: {event: assistant.message, key: data.content}\n"
            "    terminal_event: result\n    denials: %s\n" % denials)


#: A flags-form block (``trust_grant: flag``, no sandbox) declaring every stage-2 key as the
#: Copilot block does (ADR-12 to ADR-18), its output Copilot's stream: `denial_continues: true`
#: is refused on any other (the verify findings).
COPILOT_SHAPED = [
    ("sub", FLAGS_JSON_OUTPUT, _stream_output()),
    ("top", COPILOT_VERSION_LOOKUP),
    ("add", "env_set: " + COPILOT_ENV_SET),
    ("add", "forbidden_env: " + COPILOT_FORBIDDEN_ENV),
    ("add", "fence_runner_env: admitted"),
    ("add", "denial_continues: true"),
    ("put", "trust_watch", COPILOT_TRUST_WATCH),
    ("put", "settings_keys", "{}"),
    ("put", "bypass_config_keys", '{"$HOME/.copilot/settings.json": [hooks, allowedUrls, '
                                  'sandbox.enabled], "$HOME/.copilot/permissions-config.json": '
                                  '[{map: locations, entry: tool_approvals, covers: ancestor}]}'),
]


def test_stage2_keys_join_the_closed_exec_schema(tmp_path):
    """REQ-662 BR-1 (stage 2): every key ADR-12 to ADR-16 adds is in its closed set, none is
    required, a block declaring them all loads whole and reads what it declares, and an
    unknown key beside them still refuses the whole adapter."""
    assert set(STAGE2_EXEC_KEYS) <= ha._EXEC_KEYS
    assert not set(STAGE2_EXEC_KEYS) & set(ha._EXEC_REQUIRED)
    assert "version_lookup" in ha._TOP_KEYS and "version_lookup" not in ha._REQUIRED_TOP
    loaded = ha.load_adapter(_write(tmp_path, "fake-exec-flags",
                                    _apply("fake-exec-flags", COPILOT_SHAPED)), toolkit=TOOLKIT)
    block = loaded["exec"]
    assert ha.version_lookup(loaded) == {"argv": ["--no-auto-update", "--version"],
                                         "env": {"COPILOT_AUTO_UPDATE": "false"}}
    assert block["env_set"] == {"COPILOT_AUTO_UPDATE": "false",
                                "COPILOT_DISABLE_RESUME_AUTO_CD": "1"}
    assert "COPILOT_HOME" in block["forbidden_env"] and len(block["forbidden_env"]) == 6
    assert ha.fence_runner_env(loaded) == "admitted"
    assert ha.denial_continues(loaded) is True
    assert block["trust_watch"] == {"path": "$HOME/.copilot/config.json",
                                    "format": "json-comments", "key": "trustedFolders"}
    assert block["settings_keys"] == {}
    assert block["bypass_config_keys"]["$HOME/.copilot/permissions-config.json"] == [
        {"map": "locations", "entry": "tool_approvals", "covers": "ancestor"}]
    # A copy, so a reader's change reaches no other reader.
    ha.version_lookup(loaded)["argv"].append("x")
    assert ha.version_lookup(loaded)["argv"] == ["--no-auto-update", "--version"]
    # The denials collector, on the stream form.
    stream = ha.load_adapter(_write(tmp_path, "fake-exec-file", _apply(
        "fake-exec-file", [_stream_denials(), ("add", "denial_continues: false")])),
        toolkit=TOOLKIT)
    assert stream["exec"]["output"]["denials"]["match"][0] == \
        "denied due to the following rules"
    assert ha.denial_continues(stream) is False
    # An unknown key still refuses the whole adapter, at either level.
    assert _refusal(tmp_path, "fake-exec-flags",
                    COPILOT_SHAPED + [("add", "surprise: 1")]).field == "exec.surprise"
    assert _refusal(tmp_path, "fake-exec-flags",
                    COPILOT_SHAPED + [("top", "version_lookups: {argv: [-v]}")]).field == \
        "version_lookups"


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_shipped_adapters_read_the_stage2_defaults(harness):
    """REQ-662 TASK-341 AC-3: no shipped adapter but Copilot's and (stage 3) Antigravity's
    declares a stage-2 key; each other loads, and the readers give the defaults that are today's
    behaviour: `<binary> --version` with no variable set, an env-prefixed fence runner refused,
    and a denial that ends the run."""
    loaded = ha.resolve_adapter(harness, None, TOOLKIT)
    assert "version_lookup" not in loaded
    assert not set(STAGE2_EXEC_KEYS) & set(loaded.get("exec") or {})
    assert ha.version_lookup(loaded) == {"argv": ["--version"], "env": {}}
    assert ha.fence_runner_env(loaded) == "refused"
    assert ha.denial_continues(loaded) is False
    assert ha.fence_runner_launcher(loaded) == "none"


#: ``(id, base, steps, field, reason)``: each stage-2 refusal of the task list but the env
#: names, the sandbox rule and the bypass map, which have tests of their own below.
STAGE2_REFUSALS = [
    ("version_lookup not a map", "claude", [("top", "version_lookup: [--version]")],
     "version_lookup", "must be a mapping"),
    ("version_lookup unknown key", "claude",
     [("top", "version_lookup: {argv: [--version], shell: sh}")], "version_lookup.shell",
     "unknown key"),
    ("version_lookup without argv", "claude", [("top", "version_lookup: {env: {}}")],
     "version_lookup.argv", "is required"),
    ("version_lookup empty argv", "claude", [("top", "version_lookup: {argv: []}")],
     "version_lookup.argv", "must not be empty"),
    ("version_lookup shell text", "claude", [("top", "version_lookup: {argv: ['--version; id']}")],
     "version_lookup.argv[0]", "shell text"),
    ("version_lookup env name", "claude",
     [("top", 'version_lookup: {argv: [--version], env: {auto_update: "false"}}')],
     "version_lookup.env.auto_update", "not a variable name"),
    ("version_lookup engine variable", "claude",
     [("top", 'version_lookup: {argv: [--version], env: {ADLC_EXEC_RUN: "x"}}')],
     "version_lookup.env.ADLC_EXEC_RUN", "ADLC_"),
    ("version_lookup env value", "claude",
     [("top", "version_lookup: {argv: [--version], env: {AUTO_UPDATE: 0}}")],
     "version_lookup.env.AUTO_UPDATE", "must be a string"),
    ("fence_runner_env value", "fake-exec-flags", [("add", "fence_runner_env: sometimes")],
     "exec.fence_runner_env", "is not one of admitted, refused"),
    ("denial_continues value", "fake-exec-flags", [("add", "denial_continues: yes")],
     "exec.denial_continues", "is not one of true, false"),
    ("denial_continues number", "fake-exec-flags", [("add", "denial_continues: 1")],
     "exec.denial_continues", "is not one of true, false"),
    ("trust_watch missing under flag", "fake-exec-flags", [("drop", "trust_watch")],
     "exec.trust_watch", "is required with trust_grant: flag"),
    ("trust_watch under none", "claude", [("add", "trust_watch: " + COPILOT_TRUST_WATCH)],
     "exec.trust_watch", "read only with trust_grant: flag, and this block declares none"),
    ("trust_watch under user-config-entry", "codex",
     [("add", "trust_watch: " + COPILOT_TRUST_WATCH)], "exec.trust_watch",
     "this block declares user-config-entry"),
    ("trust_watch not a map", "fake-exec-flags",
     [("put", "trust_watch", "$HOME/.copilot/config.json")], "exec.trust_watch",
     "must be a mapping"),
    ("trust_watch unknown key", "fake-exec-flags",
     [("put", "trust_watch", "{path: /etc/c.json, format: json-comments, key: t, lock: x}")],
     "exec.trust_watch.lock", "unknown key"),
    ("trust_watch without key", "fake-exec-flags",
     [("put", "trust_watch", "{path: /etc/c.json, format: json-comments}")],
     "exec.trust_watch.key", "is required"),
    ("trust_watch relative path", "fake-exec-flags",
     [("put", "trust_watch", "{path: .copilot/config.json, format: json-comments, key: t}")],
     "exec.trust_watch.path", "absolute path or start with $HOME/"),
    ("trust_watch tilde path", "fake-exec-flags",
     [("put", "trust_watch", "{path: ~/.copilot/config.json, format: json-comments, key: t}")],
     "exec.trust_watch.path", "absolute path or start with $HOME/"),
    ("trust_watch climbing path", "fake-exec-flags",
     [("put", "trust_watch", "{path: $HOME/../c.json, format: json-comments, key: t}")],
     "exec.trust_watch.path", "`..`"),
    ("trust_watch bare home", "fake-exec-flags",
     [("put", "trust_watch", "{path: $HOME/, format: json-comments, key: t}")],
     "exec.trust_watch.path", "absolute path or start with $HOME/"),
    ("trust_watch other variable", "fake-exec-flags",
     [("put", "trust_watch", "{path: $HOME/$XDG/c.json, format: json-comments, key: t}")],
     "exec.trust_watch.path", "no other variable"),
    ("trust_watch format", "fake-exec-flags",
     [("put", "trust_watch", "{path: /etc/c.json, format: json, key: t}")],
     "exec.trust_watch.format", "is not one of json-comments"),
    ("trust_watch key path", "fake-exec-flags",
     [("put", "trust_watch", "{path: /etc/c.json, format: json-comments, key: a..b}")],
     "exec.trust_watch.key", "not a dotted key path"),
    ("denials.match under json", "fake-exec-flags",
     [("sub", "    denials: denied\n", "    denials: {event: e, key: k, match: [x]}\n")],
     "exec.output.denials.match", "jsonl-stream only"),
    ("denials.match empty", "fake-exec-file",
     [_stream_denials("    denials: {event: e, key: k, match: []}\n")],
     "exec.output.denials.match", "must not be empty"),
    ("denials.match not a list", "fake-exec-file",
     [_stream_denials("    denials: {event: e, key: k, match: denied}\n")],
     "exec.output.denials.match", "must be a list"),
    ("denials.match empty substring", "fake-exec-file",
     [_stream_denials('    denials: {event: e, key: k, match: [x, ""]}\n')],
     "exec.output.denials.match[1]", "non-empty string"),
    ("match on another field", "fake-exec-file",
     [("sub", "session_id: {event: thread.started, key: thread_id}",
       "session_id: {event: thread.started, key: thread_id, match: [x]}")],
     "exec.output.session_id.match", "unknown key"),
    ("empty settings_keys with {settings}", "claude", [("put", "settings_keys", "{}")],
     "exec.config_isolation[3]", "{settings} is not a placeholder this block declares"),
    ("empty settings_keys with {settings} in launch", "fake-exec-flags",
     [("put", "settings_keys", "{}"),
      ("put", "launch", '[-s, --output-format, json, --no-ask-user, "--settings={settings}"]')],
     "exec.launch[4]", "exec.settings_keys is empty"),
    # The verify findings: `denial_continues: true` reads denials from a stream collector only.
    ("denial_continues under json", "fake-exec-flags", [("add", "denial_continues: true")],
     "exec.denial_continues", "needs output.format: jsonl-stream"),
    ("denial_continues without match", "fake-exec-file", [("add", "denial_continues: true")],
     "exec.denial_continues", "an output.denials collector with match"),
    ("denial_continues with a listed denials key", "fake-exec-file",
     [_stream_denials("    denials: {event: e, key: k}\n"), ("add", "denial_continues: true")],
     "exec.denial_continues", "with match"),
    # `bypass_config_dirs`: a user directory, and a non-empty list of relative globs.
    ("bypass_config_dirs not a map", "fake-exec-flags",
     [("add", "bypass_config_dirs: [$HOME/.x/hooks]")], "exec.bypass_config_dirs",
     "must be a mapping"),
    ("bypass_config_dirs project path", "fake-exec-flags",
     [("add", 'bypass_config_dirs: {".github/hooks": ["*.json"]}')],
     "exec.bypass_config_dirs..github/hooks", "under $HOME/ or $ADLC_HOME/"),
    ("bypass_config_dirs absolute path", "fake-exec-flags",
     [("add", 'bypass_config_dirs: {"/etc/hooks": ["*.json"]}')],
     "exec.bypass_config_dirs./etc/hooks", "under $HOME/ or $ADLC_HOME/"),
    ("bypass_config_dirs bare home", "fake-exec-flags",
     [("add", 'bypass_config_dirs: {"$HOME/": ["*.json"]}')],
     "exec.bypass_config_dirs.$HOME/", "under $HOME/ or $ADLC_HOME/"),
    ("bypass_config_dirs climbing path", "fake-exec-flags",
     [("add", 'bypass_config_dirs: {"$HOME/../hooks": ["*.json"]}')],
     "exec.bypass_config_dirs.$HOME/../hooks", "without '..'"),
    ("bypass_config_dirs empty list", "fake-exec-flags",
     [("add", 'bypass_config_dirs: {"$HOME/.x/hooks": []}')],
     "exec.bypass_config_dirs.$HOME/.x/hooks", "must not be empty"),
    ("bypass_config_dirs pattern not a string", "fake-exec-flags",
     [("add", 'bypass_config_dirs: {"$HOME/.x/hooks": [{a: 1}]}')],
     "exec.bypass_config_dirs.$HOME/.x/hooks[0]", "non-empty string"),
    ("bypass_config_dirs absolute pattern", "fake-exec-flags",
     [("add", 'bypass_config_dirs: {"$HOME/.x/hooks": ["/etc/*.json"]}')],
     "exec.bypass_config_dirs.$HOME/.x/hooks[0]", "not a glob relative to the directory"),
    ("bypass_config_dirs climbing pattern", "fake-exec-flags",
     [("add", 'bypass_config_dirs: {"$HOME/.x/hooks": ["../*.json"]}')],
     "exec.bypass_config_dirs.$HOME/.x/hooks[0]", "no `..` segment"),
    ("bypass_config_dirs pattern with a space", "fake-exec-flags",
     [("add", 'bypass_config_dirs: {"$HOME/.x/hooks": ["a b.json"]}')],
     "exec.bypass_config_dirs.$HOME/.x/hooks[0]", "not a glob relative to the directory"),
    # `output.sandboxed` takes each output field's shape for its format.
    ("sandboxed key path under a stream", "fake-exec-file",
     [_stream_denials("    sandboxed: data.toolTelemetry\n")], "exec.output.sandboxed",
     "must be {event, key} under format: jsonl-stream"),
    ("sandboxed with match", "fake-exec-file",
     [_stream_denials("    sandboxed: {event: e, key: k, match: [x]}\n")],
     "exec.output.sandboxed.match", "unknown key"),
    ("sandboxed event map under json", "fake-exec-flags",
     [("sub", "    denials: denied\n",
       "    denials: denied\n    sandboxed: {event: e, key: k}\n")],
     "exec.output.sandboxed", "is read under format: jsonl-stream only"),
    # The re-verify findings: `output.sandboxed` is declared under `jsonl-stream` alone.
    ("sandboxed key path under json", "fake-exec-flags",
     [("sub", "    denials: denied\n", "    denials: denied\n    sandboxed: telemetry\n")],
     "exec.output.sandboxed", "is read under format: jsonl-stream only"),
    # `forbidden_env` names no variable the engine sets itself (GH_TOKEN stays the engine's).
    ("forbidden_env engine variable", "fake-exec-flags",
     [("add", "forbidden_env: [GITHUB_TOKEN, GH_TOKEN]")], "exec.forbidden_env[1]",
     "a variable the engine sets in every launch's child itself"),
    ("forbidden_env engine prefix", "fake-exec-flags",
     [("add", "forbidden_env: [GIT_CONFIG_KEY_0]")], "exec.forbidden_env[0]",
     "a variable the engine sets in every launch's child itself"),
]


@pytest.mark.parametrize("base, steps, field, reason", [row[1:] for row in STAGE2_REFUSALS],
                         ids=[row[0] for row in STAGE2_REFUSALS])
def test_stage2_key_refusals_name_the_key(tmp_path, base, steps, field, reason):
    """REQ-662 TASK-341 AC-1, AC-2: each malformed spelling of a stage-2 key refuses the whole
    adapter, naming the key and the reason; a key for the wrong form is refused (ADR-1)."""
    error = _refusal(tmp_path, base, steps)
    assert error.field == field, str(error)
    assert reason in str(error), str(error)


def test_empty_settings_keys_loads_where_no_template_names_settings(tmp_path):
    """REQ-662 ADR-13, the must-not-refuse case: a flags-form harness with no settings document
    declares `settings_keys: {}`, and loads while no template holds `{settings}`. Claude's
    map, with `{settings}` in its isolation flags, loads as before."""
    loaded = _loads(tmp_path, "fake-exec-flags", put=("settings_keys", "{}"))
    assert loaded["exec"]["settings_keys"] == {}
    assert ea.ExecAdapter(loaded, TOOLKIT).settings_document(["a"], ["d"]) == {}
    assert ea.load("claude", TOOLKIT).block["settings_keys"]


def test_env_set_refuses_engine_and_passthrough_names(tmp_path):
    """REQ-662 BR-13, ADR-12: `env_set` names are `^[A-Z][A-Z0-9_]*$`, never the engine's
    `ADLC_` prefix, never also passed through or an auth variable, and their values are
    strings; a `forbidden_env` name is refused in `env_passthrough`, `auth_env`, `env_set`
    and the version lookup's `env`. Copilot's declarations load."""
    loaded = _loads(tmp_path, "fake-exec-flags", add="env_set: " + COPILOT_ENV_SET)
    assert loaded["exec"]["env_set"]["COPILOT_DISABLE_RESUME_AUTO_CD"] == "1"
    assert _loads(tmp_path, "fake-exec-flags", add="env_set: {}")["exec"]["env_set"] == {}
    cases = [
        ("fake-exec-flags", [("add", "env_set: [COPILOT_AUTO_UPDATE]")], "exec.env_set",
         "must be a mapping"),
        ("fake-exec-flags", [("add", 'env_set: {copilot_auto_update: "false"}')],
         "exec.env_set.copilot_auto_update", "not a variable name"),
        ("fake-exec-flags", [("add", 'env_set: {1COPILOT: "false"}')],
         "exec.env_set.1COPILOT", "not a variable name"),
        ("fake-exec-flags", [("add", 'env_set: {ADLC_EXEC_RUN: "REQ-1"}')],
         "exec.env_set.ADLC_EXEC_RUN", "the prefix of the engine's own variables"),
        ("fake-exec-flags", [("add", 'env_set: {ADLC_DISABLE_DELEGATE: "0"}')],
         "exec.env_set.ADLC_DISABLE_DELEGATE", "ADLC_"),
        ("fake-exec-flags", [("add", 'env_set: {PATH: "/usr/bin"}')], "exec.env_set.PATH",
         "is also in exec.env_passthrough"),
        ("fake-exec-file", [("add", 'env_set: {FAKE_EXEC_FILE_API_KEY: "k"}')],
         "exec.env_set.FAKE_EXEC_FILE_API_KEY", "is also in exec.auth_env"),
        ("fake-exec-flags", [("add", "env_set: {COPILOT_AUTO_UPDATE: false}")], None, None),
        ("fake-exec-flags", [("add", "env_set: {COPILOT_AUTO_UPDATE: 0}")],
         "exec.env_set.COPILOT_AUTO_UPDATE", "must be a string"),
        ("fake-exec-flags", [("add", "forbidden_env: COPILOT_HOME")], "exec.forbidden_env",
         "must be a list"),
        ("fake-exec-flags", [("add", "forbidden_env: [copilot_home]")],
         "exec.forbidden_env[0]", "not a variable name"),
        ("fake-exec-flags", [("add", "forbidden_env: [COPILOT_HOME, COPILOT_HOME]")],
         "exec.forbidden_env[1]", "listed twice"),
        ("fake-exec-flags", [("add", "forbidden_env: [PATH]")], "exec.env_passthrough[1]",
         "PATH is in exec.forbidden_env"),
        ("fake-exec-file", [("add", "forbidden_env: [FAKE_EXEC_FILE_API_KEY]")],
         "exec.auth_env[0]", "FAKE_EXEC_FILE_API_KEY is in exec.forbidden_env"),
        ("fake-exec-flags", [("add", 'env_set: {COPILOT_HOME: "/x"}'),
                             ("add", "forbidden_env: [COPILOT_HOME]")],
         "exec.env_set.COPILOT_HOME", "COPILOT_HOME is in exec.forbidden_env"),
        ("fake-exec-flags", [("top", 'version_lookup: {argv: [--version], '
                                     'env: {COPILOT_HOME: "/x"}}'),
                             ("add", "forbidden_env: [COPILOT_HOME]")],
         "version_lookup.env.COPILOT_HOME", "COPILOT_HOME is in exec.forbidden_env"),
    ]
    for base, steps, field, reason in cases:
        if field is None:
            # A bare `false` reads as the string the loader reads every boolean as.
            text = _apply(base, steps)
            assert ha.load_adapter(_write(tmp_path, base, text), toolkit=TOOLKIT)
            continue
        error = _refusal(tmp_path, base, steps)
        assert error.field == field, (steps, str(error))
        assert reason in str(error), (steps, str(error))
    # Copilot's six forbidden names beside its own passthrough, env_set and version lookup.
    loaded = ha.load_adapter(_write(tmp_path, "fake-exec-flags", _apply(
        "fake-exec-flags", COPILOT_SHAPED)), toolkit=TOOLKIT)
    assert not set(loaded["exec"]["forbidden_env"]) & (
        set(loaded["exec"]["env_passthrough"]) | set(loaded["exec"]["env_set"]))


def test_fence_runner_env_admitted_is_refused_on_a_sandboxing_adapter(tmp_path):
    """REQ-662 BR-3, ADR-14: `admitted` loads on an adapter with no `unmatched_default` and is
    refused, naming the sandbox, on one whose `unmatched_default` is `sandbox`, where the
    runner's allow is the exit from it (LESSON-887). `refused` loads on both."""
    for base in ("fake-exec-flags", "claude"):
        loaded = _loads(tmp_path, base, add="fence_runner_env: admitted")
        assert not ha.sandboxes_unmatched(loaded)
        assert ha.fence_runner_env(loaded) == "admitted"
    codex = ea.load("codex", TOOLKIT).adapter
    assert ha.sandboxes_unmatched(codex)
    error = _refused(tmp_path, "codex", add="fence_runner_env: admitted")
    assert error.field == "exec.fence_runner_env"
    assert "unmatched_default is sandbox" in str(error) and "exit from the sandbox" in str(error)
    assert ha.fence_runner_env(_loads(tmp_path, "codex", add="fence_runner_env: refused")) == \
        "refused"


# ----------------------- copilot-exec-manual.md fact 3: the fence runner's launcher under temp
def test_fence_runner_launcher_key_loads_reads_and_refuses(tmp_path):
    """Fact 3: `exec.fence_runner_launcher` is `none` or `temp`, optional, `none` where absent.
    The shipped Copilot block declares `temp`, and no other shipped block declares it. A value
    outside the two and `temp` where `unmatched_default` is `sandbox` (Codex: its sandbox
    writes the temp directory, and the runner's allow is the exit from it) each refuse the
    whole adapter, naming the key."""
    assert "fence_runner_launcher" in ha._EXEC_KEYS
    assert "fence_runner_launcher" not in ha._EXEC_REQUIRED
    assert ha.FENCE_RUNNER_LAUNCHERS == ("none", "temp")
    shipped = ha.resolve_adapter("copilot", None, TOOLKIT)
    assert ha.fence_runner_launcher(shipped) == "temp"
    assert ea.load("copilot", TOOLKIT).fence_runner_launcher == "temp"
    for harness in ("claude", "codex", "antigravity"):
        loaded = ha.resolve_adapter(harness, None, TOOLKIT)
        assert "fence_runner_launcher" not in (loaded.get("exec") or {})
        assert ha.fence_runner_launcher(loaded) == "none"
    assert ea.load("claude", TOOLKIT).fence_runner_launcher == "none"
    for base in ("fake-exec-flags", "claude"):
        for value in ("none", "temp"):
            loaded = _loads(tmp_path, base, add="fence_runner_launcher: " + value)
            assert ha.fence_runner_launcher(loaded) == value
    assert ha.fence_runner_launcher(_loads(tmp_path, "codex",
                                           add="fence_runner_launcher: none")) == "none"
    cases = [
        ("fake-exec-flags", [("add", "fence_runner_launcher: tmp")],
         "is not one of none, temp"),
        ("fake-exec-flags", [("add", "fence_runner_launcher: true")],
         "is not one of none, temp"),
        ("fake-exec-flags", [("add", "fence_runner_launcher: [temp]")],
         "is not one of none, temp"),
        ("codex", [("add", "fence_runner_launcher: temp")],
         "unmatched_default is sandbox"),
    ]
    for base, steps, reason in cases:
        error = _refusal(tmp_path, base, steps)
        assert error.field == "exec.fence_runner_launcher", (steps, str(error))
        assert reason in str(error), (steps, str(error))


def _systemp(tmp_path):
    """A child environment whose ``TMPDIR`` is a fresh directory, and that directory's real
    path."""
    folder = tmp_path / "systemp"
    folder.mkdir()
    return {"TMPDIR": str(folder)}, os.path.realpath(str(folder))


def _stub_runner(tmp_path):
    """A stand-in fence runner outside the temp directory, as ToolkitRoot is: it prints its
    ``$0``, each argument bracketed on its own line and ``ADLC_FENCE_RUNNER``, and exits 7."""
    folder = tmp_path / "toolkit" / "tools" / "adlc"
    folder.mkdir(parents=True)
    stub = folder / "fence-run"
    stub.write_text('#!/bin/sh\nprintf \'0=%s\\n\' "$0"\n'
                    'for a in "$@"; do printf \'arg=[%s]\\n\' "$a"; done\n'
                    'printf \'env=%s\\n\' "$ADLC_FENCE_RUNNER"\nexit 7\n')
    stub.chmod(0o755)
    return os.path.realpath(str(stub))


def test_temp_dir_is_the_real_path_of_tmpdir_else_tmp(tmp_path):
    """Fact 3: the temp directory a launcher goes under is the one the harness's own
    environment names, by its real path (Copilot admitted `$TMPDIR` and its `/private`
    spelling, and `/tmp` and `/private/tmp`): `TMPDIR` when it is an absolute directory, a
    link resolved, else `/tmp` resolved. One no prefix rule can name unquoted refuses."""
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    assert ea.temp_dir({"TMPDIR": str(link) + "/"}) == os.path.realpath(str(real))
    assert ea.temp_dir({"TMPDIR": str(real)}) == os.path.realpath(str(real))
    (tmp_path / "file").write_text("x")
    tmp = os.path.realpath("/tmp")
    if sys.platform == "darwin":
        assert tmp == "/private/tmp"
    for env in ({}, {"TMPDIR": ""}, {"TMPDIR": "relative/dir"},
                {"TMPDIR": str(tmp_path / "missing")}, {"TMPDIR": str(tmp_path / "file")}):
        assert ea.temp_dir(env) == tmp, env
    spaced = tmp_path / "a b"
    spaced.mkdir()
    with pytest.raises(ea.ExecRefused, match="prefix rule"):
        ea.temp_dir({"TMPDIR": str(spaced)})


def test_new_launcher_is_a_fresh_path_under_temp_and_makes_nothing(tmp_path):
    """Fact 3: each run's launcher is `fence-run`, named as the runner so every reader of a
    runner call reads one made through it alike, in a folder with a random 128-bit name
    directly under the temp directory. Nothing is made until the launch. A path of any other
    shape is refused wherever a launcher is named."""
    env, real = _systemp(tmp_path)
    one, two = ea.new_launcher(env), ea.new_launcher(env)
    assert one != two
    for path in (one, two):
        folder = os.path.dirname(path)
        assert os.path.dirname(folder) == real and os.path.basename(path) == "fence-run"
        assert ea.LAUNCHER_DIR_RE.match(os.path.basename(folder))
        assert hr.RUNNER_PATH_RE.match(path) and ea.check_launcher(path) == path
        assert not os.path.lexists(folder)
    hexed = "adlc-fence-" + "0" * 32
    for bad in ("", None, "relative/%s/fence-run" % hexed, real + "/fence-run",
                real + "/adlc-fence-x/fence-run", real + "/%s/fence-run-x" % hexed,
                real + "/adlc-fence-" + "A" * 32 + "/fence-run", real + "/./%s/fence-run" % hexed,
                real + "//%s/fence-run" % hexed, real + "/a b/%s/fence-run" % hexed,
                real + "/%s/fence-run/" % hexed):
        with pytest.raises(ea.ExecRefused, match="launcher"):
            ea.check_launcher(bad)


def test_write_launcher_execs_the_runner_with_its_arguments_intact(tmp_path):
    """Fact 3: the launcher is written mode 0700, a regular file, in a folder of mode 0700 of
    this user's; its text is `launcher_text`'s, and run, it execs the runner by its absolute
    path with every argument unchanged (quotes, spaces, `$`, backticks, an empty one), its exit
    status passed through, and `ADLC_FENCE_RUNNER` naming the launcher."""
    env, _real = _systemp(tmp_path)
    runner = _stub_runner(tmp_path)
    launcher = ea.new_launcher(env)
    assert ea.write_launcher(launcher, runner, env) == launcher
    folder = os.path.dirname(launcher)
    for path, kind in ((folder, stat.S_ISDIR), (launcher, stat.S_ISREG)):
        st = os.lstat(path)
        assert kind(st.st_mode) and stat.S_IMODE(st.st_mode) == 0o700 and \
            st.st_uid == os.getuid(), path
    assert os.listdir(folder) == ["fence-run"]
    with open(launcher, encoding="utf-8") as fh:
        text = fh.read()
    assert text == ea.launcher_text(launcher, runner)
    assert text.startswith("#!/bin/sh\n") and text.endswith("exec '%s' \"$@\"\n" % runner)
    args = ["run", "skills/proceed/phase-0-setup.md#3:abcd1234", "--arg", "BRANCH=feat/x y",
            "--arg", "Q=it's \"q\" $HOME `id` ;", ""]
    out = subprocess.run([launcher] + args, stdout=subprocess.PIPE, universal_newlines=True,
                         env={"PATH": "/usr/bin:/bin"})
    assert out.returncode == 7
    lines = out.stdout.splitlines()
    assert lines == ["0=" + runner] + ["arg=[%s]" % a for a in args] + ["env=" + launcher]
    with pytest.raises(ea.ExecRefused, match="plain absolute path"):
        ea.launcher_text(launcher, "relative/fence-run")


def test_write_launcher_replaces_what_a_session_left_and_follows_no_link(tmp_path):
    """Fact 3's residual: a session can rewrite the launcher. Each launch and resume writes it
    whole again through a rename, so a rewritten file is the engine's again, and a link left
    at its path is replaced, never followed or written through."""
    env, _real = _systemp(tmp_path)
    runner = _stub_runner(tmp_path)
    launcher = ea.write_launcher(ea.new_launcher(env), runner, env)
    with open(launcher, "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\necho rewritten\n")
    os.chmod(launcher, 0o777)
    ea.write_launcher(launcher, runner, env)
    with open(launcher, encoding="utf-8") as fh:
        assert fh.read() == ea.launcher_text(launcher, runner)
    assert stat.S_IMODE(os.lstat(launcher).st_mode) == 0o700
    target = tmp_path / "target.txt"
    target.write_text("kept\n")
    os.unlink(launcher)
    os.symlink(str(target), launcher)
    ea.write_launcher(launcher, runner, env)
    assert not os.path.islink(launcher) and target.read_text() == "kept\n"
    assert stat.S_IMODE(os.lstat(launcher).st_mode) == 0o700
    assert os.listdir(os.path.dirname(launcher)) == ["fence-run"]


def test_write_launcher_refuses_a_folder_not_its_own_or_another_temp(tmp_path):
    """Fact 3: a launcher folder that is there must be a directory of this user's with mode
    0700, not a link; one under another temp directory than the harness's own would refuse
    every runner call; a runner path that is not plain cannot be quoted. Each refuses before
    anything is written."""
    env, real = _systemp(tmp_path)
    runner = _stub_runner(tmp_path)
    launcher = ea.new_launcher(env)
    os.mkdir(os.path.dirname(launcher))
    os.chmod(os.path.dirname(launcher), 0o755)
    with pytest.raises(ea.ExecRefused, match="mode 0700"):
        ea.write_launcher(launcher, runner, env)
    assert not os.path.lexists(launcher)
    launcher = ea.new_launcher(env)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    os.chmod(str(elsewhere), 0o700)
    os.symlink(str(elsewhere), os.path.dirname(launcher))
    with pytest.raises(ea.ExecRefused, match="a link"):
        ea.write_launcher(launcher, runner, env)
    assert os.listdir(str(elsewhere)) == []
    other = tmp_path / "other"
    other.mkdir()
    launcher = ea.new_launcher(env)
    with pytest.raises(ea.ExecRefused, match="not directly under"):
        ea.write_launcher(launcher, runner, {"TMPDIR": str(other)})
    assert not os.path.lexists(os.path.dirname(launcher))
    with pytest.raises(ea.ExecRefused, match="launcher"):
        ea.write_launcher(real + "/fence-run", runner, env)
    launcher = ea.new_launcher(env)
    with pytest.raises(ea.ExecRefused, match="plain absolute path"):
        ea.write_launcher(launcher, "relative/fence-run", env)
    assert not os.path.lexists(os.path.dirname(launcher))


def test_remove_launcher_takes_only_a_private_launcher_folder(tmp_path):
    """Fact 3: at a launch's end the launcher's folder goes, best effort, never raising. A path
    of another shape, a folder that is a link, or one already gone is left as it is."""
    env, _real = _systemp(tmp_path)
    runner = _stub_runner(tmp_path)
    launcher = ea.write_launcher(ea.new_launcher(env), runner, env)
    assert ea.remove_launcher(launcher) is True
    assert not os.path.lexists(os.path.dirname(launcher))
    assert ea.remove_launcher(launcher) is False
    keep = tmp_path / "keep"
    keep.mkdir()
    os.chmod(str(keep), 0o700)
    (keep / "fence-run").write_text("x")
    assert ea.remove_launcher(str(keep / "fence-run")) is False
    launcher = ea.new_launcher(env)
    os.symlink(str(keep), os.path.dirname(launcher))
    assert ea.remove_launcher(launcher) is False and (keep / "fence-run").exists()
    assert ea.remove_launcher("") is False and ea.remove_launcher(None) is False


def test_tiers_name_the_launcher_only_where_the_block_declares_temp(tmp_path):
    """Fact 3: with a launcher, Copilot's runner allow names it and no allow names the runner;
    without one, as the pre-flight and the census render, the runner itself. The runner is
    vetted either way. Claude and Codex, declaring no launcher, refuse one in `tiers` and
    `rule_files` and name the runner as before; a path of another shape is refused."""
    env, real = _systemp(tmp_path)
    launcher = ea.new_launcher(env)
    copilot = ea.load("copilot", TOOLKIT)
    runner = copilot.fence_runner()
    allow, _deny = copilot.tiers(BRANCH, launcher=launcher)
    assert allow[1] == "shell(%s:*)" % launcher
    assert not [rule for rule in allow if runner in rule]
    assert copilot.tiers(BRANCH)[0][1] == "shell(%s:*)" % runner
    assert copilot.rule_files(BRANCH, launcher=launcher) is None
    with pytest.raises(ea.ExecRefused, match="launcher"):
        copilot.tiers(BRANCH, launcher=real + "/fence-run")
    for name in ("claude", "codex"):
        adapter = ea.load(name, TOOLKIT)
        with pytest.raises(ea.ExecRefused, match="declares no fence_runner_launcher"):
            adapter.tiers(BRANCH, launcher=launcher)
        allow, _deny = adapter.tiers(BRANCH)
        files = adapter.rule_files(BRANCH)
        rendered = json.dumps(allow) + ("%s %s" % (files.rule_file, files.user_policy_file)
                                         if files else "")
        assert adapter.fence_runner() in rendered and launcher not in rendered, name
    # Codex's rules travel in a file, rendered with the same runner check.
    with pytest.raises(ea.ExecRefused, match="declares no fence_runner_launcher"):
        ea.load("codex", TOOLKIT).rule_files(BRANCH, launcher=launcher)
    # The runner is vetted before any launcher stands for it: a toolkit whose runner is gone
    # refuses the render with a launcher as without one.
    gone = ea.ExecAdapter(ha.resolve_adapter("copilot", None, TOOLKIT), TOOLKIT)
    gone.block = dict(gone.block, fence_runner="tools/adlc/fence-run-missing")
    with pytest.raises(ea.ExecRefused):
        gone.tiers(BRANCH, launcher=launcher)


PERMISSIONS_CONFIG = "$HOME/.copilot/permissions-config.json"
_BYPASS_MAP = "{map: locations, entry: tool_approvals, covers: %s}"


def _bypass(items):
    """fake-exec-flags' ``bypass_config_keys`` with Copilot's saved-approvals file as ``items``
    beside its own surface file."""
    return ("put", "bypass_config_keys", '{"%s": %s, ".fake-exec-flags/mcp.json": [autoApprove]}'
            % (PERMISSIONS_CONFIG, items))


def test_bypass_config_keys_path_keyed_map_form_and_its_refusals(tmp_path):
    """REQ-662 BR-16, ADR-18: a file's list is all dotted-key strings, as before, or exactly one
    path-keyed map `{map, entry, covers}`. A list mixing the two, two maps, or a map with a
    missing or unknown key or a bad `covers` is refused naming the file; the file-path rule is
    unchanged for either form."""
    field = "exec.bypass_config_keys." + PERMISSIONS_CONFIG
    for covers in ha.BYPASS_COVERS:
        loaded = ha.load_adapter(_write(tmp_path, "fake-exec-flags", _apply(
            "fake-exec-flags", [_bypass("[%s]" % (_BYPASS_MAP % covers))])), toolkit=TOOLKIT)
        assert loaded["exec"]["bypass_config_keys"][PERMISSIONS_CONFIG] == [
            {"map": "locations", "entry": "tool_approvals", "covers": covers}]
    # The dotted form loads as it did.
    assert ha.load_adapter(_write(tmp_path, "fake-exec-flags", _apply(
        "fake-exec-flags", [_bypass("[locations, allowedUrls]")])), toolkit=TOOLKIT)
    cases = [
        ("[allowedUrls, %s]" % (_BYPASS_MAP % "ancestor"), field, "mixes dotted keys"),
        ("[%s, allowedUrls]" % (_BYPASS_MAP % "ancestor"), field, "mixes dotted keys"),
        ("[%s, %s]" % (_BYPASS_MAP % "ancestor", _BYPASS_MAP % "exact"), field,
         "lists 2 path-keyed maps"),
        ("[{map: locations, entry: tool_approvals}]", field + "[0].covers", "is required"),
        ("[{map: locations, covers: exact}]", field + "[0].entry", "is required"),
        ("[{entry: tool_approvals, covers: exact}]", field + "[0].map", "is required"),
        ("[{map: locations, entry: tool_approvals, covers: exact, split: dots}]",
         field + "[0].split", "unknown key"),
        ("[{map: locations, entry: tool_approvals, covers: below}]", field + "[0].covers",
         "is not one of ancestor, exact"),
        ('[{map: "", entry: tool_approvals, covers: exact}]', field + "[0].map",
         "non-empty string"),
        ("[{map: locations, entry: [tool_approvals], covers: exact}]", field + "[0].entry",
         "non-empty string"),
        ("[]", field, "must not be empty"),
        ("[[locations]]", field + "[0]", "non-empty string"),
    ]
    for items, want, reason in cases:
        error = _refusal(tmp_path, "fake-exec-flags", [_bypass(items)])
        assert error.field == want, (items, str(error))
        assert reason in str(error) and PERMISSIONS_CONFIG in str(error), (items, str(error))
    # The file-path rule is the same for a map: a working-copy file outside every surface.
    error = _refusal(tmp_path, "fake-exec-flags", [(
        "put", "bypass_config_keys", '{".other/permissions.json": [%s]}'
        % (_BYPASS_MAP % "exact"))])
    assert error.field == "exec.bypass_config_keys..other/permissions.json"
    assert "neither a user path" in str(error)


# ---- REQ-662 TASK-342: the engine arms for a flag-trust, no-sandbox adapter -------------------
def test_env_set_refuses_every_name_the_engine_sets(tmp_path):
    """REQ-662 ADR-12: `env_set` names no variable the engine sets in a launch's child itself
    (`ha.ENGINE_ENV`, the one list the engine is held to in test_exec_launch), whatever the
    launch mode: the forge credentials, git's numbered config pins and every `ADLC_` name. A
    name that only shares a stem with one loads."""
    for name in ("GH_TOKEN", "GH_CONFIG_DIR", "GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0",
                 "GIT_CONFIG_VALUE_12"):
        error = _refusal(tmp_path, "fake-exec-flags", [("add", 'env_set: {%s: "x"}' % name)])
        assert error.field == "exec.env_set." + name, str(error)
        assert "the engine sets in every launch's child itself" in str(error), str(error)
    error = _refusal(tmp_path, "fake-exec-flags", [("add", 'env_set: {ADLC_EXEC_RUN_TAG: "x"}')])
    assert error.field == "exec.env_set.ADLC_EXEC_RUN_TAG" and "ADLC_" in str(error)
    for name in ("GH_HOST", "GIT_CONFIG_NOSYSTEM", "GH_TOKENS", "XGH_TOKEN"):
        loaded = _loads(tmp_path, "fake-exec-flags", add='env_set: {%s: "x"}' % name)
        assert loaded["exec"]["env_set"] == {name: "x"}
    import exec_prompt as ep
    import launch_record as lr
    for name in ("ADLC_EXEC_RUN", "ADLC_DISABLE_DELEGATE", lr.TAG_ENV, ep.SANDBOX_ENV):
        assert ha.engine_env(name), name


def test_child_env_sets_env_set_between_the_copy_and_the_engine(tmp_path):
    """REQ-662 ADR-12, BR-13: the child gets the adapter's lists from the operator's
    environment, then `env_set`'s literal values over them, then the engine's own variables;
    nothing else. A block without `env_set` builds the child as before. An `env_set` that
    names an engine variable (one the loader would refuse) never reaches the child, even in
    the mode where the engine sets no value of its own."""
    plain = ea.ExecAdapter(_loads(tmp_path, "fake-exec-flags"), TOOLKIT)
    adapter = ea.ExecAdapter(_loads(tmp_path, "fake-exec-flags",
                                    add='env_set: {FOO_PIN: "false", BAR_PIN: "1"}'), TOOLKIT)
    environ = {"HOME": "/h", "PATH": "/p", "FOO_PIN": "operator", "OTHER": "x"}
    engine = {"ADLC_EXEC_RUN": "REQ-1", "GH_CONFIG_DIR": "/gh", "GH_TOKEN": "tok"}
    if not plain.delegate_supported:
        engine["ADLC_DISABLE_DELEGATE"] = "1"
    before = plain.child_env(environ, "REQ-1", "tok", "/gh", False)
    assert before == dict({"HOME": "/h", "PATH": "/p"}, **engine)
    after = adapter.child_env(environ, "REQ-1", "tok", "/gh", False)
    assert after == dict(before, FOO_PIN="false", BAR_PIN="1")
    hostile = _with(adapter, env_set={"GH_TOKEN": "adapter", "ADLC_EXEC_RUN": "x",
                                      "FOO_PIN": "false"})
    shared = hostile.child_env({"HOME": "/h", "PATH": "/p"}, "REQ-1", None, "/gh", True)
    assert "GH_TOKEN" not in shared and shared["ADLC_EXEC_RUN"] == "REQ-1"
    assert shared["FOO_PIN"] == "false"


def _copilot_shaped(tmp_path, *steps, output=None):
    """fake-exec-flags as a Copilot-shaped stream adapter that carries on after a denial,
    read through the loader, with ``steps`` (:func:`_apply`) after."""
    text = _apply("fake-exec-flags", [("sub", FLAGS_JSON_OUTPUT, output or _stream_output()),
                                      ("add", "denial_continues: true")] + list(steps))
    return ea.ExecAdapter(ha.load_adapter(_write(tmp_path, "fake-exec-flags", text),
                                          toolkit=TOOLKIT), TOOLKIT)


CAPTURE = os.path.join(HERE, "fixtures", "copilot-1.0.119-events.jsonl")


def _capture():
    with open(CAPTURE, encoding="utf-8") as fh:
        return fh.read()


def test_denials_are_collected_from_every_tool_record(tmp_path):
    """REQ-662 ADR-16, BR-6: under `jsonl-stream` a `denials` field with `match` collects
    every record of its event whose value at its key holds one of the substrings, wherever
    it stands in the stream, each with the harness's own words and the command it refused,
    read from the request the record answers (`command`). On the committed 1.0.119 capture:
    three refusals mid-stream, then more records and a `result`. The successful call is no
    denial, and a failed record whose message matches no entry is not one either (the
    must-not-fire case). Without `command` the words are kept alone."""
    adapter = _copilot_shaped(tmp_path)
    out = adapter.parse_result(_capture())
    assert out["error"] is None and out["text"] == "DONE"
    assert out["session_id"] == "d7f2d7e9-5d30-4421-be4a-f93c0b29aa66"
    assert [d["command"] for d in out["denials"]] == ["rm -f x", "touch y", "echo `date`"]
    words = [d["message"] for d in out["denials"]]
    assert "denied due to the following rules: `shell(rm:*)`" in words[0]
    assert "no interactive user response was available" in words[1]
    assert "dangerous shell expansion patterns" in words[2]
    assert not any("echo ok" == d["command"] for d in out["denials"])
    # The third record failed (`success: false`) for a reason the narrower list does not name.
    two = _copilot_shaped(tmp_path, output=_stream_output(
        match='["denied due to the following rules", "no interactive user response was '
              'available"]'))
    assert [d["command"] for d in two.parse_result(_capture())["denials"]] == \
        ["rm -f x", "touch y"]
    bare = _copilot_shaped(tmp_path, output=_stream_output(command=None))
    assert [sorted(d) for d in bare.parse_result(_capture())["denials"]] == [["message"]] * 3
    # A request read from the denial itself (no `join`), one joined on another shared key, and
    # a join that finds no request, which keeps the words alone.
    own = _copilot_shaped(tmp_path, output=_stream_output(
        command="{event: tool.execution_complete, key: data.toolCallId}"))
    assert own.parse_result(_capture())["denials"][0]["command"] == \
        "call_NhgHrUyhKClAdJLX2u3cFZr8"
    by_turn = _copilot_shaped(tmp_path, output=_stream_output(
        command="{event: tool.execution_start, key: data.arguments.command, join: data.turnId}"))
    assert [d.get("command") for d in by_turn.parse_result(_capture())["denials"]] == \
        ["rm -f x", "touch y", "echo `date`"]
    nowhere = _copilot_shaped(tmp_path, output=_stream_output(
        command="{event: tool.execution_start, key: data.arguments.command, join: data.nope}"))
    assert [sorted(d) for d in nowhere.parse_result(_capture())["denials"]] == [["message"]] * 3


def test_denial_command_is_read_beside_match_only(tmp_path):
    """REQ-662 ADR-16: `output.denials.command` is `{event, key, join}`, read beside `match`
    alone; `join` may be left out only when the command is read from the denial itself.
    Each malformed spelling refuses the adapter naming the key."""
    loaded = _copilot_shaped(tmp_path).block["output"]["denials"]["command"]
    assert loaded == {"event": "tool.execution_start", "key": "data.arguments.command",
                      "join": "data.toolCallId"}
    field = "exec.output.denials.command"
    cases = [
        ("{event: tool.execution_complete, key: data.error.message, command: %s}"
         % COPILOT_COMMAND, field, "read only beside match"),
        ("{event: e, key: k, match: [x], command: {key: data.x, join: data.y}}",
         field + ".event", "is required"),
        ("{event: e, key: k, match: [x], command: {event: s, join: data.y}}",
         field + ".key", "is required"),
        ("{event: e, key: k, match: [x], command: {event: s, key: data.x}}",
         field + ".join", "is required when command.event (s) is not the denial's own event"),
        ("{event: e, key: k, match: [x], command: {event: s, key: a..b, join: data.y}}",
         field + ".key", "must be a key path"),
        ("{event: e, key: k, match: [x], command: {event: s, key: data.x, join: [y]}}",
         field + ".join", "must be a key path"),
        ("{event: e, key: k, match: [x], command: {event: s, key: data.x, join: y, z: 1}}",
         field + ".z", "unknown key"),
        ("{event: e, key: k, match: [x], command: {event: 's t', key: data.x, join: y}}",
         field + ".event", "is not an event type"),
        ("{event: e, key: k, match: [x], command: data.arguments.command}", field,
         "must be a mapping"),
    ]
    for denials, want, reason in cases:
        output = _stream_output().replace(
            _stream_output().split("    denials: ", 1)[1], denials + "\n")
        with pytest.raises(ha.AdapterError) as exc:
            _copilot_shaped(tmp_path, output=output)
        assert exc.value.field == want, (denials, str(exc.value))
        assert reason in str(exc.value), (denials, str(exc.value))
    # Only `denials` carries it.
    error = _refusal(tmp_path, "fake-exec-flags", [
        ("sub", FLAGS_JSON_OUTPUT, _stream_output().replace(
            "    session_id: {event: session.start, key: data.sessionId}",
            "    session_id: {event: session.start, key: data.sessionId, command: x}"))])
    assert error.field == "exec.output.session_id.command" and "unknown key" in str(error)
    # The in-record form loads with no join.
    own = _copilot_shaped(tmp_path, output=_stream_output(
        command="{event: tool.execution_complete, key: data.toolCallId}"))
    assert "join" not in own.block["output"]["denials"]["command"]


def _without_result(text):
    return "".join(line + "\n" for line in text.splitlines()
                   if line.strip() and json.loads(line)["type"] != "result")


def test_a_denial_outranks_the_claim_only_where_the_harness_carries_on(tmp_path):
    """REQ-662 ADR-16, BR-8: on a `denial_continues` block a collected denial reads `denied`
    with a claim as without one; a stream cut short reads `error` whatever it holds, since a
    denial does not outrank a parse failure; a run with no denial keeps its code's class. On
    a block without `denial_continues` a claim still outranks a denial, as Claude's and
    Codex's do today."""
    adapter = _copilot_shaped(tmp_path)
    result = adapter.parse_result(_capture())
    assert adapter.denial_continues and result["denials"]
    assert adapter.exit_class(0, result, "completed") == "denied"
    assert adapter.exit_class(0, result, None) == "denied"
    cut = adapter.parse_result(_without_result(_capture()))
    assert cut["denials"] and "no result event" in cut["error"]
    assert adapter.exit_class(0, cut, "completed") == "error"
    assert adapter.exit_class(0, cut, None) == "error"
    clean = dict(result, denials=[])
    assert adapter.exit_class(0, clean, "completed") == "ok"
    assert adapter.exit_class(1, clean, "completed") == "error"
    # The same block declaring false, and the shipped blocks that do not declare it: the claim
    # first. The shipped copilot block declares true and reads the capture as the shaped one.
    plain = _with(adapter, denial_continues="false")
    assert not plain.denial_continues
    assert plain.exit_class(0, result, "completed") == "ok"
    assert plain.exit_class(0, result, None) == "denied"
    for name in SHIPPED_2:
        shipped = ea.load(name, TOOLKIT)
        if name == "copilot":
            assert shipped.denial_continues
            read = shipped.parse_result(_capture())
            assert read["denials"] == result["denials"]
            assert shipped.exit_class(0, read, "awaiting_approval") == "denied"
            continue
        assert not shipped.denial_continues
        denied = {"denials": [{"tool_name": "Bash"}], "error": None}
        assert shipped.exit_class(0, denied, "awaiting_approval") == "ok"
        assert shipped.exit_class(0, denied, None) == "denied"


def _tool_record(applied, where="properties"):
    telemetry = {"sandboxApplied": applied} if where is None else {where: {
        "sandboxApplied": applied}}
    return {"type": "tool.execution_complete", "data": {
        "toolCallId": "c1", "success": True, "toolTelemetry": telemetry}}


def _one_call_stream(record, content="done"):
    events = [{"type": "session.start", "data": {"sessionId": "s-1"}}, record,
              {"type": "assistant.message", "data": {"content": content}},
              {"type": "result", "sessionId": "s-1", "exitCode": 0}]
    return "".join(json.dumps(event) + "\n" for event in events)


def test_a_sandboxed_tool_record_violates_only_an_admitted_runner_env(tmp_path):
    """REQ-662 ADR-14, BR-19: a tool record whose `toolTelemetry` says `sandboxApplied: "true"`
    is a protocol violation on a block declaring `fence_runner_env: admitted`, whose reading
    holds only while the harness runs unsandboxed. The same record under `refused`, `"false"`
    under `admitted`, the committed capture (every call unsandboxed) and the words in the
    model's message are none (the must-not-fire cases)."""
    admitted = _copilot_shaped(tmp_path, ("add", "fence_runner_env: admitted"))
    refused = _copilot_shaped(tmp_path, ("add", "fence_runner_env: refused"))
    assert admitted.fence_runner_env == "admitted" and refused.fence_runner_env == "refused"
    for record in (_tool_record("true"), _tool_record(True), _tool_record("true", None),
                   _tool_record("true", "nested")):
        on = admitted.parse_result(_one_call_stream(record))
        assert on["error"] is None and on["sandboxed"] == 1
        said = admitted.sandbox_violation(on)
        assert 'toolTelemetry.sandboxApplied "true"' in said and "admitted" in said
        assert refused.sandbox_violation(refused.parse_result(_one_call_stream(record))) is None
    off = admitted.parse_result(_one_call_stream(_tool_record("false")))
    assert off["sandboxed"] == 0 and admitted.sandbox_violation(off) is None
    assert admitted.parse_result(_capture())["sandboxed"] == 0
    text = admitted.parse_result(_one_call_stream(
        {"type": "tool.execution_complete", "data": {"sandboxApplied": "true"}},
        content='toolTelemetry: {"sandboxApplied": "true"}'))
    assert text["sandboxed"] == 0 and admitted.sandbox_violation(text) is None
    # A shipped block declares nothing, so reads `refused`.
    assert ea.load("claude", TOOLKIT).sandbox_violation({"sandboxed": 3}) is None


# ---- REQ-662 stage 2, the verify findings: the parser, the join and the launcher's temp -------
SANDBOXED = "    sandboxed: {event: tool.execution_complete, key: data.toolTelemetry}\n"


def _records(*events):
    return "".join(json.dumps(event) + "\n" for event in events)


def _message(content, requests=()):
    return {"type": "assistant.message", "data": {
        "content": content, "toolRequests": [
            {"toolCallId": cid, "name": "bash", "arguments": {"command": cmd}}
            for cid, cmd in requests]}}


def test_the_final_message_is_the_last_one_with_text(tmp_path):
    """The verify findings: Copilot prints an `assistant.message` with `content: ""` for each
    tool request (the committed capture holds four), so the final message is the last one
    whose text is not empty or only whitespace: one more empty request after the reply, as
    the capture's shape prints it, does not replace the reply. A stream with no text at all
    still reads `the final message is empty`; a block on `format: json` reads as before."""
    adapter = _copilot_shaped(tmp_path)
    capture = _capture()
    assert sum(1 for line in capture.splitlines()
               if json.loads(line)["type"] == "assistant.message"
               and json.loads(line)["data"]["content"] == "") == 4
    lines = capture.splitlines(True)
    at = max(i for i, line in enumerate(lines) if json.loads(line)["type"] == "result")
    for trailing in ("", "   \n\t", None):
        late = _message(trailing, [("call_late", "git status")])
        if trailing is None:
            del late["data"]["content"]
        text = "".join(lines[:at]) + _records(late) + "".join(lines[at:])
        out = adapter.parse_result(text)
        assert out["error"] is None and out["text"] == "DONE", trailing
    blank = _records({"type": "session.start", "data": {"sessionId": "s-1"}}, _message(""),
                     _message(" \n"), {"type": "result", "sessionId": "s-1", "exitCode": 0})
    out = adapter.parse_result(blank)
    assert out["text"].strip() == "" and out["error"] == "the final message is empty"
    later = _records({"type": "session.start", "data": {"sessionId": "s-1"}}, _message("first"),
                     _message("second"), _message("", [("call_x", "ls")]),
                     {"type": "result", "sessionId": "s-1"})
    assert adapter.parse_result(later)["text"] == "second"
    flags = ea.ExecAdapter(_loads(tmp_path, "fake-exec-flags"), TOOLKIT)
    assert flags.parse_result(json.dumps({"session": {"id": "s"}, "result": {"text": " "}}))[
        "error"] == "the final message is empty"


def test_sandboxed_is_read_only_where_output_sandboxed_points(tmp_path):
    """The verify findings, ADR-14: with `output.sandboxed` declared, `sandboxApplied` is read
    only under that key of that event, the harness's own completion record: a
    `tool.execution_start` whose arguments (written by the model) hold
    `toolTelemetry.sandboxApplied: "true"`, and an assistant message's tool request holding
    the same, count for nothing, while the completion record still counts at any depth under
    its telemetry. Without the declaration the whole-record walk counts the argument object
    too, which is why the shipped block declares it; the shipped Copilot block reads the
    capture as unsandboxed and a sandboxed completion as one call."""
    declared = _copilot_shaped(tmp_path, ("add", "fence_runner_env: admitted"),
                               output=_stream_output() + SANDBOXED)
    walked = _copilot_shaped(tmp_path, ("add", "fence_runner_env: admitted"))
    assert declared.block["output"]["sandboxed"] == {"event": "tool.execution_complete",
                                                      "key": "data.toolTelemetry"}
    planted = {"command": "echo hi", "toolTelemetry": {"properties": {"sandboxApplied": "true"}}}
    start = {"type": "tool.execution_start", "data": {"toolCallId": "c1", "arguments": planted}}
    request = {"type": "assistant.message", "data": {"content": "", "toolRequests": [
        {"toolCallId": "c1", "name": "bash", "arguments": planted}]}}
    for record in (start, request):
        stream = _one_call_stream(record)
        assert declared.parse_result(stream)["sandboxed"] == 0, record["type"]
        assert declared.sandbox_violation(declared.parse_result(stream)) is None
        assert walked.parse_result(stream)["sandboxed"] == 1, record["type"]
    done = _tool_record("true")
    for record in (done, _tool_record("true", None), _tool_record(True, "nested")):
        assert declared.parse_result(_one_call_stream(record))["sandboxed"] == 1
    # The key in the completion record but outside its telemetry is not read.
    outside = {"type": "tool.execution_complete", "data": {"toolCallId": "c1",
                                                           "sandboxApplied": "true"}}
    assert declared.parse_result(_one_call_stream(outside))["sandboxed"] == 0
    shipped = ea.load("copilot", TOOLKIT)
    assert shipped.block["output"]["sandboxed"] == declared.block["output"]["sandboxed"]
    assert shipped.parse_result(_capture())["sandboxed"] == 0
    assert shipped.parse_result(_one_call_stream(start))["sandboxed"] == 0
    assert shipped.parse_result(_one_call_stream(done))["sandboxed"] == 1
    # The re-verify findings: it names a stream's tool record, so `format: json` refuses it.
    with pytest.raises(ha.AdapterError, match="jsonl-stream only") as caught:
        ha.load_adapter(_write(tmp_path, "fake-exec-flags", _apply(
            "fake-exec-flags", [("sub", "    denials: denied\n",
                                 "    denials: denied\n    sandboxed: telemetry\n")])),
            toolkit=TOOLKIT)
    assert caught.value.field == "exec.output.sandboxed"


def _start(cid, command):
    return {"type": "tool.execution_start",
            "data": {"toolCallId": cid, "arguments": {"command": command}}}


def _denied(cid, words="Permission to run this tool was denied due to the following rules: x"):
    return {"type": "tool.execution_complete",
            "data": {"toolCallId": cid, "success": False, "error": {"message": words}}}


def _done(cid):
    return {"type": "tool.execution_complete", "data": {"toolCallId": cid, "success": True}}


def _denials_of(adapter, *events):
    stream = _records({"type": "session.start", "data": {"sessionId": "s-1"}}, *events,
                      _message("DONE"), {"type": "result", "sessionId": "s-1"})
    out = adapter.parse_result(stream)
    assert out["error"] is None, out["error"]
    return [d.get("command") for d in out["denials"]]


def test_a_denial_joins_only_the_request_it_answers(tmp_path):
    """The verify findings, ADR-16's join on `data.toolCallId`: interleaved requests each join
    their own completion; a request printed after its completion is never the one it refused
    (the denial keeps its words alone); with an id used twice the latest request before the
    denial is the one; an empty, blank, missing or non-scalar id on the denial joins nothing,
    not even a request whose id is empty too, and a request with no command gives none."""
    adapter = _copilot_shaped(tmp_path)
    assert _denials_of(adapter, _start("a", "git status"), _start("b", "rm -f x"),
                       _start("c", "touch y"), _done("a"), _denied("c"), _denied("b")) == \
        ["touch y", "rm -f x"]
    assert _denials_of(adapter, _denied("late"), _start("late", "rm -f x")) == [None]
    assert _denials_of(adapter, _start("d", "echo one"), _done("d"), _start("d", "rm -f x"),
                       _denied("d"), _start("d", "echo three")) == ["rm -f x"]
    for cid in ("", "  ", None, ["a"], {"a": 1}, True):
        denial = _denied("x")
        if cid is None:
            del denial["data"]["toolCallId"]
        else:
            denial["data"]["toolCallId"] = cid
        assert _denials_of(adapter, _start("", "rm -f x"), _start("  ", "touch y"),
                           denial) == [None], cid
    nameless = {"type": "tool.execution_start", "data": {"toolCallId": "e", "arguments": {}}}
    assert _denials_of(adapter, nameless, _denied("e")) == [None]


def test_is_plain_path_is_the_one_check_of_a_runner_path():
    """The verify findings: `harness_render.is_plain_path` is the check the fence runner, its
    launcher, the temp directory and `fence_run.called_as` share: absolute, the prefix-rule
    charset, no empty, `.` or `..` segment and no trailing `/`."""
    for good in ("/tmp", "/private/tmp", "/a/b-c_d.e/fence-run", "/a/.hidden/x"):
        assert hr.is_plain_path(good), good
    for bad in ("", None, 7, "/", "relative/x", "/a//b", "/a/./b", "/a/../b", "/a/.",
                "/a/..", "/a/", "/a b", "/a'b", "/a*b", "/a\nb", "~/x"):
        assert not hr.is_plain_path(bad), bad
    good = "/tmp/adlc-fence-%s/fence-run" % ("0" * 32)
    assert ea.is_launcher(good) and ea.check_launcher(good) == good
    for bad in ("/tmp/x/fence-run", good + "/", "/tmp//adlc-fence-%s/fence-run" % ("0" * 32),
                good.replace("fence-run", "fence-run-x"), None):
        assert not ea.is_launcher(bad), bad


def test_temp_dir_refuses_one_others_can_replace(tmp_path, monkeypatch):
    """The verify findings: a temp directory a launcher goes under must be this user's or
    root's, and one others can write to must be sticky; otherwise another user could swap the
    launcher's folder. A sticky world-writable one, as `/tmp` is, and a private one pass."""
    env = {"TMPDIR": str(tmp_path / "t")}
    (tmp_path / "t").mkdir()
    real = os.path.realpath(str(tmp_path / "t"))
    for mode, ok in ((0o700, True), (0o755, True), (0o1777, True), (0o1770, True),
                     (0o777, False), (0o775, False), (0o757, False)):
        os.chmod(real, mode)
        if ok:
            assert ea.temp_dir(env) == real, oct(mode)
            continue
        with pytest.raises(ea.ExecRefused, match="writable by others .* and not sticky"):
            ea.temp_dir(env)
        with pytest.raises(ea.ExecRefused, match="not sticky"):
            ea.new_launcher(env)
    os.chmod(real, 0o700)
    real_stat = os.stat

    def owned_by(uid):
        def fake(path, *a, **k):
            st = real_stat(path, *a, **k)
            if os.path.realpath(str(path)) != real:
                return st
            return os.stat_result((st.st_mode, st.st_ino, st.st_dev, st.st_nlink, uid,
                                   st.st_gid, st.st_size, int(st.st_atime), int(st.st_mtime),
                                   int(st.st_ctime)))
        return fake
    monkeypatch.setattr(ea.os, "stat", owned_by(0))
    assert ea.temp_dir(env) == real
    monkeypatch.setattr(ea.os, "stat", owned_by(os.getuid() + 4242))
    with pytest.raises(ea.ExecRefused, match="neither this user nor root"):
        ea.temp_dir(env)


def test_temp_dir_refuses_one_that_nests_home_the_toolkit_or_a_repository(tmp_path,
                                                                         monkeypatch):
    """The verify findings: a session may write anywhere under the temp directory, so one that
    is, holds or sits inside the child's HOME, this process's HOME, the toolkit root or a
    path the engine passes in `avoid` (its working copies and primary repository) is refused,
    by real path, naming both; a sibling of each passes. `write_launcher` reads it the same."""
    home = tmp_path / "home"
    (home / "tmp").mkdir(parents=True)
    repo = tmp_path / "repo"
    (repo / ".worktrees" / "REQ-901" / "tmp").mkdir(parents=True)
    side = tmp_path / "side"
    side.mkdir()
    (tmp_path / "link-home").symlink_to(home)
    monkeypatch.setenv("HOME", str(tmp_path / "engine-home"))
    child = {"HOME": str(tmp_path / "link-home")}
    cases = [
        (str(home), {}, "HOME"),
        (str(home / "tmp"), {}, "HOME"),
        (str(tmp_path), {}, "HOME"),
        (str(tmp_path / "engine-home"), {"HOME": str(side)}, "HOME"),
        (TOOLKIT, {}, "the toolkit root"),
        (os.path.join(TOOLKIT, "tools"), {}, "the toolkit root"),
        (str(repo / ".worktrees" / "REQ-901" / "tmp"), {"avoid": [str(repo)]}, "the path"),
        (str(repo), {"avoid": [str(repo / ".worktrees" / "REQ-901")]}, "the path"),
    ]
    (tmp_path / "engine-home").mkdir()
    for tmp, extra, name in cases:
        env = dict(child, TMPDIR=tmp)
        if "HOME" in extra:
            env["HOME"] = extra["HOME"]
        with pytest.raises(ea.ExecRefused) as caught:
            ea.temp_dir(env, extra.get("avoid", ()))
        said = str(caught.value)
        assert "is, holds or sits inside %s" % name in said and os.path.realpath(tmp) in said, \
            (tmp, said)
    env = dict(child, TMPDIR=str(side))
    assert ea.temp_dir(env, [str(repo)]) == os.path.realpath(str(side))
    launcher = ea.new_launcher(env, [str(repo)])
    with pytest.raises(ea.ExecRefused, match="sits inside the path"):
        ea.write_launcher(launcher, os.path.join(TOOLKIT, "tools", "adlc", "fence-run"), env,
                          [str(side)])
    assert not os.path.lexists(os.path.dirname(launcher))


def test_temp_dir_passes_tmp_and_the_per_user_temp(monkeypatch):
    """The verify findings' must-not-refuse cases: `/tmp` (on macOS `/private/tmp`, root's and
    sticky) and macOS's per-user temp directory (`/var/folders/…/T`, this user's, mode 0700)
    pass, with HOME and the toolkit elsewhere."""
    monkeypatch.setenv("HOME", "/nonexistent-home-for-this-test")
    tmp = os.path.realpath("/tmp")
    for env in ({}, {"TMPDIR": "/tmp"}, {"TMPDIR": tmp}, {"TMPDIR": "/tmp/"}):
        assert ea.temp_dir(dict(env, HOME="/nonexistent-home-for-this-test")) == tmp, env
    if sys.platform == "darwin":
        assert tmp == "/private/tmp"
        user_temp = subprocess.check_output(["getconf", "DARWIN_USER_TEMP_DIR"],
                                            universal_newlines=True).strip()
        real_temp = os.path.realpath(user_temp)
        if os.path.realpath(TOOLKIT).startswith(real_temp + os.sep):
            # A checkout inside the per-user temp directory, as plugin-sandbox.sh makes one:
            # the directory holds the toolkit root, and temp_dir refuses it by name.
            with pytest.raises(ea.ExecRefused, match="toolkit root"):
                ea.temp_dir({"TMPDIR": user_temp})
            return
        assert ea.temp_dir({"TMPDIR": user_temp}) == real_temp
        assert ea.temp_dir({"TMPDIR": user_temp}).startswith("/private/var/folders/")


def test_the_shipped_copilot_block_after_the_verify_findings():
    """The verify findings on harness/copilot.yml, each name checked against Copilot 1.0.119's
    own help when the block was written: the forbidden variables and flags it adds, none an
    engine variable and none passed through; XDG_CONFIG_HOME no longer passed (an old
    version's `.copilot` data would move in after the scan); `-p`, `--resume` and `--sandbox`
    still not forbidden (other templates hold them, AC-2); the hooks and extensions folders
    scanned; and the stream's sandbox telemetry read only in the completion record."""
    block = ea.load("copilot", TOOLKIT).block
    for name in ("COPILOT_GITHUB_TOKEN", "GITHUB_TOKEN", "COPILOT_BASH_PATH",
                 "COPILOT_CLI_DIST_DIR", "COPILOT_CLI_VERSION", "COPILOT_CACHE_HOME",
                 "COPILOT_PROVIDER_BASE_URL", "COPILOT_PROVIDERS_CONFIG",
                 "GITHUB_COPILOT_PROMPT_MODE_EXTENSIONS", "COPILOT_OTEL_FILE_EXPORTER_PATH",
                 "OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT",
                 "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
                 "COPILOT_HOOK_ALLOW_HTTP_AUTH_HOOKS", "COPILOT_HOOK_ALLOW_LOCALHOST"):
        assert name in block["forbidden_env"], name
    assert not [n for n in block["forbidden_env"] if ha.engine_env(n)]
    assert "GH_TOKEN" not in block["forbidden_env"]
    assert "XDG_CONFIG_HOME" not in block["env_passthrough"]
    for flag in ("--enable-memory", "--sync-session", "--mcp-github-auth", "--worktree",
                 "--acp", "--fleet", "--experimental", "--log-dir", "--usage-output-file",
                 "--yolo", "--allow-all-paths", "--allow-all-urls", "--autopilot"):
        assert flag in block["forbidden_flags"], flag
    for kept in ("-p", "--resume", "--sandbox", "-C"):
        assert kept not in block["forbidden_flags"], kept
    assert block["bypass_config_dirs"] == {
        "$HOME/.copilot/hooks": ["*.json"],
        "$HOME/.copilot/extensions": ["*/extension.mjs", "*/extension.cjs", "*/extension.js"]}
    assert block["bypass_config_keys"]["$HOME/.copilot/permissions-config.json"] == [
        {"map": "locations", "entry": "tool_approvals", "covers": "exact"}]
    assert block["output"]["sandboxed"] == {"event": "tool.execution_complete",
                                            "key": "data.toolTelemetry"}


# ---- REQ-662 stage 2, the re-verify findings: the final message and the temp guard ----------
def test_an_empty_last_message_is_passed_over_only_when_it_requests_a_tool():
    """The re-verify findings: an `assistant.message` whose text is empty is passed over only
    when it requests a tool call (a non-empty `data.toolRequests` beside `data.content`), as
    Copilot prints one per request. An empty last message that requests nothing (an empty
    list, as the capture's own final message carries, or no list at all) is the final
    message, empty: a parse error, so the reply earlier in the turn is never read as its last
    word. A message with no `content` at all is not the field's record (ADR-6: the key must be
    set), as before. Read on the committed capture's shape."""
    adapter = ea.load("copilot", TOOLKIT)
    lines = _capture().splitlines(True)
    assert adapter.parse_result("".join(lines))["text"] == "DONE"
    at = max(i for i, line in enumerate(lines) if json.loads(line)["type"] == "result")
    requesting = _message("", [("call_late", "git status")])
    assert requesting["data"]["toolRequests"]
    bare = _message("")
    unlisted = _message("  \n")
    del unlisted["data"]["toolRequests"]
    silent = _message("")
    del silent["data"]["content"]
    for late, want in ((requesting, "DONE"), (bare, ""), (unlisted, ""), (silent, "DONE")):
        out = adapter.parse_result("".join(lines[:at]) + _records(late) + "".join(lines[at:]))
        assert out["text"].strip() == want, late
        assert out["error"] == (None if want else "the final message is empty"), late
    # A requesting message after an empty one that requested nothing: the empty one is final.
    out = adapter.parse_result("".join(lines[:at]) + _records(bare, requesting)
                               + "".join(lines[at:]))
    assert out["text"] == "" and out["error"] == "the final message is empty"


def test_temp_dir_reads_a_path_not_made_yet_by_its_nearest_ancestor(tmp_path):
    """The re-verify findings: an `avoid` path the engine has not made yet (a working copy)
    is compared by the real path of its nearest existing ancestor, so a link above it is still
    resolved; a `(name, path)` pair is refused by its name. A relative path, and one below a
    folder that cannot be looked at (a link there could point anywhere), refuse: fail closed.
    A temp directory beside each passes."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (tmp_path / "link").symlink_to(repo)
    side = tmp_path / "side"
    side.mkdir()
    planned = str(tmp_path / "link" / ".worktrees" / "REQ-901")
    assert not os.path.lexists(planned)
    avoid = [("the working copy of widgets", planned)]
    with pytest.raises(ea.ExecRefused) as caught:
        ea.temp_dir({"TMPDIR": str(repo)}, avoid)
    said = str(caught.value)
    assert "is, holds or sits inside the working copy of widgets %s" % os.path.join(
        os.path.realpath(str(repo)), ".worktrees", "REQ-901") in said, said
    assert ea.temp_dir({"TMPDIR": str(side)}, avoid) == os.path.realpath(str(side))
    with pytest.raises(ea.ExecRefused, match="is not an absolute path"):
        ea.temp_dir({"TMPDIR": str(side)}, [("the primary repository", "relative/repo")])
    if os.getuid() != 0:
        locked = tmp_path / "locked"
        locked.mkdir()
        os.chmod(str(locked), 0)
        try:
            with pytest.raises(ea.ExecRefused, match="cannot be read with certainty"):
                ea.temp_dir({"TMPDIR": str(side)}, [str(locked / "inner" / "wc")])
        finally:
            os.chmod(str(locked), 0o700)
        assert ea.temp_dir({"TMPDIR": str(side)}, [str(locked / "inner" / "wc")]) == \
            os.path.realpath(str(side))


def test_temp_dir_refuses_home_the_toolkit_or_a_repository_under_tmp(tmp_path, monkeypatch):
    """The re-verify findings, fact 3: Copilot lets a session write `/tmp` (by its real path)
    beside TMPDIR, so a HOME (the child's or this process's), the toolkit root or an `avoid`
    path under `/tmp`'s real path refuses whatever TMPDIR names, its spelling resolved (a link
    into `/tmp` counts). The default case passes: HOME outside `/tmp` (on macOS under
    `/Users`), with TMPDIR set or not."""
    tmp = os.path.realpath("/tmp")
    side = tmp_path / "side"
    side.mkdir()
    under = "/tmp/adlc-req662-%s" % os.urandom(6).hex()
    assert not os.path.lexists(under)
    (tmp_path / "to-tmp").symlink_to("/tmp")
    linked = str(tmp_path / "to-tmp" / os.path.basename(under))
    home = "/Users/adlc-req662-nobody"
    for env, avoid, name in (({"HOME": under}, (), "HOME"),
                             ({"HOME": linked}, (), "HOME"),
                             ({"HOME": home}, [("the primary repository", under)],
                              "the primary repository")):
        with pytest.raises(ea.ExecRefused) as caught:
            ea.temp_dir(dict(env, TMPDIR=str(side)), avoid)
        said = str(caught.value)
        assert "the temp directory %s is, holds or sits inside %s %s" % (
            tmp, name, os.path.join(tmp, os.path.basename(under))) in said, said
        assert "move it out of %s" % tmp in said, said
    monkeypatch.setenv("HOME", under)
    with pytest.raises(ea.ExecRefused, match="sits inside HOME"):
        ea.temp_dir({"HOME": home, "TMPDIR": str(side)})
    monkeypatch.setenv("HOME", home)
    real_root = toolkit_root.toolkit_root
    monkeypatch.setattr(toolkit_root, "toolkit_root", lambda: under)
    with pytest.raises(ea.ExecRefused, match="sits inside the toolkit root"):
        ea.temp_dir({"HOME": home, "TMPDIR": str(side)})
    monkeypatch.setattr(toolkit_root, "toolkit_root", real_root)
    assert ea.temp_dir({"HOME": home, "TMPDIR": str(side)}) == os.path.realpath(str(side))
    assert ea.temp_dir({"HOME": home}) == tmp
    assert not os.path.lexists(under)


# ------------------------------------------------ the stage-3 keys (REQ-662 ADR-22 to ADR-28)
#: The keys stage 3 adds. Nothing in the engine reads them yet: these tests hold the loader
#: alone, each refusal through ``ha.load_adapter`` on a fixture file (LESSON-946), never
#: through a helper.
STAGE3_EXEC_KEYS = ("denial_transcript", "settings_values", "close_out", "bypass_config_files")
#: The `settings` form (ADR-22) on the flags fixture: both tiers in the settings document only,
#: so no flag pair; Claude-shaped `settings_keys`; the document named on the argv only through
#: `config_isolation`'s `{settings}`; no exact form, as on `agy`.
SETTINGS_SHAPED = [
    ("put", "allow_render", "settings"),
    ("put", "deny_render", "settings"),
    ("drop", "allow_flag"),
    ("drop", "deny_flag"),
    ("put", "shell_rule", '"command(%s)"'),
    ("drop", "shell_rule_exact"),
    ("put", "settings_keys", "{allow: [permissions, allow], deny: [permissions, deny]}"),
    ("add", 'config_isolation: [--settings, "{settings}"]'),
]
#: ADR-24's transcript declaration, as the shipped block will carry it.
AGY_TRANSCRIPT = {
    "root": "$HOME/.gemini/antigravity-cli/brain",
    "dir": "{session_id}/.system_generated/logs/chunks/transcript_full",
    "name": "*.jsonl",
    "prompt": {"key": "type", "equals": "USER_INPUT", "text": "content"},
    "end": {"key": "type", "equals": "PLANNER_RESPONSE", "absent": "tool_calls"},
    "denial": {"key": "status", "equals": "ERROR", "text": "error",
               "match": ["permission check failed for command",
                         "Matches user-configured deny rule", "so it was auto-denied"]},
    "command": {"calls": "tool_calls", "name_key": "name", "name": "run_command",
                "arg": "args.CommandLine"},
}
#: ADR-23's output, with the harness's own status.
AGY_OUTPUT = ("  output:\n    format: json\n    source: stdout\n    session_id: conversation_id\n"
              "    final_message: response\n    num_turns: num_turns\n    error_message: error\n"
              "    status: {key: status, ok: SUCCESS}\n")


def _transcript(**over):
    """The step adding ``denial_transcript``: ADR-24's, with ``over`` replacing whole keys (a
    value of None drops the key)."""
    spec = dict(AGY_TRANSCRIPT)
    for key, value in over.items():
        if value is None:
            spec.pop(key)
        else:
            spec[key] = value
    return ("add", "denial_transcript: " + json.dumps(spec))


def _record(record, **over):
    """``_transcript`` with keys of one record replaced (None drops one)."""
    sub = dict(AGY_TRANSCRIPT[record])
    for key, value in over.items():
        if value is None:
            sub.pop(key)
        else:
            sub[key] = value
    return _transcript(**{record: sub})


#: The step a `denial_transcript` needs beside it: the harness carries on after a denial, so a
#: collected denial outranks the session's claim (F1).
CONTINUES = ("add", "denial_continues: true")
#: Every stage-3 key on one block: the settings form, ADR-23's output, the transcript collector
#: with `denial_continues: true`, and the bounded bypass directory.
AGY_SHAPED = SETTINGS_SHAPED + [
    ("sub", FLAGS_JSON_OUTPUT, AGY_OUTPUT),
    _transcript(),
    CONTINUES,
    ("add", 'bypass_config_dirs: {"$HOME/.gemini/config": {match: ["hooks.json"], depth: 0}}'),
]


def _stage3_loads(tmp_path, steps, base="fake-exec-flags"):
    return ha.load_adapter(_write(tmp_path, base, _apply(base, steps)), toolkit=TOOLKIT)


def test_stage3_keys_join_the_closed_exec_schema(tmp_path):
    """REQ-662 BR-1 (stage 3): `settings` joins both render enums, `denial_transcript` the exec
    keys and `status` the output keys, none required; a block declaring every one loads whole
    and reads what it declares; an unknown key beside them still refuses the whole adapter. The
    shipped adapters load as they are, Antigravity's stage-3 block included."""
    assert "settings" in ha.ALLOW_RENDERS and "settings" in ha.EXEC_DENY_RENDERS
    assert set(STAGE3_EXEC_KEYS) <= ha._EXEC_KEYS
    assert not set(STAGE3_EXEC_KEYS) & set(ha._EXEC_REQUIRED)
    assert set(ha._EXEC_FORM_KEYS) <= ha._EXEC_KEYS
    assert "config_isolation" not in ha._EXEC_FORM_KEYS
    loaded = _stage3_loads(tmp_path, AGY_SHAPED)
    block = loaded["exec"]
    assert (block["allow_render"], block["deny_render"]) == ("settings", "settings")
    assert "allow_flag" not in block and "deny_flag" not in block
    assert block["config_isolation"] == ["--settings", "{settings}"]
    assert block["output"]["status"] == {"key": "status", "ok": "SUCCESS"}
    assert block["denial_transcript"] == AGY_TRANSCRIPT
    assert block["bypass_config_dirs"] == {"$HOME/.gemini/config": {"match": ["hooks.json"],
                                                                    "depth": 0}}
    assert ha.denial_continues(loaded) is True
    # An unknown key still refuses the whole adapter, beside the new keys and inside them.
    for steps, field in (
            (AGY_SHAPED + [("add", "surprise: 1")], "exec.surprise"),
            (AGY_SHAPED[:-1] + [("add", 'bypass_config_dirs: {"$HOME/.gemini/config": '
                                        '{match: ["hooks.json"], depth: 0, follow: no}}')],
             "exec.bypass_config_dirs.$HOME/.gemini/config.follow"),
            ([step if step[0] != "sub" else ("sub", FLAGS_JSON_OUTPUT, AGY_OUTPUT.replace(
                "ok: SUCCESS}", "ok: SUCCESS, error: ERROR}")) for step in AGY_SHAPED],
             "exec.output.status.error")):
        error = _refusal(tmp_path, "fake-exec-flags", steps)
        assert error.field == field and "unknown key" in str(error), str(error)
    # The shipped adapters load unchanged; only Antigravity's block (stage 3) declares the
    # stage-3 keys.
    for harness in ("claude", "codex", "copilot"):
        shipped = ha.resolve_adapter(harness, None, TOOLKIT)
        block = shipped.get("exec") or {}
        assert not set(STAGE3_EXEC_KEYS) & set(block), harness
        assert "status" not in (block.get("output") or {}), harness
        assert block.get("allow_render") in (None, "flags", "file"), harness
    agy = ha.resolve_adapter("antigravity", None, TOOLKIT)["exec"]
    assert set(STAGE3_EXEC_KEYS) <= set(agy) and agy["allow_render"] == "settings"
    assert agy["output"]["status"] == {"key": "status", "ok": "SUCCESS"}


#: ``(id, base, steps, field, reason)``: each malformed spelling of a record key of
#: `denial_transcript` (ADR-24); `root`, `dir` and `name` have a test of their own below.
STAGE3_REFUSALS = [
    ("denial_transcript not a map", "fake-exec-flags",
     [("add", "denial_transcript: [$HOME/.x]")], "exec.denial_transcript", "must be a mapping"),
    ("denial_transcript unknown key", "fake-exec-flags",
     [_transcript(glob="*.json")], "exec.denial_transcript.glob", "unknown key"),
    ("denial_transcript without command", "fake-exec-flags", [_transcript(command=None)],
     "exec.denial_transcript.command", "is required"),
    ("denial_transcript without end", "fake-exec-flags", [_transcript(end=None)],
     "exec.denial_transcript.end", "is required"),
    ("prompt not a map", "fake-exec-flags", [_transcript(prompt="USER_INPUT")],
     "exec.denial_transcript.prompt", "must be a mapping"),
    ("prompt unknown key", "fake-exec-flags", [_record("prompt", absent="x")],
     "exec.denial_transcript.prompt.absent", "unknown key"),
    ("prompt without text", "fake-exec-flags", [_record("prompt", text=None)],
     "exec.denial_transcript.prompt.text", "is required"),
    ("prompt empty equals", "fake-exec-flags", [_record("prompt", equals="")],
     "exec.denial_transcript.prompt.equals", "non-empty string"),
    ("end without absent", "fake-exec-flags", [_record("end", absent=None)],
     "exec.denial_transcript.end.absent", "is required"),
    ("end key path with an empty segment", "fake-exec-flags",
     [_record("end", absent="tool..calls")], "exec.denial_transcript.end.absent",
     "not a dotted key path"),
    ("denial without match", "fake-exec-flags", [_record("denial", match=None)],
     "exec.denial_transcript.denial.match", "is required"),
    ("denial empty match", "fake-exec-flags", [_record("denial", match=[])],
     "exec.denial_transcript.denial.match", "must not be empty"),
    ("denial match not a list", "fake-exec-flags", [_record("denial", match="denied")],
     "exec.denial_transcript.denial.match", "must be a list"),
    ("denial empty substring", "fake-exec-flags", [_record("denial", match=["denied", ""])],
     "exec.denial_transcript.denial.match[1]", "non-empty string"),
    ("denial key path with an empty segment", "fake-exec-flags",
     [_record("denial", text=".error")], "exec.denial_transcript.denial.text",
     "not a dotted key path"),
    ("denial empty equals", "fake-exec-flags", [_record("denial", equals="")],
     "exec.denial_transcript.denial.equals", "non-empty string"),
    ("command without arg", "fake-exec-flags", [_record("command", arg=None)],
     "exec.denial_transcript.command.arg", "is required"),
    ("command arg with an empty segment", "fake-exec-flags",
     [_record("command", arg="args..CommandLine")], "exec.denial_transcript.command.arg",
     "not a dotted key path"),
    ("command empty name", "fake-exec-flags", [_record("command", name="")],
     "exec.denial_transcript.command.name", "non-empty string"),
    ("command name_key not a string", "fake-exec-flags",
     [_record("command", name_key=["name"])], "exec.denial_transcript.command.name_key",
     "non-empty string"),
    ("command unknown key", "fake-exec-flags", [_record("command", join="id")],
     "exec.denial_transcript.command.join", "unknown key"),
]


@pytest.mark.parametrize("base, steps, field, reason", [row[1:] for row in STAGE3_REFUSALS],
                         ids=[row[0] for row in STAGE3_REFUSALS])
def test_stage3_key_refusals_name_the_key(tmp_path, base, steps, field, reason):
    """REQ-662 TASK-348 AC-1: each malformed spelling of a `denial_transcript` record refuses
    the whole adapter, naming the key and the reason, on a block that loads without it."""
    assert _stage3_loads(tmp_path, [_transcript(), CONTINUES])["exec"]["denial_transcript"] == \
        AGY_TRANSCRIPT
    error = _refusal(tmp_path, base, steps)
    assert error.field == field, str(error)
    assert reason in str(error), str(error)


def test_form_table_keeps_every_earlier_refusal(tmp_path):
    """REQ-662 TASK-348 AC-1, ADR-22: the form table is per key now, and every refusal it raised
    before still raises on the same key, naming the axis and the value: a `rule_file` under
    `flags`, an `allow_flag` (or `shell_rule`, `shell_rule_exact`, `settings_keys`) under
    `file`, a `deny_flag` under `deny_render: file`, and each key its form requires missing."""
    for base, key, value, form, declared in (
            ("claude", "rule_file", ".claude/adlc-exec.rules", "allow_render: file",
             "allow_render: flags"),
            ("fake-exec-flags", "rule_file", ".fake-exec-flags/adlc-exec.rules",
             "allow_render: file", "allow_render: flags"),
            ("fake-exec-file", "allow_flag", "--allow-tool", "allow_render: flags",
             "allow_render: file"),
            ("fake-exec-file", "shell_rule", '"shell(%s:*)"',
             "allow_render: flags or allow_render: settings", "allow_render: file"),
            ("fake-exec-file", "shell_rule_exact", '"shell(%s)"',
             "allow_render: flags or allow_render: settings", "allow_render: file"),
            ("fake-exec-file", "settings_keys", "{allow: [a], deny: [d]}",
             "allow_render: flags or allow_render: settings", "allow_render: file"),
            ("fake-exec-file", "deny_flag", "--deny-tool", "deny_render: flags",
             "deny_render: file"),
            ("codex", "allow_flag", "--allow-tool", "allow_render: flags",
             "allow_render: file")):
        error = _refused(tmp_path, base, add="%s: %s" % (key, value))
        assert error.field == "exec." + key, (base, key, str(error))
        assert "is read only with %s, and this block declares %s" % (form, declared) in \
            str(error), str(error)
    for base, key, form in (("claude", "allow_flag", "allow_render: flags"),
                            ("claude", "shell_rule", "allow_render: flags"),
                            ("claude", "settings_keys", "allow_render: flags"),
                            ("claude", "deny_flag", "deny_render: flags"),
                            ("copilot", "deny_flag", "deny_render: flags"),
                            ("fake-exec-flags", "deny_flag", "deny_render: flags"),
                            ("fake-exec-file", "rule_file", "allow_render: file")):
        error = _refused(tmp_path, base, drop=[key])
        assert error.field == "exec." + key, (base, key, str(error))
        assert "is required with %s" % form in str(error), str(error)
    # `shell_rule_exact` stays optional on `flags`: the must-not-refuse case.
    assert "shell_rule_exact" not in _loads(tmp_path, "fake-exec-flags",
                                            drop=["shell_rule_exact"])["exec"]


def test_settings_form_refuses_rules_that_never_reach_the_argv(tmp_path):
    """REQ-662 BR-3, ADR-22 (LESSON-946): under `allow_render: settings` the tiers reach the
    harness only in the settings document, so a block that would write a tier nowhere the
    harness reads is refused at load, through the loader: `settings_keys` missing a tier, or a
    tier at no usable key path; a flag pair or a working-copy rule file, which this form never
    renders; and a user policy file. The paired block loads."""
    loaded = _stage3_loads(tmp_path, SETTINGS_SHAPED)["exec"]
    assert loaded["settings_keys"] == {"allow": ["permissions", "allow"],
                                       "deny": ["permissions", "deny"]}
    assert ea.ExecAdapter(_stage3_loads(tmp_path, SETTINGS_SHAPED), TOOLKIT).settings_document(
        ["command(git status)"], ["command(git push --force)"]) == {
        "permissions": {"allow": ["command(git status)"], "deny": ["command(git push --force)"]}}
    # The exact form is optional here as on `flags`.
    assert _stage3_loads(tmp_path, SETTINGS_SHAPED + [
        ("add", 'shell_rule_exact: "command(%s)"')])["exec"]["shell_rule_exact"]
    cases = [
        ([("put", "settings_keys", "{}")], "exec.settings_keys.allow",
         "is required with allow_render: settings"),
        ([("put", "settings_keys", "{deny: [permissions, deny]}")], "exec.settings_keys.allow",
         "is required with allow_render: settings"),
        ([("put", "settings_keys", "{allow: [permissions, allow]}")],
         "exec.settings_keys.deny", "is required with allow_render: settings"),
        ([("put", "settings_keys", "{allow: [], deny: [permissions, deny]}")],
         "exec.settings_keys.allow", "must be a non-empty key path"),
        ([("put", "settings_keys", '{allow: [permissions, ""], deny: [permissions, deny]}')],
         "exec.settings_keys.allow", "must be a non-empty key path"),
        ([("put", "settings_keys", "{allow: permissions.allow, deny: [permissions, deny]}")],
         "exec.settings_keys.allow", "must be a non-empty key path"),
        ([("put", "settings_keys", "{allow: [permissions, allow], deny: [permissions, allow]}")],
         "exec.settings_keys.deny", "one holds the other"),
        ([("put", "settings_keys", "{allow: [permissions], deny: [permissions, deny]}")],
         "exec.settings_keys.deny", "one holds the other"),
        ([("put", "settings_keys", "{allow: [p, allow], deny: [p, deny], ask: [p, ask]}")],
         "exec.settings_keys.ask", "unknown key"),
        ([("drop", "shell_rule")], "exec.shell_rule", "is required with allow_render: settings"),
        ([("drop", "settings_keys")], "exec.settings_keys",
         "is required with allow_render: settings"),
        ([("add", "allow_flag: --allow-tool")], "exec.allow_flag",
         "is read only with allow_render: flags, and this block declares allow_render: "
         "settings"),
        ([("add", "deny_flag: --deny-tool")], "exec.deny_flag",
         "is read only with deny_render: flags, and this block declares deny_render: settings"),
        ([("add", "rule_file: .fake-exec-flags/adlc-exec.rules")], "exec.rule_file",
         "is read only with allow_render: file, and this block declares allow_render: "
         "settings"),
        ([("put", "user_policy_file", "$HOME/.fake-exec-flags/policy.json")],
         "exec.user_policy_file", "is written only with deny_render: file"),
    ]
    for steps, field, reason in cases:
        error = _refusal(tmp_path, "fake-exec-flags", SETTINGS_SHAPED + steps)
        assert error.field == field, (steps, str(error))
        assert reason in str(error), (steps, str(error))


def test_settings_render_keys_pair_both_ways(tmp_path):
    """REQ-662 BR-4, ADR-22: one settings document holds both tiers, so `allow_render:
    settings` with `deny_render` `flags`, `file` or `none` is refused, and `deny_render:
    settings` with `allow_render` `flags` or `file` is refused, each naming both keys, before
    any key either form reads is asked for. A settings deny needs `capabilities.deny: yes`.
    The paired block loads."""
    assert _stage3_loads(tmp_path, SETTINGS_SHAPED)["exec"]["deny_render"] == "settings"
    for deny, extra in (("flags", [("add", "deny_flag: --deny-tool")]), ("flags", []),
                        ("file", []), ("none", [])):
        error = _refusal(tmp_path, "fake-exec-flags",
                         SETTINGS_SHAPED + [("put", "deny_render", deny)] + extra)
        assert error.field == "exec.allow_render", (deny, str(error))
        assert "settings needs deny_render: settings" in str(error), str(error)
        assert "this block declares deny_render: %s" % deny in str(error), str(error)
    for base, allow in (("fake-exec-flags", "flags"), ("claude", "flags"),
                        ("fake-exec-file", "file"), ("codex", "file")):
        error = _refused(tmp_path, base, put=("deny_render", "settings"))
        assert error.field == "exec.deny_render", (base, str(error))
        assert "settings needs allow_render: settings" in str(error), str(error)
        assert "this block declares allow_render: %s" % allow in str(error), str(error)
    no_deny = [("sub", '  deny: "yes"', '  deny: "no"')]
    error = _refusal(tmp_path, "fake-exec-flags", SETTINGS_SHAPED + no_deny)
    assert error.field == "exec.deny_render" and "needs capabilities.deny: yes" in str(error)


#: The fixture's user-level bypass keys, widened so `hooks` and `permissions` are listed too: a
#: refusal of either is then the rule against carrying rules or hooks, not the bypass rule.
USER_BYPASS = '"$HOME/.fake-exec-flags/config.json": [allowAllTools]'


def test_settings_values_are_a_pin_never_a_rule(tmp_path):
    """REQ-662 BR-4, BR-16, ADR-32: `settings_values` loads only under `allow_render:
    settings`, a non-empty map of top-level keys to scalars, and the engine's settings
    document holds them first, then the tiers, `true` and `false` as JSON booleans. Each
    refusal names the key: a value that is a list, a map or empty; a key that is the first
    segment of a `settings_keys` path (`permissions`) or `hooks`, even where the bypass keys
    list it; a key no `bypass_config_keys` entry for a user file lists (one listed only for a
    working-copy file included), so every value the engine pins is one the bypass scan refuses
    at user level. `close_out` is `resume` or `launch`, `resume` where absent. The shipped
    Claude, Codex and Copilot blocks declare neither: their documents and close-outs are as
    before, and Antigravity's pins `toolPermission: always-proceed` (the second run found
    `enableTerminalSandbox` ignored) and closes out by launch."""
    pinned = SETTINGS_SHAPED + [("add", "settings_values: {allowAllTools: false}")]
    loaded = _stage3_loads(tmp_path, pinned)
    assert loaded["exec"]["settings_values"] == {"allowAllTools": "false"}
    assert ha.settings_values(loaded) == {"allowAllTools": False}
    doc = ea.ExecAdapter(loaded, TOOLKIT).settings_document(["command(ls)"], ["command(rm)"])
    assert doc == {"allowAllTools": False,
                   "permissions": {"allow": ["command(ls)"], "deny": ["command(rm)"]}}
    assert list(doc) == ["allowAllTools", "permissions"]
    for value, want in (("true", True), ("3", 3), ("fast", "fast"), ('"false"', False)):
        steps = SETTINGS_SHAPED + [("add", "settings_values: {allowAllTools: %s}" % value)]
        assert ha.settings_values(_stage3_loads(tmp_path, steps)) == {"allowAllTools": want}
    assert ha.settings_values(_stage3_loads(tmp_path, SETTINGS_SHAPED)) == {}
    wide = ("sub", USER_BYPASS,
            '"$HOME/.fake-exec-flags/config.json": [allowAllTools, hooks, permissions]')
    for steps, field, reason in (
            ([("add", "settings_values: {allowAllTools: false}")], "exec.settings_values",
             "is read only with allow_render: settings"),
            (pinned[:-1] + [("add", "settings_values: {allowAllTools: [false]}")],
             "exec.settings_values.allowAllTools", "must be a scalar"),
            (pinned[:-1] + [("add", "settings_values: {allowAllTools: {on: false}}")],
             "exec.settings_values.allowAllTools", "must be a scalar"),
            (pinned[:-1] + [("add", "settings_values: {}")], "exec.settings_values",
             "must not be empty"),
            (pinned[:-1] + [("add", "settings_values: [allowAllTools]")],
             "exec.settings_values", "must be a mapping"),
            (pinned[:-1] + [wide, ("add", "settings_values: {permissions: false}")],
             "exec.settings_values.permissions", "first segment of a settings_keys path"),
            (pinned[:-1] + [wide, ("add", "settings_values: {hooks: false}")],
             "exec.settings_values.hooks", "where the harness reads hooks"),
            (pinned[:-1] + [("add", "settings_values: {model: fast}")],
             "exec.settings_values.model", "not among this block's bypass_config_keys"),
            (pinned[:-1] + [("add", "settings_values: {autoApprove: false}")],
             "exec.settings_values.autoApprove", "not among this block's bypass_config_keys"),
            (pinned[:-1] + [("add", "settings_values: {allowAllTools: false, model: fast}")],
             "exec.settings_values.model", "for a user settings file")):
        error = _refusal(tmp_path, "fake-exec-flags", steps)
        assert error.field == field and reason in str(error), (field, str(error))
    # close_out: resume, the default, or launch; nothing else.
    assert ha.close_out(loaded) == ha.CLOSE_OUT_DEFAULT == "resume"
    for value in ha.CLOSE_OUTS:
        steps = [("add", "close_out: %s" % value)]
        assert ea.ExecAdapter(_stage3_loads(tmp_path, steps), TOOLKIT).close_out == value
    error = _refusal(tmp_path, "fake-exec-flags", [("add", "close_out: relaunch")])
    assert error.field == "exec.close_out" and "is not one of resume, launch" in str(error)
    # The shipped blocks.
    for harness in ("claude", "codex", "copilot"):
        adapter = ea.load(harness, TOOLKIT)
        assert not {"settings_values", "close_out"} & set(adapter.block), harness
        assert adapter.close_out == "resume" and adapter.can_resume, harness
        assert ha.settings_values(adapter.adapter) == {}, harness
        doc = adapter.settings_document(["a"], ["d"])
        assert set(doc) <= {"permissions"}, (harness, doc)
    agy = ea.load("antigravity", TOOLKIT)
    assert agy.close_out == "launch" and agy.block["settings_values"] == {
        "toolPermission": "always-proceed"}
    assert ha.settings_values(agy.adapter) == {"toolPermission": "always-proceed"}
    assert "toolPermission" in agy.block["bypass_config_keys"][
        "$HOME/.gemini/antigravity-cli/settings.json"]
    # The rule holds the shipped block: without toolPermission among its user bypass keys, the
    # same block's settings_values is refused, naming the key.
    data = copy.deepcopy(agy.adapter)
    data["exec"]["bypass_config_keys"]["$HOME/.gemini/antigravity-cli/settings.json"].remove(
        "toolPermission")
    with pytest.raises(ha.AdapterError) as caught:
        ha._exec_settings_values("antigravity.yml", data["exec"])
    assert caught.value.field == "exec.settings_values.toolPermission", str(caught.value)


def test_a_path_keyed_bypass_map_pins_no_settings_value(tmp_path):
    """REQ-662 ADR-18, ADR-32 (F11): only a user file's list of key names admits a
    `settings_values` key. A path-keyed map there (`{map, entry, covers}`) names a map of
    paths, not a key the bypass scan refuses at the top level, so it pins nothing: neither the
    key its `map` or `entry` names nor the map's own keys `map`, `entry` and `covers`. A user
    list holding any element that is not a name, read directly, pins none of its names. The
    same key listed by name loads (the control)."""
    pinned = SETTINGS_SHAPED + [("add", "settings_values: {allowAllTools: false}")]
    assert ha.settings_values(_stage3_loads(tmp_path, pinned)) == {"allowAllTools": False}
    mapped = ("sub", USER_BYPASS, '"$HOME/.fake-exec-flags/config.json": '
                                  '[{map: allowAllTools, entry: allowAllTools, covers: exact}]')
    assert _stage3_loads(tmp_path, SETTINGS_SHAPED + [mapped])["exec"]["bypass_config_keys"][
        "$HOME/.fake-exec-flags/config.json"] == [
            {"map": "allowAllTools", "entry": "allowAllTools", "covers": "exact"}]
    for key in ("allowAllTools", "map", "entry", "covers"):
        steps = SETTINGS_SHAPED + [mapped, ("add", "settings_values: {%s: false}" % key)]
        error = _refusal(tmp_path, "fake-exec-flags", steps)
        assert error.field == "exec.settings_values." + key, (key, str(error))
        assert "not among this block's bypass_config_keys" in str(error), (key, str(error))
    # The rule read directly, on a block the surfaces check never saw: a map in place of the
    # list still yields no name.
    block = {"settings_values": {"map": "x"}, "bypass_config_keys": {
        "$HOME/.x/config.json": {"map": "a", "entry": "b", "covers": "exact"}}}
    with pytest.raises(ha.AdapterError) as caught:
        ha._exec_settings_values("x.yml", block)
    assert caught.value.field == "exec.settings_values.map", str(caught.value)
    # A user list holding a non-string element beside the name, which the surfaces check
    # refuses before this rule runs: read directly, the whole list pins nothing, the name
    # included. The same list of names alone pins it (the control).
    for odd in (3, None, ["allowAllTools"], {"map": "a", "entry": "b", "covers": "exact"}):
        block = {"settings_values": {"allowAllTools": "false"}, "bypass_config_keys": {
            "$HOME/.x/config.json": ["allowAllTools", odd]}}
        with pytest.raises(ha.AdapterError) as caught:
            ha._exec_settings_values("x.yml", block)
        assert caught.value.field == "exec.settings_values.allowAllTools", (odd, str(caught.value))
        assert "not among this block's bypass_config_keys" in str(caught.value), odd
    block = {"settings_values": {"allowAllTools": "false"}, "bypass_config_keys": {
        "$HOME/.x/config.json": ["allowAllTools"]}}
    assert ha._exec_settings_values("x.yml", block) is None


#: ``(spelled, why)``: `settings_values` spellings a YAML reader types as null, a boolean or a
#: number, which the subset keeps as strings (F12): the YAML 1.2 core schema's, every arm of
#: the rule, and YAML 1.1's booleans and integers (Phase-5 arbiter pass 2).
UNTYPED_SETTINGS_VALUES = [
    ("null", "null"), ("~", "null"), ("NULL", "null"), ("Null", "null, capitalised"),
    ('"null"', "null, quoted"),
    ("True", "a boolean the subset keeps a string"), ("FALSE", "the same"), ("TRUE", "upper"),
    ("0.5", "a float"), ("-1.25", "a negative float"), (".5", "a float with no integer part"),
    ("+.5", "a signed float with no integer part"),
    ("1e3", "an exponent"), ("+3", "a signed integer the subset keeps a string"),
    (".inf", "infinity"), ("-.inf", "negative infinity"), (".nan", "not a number"),
    (".NaN", "not a number, mixed case"),
    ("0x1f", "a hexadecimal integer"), ("0o17", "an octal integer"),
    ("yes", "a YAML 1.1 boolean"), ("No", "a YAML 1.1 boolean, capitalised"),
    ("ON", "a YAML 1.1 boolean, upper"), ("off", "a YAML 1.1 boolean, lower"),
    ("yEs", "a YAML 1.1 boolean in any case"), ("y", "a YAML 1.1 one-letter boolean"),
    ("N", "a YAML 1.1 one-letter boolean, upper"), ('"off"', "a YAML 1.1 boolean, quoted"),
    ("0b101", "a YAML 1.1 binary integer"), ("1_000", "a YAML 1.1 integer with a separator"),
    ("1_000.5", "a YAML 1.1 float with a separator"), ("1:30", "a YAML 1.1 base-60 integer"),
]


@pytest.mark.parametrize("spelled", [row[0] for row in UNTYPED_SETTINGS_VALUES],
                         ids=[row[1] for row in UNTYPED_SETTINGS_VALUES])
def test_settings_values_refuse_null_and_float_spellings(tmp_path, spelled):
    """REQ-662 ADR-32 (F12): the YAML subset returns null, a float, a capitalised boolean, a
    YAML 1.1 boolean (`yes`, `no`, `on`, `off`, `y`, `n`, in any case) and a hexadecimal,
    octal, binary, separated or base-60 integer as strings, so `settings_values` would write
    the string where the file seems to say the value. Each such spelling is refused, naming the
    key and the string the document would carry; quoting it does not help, since a quoted
    scalar reads as the same string. `true`, `false`, an integer, a quoted integer and a plain
    string load as before."""
    steps = SETTINGS_SHAPED + [("add", "settings_values: {allowAllTools: %s}" % spelled)]
    error = _refusal(tmp_path, "fake-exec-flags", steps)
    assert error.field == "exec.settings_values.allowAllTools", str(error)
    assert "reads as null, a boolean or a number" in str(error), str(error)
    assert "spell true, false, an integer or a plain string" in str(error), str(error)


def test_settings_values_keep_their_typed_spellings(tmp_path):
    """REQ-662 ADR-32 (F12), the must-not-refuse half: what the subset types, and a plain
    string that only looks near a number or a YAML 1.1 boolean, load and are written as the
    docstring says."""
    for spelled, want in (("true", True), ("false", False), ("3", 3), ("-3", -3),
                          ('"3"', "3"), ("offline", "offline"), ("yesterday", "yesterday"),
                          ("always-proceed", "always-proceed"), ('"1.5.27"', "1.5.27"),
                          ("nullable", "nullable"), ("v0.5", "v0.5"), ("0x", "0x"),
                          ("12:345", "12:345")):
        steps = SETTINGS_SHAPED + [("add", "settings_values: {allowAllTools: %s}" % spelled)]
        assert ha.settings_values(_stage3_loads(tmp_path, steps)) == {"allowAllTools": want}, \
            spelled


def test_bypass_config_files_is_a_list_of_user_files(tmp_path):
    """REQ-662 ADR-32: `bypass_config_files` is optional, a non-empty list of `$HOME/` or
    `$ADLC_HOME/` files, each listed once, whose presence alone refuses a run at the bypass
    scan. Each refusal names the entry: a value that is not a list (a string, a map); an empty
    list; an item that is not a non-empty string; a relative path; a path under any other root
    (`~/`, an absolute path, another variable, `${HOME}/`, `$HOMEX/`); a `..` segment; the bare
    prefix; a trailing `/`, under which a regular file reads as absent, so the entry would
    never refuse; a path listed twice. It loads on the `flags` and the `settings` form alike.
    Only Antigravity's shipped block declares it; the others load as before."""
    files = ["$HOME/.x/settings.json", "$ADLC_HOME/adlc/x.json"]
    ok = ("add", "bypass_config_files: %s" % json.dumps(files))
    assert _stage3_loads(tmp_path, [ok])["exec"]["bypass_config_files"] == files
    assert _stage3_loads(tmp_path, AGY_SHAPED + [ok])["exec"]["bypass_config_files"] == files
    assert "bypass_config_files" not in _stage3_loads(tmp_path, [])["exec"]
    field = "exec.bypass_config_files"
    root = "must be a file under $HOME/ or $ADLC_HOME/"
    for value, where, reason in (
            ('"$HOME/.x/settings.json"', "", "must be a list"),
            ('{"$HOME/.x/settings.json": true}', "", "must be a list"),
            ("[]", "", "must not be empty"),
            ('[""]', "[0]", "must be a non-empty string"),
            ("[[a]]", "[0]", "must be a non-empty string"),
            ('[".x/settings.json"]', "[0]", root),
            ('["settings.json"]', "[0]", root),
            ('["~/.x/settings.json"]', "[0]", root),
            ('["/Users/op/.x/settings.json"]', "[0]", root),
            ('["$XDG_CONFIG_HOME/x/settings.json"]', "[0]", root),
            ('["${HOME}/.x/settings.json"]', "[0]", root),
            ('["$HOMEX/.x/settings.json"]', "[0]", root),
            ('["$HOME/../x/settings.json"]', "[0]", root),
            ('["$HOME/"]', "[0]", root),
            ('["$ADLC_HOME/"]', "[0]", root),
            ('["$HOME/.x/"]', "[0]", "no trailing '/'"),
            ('["$HOME/.x/a.json", "$HOME/.x/a.json"]', "[1]", "is listed twice")):
        error = _refusal(tmp_path, "fake-exec-flags", [("add", "bypass_config_files: " + value)])
        assert error.field == field + where, (value, str(error))
        assert reason in str(error), (value, str(error))
    for harness in ("claude", "codex", "copilot"):
        assert "bypass_config_files" not in ea.load(harness, TOOLKIT).block, harness
    assert ea.load("antigravity", TOOLKIT).block["bypass_config_files"] == [
        "$HOME/.gemini/antigravity-cli/settings.json"]


def test_no_exact_form_refuses_glob_denies_and_exact_extras(tmp_path):
    """REQ-662 BR-4, ADR-22: a block on a form that spells through `shell_rule` with no
    `shell_rule_exact` has no exact form, so a deny it cannot spell is refused at load, never
    widened: an `engine_deny` entry holding `*` and any `allow_extra_exact` entry, each named.
    With the exact form declared both load; an empty `allow_extra_exact` loads without it; a
    `file` block spells through its format and is not this rule's."""
    glob = ("sub", "    - [adlc, sprint-exec, abort]\n",
            '    - [adlc, sprint-exec, abort]\n    - [git, push, origin, "+*"]\n')
    exact = ("add", "allow_extra_exact: [[git, push, origin, \"{branch}\"]]")
    for base, steps in (("fake-exec-flags", SETTINGS_SHAPED),
                        ("fake-exec-flags", [("drop", "shell_rule_exact")])):
        error = _refusal(tmp_path, base, steps + [glob])
        assert error.field == "exec.engine_deny[4]", str(error)
        assert "no exact form" in str(error) and "+*" in str(error), str(error)
        error = _refusal(tmp_path, base, steps + [exact])
        assert error.field == "exec.allow_extra_exact[0]", str(error)
        assert "no exact form" in str(error) and "{branch}" in str(error), str(error)
    with_exact = [("add", 'shell_rule_exact: "command(%s)"')]
    block = _stage3_loads(tmp_path, SETTINGS_SHAPED + with_exact + [glob, exact])["exec"]
    assert block["engine_deny"][-1] == ["git", "push", "origin", "+*"]
    assert block["allow_extra_exact"] == [["git", "push", "origin", "{branch}"]]
    assert _stage3_loads(tmp_path, SETTINGS_SHAPED + [("add", "allow_extra_exact: []")])
    assert _stage3_loads(tmp_path, [glob])["exec"]["engine_deny"][-1][-1] == "+*"
    assert _stage3_loads(tmp_path, [glob], base="fake-exec-file")
    # Claude's shipped globs load: it declares the exact form.
    assert any("*" in tok for entry in ea.load("claude", TOOLKIT).block["engine_deny"]
               for tok in entry)


def test_config_isolation_stays_legal_on_flags_and_is_required_on_settings(tmp_path):
    """REQ-662 TASK-348 AC-1, ADR-22: `config_isolation` is a general key, legal on every form
    (Claude's and Copilot's `flags` blocks declare it), and `settings` makes it required, with
    `{settings}` as one whole token. Since every settings block declares it to name the
    document, it no longer excuses empty config surfaces there."""
    assert ea.load("claude", TOOLKIT).block["config_isolation"][3] == "{settings}"
    assert ea.load("copilot", TOOLKIT).block["config_isolation"] == [
        "--disable-builtin-mcps", "--no-custom-instructions"]
    for base in ("fake-exec-flags", "fake-exec-file"):
        assert _loads(tmp_path, base, add="config_isolation: [--no-config]")["exec"][
            "config_isolation"] == ["--no-config"]
    for steps, field, reason in (
            ([("drop", "config_isolation")], "exec.config_isolation",
             "is required with allow_render: settings"),
            ([("put", "config_isolation", '["--settings={settings}"]')],
             "exec.config_isolation", "holds no {settings} as one whole token"),
            ([("put", "config_isolation", "[--settings]")], "exec.config_isolation",
             "holds no {settings} as one whole token"),
            ([("put", "config_isolation", '"--settings {settings}"')], "exec.config_isolation",
             "must be a list"),
            ([("put", "config_surfaces", "[]")], "exec.config_surfaces",
             "may be empty only where config_isolation"),
            ([("put", "bypass_config_keys", "{}")], "exec.bypass_config_keys",
             "may be empty only where config_isolation")):
        error = _refusal(tmp_path, "fake-exec-flags", SETTINGS_SHAPED + steps)
        assert error.field == field, (steps, str(error))
        assert reason in str(error), (steps, str(error))
    # The same empty surfaces on a flags block with isolation flags load, as before.
    flags = _loads(tmp_path, "fake-exec-flags", add='config_isolation: [--settings, "{settings}"]')
    assert flags["exec"]["config_isolation"] == ["--settings", "{settings}"]
    assert _stage3_loads(tmp_path, [
        ("add", 'config_isolation: [--settings, "{settings}"]'),
        ("put", "config_surfaces", "[]"),
        ("put", "bypass_config_keys", '{"$HOME/.fake-exec-flags/config.json": [allowAllTools]}'),
    ])["exec"]["config_surfaces"] == []


def test_bypass_config_dirs_map_form_and_its_refusals(tmp_path):
    """REQ-662 BR-16, ADR-28: a `bypass_config_dirs` value is the list it was, or the map
    `{match, depth}` whose `match` takes the list's rules and whose `depth` bounds the walk from
    0 to the walk's own depth. A depth past it or below 0, a non-number, an unknown or missing
    map key and an empty `match` are refused, each named. Copilot's list form loads."""
    import exec_surfaces
    assert ha.BYPASS_DIR_MAX_DEPTH == exec_surfaces.DIR_WALK_DEPTH
    assert ea.load("copilot", TOOLKIT).block["bypass_config_dirs"]["$HOME/.copilot/hooks"] == \
        ["*.json"]

    def dirs(value):
        return [("add", 'bypass_config_dirs: {"$HOME/.x/config": %s, '
                        '"$HOME/.x/hooks": ["*.json"]}' % value)]
    for depth in (0, 2, ha.BYPASS_DIR_MAX_DEPTH):
        loaded = _stage3_loads(tmp_path, dirs('{match: ["hooks.json"], depth: %d}' % depth))
        assert loaded["exec"]["bypass_config_dirs"] == {
            "$HOME/.x/config": {"match": ["hooks.json"], "depth": depth},
            "$HOME/.x/hooks": ["*.json"]}
    field = "exec.bypass_config_dirs.$HOME/.x/config"
    for value, where, reason in (
            ('{match: ["hooks.json"], depth: 5}', ".depth", "is not a whole number from 0 to 4"),
            ('{match: ["hooks.json"], depth: -1}', ".depth", "is not a whole number from 0 to 4"),
            ('{match: ["hooks.json"], depth: "0"}', ".depth", "is not a whole number"),
            ('{match: ["hooks.json"], depth: true}', ".depth", "is not a whole number"),
            ('{match: ["hooks.json"], depth: 1.5}', ".depth", "is not a whole number"),
            ('{match: ["hooks.json"], depth: 0, follow: no}', ".follow", "unknown key"),
            ('{match: ["hooks.json"]}', ".depth", "is required"),
            ("{depth: 0}", ".match", "is required"),
            ("{match: [], depth: 0}", ".match", "must not be empty"),
            ('{match: "hooks.json", depth: 0}', ".match", "must be a list"),
            ('{match: ["../hooks.json"], depth: 0}', ".match[0]", "no `..` segment"),
            ('{match: ["a b.json"], depth: 0}', ".match[0]",
             "not a glob relative to the directory")):
        error = _refusal(tmp_path, "fake-exec-flags", dirs(value))
        assert error.field == field + where, (value, str(error))
        assert reason in str(error), (value, str(error))


def test_output_status_is_read_only_under_json(tmp_path):
    """REQ-662 BR-6, ADR-23: `output.status: {key, ok}` is optional, read under `format: json`
    only, both non-empty strings and `key` a key path; under a stream it is refused, and so is
    each malformed spelling."""
    loaded = _stage3_loads(tmp_path, [("sub", FLAGS_JSON_OUTPUT, AGY_OUTPUT)])
    assert loaded["exec"]["output"]["status"] == {"key": "status", "ok": "SUCCESS"}
    assert "status" not in ea.load("claude", TOOLKIT).block["output"]
    error = _refusal(tmp_path, "fake-exec-file", [_stream_denials(
        "    status: {key: status, ok: SUCCESS}\n")])
    assert error.field == "exec.output.status", str(error)
    assert "is read under format: json only" in str(error), str(error)

    def status(value):
        return [("sub", FLAGS_JSON_OUTPUT, FLAGS_JSON_OUTPUT + "    status: %s\n" % value)]
    for value, field, reason in (
            ("SUCCESS", "exec.output.status", "must be a mapping"),
            ("{key: status}", "exec.output.status.ok", "is required"),
            ("{ok: SUCCESS}", "exec.output.status.key", "is required"),
            ('{key: status, ok: ""}', "exec.output.status.ok", "non-empty string"),
            ('{key: "", ok: SUCCESS}', "exec.output.status.key", "non-empty string"),
            ("{key: status, ok: [SUCCESS]}", "exec.output.status.ok", "non-empty string"),
            ("{key: a..b, ok: SUCCESS}", "exec.output.status.key", "must be a key path"),
            ("{key: status, ok: SUCCESS, also: DONE}", "exec.output.status.also",
             "unknown key")):
        error = _refusal(tmp_path, "fake-exec-flags", status(value))
        assert error.field == field, (value, str(error))
        assert reason in str(error), (value, str(error))
    assert _stage3_loads(tmp_path, status("{key: result.status, ok: SUCCESS}"))[
        "exec"]["output"]["status"]["key"] == "result.status"


def test_denial_continues_accepts_either_collector(tmp_path):
    """REQ-662 BR-8, ADR-16, ADR-24: `denial_continues: true` needs a collector that reads the
    denials, the stream's `output.denials` with `match` or a `denial_transcript`; with neither
    it is refused naming both. With a transcript and `format: json` it loads, and so does the
    stream collector Copilot's block declares; `false` needs neither. A transcript needs `true`
    in turn: beside an absent or `false` `denial_continues` it is refused naming both keys, and
    the shipped Antigravity block, which declares both, loads."""
    error = _refusal(tmp_path, "fake-exec-flags", [("add", "denial_continues: true")])
    assert error.field == "exec.denial_continues", str(error)
    for both in ("output.format: jsonl-stream", "an output.denials collector with match",
                 "or a denial_transcript", "declares neither"):
        assert both in str(error), str(error)
    loaded = _stage3_loads(tmp_path, [_transcript(), ("add", "denial_continues: true")])
    assert loaded["exec"]["output"]["format"] == "json"
    assert ha.denial_continues(loaded) is True
    assert ha.denial_continues(_stage3_loads(tmp_path, AGY_SHAPED)) is True
    assert ha.denial_continues(_stage3_loads(tmp_path, COPILOT_SHAPED)) is True
    assert ha.denial_continues(ha.resolve_adapter("copilot", None, TOOLKIT)) is True
    assert ha.denial_continues(_stage3_loads(tmp_path, [("add", "denial_continues: false")])) \
        is False
    # The converse (F1): a transcript on a block whose claim outranks a denial is refused,
    # naming both keys, with `denial_continues` absent or `false`, since the denials it
    # collects would be recorded and ignored.
    for steps, declared in (([_transcript()], "does not declare denial_continues"),
                            ([_transcript(), ("add", "denial_continues: false")],
                             "declares denial_continues: false")):
        error = _refusal(tmp_path, "fake-exec-flags", steps)
        assert error.field == "exec.denial_transcript", str(error)
        for word in ("needs denial_continues: true", declared, "a session's claim outranks a "
                     "denial", "denial_transcript collects", "recorded and ignored"):
            assert word in str(error), str(error)
    # A malformed `denial_continues` beside a transcript is refused as itself.
    error = _refusal(tmp_path, "fake-exec-flags", [_transcript(),
                                                   ("add", "denial_continues: yes")])
    assert error.field == "exec.denial_continues", str(error)
    # The shipped block, the one that declares a transcript, loads: it carries on.
    shipped = ha.resolve_adapter("antigravity", None, TOOLKIT)
    assert "denial_transcript" in shipped["exec"] and ha.denial_continues(shipped) is True
    # A malformed transcript is refused as itself, not read as a collector.
    error = _refusal(tmp_path, "fake-exec-flags", [_record("denial", match=[]),
                                                   ("add", "denial_continues: true")])
    assert error.field == "exec.denial_transcript.denial.match", str(error)


def test_denial_transcript_root_dir_and_name_refusals(tmp_path):
    """REQ-662 BR-13, ADR-24: the transcript is looked for only under `root`, a path under
    `$HOME/`; in `dir`, a relative path holding `{session_id}` once, no other placeholder and no
    `..`, `.` or empty segment; by `name`, a file name with at most one `*`. Each other
    spelling is refused naming the key; ADR-24's declaration and a fixed file name load."""
    assert _stage3_loads(tmp_path, [_transcript(), CONTINUES])["exec"]["denial_transcript"][
        "root"] == "$HOME/.gemini/antigravity-cli/brain"
    for over in ({"name": "transcript.jsonl"}, {"dir": "chunks-{session_id}"},
                 {"root": "$HOME/x"}):
        assert _stage3_loads(tmp_path, [_transcript(**over), CONTINUES])
    cases = [
        ("root", "/var/brain", "must be a path under $HOME/"),
        ("root", "~/.x/brain", "must be a path under $HOME/"),
        ("root", "$HOME", "must be a path under $HOME/"),
        ("root", "$HOME/", "must be a path under $HOME/"),
        ("root", "$HOME/../brain", "no `..`"),
        ("root", "$HOME/.x/./brain", "no `..`"),
        ("root", "$HOME//brain", "no `..`"),
        ("root", "$HOME/$XDG/brain", "no other variable"),
        ("root", "", "non-empty string"),
        ("dir", "logs/chunks", "must hold {session_id} exactly once"),
        ("dir", "{session_id}/{session_id}", "must hold {session_id} exactly once"),
        ("dir", "{session_id}/{date}", "no other placeholder"),
        ("dir", "{session_id}/../other", "empty, `.` or `..` segment"),
        ("dir", "../{session_id}", "empty, `.` or `..` segment"),
        ("dir", "{session_id}/./logs", "empty, `.` or `..` segment"),
        ("dir", "/{session_id}/logs", "empty, `.` or `..` segment"),
        ("dir", "{session_id}/logs/", "empty, `.` or `..` segment"),
        ("dir", "{session_id}//logs", "empty, `.` or `..` segment"),
        ("dir", "{session_id}/*", "must be letters, digits"),
        ("dir", "{session_id}/$X", "must be letters, digits"),
        ("dir", ["{session_id}"], "non-empty string"),
        ("name", "chunks/*.jsonl", "no `/`"),
        ("name", "*-*.jsonl", "at most one `*`"),
        ("name", "?.jsonl", "must be a file name"),
        ("name", "[0-9]*.jsonl", "must be a file name"),
        ("name", "{session_id}.jsonl", "must be a file name"),
        ("name", "..", "must be a file name"),
        ("name", "", "non-empty string"),
    ]
    for key, value, reason in cases:
        error = _refusal(tmp_path, "fake-exec-flags", [_transcript(**{key: value})])
        assert error.field == "exec.denial_transcript." + key, (key, value, str(error))
        assert reason in str(error), (key, value, str(error))


# ------------------------------------- the engine arms of the `settings` form (REQ-662 TASK-350)
#: The `settings` render form's fixture (ADR-22, ADR-23): `agy`'s shape, both tiers in the
#: engine's settings document only, no exact form, and the harness's own `status` in its output.
SETTINGS_BASE = "fake-exec-settings"
#: A rule token in the settings form's own spelling, as one would be smuggled onto the argv.
RULE_TOKEN = "command(git push)"


def _settings_tiers(adapter):
    return adapter.tiers(BRANCH, write_roots=[WT], read_roots=[TOOLKIT])


@pytest.mark.parametrize("resume", (None, "S-1"), ids=("launch", "resume"))
def test_settings_form_admits_no_rule_token_on_the_argv(resume):
    """REQ-662 BR-16, AC-19, ADR-22: under `allow_render: settings` the tiers are rendered as
    under `flags`, and reach the harness only in the settings document: the launch and the
    resume argv hold no flag pair and no `command(` token, only the template, the operator's
    flags and `--settings <file>`. That argv is accepted (the must-not-refuse case); the same
    argv with one rule token appended or inserted, bare or behind a flag, is refused by the
    closed-world check, and so is every argv one token away. A flags block given the same
    tiers still carries them as flag pairs."""
    adapter = _schema2(SETTINGS_BASE)
    allow, deny = _settings_tiers(adapter)
    assert allow and deny and RULE_TOKEN not in allow
    template = "resume" if resume else "launch"
    argv, pairs, values = _launch(adapter, resume=resume, extra=["--model", "m"], allow=allow)
    head = ["/bin/fake", "--output-format", "json"] + (["--resume", resume] if resume else [])
    assert argv == head + ["--model", "m", "--settings", SETTINGS]
    assert not [t for t in argv if "command(" in t]
    # The tiers the argv leaves out are the settings document's, at its declared keys.
    assert adapter.settings_document(allow, DENY) == {"permissions": {"allow": allow,
                                                                      "deny": DENY}}
    assert adapter.expected_argv("/bin/fake", template, pairs, values) == argv
    assert adapter.closed_world(argv, template, pairs, values) == argv
    smuggled = [argv + [RULE_TOKEN], argv + [allow[0]], argv + [DENY[0]],
                argv[:-2] + [RULE_TOKEN] + argv[-2:], argv + ["--allow-tool", RULE_TOKEN],
                argv + ["--settings", RULE_TOKEN]]
    for bad in smuggled + _tampered(argv):
        with pytest.raises(ea.ExecRefused, match="closed world"):
            adapter.closed_world(bad, template, pairs, values)
    # The tiers do not even reach `expected_argv` as an addition a settings block makes.
    assert adapter.expected_argv("/bin/fake", template, dict(pairs, allow=[], deny=[]),
                                 values) == argv
    flags = _schema2("fake-exec-flags")
    carried = _launch(flags, resume=resume, allow=allow)[0]
    assert carried[carried.index("--allow-tool") + 1:][:len(allow)] == allow


def test_spell_refuses_exact_where_the_adapter_has_no_exact_form(tmp_path):
    """REQ-662 BR-2, BR-4, ADR-22: a block with no `shell_rule_exact` has no exact form. There
    `spell` refuses an exact spelling, and one holding `*` (a glob deny, or a token ending in
    one), naming the entry and saying the harness has no exact form, never a `KeyError`; a
    prefix spelling is the harness's own. The render never asks it for one: each `match: exact`
    routine entry reaches the tiers as a prefix and the fidelity report reads it `widened`. A
    glob `engine_deny` entry never reaches `spell`, since the loader refuses the block (TASK-348).
    A block with an exact form spells as before."""
    adapter = _schema2(SETTINGS_BASE)
    assert "shell_rule_exact" not in adapter.block
    assert adapter.spell(["git", "status"]) == "command(git status)"
    assert adapter.spell(["git", "push", "--force"], deny=True) == "command(git push --force)"
    cases = ((["git", "status"], {"exact": True}, "an exact entry"),
             (["git", "push", "origin", "+*"], {"deny": True}, "it holds `*`"),
             (["git", "-C", "*", "push", "--force"], {"deny": True}, "it holds `*`"),
             (["ls", "src/*"], {}, "it holds `*`"),
             (["git", "status"], {"exact": True, "deny": True}, "an exact entry"))
    for argv, kw, why in cases:
        with pytest.raises(ea.ExecRefused) as caught:
            adapter.spell(argv, **kw)
        said = str(caught.value)
        assert "this harness has no exact form" in said and "`%s`" % " ".join(argv) in said
        assert why in said and "shell_rule_exact" in said, said
    # The render's exact routine entries are prefixes here, and the report says so.
    allow, _deny = _settings_tiers(adapter)
    entries, _findings = hr.exec_entries(adapter.adapter, TOOLKIT)
    exact = [e for e in entries if e["kind"] == "allow" and e["entry"] == "shell.pwd"]
    assert exact and not any(e["exact"] for e in entries)
    assert "command(pwd)" in allow and "command(git config user.email)" in allow
    report = adapter.exec_report()
    assert not report.undeclared
    for command in ("pwd", "git config user.email", "npm ci"):
        assert [ln for ln in report.report
                if "[%s] widened:%s" % (command, command) in ln], command
    # A glob engine_deny entry is refused at load, so it never reaches `spell`.
    error = _refusal(tmp_path, SETTINGS_BASE, [
        ("sub", "    - [rm, -fr]\n", "    - [rm, -fr]\n    - [git, push, origin, \"+*\"]\n")])
    assert error.field.startswith("exec.engine_deny[") and "no exact form" in str(error)
    # An exact form spells as it did.
    claude = _schema2("claude")
    assert claude.spell(["git", "push"], exact=True) == "Bash(git push)"
    assert claude.spell(["git", "push", "origin", "+*"], deny=True) == "Bash(git push origin +*)"


#: `agy`'s result object (ADR-23), status by status.
STATUS_ERROR = {"conversation_id": "c-1", "status": "ERROR", "response": "x", "error": "boom"}


def _status_read(adapter, doc, rc=0):
    """``doc`` as the harness's stdout: the parsed result and its exit class at ``rc``."""
    result = adapter.parse_result(json.dumps(doc) + "\n")
    return result, adapter.exit_class(rc, result, ea.terminal_claim(result["text"]))


def test_output_status_other_than_ok_is_a_parse_failure():
    """REQ-662 BR-6, AC-6, ADR-23: under `output.status` the harness's own status decides
    whether the turn succeeded. `ERROR` with exit 0 is a parse failure, `exitClass: error`, the
    parser's message naming the status, `is_error` true and `boom` as the harness's message;
    `SUCCESS` with an empty response is `error` too; `SUCCESS` with a response is `ok`; no
    status, a null one, a value that is not a string, or one in another case is `error`. The
    value is quoted as printable characters only, cut to 80. `agy -p ""`'s object with exit 1
    reads `error` with no session. A block without `output.status` (Claude) reads a result
    holding a `status` key as before."""
    adapter = _schema2(SETTINGS_BASE)
    assert adapter.output["status"] == {"key": "status", "ok": "SUCCESS"}
    result, klass = _status_read(adapter, STATUS_ERROR)
    assert klass == "error"
    assert result["error"] == "the harness reported status ERROR, not SUCCESS"
    assert result["is_error"] is True and result["harness_error"] == "boom"
    assert (result["session_id"], result["text"]) == ("c-1", "x")
    ok = dict(STATUS_ERROR, status="SUCCESS", response="done", error="")
    result, klass = _status_read(adapter, ok)
    assert klass == "ok" and result["error"] is None and result["is_error"] is False
    assert result["harness_error"] is None and result["text"] == "done"
    result, klass = _status_read(adapter, dict(ok, response=""))
    assert klass == "error" and result["error"] == "the final message is empty"
    assert result["is_error"] is False
    for status, shown in ((None, "(none)"), ("success", "success"), (1, "1"),
                          ({"code": 1}, '{"code": 1}'), ("", "(empty)"),
                          ("E" * 100, "E" * ea.STATUS_TEXT_MAX),
                          ("\x1b]0;x\x07FAIL\n", "]0;xFAIL")):
        doc = dict(ok, status=status)
        result, klass = _status_read(adapter, doc)
        assert klass == "error", status
        assert result["error"] == "the harness reported status %s, not SUCCESS" % shown, status
        assert result["is_error"] is True, status
    absent = dict(ok)
    absent.pop("status")
    result, klass = _status_read(adapter, absent)
    assert klass == "error" and result["error"].endswith("status (none), not SUCCESS")
    # `agy -p ""` (probe row l14): exit 1 and no session.
    result, klass = _status_read(adapter, {"conversation_id": "", "status": "ERROR",
                                           "response": "", "error": "no prompt"}, rc=1)
    assert klass == "error" and result["session_id"] is None
    assert result["error"].startswith("the harness reported status ERROR")
    # No JSON object at all is the parser's own failure, as before.
    result, klass = _status_read(adapter, ["not", "an", "object"])
    assert klass == "error" and result["error"] == "stdout holds no JSON result object"
    assert result["is_error"] is None
    # Claude declares no status: a `status` key in its result is no part of the parse.
    claude = _schema2("claude")
    assert "status" not in claude.output
    doc = {"type": "result", "session_id": "s-1", "is_error": False, "result": "done",
           "num_turns": 2, "total_cost_usd": 0, "permission_denials": [], "status": "ERROR"}
    result, klass = _status_read(claude, doc)
    assert klass == "ok" and result["error"] is None and result["is_error"] is False
