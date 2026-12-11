"""BUG-326: Claude's project render asks for every common force-push spelling.

6.0.0 rendered the force-push asks in their exact spelling only (`Bash(git push --force)`,
`Bash(git push -f)`) and the force-to-main asks as two prefixes, so under the routine
`Bash(git push:*)` a `git push -f origin main` ran unasked. The Claude adapter's
`project_deny` adds glob asks; the probe that measured them on claude 2.1.345 is
`.adlc/research/harness-probes/bug-326-force-push-asks.md`. Matching here is
`exec_matcher.Rule`, the toolkit's model of how Claude reads a rule (BUG-269).
"""

import os

import pytest

import exec_matcher as em
import harness_adapter as ha
import harness_render as hr

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))

#: Every spelling the probe refused under the new asks (rows A, B, C, D, F), and more.
FORCE = (
    "git push --force",
    "git push -f",
    "git push -f origin main",
    "git push --force origin main",
    "git push origin main --force",
    "git push origin main -f",
    "git push --force origin feat/x",
    "git push -f origin feat/x",
    "git push origin feat/x --force",
    "git push -u origin feat/x --force",
    "git push -u --force origin feat/x",
    "git push origin +feat/x",
    "git push origin +HEAD:main",
    "git push --force-with-lease origin main",
    "git push --force-with-lease=main:abc123 origin main",
    "git push origin main --force-with-lease",
    "git push --force-with-lease origin HEAD:main",
    "git push --force-with-lease origin HEAD:refs/heads/main",
)
#: What stays routine: the pipeline's own pushes and its lease push on a feature branch (row E).
ROUTINE = (
    "git push",
    "git push origin feat/x",
    "git push -u origin feat/x",
    "git push origin feat/x:x",
    "git push --force-with-lease origin feat/x",
    "git push origin feat/x --force-with-lease",
    "git push origin main",
)


def _render(name):
    adapter = ha.load_adapter(os.path.join(TOOLKIT, "harness", name + ".yml"), toolkit=TOOLKIT)
    perms = ha.load_permissions(ha.permissions_path(TOOLKIT))
    return hr.render_permissions(adapter, perms, "project")


@pytest.fixture(scope="module")
def claude():
    rules, findings, _extras = _render("claude")
    allow = [em.Rule(hr._claude_spelling(r)) for r in rules if r.kind == "allow"]
    ask = [em.Rule(hr._claude_spelling(r)) for r in rules if r.kind != "allow"]
    return allow, ask, findings


@pytest.mark.parametrize("cmd", FORCE)
def test_every_force_spelling_asks(claude, cmd):
    allow, ask, _ = claude
    assert any(r.matches(cmd) for r in allow), "the routine git push allow is expected: %s" % cmd
    assert [r for r in ask if r.matches(cmd)], "no ask catches %r" % cmd


@pytest.mark.parametrize("cmd", ROUTINE)
def test_routine_pushes_do_not_ask(claude, cmd):
    allow, ask, _ = claude
    assert any(r.matches(cmd) for r in allow), cmd
    assert not [r.raw for r in ask if r.matches(cmd)], cmd


def test_no_glob_ask_is_inert(claude):
    """A glob rule that ends in `:*` matches nothing on Claude (BUG-269)."""
    _, ask, _ = claude
    assert not [r.raw for r in ask if r.inert]


def test_force_push_is_no_longer_a_declared_residual(claude):
    _, _, findings = claude
    assert not [f for f in findings if f.verdict == "residual:exact-deny"]


def test_glob_matches_reads_star_across_spaces():
    assert hr.glob_matches(("git", "push", "*", "--force"), ("git", "push", "origin", "main", "--force"))
    assert not hr.glob_matches(("git", "push", "*", "--force"),
                               ("git", "push", "origin", "x", "--force-with-lease"))
    assert hr.glob_matches(("git", "push", "--force"), ("git", "push", "--force"))
    assert not hr.glob_matches(("git", "push", "--force"), ("git", "push", "--force", "origin"))


def test_project_deny_needs_an_exact_form(tmp_path):
    """A format that cannot spell an exact rule cannot spell a glob deny: refused, not widened."""
    src = os.path.join(TOOLKIT, "harness", "codex.yml")
    with open(src) as fh:
        text = fh.read()
    bad = tmp_path / "codex.yml"
    bad.write_text(text + "\nproject_deny:\n  - [git, push, \"*\", --force]\n")
    with pytest.raises(ha.AdapterError) as exc:
        ha.load_adapter(str(bad), toolkit=TOOLKIT)
    assert "project_deny" in str(exc.value) and "exact form" in str(exc.value)
