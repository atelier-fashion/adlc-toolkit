"""REQ-745 TASK-432: the panel route in the /proceed text and in exec runs.

The companion holds the router's fences and is delivered to exec runs with the rest of
``/proceed``. Phase 5 routes before Step A, every fix pass is re-routed (BR-10), Phase 6 runs
the route check beside the other binding checks and puts the rendered skips in the PR body
(BR-8), and the lite lane, the cross-family reviewer and the arbiter text are untouched
(BR-11).
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import exec_adapter as ea  # noqa: E402
import exec_prompt as ep  # noqa: E402
import fence_census as fc  # noqa: E402

TOOLKIT = os.path.realpath(os.path.join(HERE, "..", "..", ".."))
REL = "proceed/phases-panel-route.md"
ENGINE = '"$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py"'


def _read(rel):
    with open(os.path.join(TOOLKIT, rel), encoding="utf-8") as fh:
        return fh.read()


def _fences(text):
    return re.findall(r"^```sh\n(.*?)^```", text, re.S | re.M)


def test_companion_fences_run_the_installed_engine():
    fences = _fences(_read(REL))
    verbs = [re.search(r"panel_route\.py\" ([a-z-]+)", f).group(1) for f in fences]
    assert verbs == ["route", "record-all", "route", "record-all", "reroute", "reroute",
                     "record-all", "record-all", "ran", "check", "pr-section"]
    for body in fences:
        assert fc.ROOT_LINE in body
        assert "command python3 -E " + ENGINE in body
        # never a copy in the tree under review (BR-9, LESSON-718)
        assert ".adlc/" not in body and "./tools" not in body
    # Subagent mode has its own literal fences: no prose adds a bare flag (LESSON-972).
    assert [("--inline" in f) for f in fences] == [False, False, True, True, False, True,
                                                   False, True, False, False, False]
    # A failed re-route keeps the skips on record as re-routed dispatches (D3, SN3).
    assert all("--rerouted" in fences[n] for n in (6, 7))
    assert not any("--rerouted" in fences[n] for n in (1, 3))
    assert "--candidate-dim '<candidate-dim>'" in fences[0]
    assert "--reason 'route-failed'" in fences[1] and "--reason 'route-failed'" in fences[3]
    assert "--agent '<rerouted-agent>'" in fences[8]
    text = _read(REL)
    assert "add `--inline`" not in text and "leave the flag out" not in text


def test_skill_points_at_the_companion():
    skill = _read("proceed/SKILL.md")
    assert ("Read `proceed/phases-panel-route.md` and follow it before you continue."
            in skill)
    # The pointer sits after the pre-pass and before the LessonSet that Step A shares.
    assert (skill.index("phases-panel-route.md") > skill.index("Resolve telemetry mode and emit")
            and skill.index("phases-panel-route.md") < skill.index("**Phase-5 LessonSet"))
    assert "**routed agents**" in skill
    assert len(skill.splitlines()) <= 500


def test_reroute_after_every_fix_pass():
    text = _read(REL)
    section = text[text.index("## After every fix pass"):text.index("## Phase 6")]
    for pass_name in ("Step C's", "pass-2 fix", "full-suite gate"):
        assert pass_name in section, pass_name
    assert "whatever the severity" in section
    assert "never skips a reviewer that was dispatched" in section.replace("\n", " ")
    # A re-routed reviewer counts only once `ran` records it (P5), and the fix is committed
    # first, since the router reads the committed tree (P3).
    assert "Commit the fix, then run this fence" in section
    assert "a re-routed reviewer counts only once\nit has run" in section
    skill = _read("proceed/SKILL.md")
    step_d = skill[skill.index("**Step D — Re-verify"):]
    assert "re-route first" in step_d.split("\n", 1)[0]


def test_pr_section_in_phase6():
    ship = _read("proceed/phases-6-8-ship.md")
    phase6 = ship[ship.index("### Phase 6"):ship.index("### Phase 7")]
    assert '`proceed/phases-panel-route.md` "Phase 6"' in phase6
    assert "## Verify" in phase6 and "### Panel route" in phase6
    text = _read(REL)
    assert "pr-section --state '<state>'" in text
    skill = _read("proceed/SKILL.md")
    assert "So must the panel route's `check` (`proceed/phases-panel-route.md` \"Phase 6\")" in skill


def test_lite_cross_family_arbiter_untouched():
    # BR-11: the lite lane's Phase 5 and the two other reviewers' companions name no route.
    for rel in ("proceed/phases-lite.md", "proceed/phases-cross-family.md",
                "proceed/phases-arbiter.md"):
        assert "panel_route" not in _read(rel) and "panel route" not in _read(rel), rel
    text = _read(REL)
    assert "**Full lane only:**" in text
    skill = _read("proceed/SKILL.md")
    lite = skill[skill.index("**Lite lane:** none of the rest of this phase runs"):]
    assert "panel route" not in lite.split("\n", 1)[0]


def test_state_documents_verify_panel():
    state = _read("proceed/phases-state.md")
    assert "`verify.panel` is optional and additive (REQ-745)" in state
    runner = _read("agents/pipeline-runner.md")
    assert "proceed/phases-panel-route.md" in runner


def test_companion_delivered_to_exec():
    assert REL in ep.PIPELINE_SOURCES
    assert REL in fc.PIPELINE_FILES
    routes = {r["id"].split(":")[0]: r["route"] for r in fc.census(TOOLKIT)
              if r["id"].startswith(REL)}
    assert routes == {REL + "#%d" % n: "runner" for n in range(1, 12)}
    text = dict(ep.pipeline_parts(TOOLKIT, ea.load("claude", TOOLKIT)))[REL]
    for n in range(1, 12):
        assert REL + "#%d" % n in text, n


def test_reach_declares_the_engine():
    assert fc.TOOLKIT_SCRIPTS_BY_PATH["tools/adlc/panel_route.py"] == (
        "tools/adlc/panel_route.py", "tools/adlc/harness_yaml.py", "tools/adlc/lane_check.py")


def test_replay_record_names_every_rule_and_what_it_did_not_exercise():
    """BR-13 (TASK-434): the replay's result sits beside the spec for the PR body, names each
    rule's fire count, and says which rule no recorded run exercised."""
    sys.path.insert(0, os.path.dirname(HERE))
    import panel_route as pr  # noqa: E402

    text = _read(".adlc/specs/REQ-745-phase-5-deterministic-panel-routing/replay.md")
    assert "old-panel.json" in text and "f626aac^1" in text
    for rule, _agent in pr.RULES:
        assert "rule %s fired " % rule in text, rule
        fired = re.search(r"rule %s fired (\d+)" % re.escape(rule), text).group(1)
        if fired == "0":
            assert "rule %s not exercised" % rule in text, rule
    assert re.search(r"Lost findings: none", text)


def test_init_ignores_pipeline_state():
    """D1: the router's dirty-tree rule skips the pipeline's own run files, and /init ignores
    the state file a consumer's worktree holds, so neither trips the route check."""
    init = _read("init/SKILL.md")
    step5 = init[init.index("### Step 5: Update .gitignore"):init.index("### Step 6:")]
    assert ".adlc/specs/*/pipeline-state.json" in step5.splitlines()
    assert ".adlc/specs/*/pipeline-state.json" in _read(".gitignore").splitlines()


def test_adrs_record_the_phase5_decisions():
    arch = _read(".adlc/specs/REQ-745-phase-5-deterministic-panel-routing/architecture.md")
    for adr in ("**ADR-5: a re-routed reviewer counts once it has run.**",
                "**ADR-6: a blocking finding after the last fix pass holds the workflow engine;",
                "*Amended at Phase 5:*"):
        assert adr in arch, adr
