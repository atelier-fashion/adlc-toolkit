"""REQ-657: the harness adapter framework's lint checks and its documentation.

`allowlist-fidelity` and `render-parity` run on the real tree (clean), and on
synthetic roots where a defect must be found; the declared residuals are one text,
carried byte-identical in every README that must state them (BR-18).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "tools" / "lint-skills"))
import check  # noqa: E402

RESIDUAL_HOMES = ("tools/lint-skills/README.md", "tools/adlc/README.md",
                  "harness/claude/README.md")


def _block(text: str) -> str:
    lo = text.index("<!-- declared-residuals -->")
    hi = text.index("<!-- /declared-residuals -->", lo)
    return text[lo:hi]


def test_allowlist_fidelity_clean_on_tree(capsys):
    assert check.check_allowlist_fidelity(REPO_ROOT) == []
    err = capsys.readouterr().err.splitlines()
    # BUG-326: the 12 project_deny glob asks render exact and close the two
    # git.push.force residual:exact-deny lines 6.0.0 reported.
    assert "allowlist-fidelity: claude: exact=94, inexpressible=1" in err
    # The report ends with the declared residuals.
    readme = (REPO_ROOT / "tools/lint-skills/README.md").read_text(encoding="utf-8")
    block = _block(readme).splitlines()[1:]          # the marker line excluded
    tail = [line[len("allowlist-fidelity: "):] for line in err[-len(block):]]
    assert tail == block
    assert not any("narrowed" in line for line in err)


def test_render_parity_clean_on_tree():
    assert check.check_render_parity(REPO_ROOT) == []


def test_render_parity_reports_drift(tmp_path):
    """A root whose golden differs is reported (the full matrix is in
    tools/adlc/tests/test_harness_framework.py::test_render_check_parity)."""
    import shutil
    # The printed Copilot line names each skill directory, so the copy carries them too.
    skills = [p.name for p in REPO_ROOT.iterdir() if (p / "SKILL.md").is_file()]
    for d in ("harness", "templates", "agents", ".claude", *skills):
        shutil.copytree(REPO_ROOT / d, tmp_path / d)
    shutil.copytree(REPO_ROOT / "tools" / "adlc", tmp_path / "tools" / "adlc",
                    ignore=shutil.ignore_patterns("tests", "__pycache__"))
    # The committed results too: the printed Copilot line keeps its read grant only where
    # they support it (REQ-736 ADR-8).
    probes = Path(".adlc") / "research" / "harness-probes"
    (tmp_path / probes).mkdir(parents=True)
    for result in (REPO_ROOT / probes).glob("*.json"):
        shutil.copy(result, tmp_path / probes / result.name)
    golden = tmp_path / "harness/claude/rendered/settings.json"
    doc = json.loads(golden.read_text())
    doc["permissions"]["ask"].remove("Bash(gh pr merge:*)")
    golden.write_text(json.dumps(doc, indent=2) + "\n")
    findings = check.check_render_parity(tmp_path)
    assert [f.file for f in findings] == ["harness/claude/rendered/settings.json"]
    assert findings[0].check == "render-parity" and "drifted" in findings[0].message


def test_hook_command_must_not_hold_the_braced_plugin_root():
    """REQ-660 ADR-8: Claude Code never runs a project hook holding the braced token."""
    bad = check._hook_command_findings("templates/hooks.yml", [(3, check.TOOLKIT_ROOT_LINE)])
    assert [f.check for f in bad] == ["unguarded-source"]
    assert "never runs" in bad[0].message
    assert check._hook_command_findings("templates/hooks.yml", [(3, check.HOOK_ROOT_LINE)]) == []
    commented = "# " + check.TOOLKIT_ROOT_LINE
    assert check._hook_command_findings("templates/hooks.yml", [(3, commented)]) != []
    assert check.HOOK_ROOT_LINE != check.TOOLKIT_ROOT_LINE


def test_real_hook_sources_hold_no_braced_plugin_root():
    assert check.check_hook_sources(REPO_ROOT) == []
    lines = (REPO_ROOT / "templates/hooks.yml").read_text().splitlines()
    assert any(line.strip() == check.HOOK_ROOT_LINE for line in lines)


def test_unguarded_source_walks_hooks(tmp_path):
    good = check.guarded_source_line("ethos-inject")
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "hooks.yml").write_text(
        "hooks:\n  - id: ethos-inject\n    command: |\n      %s\n      adlc_ethos_inject\n" % good)
    assert check.check_hook_sources(tmp_path) == []
    (tmp_path / "templates" / "hooks.yml").write_text(
        "hooks:\n  - id: ethos-inject\n    command: |\n"
        "      . .adlc/partials/ethos-inject.sh 2>/dev/null || . \"$ADLC_TOOLKIT_ROOT/partials/ethos-inject.sh\"\n")
    found = check.check_hook_sources(tmp_path)
    assert [(f.file, f.line, f.check) for f in found] == [("templates/hooks.yml", 4,
                                                           "unguarded-source")]
    rendered = tmp_path / "harness" / "x" / "rendered"
    rendered.mkdir(parents=True)
    (rendered / "settings.json").write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [
        {"type": "command", "command": "x=1\n. .adlc/partials/session-record.sh\nadlc_session_record"}
    ]}]}}))
    found = check.check_hook_sources(tmp_path)
    assert "harness/x/rendered/settings.json" in {f.file for f in found}


def test_shipped_hook_sources_are_canonical():
    assert check.check_hook_sources(REPO_ROOT) == []


def test_residuals_identical():
    blocks = {rel: _block((REPO_ROOT / rel).read_text(encoding="utf-8")) for rel in RESIDUAL_HOMES}
    assert len(set(blocks.values())) == 1, sorted(blocks)
    text = next(iter(blocks.values()))
    for clause in ("spelling-level", "`find -exec`", "`gh api`", "Semantic equivalents",
                   "Rule A grandfathers it", "never the gate (Rule B)", "REQ-659"):
        assert clause in text, clause


def test_no_doc_calls_the_allowlist_a_gate():
    """BR-18: nothing describes the allowlist, deny_tier_render or the lint as what
    stops a deny-tier command from running unattended."""
    import re
    bad = re.compile(r"(allowlist|deny_tier_render|allowlist-fidelity)[^.\n]{0,60}"
                     r"\b(prevents|blocks|stops|guarantees)\b", re.I)
    for rel in RESIDUAL_HOMES + ("README.md", "init/SKILL.md", "template-drift/SKILL.md",
                                 "templates/permissions.yml"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert not bad.search(text), (rel, bad.search(text).group(0))


def test_docs_carry_surfaces():
    expect = {
        "README.md": ("templates/permissions.yml", "adlc harness render", "harness-config"),
        ".adlc/context/architecture.md": ("Harness adapter framework (REQ-657)", "Rule B",
                                          "ethos-inject"),
        ".adlc/context/conventions.md": ("Harness adapters are data (REQ-657)",
                                         "accepted_fidelity", "one format renderer"),
        "tools/adlc/README.md": ("adlc harness render", "render-currency:<name>",
                                 "adlc harness drift"),
        "tools/lint-skills/README.md": ("allowlist-fidelity", "render-parity"),
        "init/SKILL.md": ("--harness", "adlc.py\" harness render", "AGENTS.md"),
        "template-drift/SKILL.md": ("harness-config", "harness drift"),
        "CHANGELOG.md": ("REQ-657", "missing `hooks` block"),
    }
    for rel, needles in expect.items():
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for needle in needles:
            assert needle in text, (rel, needle)


#: The exec docs REQ-662 stage 1 writes or extends (BR-14), each with what it must carry.
EXEC_DOCS = {
    "README.md": ("### Codex CLI under `/sprint --exec`", "<!-- exec-residuals: codex -->",
                  "`codex` (`--harness codex`)"),
    "harness/codex/README.md": ("## The exec block (REQ-662)", ".codex/rules/adlc-exec.rules",
                                "$HOME/.codex/rules/adlc-exec.rules"),
    "tools/adlc/README.md": ("## The exec adapter contract (REQ-659, REQ-662)",
                             "exec_verify.py", "exec_trust.py", "exec_surfaces.py",
                             "adlc harness install --exec"),
    ".adlc/context/architecture.md": ("Adapters are data in the engine too (REQ-662)",
                                      "exec_verify.py", "exec_surfaces.py",
                                      "The census is per adapter (REQ-662 ADR-8)"),
    "sprint/references/exec-engine.md": ("`--allow-unverified`", "`codex`"),
    "sprint/SKILL.md": ("`--allow-unverified`", "`--harness codex`"),
    "CHANGELOG.md": ("The `/sprint` exec engine on Codex CLI (REQ-662, stage 1)",
                     "**Declared residual:** on Codex an allowed command runs outside the"),
}


def test_exec_docs_carry_the_codex_stage():
    """REQ-662 BR-14: every doc the stage names carries the new exec surface."""
    for rel, needles in EXEC_DOCS.items():
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for needle in needles:
            assert needle in text, (rel, needle)


def test_codex_exec_section_sits_outside_the_loss_block():
    """REQ-662 BR-14: the Codex exec section is its own section, after the interactive one's
    `harness-loss` block, so that block's table and residuals keep describing a session and
    the `harness-loss-table` lint stays clean on the tree."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    _lineno, block = check._loss_blocks(readme)["codex"]
    text = "\n".join(block)
    assert "exec-residuals" not in text and "### Codex CLI under" not in text
    assert readme.index("<!-- /harness-loss: codex -->") < readme.index(
        "### Codex CLI under `/sprint --exec`")
    assert check.check_harness_loss_tables(REPO_ROOT) == []


#: The exec docs REQ-662 stage 2 writes or extends for Copilot (BR-14), each with what it must
#: carry: the Codex stage's twins.
COPILOT_EXEC_DOCS = {
    "README.md": ("### Copilot CLI under `/sprint --exec`", "<!-- exec-residuals: copilot -->",
                  "`copilot` (`--harness copilot`)"),
    "harness/copilot/README.md": ("## The exec block (REQ-662 stage 2)",),
    "CHANGELOG.md": ("The `/sprint` exec engine on Copilot CLI (REQ-662, stage 2)",),
}


def test_exec_docs_carry_the_copilot_stage():
    """REQ-662 BR-14 (stage 2): every doc the Copilot stage names carries its exec surface."""
    for rel, needles in COPILOT_EXEC_DOCS.items():
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for needle in needles:
            assert needle in text, (rel, needle)


def test_copilot_exec_section_sits_outside_the_loss_block():
    """REQ-662 BR-14 (stage 2): the Copilot exec section and its residuals are their own
    section, after the interactive one's `harness-loss: copilot` block, so that block keeps
    describing a session and the `harness-loss-table` lint stays clean on the tree."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    _lineno, block = check._loss_blocks(readme)["copilot"]
    text = "\n".join(block)
    assert "exec-residuals" not in text and "### Copilot CLI under" not in text
    close = readme.index("<!-- /harness-loss: copilot -->")
    assert close < readme.index("### Copilot CLI under `/sprint --exec`")
    assert close < readme.index("<!-- exec-residuals: copilot -->")
    assert check.check_harness_loss_tables(REPO_ROOT) == []


def _changelog_entry(text, title):
    """The CHANGELOG bullet whose bold title starts ``title``, to the next bullet or heading."""
    lo = text.index("- **" + title)
    ends = [i for i in (text.find("\n- **", lo + 1), text.find("\n#", lo + 1)) if i != -1]
    return text[lo:min(ends) if ends else len(text)]


def _copilot_exec_section(readme):
    lo = readme.index("### Copilot CLI under `/sprint --exec`")
    hi = readme.find("\n### ", lo + 1)
    return readme[lo:hi if hi != -1 else len(readme)]


def test_exec_docs_do_not_call_the_allowlist_a_gate():
    """REQ-662 BR-19, Rule B: the exec docs describe the allowlist as a convenience for the
    routine tier, never as what stops a deny-tier command. Stage 2's Copilot docs are read as
    well: the README's Copilot section, the adapter's README and the CHANGELOG's stage-2
    entry."""
    import re
    bad = re.compile(r"(allowlist|deny_tier_render|allowlist-fidelity)[^.\n]{0,60}"
                     r"\b(prevents|blocks|stops|guarantees)\b", re.I)
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    for name, text in (
            ("README.md Copilot section", _copilot_exec_section(readme)),
            ("harness/copilot/README.md",
             (REPO_ROOT / "harness" / "copilot" / "README.md").read_text(encoding="utf-8")),
            ("CHANGELOG.md stage 2", _changelog_entry(
                changelog, "The `/sprint` exec engine on Copilot CLI (REQ-662, stage 2)"))):
        assert not bad.search(text), (name, bad.search(text).group(0))
    # The scan reads what it says: a planted claim in the Copilot section is found.
    assert bad.search(_copilot_exec_section(readme) + " The allowlist blocks pushes.")
    for rel in tuple(EXEC_DOCS) + (
            ".adlc/specs/REQ-662-exec-adapters-copilot-codex-gemini-cursor/requirement.md",
            ".adlc/specs/REQ-662-exec-adapters-copilot-codex-gemini-cursor/architecture.md"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert not bad.search(text), (rel, bad.search(text).group(0))
