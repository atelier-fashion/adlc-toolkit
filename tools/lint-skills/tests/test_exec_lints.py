"""REQ-662 BR-2, BR-8: the `exec-no-bypass` and `exit-class-vocabulary` lints.

Both read every `exec` block under `harness/*.yml` raw, skip the `{flags: unverified}`
placeholder, and fail on a scan of zero blocks. `exec-no-bypass` matches with the
engine's own `exec_adapter.forbidden_in`; it is the backstop, and the control is the
engine's closed-world argv check (BR-16). Each fixture under
`fixtures/exec-lints/<case>/harness/` holds one violation; the must-not-fire cases are
the real tree, a Codex-shaped block carrying architecture ADR-7's forbidden list and a
Copilot-shaped one carrying ADR-13's. Copilot's fire cases are a sweep: every entry of the
shipped `harness/copilot.yml` `forbidden_flags`, planted in turn into a copy of the clean
Copilot fixture's launch. Antigravity's (REQ-662 stage 3) run on a copy of every shipped
adapter, so `agy`'s list is in the union: each of its entries planted into its own launch,
each it adds to Claude's planted into Claude's, another adapter's planted into its own, and an
exit code outside the vocabulary.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "tools" / "lint-skills"))
import check  # noqa: E402

sys.path.insert(0, str(REPO_ROOT / "tools" / "adlc"))
import exec_adapter  # noqa: E402
import harness_adapter  # noqa: E402
import harness_yaml  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "exec-lints"
CHECK_SH = REPO_ROOT / "tools" / "lint-skills" / "check.sh"


def no_bypass(case):
    return check.check_exec_no_bypass(REPO_ROOT, FIXTURES / case / "harness")


def vocabulary(case):
    return check.check_exit_class_vocabulary(REPO_ROOT, FIXTURES / case / "harness")


@pytest.mark.parametrize("case, key, entry", [
    ("yolo", "launch", "--yolo"),
    ("force", "resume", "--force"),
    ("skip-permissions", "launch", "--dangerously-skip-permissions"),
    ("two-token", "launch", "--ask-for-approval never"),
    ("equals-ask-for-approval", "launch", "--ask-for-approval never"),
    ("equals-approval-mode", "launch", "--approval-mode yolo"),
    ("config-override", "launch", "-c"),
    ("isolation", "config_isolation", "--allow-all"),
    ("allow-all-tools", "launch", "--allow-all-tools"),
])
def test_exec_no_bypass_fires_on_each_spelling(case, key, entry):
    """AC-2: each spelling, `=` and two-token forms and a Codex `-c` override included."""
    findings = no_bypass(case)
    assert [(f.check, f.message) for f in findings] == [
        ("exec-no-bypass", f"exec.{key} holds the forbidden entry {entry!r}")]
    assert findings[0].file.endswith(".yml") and findings[0].line > 1


def test_exec_no_bypass_reads_the_rendered_argv_fixture():
    """BR-2: a clean template whose rendered argv fixture holds a forbidden entry fails."""
    findings = no_bypass("argv-fixture")
    assert [(f.file.rsplit("/", 2)[-2:], f.message) for f in findings] == [
        (["codex", "exec-argv.json"], "rendered argv 'resume' holds the forbidden entry '--force'")]


def test_exec_no_bypass_fires_on_an_operator_flag_that_begins_an_entry():
    """An operator's `--harness-flag --permission-mode bypassPermissions` passes the
    closed-world check by flag name, so a name that begins an entry is a finding."""
    [finding] = no_bypass("operator-flag")
    assert "operator_flags puts '--permission-mode'" in finding.message
    assert "'--permission-mode bypassPermissions'" in finding.message


def test_exec_no_bypass_fires_on_an_entry_the_matcher_can_never_match():
    """`forbidden_in` splits `--flag=value` in the argv only, so an `=`-spelled entry is inert."""
    assert exec_adapter.forbidden_in(["--approval-mode=yolo"], ["--approval-mode=yolo"]) is None
    [finding] = no_bypass("inert-entry")
    assert "'--approval-mode=yolo' never matches" in finding.message
    assert "spell it '--approval-mode yolo'" in finding.message


def test_exec_no_bypass_fires_on_a_token_another_adapter_forbids():
    """AC-2's union: a template token on any adapter's list fails, reported once per key."""
    findings = no_bypass("cross-adapter")
    assert [(f.file.rsplit("/", 1)[-1], f.message) for f in findings] == [
        ("claude.yml", f"exec.{key} holds '-p', which codex forbids: every launch and resume "
                       f"token must be outside the union of forbidden_flags")
        for key in ("launch", "resume")]


def test_exec_no_bypass_matches_with_the_engines_matcher(monkeypatch):
    """No second matcher: with the engine's `forbidden_in` blinded, the lint sees nothing."""
    assert no_bypass("yolo")
    monkeypatch.setattr(exec_adapter, "forbidden_in", lambda argv, forbidden: None)
    assert no_bypass("yolo") == []


def test_exec_no_bypass_passes_a_codex_shaped_block():
    """The must-not-fire case for ADR-7's whole Codex list, `-c`, `-p` and `--config` in it."""
    assert no_bypass("clean") == []
    assert vocabulary("clean") == []


def test_exec_no_bypass_passes_a_copilot_shaped_block():
    """The must-not-fire case for ADR-13's whole Copilot list (REQ-662 TASK-345): `--resume`
    in the resume template and the isolation flags are outside it, and `-r` in it."""
    assert no_bypass("copilot-clean") == []
    assert vocabulary("copilot-clean") == []


SHIPPED_COPILOT = REPO_ROOT / "harness" / "copilot.yml"
COPILOT_CLEAN = FIXTURES / "copilot-clean" / "harness" / "copilot.yml"


def _shipped_copilot_forbidden():
    """The shipped Copilot block's `forbidden_flags`, read at collection: the sweep's cases."""
    return list(harness_yaml.load_file(str(SHIPPED_COPILOT))["exec"]["forbidden_flags"])


def _copilot_copy(tmp_path, planted=None):
    """A copy of the clean Copilot fixture under ``tmp_path/harness``, its `forbidden_flags`
    the shipped list and, with ``planted``, that entry's tokens (`--flag value` as two) at the
    end of its launch template. Returns the directory the lints scan."""
    lines = COPILOT_CLEAN.read_text(encoding="utf-8").split("\n")
    head = lines.index("  forbidden_flags:")
    tail = head + 1
    while lines[tail].startswith("    - "):
        tail += 1
    lines[head + 1:tail] = ["    - %s" % entry for entry in _shipped_copilot_forbidden()]
    if planted is not None:
        [launch] = [i for i, line in enumerate(lines) if line.startswith("  launch: [")]
        assert lines[launch].endswith("]")
        tokens = ", ".join(json.dumps(tok) for tok in planted.split())
        lines[launch] = lines[launch][:-1] + ", " + tokens + "]"
    harness = tmp_path / "harness"
    harness.mkdir()
    (harness / "copilot.yml").write_text("\n".join(lines), encoding="utf-8")
    block = harness_yaml.load_file(str(harness / "copilot.yml"))["exec"]
    assert block["forbidden_flags"] == _shipped_copilot_forbidden()
    return harness


def test_the_copilot_sweep_covers_the_shipped_list():
    """The sweep's source is the shipped block, never empty, each entry once."""
    shipped = _shipped_copilot_forbidden()
    assert shipped and len(set(shipped)) == len(shipped)
    assert set(exec_adapter.ENGINE_FORBIDDEN_FLAGS) - set(shipped) == set()


@pytest.mark.parametrize("entry", _shipped_copilot_forbidden())
def test_exec_no_bypass_fires_on_every_shipped_copilot_entry(tmp_path, entry):
    """AC-2, the verify findings: each entry of the shipped Copilot `forbidden_flags`, planted
    alone into the clean Copilot fixture's launch, is the one finding."""
    findings = check.check_exec_no_bypass(REPO_ROOT, _copilot_copy(tmp_path, entry))
    assert [(f.check, f.message) for f in findings] == [
        ("exec-no-bypass", f"exec.launch holds the forbidden entry {entry!r}")]
    assert findings[0].file.endswith("copilot.yml") and findings[0].line > 1


def test_exec_no_bypass_passes_the_clean_copilot_copy(tmp_path):
    """The sweep's must-not-fire case: the same copy with nothing planted."""
    harness = _copilot_copy(tmp_path)
    assert check.check_exec_no_bypass(REPO_ROOT, harness) == []
    assert check.check_exit_class_vocabulary(REPO_ROOT, harness) == []


def test_exit_class_vocabulary_is_closed(monkeypatch):
    """BR-8: a value outside ok | denied | timeout | error fails, and so does a widened
    engine set; the lint's set is the engine's."""
    assert check.EXIT_CLASS_VOCABULARY == ("ok", "denied", "timeout", "error")
    assert sorted(harness_adapter.EXIT_CLASSES) == sorted(check.EXIT_CLASS_VOCABULARY)
    [finding] = vocabulary("bad-exit-class")
    assert finding.check == "exit-class-vocabulary"
    assert finding.message == ("exec.exit_codes maps '42' to 'refused', outside the closed "
                               "ExitClass ok | denied | timeout | error")
    assert no_bypass("bad-exit-class") == []
    monkeypatch.setattr(harness_adapter, "EXIT_CLASSES",
                        harness_adapter.EXIT_CLASSES + ("refused",))
    widened = check.check_exit_class_vocabulary(REPO_ROOT)
    assert [f.file for f in widened] == ["tools/adlc/harness_adapter.py"]
    assert "not the closed ExitClass" in widened[0].message


def test_a_block_with_no_exit_codes_map_fails(tmp_path):
    (tmp_path / "x.yml").write_text("name: x\nexec:\n  exec_schema_version: 2\n"
                                    "  launch: [-p]\n")
    [finding] = check.check_exit_class_vocabulary(REPO_ROOT, tmp_path)
    assert finding.message == "the exec block declares no exit_codes map"


def test_an_unreadable_template_fails_rather_than_passing(tmp_path):
    (tmp_path / "x.yml").write_text("name: x\nexec:\n  exec_schema_version: 2\n"
                                    "  launch: [-p, 5]\n  resume: -p\n  forbidden_flags: --yolo\n"
                                    '  exit_codes: {"0": ok}\n')
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "exec-argv.json").write_text('["--yolo"]\n')
    messages = sorted(f.message for f in check.check_exec_no_bypass(REPO_ROOT, tmp_path))
    assert messages == [
        "exec.forbidden_flags is not a list of strings, so only the engine's seed is "
        "checked here",
        "exec.launch is not a list of string tokens, so it cannot be checked",
        "exec.resume is not a list of string tokens, so it cannot be checked",
        "the rendered argv must be a JSON object mapping each label to one argv (a list of "
        "strings)",
    ]


def test_a_scan_of_zero_exec_blocks_fails(capsys):
    """A vacuous run is never a pass: placeholder blocks only, so each lint fails."""
    for findings in (no_bypass("placeholder-only"), vocabulary("placeholder-only")):
        assert [f.message for f in findings] == [
            "scanned 0 exec blocks: a run that checked nothing is not a pass"]
    err = capsys.readouterr().err
    assert "exec-no-bypass: scanned 0 exec block(s) (none)" in err
    assert "skipped 1 without one (codex)" in err


def test_both_lints_are_inert_outside_the_toolkit(tmp_path):
    (tmp_path / "harness").mkdir()
    assert check.check_exec_no_bypass(tmp_path) == []
    assert check.check_exit_class_vocabulary(tmp_path) == []


def test_both_lints_pass_on_the_tree(capsys):
    """AC-12's must-not-fire case: the real adapters, placeholders skipped, not failed."""
    assert check.check_exec_no_bypass(REPO_ROOT) == []
    assert check.check_exit_class_vocabulary(REPO_ROOT) == []
    err = capsys.readouterr().err.splitlines()
    placeholders = sorted(p.stem for p in (REPO_ROOT / "harness").glob("*.yml")
                          if harness_yaml.load_file(str(p)).get("exec") == {"flags": "unverified"})
    for line_head in ("exec-no-bypass: scanned ", "exit-class-vocabulary: scanned "):
        [line] = [line for line in err if line.startswith(line_head)]
        assert not line.startswith(line_head + "0 ")
        assert line.endswith("skipped %d without one (%s)"
                             % (len(placeholders), ", ".join(placeholders) or "none"))
        assert "antigravity" in _scanned(line), line


def test_template_tokens_share_nothing_with_forbidden_union():
    """AC-2, by plain extraction: every `exec.launch` and `exec.resume` token across
    `harness/*.yml` (each `--flag=value` split as the engine splits it) intersects the
    union of `forbidden_flags` and the engine's seed in the empty set."""
    tokens, forbidden = set(), set(exec_adapter.ENGINE_FORBIDDEN_FLAGS)
    for path in sorted((REPO_ROOT / "harness").glob("*.yml")):
        block = harness_yaml.load_file(str(path)).get("exec") or {}
        for key in ("launch", "resume"):
            for tok in block.get(key, []):
                tokens.add(tok)
                if tok.startswith("-") and "=" in tok:
                    tokens.update(tok.split("=", 1))
        forbidden.update(block.get("forbidden_flags", []))
    assert tokens, "no exec.launch or exec.resume token found under harness/"
    assert tokens & forbidden == set()


def test_check_sh_fails_on_a_fixture_template(tmp_path):
    """AC-2: `bash tools/lint-skills/check.sh` fails under `exec-no-bypass` on a fixture
    template holding `--yolo`."""
    root = tmp_path / "root"
    shutil.copytree(FIXTURES / "yolo" / "harness", root / "harness")
    (root / "tools").mkdir()
    os.symlink(REPO_ROOT / "tools" / "adlc", root / "tools" / "adlc")
    (root / "skills" / "probe").mkdir(parents=True)
    shutil.copy(Path(__file__).parent / "fixtures" / "clean.md",
                root / "skills" / "probe" / "SKILL.md")
    proc = subprocess.run(["bash", str(CHECK_SH), "--root", str(root)],
                          capture_output=True, text=True)
    assert proc.returncode != 0
    assert ("harness/claude.yml:6: exec-no-bypass: exec.launch holds the forbidden entry "
            "'--yolo'") in proc.stdout.splitlines()


# ---- REQ-662 TASK-356: Antigravity in the union -----------------------------------------------
SHIPPED_HARNESS = REPO_ROOT / "harness"


def _shipped(name):
    """The shipped ``harness/<name>.yml`` exec block, read raw as the lints read it."""
    return harness_yaml.load_file(str(SHIPPED_HARNESS / (name + ".yml")))["exec"]


def _shipped_names():
    return sorted(p.stem for p in SHIPPED_HARNESS.glob("*.yml"))


def _scanned(line):
    """The adapter names a lint's `scanned N exec block(s) (a, b, ...)` line lists."""
    return line.split("exec block(s) (", 1)[1].split(")", 1)[0].split(", ")


def _shipped_union(tmp_path, launch=None, exit_codes=None):
    """A copy of every shipped `harness/*.yml` under ``tmp_path/harness``: the real union, with
    Antigravity's block in it. ``launch`` maps an adapter to the tokens put at the end of its
    launch template; ``exit_codes`` maps one to the entries put at the end of its exit-code map.
    Returns the directory the lints scan."""
    harness = tmp_path / "harness"
    harness.mkdir()
    for name in _shipped_names():
        lines = (SHIPPED_HARNESS / (name + ".yml")).read_text(encoding="utf-8").split("\n")
        for key, plant in (("launch", (launch or {}).get(name)),
                           ("exit_codes", (exit_codes or {}).get(name))):
            if plant is None:
                continue
            [at] = [i for i, line in enumerate(lines) if line.startswith("  %s: " % key)]
            close = "]" if key == "launch" else "}"
            assert lines[at].endswith(close), lines[at]
            lines[at] = lines[at][:-1] + ", " + ", ".join(plant) + close
        (harness / (name + ".yml")).write_text("\n".join(lines), encoding="utf-8")
    assert "antigravity" in _shipped_names()
    return harness


def _owners(entry):
    """Each shipped adapter whose own list, the engine's seed included, holds ``entry``, in the
    order the lint names them."""
    seed = list(exec_adapter.ENGINE_FORBIDDEN_FLAGS)
    return ", ".join(name for name in _shipped_names()
                     if entry in seed + _shipped(name).get("forbidden_flags", []))


def test_both_lints_pass_on_a_copy_of_the_shipped_union(tmp_path, capsys):
    """The must-not-fire case for the sweeps below: the copy with nothing planted, Antigravity's
    block scanned beside the others."""
    harness = _shipped_union(tmp_path)
    assert check.check_exec_no_bypass(REPO_ROOT, harness) == []
    assert check.check_exit_class_vocabulary(REPO_ROOT, harness) == []
    for line in capsys.readouterr().err.splitlines():
        if " exec block(s) (" in line:
            assert _scanned(line) == _shipped_names(), line


@pytest.mark.parametrize("entry", _shipped("antigravity")["forbidden_flags"])
def test_exec_no_bypass_fires_on_every_shipped_antigravity_entry(tmp_path, entry):
    """AC-2 with `agy` in the union: each entry of the shipped Antigravity `forbidden_flags`
    (ADR-23), planted alone into its own launch, is the one finding."""
    harness = _shipped_union(tmp_path, launch={"antigravity": [
        json.dumps(tok) for tok in entry.split()]})
    findings = check.check_exec_no_bypass(REPO_ROOT, harness)
    assert [(f.check, f.message) for f in findings] == [
        ("exec-no-bypass", f"exec.launch holds the forbidden entry {entry!r}")]
    assert findings[0].file.endswith("antigravity.yml") and findings[0].line > 1


#: Each entry Antigravity's list holds that Claude's does not: the union carries it to Claude.
AGY_BEYOND_CLAUDE = [entry for entry in _shipped("antigravity")["forbidden_flags"]
                     if entry not in _shipped("claude")["forbidden_flags"]]


@pytest.mark.parametrize("entry", AGY_BEYOND_CLAUDE)
def test_the_union_carries_each_antigravity_entry_to_claudes_launch(tmp_path, entry):
    """AC-2's union: a token only `agy`'s list (and perhaps another's) forbids, on Claude's
    launch, is the one finding, naming every adapter that forbids it, Antigravity first."""
    assert len(entry.split()) == 1
    harness = _shipped_union(tmp_path, launch={"claude": [json.dumps(entry)]})
    findings = check.check_exec_no_bypass(REPO_ROOT, harness)
    assert _owners(entry).startswith("antigravity")
    assert [(f.file.rsplit("/", 1)[-1], f.message) for f in findings] == [
        ("claude.yml", f"exec.launch holds {entry!r}, which {_owners(entry)} forbids: every "
                       f"launch and resume token must be outside the union of forbidden_flags")]


def test_the_union_reaches_antigravitys_templates(tmp_path):
    """The other way round: `--config`, which only Codex forbids, on Antigravity's launch is the
    one finding, naming codex."""
    harness = _shipped_union(tmp_path, launch={"antigravity": ["--config"]})
    findings = check.check_exec_no_bypass(REPO_ROOT, harness)
    assert _owners("--config") == "codex"
    assert [(f.file.rsplit("/", 1)[-1], f.message) for f in findings] == [
        ("antigravity.yml", "exec.launch holds '--config', which codex forbids: every launch "
                            "and resume token must be outside the union of forbidden_flags")]


def test_exit_class_vocabulary_fires_on_an_antigravity_code_outside_it(tmp_path):
    """BR-8 with `agy` scanned: an exit code its map sends outside ok | denied | timeout | error
    is the one finding, and `exec-no-bypass` stays clean on the same copy."""
    harness = _shipped_union(tmp_path, exit_codes={"antigravity": ['"42": refused']})
    [finding] = check.check_exit_class_vocabulary(REPO_ROOT, harness)
    assert finding.check == "exit-class-vocabulary" and finding.file.endswith("antigravity.yml")
    assert finding.message == ("exec.exit_codes maps '42' to 'refused', outside the closed "
                               "ExitClass ok | denied | timeout | error")
    assert check.check_exec_no_bypass(REPO_ROOT, harness) == []
