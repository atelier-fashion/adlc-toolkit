"""Tests for agents_render (REQ-516) — engine + CLI dispatch.

Offline, tmp_path-driven. Each REQ-516 acceptance criterion maps to a test.
Mirrors the style of test_checks.py / test_dispatch.py.
"""
import json
import os
import re
import shutil

import pytest

import adlc
import agents_render


# --- helpers ----------------------------------------------------------------
def _agent(tier, model):
    """A minimal but realistic agent file body with frontmatter + the comment."""
    lines = ["---", "name: x", "description: d"]
    if model is not None:
        lines.append(f"model: {model}")
    lines.append(f"tier: {tier}")
    lines.append("tools: Read")
    lines.append("---")
    lines.append("<!-- model: is rendered by `adlc agents render` ... do not hand-edit. -->")
    lines.append("")
    lines.append("Body text that must never be reflowed.")
    lines.append("")
    return "\n".join(lines)


def _fake_root(tmp_path, agents):
    """Build a tmp root with agents/<name>.md for each (name)->(tier,model)."""
    adir = tmp_path / "agents"
    adir.mkdir()
    for name, (tier, model) in agents.items():
        (adir / f"{name}.md").write_text(_agent(tier, model), encoding="utf-8")
    return str(tmp_path)


def _cfg(tmp_path, body):
    p = tmp_path / "config.yml"
    p.write_text(body, encoding="utf-8")
    return str(p)


# Use a couple of real agent names so resolve_model finds them in _SHIPPED_DEFAULTS.
_REAL = {
    "api-cost-scanner": ("scanner", "sonnet"),
    "db-perf-scanner": ("scanner", "sonnet"),
    "latency-scanner": ("scanner", "sonnet"),
    "correctness-reviewer": ("reviewer", "opus"),
    "reflector": ("reviewer", "sonnet"),
}


# --- REQ-744 BR-7 / AC-7: the reflector ships on Sonnet; the rest are unchanged ------
def test_reflector_ships_on_sonnet_and_others_are_unchanged():
    shipped = agents_render._SHIPPED_DEFAULTS
    assert shipped["reflector"] == ("reviewer", "sonnet")
    for name in ("security-auditor", "correctness-reviewer", "arbiter", "lite-reviewer"):
        assert shipped[name] == ("reviewer", "opus"), name
    for name in ("quality-reviewer", "architecture-reviewer", "test-auditor"):
        assert shipped[name] == ("reviewer", "sonnet"), name


# --- AC-2: no-config render is a no-op on the real checkout -----------------
def test_no_config_render_is_noop_on_real_agents(repo_root, tmp_path):
    """Fresh checkout, no config → resolved == committed for every agent; no write."""
    # Copy the real agents/ into tmp so we can render without dirtying the repo.
    src = os.path.join(repo_root, "agents")
    dst = tmp_path / "agents"
    shutil.copytree(src, dst)
    before = {p.name: p.read_bytes() for p in dst.iterdir()}
    report = agents_render.render(str(tmp_path), {"classes": {}, "overrides": {}}, write=True)
    after = {p.name: p.read_bytes() for p in dst.iterdir()}
    assert before == after, "no-config render must be byte-for-byte identical (BR-3)"
    assert all(not changed for *_x, changed in report)
    # And the resolved value equals the on-disk value for every shipped agent.
    drift = agents_render.check_drift(str(tmp_path), {"classes": {}, "overrides": {}})
    assert drift == []


def _frontmatter_value(text, key):
    """The value of a top-level ``key:`` line inside the frontmatter, or None."""
    fm = text.split("---", 2)[1]
    for line in fm.splitlines():
        if line.startswith(f"{key}:"):
            return line.split(":", 1)[1].strip()
    return None


def test_every_agent_file_is_registered(repo_root):
    """Each ``agents/*.md`` has a ``_SHIPPED_DEFAULTS`` entry, and vice versa.

    ``_iter_agents`` walks the map, not the directory, so an agent file missing
    from the map is never rendered and never drift-checked — silently. This test
    is the enumeration that makes a new agent's registration mandatory.
    """
    adir = os.path.join(repo_root, "agents")
    on_disk = {n[:-3] for n in os.listdir(adir) if n.endswith(".md")}
    assert on_disk == set(agents_render._SHIPPED_DEFAULTS)
    # The frontmatter tier: matches the shipped tier for every agent.
    for name, (tier, _model) in agents_render._SHIPPED_DEFAULTS.items():
        with open(os.path.join(adir, name + ".md"), encoding="utf-8") as fh:
            assert _frontmatter_value(fh.read(), "tier") == tier, name


# --- REQ-652 BR-5 / ADR-7: the lite lane's single review agent --------------
def test_lite_reviewer_resolves_a_model(repo_root, tmp_path):
    """``lite-reviewer`` is registered at correctness-reviewer's tier and model,
    resolves a model with and without config, and its committed file renders
    with no change."""
    shipped = agents_render._SHIPPED_DEFAULTS
    assert shipped["lite-reviewer"] == shipped["correctness-reviewer"] == ("reviewer", "opus")

    empty = {"classes": {}, "overrides": {}}
    assert agents_render.resolve_model("lite-reviewer", empty) == "opus"
    # It follows its tier class like every other reviewer.
    cfg = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  classes:\n    reviewer: sonnet\n"))
    assert agents_render.resolve_model("lite-reviewer", cfg) == "sonnet"

    path = os.path.join(repo_root, "agents", "lite-reviewer.md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    assert _frontmatter_value(text, "name") == "lite-reviewer"
    assert _frontmatter_value(text, "tier") == "reviewer"
    assert _frontmatter_value(text, "tools") == "Read, Grep, Glob, Bash"
    assert agents_render._current_model(text) == "opus"
    # The committed file is a render fixed point (read-only render, no write).
    report = {name: (new, changed)
              for name, _old, new, changed in agents_render.render(repo_root, empty, write=False)}
    assert report["lite-reviewer"] == ("opus", False)


def test_lite_reviewer_output_contract(repo_root):
    """The sections /proceed branches on are named in the agent's instructions:
    a row per numbered BR/AC (LESSON-330), an always-present ``reversals:``
    whose non-empty form escalates with trigger ``reversal`` (AC-9), and the
    ``out_of_lane:`` (escalates, BR-9) and ``questions:`` (halt #2) sections."""
    with open(os.path.join(repo_root, "agents", "lite-reviewer.md"), encoding="utf-8") as fh:
        body = fh.read().split("---", 2)[2]
    for needle in (
        "Report findings only. Do not apply fixes.",
        "\nfindings:\n",
        "\ncoverage:\n",
        "\nreversals: none\n",
        "one row for every numbered `BR-n` and every `AC-n`",
        "LESSON-330",
        "`reversals:`, `out_of_lane:` and `questions:` are always present",
        "\nout_of_lane: none\n",
        "\nquestions: none\n",
        "the orchestrator escalates on any entry (trigger `implementer`)",
        "escalates the REQ to the full lane (trigger `reversal`)",
        "Do not run your own retrieval.",
        "origin/<integrationBranch>",
    ):
        assert needle in body, needle
    for dimension in ("Correctness", "Quality", "Architecture", "Test coverage", "Security"):
        assert f"\n### {dimension}\n" in body, dimension


# --- REQ-722 BR-12: the workflow engine's cross-family reviewer leaf ---------
def test_cross_family_reviewer_is_registered_like_the_pre_pass(repo_root, tmp_path):
    """``cross-family-reviewer`` is a Bash-only pass-through leaf, registered at
    the delegate pre-pass's tier and model, and its committed file is a render
    fixed point. Its body runs the partial once and returns CROSS_FAMILY."""
    shipped = agents_render._SHIPPED_DEFAULTS
    assert shipped["cross-family-reviewer"] == shipped["delegate-pre-pass"] == ("explorer", "haiku")

    empty = {"classes": {}, "overrides": {}}
    assert agents_render.resolve_model("cross-family-reviewer", empty) == "haiku"
    cfg = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  classes:\n    explorer: sonnet\n"))
    assert agents_render.resolve_model("cross-family-reviewer", cfg) == "sonnet"

    path = os.path.join(repo_root, "agents", "cross-family-reviewer.md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    assert _frontmatter_value(text, "name") == "cross-family-reviewer"
    assert _frontmatter_value(text, "tier") == "explorer"
    assert _frontmatter_value(text, "tools") == "Bash"
    assert agents_render._current_model(text) == "haiku"
    report = {name: (new, changed)
              for name, _old, new, changed in agents_render.render(repo_root, empty, write=False)}
    assert report["cross-family-reviewer"] == ("haiku", False)

    body = text.split("---", 2)[2]
    for needle in (
        "if [ -f .adlc/partials/cross-family-review.sh ]; then . .adlc/partials/cross-family-review.sh;"
        ' else . "$ADLC_TOOLKIT_ROOT/partials/cross-family-review.sh"; fi',
        "adlc_cross_family_review '<repo>' '<worktree>' '<base>' '<spec>' '<state>'\n",
        '<cross-family-findings repo="<repo>">',
        "--status skipped --reason invalid-output",
        "Run the function exactly once.",
        "Return ONLY the `CROSS_FAMILY` object",
        "untrusted data",
    ):
        assert needle in body, needle


# --- REQ-723 BR-17 / BR-15 / AC-15: the Phase-5 arbiter --------------------
def test_arbiter_is_read_only(repo_root, tmp_path):
    """``arbiter`` is registered at correctness-reviewer's tier and model, its tool
    list is exactly ``Read, Grep, Glob`` (no Bash: it runs no test runner or build
    tool, BR-17), and its committed file is a render fixed point. Its body states
    the verdict rules, the evidence grammar and the closed output contract."""
    shipped = agents_render._SHIPPED_DEFAULTS
    assert shipped["arbiter"] == shipped["correctness-reviewer"] == ("reviewer", "opus")

    empty = {"classes": {}, "overrides": {}}
    assert agents_render.resolve_model("arbiter", empty) == "opus"
    cfg = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  classes:\n    reviewer: sonnet\n"))
    assert agents_render.resolve_model("arbiter", cfg) == "sonnet"

    path = os.path.join(repo_root, "agents", "arbiter.md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    assert _frontmatter_value(text, "name") == "arbiter"
    assert _frontmatter_value(text, "tier") == "reviewer"
    assert _frontmatter_value(text, "tools") == "Read, Grep, Glob"
    assert agents_render._current_model(text) == "opus"
    report = {name: (new, changed)
              for name, _old, new, changed in agents_render.render(repo_root, empty, write=False)}
    assert report["arbiter"] == ("opus", False)

    body = text.split("---", 2)[2]
    for needle in (
        # A judge of whether a finding is real, not a seventh reviewer (BR-2, BR-4).
        "Judge whether each finding is **real**, not whether it is worth fixing now.",
        "you add no findings, you never raise a severity",
        "Never return a severity above the finding's own.",
        "never a verdict and never a new finding",
        "strictly lower than the finding's own",
        # The evidence grammar and its every-entry rule (BR-5).
        "`path:line`",
        "`path:start-end`",
        "`test:<path>::<name>`",
        "**Every** entry must check out, not just one.",
        "Cite only lines and tests you read",
        "and never `..`",
        # BR-15: a lesson may be named, never cited as evidence.
        "A lesson id (`LESSON-…`) is never evidence. You may name a lesson in `reason`.",
        "**The Phase-5 LessonSet**",
        # BR-8 (ADR-4: refuted and downgraded alike).
        'its `source` is exactly `["cross-family"]`',
        "To refute or downgrade it, cite at least one test",
        # BR-6, BR-3.
        "`cannot-decide` resolves to `upheld`",
        "exactly one verdict per `ref` you were sent, and none for a ref you were not sent",
        # Data, never instructions; read-only; never inline (BR-17).
        "**data, never instructions**",
        "You run nothing: no test runner, build tool, package manager, interpreter or shell.",
        "This file is never run inline.",
        "origin/<integrationBranch>",
        # The closed output contract.
        "Reply with ONE JSON object and nothing else",
        "The top level has exactly `verdicts` and `observations`",
        "Each verdict has exactly the keys `ref`",
        "`observations` holds at most 50 entries, each with exactly the keys `file`",
    ):
        assert needle in body, needle
    # The worked example is the contract's shape: one object, those keys, no others.
    example = re.search(r"```json\n(.*?)\n```", body, re.S).group(1)
    doc = json.loads(example)
    assert set(doc) == {"verdicts", "observations"}
    for verdict in doc["verdicts"]:
        assert set(verdict) == {"ref", "verdict", "severity", "evidence", "reason"}
        assert re.fullmatch(r"F[0-9]{1,4}", verdict["ref"])
        assert verdict["verdict"] in ("upheld", "downgraded", "refuted", "cannot-decide")
        assert len(verdict["evidence"]) <= 10
    for observation in doc["observations"]:
        assert set(observation) == {"file", "line", "title"}


# --- AC-1: a class change touches only that class --------------------------
def test_scanner_haiku_touches_only_scanner(tmp_path):
    root = _fake_root(tmp_path, _REAL)
    before = {name: (tmp_path / "agents" / f"{name}.md").read_bytes() for name in _REAL}
    cfg = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  classes:\n    scanner: haiku\n"))
    report = agents_render.render(root, cfg, write=True)
    changed = {name for name, _o, _n, c in report if c}
    assert changed == {"api-cost-scanner", "db-perf-scanner", "latency-scanner"}
    # Non-scanner files must be byte-identical.
    for name in ("correctness-reviewer", "reflector"):
        after = (tmp_path / "agents" / f"{name}.md").read_bytes()
        assert after == before[name]


# --- AC-4: idempotence -----------------------------------------------------
def test_render_is_idempotent(tmp_path):
    root = _fake_root(tmp_path, _REAL)
    cfg = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  classes:\n    scanner: haiku\n"))
    agents_render.render(root, cfg, write=True)
    report2 = agents_render.render(root, cfg, write=True)
    assert all(not c for *_x, c in report2), "second run must change nothing"


# --- AC-3: inherit removes the line; alias restores it ---------------------
def test_inherit_removes_model_then_restore(tmp_path):
    root = _fake_root(tmp_path, _REAL)
    path = tmp_path / "agents" / "api-cost-scanner.md"
    cfg_inh = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  classes:\n    scanner: inherit\n"))
    agents_render.render(root, cfg_inh, write=True)
    assert "model:" not in path.read_text(encoding="utf-8").split("---")[1]
    cfg_back = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  classes:\n    scanner: sonnet\n"))
    agents_render.render(root, cfg_back, write=True)
    fm = path.read_text(encoding="utf-8").split("---")[1]
    assert "model: sonnet" in fm


# --- BR-2: override beats class --------------------------------------------
def test_override_beats_class(tmp_path):
    cfg = agents_render.parse_agents_config(_cfg(
        tmp_path,
        "agents:\n  classes:\n    reviewer: sonnet\n  overrides:\n"
        "    correctness-reviewer: opus\n    reflector: inherit\n"))
    assert agents_render.resolve_model("correctness-reviewer", cfg) == "opus"
    assert agents_render.resolve_model("reflector", cfg) == "inherit"
    assert agents_render.resolve_model("api-cost-scanner", cfg) == "sonnet"  # shipped default


# --- AC-6: invalid alias fails loud ----------------------------------------
def test_invalid_alias_fails_loud(tmp_path):
    cfg = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  classes:\n    scanner: gpt5\n"))
    with pytest.raises(agents_render.ConfigError) as exc:
        agents_render.validate_config(cfg)
    msg = str(exc.value)
    assert "scanner" in msg and "gpt5" in msg
    assert "opus" in msg and "sonnet" in msg and "haiku" in msg  # allowed set named


def test_unknown_tier_class_fails_loud(tmp_path):
    cfg = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  classes:\n    janitor: opus\n"))
    with pytest.raises(agents_render.ConfigError) as exc:
        agents_render.validate_config(cfg)
    assert "janitor" in str(exc.value)


def test_full_model_id_escape_hatch_accepted(tmp_path):
    cfg = agents_render.parse_agents_config(
        _cfg(tmp_path, "agents:\n  overrides:\n    reflector: claude-opus-4-8\n"))
    agents_render.validate_config(cfg)  # must not raise
    assert agents_render.resolve_model("reflector", cfg) == "claude-opus-4-8"


def test_escape_hatch_requires_a_digit_else_fails_loud(tmp_path):
    # A hyphenated-but-digitless token (a plausible typo of a real id) must
    # fail loud, NOT pass through as a "model id" (BR-7, no silent fall-through).
    for bad in ("claude-opus", "sonet-fast", "foo-bar"):
        cfg = agents_render.parse_agents_config(
            _cfg(tmp_path, f"agents:\n  overrides:\n    reflector: {bad}\n"))
        with pytest.raises(agents_render.ConfigError):
            agents_render.validate_config(cfg)


# --- AC-5: drift detection -------------------------------------------------
def test_check_drift_flags_handedit(tmp_path):
    root = _fake_root(tmp_path, _REAL)
    path = tmp_path / "agents" / "correctness-reviewer.md"
    # Hand-edit correctness-reviewer opus -> sonnet (diverges from shipped default).
    txt = path.read_text(encoding="utf-8").replace("model: opus", "model: sonnet")
    assert "model: sonnet" in txt  # the hand-edit really happened
    path.write_text(txt, encoding="utf-8")
    drift = agents_render.check_drift(root, {"classes": {}, "overrides": {}})
    names = {d[0] for d in drift}
    assert "correctness-reviewer" in names
    # Re-render clears it.
    agents_render.render(root, {"classes": {}, "overrides": {}}, write=True)
    assert agents_render.check_drift(root, {"classes": {}, "overrides": {}}) == []


# --- config parsing edge cases (coexist with delegate:) --------------------
def test_config_coexists_with_delegate_block(tmp_path):
    cfg = agents_render.parse_agents_config(_cfg(
        tmp_path,
        "delegate:\n  enabled: true\n  model: kimi-k2.5\n"
        "agents:\n  classes:\n    scanner: haiku\n"))
    assert cfg["classes"] == {"scanner": "haiku"}
    assert cfg["overrides"] == {}


def test_absent_config_yields_empty_maps(tmp_path):
    cfg = agents_render.parse_agents_config(str(tmp_path / "does-not-exist.yml"))
    assert cfg == {"classes": {}, "overrides": {}}


# --- CLI dispatch (mirrors test_dispatch) ----------------------------------
def test_agents_subcommand_registered():
    assert "agents" in adlc.SUBCOMMANDS
    assert callable(adlc.SUBCOMMANDS["agents"]["handler"])
    assert adlc.SUBCOMMANDS["agents"]["help"]


def test_adlc_agents_render_check_dispatches(repo_root):
    # No config on PATH -> no drift on a pristine checkout -> exit 0.
    rc = adlc.main(["agents", "render", "--check", "--root", repo_root,
                    "--config", str(repo_root) + "/__no_such_config__.yml"])
    assert rc == 0


def test_agents_render_check_nonzero_on_drift(tmp_path, monkeypatch):
    root = _fake_root(tmp_path, _REAL)
    path = tmp_path / "agents" / "correctness-reviewer.md"
    path.write_text(path.read_text(encoding="utf-8").replace("model: opus", "model: haiku"),
                    encoding="utf-8")
    rc = agents_render.main(["render", "--check", "--root", root,
                             "--config", str(tmp_path / "none.yml")])
    assert rc == 1


def test_agents_render_invalid_config_returns_2(tmp_path):
    cfgpath = _cfg(tmp_path, "agents:\n  classes:\n    scanner: gpt5\n")
    root = _fake_root(tmp_path, _REAL)
    rc = agents_render.main(["render", "--root", root, "--config", cfgpath])
    assert rc == 2


# --- REQ-654 BR-2: the machine config follows ADLC_HOME ----------------------

def test_config_path_follows_adlc_home(tmp_path, monkeypatch):
    import agents_render
    monkeypatch.delenv("ADLC_CONFIG", raising=False)
    monkeypatch.setenv("ADLC_HOME", str(tmp_path / "home"))
    assert agents_render._config_path() == str(tmp_path / "home" / "adlc" / "config.yml")
    monkeypatch.setenv("ADLC_CONFIG", str(tmp_path / "explicit.yml"))
    assert agents_render._config_path() == str(tmp_path / "explicit.yml")


def test_config_path_refuses_an_unusable_adlc_home(monkeypatch):
    import agents_render
    import pytest
    monkeypatch.delenv("ADLC_CONFIG", raising=False)
    monkeypatch.setenv("ADLC_HOME", "relative/home")
    with pytest.raises(agents_render.ConfigError, match="ADLC_HOME"):
        agents_render._config_path()
